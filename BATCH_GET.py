# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.16.1
#   kernelspec:
#     display_name: Python 3 (ipykernel)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Preliminaries

# %%
#Preliminary modules
#import base64 
import json
import pandas as pd
#import shutil
import numpy as np
import re
import sys
import pause
import os
import io
from io import BytesIO
from io import StringIO
import datetime
from datetime import date
from datetime import datetime
from dateutil import parser
from dateutil.relativedelta import *
from datetime import timedelta
#from PIL import Image
#import math
#from math import ceil
#import matplotlib.pyplot as plt
import ast
#import copy
import traceback
from html import escape

#OpenAI
#import tiktoken

#aws
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

#Streamlit
import streamlit as st
#from streamlit_gsheets import GSheetsConnection
#from streamlit.components.v1 import html
#import streamlit_ext as ste


# %%
#Import functions and variables
from functions.common_functions import check_questions_answers, pop_judgment, funder_msg, funder_msg_html, date_parser, get_aws_s3, aws_df_get, aws_df_put, get_aws_ses, str_to_int, default_judgment_counter_bound

from functions.gpt_functions import basic_model, flagship_model, gpt_batch_input_submit, split_by_line, GPT_label_dict, is_api_key_valid, gpt_input_cost, gpt_output_cost, tokens_cap, max_output, num_tokens_from_string, judgment_prompt_json, GPT_json, engage_GPT_json, gpt_run

#For checking questions and answers, acknowledgment
from functions.gpt_functions import questions_check_system_instruction, GPT_questions_check, checked_questions_json, answers_check_system_instruction, GPT_answers_check


# %%
#Title of webpage
st.set_page_config(
   page_title="LawtoData: An Empirical Legal Research Automator",
   page_icon="🧊",
   layout="centered",
   initial_sidebar_state="collapsed",
)


# %%
#Initialise
if 'page_from' not in st.session_state:
    st.session_state['page_from'] = 'pages/BATCH_GET.py'

# %%
#Initiate aws s3 and ses

#If running on Github Actions, then '/home/runner/' in current_dir

#Try local or streamlit first

try:
    
    API_key = st.secrets["openai"]["gpt_api_key"]
    
    AWS_DEFAULT_REGION=st.secrets["aws"]["AWS_DEFAULT_REGION"]
    AWS_ACCESS_KEY_ID=st.secrets["aws"]["AWS_ACCESS_KEY_ID"]
    AWS_SECRET_ACCESS_KEY=st.secrets["aws"]["AWS_SECRET_ACCESS_KEY"]
    
    SENDER = st.secrets["email_notifications"]["email_sender"]
    RECIPIENT = st.secrets["email_notifications"]["email_receiver_work"]
        
    print('Running locally or on Streamlit')
    
except:
    
    API_key = os.environ['GPT_API_KEY']
    
    AWS_DEFAULT_REGION = os.environ['AWS_DEFAULT_REGION']
    AWS_ACCESS_KEY_ID = os.environ['AWS_ACCESS_KEY_ID']
    AWS_SECRET_ACCESS_KEY = os.environ['AWS_SECRET_ACCESS_KEY']
    
    SENDER = os.environ['EMAIL_SENDER']
    RECIPIENT = os.environ['EMAIL_RECEIVER_WORK']

    print('Running on GitHub Actions or HuggingFace')


# %%
st.title(":blue[LawtoData]")

st.subheader("An Empirical Legal Research Automator")

st.markdown("""*LawtoData* is an [open-source](https://github.com/nehcneb/au-uk-empirical-legal-research) web app designed to help kickstart empirical projects involving judgments. It automates the most costly and time-consuming aspects of empirical research.""") 


# %% [markdown]
# # S3 coordination and batch processing helpers

# %%
s3_resource = get_aws_s3()

#Shared CSV and worker coordination. No global OpenAI API key is modified.
from uuid import uuid4
from datetime import timezone
from time import sleep
from random import uniform
from contextlib import contextmanager
from functions.gpt_functions import (
    api_key_from_master, get_openai_client, use_openai_api_key,
    default_temperature, default_reasoning_effort, gpt_answer_column,
)

