# ---
# jupyter:
#   jupytext:
#     formats: ipynb,py:percent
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
import base64 
import json
import pandas as pd
import shutil
import numpy as np
import re
import datetime
from datetime import date
from datetime import datetime
from dateutil import parser
#from dateutil.relativedelta import *
from datetime import timedelta
import sys
import pause
import os
import io
import math
from math import ceil
import traceback
from uuid import uuid4

#Conversion to text
import pymupdf
#import pymupdf4llm
from io import StringIO
from io import BytesIO
import pdf2image
from pdf2image.exceptions import PDFPopplerTimeoutError
from PIL import Image, ImageOps
import pytesseract
import mammoth

#Streamlit
import streamlit as st
#from streamlit_gsheets import GSheetsConnection
from streamlit.components.v1 import html
#import streamlit_ext as ste
from streamlit_extras.stylable_container import stylable_container

#OpenAI
import tiktoken

#aws
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

#Google
#from google.oauth2 import service_account

#Excel
from pyxlsb import open_workbook as open_xlsb


# %%
#Import functions
from functions.common_functions import own_account_allowed, pop_judgment, convert_df_to_json, convert_df_to_csv, convert_df_to_excel, str_to_int, str_to_int_page, save_input, send_notification_email, get_aws_s3, aws_df_get, aws_df_put
#Import variables
from functions.common_functions import today_in_nums, errors_list, scraper_pause_mean, default_judgment_counter_bound, default_page_bound, truncation_note, spinner_text, search_error_display
from functions.common_functions import check_questions_answers, claim_own_submission, update_own_submission



# %%
#Page bound

default_page_bound = 100

print(f"\nThe maximum number of pages per file is {default_page_bound}.")

#if 'page_bound' not in st.session_state:
    #st.session_state['page_bound'] = default_page_bound

#Default file counter bound

default_file_counter_bound = default_judgment_counter_bound

#if 'file_counter_bound' not in st.session_state:
    #st.session_state['file_counter_bound'] = default_file_counter_bound

print(f"The default number of files to scrape per request is capped at {default_file_counter_bound}.\n")

# %% [markdown]
# # Functions for Own Files

# %%
file_error_note = 'This app was unable to scrape text from this file. This file was not sent to GPT.'

# %%
#File types and languages for processing
doc_types = ["pdf", "txt", 'docx', "xps", "epub", "mobi", 'cs', 'xml', 'html', 'json'] #"fb2", "cbz", "svg",
image_types = ["pdf", "jpg", "jpeg", "png", "bmp", "gif", "tiff"] #, "pnm", "pgm", "pbm", "ppm", "pam", "jxr", "jpx", "jp2", "psd"]
languages_dict = {
    'English': 'eng',
    'English, Middle (1100-1500)': 'enm',
    'Latin': 'lat',
    'Chinese - Simplified': 'chi_sim',
    'Chinese - Traditional': 'chi_tra',
    'French': 'fra',
    'German': 'deu',
    'Hindi': 'hin',
    'Italian': 'ita',
    'Japanese': 'jpn',
    'Korean': 'kor',
    'Portuguese': 'por',
    'Russian': 'rus',
    'Spanish; Castilian': 'spa',
    'Arabic': 'ara',
}

languages_list = list(languages_dict.keys())

#languages_words = ', '.join(languages_list)


# %%
def normalise_page_bound(page_bound, document_length):
    """
    Convert page_bound into a safe number of pages to extract.

    None or an invalid value means that all pages will be extracted.
    Negative values are treated as zero.
    Values greater than the document length are capped at that length.
    """

    if page_bound is None:
        return document_length

    try:
        page_bound = int(page_bound)
    except (TypeError, ValueError):
        return document_length

    return min(document_length, max(0, page_bound))


