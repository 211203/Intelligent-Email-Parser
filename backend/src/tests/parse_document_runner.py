# parse_document_runner.py
import json
import os
import requests
import sys
from typing import Optional, List, Dict, Any, Tuple
from pathlib import Path
from datetime import datetime
import logging

# --- Setup Logging ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- Setup Project Path ---
try:
    BASE_DIR = Path(__file__).resolve().parent.parent
    if "utils" not in [d.name for d in BASE_DIR.iterdir() if d.is_dir()] or \
       "services" not in [d.name for d in BASE_DIR.iterdir() if d.is_dir()]:
        BASE_DIR = Path(__file__).resolve().parent
    sys.path.append(str(BASE_DIR))
    logging.info(f"Project base directory added to path: {BASE_DIR}")

    from utils.file_reader import extract_text_from_file
    try:
        from utils.client_keywords_loader import get_keywords_for_client
        KEYWORDS_LOADER_AVAILABLE = True
    except ImportError:
        logging.warning("Could not import 'get_keywords_for_client'. Client-specific parsing disabled.")
        KEYWORDS_LOADER_AVAILABLE = False
        def get_keywords_for_client(client_name: str) -> List[str]:
            return []

    from backend.src.services.groq_parser import parse_content_with_keywords

except ImportError as e:
    logging.error(f"Failed to import modules. Ensure 'utils' and 'services' dirs are in Python path ({BASE_DIR}). Error: {e}")
    sys.exit(1)
except Exception as e:
    logging.error(f"Unexpected error during setup: {e}")
    sys.exit(1)

# --- Constants ---
ALLOWED_EXTENSIONS = {'.html', '.htm', '.pdf', '.docx', '.txt', '.csv'}
OUTPUT_DIR = BASE_DIR / "output"

# --- Core Functions ---

def get_user_input() -> Tuple[str, Optional[str], str]:
    print("\n" + "="*50)
    print("Document Parser System (Groq API)")
    print("="*50 + "\n")

    while True:
        email = input("Enter your email address (used for output filename): ").strip()
        if "@" in email and "." in email.split("@")[-1]:
            break
        print("Invalid email format. Please enter a valid email.")

    client_name_input = input("Enter client name (optional, press Enter to skip): ").strip()
    client_name = client_name_input if client_name_input else None
    if client_name:
        logging.info(f"Client name provided: {client_name}")
    else:
        logging.info("No client name provided. Using general parsing mode.")

    while True:
        file_path_str = input(f"Enter path to file ({', '.join(sorted(ALLOWED_EXTENSIONS))}): ").strip()
        if not file_path_str:
            print("File path cannot be empty.")
            continue

        try:
            path = Path(file_path_str)
            if not path.is_file():
                print(f"Error: File not found at '{file_path_str}'.")
                continue

            if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                print(f"Error: Unsupported extension '{path.suffix}'. Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
                continue
            break
        except Exception as e:
            print(f"Error checking file path: {str(e)}")

    return email, client_name, file_path_str

def read_and_extract_file_content(file_path: str) -> str:
    logging.info(f"Extracting text from: {file_path}")
    try:
        content = extract_text_from_file(file_path)
        logging.info(f"Extracted ~{len(content)} characters.")
        if not content.strip():
            logging.warning(f"Content from {file_path} is empty or whitespace.")
        return content
    except (FileNotFoundError, ValueError, IOError, ImportError, RuntimeError) as e:
        raise RuntimeError(f"Failed to extract text from file '{Path(file_path).name}': {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error reading file '{Path(file_path).name}': {str(e)}")

def save_output(data: Dict[str, Any], email: str, file_path: str, client_name: Optional[str] = None) -> str:
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        client_prefix = client_name.lower().replace(" ", "").replace("/", "") if client_name else "general"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_email_prefix = email.split("@")[0].replace(".", "").replace(" ", "")
        original_filename_stem = Path(file_path).stem.replace(" ", "").replace(".", "")
        filename = OUTPUT_DIR / f"{client_prefix}{safe_email_prefix}{original_filename_stem}_{timestamp}.json"

        logging.info(f"Saving output to: {filename}")
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return str(filename)

    except OSError as e:
        raise RuntimeError(f"Failed to create output directory '{OUTPUT_DIR}': {str(e)}")
    except TypeError as e:
        raise RuntimeError(f"Data is not JSON serializable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Failed to save output file: {str(e)}")

# --- Main Execution ---

def main():
    try:
        email, client_name, file_path = get_user_input()

        keywords: List[str] = []
        parsing_mode = "General"
        if client_name and KEYWORDS_LOADER_AVAILABLE:
            logging.info(f"Loading keywords for client: {client_name}...")
            try:
                keywords = get_keywords_for_client(client_name)
                if keywords:
                    logging.info(f"Found {len(keywords)} keywords: {', '.join(keywords)}")
                    parsing_mode = f"Client-Specific ({client_name})"
                else:
                    logging.warning(f"No keywords found for client '{client_name}'. Using general parsing.")
            except Exception as e:
                logging.error(f"Error loading client keywords: {e}. Using general parsing.")

        elif client_name and not KEYWORDS_LOADER_AVAILABLE:
            logging.warning("Client name provided, but keyword loader unavailable. Using general parsing.")

        extracted_content = read_and_extract_file_content(file_path)
        if not extracted_content.strip():
            logging.warning("Empty content extracted. Parsing might yield limited results.")

        logging.info(f"\nParsing using Groq API in {parsing_mode} mode...")
        print("Parsing in progress...")

        try:
            parsed_data = parse_content_with_keywords(extracted_content, keywords)
            logging.info("Parsing successful.")
        except (ValueError, requests.exceptions.RequestException, RuntimeError) as e:
            logging.error(f"Groq parsing failed: {e}")
            raise

        output_path = save_output(parsed_data, email, file_path, client_name)
        print(f"\nOutput saved to: {output_path}")

        print("\n" + "="*50)
        print(f"Parsing Summary")
        print(f"  Mode:          {parsing_mode}")
        print(f"  Input File:    {Path(file_path).name}")
        print(f"  Output File:   {Path(output_path).name}")
        print(f"  Extracted Fields: {len(parsed_data)}")
        print("="*50 + "\n")

    except (RuntimeError, FileNotFoundError, ValueError, requests.exceptions.RequestException) as e:
        logging.error(f"PROCESS FAILED: {str(e)}")
        print(f"\nERROR: Processing failed. Details: {str(e)}")
    except KeyboardInterrupt:
        print("\n\nProcess interrupted by user. Exiting.")
    except Exception as e:
        logging.exception("Unexpected error occurred.")
        print(f"\nUNEXPECTED ERROR: {str(e)}")

if __name__ == "__main__":
    main()