BUCKET = 'lawtodata'
MASTER_KEY = 'all_df_masters.csv'
LOCK_KEY = 'batch_get_worker.lock'
PENDING_STATUSES = {'validating', 'in_progress', 'finalizing', 'cancelling'}
TERMINAL_STATUSES = {'completed', 'failed', 'expired', 'cancelled'}
COST_COL = 'GPT cost estimate (USD excl GST)'


def s3_conflict(error):
    return (error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') in (409, 412)
            or error.response.get('Error', {}).get('Code') in ('ConditionalRequestConflict', 'PreconditionFailed'))


def s3_missing(error):
    return error.response.get('Error', {}).get('Code') in ('NoSuchKey', '404', 'NotFound')


def read_object(key):
    response = s3_resource.Object(BUCKET, key).get()
    body = response['Body']
    try:
        return body.read(), response['ETag']
    finally:
        body.close()


def read_csv(key):
    raw, etag = read_object(key)
    return pd.read_csv(BytesIO(raw), index_col=0, dtype=str, keep_default_na=False), etag


def write_individual(batch_id, df, output_file_id=None):
    #Write final-result metadata atomically with the CSV, so a retry after
    #saving but before updating the master does not process the answers again.
    kwargs = {} if output_file_id is None else {'Metadata': {'gpt-output-file-id': output_file_id}}
    s3_resource.Object(BUCKET, f'{batch_id}.csv').put(Body=df.to_csv().encode('utf-8'), **kwargs)


def read_individual_for_processing(batch_id, output_file_id):
    response = s3_resource.Object(BUCKET, f'{batch_id}.csv').get()
    body = response['Body']
    try:
        if response.get('Metadata', {}).get('gpt-output-file-id') == output_file_id:
            #A prior execution successfully saved the result for this output.
            return None
        return pd.read_csv(BytesIO(body.read()), index_col=0, dtype=str, keep_default_na=False)
    finally:
        body.close()


def aws_df_update_atomic(change, max_attempts=8):
    #Reapply ONLY the requested changes to the latest CSV on each conflict.
    obj = s3_resource.Object(BUCKET, MASTER_KEY)
    for attempt in range(max_attempts):
        latest, etag = read_csv(MASTER_KEY)
        if not change(latest):
            return latest
        try:
            obj.put(Body=latest.to_csv().encode('utf-8'), IfMatch=etag)
            return latest
        except ClientError as error:
            if not s3_conflict(error) or attempt == max_attempts - 1:
                raise
            sleep(min(0.1 * 2**attempt, 2) + uniform(0, 0.1))


def ensure_submission_ids(df):
    changed = False
    if 'submission_id' not in df.columns:
        df['submission_id'] = ''
        changed = True
    if 'sent_to_user' not in df.columns:
        df['sent_to_user'] = ''
        changed = True
    existing = df['submission_id'].ne('')
    if df.loc[existing, 'submission_id'].duplicated().any():
        raise ValueError('Duplicate submission_id in master CSV; manual review required.')
    for index in df.index[df['submission_id'].eq('')]:
        df.at[index, 'submission_id'] = str(uuid4())
        changed = True
    return changed


def update_submission(submission_id, **fields):
    def change(df):
        matches = df.index[df['submission_id'].eq(submission_id)]
        if len(matches) != 1:
            raise RuntimeError('Submission missing or duplicated; refusing to update another row.')
        index = matches[0]
        for col, value in fields.items():
            if col not in df.columns:
                df[col] = ''
            df.at[index, col] = '' if value is None else str(value)
        return True
    return aws_df_update_atomic(change)


