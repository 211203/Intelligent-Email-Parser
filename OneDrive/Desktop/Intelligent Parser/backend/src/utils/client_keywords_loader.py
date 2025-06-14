import json
import logging
from pathlib import Path
from typing import List, Optional, Union

# Set up basic logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ClientKeywordLoaderError(Exception):
    """Custom exception for client keyword loading errors."""
    pass

def get_keywords_for_client(
    client_name: str,
    client_file: Union[str, Path] = "clients.json",
    base_dir: Optional[Union[str, Path]] = None,
    default_keywords: Optional[List[str]] = None
) -> List[str]:
    """
    Loads keywords for a given client from a JSON config file.

    Args:
        client_name: Client identifier (case-insensitive).
        client_file: Name or path of JSON file (default: 'clients.json').
        base_dir: Optional root directory (default: current file's grandparent/tests).
        default_keywords: Keywords to return if client not found.

    Returns:
        List of keywords (strings).

    Raises:
        ClientKeywordLoaderError if config is malformed or unreadable.
    """
    if not client_name or not isinstance(client_name, str):
        raise ClientKeywordLoaderError("Invalid client name provided.")

    try:
        # Resolve base path
        base_path = Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent / "tests"
        file_path = base_path / client_file if not Path(client_file).is_absolute() else Path(client_file)

        if not file_path.exists():
            raise ClientKeywordLoaderError(f"Client config file not found: {file_path}")
        
        logger.info(f"Loading client keywords from: {file_path}")

        with open(file_path, 'r', encoding='utf-8') as f:

            clients_data = json.load(f)

        if not isinstance(clients_data, dict):
            raise ClientKeywordLoaderError("Client config must be a JSON object.")

        normalized_client_name = client_name.strip().lower()

        for client_key, client_config in clients_data.items():
            if client_key.strip().lower() == normalized_client_name:
                keywords = (
                    client_config.get("keywords")
                    or client_config.get("key_words")
                    or []
                )
                if isinstance(keywords, str):
                    return [keywords.strip()]
                elif isinstance(keywords, list):
                    return [kw.strip() for kw in keywords if isinstance(kw, str)]
                else:
                    raise ClientKeywordLoaderError(f"Invalid keyword format for client: {client_name}")

        logger.warning(f"No keywords found for client: {client_name}")
        return default_keywords or []

    except json.JSONDecodeError as e:
        raise ClientKeywordLoaderError(f"JSON parsing error: {str(e)}") from e
    except Exception as e:
        raise ClientKeywordLoaderError(f"Unexpected error: {str(e)}") from e