# %%
#@st.cache_data(show_spinner=False)
def doc_to_text(uploaded_doc, language, page_bound):
    """
    Convert an uploaded document into document metadata and page-level text.

    The returned 'extracted_text' value is a string with this structure:

        "[{'page': 1, 'text': 'Text on page 1'}, ...]"

    Parameters
    ----------
    uploaded_doc:
        Uploaded file object with a .name attribute and .getvalue() method.
    language:
        User-selected language value.
    page_bound:
        Maximum number of pages to extract. If None or invalid, all pages
        are extracted.

    Returns
    -------
    dict
        Document metadata and extracted page-level text.
    """

    file_triple = {
        "File name": "",
        "Language choice": language,
        "Page length": 0,
        "extracted_text": "",
    }

    doc = None

    try:
        # Get and validate the file name
        file_name = getattr(uploaded_doc, "name", "")

        if not file_name:
            raise ValueError("The uploaded file does not have a file name.")

        file_triple["File name"] = file_name

        # Get and validate the uploaded file data
        bytes_data = uploaded_doc.getvalue()

        if not bytes_data:
            raise ValueError("Uploaded file contains no readable bytes.")

        # Get the file extension safely
        if "." not in file_name:
            raise ValueError("The uploaded file does not have a file extension.")

        extension = file_name.rsplit(".", 1)[-1].lower()

        # Each item will have:
        # {"page": page_number, "text": text_on_that_page}
        page_records = []

        # Handle Word documents
        if extension == "docx":
            # DOCX files do not have stable page boundaries unless they are
            # processed using a layout-rendering engine. Treat the document
            # as one logical page.
            result = mammoth.extract_raw_text(BytesIO(bytes_data))
            document_text = result.value or ""

            file_triple["Page length"] = 1

            # Respect a page_bound of 0
            max_doc_number = normalise_page_bound(
                page_bound=page_bound,
                document_length=1,
            )

            if max_doc_number > 0:
                page_records.append(
                    {
                        "page": 1,
                        "text": document_text,
                    }
                )

        else:
            # Text-like formats
            if extension in {"txt", "cs", "xml", "html", "json"}:
                doc = pymupdf.open(
                    stream=bytes_data,
                    filetype="txt",
                )

            # PDF and other formats supported by PyMuPDF
            else:
                doc = pymupdf.open(
                    stream=bytes_data,
                )

            document_length = len(doc)
            file_triple["Page length"] = document_length

            max_doc_number = normalise_page_bound(
                page_bound=page_bound,
                document_length=document_length,
            )

            # Extract text page by page
            for page_index in range(max_doc_number):
                page = doc.load_page(page_index)
                page_text = page.get_text() or ""

                page_records.append(
                    {
                        "page": page_index + 1,
                        "text": page_text,
                    }
                )

        # repr() converts the list of dictionaries into a string using
        # Python-style single quotes, matching the requested format.
        file_triple["extracted_text"] = (repr(page_records)
                                         if any(p["text"].strip() for p in page_records) else "")

    except Exception as error:
        print(
            f"{file_triple['File name'] or 'Unknown file'}: "
            "failed to get text"
        )
        print(error)

        #Return empty text so GPT skips the failed file
        file_triple["extracted_text"] = ""

    finally:
        # Ensure the PyMuPDF document is closed even if extraction fails
        if doc is not None:
            doc.close()

    return file_triple