@contextmanager
def worker_lock():
    #One worker at a time across hosts. A crashed worker leaves a lock for
    #manual review; never automatically steal it while another worker may run.
    obj = s3_resource.Object(BUCKET, LOCK_KEY)
    owner = str(uuid4())
    body = json.dumps({'owner': owner, 'started_at': datetime.now(timezone.utc).isoformat()}).encode()
    try:
        raw, etag = read_object(LOCK_KEY)
    except ClientError as error:
        if not s3_missing(error):
            raise
        condition = {'IfNoneMatch': '*'}
    else:
        if json.loads(raw).get('owner'):
            yield False
            return
        condition = {'IfMatch': etag}
    try:
        obj.put(Body=body, **condition)
    except ClientError as error:
        if not s3_conflict(error):
            raise
        yield False
        return
    try:
        yield True
    finally:
        #Release only our own lock, using the ETag from the same GET.
        raw, etag = read_object(LOCK_KEY)
        if json.loads(raw).get('owner') == owner:
            obj.put(Body=b'{"owner": null}', IfMatch=etag)


def is_true(value):
    return str(value).strip().lower() in ('true', '1', '1.0', 'yes')


def master_for_request(row):
    #CSV is read as strings to avoid corrupting credentials or identifiers.
    df_master = row.to_frame().T.reset_index(drop=True)
    for col in df_master.columns:
        if 'Maximum number' in col:
            df_master[col] = df_master[col].apply(str_to_int)
    for col in ['Metadata inclusion', 'Use GPT', 'Use own account', 'Use flagship version of GPT', 'Consent']:
        if col in df_master.columns:
            df_master[col] = df_master[col].map(is_true)
    return df_master


def request_settings(row):
    model = row.get('gpt_model', '') or (flagship_model if is_true(row.get('Use flagship version of GPT', False)) else basic_model)
    temperature = row.get('temperature', default_temperature)
    if pd.isna(temperature) or str(temperature).strip().lower() in ('', 'none', 'nan'):
        temperature = None
    else:
        temperature = float(temperature)
    reasoning_effort = row.get('reasoning_effort', default_reasoning_effort)
    if pd.isna(reasoning_effort) or str(reasoning_effort).strip().lower() in ('', 'nan') or reasoning_effort == 'None':
        reasoning_effort = None
    return model, temperature, reasoning_effort


def request_key(row):
    #Reject ambiguous flags rather than silently billing the default account.
    flag = str(row.get('Use own account', '')).strip().lower()
    if flag not in ('true', 'false', '1', '0', '1.0', '0.0'):
        raise ValueError('Invalid Use own account setting.')
    key = api_key_from_master(row.to_frame().T.reset_index(drop=True))
    if not isinstance(key, str) or not key.strip():
        raise ValueError('Missing OpenAI API key for this account.')
    return key


def report_error(submission_id, stage, error):
    #Exception text may include private source data or credentials.
    message = f'{submission_id}: {stage} failed ({type(error).__name__}).'
    print(message)
    st.error(message)
    return message


def clear_credentials():
    return {'Your GPT API key': '', 'CourtListener API token': ''}


def response_cost(usage, model, discount):
    if not isinstance(usage, dict):
        return None
    try:
        input_tokens, output_tokens = usage['input_tokens'], usage['output_tokens']
        if any(isinstance(t, bool) or not isinstance(t, int) or t < 0 for t in (input_tokens, output_tokens)):
            return None
        return (input_tokens * gpt_input_cost(model) + output_tokens * gpt_output_cost(model)) * discount
    except (KeyError, TypeError, ValueError):
        return None


def read_batch_lines(client, file_id):
    if not file_id:
        return []
    return [json.loads(line) for line in client.files.content(file_id).text.splitlines() if line.strip()]


def parse_answers(record):
    if not isinstance(record, dict) or record.get('error'):
        raise ValueError('Request failed.')
    response = record.get('response')
    if not isinstance(response, dict) or response.get('status_code') != 200:
        raise ValueError('Request failed.')
    body = response.get('body')
    if not isinstance(body, dict) or body.get('status') not in (None, 'completed'):
        raise ValueError('Response incomplete.')
    parts = [part['text'] for item in body.get('output', []) if item.get('type') == 'message'
             for part in item.get('content', []) if part.get('type') == 'output_text']
    answers = json.loads(''.join(parts))
    if not isinstance(answers, dict) or not answers:
        raise ValueError('Invalid answers.')
    return answers


