from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "LibriVault")
    environment: str = os.getenv("ENVIRONMENT", "development")
    secret_key: str = os.getenv("SECRET_KEY", "change-this-secret-before-deploying")
    database_url: str = os.getenv(
        "DATABASE_URL",
        "mysql+pymysql://librivault:librivault@127.0.0.1:3306/librivault?charset=utf8mb4",
    )
    session_https_only: bool = _bool("SESSION_HTTPS_ONLY", False)
    openlibrary_user_agent: str = os.getenv(
        "OPENLIBRARY_USER_AGENT", "LibriVault/1.0 (book discovery storefront)"
    )
    default_book_price_inr: int = int(os.getenv("DEFAULT_BOOK_PRICE_INR", "299"))
    default_book_stock: int = int(os.getenv("DEFAULT_BOOK_STOCK", "12"))
    razorpay_key_id: str = os.getenv("RAZORPAY_KEY_ID", "")
    razorpay_key_secret: str = os.getenv("RAZORPAY_KEY_SECRET", "")
    razorpay_webhook_secret: str = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    enable_cod: bool = _bool("ENABLE_COD", True)
    admin_email: str = os.getenv("ADMIN_EMAIL", "")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "")
    admin_name: str = os.getenv("ADMIN_NAME", "LibriVault Admin")


settings = Settings()