# %%
#@st.cache_data(show_spinner=False)
def image_to_text(uploaded_image, language, page_bound):
    """
    Extract page-level text from an uploaded image or image-based PDF.

    The returned 'extracted_text' value is a string with this structure:

        "[{'page': 1, 'text': 'Text from page 1'}, ...]"

    Parameters
    ----------
    uploaded_image:
        Uploaded file object with a .name attribute and a .read() method.

    language:
        User-selected language. It must be a key in languages_dict.

    page_bound:
        Maximum number of pages or images to process. If None or invalid,
        all available pages are processed.

    Returns
    -------
    dict
        File metadata and page-level OCR text.
    """

    file_triple = {
        "File name": "",
        "Language choice": language,
        "Page length": 0,
        "extracted_text": "",
    }

    images = []

    try:
        # Get and validate the file name
        file_name = getattr(uploaded_image, "name", "")

        if not file_name:
            raise ValueError("The uploaded file does not have a file name.")

        file_triple["File name"] = file_name

        # Reset the stream position if the file has already been read
        try:
            uploaded_image.seek(0)
        except (AttributeError, OSError):
            pass

        # Get and validate the file data
        bytes_data = uploaded_image.read()

        if not bytes_data:
            raise ValueError("Uploaded file contains no readable bytes.")

        # Get the file extension safely
        if "." not in file_name:
            raise ValueError(
                "The uploaded file does not have a file extension."
            )

        extension = file_name.rsplit(".", 1)[-1].lower()

        # Validate the selected OCR language
        if language not in languages_dict:
            raise ValueError(
                f"Unsupported OCR language selection: {language}"
            )

        tesseract_language = languages_dict[language]

        # Convert the uploaded file into one or more PIL images
        if extension == "pdf":
            try:
                images = pdf2image.convert_from_bytes(
                    bytes_data,
                    timeout=30,
                )

            except PDFPopplerTimeoutError as error:
                raise RuntimeError(
                    f"PDF conversion timed out: {error}"
                ) from error

        else:
            with Image.open(BytesIO(bytes_data)) as source_image:
                # Some image formats, such as TIFF and GIF, can contain
                # multiple frames. Treat each frame as a separate page.
                number_of_frames = getattr(source_image, "n_frames", 1)

                for frame_index in range(number_of_frames):
                    source_image.seek(frame_index)

                    # Copy each frame because the source file is closed
                    # when the with block ends.
                    images.append(source_image.copy())

        # Record the total number of pages before applying page_bound
        file_triple["Page length"] = len(images)

        max_images_number = normalise_page_bound(
            page_bound=page_bound,
            document_length=len(images),
        )

        # Each successful page will have:
        # {"page": page_number, "text": OCR_text}
        page_records = []

        for page_index in range(max_images_number):
            image = images[page_index]

            try:
                # Apply EXIF orientation, if available, and convert the
                # image to RGB for consistent OCR processing.
                prepared_image = ImageOps.exif_transpose(image).convert("RGB")

                page_text = pytesseract.image_to_string(
                    prepared_image,
                    lang=tesseract_language,
                    timeout=30,
                ) or ""

                page_records.append(
                    {
                        "page": page_index + 1,
                        "text": page_text,
                    }
                )

            except RuntimeError as error:
                print(
                    f"pytesseract error on "
                    f"{file_triple['File name']}, "
                    f"page {page_index + 1}: {error}."
                )

                # Preserve the page number even if OCR fails, so the
                # resulting page sequence remains consistent.
                page_records.append(
                    {
                        "page": page_index + 1,
                        "text": "",
                    }
                )

            finally:
                # Close the temporary converted image
                if "prepared_image" in locals():
                    prepared_image.close()
                    del prepared_image

        # Convert the list of dictionaries into a Python-style string.
        # repr() uses single quotes, matching the requested format.
        file_triple["extracted_text"] = (repr(page_records)
                                         if any(p["text"].strip() for p in page_records) else "")

    except Exception as error:
        print(
            f"{file_triple['File name'] or 'Unknown file'}: "
            "failed to get text"
        )
        print(error)

        #Return empty text so GPT skips the failed file
        file_triple["extracted_text"] = ""

    finally:
        # Release all PIL image resources
        for image in images:
            try:
                image.close()
            except Exception:
                pass

    return file_triple



# %% [markdown]
# # GPT functions and parameters

# %%
#Import functions
from functions.gpt_functions import GPT_label_dict, is_api_key_valid, gpt_input_cost, gpt_output_cost, tokens_cap, max_output, num_tokens_from_string, gpt_batch_input, engage_GPT_json, GPT_questions_check
#Import variables
from functions.gpt_functions import questions_check_system_instruction, basic_model#, flagship_model
from functions.gpt_functions import api_key_from_master, use_openai_api_key, GPT_str_json_check, check_string_system_instruction



# %%
#Define system role content for GPT
role_content_own = """You are a legal research assistant helping an academic researcher to answer questions about a file. The file may be a document or an image. You will be provided with the file. 
You must answer the questions based only on information contained in the file. Where your answers come from a part of the file, you must include a reference to that part of the file. You must also explain the reasoning, assumptions, and any external knowledge used for your answers.
If you cannot answer the questions based on the file, do not make up information, but instead write "answer not found"."""