def append_batch_answers(df_individual, records, row, api_key):
    #Match by custom_id, not by the order in which GPT returns answers.
    model, temperature, reasoning_effort = request_settings(row)
    if 'custom_id' not in df_individual.columns:
        raise ValueError('Missing custom_id in source data.')
    ids = df_individual['custom_id'].ne('')
    if df_individual.loc[ids, 'custom_id'].duplicated().any():
        raise ValueError('Duplicate custom_id in source data.')
    by_id = {}
    for record in records:
        if not isinstance(record, dict) or not record.get('custom_id'):
            raise ValueError('Invalid batch response record.')
        custom_id = record['custom_id']
        if custom_id in by_id:
            raise ValueError('Duplicate custom_id in batch output.')
        by_id[custom_id] = record
    if set(by_id) - set(df_individual.loc[ids, 'custom_id']):
        raise ValueError('Unmatched custom_id in batch output.')
    privacy_required = check_questions_answers() > 0
    original_cols = set(df_individual.columns) | {COST_COL, 'Note', 'GPT time estimate (seconds)', 'GPT submission time'}
    answer_columns = {}
    df_individual = df_individual.astype(object)
    for index in df_individual.index[ids]:
        custom_id = df_individual.at[index, 'custom_id']
        record = by_id.get(custom_id, {})
        response = record.get('response') or {}
        body = response.get('body') or {} if isinstance(response, dict) else {}
        cost = response_cost(body.get('usage'), model, 0.5) if isinstance(body, dict) else None
        try:
            answers = parse_answers(record)
        except (ValueError, TypeError, KeyError, AttributeError):
            answers = {'ERROR': 'Unfortunately GPT did not produce a valid answer for this request.'}
        else:
            if privacy_required:
                try:
                    with use_openai_api_key(api_key):
                        checked, out_tokens, in_tokens = GPT_answers_check(
                            answers, model, temperature, reasoning_effort, answers_check_system_instruction)
                    if not isinstance(checked, dict) or set(checked) != set(answers):
                        raise ValueError('Invalid privacy check.')
                    answers = checked
                    privacy_cost = response_cost({'input_tokens': in_tokens, 'output_tokens': out_tokens}, model, 1)
                    cost = cost + privacy_cost if cost is not None and privacy_cost is not None else None
                except Exception as error:
                    #Never publish unchecked answers. Cost is unknown if the check failed.
                    print(f'Answer privacy check failed ({type(error).__name__}).')
                    answers = {'ERROR': 'GPT answers could not be checked for privacy compliance.'}
                    cost = None
        if COST_COL not in df_individual.columns:
            df_individual[COST_COL] = ''
        df_individual.at[index, COST_COL] = '' if cost is None else cost
        for header, value in answers.items():
            #Protect every source column, including GPT-prefixed columns, and
            #keep distinct generated keys from overwriting one another.
            header = gpt_answer_column(header, original_cols, answer_columns)
            if str(value).lower().startswith(('your answer.', 'your response.')):
                value = 'Error. Please try a different question or GPT model.'
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            if header not in df_individual.columns:
                df_individual[header] = ''
            df_individual.at[index, header] = '' if value is None else value
    #Remove source text as required, including any image payloads.
    if pop_judgment() > 0:
        for col in list(df_individual.columns):
            if col in ('judgment', 'opinions', 'recap_documents', 'extracted_text', 'judgment_b64', 'b64_list') or re.search(r'^(appendix\sto\sjudgment)', col):
                df_individual.pop(col)
    #Drop empty columns without coercing numeric-looking strings.
    df_individual = df_individual.loc[:, (df_individual.notna() & df_individual.ne('')).any(axis=0)].copy()
    df_individual = df_individual.where(df_individual.notna(), '')
    return df_individual



