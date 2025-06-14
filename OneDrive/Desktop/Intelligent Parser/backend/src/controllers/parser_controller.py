# backend/src/controllers/parser_controller.py

import io
import json
import datetime
import logging
import os
from pathlib import Path
from typing import Dict, Any, Optional, List

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool
import aiofiles
import requests

log = logging.getLogger(__name__)

# --- Service and Utility Imports ---
try:
    from ..services.email_fetch import fetch_and_save_latest_email
    from ..services.groq_parser import GroqParser  # 🔁 REPLACED OllamaParser
    from ..utils.client_keywords_loader import get_keywords_for_client
    from ..utils.file_reader import read_file_content
except ImportError as e:
    log.critical(f"FATAL: Failed importing services/utils: {e}", exc_info=True)
    async def fetch_and_save_latest_email(client_name: str) -> Path: raise NotImplementedError("email_fetch")
    class GroqParser:
        def parse_content_with_keywords(self, content: str, keywords: Optional[List[str]] = None) -> Dict[str, Any]: raise NotImplementedError("groq_parser")
    def get_keywords_for_client(client_name: str) -> Optional[List[str]]: raise NotImplementedError("client_keywords_loader")
    def read_file_content(file_bytes: bytes, filename: str) -> str: raise NotImplementedError("file_reader")

router = APIRouter(
    prefix="/api/v1/parser",
    tags=["Parsing Operations"],
)

# --- Helper Functions ---
def _validate_client(client_name: Optional[str]) -> Optional[List[str]]:
    log.info(f"Validating client: {client_name}")
    if not client_name:
        log.info("No client name provided, using general parsing.")
        return None
    keywords = get_keywords_for_client(client_name)
    if keywords:
        log.info(f"Found keywords for client '{client_name}'")
        return keywords
    else:
        log.warning(f"Client '{client_name}' not found or has no keywords. Using general parsing.")
        return None

async def _parse_content(content: str, keywords: Optional[List[str]], source_description: str, identifier: str) -> Dict[str, Any]:
    log.info(f"🔍 Parsing content for: {identifier} | Mode: {'Keyword-Specific' if keywords else 'General'}")
    try:
        parser = GroqParser()  # 🔁 Replaced OllamaParser
        parsed_data = await run_in_threadpool(parser.parse_content_with_keywords, content, keywords)
        log.info(f"✅ Parsing successful. Parsed fields: {list(parsed_data.keys())}")
        return parsed_data
    except Exception as e:
        log.error(f"❌ Failed to parse content for {identifier}: {e}", exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Parsing failed. Check server logs for details.")

# --- Endpoint 1: Fetch & Parse Email ---
@router.post("/fetch-parse", summary="Fetch Latest Email & Parse", response_model=Dict[str, Any])
async def fetch_parse_endpoint(
    email: str = Form(...),
    client_name: Optional[str] = Form(None),
) -> Dict[str, Any]:
    effective_client_identifier_log = client_name or "general_fetch"
    log.info(f"Received /fetch-parse request. Email: {email}, Client: {effective_client_identifier_log}")
    temp_file_path: Optional[Path] = None

    try:
        keywords = _validate_client(client_name)
        parsing_mode_desc = "Keyword-Specific" if keywords else "General"

        # ✅ Fix: Unpack tuple
        temp_file_path, _ = await fetch_and_save_latest_email(client_name=client_name)
        log.info(f"Email content saved temporarily to: {temp_file_path}")

        content_to_parse = ""
        source_description = f"Fetched Email Text File ({temp_file_path.name})"
        async with aiofiles.open(temp_file_path, mode='r', encoding='utf-8') as afp:
            content_to_parse = await afp.read()
        if not content_to_parse.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Fetched email content is empty.")

        parsed_data = await _parse_content(
            content=content_to_parse,
            keywords=keywords,
            source_description=source_description,
            identifier=client_name or email
        )

        return {
            "request_details": {
                "mode": "fetch_and_parse",
                "client_name_requested": client_name,
                "filename_email_context": email,
                "parsing_mode": parsing_mode_desc,
                "source": source_description,
                "timestamp": datetime.datetime.now().isoformat(),
            },
            "parsed_output": parsed_data
        }

    except HTTPException:
        raise
    except Exception as e:
        log.exception(f"Unexpected error in /fetch-parse for client '{client_name or 'general'}': {e}")
        raise HTTPException(status_code=500, detail="Unexpected internal server error.")
    finally:
        if temp_file_path and temp_file_path.exists():
            try:
                await run_in_threadpool(os.remove, temp_file_path)
                log.info(f"Deleted temporary email file: {temp_file_path}")
            except Exception as e:
                log.warning(f"Could not delete temp file {temp_file_path}: {e}")

# --- Endpoint 2: Normal Upload & Parse ---
@router.post("/normal-parse", summary="Parse Uploaded File", response_model=Dict[str, Any])
async def normal_parse_endpoint(
    email: str = Form(...),
    client_name: Optional[str] = Form(None),
    file: UploadFile = File(...),
) -> Dict[str, Any]:
    log.info(f"Received /normal-parse request. Email: {email}, Client: {client_name or 'general'}, File: {file.filename} ({file.content_type})")

    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    try:
        keywords = _validate_client(client_name)
        parsing_mode_desc = "Keyword-Specific" if keywords else "General"

        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        content_to_parse = await run_in_threadpool(read_file_content, file_bytes, file.filename)
        if not content_to_parse.strip():
            raise HTTPException(status_code=400, detail="Extracted content is empty or could not be read.")

        source_description = f"Uploaded File ({file.filename})"
        parsed_data = await _parse_content(
            content=content_to_parse,
            keywords=keywords,
            source_description=source_description,
            identifier=client_name or email
        )

        return {
            "request_details": {
                "mode": "normal_parse",
                "client_name_requested": client_name,
                "filename_email_context": email,
                "parsing_mode": parsing_mode_desc,
                "source": source_description,
                "original_filename": file.filename,
                "original_content_type": file.content_type,
                "timestamp": datetime.datetime.now().isoformat(),
            },
            "parsed_output": parsed_data
        }

    except HTTPException:
        raise
    except Exception as e:
        log.exception(f"Unexpected error in /normal-parse for client '{client_name or 'general'}', file '{file.filename}': {e}")
        raise HTTPException(status_code=500, detail="Unexpected internal server error.")
    finally:
        await file.close()