#Respond in JSON form. In your response, produce as many keys as you need. 


# %%
#Obtain GPT output

#GPT results and batch side effects must not be cached.
def run_own(df_master, uploaded_docs, uploaded_images):
    df_master = df_master.fillna('')

    #Apply split and format functions for headnotes choice, court choice and GPT questions
     
    df_master['questions_json'] = df_master['Enter your questions for GPT'].apply(GPT_label_dict)
    
    #Create files file
    Files_file = []

    #Obtain bounds and language

    file_counter_bound = int(df_master.loc[0, 'Maximum number of files'])

    page_bound = int(df_master.loc[0,'Maximum number of pages per file'])

    language = df_master.loc[0, 'Language choice']
    
    #Convert uploaded documents to text

    file_counter = 1 

    for uploaded_doc in uploaded_docs:
        if file_counter <= file_counter_bound:
            file_triple = doc_to_text(uploaded_doc, language, page_bound)
            Files_file.append(file_triple)
            file_counter += 1

    #Convert uploaded images to text

    for uploaded_image in uploaded_images:
        if file_counter <= file_counter_bound:
            file_triple = image_to_text(uploaded_image, language, page_bound)
            Files_file.append(file_triple)
            file_counter += 1
    
    #Create and export json file with search output
    json_individual = json.dumps(Files_file, indent=2)
    
    df_individual = pd.read_json(json_individual)

    #GPT model

    #if df_master.loc[0, 'Use flagship version of GPT'] == True:
        #gpt_model = flagship_model
    #else:        
        #gpt_model = basic_model

    gpt_model = df_master.loc[0, 'gpt_model']

    temperature = df_master.loc[0, 'temperature']

    reasoning_effort = df_master.loc[0, 'reasoning_effort']
        
    #apply GPT_individual to each respondent's file spreadsheet
    
    GPT_activation = int(df_master.loc[0, 'Use GPT'])

    questions_json = df_master.loc[0, 'questions_json']

    system_instruction = df_master.loc[0, 'System instruction']
    
    #Engage GPT    
    df_updated = engage_GPT_json(questions_json = questions_json, df_example = df_master.loc[0, 'Example'], df_individual = df_individual, GPT_activation = GPT_activation, gpt_model = gpt_model, temperature = temperature, reasoning_effort = reasoning_effort, system_instruction = system_instruction)

    if (pop_judgment() > 0) and ('extracted_text' in df_updated.columns):
        df_updated.pop('extracted_text')
    
    return df_updated



# %% [markdown]
# # For vision

# %%
#Import functions
from functions.gpt_functions import get_image_dims, calculate_image_token_cost, GPT_b64_json, engage_GPT_b64_json