# %% [markdown]
# # Sending emails via AWS

# %%
#Activate emails
ses = get_aws_ses()


# %%
#Define send email function

def send_email(ULTIMATE_RECIPIENT_NAME, ULTIMATE_RECIPIENT_EMAIL, ACCESS_LINK, BATCH_CODE):
    #Based on the following upon substituting various arguments, https://docs.aws.amazon.com/ses/latest/dg/send-an-email-using-sdk-programmatically.html
    
    # Replace sender@example.com with your "From" address.
    # This address must be verified with Amazon SES.
    #SENDER = "name <email>"

    # The subject line for the email.
    SUBJECT = f"{ULTIMATE_RECIPIENT_EMAIL}"
    
    # The email body for recipients with non-HTML email clients.

    #BODY_TEXT is not in used
    BODY_TEXT = (
        f"Dear {ULTIMATE_RECIPIENT_NAME}\r\n\r\n"
    
        "Thank you for using LawtoData. You can now download your requested "
        "data from the following webpage:\r\n\r\n"
        f"{ACCESS_LINK}\r\n\r\n"
    
        f"Your access code is {BATCH_CODE}\r\n\r\n"
    
        f"{funder_msg}\r\n\r\n"
    
        "Please do not hesitate to reach out if I can be of assistance.\r\n\r\n"
    
        "Kind regards\r\n\r\n"
    
        "Ben\r\n\r\n"
    
        "Ben Chen | Associate Professor\r\n"
        "The University of Sydney Law School\r\n"
        "Email: ben.chen@sydney.edu.au\r\n"
        "Webpage: https://profiles.sydney.edu.au/ben.chen\r\n"
        "Address: Room 431, New Law Building (F10), Eastern Ave, "
        "The University of Sydney, NSW 2006\r\n"
    )

    #"Please note that the data produced has been checked to avoid exposing personally identifiable information. \r\n\r\n"

    
    #<h1>LawtoData: an Empirical Legal Research Automator</h1>

    # The HTML body of the email.

    recipient_name_html = escape(str(ULTIMATE_RECIPIENT_NAME))
    access_link_html = escape(str(ACCESS_LINK), quote=True)
    batch_code_html = escape(str(BATCH_CODE))
    
    BODY_HTML = f"""
    <html>
    <head>
        <meta charset="utf-8">
    </head>
    <body>
    
    <p>Dear {recipient_name_html}</p>
    
    <p>
        Thank you for using <em>LawtoData</em>. You can now download your
        requested data from the following webpage:
    </p>

    <p>
        {access_link_html}
    </p>
    
    <p>
        Your access code is <strong>{batch_code_html}</strong>
    </p>
    
    {funder_msg_html}
    
    <p>
        Please do not hesitate to reach out if I can be of assistance.
    </p>
    
    <p>
        Kind regards
    </p>
    
    <p>
        Ben
    </p>
    
    <p>
        <strong>Ben Chen</strong> | Associate Professor<br>
        The University of Sydney Law School<br>
        Email:
        <a href="mailto:ben.chen@sydney.edu.au">
            ben.chen@sydney.edu.au
        </a><br>
        Webpage:
        <a href="https://profiles.sydney.edu.au/ben.chen"
           target="_blank"
           rel="noopener noreferrer">
            https://profiles.sydney.edu.au/ben.chen
        </a><br>
        Address: Room 431, New Law Building (F10), Eastern Ave,
        The University of Sydney, NSW 2006
    </p>
    
    </body>
    </html>
    """

    #<p>
    #Please note that the data produced has been checked to avoid exposing personally identifiable information.
    #</p>

    
    # The character encoding for the email.
    CHARSET = "UTF-8"
    
    # Create a new SES resource and specify a region.
    #client = boto3.client('ses',region_name=AWS_REGION)
    
    # Try to send the email.
    try:
        #Provide the contents of the email.
        response = ses.send_email(
            Destination={
                'ToAddresses': [
                    RECIPIENT,
                ],
                #'CcAddresses': [
                    #CC_RECIPIENT,
                #]
            },
            Message={
                'Body': {
                    'Html': {
                        'Charset': CHARSET,
                        'Data': BODY_HTML,
                    },
                    #'Text': {
                        #'Charset': CHARSET,
                        #'Data': BODY_TEXT,
                    #},
                },
                'Subject': {
                    'Charset': CHARSET,
                    'Data': SUBJECT,
                },
            },
            Source=SENDER,
            # If you are not using a configuration set, comment or delete the
            # following line
            #ConfigurationSetName=CONFIGURATION_SET,
        )
    # Display an error if something goes wrong.	
    
    except ClientError as e:
        print(f'SES send failed ({type(e).__name__}).')
        raise
        
    else:
        #st.success(f"Email sent! Message ID: {response['MessageId']}.")        
        print(f"Email sent! Message ID: {response['MessageId']}.")        


