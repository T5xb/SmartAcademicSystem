"""Reads and writes for users, sessions, saved chats, profiles and settings."""

import json
import os
import secrets
from datetime import datetime, timedelta, timezone

import functools

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from .db import get_engine, now_iso
from .security import hash_password, hash_token, new_token

ROLES = ("student", "advisor", "admin")

MAX_CHATS_PER_USER = 200
MAX_CHAT_BYTES = 400_000
MAX_PROFILE_BYTES = 200_000

# The accounts every installation starts with. Their password comes from
# PRESET_PASSWORD (backend/.env). They are only created when missing, so a
# password changed later, or a disabled account, is never reset by a restart.
# Five advisors with five students each, as the college groups them, and
# girls advised by women, boys by men: 3 male advisors with 15 male students,
# 2 female advisors with 10 female students.
GENDERS = ("male", "female")
M, F = GENDERS
_PRESET_ADVISORS = [
    ("advisor", "د. خالد العتيبي", M),
    ("advisor2", "د. نورة السبيعي", F),
    ("advisor3", "د. فيصل الدوسري", M),
    ("advisor4", "د. منى الشهري", F),
    ("advisor5", "د. عبدالله المطيري", M),
]
# 441000001, 441000002, ... in this order.
_PRESET_STUDENTS = [
    ("أحمد الراشد", M), ("سارة القحطاني", F), ("محمد الحربي", M), ("ريم الغامدي", F),
    ("عبدالرحمن الزهراني", M), ("لمى العنزي", F), ("يوسف الشمري", M), ("هيا الدوسري", F),
    ("فهد السهلي", M), ("جود المالكي", F), ("تركي العمري", M), ("نوف البقمي", F),
    ("سلطان الرشيدي", M), ("شهد الجهني", F), ("بندر الحارثي", M), ("رغد الشهراني", F),
    ("ماجد العسيري", M), ("دانة الخالدي", F), ("نايف القرني", M), ("أسيل الفيفي", F),
    ("خالد المحمادي", M), ("سعود الثبيتي", M), ("عمر البلوي", M), ("عبدالعزيز السبيعي", M),
    ("مشعل العتيبي", M),
]
STUDENTS_PER_PRESET_ADVISOR = 5


