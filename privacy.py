"""Cifrado de campos y búsqueda por índice HMAC independiente."""
import hashlib, hmac
from cryptography.fernet import Fernet
from flask import current_app

def seal(value):
    return Fernet(current_app.config["DATA_KEY"]).encrypt(str(value).encode()).decode()
def open_text(value):
    return Fernet(current_app.config["DATA_KEY"]).decrypt(value.encode() if isinstance(value,str) else value).decode()
def fingerprint(value):
    return hmac.new(current_app.config["INDEX_KEY"].encode(),str(value).encode(),hashlib.sha256).hexdigest()
