import json
import requests
from typing import Optional, List, Dict, Any
import logging
import os
import re

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def fix_json_string(json_str: str) -> str:
    """
    Cleans up a string that is expected to be a JSON object but might have common LLM-related formatting errors.
    """
    if json_str.startswith("{{") and json_str.endswith("}}"):
        json_str = json_str[1:-1]

    json_str = re.sub(r'[\x00-\x1F\x7F]', '', json_str).strip()
    json_str = re.sub(r"(?<=[:{,\[])\s*'([^']+?)'\s*:", r'"\1":', json_str)
    json_str = re.sub(r":\s*'([^']+?)'\s*(,|\})", r': "\1"\2', json_str)
    json_str = re.sub(r",\s*([}\]])", r"\1", json_str)
    json_str = re.sub(r'("booking_id":\s*")(\d+),', r'\1\2",', json_str)
    json_str = re.sub(r'("guest_email_address":\s*")([^"]+?)\s*"', r'\1\2"', json_str)
    json_str = re.sub(r'(:\s*)"([^"]*?)"\s*(,|\})', lambda m: f'{m.group(1)}"{m.group(2).strip()}"{m.group(3)}', json_str)

    return json_str


class GroqParser:
    """
    A client to interact with the Groq API for parsing structured data from text.
    """
    def __init__(self, api_key: Optional[str] = None,
                 base_url: str = "https://api.groq.com/openai/v1",
                 model_name: str = "llama3-8b-8192"):
        """
        Initializes the GroqParser.
        """
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        if not self.api_key:
            raise ValueError("Groq API key is required either as an argument or via the GROQ_API_KEY env variable.")

        if not base_url.startswith(("http://", "https://")):
            raise ValueError("Invalid base_url. Must start with http:// or https://")

        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.generate_url = f"{self.base_url}/chat/completions"

        log.info(f"GroqParser initialized with model='{self.model_name}' at '{self.base_url}'")

    def _construct_prompt(self, content: str, keywords: Optional[List[str]] = None) -> str:
        """
        Constructs the prompt to be sent to the LLM for JSON extraction.
        """
        daily_amount_instruction = (
            "\n\nIf the document contains per-day charges, extract them into the following array format under "
            "\"daily_amounts\":\n"
            "[\n  {\n    \"date\": \"DD MMM YY\",\n    \"amount\": \"INRxxxxx.xx\"\n  },\n  ...\n]\n"
            "Only include dates that have a clear associated charge. Skip dates with no value mentioned."
        )

        if keywords:
            sanitized_keywords = [k.lower().replace(" ", "_") for k in keywords]
            prompt = (
                "You are a strict JSON extractor.\n"
                "Extract the following specific fields from the document: "
                f"{', '.join(keywords)}.\n"
                "Return the data as a valid JSON object. If a value is missing, set it to null.\n"
                f"Keys must be in lowercase_snake_case: {', '.join(sanitized_keywords)}.\n"
                "- guest_email_address: Extract ONLY the guest's email address from the guest section. If not found, set it as null.\n"
                "- booking_phone_number: Hotel contact number (look for 'Phone:', 'Ph:', or 'T:').\n"
                "- booking_email_address: List of hotel emails (look for 'Email:').\n"
                "- number_of_guests: Count of guests.\n"
                "- payment_status: Paid or unpaid.\n"
                f"{daily_amount_instruction}\n\n"
                "----- DOCUMENT START -----\n"
                f"{content}\n"
                "----- DOCUMENT END -----\n\n"
                "Respond ONLY with a valid JSON object inside triple backticks.\n"
                "Example:\n```\n{{\n  \"guest_name\": \"John Doe\", \"booking_id\": \"12345\" \n}}\n```"
            )
        else:
            prompt = (
                "Extract structured information from the document. "
                "Include key fields like names, dates, phone numbers, emails, monetary values, booking IDs, etc.\n\n"
                f"{content}\n\n"
                "Respond ONLY with a valid JSON object inside triple backticks.\n"
                "Example:\n```\n{{\n  \"example\": \"value\" \n}}\n```"
            )

        return prompt

    def _normalize_phone_number(self, phone: Optional[str]) -> Optional[str]:
        """
        Robustly normalizes Indian phone numbers to the +91XXXXXXXXXX format.
        Handles various formats including with/without country code, prefixes, and spaces.
        """
        if not phone or not isinstance(phone, str):
            return None

        # 1. Remove all non-digit characters
        digits = re.sub(r'\D', '', phone)

        # 2. Check for common patterns and extract the 10-digit core number
        # Case: +919876543210 -> 919876543210 (12 digits)
        if len(digits) == 12 and digits.startswith('91'):
            core_number = digits[2:]
        # Case: 09876543210 -> 09876543210 (11 digits)
        elif len(digits) == 11 and digits.startswith('0'):
            core_number = digits[1:]
        # Case: 9876543210 (10 digits)
        elif len(digits) == 10:
            core_number = digits
        # Fallback for other long numbers, assume last 10 digits are the number
        elif len(digits) > 10:
            core_number = digits[-10:]
        # If not enough digits, it's invalid
        else:
            log.warning(f"Could not normalize phone number '{phone}': not enough digits.")
            return None

        # 3. Final validation: Must be 10 digits.
        if len(core_number) == 10:
            return f'+91{core_number}'
        else:
            log.warning(f"Could not extract a 10-digit core number from '{phone}'.")
            return None
        
    def _postprocess_fields(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Applies post-processing logic to the extracted data.
        """
        # --- Phone number normalization applied to both booking and guest fields ---
        phone_fields = ["booking_phone_number", "guest_phone_number"]
        for field in phone_fields:
            if field in data and data.get(field):
                value = data[field]
                if isinstance(value, str):
                    data[field] = self._normalize_phone_number(value)
                elif isinstance(value, list):
                    # Normalize each number in the list and remove any that are invalid (None)
                    normalized_list = [self._normalize_phone_number(v) for v in value if isinstance(v, str)]
                    data[field] = [v for v in normalized_list if v]

        # --- De-duplication logic (kept from your original code) ---
        guest_phone = data.get("guest_phone_number")
        booking_phone = data.get("booking_phone_number")
        
        if guest_phone and booking_phone:
            # Ensure comparison happens on a list of booking numbers
            booking_phone_list = booking_phone if isinstance(booking_phone, list) else [booking_phone]
            if guest_phone in booking_phone_list:
                data["guest_phone_number"] = None

        return data

    def parse_content_with_keywords(self, content: str, keywords: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Parses content to extract structured data based on keywords.
        """
        if not content or not content.strip():
            raise ValueError("Input content cannot be empty.")

        prompt = self._construct_prompt(content, keywords)

        request_payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant that returns only JSON."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "stream": False
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        try:
            log.info(f"Sending prompt to Groq model '{self.model_name}'...")
            response = requests.post(self.generate_url, headers=headers, json=request_payload, timeout=120)
            response.raise_for_status()

            raw = response.json()
            reply = raw.get("choices", [{}])[0].get("message", {}).get("content", "")
            if not reply.strip():
                raise ValueError("Groq returned an empty message.")

            log.debug(f"LLM Raw Reply:\n{reply}")
            if "```" in reply:
                # More robustly find the JSON block
                match = re.search(r'```(?:json)?\s*(\{.*\})\s*```', reply, re.DOTALL)
                if match:
                    reply = match.group(1)
                else:
                    # Fallback to original split logic if regex fails
                    reply = reply.split("```")[1]

            json_start = reply.find('{')
            json_end = reply.rfind('}')
            if json_start == -1 or json_end == -1 or json_end < json_start:
                raise ValueError("Could not detect valid JSON in response.")

            raw_json = reply[json_start:json_end + 1]
            fixed_json_str = fix_json_string(raw_json)

            try:
                parsed_data = json.loads(fixed_json_str)
            except Exception as parse_err:
                log.error(f"⚠️ Failed to decode JSON after fix.\nRaw JSON:\n{raw_json}\nFixed JSON:\n{fixed_json_str}")
                raise parse_err

            if not isinstance(parsed_data, dict):
                raise ValueError(f"Parsed response is not a dictionary. Got: {type(parsed_data)}")

            parsed_data = self._postprocess_fields(parsed_data)

            log.info(f"✅ Successfully parsed JSON. Keys: {list(parsed_data.keys())}")
            return parsed_data

        except requests.exceptions.Timeout:
            log.error("Groq API request timed out.", exc_info=True)
            raise
        except requests.exceptions.RequestException as e:
            status = getattr(e.response, 'status_code', 'N/A')
            try:
                error_details = e.response.json()
            except Exception:
                error_details = e.response.text or 'No response body'
            log.error(f"Groq API error {status}: {json.dumps(error_details, indent=2)}", exc_info=True)
            raise
        except Exception as e:
            log.error(f"❌ Unexpected error in GroqParser: {str(e)}", exc_info=True)
            raise RuntimeError(f"Groq parse_content_with_keywords error: {str(e)}")