# %%
#Define send error email function

def send_error_email(ULTIMATE_RECIPIENT_NAME, ULTIMATE_RECIPIENT_EMAIL, ACCESS_LINK, BATCH_CODE):
    #Based on the following upon substituting various arguments, https://docs.aws.amazon.com/ses/latest/dg/send-an-email-using-sdk-programmatically.html
    
    # Replace sender@example.com with your "From" address.
    # This address must be verified with Amazon SES.
    #SENDER = "name <email>"

    # The subject line for the email.
    SUBJECT = f"{ULTIMATE_RECIPIENT_EMAIL}"
    
    # The email body for recipients with non-HTML email clients.

    #BODY_TEXT is not in used
    BODY_TEXT = (
    
    f"Dear {ULTIMATE_RECIPIENT_NAME}\r\n\r\n"

    f"Ref: {BATCH_CODE}\r\n\r\n"
        
    "Thank you for using LawtoData. Unfortunately, it was unable to produce your requested data due to an error. My Apologies.\r\n\r\n"
    
    "Please feel free to change your search terms or questions and try the app again. Please also feel free to ask me to look into the error.\r\n\r\n"
    
    "Kind regards\r\n\r\n"
    
    "Ben\r\n\r\n\r\n\r\n"
    
    "Ben Chen | Associate Professor\r\n"
    "The University of Sydney Law School\r\n"
    " \r\n"
    "Email: ben.chen@sydney.edu.au\r\n"
    "Webpage: https://profiles.sydney.edu.au/ben.chen\r\n"
    "Address: Room 431, New Law Building (F10), Eastern Ave, The University of Sydney, NSW 2006\r\n"
    )

    #<h1>LawtoData: an Empirical Legal Research Automator</h1>

    # The HTML body of the email.
    recipient_name_html = escape(str(ULTIMATE_RECIPIENT_NAME))
    batch_code_html = escape(str(BATCH_CODE))
    BODY_HTML = f"""<html>
    <head></head>
    <body>
    <p>
    Dear {recipient_name_html}
    </p>
    <p>
    Ref: {batch_code_html}
    </p>
    <p>
    Thank you for using LawtoData. Unfortunately, it was unable to produce your requested data due to an error. My Apologies.
    </p>
    <p>
    Please feel free to change your search terms or questions and try the app again. Please also feel free to ask me to look into the error.
    </p>
    <p>
    Kind regards
    </p> 
    <p>
    Ben
    </p>   
    <p>
    </p>   
    <p>
    <b>Ben Chen</b> | Associate Professor
    <p>
    The University of Sydney Law School
    </p>
    <p>
    Email: ben.chen@sydney.edu.au
    </p>
    <p>
    Webpage: https://profiles.sydney.edu.au/ben.chen
    </p>
    <p>
    Address: Room 431, New Law Building (F10), Eastern Ave, The University of Sydney, NSW 2006
    </p> 
    </body>
    </html>
    """              
    
    # The character encoding for the email.
    CHARSET = "UTF-8"
    
    # Create a new SES resource and specify a region.
    #client = boto3.client('ses',region_name=AWS_REGION)
    
    # Try to send the email.
    try:
        #Provide the contents of the email.
        response = ses.send_email(
            Destination={
                'ToAddresses': [
                    RECIPIENT,
                ],
                #'CcAddresses': [
                    #CC_RECIPIENT,
                #]
            },
            Message={
                'Body': {
                    'Html': {
                        'Charset': CHARSET,
                        'Data': BODY_HTML,
                    },
                    #'Text': {
                        #'Charset': CHARSET,
                        #'Data': BODY_TEXT,
                    #},
                },
                'Subject': {
                    'Charset': CHARSET,
                    'Data': SUBJECT,
                },
            },
            Source=SENDER,
            # If you are not using a configuration set, comment or delete the
            # following line
            #ConfigurationSetName=CONFIGURATION_SET,
        )
    # Display an error if something goes wrong.	
    
    except ClientError as e:
        print(f'SES send failed ({type(e).__name__}).')
        raise
        
    else:
        st.success(f"Email sent! Message ID: {response['MessageId']}.")        
        print(f"Email sent! Message ID: {response['MessageId']}.")        