def _preset_accounts() -> list[dict]:
    accounts = [{"username": "admin", "name": "مدير النظام", "role": "admin"}]
    accounts += [{"username": u, "name": n, "role": "advisor", "gender": g} for u, n, g in _PRESET_ADVISORS]
    # Each gender's students fill that gender's advisors in turn, five each.
    seen = {M: 0, F: 0}
    for i, (name, gender) in enumerate(_PRESET_STUDENTS):
        advisors = [u for u, _, g in _PRESET_ADVISORS if g == gender]
        advisor = advisors[seen[gender] // STUDENTS_PER_PRESET_ADVISOR]
        seen[gender] += 1
        accounts.append({
            "username": f"441{i + 1:06d}", "name": name, "role": "student",
            "gender": gender, "advisor": advisor,
        })
    return accounts


PRESET_ACCOUNTS = _preset_accounts()
DEFAULT_PRESET_PASSWORD = "test12345"


class UsernameTaken(Exception):
    pass


def _retry(fn):
    """Run again once when the connection was lost (the pooler closes idle
    ones). Every function here is one transaction, so nothing is half done."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except OperationalError:
            return fn(*args, **kwargs)

    return wrapper


@_retry
def _rows(query: str, params: dict | None = None) -> list:
    # Autocommit: a read needs no transaction, which saves two round trips
    # (BEGIN and ROLLBACK) to a database on another continent.
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        return conn.execute(text(query), params or {}).all()


def _row(query: str, params: dict | None = None):
    rows = _rows(query, params)
    return rows[0] if rows else None


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def _user(row) -> dict | None:
    if row is None:
        return None
    user = dict(row._mapping)
    user["active"] = bool(user["active"])
    user["must_change_password"] = bool(user["must_change_password"])
    return user


def public_user(user: dict) -> dict:
    """A user without the password hash, as the API returns it."""
    return {k: v for k, v in user.items() if k != "password_hash"}


# ------------------------------------------------------------------ users


def create_user(
    username: str, name: str, role: str, password: str, must_change_password: bool = False,
    password_hash: str | None = None, gender: str | None = None,
) -> dict:
    if role not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    if gender is not None and gender not in GENDERS:
        raise ValueError(f"Unknown gender: {gender}")
    user = {
        "id": secrets.token_hex(8),
        "username": normalize_username(username),
        "name": name.strip(),
        "role": role,
        "password_hash": password_hash or hash_password(password),
        "active": 1,
        "must_change_password": int(must_change_password),
        "created_at": now_iso(),
        "gender": gender,
    }
    try:
        with get_engine().begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sas_users (id, username, name, role, password_hash, active,"
                    " must_change_password, created_at, gender) VALUES (:id, :username, :name, :role,"
                    " :password_hash, :active, :must_change_password, :created_at, :gender)"
                ),
                user,
            )
    except IntegrityError as e:
        raise UsernameTaken(user["username"]) from e
    return _user_by("id", user["id"])


def _user_by(column: str, value: str) -> dict | None:
    return _user(_row(f"SELECT * FROM sas_users WHERE {column} = :v", {"v": value}))


def get_user(user_id: str) -> dict | None:
    return _user_by("id", user_id)


def get_user_by_username(username: str) -> dict | None:
    return _user_by("username", normalize_username(username))


def list_users(role: str | None = None) -> list[dict]:
    query = "SELECT * FROM sas_users"
    params = {}
    if role:
        query += " WHERE role = :role"
        params["role"] = role
    return [_user(r) for r in _rows(query + " ORDER BY role, name", params)]


@_retry
def update_user(
    user_id: str, *, name: str | None = None, active: bool | None = None, role: str | None = None
) -> None:
    if role is not None and role not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    before = get_user(user_id)
    with get_engine().begin() as conn:
        if before and before["role"] == "advisor" and (
            (role is not None and role != "advisor") or active is False
        ):
            # An advisor who leaves the role or is disabled can't answer
            # their students any more.
            _release_students(conn, user_id)
        if before and before["role"] == "student" and role is not None and role != "student":
            conn.execute(text("UPDATE sas_users SET advisor_id = NULL WHERE id = :id"), {"id": user_id})
            conn.execute(
                text("UPDATE sas_tickets SET advisor_id = NULL WHERE student_id = :id"), {"id": user_id}
            )
        if role is not None:
            conn.execute(
                text("UPDATE sas_users SET role = :role WHERE id = :id"),
                {"role": role, "id": user_id},
            )
            # Each role opens different pages; signing out sends the user
            # through Sign In to the home page of the new role.
            conn.execute(text("DELETE FROM sas_sessions WHERE user_id = :id"), {"id": user_id})
        if name is not None:
            conn.execute(
                text("UPDATE sas_users SET name = :name WHERE id = :id"),
                {"name": name.strip(), "id": user_id},
            )
        if active is not None:
            conn.execute(
                text("UPDATE sas_users SET active = :active WHERE id = :id"),
                {"active": int(active), "id": user_id},
            )
            if not active:
                conn.execute(text("DELETE FROM sas_sessions WHERE user_id = :id"), {"id": user_id})


@_retry
def set_password(
    user_id: str, password: str, *, must_change_password: bool, keep_token: str | None = None
) -> None:
    """Change a password and sign the user out everywhere (except `keep_token`)."""
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "UPDATE sas_users SET password_hash = :hash, must_change_password = :must"
                " WHERE id = :id"
            ),
            {"hash": hash_password(password), "must": int(must_change_password), "id": user_id},
        )
        conn.execute(
            text("DELETE FROM sas_sessions WHERE user_id = :id AND token_hash <> :keep"),
            {"id": user_id, "keep": hash_token(keep_token) if keep_token else ""},
        )


def seed_preset_accounts() -> list[str]:
    """Create the preset accounts that don't exist yet; returns their usernames."""
    password = os.getenv("PRESET_PASSWORD", "").strip() or DEFAULT_PRESET_PASSWORD
    created = []
    existing = {u["username"] for u in list_users()}
    # Hashed once for all of them (scrypt is slow on purpose); a password the
    # user changes later gets its own salt.
    shared_hash = None
    for account in PRESET_ACCOUNTS:
        fields = {k: v for k, v in account.items() if k != "advisor"}
        if account["username"] not in existing:
            shared_hash = shared_hash or hash_password(password)
            create_user(password=password, password_hash=shared_hash, **fields)
            created.append(account["username"])
    users = {u["username"]: u for u in list_users()}
    # Preset accounts made before genders existed get theirs now, with the
    # preset name (two early preset students had other names).
    for account in PRESET_ACCOUNTS:
        user = users.get(account["username"])
        if user and account.get("gender") and not user["gender"] and user["role"] == account["role"]:
            with get_engine().begin() as conn:
                conn.execute(
                    text("UPDATE sas_users SET gender = :g, name = :n WHERE id = :id"),
                    {"g": account["gender"], "n": account["name"], "id": user["id"]},
                )
            user.update(gender=account["gender"], name=account["name"])
    # A preset student is linked to its preset advisor when it was just made,
    # or before the one-time upgrade (assign_unlinked_once) has run. After
    # that, a student with no advisor was released on purpose (their advisor
    # was disabled, or the admin cleared it) and waits for the admin. A
    # student whose advisor is of the other gender is always moved back.
    upgraded = get_meta(ADVISOR_LINKS_KEY) == "done"
    by_id = {u["id"]: u for u in users.values()}
    for account in PRESET_ACCOUNTS:
        student = users.get(account["username"])
        advisor = users.get(account.get("advisor") or "")
        if not (student and advisor and student["role"] == "student"):
            continue
        if not (advisor["role"] == "advisor" and advisor["active"]) or student["advisor_id"] == advisor["id"]:
            continue
        current = by_id.get(student["advisor_id"])
        mismatched = bool(current and current["gender"] and current["gender"] != student["gender"])
        fresh = account["username"] in created or not upgraded
        if mismatched or (fresh and not student["advisor_id"]):
            set_advisor(student["id"], advisor["id"])
    return created


# ------------------------------------------------------- advisor groups

# Set once the upgrade gave every existing student an advisor.
ADVISOR_LINKS_KEY = "advisor_links_v1"


def same_gender(student: dict, advisor: dict) -> bool:
    """Girls go to female advisors and boys to male ones; an account with no
    gender given can be paired with anyone."""
    return not student.get("gender") or not advisor.get("gender") or student["gender"] == advisor["gender"]


def least_loaded_advisor(gender: str | None = None) -> dict | None:
    """The active advisor with the fewest students (ties: created first);
    with a gender, only advisors of that gender (or with none given)."""
    counts = advisor_counts()
    advisors = [
        a for a in list_users("advisor")
        if a["active"] and same_gender({"gender": gender}, a)
    ]
    if not advisors:
        return None
    return min(advisors, key=lambda a: (counts.get(a["id"], 0), a["created_at"], a["username"]))


def assign_least_loaded(student: dict) -> dict | None:
    """Give a new student the least-loaded advisor; returns that advisor."""
    if student["role"] != "student":
        return None
    advisor = least_loaded_advisor(student.get("gender"))
    if advisor:
        set_advisor(student["id"], advisor["id"])
    return advisor


@_retry
def set_advisor(student_id: str, advisor_id: str | None) -> None:
    """Link a student to an advisor (None = no advisor). Their tickets, open
    and closed, follow them, so the new advisor has the whole history."""
    with get_engine().begin() as conn:
        conn.execute(
            text("UPDATE sas_users SET advisor_id = :a WHERE id = :id"),
            {"a": advisor_id, "id": student_id},
        )
        conn.execute(
            text("UPDATE sas_tickets SET advisor_id = :a WHERE student_id = :id"),
            {"a": advisor_id, "id": student_id},
        )


def _release_students(conn, advisor_id: str) -> None:
    # Their students' tickets go to the shared pool until the admin reassigns them.
    conn.execute(text("UPDATE sas_tickets SET advisor_id = NULL WHERE advisor_id = :a"), {"a": advisor_id})
    conn.execute(text("UPDATE sas_users SET advisor_id = NULL WHERE advisor_id = :a"), {"a": advisor_id})


def advisor_counts() -> dict[str, int]:
    """{advisor id: number of students}."""
    rows = _rows(
        "SELECT advisor_id, COUNT(*) AS n FROM sas_users"
        " WHERE role = 'student' AND advisor_id IS NOT NULL GROUP BY advisor_id"
    )
    return {r.advisor_id: int(r.n) for r in rows}


@_retry
def set_gender(user_id: str, gender: str | None) -> None:
    """Change an account's gender and keep every pairing same-gender: a
    student moves to the least-loaded advisor of the new gender; an advisor
    lets go of students of the other gender (they wait for the admin)."""
    if gender is not None and gender not in GENDERS:
        raise ValueError(f"Unknown gender: {gender}")
    user = get_user(user_id)
    if user is None:
        return
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE sas_users SET gender = :g WHERE id = :id"), {"g": gender, "id": user_id})
    user["gender"] = gender
    if user["role"] == "student" and user["advisor_id"]:
        advisor = get_user(user["advisor_id"])
        if advisor and not same_gender(user, advisor):
            replacement = least_loaded_advisor(gender)
            set_advisor(user_id, replacement["id"] if replacement else None)
    elif user["role"] == "advisor" and gender:
        for student in list_users("student"):
            if student["advisor_id"] == user_id and not same_gender(student, user):
                set_advisor(student["id"], None)


def assign_unlinked_once() -> int:
    """The first start with advisor groups: every student without an advisor
    gets the least-loaded one, and every ticket follows its student. Runs
    once, so students released later are not silently moved again."""
    if get_meta(ADVISOR_LINKS_KEY) == "done":
        return 0
    assigned = 0
    for student in list_users("student"):
        if not student["advisor_id"] and assign_least_loaded(student):
            assigned += 1
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "UPDATE sas_tickets SET advisor_id ="
                " (SELECT u.advisor_id FROM sas_users u WHERE u.id = sas_tickets.student_id)"
            )
        )
    set_meta(ADVISOR_LINKS_KEY, "done")
    return assigned


