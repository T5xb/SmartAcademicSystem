"""Saving the admin's data and Excel file in the shared database (sas_meta)."""
import base64
import json
from pathlib import Path
from typing import List, Optional, Tuple

from backend.accounts import store
from backend.accounts.db import now_iso

from .defaults import default_offerings
from .excel import to_excel

META_KEY = "course_offerings"
# The Excel file itself, as last uploaded (base64), so downloads give that file.
FILE_KEY = "course_offerings_file"
# The file for the built-in data, kept in data/ at the project root (made by default_offerings()).
DEFAULT_FILE = Path(__file__).resolve().parents[3] / "data" / "course_offerings.xlsx"


def load_saved() -> Optional[dict]:
    """{"courses": [...], "updated_at", "updated_by"} saved by the admin, or None."""
    raw = store.get_meta(META_KEY)
    if not raw:
        return None
    try:
        saved = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return saved if isinstance(saved, dict) and isinstance(saved.get("courses"), list) else None


def save(courses: List[dict], updated_by: str, file: Optional[bytes] = None,
         file_name: str = "") -> None:
    """
    Saves the courses the site uses and, with them, the Excel file exactly as
    it was uploaded, so everyone who downloads it gets that same file.
    """
    saved = {"courses": courses, "updated_at": now_iso(), "updated_by": updated_by}
    store.set_meta(META_KEY, json.dumps(saved, ensure_ascii=False))
    save_file(file if file is not None else to_excel(courses), file_name)


def save_file(data: bytes, file_name: str = "") -> None:
    store.set_meta(FILE_KEY, json.dumps({
        "name": file_name or DEFAULT_FILE.name,
        "data": base64.b64encode(data).decode("ascii"),
    }))


def load_file() -> Optional[Tuple[bytes, str]]:
    """(the last uploaded Excel file, its name), or None if none was uploaded."""
    raw = store.get_meta(FILE_KEY)
    if not raw:
        return None
    try:
        saved = json.loads(raw)
        return base64.b64decode(saved["data"]), saved.get("name") or DEFAULT_FILE.name
    except (ValueError, KeyError, TypeError):
        return None


def default_file() -> bytes:
    """The Excel file kept in the project for the built-in data."""
    if DEFAULT_FILE.exists():
        return DEFAULT_FILE.read_bytes()
    return to_excel(default_offerings())


def clear_saved() -> None:
    store.set_meta(META_KEY, "")
    store.set_meta(FILE_KEY, "")