# %% [markdown]
# # Process queued requests, retrieve results and send notifications

# %%
def run_batch_worker():
    with worker_lock() as acquired:
        if not acquired:
            st.warning('Another BATCH_GET worker holds the S3 lock. No requests processed.')
            print('Another BATCH_GET worker holds the S3 lock.')
            return

        st.subheader('Load records')
        #Assign persistent IDs to legacy rows and new submissions on first sight.
        all_df_masters = aws_df_update_atomic(ensure_submission_ids)

        st.subheader('Scrape judgments and submit as batches to GPT')
        queued = all_df_masters[all_df_masters['status'].eq('to_process')]
        if queued.empty:
            st.warning('No requests need to be submitted.')
        for _, row in queued.iterrows():
            submission_id = row['submission_id']
            #Persist the claim BEFORE contacting GPT. An interruption must not
            #cause automatic resubmission of a potentially billable request.
            update_submission(submission_id, status='submitting', worker_error='')
            try:
                request_key(row)  #Validate selection before scraping or submitting.
                df_master = master_for_request(row)
                model, temperature, reasoning_effort = request_settings(row)
                df_master.loc[0, 'gpt_model'] = model
                df_master['temperature'] = temperature
                df_master['reasoning_effort'] = reasoning_effort
            except Exception as error:
                msg = report_error(submission_id, 'submission settings', error)
                update_submission(submission_id, status='error', worker_error=msg, **clear_credentials())
                continue
            try:
                result = gpt_batch_input_submit(df_master.loc[0, 'jurisdiction_page'], df_master)
                batch_record = result['batch_record']
                batch_id = batch_record.id
                input_file_id = batch_record.input_file_id
                status = batch_record.status
            except Exception as error:
                #An API timeout may mean OpenAI accepted the submission. Do not
                #automatically try again or discard the key before review.
                msg = report_error(submission_id, 'submission', error)
                update_submission(submission_id, status='submission_review', worker_error=msg)
                continue
            #Persist the identifiers even if the individual CSV upload fails.
            update_submission(submission_id, batch_id=batch_id, input_file_id=input_file_id,
                              gpt_batch_status=status, gpt_model=model,
                              temperature=temperature, reasoning_effort=reasoning_effort)
            try:
                write_individual(batch_id, result['df_individual'])
            except Exception as error:
                msg = report_error(submission_id, 'source CSV upload', error)
                update_submission(submission_id, status='submission_review', worker_error=msg)
                continue
            #Do not mark completed until answers have been saved; this also
            #handles batches that become terminal unusually quickly.
            update_submission(submission_id, status='validating', worker_error='')
            st.success(f'{batch_id} submitted to GPT and source data saved online.')

        st.subheader('Retrieve GPT output and append to judgment or file data')
        all_df_masters = aws_df_update_atomic(ensure_submission_ids)
        #Include expired/cancelled records left by earlier workers. Only retry
        #pending records, not already published results or known failures.
        pending = all_df_masters[all_df_masters['status'].isin(PENDING_STATUSES | {'expired', 'cancelled'})]
        if pending.empty:
            st.warning('No batches are pending retrieval.')
        for _, row in pending.iterrows():
            submission_id = row['submission_id']
            batch_id = row.get('batch_id', '')
            try:
                api_key = request_key(row)
                client = get_openai_client(api_key=api_key)
                batch_record = client.batches.retrieve(batch_id)
                status = batch_record.status
                output_file_id = batch_record.output_file_id or ''
                error_file_id = getattr(batch_record, 'error_file_id', None) or ''
                fields = {'gpt_batch_status': status, 'output_file_id': output_file_id,
                          'error_file_id': error_file_id, 'worker_error': ''}
                if status in PENDING_STATUSES:
                    update_submission(submission_id, status=status, **fields)
                    st.info(f'{batch_id}: status == {status}.')
                    continue
                if status not in TERMINAL_STATUSES:
                    raise ValueError('Unknown batch status.')
                if status == 'failed' or (status in ('expired', 'cancelled') and not output_file_id):
                    update_submission(submission_id, status='failed', **fields, **clear_credentials())
                    continue
                if not output_file_id:
                    raise ValueError('Terminal batch has no output file.')
                #Keep local status pending until the final CSV has been written.
                #If retrieval or S3 upload fails, the next run can retry it.
                df_individual = read_individual_for_processing(batch_id, output_file_id)
                if df_individual is not None:
                    records = read_batch_lines(client, output_file_id)
                    records += read_batch_lines(client, error_file_id)
                    df_individual = append_batch_answers(df_individual, records, row, api_key)
                    write_individual(batch_id, df_individual, output_file_id=output_file_id)
                #Use completed for downloadable partial output, retain the actual
                #OpenAI terminal status separately for administrators.
                update_submission(submission_id, status='completed', **fields, **clear_credentials())
                st.success(f'{batch_id}: GPT output saved online ({status}).')
            except Exception as error:
                msg = report_error(submission_id, 'retrieval or result saving', error)
                update_submission(submission_id, worker_error=msg)
                #Do not erase credentials or mark a transient failure as final.

        st.subheader('Send notification emails')
        all_df_masters = aws_df_update_atomic(ensure_submission_ids)
        email_rows = all_df_masters[all_df_masters['status'].isin({'completed', 'error', 'failed'})]
        email_rows = email_rows[~email_rows['sent_to_user'].map(is_true)]
        if email_rows.empty:
            st.warning('No emails need to be sent.')
        for _, row in email_rows.iterrows():
            submission_id = row['submission_id']
            status = row['status']
            batch_id = row.get('batch_id', '')
            name = row.get('Your name', '') or 'anonymous user'
            email = row.get('Your email address', '')
            try:
                notify = send_email if status == 'completed' else send_error_email
                notify(ULTIMATE_RECIPIENT_NAME=name, ULTIMATE_RECIPIENT_EMAIL=email,
                       ACCESS_LINK='https://lawtodata.streamlit.app/BATCH', BATCH_CODE=batch_id)
            except Exception as error:
                report_error(submission_id, 'notification', error)
                continue
            #Persist independently of status, immediately after SES succeeds.
            update_submission(submission_id, sent_to_user=1)
            st.success(f'{submission_id}: notification sent.')

        st.subheader('Finish')
        st.success('Batch worker finished. All master updates were conditional writes.')
        reviews, _ = read_csv(MASTER_KEY)
        review_count = reviews['status'].isin({'submitting', 'submission_review'}).sum()
        if review_count:
            st.warning(f'{review_count} submission(s) require manual review before any resubmission.')
            print(f'{review_count} submission(s) require manual review before any resubmission.')


#Execute all side effects inside the lock's try/finally scope.
run_batch_worker()

