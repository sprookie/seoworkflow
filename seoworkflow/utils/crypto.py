import os
import base64
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

def _get_fernet():
    # Derive a 32-byte key from the SECRET_KEY using a salt
    # In production, salt should be random and stored, but for simplicity we use a static salt here
    # or rely on SECRET_KEY being long enough.
    secret = os.getenv("SECRET_KEY", "fallback-secret-key-do-not-use-prod").encode()
    salt = b'seoworkflow_static_salt' # For reproducibility in this simple setup
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(secret))
    return Fernet(key)

def encrypt_token(token: str) -> str:
    if not token:
        return None
    f = _get_fernet()
    return f.encrypt(token.encode()).decode()

def decrypt_token(encrypted_token: str) -> str:
    if not encrypted_token:
        return None
    f = _get_fernet()
    return f.decrypt(encrypted_token.encode()).decode()