# --------------------------------------------------------------- sessions


@_retry
def create_session(user_id: str, lifetime: timedelta) -> str:
    token = new_token()
    now = datetime.now(timezone.utc)
    with get_engine().begin() as conn:
        # Sessions that ran out are cleared here, so the table doesn't grow.
        conn.execute(
            text("DELETE FROM sas_sessions WHERE expires_at < :now"),
            {"now": now.isoformat(timespec="seconds")},
        )
        conn.execute(
            text("INSERT INTO sas_sessions (token_hash, user_id, expires_at) VALUES (:t, :u, :e)"),
            {"t": hash_token(token), "u": user_id, "e": (now + lifetime).isoformat(timespec="seconds")},
        )
    return token


def session_user(token: str) -> dict | None:
    """The active user this session token belongs to, or None."""
    row = _row(
        "SELECT u.* FROM sas_sessions s JOIN sas_users u ON u.id = s.user_id"
        " WHERE s.token_hash = :t AND s.expires_at > :now AND u.active = 1",
        {"t": hash_token(token), "now": now_iso()},
    )
    return _user(row)


@_retry
def delete_session(token: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM sas_sessions WHERE token_hash = :t"), {"t": hash_token(token)})


# ------------------------------------------------------------ saved chats


def list_chats(user_id: str) -> list[dict]:
    rows = _rows(
        "SELECT data FROM sas_chats WHERE user_id = :u ORDER BY updated_at DESC", {"u": user_id}
    )
    return [json.loads(r[0]) for r in rows]


@_retry
def save_chat(user_id: str, chat_id: str, chat: dict) -> None:
    data = json.dumps(chat, ensure_ascii=False)
    if len(data.encode("utf-8")) > MAX_CHAT_BYTES:
        raise ValueError("This chat is too long to save.")
    params = {"u": user_id, "id": chat_id, "data": data, "now": now_iso()}
    with get_engine().begin() as conn:
        updated = conn.execute(
            text("UPDATE sas_chats SET data = :data, updated_at = :now WHERE user_id = :u AND id = :id"),
            params,
        )
        if updated.rowcount:
            return
        count = conn.execute(
            text("SELECT count(*) FROM sas_chats WHERE user_id = :u"), {"u": user_id}
        ).scalar()
        if count >= MAX_CHATS_PER_USER:
            # The oldest chat makes room, as a chat list would scroll it away.
            conn.execute(
                text(
                    "DELETE FROM sas_chats WHERE user_id = :u AND id = (SELECT id FROM sas_chats"
                    " WHERE user_id = :u ORDER BY updated_at ASC LIMIT 1)"
                ),
                {"u": user_id},
            )
        conn.execute(
            text("INSERT INTO sas_chats (user_id, id, data, updated_at) VALUES (:u, :id, :data, :now)"),
            params,
        )


@_retry
def delete_chat(user_id: str, chat_id: str | None = None) -> None:
    """Delete one chat, or all of the user's chats when `chat_id` is None."""
    query = "DELETE FROM sas_chats WHERE user_id = :u"
    params = {"u": user_id}
    if chat_id is not None:
        query += " AND id = :id"
        params["id"] = chat_id
    with get_engine().begin() as conn:
        conn.execute(text(query), params)


def count_chats(user_id: str) -> int:
    return int(_row("SELECT count(*) FROM sas_chats WHERE user_id = :u", {"u": user_id})[0] or 0)


# ---------------------------------------------------------------- profiles


def get_profile(user_id: str) -> dict:
    row = _row("SELECT data FROM sas_profiles WHERE user_id = :u", {"u": user_id})
    return json.loads(row[0]) if row else {}


def students_with_profiles(advisor_id: str | None = None) -> list[tuple[dict, dict]]:
    """Every student (or one advisor's students) with their profile, in one query."""
    query = (
        "SELECT u.*, p.data AS profile_data FROM sas_users u"
        " LEFT JOIN sas_profiles p ON p.user_id = u.id WHERE u.role = 'student'"
    )
    params = {}
    if advisor_id:
        query += " AND u.advisor_id = :a"
        params["a"] = advisor_id
    rows = _rows(query + " ORDER BY u.name", params)
    result = []
    for row in rows:
        user = _user(row)
        profile = json.loads(user.pop("profile_data") or "{}")
        result.append((user, profile))
    return result


@_retry
def update_profile(user_id: str, changes: dict) -> dict:
    """Merge `changes` into the profile's top-level keys and return the result."""
    params = {"u": user_id, "now": now_iso()}
    with get_engine().begin() as conn:
        # Writing the row first locks it until the end of the transaction, so
        # two changes made at the same time (the planner and an imported
        # transcript) wait for each other instead of one erasing the other.
        current = conn.execute(
            text(
                "INSERT INTO sas_profiles (user_id, data, updated_at) VALUES (:u, '{}', :now)"
                " ON CONFLICT (user_id) DO UPDATE SET updated_at = excluded.updated_at"
                " RETURNING data"
            ),
            params,
        ).scalar_one()
        profile = {**json.loads(current), **changes}
        data = json.dumps(profile, ensure_ascii=False)
        if len(data.encode("utf-8")) > MAX_PROFILE_BYTES:
            raise ValueError("The profile is too large to save.")  # undoes the row written above
        conn.execute(
            text("UPDATE sas_profiles SET data = :data WHERE user_id = :u"), {"u": user_id, "data": data}
        )
    return profile


# ------------------------------------------------------------------- meta


def get_meta(key: str, default: str = "") -> str:
    row = _row("SELECT value FROM sas_meta WHERE key = :k", {"k": key})
    return row[0] if row else default


@_retry
def set_meta(key: str, value: str) -> None:
    with get_engine().begin() as conn:
        updated = conn.execute(
            text("UPDATE sas_meta SET value = :v WHERE key = :k"), {"k": key, "v": value}
        )
        if not updated.rowcount:
            conn.execute(text("INSERT INTO sas_meta (key, value) VALUES (:k, :v)"), {"k": key, "v": value})
