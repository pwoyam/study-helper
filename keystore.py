"""API key storage in the OS credential store.

keyring maps to Keychain on macOS and Credential Manager on Windows.
"""
import keyring
from keyring.errors import KeyringError

from config import GEMINI_API_KEY

SERVICE, USER = "study-helper", "gemini-api-key"


def load_key() -> str:
    try:
        return keyring.get_password(SERVICE, USER) or GEMINI_API_KEY
    except KeyringError:
        return GEMINI_API_KEY


def save_key(key: str) -> bool:
    try:
        keyring.set_password(SERVICE, USER, key)
        return True
    except KeyringError:
        return False
