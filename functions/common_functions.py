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
def own_account_allowed():
    return 1


# %%
def check_questions_answers():
    return 1


# %%
def batch_mode_allowed():
    return 1


# %%
def pop_judgment():
    return 1


# %%
def gpt_generated_example():
    return 1


# %%
def immediate_b64():

    return own_account_allowed()
    
    #return 0


# %%
def ai_allowed():
    return 0


# %%
def get_metadata():
    return False


# %%
huggingface = True
    
print(f'huggingface == {huggingface}')

# %%
#For checking whether locally. Enter part of the chosen local directory.
running_locally_dir = 'Users/Ben'

# %%
#Default judgment counter bound
default_judgment_counter_bound = 10

#Cutoff for requiring batch mode
judgment_batch_cutoff = 25 #Change this at home

#max number of judgments under batch mode
if own_account_allowed() > 0:

    judgment_batch_max = max(200, judgment_batch_cutoff)

else:
    
    judgment_batch_max = 100


# %%
#Default page bound for OWN.py
default_page_bound = 100

# %%
#Preliminaries
import datetime
from datetime import date
from dateutil import parser
#from dateutil.relativedelta import *
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
import requests
import pypdf
import os
import io
from io import BytesIO
from io import StringIO
import pause
import re
import mammoth
import sys
import html

#PDF images
import pdf2image
from PIL import Image
import pytesseract

#Excel
import openpyxl
from pyxlsb import open_workbook as open_xlsb
import xlsxwriter

#Streamlit
import streamlit as st
#from streamlit_gsheets import GSheetsConnection
#import streamlit_ext as ste

#AWS
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

# %%
current_dir = ''

try:
    current_dir = os.getcwd()
    print(f"current_dir == {current_dir}")
    
except Exception as e:
    print(f"current_dir not generated.")
    print(e)


# %% [markdown]
# # Scraper etc

# %%
#Check if string is date

#From https://stackoverflow.com/questions/25341945/check-if-string-has-date-any-format

def is_date(string, fuzzy=False):
    """
    Return whether the string can be interpreted as a date.

    :param string: str, string to check for date
    :param fuzzy: bool, ignore unknown tokens in string if True
    """
    try: 
        parser.parse(string, fuzzy=fuzzy)
        return True

    except ValueError:
        return False



# %%
def date_parser(x):

    #st.write(f"x = {x}")
    
    try:

        if isinstance(x, datetime):
            
            return x

        else:
            
            #Determine if day first or year first
            first_digits_list = re.findall(r'^\d+', str(x))

            if len(first_digits_list) > 0:

                first_digits = first_digits_list[0]

                #st.write(f"first_digits == {first_digits}")
                
                if len(first_digits) == 4:
                
                    return parser.parse(str(x), yearfirst=True)
        
                elif len(first_digits) in [1, 2]:
        
                    return parser.parse(str(x), dayfirst=True)
        
                else:
        
                    return None
            else:
                return None
    
    except Exception as e:

        #st.write(e)
        
        return None
        


# %%
#today
today_in_nums = str(datetime.now())[0:10]
today = datetime.now().strftime("%d/%m/%Y")

# %%
# Generate placeholder list of errors
errors_list = set()


# %%
#Split title and mnc from full case title

def split_title_mnc(full_title):
    s = str(full_title).strip()
    s = re.sub(r"\s+", " ", s)

    
    MNC_RE = re.compile(r"\[\d{4}\](\s+\d+)?\s+[A-Z]+\s*[A-Z]+\s+\d+\s*(\([A-Z]+\))?", re.IGNORECASE)
    
    m = MNC_RE.search(s)
    
    if not m:        
        return [full_title, full_title]

    else:
        
        mnc = m.group(0).strip()
        
        title = s.split(mnc, 1)[0].strip()
        
        return [title, mnc]


# %%
#Pause between judgment scraping
scraper_pause_mean = int(10)


# %%
#Lowerbound on length of judgment text to proccess without trying to download directly from official database, in tokens
judgment_text_lower_bound = 2000 #~1500 words


# %%
#Tidy up hyperlink
def link(x):
    
    if len(str(x)) > 0:
        
        value = '=HYPERLINK("' + str(x) + '")'
        
        return value
    
    else:
        
        return x
        


# %%
def pdf_judgment(
    url_or_path,
    url_given=True,
    headers=None,
    request_timeout=60,
):
    """
    Extract text from every page of a PDF.

    Returns:
        str: A string representation of a list of dictionaries.
    """

    if headers is None:
        headers = {"User-Agent": "whatever"}

    # If the string given is a URL
    if url_given:
        response = requests.get(
            url_or_path,
            headers=headers,
            allow_redirects=True,
            timeout=request_timeout,
        )
        response.raise_for_status()

        remote_file_bytes = io.BytesIO(response.content)
        pdfdoc_remote = pypdf.PdfReader(remote_file_bytes)

    # If the string given is a path to a PDF
    else:
        pdfdoc_remote = pypdf.PdfReader(url_or_path)

    total_pages = len(pdfdoc_remote.pages)

    if total_pages == 0:
        raise ValueError("The PDF contains no pages.")

    results = []

    # Process every page
    for page_number, page in enumerate(pdfdoc_remote.pages, start=1):
        text = page.extract_text()

        results.append({
            "page": page_number,
            "text": text,
        })

        #print(f"Processed page {page_number} of {total_pages}")

    # Explicitly return a string
    return str(results)