# %%
#@st.cache_data(show_spinner=False)
def image_to_b64_own(uploaded_image, language, page_bound):
    """
    Convert an uploaded image or PDF into a list of base64 data URLs.

    For PDFs:
        - Converts each page to JPEG.
        - Processes up to `page_bound` pages.
        - Stores one base64 string per page.

    For images:
        - Encodes the uploaded image directly.
        - Stores one base64 string.

    Returns:
        dict with file name, language, base64 list, dimensions, page count, and token cost.
    """

    file_triple = {
        'File name': '',
        'Language choice': language,
        'b64_list': [],
        'Dimensions (width, height)': [],
        'Page length': '',
        'tokens_raw': 0
    }

    try:
        # Store file name
        file_triple['File name'] = uploaded_image.name

        # Get file extension
        extension = file_triple['File name'].split('.')[-1].lower()

        # Reset stream position in case the file was read before
        try:
            uploaded_image.seek(0)
        except Exception:
            pass

        # Read uploaded file bytes
        bytes_data = uploaded_image.read()
        if not bytes_data:
            raise ValueError("Uploaded image contains no readable bytes.")

        if extension == 'pdf':
            # Convert PDF pages to PIL images
            images = pdf2image.convert_from_bytes(
                bytes_data,
                timeout=30,
                fmt="jpeg"
            )

            file_triple['Page length'] = len(images)

            # Make sure page_bound is valid
            if page_bound is None:
                max_images_number = len(images)
            else:
                max_images_number = min(len(images), int(page_bound))

            # Convert each selected PDF page to base64
            for image in images[:max_images_number]:
                output = BytesIO()

                image.save(output, format='JPEG')
                im_data = output.getvalue()

                image_data = base64.b64encode(im_data).decode('utf-8')
                data_url = f"data:image/jpeg;base64,{image_data}"

                file_triple['b64_list'].append(data_url)

        else:
            # Treat non-PDF uploads as image files
            file_triple['Page length'] = 1

            b64 = base64.b64encode(bytes_data).decode('utf-8')

            # Normalize common jpg/jpeg extension handling
            mime_extension = 'jpeg' if extension in ['jpg', 'jpeg'] else extension

            b64_to_attach = f"data:image/{mime_extension};base64,{b64}"

            file_triple['b64_list'].append(b64_to_attach)

        # Get dimensions and token cost for each base64 image
        for page_index, image_b64 in enumerate(file_triple['b64_list']):

            try:
                dimensions = get_image_dims(image_b64)
                file_triple['Dimensions (width, height)'].append(dimensions)

            except Exception as e:
                print(
                    f"Cannot obtain dimensions for "
                    f"{file_triple['File name']}, p {page_index}."
                )
                print(e)

            try:
                file_triple['tokens_raw'] += calculate_image_token_cost(
                    image_b64,
                    detail="auto"
                )

            except Exception as e:
                print(
                    f"Cannot calculate token cost for "
                    f"{file_triple['File name']}, p {page_index}."
                )
                print(e)

    except Exception as e:
        print(f"{file_triple['File name']}: failed to process uploaded file")
        print(e)

    return file_triple



# %%
#For vision

#GPT results and batch side effects must not be cached.
def batch_b64_own(df_master, uploaded_images):

    df_master = df_master.fillna('')

    #Apply split and format functions for headnotes choice, court choice and GPT questions
     
    df_master['questions_json'] = df_master['Enter your questions for GPT'].apply(GPT_label_dict)

    #Obtain bounds and language

    file_counter_bound = int(df_master.loc[0, 'Maximum number of files'])

    page_bound = int(df_master.loc[0,'Maximum number of pages per file'])

    language = df_master.loc[0, 'Language choice']
    
    #Convert uploaded documents to b64

    file_counter = 1 
    
    #Create files file
    Files_file = []

    #Convert images to b64, then send to GPT
    for uploaded_image in uploaded_images:
        if file_counter <= file_counter_bound:
            file_triple = image_to_b64_own(uploaded_image, language, page_bound)
            Files_file.append(file_triple)
            file_counter += 1

    #Create and export json file with search output
    json_individual = json.dumps(Files_file, indent=2)
    
    df_individual = pd.read_json(json_individual)

    #Instruct GPT

    GPT_activation = int(df_master.loc[0, 'Use GPT'])
    
    #GPT model

    #if df_master.loc[0, 'Use flagship version of GPT'] == True:
        #gpt_model = flagship_model
    #else:        
        #gpt_model = basic_model

    gpt_model = df_master.loc[0, 'gpt_model']

    temperature = df_master.loc[0, 'temperature']

    reasoning_effort = df_master.loc[0, 'reasoning_effort']
        
    #apply GPT_individual to each respondent's judgment spreadsheet

    questions_json = df_master.loc[0, 'questions_json']

    system_instruction = df_master.loc[0, 'System instruction']
    
    #apply GPT_individual to each respondent's file spreadsheet    
    df_updated = engage_GPT_b64_json(questions_json = questions_json, df_example = df_master.loc[0, 'Example'], df_individual = df_individual, GPT_activation = GPT_activation, gpt_model = gpt_model, temperature = temperature, reasoning_effort = reasoning_effort, system_instruction = system_instruction)
    
    #Remove redundant columns

    for column in ['tokens_raw', 'b64_list']:
        try:
            df_updated.pop(column)
        except:
            print(f"No {column} column.")

    return df_updated



