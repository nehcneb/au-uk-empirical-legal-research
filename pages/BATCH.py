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

# %% [markdown] editable=true slideshow={"slide_type": ""}
# # Preliminaries

# %% editable=true slideshow={"slide_type": ""}
#Preliminary modules
#import base64 
import json
import pandas as pd
#import shutil
import numpy as np
import re
import datetime
from datetime import date
from dateutil import parser
#from dateutil.relativedelta import *
from datetime import datetime, timedelta
#import sys
import pause
#import requests
#from bs4 import BeautifulSoup, SoupStrainer
#import httplib2
#from urllib.request import urlretrieve
import os
#import pypdf
import io
from io import BytesIO
from io import StringIO
#import copy

#Streamlit
import streamlit as st
#from streamlit_gsheets import GSheetsConnection
#from streamlit.components.v1 import html
#import streamlit_ext as ste
from streamlit_extras.stylable_container import stylable_container

#OpenAI
#import openai
#import tiktoken

#aws
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

#Google
#from google.oauth2 import service_account

#Excel
from pyxlsb import open_workbook as open_xlsb


# %%
#Title of webpage
st.set_page_config(
   page_title="LawtoData: An Empirical Legal Research Automator",
   page_icon="🧊",
   layout="centered",
   initial_sidebar_state="collapsed",
)

# %%
#Import functions and variables
from functions.common_functions import convert_df_to_json, convert_df_to_csv, convert_df_to_excel, today_in_nums, spinner_text, download_buttons, get_aws_s3, aws_df_get, aws_df_put
from functions.common_functions import read_batch_master, modify_batch_master, batch_worker_lock, batch_s3_read, download_buttons_unfragmented



# %%
#Initialise page-specific state; do not overwrite another page's df_master or df_individual.
#Remove the old session-wide master CSV (which contains other users' credentials).
st.session_state.pop('all_df_masters', None)
st.session_state.setdefault('batch_lookup', None)
st.session_state.setdefault('batch_deleted_receipt', None)


# %%
#Define function to check if email matches with batch_id
#Always call with a freshly read master, not a session-cached copy.
def matching_batch_row(df, email, batch_id):
    if not isinstance(email, str) or not email.strip() or not isinstance(batch_id, str) or not batch_id.strip():
        return None
    if not {'batch_id', 'Your email address', 'status'}.issubset(df.columns):
        return None
    matches = df[df['batch_id'].eq(batch_id.strip())]
    if len(matches) != 1:
        return None
    row = matches.iloc[0]
    if str(row['Your email address']).strip().casefold() != email.strip().casefold():
        return None
    if row['status'] == 'deleted':
        return None
    return row.copy()


def check_email_batch_id(df, email, batch_id):
    return matching_batch_row(df, email, batch_id) is not None


def fresh_batch_row(email, batch_id):
    master, _ = read_batch_master(s3_resource, allow_missing=True)
    return matching_batch_row(master, email, batch_id)


#Only final local statuses can be deleted. 'deleting' is retryable after an interrupted delete.
DELETABLE_STATUSES = {'completed', 'failed', 'error', 'deleting'}


def change_deletion_status(df, email, batch_id, final=False):
    row = matching_batch_row(df, email, batch_id)
    if row is None or row['status'] not in DELETABLE_STATUSES:
        raise ValueError('Batch is unavailable for deletion.')
    index = df.index[df['batch_id'].eq(batch_id.strip())][0]
    if final:
        if row['status'] != 'deleting':
            raise ValueError('Batch was not marked for deletion.')
        #Keep the existing audit identifiers, including the new persistent ID.
        keep = {'submission_time', 'submission_id', 'batch_id', 'input_file_id', 'output_file_id', 'sent_to_user'}
        for col in df.columns:
            if col not in keep:
                df.at[index, col] = ''
        df.at[index, 'status'] = 'deleted'
    else:
        df.at[index, 'status'] = 'deleting'
    return df


def delete_batch_data(s3_resource, email, batch_id):
    #Use exactly the same lock as BATCH_GET so it cannot recreate deleted data.
    with batch_worker_lock(s3_resource) as acquired:
        if not acquired:
            return False
        #Re-authorise on every conditional-write retry. Do not delete in-progress batches.
        modify_batch_master(s3_resource, lambda df: change_deletion_status(df, email, batch_id))
        #Hide the record from downloads before removing the object. A failure leaves
        #status 'deleting', so the authenticated user can retry safely.
        s3_resource.Object('lawtodata', f'{batch_id.strip()}.csv').delete()
        modify_batch_master(s3_resource, lambda df: change_deletion_status(df, email, batch_id, final=True))
        return True