# %%
def pdf_image_judgment(
    url_or_path="",
    url_given=True,
    headers=None,
    conversion_timeout=300,
    ocr_timeout=60,
):
    """
    Convert every PDF page to an image and OCR every page.

    Returns:
        str: A string representation of a list of dictionaries.
    """

    if headers is None:
        headers = {"User-Agent": "whatever"}

    if url_given:
        response = requests.get(
            url_or_path,
            headers=headers,
            allow_redirects=True,
            timeout=60,
        )
        response.raise_for_status()

        images = pdf2image.convert_from_bytes(
            response.content,
            timeout=conversion_timeout,
        )
    else:
        images = pdf2image.convert_from_path(
            url_or_path,
            timeout=conversion_timeout,
        )

    if not images:
        raise ValueError(
            "The PDF contains no pages, or no pages could be converted."
        )

    results = []
    total_pages = len(images)

    for page_number, image in enumerate(images, start=1):
        text = pytesseract.image_to_string(
            image,
            timeout=ocr_timeout,
        )

        results.append({
            "page": page_number,
            "text": text,
        })

        #print(f"Processed page {page_number} of {total_pages}")

    # Explicitly return a string
    return str(results)


# %%
#Define function for judgment link containing docx
def docx_judgment(url):
    headers = {'User-Agent': 'whatever'}
    r = requests.get(url, headers=headers)
    remote_file_bytes = io.BytesIO(r.content)
    
    doc_string = mammoth.convert_to_html(remote_file_bytes).value
    
    return doc_string



# %%
def tips():
    st.markdown(""":green[**DO's**:]
- :green[Do break down complex tasks into simple sub-tasks.]
- :green[Do give clear and detailed instructions (eg specify steps required to complete a task).]
- :green[Do use the same terminology as the relevant judgments or files themselves.]
- :green[Do give exemplar answers.]
- :green[Do manually check some or all answers.]
- :green[Do revise questions to get better answers.]
- :green[Do evaluate answers on the same sample of judgments or files (ie the "training" sample).]
""")

    st.markdown(""":red[**Don'ts**:]
- :red[Don't ask questions which go beyond the relevant judgments or files themselves.]
- :red[Don't ask difficult maths questions.]
- :red[Don't skip manual evaluation.]
""")

    st.markdown(""":orange[**Maybe's**:]
- :orange[Maybe ask for reasoning.]
- :orange[Maybe re-run the same questions and manually check for inconsistency.]
""")

    st.write('Click [here](https://platform.openai.com/docs/guides/prompt-engineering) for more tips.')


# %%
def list_value_check(some_list, some_value):
    try:
        index = some_list.index(some_value)
        return index
    except:
        return None
        


# %%
#Function for changing selection menu for type on Streamlit

def dict_value_or_none(some_dict, some_key):

    if (some_key in [None, '']) or (not isinstance(some_dict, dict)):

        return None
    
    elif some_key not in some_dict.keys():
        
        return None
    
    else:

        return_value = some_dict[some_key]

        if isinstance(return_value, dict):
            
            return_value = [*return_value.keys()]
        
        return return_value
    


# %%
def list_range_check(some_list, some_string):
    selected_list = []
    try:
        raw_list = some_string.split(',')

        for item in raw_list:

            item = item.strip()
  
            if item in some_list:
                selected_list.append(item)

    except:
        if ((some_string != '') or (some_string != None)):
            print(f'List {str(some_list)} does not contain {some_string}')
 
    return selected_list



# %%
#Function for turning month or year choice to number or empty string

def month_year_to_str(x):

    if not re.search(r'\d+', str(x)):

        return ''

    else:
        
        return re.findall(r'\d+', str(x))[0]



# %%
#String to integer
def str_to_int(string):
    try:
        output = int(float(string))
        return output
    except:
        return 1


# %%
#String to integer
def str_to_int_page(string):
    try:
        output = int(float(string))
        return output
    except:
        return int(default_page_bound)


# %%
#Keys to keep while switching pages
keys_to_carry_over = ['Your name', 
                    'Your email address', 
                    'Your GPT API key', 
                    'Maximum number of judgments', 
                    'Maximum number of files',
                    'Maximum number of pages per file',
                    'Language choice',
                    'Enter your questions for GPT', 
                    'Use GPT', 
                    'Use own account', 
                    'Use flagship version of GPT', 
                      'gpt_model',
                      'temperature',
                      'reasoning_effort',
                    'System',
                    'Consent', 
                     'submission_time', 
                     'status', 
                      'jurisdiction_page', 
                      #'CourtListener API token' #US specific
                     ]


# %%
#Save jurisdiction specific input
def save_input(df_master):

    #df_master = df_master.replace({np.nan: None})

    for key in st.session_state.df_master.keys():

        if (key not in keys_to_carry_over) and key in df_master.columns:

            try:

                st.session_state.df_master.loc[0, key] = df_master.loc[0, key]

            except Exception as e:

                print(f"{key} of {type(df_master.loc[0, key])} not saved, trying to convert type of st.session_state.df_master[{key}] to 'object'.")

                try:

                    st.session_state.df_master[key] = st.session_state.df_master[key].astype('object')

                    st.session_state.df_master.at[0, key] = df_master.loc[0, key]

                    print(f"{key} of {type(df_master.loc[0, key])} now saved.")

                except Exception as e2:

                    print(f"{key} still not saved after converting type of st.session_state.df_master[{key}] to 'object'.")

                    raise


# %%
#Function to hide own token

def hide_own_token(user_token, own_token):
    if user_token:
        if user_token == own_token:
            return None
        else:
            return user_token
    else:
        return None



# %%
#Reverse hyperlink display
def reverse_link(x):
    value = str(x).replace('=HYPERLINK("', '').replace('")', '')
    return value


# %%
#Display error for scraping
#search_error_display = 'The database from which this app sources cases is not responding. Please try again in a few hours.'
search_error_display = 'Sorry, an error has occurred or there are no search results. Please change your search terms or wait a few hours, and try again.'


# %%
#Note error for scraping
search_error_note = 'Error: case/file not sent to GPT given full text was not scrapped.'


# %%
#Note truncation
truncation_note = "The full file is too long for GPT. It was (or will be) truncated if sent to GPT."

# %%
# Programmaticaly produced GPT headings
own_gpt_headings = ['Hyperlink to', 'File length in tokens', 'GPT cost estimate', 'GPT time estimate']


