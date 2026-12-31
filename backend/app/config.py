import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

MARKET = json.loads((Path(__file__).parent / "market.json").read_text(encoding="utf-8"))

SESSION_TTL_HOURS = 24
MAX_MESSAGE_CHARS = 500
MINUTE, HOUR, DAY = 60, 3600, 86400
ON_VERCEL = bool(os.getenv("VERCEL"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if ON_VERCEL:
        # Serverless has no lasting local disk, and each instance opens its own connections.
        if not url.startswith(("postgres://", "postgresql://")):
            raise RuntimeError("Set DATABASE_URL to the Neon pooled connection string")
        host = urlsplit(url).hostname or ""
        if host.endswith(".neon.tech") and "-pooler" not in host:
            raise RuntimeError("DATABASE_URL must be Neon's pooled connection string (-pooler host)")
    url = url or f"sqlite:///{(BACKEND_DIR / 'maya.db').as_posix()}"
    # Hosts hand out postgres:// URLs; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url
