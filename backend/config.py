import os
from urllib.parse import parse_qs, urlparse

import psycopg2
from dotenv import load_dotenv

# Load .env from workspace root or backend directory for local development
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.dirname(_BACKEND_DIR)
load_dotenv(os.path.join(_ROOT_DIR, ".env"))
load_dotenv(os.path.join(_BACKEND_DIR, ".env"))


def build_db_config():
    """Build psycopg2 connection parameters from DATABASE_URL or DB_* env vars."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        if database_url.startswith("postgres://"):
            database_url = "postgresql://" + database_url[len("postgres://"):]
        parsed = urlparse(database_url)
        query = parse_qs(parsed.query)
        config = {
            "dbname": parsed.path.lstrip("/"),
            "user": parsed.username,
            "password": parsed.password,
            "host": parsed.hostname,
            "port": str(parsed.port or 5432),
        }
        sslmode = (query.get("sslmode") or [os.getenv("DB_SSLMODE", "")])[0]
        if sslmode:
            config["sslmode"] = sslmode
        elif parsed.hostname not in ("localhost", "127.0.0.1"):
            config["sslmode"] = "require"
        return config

    return {
        "dbname": os.getenv("DB_NAME", "institute_db"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "ADITYA@4545"),
        "host": os.getenv("DB_HOST", "localhost"),
        "port": os.getenv("DB_PORT", "4545"),
    }


DB_CONFIG = build_db_config()


def get_db():
    """Create and return a new PostgreSQL connection."""
    return psycopg2.connect(**DB_CONFIG)