# %%
#Function to drop programmaticaly produced GPT headings
def drop_own_gpt_headings(df, headings_to_drop = own_gpt_headings):
    #headings_to_drop is a list of strings to drop
    #df is pandas dataframe

    try:
        columns = df.columns.tolist()
        
        for col in columns:
                
            for gpt_col in headings_to_drop:

                pattern = fr'\b{str(gpt_col)}\b'
        
                if re.search(pattern, str(col)) and (col in df.columns):
                
                    df.drop(col, axis=1, inplace = True)

    except Exception as e:

        print(f'Unable to drop headings due to error: {e}')

    return df


# %% [markdown]
# # Undectected Chromedriver

# %%
import shutil
import subprocess
import undetected_chromedriver as uc

# -----------------------------
# Cross-platform Chrome locator
# -----------------------------
def _run(cmd):
    """Return stdout (stripped) or None."""
    try:
        return subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True).strip()
    except Exception:
        return None

def find_chrome_binary():
    """
    Returns path to a Chrome/Chromium executable if found, else None.

    Priority:
      1) env var CHROME_BINARY (explicit override)
      2) common OS-specific locations
      3) PATH lookups for common binary names (esp. Linux/CI/Docker)
    """
    # 1) Explicit override for CI/Docker
    env_path = os.environ.get("CHROME_BINARY")
    if env_path and os.path.exists(env_path):
        return env_path

    platform = sys.platform.lower()

    # 2) OS-specific common locations
    candidates = []

    if platform == "darwin":
        # macOS: typical .app bundle executable paths
        candidates += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            os.path.expanduser("~/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ]

    elif platform.startswith("win"):
        # Windows: typical installation paths
        local_app = os.environ.get("LOCALAPPDATA", "")
        program_files = os.environ.get("PROGRAMFILES", "")
        program_files_x86 = os.environ.get("PROGRAMFILES(X86)", "")

        candidates += [
            os.path.join(local_app, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(program_files, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(program_files_x86, r"Google\Chrome\Application\chrome.exe"),
            # Some environments use Chromium
            os.path.join(local_app, r"Chromium\Application\chrome.exe"),
            os.path.join(program_files, r"Chromium\Application\chrome.exe"),
            os.path.join(program_files_x86, r"Chromium\Application\chrome.exe"),
        ]

    else:
        # Linux: many CI/Docker images install these packages
        # We'll mainly resolve by PATH, but keep placeholders for completeness
        candidates += [
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/snap/bin/chromium",
        ]

    for p in candidates:
        if p and os.path.exists(p):
            return p

    # 3) PATH lookup (very important on Linux/CI and some mac/win setups)
    path_names = [
        "google-chrome",
        "google-chrome-stable",
        "chrome",
        "chromium",
        "chromium-browser",
        "Google Chrome",      # sometimes resolvable on macOS via PATH
        "chrome.exe",         # windows if on PATH
    ]
    for name in path_names:
        p = shutil.which(name)
        if p:
            return p

    return None

# -----------------------------
# Cross-platform version detect
# -----------------------------
def detect_chrome_version(binary_path=None):
    """
    Returns full version like '122.0.6261.129' if found, else None.

    Strategy:
      - If binary_path is known: run '<binary> --version' and parse
      - Otherwise: locate binary and try again
      - Windows fallback: read version from registry if needed
    """
    if not binary_path:
        binary_path = find_chrome_binary()

    if binary_path:
        out = _run([binary_path, "--version"])
        if out:
            # Examples:
            # 'Google Chrome 122.0.6261.129'
            # 'Chromium 122.0.6261.94'
            m = re.search(r"(\d+\.\d+\.\d+\.\d+)", out)
            if m:
                return m.group(1)

    # Windows registry fallback (useful if binary isn't easily located)
    if sys.platform.lower().startswith("win"):
        try:
            import winreg
            reg_keys = [
                (winreg.HKEY_CURRENT_USER, r"Software\Google\Chrome\BLBeacon", "version"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\Google\Chrome\BLBeacon", "version"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Google\Chrome\BLBeacon", "version"),
            ]
            for root, path, name in reg_keys:
                try:
                    with winreg.OpenKey(root, path) as k:
                        v, _ = winreg.QueryValueEx(k, name)
                        if v:
                            return str(v).strip()
                except OSError:
                    continue
        except Exception:
            pass

    return None

def detect_chrome_major(binary_path=None):
    """Returns major version as int (e.g., 122) or None."""
    v = detect_chrome_version(binary_path=binary_path)
    if not v:
        return None
    try:
        return int(v.split(".")[0])
    except Exception:
        return None

# -----------------------------
# Your driver factory
# -----------------------------
def get_uc_driver(download_dir = os.getcwd(), headless = False, page_load_timeout = 45, use_undetected = True):
    """Create a Chrome driver with the configured download directory.

    Existing callers retain undetected_chromedriver by default. For the
    Federal Court workflow, use_undetected=False selects ordinary Selenium,
    which avoids undetected_chromedriver's repeated patcher downloads.
    Selenium Manager manages and caches the ChromeDriver when necessary.
    """
    os.makedirs(download_dir, exist_ok=True)
    chrome_bin = find_chrome_binary()
    chrome_ver = detect_chrome_version(chrome_bin) if chrome_bin else detect_chrome_version()
    chrome_major = int(chrome_ver.split(".")[0]) if chrome_ver else None

    #if chrome_bin:
        #print(f"[Chrome] Binary: {chrome_bin}")
    #else:
        #print("[Chrome] Binary not found (will rely on UC defaults / system).")

    #if chrome_ver:
        #print(f"[Chrome] Version: {chrome_ver} (major={chrome_major})")
    #else:
        #print("[Chrome] Version not detected (will rely on UC auto-detect).")

    if use_undetected:
        options = uc.ChromeOptions()
    else:
        from selenium import webdriver
        options = webdriver.ChromeOptions()

    # Return control once the DOM is ready, without waiting for every third-party script
    # (analytics, chat widget, recaptcha) to finish. Prevents "Timed out receiving message from renderer".
    options.page_load_strategy = "eager"

    # Download prefs
    prefs = {
        "download.default_directory": download_dir,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "plugins.always_open_pdf_externally": True,
    }
    options.add_experimental_option("prefs", prefs)

    # Good practice flags (CI/containers)
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-background-networking")

    #Headlessness
    if headless == True:
        options.add_argument("--headless=new")
    
    # If we found an actual binary path, set it explicitly (helps in CI)
    if chrome_bin:
        options.binary_location = chrome_bin

    if use_undetected:
        # Preserve the original behaviour for other jurisdictions.
        uc_kwargs = dict(options=options, use_subprocess=True)
        if chrome_major:
            uc_kwargs["version_main"] = chrome_major
        driver = uc.Chrome(**uc_kwargs)
        driver.implicitly_wait(15)
    else:
        # Selenium Manager uses a local cache; no UC patcher is involved.
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
        driver_path = os.environ.get("CHROMEDRIVER_PATH")
        if driver_path:
            if not os.path.isfile(driver_path):
                raise FileNotFoundError(
                    f"CHROMEDRIVER_PATH does not exist: {driver_path}"
                )
            driver = webdriver.Chrome(
                service=Service(executable_path=driver_path),
                options=options,
            )
        else:
            driver = webdriver.Chrome(options=options)
        # Explicit waits are used in the Federal Court scraper.
        driver.implicitly_wait(0)

    driver.set_page_load_timeout(page_load_timeout)
    return driver



# %% [markdown]
# # Streamlit

# %%
#Function to open url

def open_page(url: str):
    open_script = f"""
    <script type="text/javascript">
        window.open("{url}", "_blank").focus();
    </script>
    """
    st.html(open_script, unsafe_allow_javascript=True)



# %%
def clear_cache():
    
    keys = list(st.session_state.keys())
    
    for key in keys:
        st.session_state.pop(key)



# %%
def clear_cache_except_validation_df_master():
    keys = list(st.session_state.keys())
    if 'df_master' in keys:
        keys.remove('df_master')
    if 'page_from' in keys:
        keys.remove('page_from')
    if 'jurisdiction_page' in keys:
        keys.remove('jurisdiction_page')
    for key in keys:
        st.session_state.pop(key)


# %%
def streamlit_timezone():
    local_now = datetime.now().astimezone()
    time_zone = local_now.tzname()
    if time_zone in ['AEST', 'AEDT', 'ACST', 'AWST', 'BST']:
        return True
    else:
        return False


# %%
def streamlit_cloud_date_format(date):
    local_now = datetime.now().astimezone()
    time_zone = local_now.tzname()
    if time_zone in ['AEST', 'ACST', 'AWST', 'BST']:
        date_to_send = parser.parse(date, dayfirst=True).strftime("%d/%m/%Y")
    else:
        date_to_send = parser.parse(date, dayfirst=False).strftime("%m/%d/%Y")
    return date_to_send


# %%
#No results msg
no_results_msg = 'Your search terms returned 0 results. Please change your search terms and try again. \nIf this problem persists, please close this app and try again later.'

# %%
#Default spinner_text

#spinner_text = r"$\textsf{\normalsize In progress... }$"
spinner_text = 'In progress...'


# %%
#Funder
#funder_msg = "Lawtodata is partially funded by a 2022 University of Sydney Research Accelerator (SOAR) Prize and a 2023 Discovery Early Career Researcher Award (DECRA). Please kindly acknowledge this if you use your requested data to produce any research output. "

funder_msg = "I developed LawtoData to support and advance quantitative legal research. Please feel free to share this app with others if you find it useful. "

funder_msg_html = "I developed <em>LawtoData</em> to support and advance quantitative legal research. Please feel free to share this app with others if you find it useful. "


# %%
#Cost
gpt_cost_msg = r"This app uses a costly GPT service. For the default model, Ben's own experience suggests that it costs approximately USD \$0.01 (+GST) per file. The [exact cost](https://openai.com/api/pricing/) for answering a question about a file depends on the length of the question, the length of the file, and the length of the answer produced. You will be given cost estimates."


# %%
#Create function for saving responses and results
def convert_df_to_json(df):
    return df.to_json(orient = 'split', compression = 'infer', default_handler=str, indent=4)

def convert_df_to_csv(df):
   return df.to_csv(index=False).encode('utf-8')

def convert_df_to_excel(df):
    #Excel metadata
    excel_author = 'LawtoData'
    excel_description = 'A 2022 University of Sydney Research Accelerator (SOAR) Prize and a 2023 Discovery Early Career Researcher Award (DECRA) partially funded the development of LawtoData, which generated this spreadsheet.'
    output = BytesIO()
    #writer = pd.ExcelWriter(output, engine='xlsxwriter', engine_kwargs={'options': {'strings_to_urls': False}})
    writer = pd.ExcelWriter(output, engine='xlsxwriter', engine_kwargs={'options': {'strings_to_urls': False}})
    df.to_excel(writer, index=False, sheet_name='Sheet1')
    workbook = writer.book
    workbook.set_properties({"author": excel_author, "comments": excel_description})
    worksheet = writer.sheets['Sheet1']
#    format1 = workbook.add_format({'num_format': '0.00'}) 
    worksheet.set_column('A:A', None)#, format1)  
    #writer.save()
    writer._save()
    processed_data = output.getvalue()
    return processed_data


# %%
#Download entries and results
def download_buttons_unfragmented(df_master, df_individual = [], saving = False, previous = False):
    #Enable the saving argument if want to allow saving of entries
    #Enable the previous argument if want to allow saving of last produced results
    #Default df_individual is empty to ensure no buttons for downloading data is shown

    #Create a copy of df_master to avoid exposing secrets
    df_master_to_show = df_master.copy(deep = True)

    #intialise the begining of output name 
    if 'Your name' in df_master_to_show.columns:

        responses_output_name_begining = f"{str(df_master_to_show.loc[0, 'Your name'])}_{str(today_in_nums)}"

    else:
        responses_output_name_begining = f"anonymous_{str(today_in_nums)}"
    
    #For downloading entries
    if saving:

        if 'Your GPT API key' in df_master_to_show.columns:
            df_master_to_show["Your GPT API key"] = ''

        if 'CourtListener API token' in df_master_to_show.columns:
            #Essential to avoiding both default and user secrets
            df_master_to_show["CourtListener API token"] = ''

        if previous:
            
            st.warning('Looking for your entries?')
            
            previous_str = 'your last produced '
            
        else:
            
            st.info('Your entries are now available for download.')
        
        responses_output_name = responses_output_name_begining + '_entries'
        
        xlsx = convert_df_to_excel(df_master_to_show)
        
        st.download_button(label='DOWNLOAD your entries as an Excel spreadsheet (XLSX)',
                            data=xlsx,
                            file_name=responses_output_name + '.xlsx', 
                            mime='application/vnd.ms-excel',
                           )
    
        csv = convert_df_to_csv(df_master_to_show)
    
        st.download_button(
            label="DOWNLOAD your entries as a CSV", 
            data = csv,
            file_name=responses_output_name + '.csv', 
            mime= "text/csv", 
        )
    
        json = convert_df_to_json(df_master_to_show)
        
        st.download_button(
            label="DOWNLOAD your entries as a JSON", 
            data = json,
            file_name= responses_output_name + '.json', 
            mime= "application/json", 
        )
    
    #For downloading data
    if len(df_individual) > 0:

        #Determine whether to note previous results
        previous_str = ''
        
        if previous:
            st.info('Looking for your last produced data?')
            
            previous_str = 'last produced '
            
        else:
            
            st.success("Your data is now available for download. Thank you for using *LawtoData*!")

        #Produce output spreadsheets
        output_name = responses_output_name_begining + '_output'

        excel_xlsx = convert_df_to_excel(df_individual)
        
        st.download_button(label=f'DOWNLOAD your {previous_str}data as an Excel spreadsheet (XLSX)',
                            data=excel_xlsx,
                            file_name= output_name + '.xlsx', 
                            mime='application/vnd.ms-excel',
                           )
    
        csv_output = convert_df_to_csv(df_individual)
        
        st.download_button(
            label=f'DOWNLOAD your {previous_str}data as a CSV', 
            data = csv_output,
            file_name= output_name + '.csv', 
            mime= "text/csv", 
        )
        
        json_output = convert_df_to_json(df_individual)
        
        st.download_button(
            label=f'DOWNLOAD your {previous_str}data as a JSON', 
            data = json_output,
            file_name= output_name + '.json', 
            mime= "application/json", 
        )

        if ai_allowed() > 0:
            
            st.page_link('pages/AI.py', label=f"ANALYSE your {previous_str}data with an AI", icon = '🤔')

    #For noting a lack of data
    if ((not saving) and (len(df_individual) == 0)):
        
        st.error('Sorry, no data was produced. Please return to the previous page, check your search terms and try again.')

@st.fragment
def download_buttons(df_master, df_individual = [], saving = False, previous = False):
    return download_buttons_unfragmented(df_master, df_individual, saving, previous)



# %%
#Obtain columns with hyperlinks

def link_headings_picker(df):
    link_headings = []
    for heading in df.columns:
        if (('hyperlink' in str(heading).lower()) or (str(heading).lower() == 'uri') or (str(heading).lower() == 'url')):
            link_headings.append(heading)
    return link_headings #A list of headings with hyperlinks

def clean_link_columns(df):
        
    link_headers_list = link_headings_picker(df)

    for link_header in link_headers_list:
        if 'hyperlink' in str(link_header).lower():
            df[link_header] = df[link_header].apply(reverse_link)
        
    return df
    


# %%
#Function for preparing df for display with clickable links

def display_df(df):

    #Obtain clolumns with hyperlinks
    
    link_heading_config = {} 
    
    link_headings_list = link_headings_picker(df)
            
    for link_heading in link_headings_list:

        link_heading_config[link_heading] = st.column_config.LinkColumn()

        #If want to display "click" instead of the whole link. Problem with this: if there is an empty cell, 'click' will still be dipslayed.
        #link_heading_config[link_heading] = st.column_config.LinkColumn(display_text = 'Click')
        
        link_heading_config[link_heading] = st.column_config.LinkColumn()

    #Reverse columns with clickable links to raw uri
    df = clean_link_columns(df)

    return {'df': df, 'link_heading_config': link_heading_config}
    


# %%
#Function for preparing df for display with clickable links with st.write rather than st.dataframe

def make_anchor(url: str, label: str = "Click", new_tab: bool = True) -> str:
    # Blank / missing -> empty cell
    if pd.isna(url) or str(url).strip() == "":
        return ""

    url = str(url).strip()

    # HTML-escape to keep href safe even if url contains quotes etc.
    safe_url = html.escape(url, quote=True)
    safe_label = html.escape(label)

    target = ' target="_blank"' if new_tab else ""
    # Keep security (noopener) but avoid noreferrer to prevent "no-referrer" blocks
    rel = ' rel="noopener"' if new_tab else ""

    # Optional: send only origin as referrer (often enough for strict sites)
    refpol = ' referrerpolicy="strict-origin-when-cross-origin"'

    return f'<a href="{safe_url}"{target}{rel}{refpol}>{safe_label}</a>'

def display_df_with_custom_links(df: pd.DataFrame):
    link_cols = link_headings_picker(df)
    df = df.copy()

    for col in link_cols:
        df[col] = df[col].apply(make_anchor)

    # Render HTML table (links clickable)
    st.write(df.to_html(escape=False, index=False), unsafe_allow_html=True)



# %%
#For checking whether date entered is within allowable range

def date_range_check(date_start, date_end, date_entry):
    #All arguments are datetime objects

    try:
        if ((date_start <= date_entry) and (date_entry <= date_end)):
            return date_entry
        else:
            return None
    except:
        return None


# %%
#Excel to df with hyperlinks

def excel_to_df_w_links(uploaded_file):

    df = pd.read_excel(uploaded_file)
    
    wb = openpyxl.load_workbook(uploaded_file)
    
    sheets = wb.sheetnames
    
    ws = wb[sheets[0]]

    columns_w_links = link_headings_picker(df)

    for column in columns_w_links:
        
        column_index = list(df.columns).index(column) + 1 #Adding 1 because excel column starts with 1 not 0
        
        row_length = len(df)

        for row in range(0, row_length):
            
            row_index = row + 2 #Adding 1 because excel non-heading row starts with 2 while pandas at 0
            
            try:
	            new_cell = ws.cell(row=row_index, column=column_index).hyperlink.target
            
            except:

	            new_cell = (str(ws.cell(row=row_index, column=column_index).value))
            
            df.loc[row, column] = new_cell
            
    return df


# %%
#Function for getting a df from an uploaded spreadsheet
def uploaded_file_to_df(uploaded_file):
    
    #Get uploaded file extension
    extension = uploaded_file.name.split('.')[-1].lower()
    
    if extension == 'csv':
        df = pd.read_csv(uploaded_file)

    if extension == 'xlsx':
                
        df = excel_to_df_w_links(uploaded_file)

    if extension == 'json':
        
        df = pd.read_json(uploaded_file, convert_dates = False)

    return df
    


# %%
#Function for reporting error

def report_error(error_msg, jurisdiction_page, df_master):

    try:

        #Send me an email to let me know
        report_error_email(ULTIMATE_RECIPIENT_NAME = df_master.loc[0, 'Your name'],
                            ULTIMATE_RECIPIENT_EMAIL = df_master.loc[0, 'Your email address'],
                       jurisdiction_page = jurisdiction_page,
                       df_master = df_master,
                       error_msg = error_msg
                        )

        st.success("Thank you for reporting the error. We will look at your report as soon as possible.")

        #Clear any error
        error_msg_to_return = ''

    except Exception as e:

        print(f"Failed to send error report: {type(e).__name__}")

        st.error("Sorry, your error report could not be sent. Please try again.")

        #Retain the error so that the user can try again
        error_msg_to_return = error_msg

    return error_msg_to_return


# %% [markdown]
# # AWS

# %%
#Get credentials

#If running on AWS EC2, then '/home/ubuntu' in current_dir

#If running on Github Actions, then '/home/runner/' in current_dir

#Try local or streamlit first

try:
    
    API_key = st.secrets["openai"]["gpt_api_key"]
    
    AWS_DEFAULT_REGION=st.secrets["aws"]["AWS_DEFAULT_REGION"]
    AWS_ACCESS_KEY_ID=st.secrets["aws"]["AWS_ACCESS_KEY_ID"]
    AWS_SECRET_ACCESS_KEY=st.secrets["aws"]["AWS_SECRET_ACCESS_KEY"]
    
    SENDER = st.secrets["email_notifications"]["email_sender"]
    RECIPIENT = st.secrets["email_notifications"]["email_receiver_work"]

    court_listener_token = st.secrets["courtlistener"]["token"]

    print('Running locally or on Streamlit')
    
except:
    
    API_key = os.environ['GPT_API_KEY']

    #Must include if want to run on AWS EC2, GitHub Actions or HuggingFace
    AWS_DEFAULT_REGION = os.environ['AWS_DEFAULT_REGION']

    if '/home/ubuntu' not in current_dir:
        
        #The follwing are for running on GitHub Actions or HuggingFace. No need for AWS EC2 given relevant role permits access to S3 and SES.
        AWS_ACCESS_KEY_ID = os.environ['AWS_ACCESS_KEY_ID']
        AWS_SECRET_ACCESS_KEY = os.environ['AWS_SECRET_ACCESS_KEY']
    
    SENDER = os.environ['EMAIL_SENDER']
    RECIPIENT = os.environ['EMAIL_RECEIVER_WORK']

    court_listener_token = os.environ['COURTLISTENER_TOKEN']

    print('Running on AWS EC2, GitHub Actions or HuggingFace')


# %%
#Function for initiating aws s3

def get_aws_s3():
    
    #Initiate aws s3
    
    if '/home/ubuntu' in current_dir:
        
        #Try without credentials first, which works on AWS EC2
        s3_resource = boto3.resource('s3')
        
        print('aws s3_resource initialised without credentials.')

    else:
        
        s3_resource = boto3.resource('s3', region_name = AWS_DEFAULT_REGION, aws_access_key_id = AWS_ACCESS_KEY_ID, aws_secret_access_key = AWS_SECRET_ACCESS_KEY)
        print('aws s3_resource initialised with credentials.')
    
    return s3_resource



# %%
#Function for getting df from aws
def aws_df_get(s3_resource, df_name):
#df_name is a string of the file name of the relevant df to get from aws, WITH the extension (ie csv)
#Returns the relevant df as Pandas object if found, or an empty Pandas object only if not found

    try:

        #s3_resource = get_aws_s3()

        #Get relevant df from aws
        obj = s3_resource.Object('lawtodata', df_name).get()
        body = obj['Body']

        try:
            df = pd.read_csv(BytesIO(body.read()), index_col=0)
        finally:
            body.close()

        print(f"Successfully loaded {df_name} from aws.")

        return df

    except ClientError as e:

        if e.response['Error']['Code'] in ['NoSuchKey', '404', 'NotFound']:

            print(f"{df_name} does not exist on aws.")

            return pd.DataFrame([])

        #Do not mistake permissions or other AWS failures for missing files
        raise


# %%
#Set to True after migrating ALL writers of all_df_masters.csv to atomic S3 updates.
#While False, legacy callers still work, but unconditional master writes are unsafe.
require_atomic_master_writes = True

#Function for uploading df to aws
def aws_df_put(s3_resource, df, df_name):
#df is the Pandas object
#df_name is a string of the file name of the relevant df to upload to aws, WITH the extension (ie csv)

    #Prevent unconditional overwrites of the master batch records once enabled
    if df_name == 'all_df_masters.csv':

        if require_atomic_master_writes:
            raise RuntimeError('Use an atomic S3 update function to modify all_df_masters.csv.')

        print('WARNING: Unconditional write to all_df_masters.csv. Migrate this caller to atomic S3 updates.')

    csv_buffer = StringIO()
    df.to_csv(csv_buffer)
    s3_resource.Object('lawtodata', df_name).put(Body=csv_buffer.getvalue())

#Shared conditional read/modify/write helpers for batch records.
#The worker uses the same lock object and owner/ETag protocol.
import json
from contextlib import contextmanager
from uuid import uuid4
from time import sleep
from random import uniform
from datetime import timezone


def batch_s3_conflict(error):
    return (error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') in (409, 412)
            or error.response.get('Error', {}).get('Code') in ('ConditionalRequestConflict', 'PreconditionFailed'))


def batch_s3_missing(error):
    return error.response.get('Error', {}).get('Code') in ('NoSuchKey', '404', 'NotFound')


def batch_s3_read(s3_resource, key):
    response = s3_resource.Object('lawtodata', key).get()
    body = response['Body']
    try:
        return body.read(), response['ETag']
    finally:
        body.close()


def read_batch_master(s3_resource, allow_missing=False):
    try:
        raw, etag = batch_s3_read(s3_resource, 'all_df_masters.csv')
    except ClientError as error:
        if allow_missing and batch_s3_missing(error):
            return pd.DataFrame(), None
        raise
    #Do not coerce credentials, identifiers or literal strings such as NA.
    return pd.read_csv(BytesIO(raw), index_col=0, dtype=str, keep_default_na=False), etag


def modify_batch_master(s3_resource, change, allow_missing=False, max_attempts=8):
    #change must be a pure in-memory mutation returning the new DataFrame.
    #It may be called repeatedly; never perform API calls or send emails in it.
    obj = s3_resource.Object('lawtodata', 'all_df_masters.csv')
    for attempt in range(max_attempts):
        current, etag = read_batch_master(s3_resource, allow_missing=allow_missing)
        updated = change(current)
        condition = {'IfNoneMatch': '*'} if etag is None else {'IfMatch': etag}
        try:
            obj.put(Body=updated.to_csv().encode('utf-8'), **condition)
            return updated
        except ClientError as error:
            if not batch_s3_conflict(error) or attempt == max_attempts - 1:
                raise
            sleep(min(0.1 * 2**attempt, 2) + uniform(0, 0.1))


def claim_own_submission(s3_resource, row):
    submission_id = str(row.loc[0, 'submission_id'])
    def change(df):
        if 'submission_id' in df and df['submission_id'].eq(submission_id).any():
            #Do not allow a second execution to submit an already claimed request.
            raise RuntimeError('Submission already exists; manual review required.')
        return pd.concat([df, row], ignore_index=True)
    return modify_batch_master(s3_resource, change, allow_missing=True)


def update_own_submission(s3_resource, submission_id, **fields):
    def change(df):
        matches = df.index[df['submission_id'].eq(submission_id)]
        if len(matches) != 1 or df.at[matches[0], 'status'] not in ('submitting', 'submission_review'):
            raise RuntimeError('Submission missing, duplicated or no longer claimed.')
        for col, value in fields.items():
            if col not in df:
                df[col] = ''
            df.at[matches[0], col] = '' if value is None else str(value)
        return df
    return modify_batch_master(s3_resource, change)


@contextmanager
def batch_worker_lock(s3_resource):
    #Compatible with BATCH_GET.worker_lock; never steal a lock automatically.
    key = 'batch_get_worker.lock'
    obj = s3_resource.Object('lawtodata', key)
    owner = str(uuid4())
    payload = json.dumps({'owner': owner, 'started_at': datetime.now(timezone.utc).isoformat()}).encode()
    try:
        raw, etag = batch_s3_read(s3_resource, key)
    except ClientError as error:
        if not batch_s3_missing(error):
            raise
        condition = {'IfNoneMatch': '*'}
    else:
        if json.loads(raw).get('owner'):
            yield False
            return
        condition = {'IfMatch': etag}
    try:
        obj.put(Body=payload, **condition)
    except ClientError as error:
        if not batch_s3_conflict(error):
            raise
        yield False
        return
    try:
        yield True
    finally:
        raw, etag = batch_s3_read(s3_resource, key)
        if json.loads(raw).get('owner') == owner:
            obj.put(Body=b'{"owner": null}', IfMatch=etag)



# %%
#Get all objects from aws s3
#NOT IN USE

def get_aws_objects():
    
    #Get a list of all files on s3
    bucket = s3_resource.Bucket('lawtodata')
    
    aws_objects = []
    
    for obj in bucket.objects.all():
        key = obj.key
        body = obj.get()['Body'].read()
        key_body = {'key': key, 'body': body}
        aws_objects.append(key_body)

    return aws_objects



# %%
aws_link_expiry_days_to_say = 10
aws_link_expiry_seconds = (10 + 4)*60*60*24


# %%
#Function for generating a link to a file from aws
#Based on https://stackoverflow.com/questions/70000112/how-to-generate-s3-presigned-url-with-boto3-resource-instead-of-client
#Based on https://boto3.amazonaws.com/v1/documentation/api/latest/guide/s3-presigned-urls.html

def aws_link_to_df(s3_resource, df_name, expiration = aws_link_expiry_seconds):
    
    #df_name is a string of the file name of the relevant df to get from aws, WITH the extension (ie csv)

    try:

        #s3_resource = get_aws_s3()
        
        #Get link to relevant df from aws

        response = s3_resource.meta.client.generate_presigned_url(
            'get_object',
            Params={'Bucket': 'lawtodata', 'Key': df_name},
            ExpiresIn=expiration,
        )

        print(f"Sucessfully produced link to {df_name} from aws.")

        return response

    except ClientError as e:
        
        logging.error(e)

        print(f"Failed to produce link to {df_name} from aws due to error: {e}.")

        return None
    


# %%
#Function for using aws ses for sending emails
def get_aws_ses():
    #ses is based on the following upon substitutiong 'ses' for 's3', https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html#guide-credentials

    if '/home/ubuntu' in current_dir:
        #Try without credentials first, which works on AWS EC2. Must specify a region (unlike for S3).

        ses = boto3.client('ses', region_name = AWS_DEFAULT_REGION)

        print('aws ses initialised without credentials.')

    else:
        
        ses = boto3.client('ses',region_name = AWS_DEFAULT_REGION, aws_access_key_id = AWS_ACCESS_KEY_ID, aws_secret_access_key = AWS_SECRET_ACCESS_KEY)

        print('aws ses initialised with credentials.')
    
    return ses


# %%
#AWS email
#Define send email function

def send_notification_email(ULTIMATE_RECIPIENT_NAME, ULTIMATE_RECIPIENT_EMAIL, jurisdiction_page):

    #ses = boto3.client('ses',region_name = AWS_DEFAULT_REGION, aws_access_key_id = AWS_ACCESS_KEY_ID, aws_secret_access_key = AWS_SECRET_ACCESS_KEY)
    ses = get_aws_ses()
    
    #Based on the following upon substituting various arguments, https://docs.aws.amazon.com/ses/latest/dg/send-an-email-using-sdk-programmatically.html
    
    # Replace sender@example.com with your "From" address.
    # This address must be verified with Amazon SES.
    #SENDER = st.secrets["email_notifications"]["email_sender"]
    
    # Replace recipient@example.com with a "To" address. If your account 
    # is still in the sandbox, this address must be verified.
    #RECIPIENT = st.secrets["email_notifications"]["email_receiver_work"]
    
    # The subject line for the email.
    SUBJECT = f"LawtoData: {ULTIMATE_RECIPIENT_NAME} has requested data"
    
    BODY_TEXT = (
    
    f"{ULTIMATE_RECIPIENT_NAME} at {ULTIMATE_RECIPIENT_EMAIL} has requested data for {jurisdiction_page} via LawtoData."
    
    )
      
    # The character encoding for the email.
    CHARSET = "UTF-8"

    # Try to send the email.
    try:
        #Provide the contents of the email.
        response = ses.send_email(
            Destination={
                'ToAddresses': [
                    RECIPIENT,
                ],
            },
            Message={
                'Body': {
                    'Text': {
                        'Charset': CHARSET,
                        'Data': BODY_TEXT,
                    },
                },
                'Subject': {
                    'Charset': CHARSET,
                    'Data': SUBJECT,
                },
            },
            Source=SENDER,
        )
    # Display an error if something goes wrong.	
    except ClientError as e:
        print(e.response['Error']['Message'])
        raise
    #else:
        #print("Email sent! Message ID:"),
        #print(response['MessageId'])


# %%
#AWS email
#Define report error email function

def report_error_email(ULTIMATE_RECIPIENT_NAME, ULTIMATE_RECIPIENT_EMAIL, jurisdiction_page, df_master, error_msg):

    #ses = boto3.client('ses',region_name = AWS_DEFAULT_REGION, aws_access_key_id = AWS_ACCESS_KEY_ID, aws_secret_access_key = AWS_SECRET_ACCESS_KEY)
    ses = get_aws_ses()
    
    #Based on the following upon substituting various arguments, https://docs.aws.amazon.com/ses/latest/dg/send-an-email-using-sdk-programmatically.html
    
    # Replace sender@example.com with your "From" address.
    # This address must be verified with Amazon SES.
    #SENDER = st.secrets["email_notifications"]["email_sender"]
    
    # Replace recipient@example.com with a "To" address. If your account 
    # is still in the sandbox, this address must be verified.
    #RECIPIENT = st.secrets["email_notifications"]["email_receiver_work"]

    #Entries
    entries_string = f'jurisdiction_page: {jurisdiction_page}\r\n'

    for col in df_master.columns:
        if ('API key' not in col) and ('token' not in col):
            cell = df_master.loc[0, col]
            entries_string += f'{col}:{cell}\r\n'
    
    # The subject line for the email.
    SUBJECT = f"LawtoData: {ULTIMATE_RECIPIENT_NAME} has reported an error"
    
    BODY_TEXT = (
    
    f"{ULTIMATE_RECIPIENT_NAME} at {ULTIMATE_RECIPIENT_EMAIL} has reported an error for LawtoData.\r\n\r\n"

    f"df_master is as follows:\r\n\r\n{entries_string}"

    f"\r\n\r\nError is as follows:\r\n\r\n{error_msg}"

    )
    
    # The character encoding for the email.
    CHARSET = "UTF-8"

    # Try to send the email.
    try:
        #Provide the contents of the email.
        response = ses.send_email(
            Destination={
                'ToAddresses': [
                    RECIPIENT,
                ],
            },
            Message={
                'Body': {
                    'Text': {
                        'Charset': CHARSET,
                        'Data': BODY_TEXT,
                    },
                },
                'Subject': {
                    'Charset': CHARSET,
                    'Data': SUBJECT,
                },
            },
            Source=SENDER,
        )
    # Display an error if something goes wrong.	
    except ClientError as e:
        print(e.response['Error']['Message'])
        raise
    #else:
        #print("Email sent! Message ID:"),
        #print(response['MessageId'])

# %% [markdown]
# # [NOT IN USE] Google Sheets

# %%
#Keep record on Google sheet
#Obtain google spreadsheet       
#conn = st.connection("gsheets_nsw", type=GSheetsConnection)
#df_google = conn.read()
#df_google = df_google.fillna('')
#df_google=df_google[df_google["Processed"]!='']
#df_master["Processed"] = datetime.now()
#df_master.pop("Your GPT API key")
#df_to_update = pd.concat([df_google, df_master])
#conn.update(worksheet="CTH", data=df_to_update, )
