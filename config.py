import os
import re
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
_ENCRYPTION_KEY_LINE_RE = re.compile(r"^[ \t]*(?:export[ \t]+)?ENCRYPTION_KEY[ \t]*=(.*)$")


def _effective_env_value(raw_value: str) -> str:
    """Extract the effective value portion of a .env assignment line."""
    value = raw_value.strip()
    if value.startswith("#"):
        return ""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1].strip()
    if " #" in value or "\t#" in value:
        value = re.split(r"[ \t]+#", value, maxsplit=1)[0].strip()
    return value


def _persist_encryption_key(env_file: Path, new_key: str) -> None:
    """Persist a bootstrapped ENCRYPTION_KEY in place without duplicating empty lines."""
    existing = env_file.read_bytes().decode("utf-8") if env_file.exists() else ""
    newline = "\r\n" if "\r\n" in existing else "\n"
    lines = existing.splitlines(keepends=True)

    updated_lines = []
    replaced = False
    for line in lines:
        stripped_eol = line.rstrip("\r\n")
        eol = line[len(stripped_eol):]
        match = _ENCRYPTION_KEY_LINE_RE.match(stripped_eol)
        if match is None:
            updated_lines.append(line)
            continue
        if _effective_env_value(match.group(1)):
            raise RuntimeError(
                "File .env đã có ENCRYPTION_KEY nhưng không khớp môi trường; từ chối ghi đè khóa mã hóa."
            )
        if not replaced:
            updated_lines.append(f"ENCRYPTION_KEY={new_key}{eol or newline}")
            replaced = True

    if not replaced:
        if updated_lines and not updated_lines[-1].endswith(("\n", "\r")):
            updated_lines[-1] += newline
        updated_lines.append(f"ENCRYPTION_KEY={new_key}{newline}")

    content = "".join(updated_lines)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=env_file.parent,
            prefix=f".{env_file.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_path = Path(f.name)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, env_file)
    except OSError:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


# Tests disable dotenv before importing any application module. Honor that flag
# here too, including bootstrap writes (older python-dotenv versions ignore it).
DOTENV_DISABLED = os.getenv("PYTHON_DOTENV_DISABLED", "").lower() in ("1", "true", "yes", "on")
if not DOTENV_DISABLED:
    if not ENV_FILE.exists():
        EXAMPLE_FILE = BASE_DIR / ".env.example"
        if EXAMPLE_FILE.exists():
            ENV_FILE.write_bytes(EXAMPLE_FILE.read_bytes())
        else:
            ENV_FILE.touch()
    load_dotenv(ENV_FILE)

# 1. Meta Credentials
META_APP_ID = os.getenv("META_APP_ID", "").strip()
META_APP_SECRET = os.getenv("META_APP_SECRET", "").strip()
META_OAUTH_REDIRECT_URI = os.getenv("META_OAUTH_REDIRECT_URI", "").strip()
GRAPH_API_VERSION = os.getenv("GRAPH_API_VERSION", "v26.0").strip()


def has_app_credentials() -> bool:
    """Returns True if both META_APP_ID and META_APP_SECRET are configured."""
    return bool(META_APP_ID and META_APP_SECRET)


# 2. Encryption Key for Tokens
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "").strip()
if not ENCRYPTION_KEY:
    if DOTENV_DISABLED:
        raise RuntimeError("Thiếu khóa mã hóa bền vững; đã dừng khởi động.")
    # Bootstrap only when the generated key has been persisted successfully.
    new_key = Fernet.generate_key().decode("utf-8")
    try:
        _persist_encryption_key(ENV_FILE, new_key)
    except OSError:
        raise RuntimeError("Không lưu được khóa mã hóa; đã dừng khởi động.") from None
    ENCRYPTION_KEY = new_key
try:
    Fernet(ENCRYPTION_KEY.encode("utf-8"))
except (TypeError, ValueError):
    raise RuntimeError("Khóa mã hóa không hợp lệ; đã dừng khởi động.") from None

# 3. Intervals & Performance Settings
POST_SCAN_INTERVAL_SEC = int(os.getenv("POST_SCAN_INTERVAL_SEC", "240"))
TASK_TICK_SEC = int(os.getenv("TASK_TICK_SEC", "20"))
SHEET_SYNC_INTERVAL_SEC = int(os.getenv("SHEET_SYNC_INTERVAL_SEC", "300"))

# 4. Anti-spam / Safeguard Limits
MAX_POST_AGE_MIN = int(os.getenv("MAX_POST_AGE_MIN", "120"))
MIN_GAP_PER_PAGE_SEC = int(os.getenv("MIN_GAP_PER_PAGE_SEC", "45"))
MAX_COMMENTS_PER_PAGE_PER_DAY = int(os.getenv("MAX_COMMENTS_PER_PAGE_PER_DAY", "20"))
SEND_BACKOFF_MAX_MINUTES = max(16, int(os.getenv("SEND_BACKOFF_MAX_MINUTES", "30")))
# Daily comment counter follows this UTC offset (default 7 = giờ Việt Nam)
DAILY_COUNTER_UTC_OFFSET_HOURS = int(os.getenv("DAILY_COUNTER_UTC_OFFSET_HOURS", "7"))

# 5. Antidetect Python Integration
ANTIDETECT_DIR = os.getenv("ANTIDETECT_DIR", r"C:\Projects\Tools\Antidetect Python").strip()
ANTIDETECT_AUTO_CLOSE_BROWSER = os.getenv("ANTIDETECT_AUTO_CLOSE_BROWSER", "1").strip() in ("1", "true", "yes", "on")
ANTIDETECT_AUTO_SCAN_POSTS = os.getenv("ANTIDETECT_AUTO_SCAN_POSTS", "0").strip() in ("1", "true", "yes", "on")
BROWSER_MAX_OPERATIONS_PER_PROFILE_PER_DAY = max(1, int(os.getenv("BROWSER_MAX_OPERATIONS_PER_PROFILE_PER_DAY", "100")))
BROWSER_MIN_GAP_PER_PROFILE_SEC = max(1, int(os.getenv("BROWSER_MIN_GAP_PER_PROFILE_SEC", "60")))
BROWSER_SCAN_INTERVAL_SEC = max(60, int(os.getenv("BROWSER_SCAN_INTERVAL_SEC", "900")))
BROWSER_RESERVED_SEND_OPERATIONS = max(0, int(os.getenv("BROWSER_RESERVED_SEND_OPERATIONS", "25")))

# 6. Default Google Sheet URL & Startup Mode
DEFAULT_SHEET_URL = os.getenv("DEFAULT_SHEET_URL", "").strip()
DASHBOARD_ADMIN_KEY = os.getenv("DASHBOARD_ADMIN_KEY", "").strip()
MULTI_PAGE_SHEET_URL = os.getenv("MULTI_PAGE_SHEET_URL", "").strip()
PILOT_SHEET_URL = os.getenv("PILOT_SHEET_URL", "").strip()
PILOT_PAGE_ID = os.getenv("PILOT_PAGE_ID", "").strip()
PILOT_AUTO_SCAN = os.getenv("PILOT_AUTO_SCAN", "0").strip() == "1"
PAUSED_BY_DEFAULT = os.getenv("PAUSED_BY_DEFAULT", "1").strip() in ("1", "true", "yes", "on")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()