# %%
#For deleting data and record from aws
@st.dialog("Please confirm")
def delete_all():
    if not (batch_id_entry.strip() and email_entry.strip()):
        st.warning('Please enter your nominated email address and access code.')
        return
    try:
        row = fresh_batch_row(email_entry, batch_id_entry)
    except Exception as error:
        print(f'Batch access check failed ({type(error).__name__}).')
        st.error('The requested data cannot be checked at present. Please try again.')
        return
    if row is None:
        st.error('Your nominated email address or access code is not correct, or the requested data cannot be found.')
        return
    if row['status'] not in DELETABLE_STATUSES:
        st.warning('This batch is still being processed or requires review. Please wait until processing is finished before deleting it.')
        return
    st.write('Are you sure you want to delete your data? If you do so, **there is no going back**. Your search terms, questions for GPT, and all other entries to obtain the data will also be deleted.')
    confirm_deletion_entry = st.text_input(label="Type 'yes' in lower case to delete your data.")
    if st.button('CONFIRM'):
        if confirm_deletion_entry != 'yes':
            st.warning("Please type 'yes' to confirm, or close this window if you do not want to delete the requested data.")
            return
        with st.spinner('Deleting your data...'):
            try:
                deleted = delete_batch_data(s3_resource, email_entry, batch_id_entry)
            except Exception as error:
                print(f'Batch deletion failed ({type(error).__name__}).')
                st.error('Deletion could not be confirmed. Please try again or contact the developer.')
                return
            if not deleted:
                st.warning('The batch worker is running. Please try deleting your data again later.')
                return
        st.session_state['batch_lookup'] = None
        st.session_state['batch_deleted_receipt'] = (email_entry.strip().casefold(), batch_id_entry.strip())
        #Clear legacy result state only when it actually belongs to this batch.
        legacy_master = st.session_state.get('df_master')
        if isinstance(legacy_master, pd.DataFrame) and not legacy_master.empty and 'batch_id' in legacy_master and str(legacy_master.iloc[0]['batch_id']) == batch_id_entry.strip():
            st.session_state.pop('df_individual', None)
            st.session_state.pop('df_master', None)
        st.rerun()



# %%
#Initiate aws_s3. Read the master only when checking access or updating a record.
s3_resource = get_aws_s3()



# %% [markdown]
# # Streamlit page

# %%
st.title(":blue[LawtoData]")

st.subheader("An Empirical Legal Research Automator")

st.write('Thank you for using *LawtoData*! Please enter your nominated email address and access code to retrieve your requested data.')

st.write('Your access code can be found in the email notifying you of the availability of your requested data.')

#Preserve the user's existing entry defaults without copying the master CSV into session state.
previous_master = st.session_state.get('df_master', pd.DataFrame())
previous_row = previous_master.iloc[0] if not previous_master.empty else {}
email_entry = st.text_input(label='Email address', value=str(previous_row.get('Your email address', '') or ''), key='batch_email_entry')

batch_id_entry = st.text_input(label='Access code', value=str(previous_row.get('batch_id', '') or ''), key='batch_access_code')

#Retrive data button
with stylable_container(
    "green",
    css_styles="""
    button {
        background-color: #00FF00;
        color: black;
    }""",
):
    retrive_button = st.button(label = 'RETRIEVE data')

#delete data button
if st.button(label='DELETE data', type='primary'):
    
    delete_all()



# %% [markdown]
# # Retrieve

# %%
#Retrieve data only for the current authorised email/access-code pair.
lookup = (email_entry.strip().casefold(), batch_id_entry.strip())
if st.session_state['batch_lookup'] != lookup:
    st.session_state['batch_lookup'] = None
if retrive_button:
    st.session_state['batch_deleted_receipt'] = None
    if not all(lookup):
        st.warning('Please enter your nominated email address and access code.')
    else:
        st.session_state['batch_lookup'] = lookup


# %% [markdown]
# # Status reports

# %%
if st.session_state['batch_deleted_receipt'] == lookup and all(lookup):
    st.info('Your data has been deleted.')


# %%
if st.session_state['batch_lookup'] == lookup and all(lookup):
    with st.spinner('Retrieving your data...'):
        try:
            #Read fresh on every rerun, including download-button reruns.
            row = fresh_batch_row(email_entry, batch_id_entry)
            if row is None:
                st.session_state['batch_lookup'] = None
                st.error('Your nominated email address or access code is not correct, or the requested data cannot be found.')
            elif row['status'] == 'completed':
                raw, _ = batch_s3_read(s3_resource, f'{batch_id_entry.strip()}.csv')
                df_individual = pd.read_csv(BytesIO(raw), index_col=0, dtype=str, keep_default_na=False)
                #Recheck after reading in case deletion started during retrieval.
                latest = fresh_batch_row(email_entry, batch_id_entry)
                if latest is None or latest['status'] != 'completed':
                    st.warning('The requested data is no longer available.')
                elif df_individual.empty:
                    st.warning('The batch has no downloadable results.')
                else:
                    #Do not copy credentials or internal worker fields to the page state or entry downloads.
                    df_master_to_show = latest.to_frame().T.reset_index(drop=True)
                    df_master_to_show = df_master_to_show.drop(columns=['Your GPT API key', 'CourtListener API token', 'worker_error', 'submission_id'], errors='ignore')
                    download_buttons_unfragmented(df_master=df_master_to_show, df_individual=df_individual)
                    download_buttons_unfragmented(df_master=df_master_to_show.dropna(axis=1, how='all'), df_individual=[], saving=True)
            elif row['status'] == 'deleting':
                st.warning('Deletion is in progress or was interrupted. Use DELETE data to retry.')
            elif row['status'] in ('failed', 'error'):
                st.warning('This batch did not complete successfully. Please contact the developer if you need assistance.')
            elif row['status'] in ('submitting', 'submission_review'):
                st.warning('This batch requires manual review. Please contact the developer.')
            else:
                st.info('Your batch is not ready for download yet.')
        except Exception as error:
            print(f'Batch retrieval failed ({type(error).__name__}).')
            st.error('The requested data cannot be retrieved at present. Please try again.')