# %%
#For vision

#GPT results and batch side effects must not be cached.
def run_b64_own(df_master, uploaded_images):

    df_master = df_master.fillna('')

    #Apply split and format functions for headnotes choice, court choice and GPT questions
     
    df_master['questions_json'] = df_master['Enter your questions for GPT'].apply(GPT_label_dict)

    #Obtain bounds and language

    file_counter_bound = int(df_master.loc[0, 'Maximum number of files'])

    page_bound = int(df_master.loc[0,'Maximum number of pages per file'])

    language = df_master.loc[0, 'Language choice']
    
    #Convert uploaded documents to b64

    file_counter = 1 
    
    #Create files file
    Files_file = []

    #Convert images to b64, then send to GPT
    for uploaded_image in uploaded_images:
        if file_counter <= file_counter_bound:
            file_triple = image_to_b64_own(uploaded_image, language, page_bound)
            Files_file.append(file_triple)
            file_counter += 1

    #Create and export json file with search output
    json_individual = json.dumps(Files_file, indent=2)
    
    df_individual = pd.read_json(json_individual)

    #Instruct GPT
    #GPT model

    #if df_master.loc[0, 'Use flagship version of GPT'] == True:
        #gpt_model = flagship_model
    #else:        
        #gpt_model = basic_model

    gpt_model = df_master.loc[0, 'gpt_model']

    temperature = df_master.loc[0, 'temperature']

    reasoning_effort = df_master.loc[0, 'reasoning_effort']
        
    #apply GPT_individual to each respondent's file spreadsheet
    
    GPT_activation = int(df_master.loc[0, 'Use GPT'])

    questions_json = df_master.loc[0, 'questions_json']

    system_instruction = df_master.loc[0, 'System instruction']

    #apply GPT_individual to each respondent's file spreadsheet    
    df_updated = engage_GPT_b64_json(questions_json = questions_json, df_example = df_master.loc[0, 'Example'], df_individual = df_individual, GPT_activation = GPT_activation, gpt_model = gpt_model, temperature = temperature, reasoning_effort = reasoning_effort, system_instruction = system_instruction)
    
    #Remove redundant columns

    for column in ['tokens_raw', 'b64_list']:
        try:
            df_updated.pop(column)
        except:
            print(f"No {column} column.")

    return df_updated


# %% [markdown]
# # Batch request

# %%
#Batch get GPT output

#GPT results and batch side effects must not be cached.
def prepare_own_batch(df_master, uploaded_docs, uploaded_images):
    df_master = df_master.fillna('')

    #Apply split and format functions for headnotes choice, court choice and GPT questions
     
    df_master['questions_json'] = df_master['Enter your questions for GPT'].apply(GPT_label_dict)
    
    #Create files file
    Files_file = []

    #Obtain bounds and language

    file_counter_bound = int(df_master.loc[0, 'Maximum number of files'])

    page_bound = int(df_master.loc[0,'Maximum number of pages per file'])

    #st.write(f"file_counter_bound == {file_counter_bound}, page_bound == {page_bound}")
    
    language = df_master.loc[0, 'Language choice']
    
    #Convert uploaded documents to text

    file_counter = 1

    #Decide whether to do b64
    if bool(df_master.loc[0, 'b64_enabled']) == False:
        
        for uploaded_doc in uploaded_docs:
            if file_counter <= file_counter_bound:
                file_triple = doc_to_text(uploaded_doc, language, page_bound)
                Files_file.append(file_triple)
                file_counter += 1
    
        #Convert uploaded images to text
    
        for uploaded_image in uploaded_images:
            if file_counter <= file_counter_bound:
                file_triple = image_to_text(uploaded_image, language, page_bound)
                Files_file.append(file_triple)
                file_counter += 1

    else: #bool(df_master.loc[0, 'b64']) == True:
    
        #Convert images to b64, then send to GPT
        for uploaded_image in uploaded_images:
            if file_counter <= file_counter_bound:
                file_triple = image_to_b64_own(uploaded_image, language, page_bound)
                Files_file.append(file_triple)
                file_counter += 1
    
    #Create and export json file with search output
    json_individual = json.dumps(Files_file, indent=2)
    
    df_individual = pd.read_json(json_individual)

    #Reject empty/failed inputs before attempting a billable batch submission.
    text_col = 'b64_list' if bool(df_master.loc[0, 'b64_enabled']) else 'extracted_text'
    if text_col not in df_individual or not df_individual[text_col].map(
        lambda value: isinstance(value, (str, list)) and len(value) > 0
    ).any():
        raise ValueError('No readable files or images to submit.')
    if int(df_master.loc[0, 'Use GPT']) <= 0:
        raise ValueError('GPT must be activated for batch submission.')
    return df_master, df_individual


