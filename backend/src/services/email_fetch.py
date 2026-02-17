# backend/src/services/email_fetch.py

import os
from pathlib import Path
import requests
import json
from dotenv import load_dotenv
from bs4 import BeautifulSoup
import datetime
import logging
from typing import Optional, Tuple
from fastapi.concurrency import run_in_threadpool

# --- Configuration ---
load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

# --- Define Temp Output Directory ---
try:
    BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
    TEMP_OUTPUT_DIR = BACKEND_DIR / "output" / "temp_email_txt"
    TEMP_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    log.info(f"Temp email directory: {TEMP_OUTPUT_DIR}")
except Exception as e:
    log.error(f"Could not create temp directory {TEMP_OUTPUT_DIR}: {e}", exc_info=True)
    TEMP_OUTPUT_DIR = None

# --- Credentials & Constants ---
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REFRESH_TOKEN = os.getenv("REFRESH_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ZOHO_MAIL_BASE_URL = "https://mail.zoho.com/api/accounts"
ZOHO_OAUTH_URL = "https://accounts.zoho.com/oauth/v2/token"
DEFAULT_TARGET_FOLDER_ID = os.getenv("ZOHO_TARGET_FOLDER_ID", "3265575000000008014")


def _get_access_token() -> str:
    """Fetches a new Zoho OAuth access token."""
    if not all([CLIENT_ID, CLIENT_SECRET, REFRESH_TOKEN]):
        raise ValueError("Missing Zoho OAuth credentials.")
    data = {
        "refresh_token": REFRESH_TOKEN,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "refresh_token"
    }
    try:
        log.debug("Requesting Zoho access token...")
        response = requests.post(ZOHO_OAUTH_URL, data=data, timeout=20)
        response.raise_for_status()
        token_data = response.json()
        access_token = token_data.get("access_token")
        if access_token:
            log.info("Zoho Access Token fetched successfully.")
            return access_token
        else:
            raise ConnectionError(f"Failed to get access token from Zoho. Response: {token_data}")
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Zoho token request failed: {e}") from e
    except json.JSONDecodeError as e:
        response_text = response.text if 'response' in locals() else 'No response'
        raise ConnectionError(f"Invalid JSON from Zoho token endpoint. Error: {e}. Response: {response_text}") from e


def _get_account_id(access_token: str) -> str:
    """Fetches the primary Zoho Mail account ID."""
    headers = {"Authorization": f"Zoho-oauthtoken {access_token}"}
    url = ZOHO_MAIL_BASE_URL
    try:
        log.debug(f"Fetching Zoho account ID from {url}...")
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()
        data = response.json()
        if data.get("status", {}).get("code") == 200 and isinstance(data.get("data"), list) and data["data"]:
            account_id = data["data"][0].get("accountId")
            if account_id:
                log.info(f"Zoho Account ID fetched: {account_id}")
                return account_id
        raise ConnectionError(f"Invalid/unexpected account data structure from Zoho. Data: {data}")
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Zoho account ID request failed: {e}") from e
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as e:
        raise ConnectionError(f"Error parsing Zoho account ID response: {e}") from e


def _get_email_body(account_id: str, folder_id: str, message_id: str, access_token: str, return_html: bool = False) -> str:
    """Fetches the email body. Returns raw HTML or cleaned plain text."""
    url = f"{ZOHO_MAIL_BASE_URL}/{account_id}/folders/{folder_id}/messages/{message_id}/content"
    headers = {"Authorization": f"Zoho-oauthtoken {access_token}"}
    log.debug(f"Fetching email body from: {url}")
    try:
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()
        data = response.json()

        content_data = data.get("data", {}).get("content", "")
        if not content_data and isinstance(data.get("data"), str):
            content_data = data.get("data", "")
        if not content_data or not isinstance(content_data, str):
            log.warning("No text/HTML content found for message %s.", message_id)
            return ""

        if return_html:
            log.info(f"Returning raw HTML from email (Msg ID: {message_id}).")
            return content_data

        soup = BeautifulSoup(content_data, "html.parser")
        for tag in soup(['style', 'script', 'head', 'title', 'meta', '[document]', 'header', 'footer', 'nav']):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        cleaned_lines = [line for line in text.split('\n') if line.strip()]
        final_text = '\n'.join(cleaned_lines)
        log.info(f"Extracted ~{len(final_text)} chars from email body (Msg ID: {message_id}).")
        print(final_text)
        return final_text
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Failed to fetch email body (Msg ID: {message_id}): {e}") from e
    except json.JSONDecodeError as e:
        response_text = response.text if 'response' in locals() else 'No response'
        raise ConnectionError(f"Error decoding email body JSON (Msg ID: {message_id}). Error: {e}. Response: {response_text}") from e
    except Exception as e:
        raise RuntimeError(f"Error processing email body (Msg ID: {message_id}): {e}") from e


def _fetch_and_save_latest_email_sync(client_name: Optional[str] = None, return_html: bool = False) -> Tuple[Path, str]:
    """Fetches the latest email, saves to .txt, and returns (file path, content)."""
    log.info(f"Starting sync fetch & SAVE (Client: {client_name or 'N/A'}).")
    try:
        access_token = _get_access_token()
        account_id = _get_account_id(access_token)

        target_folder_id = DEFAULT_TARGET_FOLDER_ID
        url = f"{ZOHO_MAIL_BASE_URL}/{account_id}/messages/view"
        params = {
            "folderId": target_folder_id,
            "limit": 1
        }
        headers = {"Authorization": f"Zoho-oauthtoken {access_token}"}

        log.info(f"Fetching email list from URL: {url}")
        response = requests.get(url, headers=headers, params=params, timeout=30)

        log.debug(f"Zoho /messages/view response status: {response.status_code}")
        if response.status_code != 200:
            try:
                error_details = response.json()
                log.error(f"Zoho API error response: {json.dumps(error_details, indent=2)}")
            except json.JSONDecodeError:
                log.error(f"Zoho API error response (non-JSON): {response.text}")
        response.raise_for_status()

        data = response.json()
        emails = data.get("data", [])
        if not emails:
            raise FileNotFoundError(f"No emails found in target folder '{target_folder_id}'.")

        latest_email = emails[0]
        log.warning("Fetching first email returned by API (order might not be 'latest').")

        message_id = latest_email.get("messageId")
        folder_id = latest_email.get("folderId")
        subject = latest_email.get("subject", "N/A")
        if not message_id or not folder_id:
            raise ValueError("Incomplete email metadata.")

        log.info(f"Processing email - Subject: '{subject}', Msg ID: {message_id}")
        email_body_text = _get_email_body(account_id, folder_id, message_id, access_token, return_html=return_html)

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_client = "".join(c if c.isalnum() else '_' for c in client_name) if client_name else "general"
        txt_filename = TEMP_OUTPUT_DIR / f"email_{safe_client}_{message_id}_{timestamp}.txt"
        try:
            with open(txt_filename, "w", encoding="utf-8") as f:
                f.write(email_body_text)
            log.info(f"Saved email body to temp file: {txt_filename}")
            return txt_filename, email_body_text
        except IOError as e:
            raise RuntimeError(f"Could not save temp email file: {e}") from e

    except (ValueError, ConnectionError, FileNotFoundError, requests.exceptions.RequestException) as e:
        log.error(f"Failed sync fetch & save: {type(e).__name__}: {e}", exc_info=False)
        raise e
    except Exception as e:
        log.error(f"Unexpected error in sync fetch & save: {e}", exc_info=True)
        raise RuntimeError(f"Unexpected error during email fetch/save: {e}") from e


async def fetch_and_save_latest_email(client_name: Optional[str] = None, return_html: bool = False) -> Tuple[Path, str]:
    """Asynchronously fetches and saves the latest email. Returns (file path, content)."""
    log.info(f"Initiating async fetch & SAVE wrapper (Client: {client_name or 'N/A'}).")
    try:
        saved_file_path, content = await run_in_threadpool(_fetch_and_save_latest_email_sync, client_name=client_name, return_html=return_html)
        return saved_file_path, content
    except Exception as e:
        log.error(f"Error in async wrapper for fetch & save: {type(e).__name__}: {e}", exc_info=False)
        raise e
