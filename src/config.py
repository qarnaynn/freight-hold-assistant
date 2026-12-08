import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

EXPORTS = Path(os.getenv("EXPORTS_DIR", ROOT.parent / "Capstone2_student" / "exports"))
COMPANY = Path(os.getenv("COMPANY_DIR", ROOT.parent / "Capstone2_student" / "company_files"))
DATA = ROOT / "data"
VAULT = ROOT / "vault"
LOGS = ROOT / "logs"
PROMPTS = ROOT / "prompts"
for d in (DATA, VAULT, LOGS):
    d.mkdir(exist_ok=True)

DB = DATA / "app.db"
VAULT_DB = VAULT / "vault.db"
TODAY = os.getenv("TODAY", "2026-11-20")

LLM_API_KEY = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL") or None
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-6-luna")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT") or 30)
LLM_PRICE_IN = float(os.getenv("LLM_PRICE_IN_PER_M") or 0)
LLM_PRICE_OUT = float(os.getenv("LLM_PRICE_OUT_PER_M") or 0)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "test-token")
TELEGRAM_API_BASE = os.getenv("TELEGRAM_API_BASE", "http://127.0.0.1:8082").rstrip("/")

SMTP_HOST = os.getenv("SMTP_HOST", "127.0.0.1")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1026"))
MAIL_FROM = os.getenv("MAIL_FROM", "assistant@selatbestari.example")
REVIEW_REMINDER_MINUTES = int(os.getenv("REVIEW_REMINDER_MINUTES", "120"))
APP_URL = os.getenv("APP_URL", "http://127.0.0.1:5050")
SECRET_KEY = os.getenv("SECRET_KEY", "")
RATE_PER_MIN = int(os.getenv("RATE_PER_MIN", "20"))