def submit_prepared_own_batch(df_master, df_individual):
    #GPT model

    #if df_master.loc[0, 'Use flagship version of GPT'] == True:
        #gpt_model = flagship_model
    #else:        
        #gpt_model = basic_model

    gpt_model = df_master.loc[0, 'gpt_model']

    temperature = df_master.loc[0, 'temperature']

    reasoning_effort = df_master.loc[0, 'reasoning_effort']
        
    #apply GPT_individual to each respondent's file spreadsheet
    
    GPT_activation = int(df_master.loc[0, 'Use GPT'])

    questions_json = df_master.loc[0, 'questions_json']

    system_instruction = df_master.loc[0, 'System instruction']
        
    #Engage GPT
    batch_record_df_individual = gpt_batch_input(questions_json = questions_json, df_example = df_master.loc[0, 'Example'], df_individual = df_individual, GPT_activation = GPT_activation, gpt_model = gpt_model, temperature = temperature, reasoning_effort = reasoning_effort, system_instruction = system_instruction)

    #Remove before text before saving to aws
    #Never save base64 payloads; honour the existing text-retention setting.
    result_df = batch_record_df_individual['df_individual']
    for col in ['b64_list', 'judgment_b64'] + (['extracted_text'] if pop_judgment() > 0 else []):
        if col in result_df.columns:
            result_df.pop(col)

    return batch_record_df_individual


#Retain the original public function and parameters.
def batch_own(df_master, uploaded_docs, uploaded_images):
    prepared_master, df_individual = prepare_own_batch(df_master, uploaded_docs, uploaded_images)
    return submit_prepared_own_batch(prepared_master, df_individual)



# %%
#Batch function

@st.dialog("Requesting data")
def own_batch_request_function(df_master, uploaded_docs, uploaded_images):
    #Do not repeat a successful or potentially accepted submission on a dialog rerun.
    if st.session_state.get('batch_submitted', False):
        st.info('Your request has already been submitted.')
        return
    if st.session_state.get('own_submission_review'):
        st.error('A previous submission requires manual review before retrying. Please contact the developer with reference ' + st.session_state['own_submission_review'] + '.')
        return

    df_master = df_master.copy(deep=True).reset_index(drop=True)
    if not bool(df_master.loc[0, 'Use GPT']):
        st.warning("You must tick 'Use GPT'.")
        return
    try:
        request_api_key = api_key_from_master(df_master)
        if not isinstance(request_api_key, str) or not request_api_key.strip():
            raise ValueError('Missing API key.')
        own_account = str(df_master.loc[0, 'Use own account']).strip().lower() in ('true', '1', '1.0')
        if own_account and not is_api_key_valid(request_api_key):
            raise ValueError('Invalid API key.')
    except Exception:
        st.session_state['batch_ready_for_submission'] = False
        st.error('Your API key or account setting is not valid.')
        return

    #Check if valid email address entered; copy confirmed value into the actual submission.
    email = str(st.session_state.df_master.loc[0, 'Your email address']).strip()
    if '@' not in email:
        st.session_state['batch_ready_for_submission'] = False
        st.write('Please enter a valid email address to receive your requested data.')
        email = st.text_input(label='Your email address (mandatory)', value=email).strip()
        if not st.button(label='CONFIRM your email address'):
            return
        if '@' not in email:
            st.error('You must enter a valid email address to receive your requested data.')
            return
        st.session_state.df_master.loc[0, 'Your email address'] = email
    df_master.loc[0, 'Your email address'] = email
    st.session_state['batch_ready_for_submission'] = True

    with st.spinner(spinner_text):
        submission_id = str(uuid4())
        claim_attempted = False
        claimed = False
        try:
            jurisdiction_page = st.session_state.jurisdiction_page
            df_master['jurisdiction_page'] = jurisdiction_page
            df_master['submission_time'] = str(datetime.now())
            df_master['submission_id'] = submission_id
            df_master['status'] = 'submitting'
            df_master['batch_id'] = ''
            df_master['input_file_id'] = ''
            df_master['output_file_id'] = ''
            df_master['sent_to_user'] = ''
            df_master['worker_error'] = ''
            if not own_account:
                #Apply the service limit to the DataFrame actually being processed.
                df_master.loc[0, 'Maximum number of files'] = min(
                    int(df_master.loc[0, 'Maximum number of files']),
                    int(st.session_state['judgment_counter_max']))
                df_master.loc[0, 'Your GPT API key'] = ''

            gpt_model = df_master.loc[0, 'gpt_model']
            temperature = df_master.loc[0, 'temperature']
            reasoning_effort = df_master.loc[0, 'reasoning_effort']

            with use_openai_api_key(request_api_key):
                #Check both system instruction and questions, as in the revised GPT page.
                if check_questions_answers() > 0:
                    for col in ['System instruction', 'Enter your questions for GPT']:
                        checked = GPT_str_json_check(df_master.loc[0, col], gpt_model,
                                                     temperature, reasoning_effort,
                                                     check_string_system_instruction)
                        df_master.loc[0, col] = checked[0]['cleaned_text']
                prepared_master, df_individual = prepare_own_batch(df_master, uploaded_docs, uploaded_images)
                s3_resource = get_aws_s3()
                #Persist claim before any potentially billable batch creation.
                claim_attempted = True
                st.session_state['own_submission_review'] = submission_id
                claim_own_submission(s3_resource, df_master)
                claimed = True
                result = submit_prepared_own_batch(prepared_master, df_individual)

            batch_record = result['batch_record']
            batch_id = batch_record.id
            #Keep identifiers even if uploading the source spreadsheet fails.
            update_own_submission(s3_resource, submission_id, batch_id=batch_id,
                                  input_file_id=batch_record.input_file_id,
                                  gpt_batch_status=batch_record.status)
            aws_df_put(s3_resource, result['df_individual'], f'{batch_id}.csv')
            #The worker must not pick up the batch before the source CSV exists.
            update_own_submission(s3_resource, submission_id, status='validating', worker_error='')

        except Exception as error:
            #An interrupted batch create or S3 write may have succeeded remotely.
            #Do not submit again automatically; retain the claim and credentials for review.
            message = f'OWN submission failed ({type(error).__name__}).'
            if claim_attempted:
                message += f' Manual review required before retrying. Reference: {submission_id}.'
                if claimed:
                    try:
                        update_own_submission(s3_resource, submission_id, status='submission_review', worker_error=message)
                    except Exception as update_error:
                        print(f'Could not update claimed submission ({type(update_error).__name__}).')
            print(message)
            st.session_state['df_master'].loc[0, 'Maximum number of files'] = default_judgment_counter_bound
            st.session_state['batch_submitted'] = False
            st.session_state['batch_error'] = True
            st.session_state['error_msg'] = message
            st.error(message)
            return

        #Notification is separate: failure must not undo a successful submission.
        try:
            send_notification_email(ULTIMATE_RECIPIENT_NAME=df_master.loc[0, 'Your name'],
                                    ULTIMATE_RECIPIENT_EMAIL=email,
                                    jurisdiction_page=jurisdiction_page)
        except Exception as notification_error:
            print(f'Batch submitted, but administrator notification failed ({type(notification_error).__name__}).')
        st.session_state.pop('own_submission_review', None)
        st.session_state['df_master'].loc[0, 'Maximum number of files'] = default_judgment_counter_bound
        st.session_state['batch_submitted'] = True
        st.session_state['batch_error'] = False
        st.session_state['error_msg'] = ''
        st.rerun()



