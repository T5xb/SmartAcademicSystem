"""Routes for sign-in, the signed-in user's own data, advisors and user management."""

import os
import re
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from . import store
from .deps import (
    SESSION_COOKIE,
    current_user,
    forget_sessions,
    require_admin,
    require_advisor,
    signed_in_user,
)
from .security import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    temporary_password,
    verify_password,
)

router = APIRouter(prefix="/api")

REMEMBERED_SESSION = timedelta(days=30)
BROWSER_SESSION = timedelta(hours=12)

# Wrong passwords allowed per address and account before a pause.
LOGIN_ATTEMPTS = int(os.getenv("LOGIN_ATTEMPTS", "8"))
LOGIN_WINDOW_SECONDS = 300
_failures: dict[str, deque] = defaultdict(deque)

USERNAME_PATTERN = r"^[A-Za-z0-9._@-]{3,60}$"
CHAT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

Password = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


# ------------------------------------------------------------------- auth


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    remember: bool = False


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Password


# Students can create their own account from the sign-in page; it is always
# a student account (advisors and admins are still made by an admin).
# ALLOW_SIGNUP=0 in backend/.env turns it off.
ALLOW_SIGNUP = os.getenv("ALLOW_SIGNUP", "1").strip().lower() not in ("0", "false", "no", "off")
SIGNUPS_PER_HOUR = int(os.getenv("SIGNUPS_PER_HOUR", "5"))   # per address; 0 = no limit
_signups: dict[str, deque] = defaultdict(deque)


class SignUpRequest(BaseModel):
    # The university ID is the sign-in name.
    username: str = Field(pattern=r"^\d{6,12}$")
    name: str = Field(min_length=3, max_length=120)
    password: str = Password
    remember: bool = False
    # Picks an academic advisor of the same gender. Optional for older clients.
    gender: Literal["male", "female"] | None = None

    @field_validator("name")
    @classmethod
    def full_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value.split(" ")) < 2:
            raise ValueError("Enter your full name (at least first and family name).")
        return value


def _client_address(request: Request) -> str:
    # Same rule as the chat rate limit: through ngrok the visitor's own
    # address is the last entry of X-Forwarded-For.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _is_https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def _recent_failures(key: str) -> deque:
    now = time.monotonic()
    if len(_failures) > 5000:
        _failures.clear()
    hits = _failures[key]
    while hits and now - hits[0] > LOGIN_WINDOW_SECONDS:
        hits.popleft()
    return hits


@router.post("/auth/login")
def login(req: LoginRequest, request: Request, response: Response):
    username = store.normalize_username(req.username)
    key = f"{_client_address(request)}|{username}"
    failures = _recent_failures(key)
    if LOGIN_ATTEMPTS > 0 and len(failures) >= LOGIN_ATTEMPTS:
        raise HTTPException(
            status_code=429, detail="Too many failed sign-in attempts. Try again in a few minutes."
        )

    user = store.get_user_by_username(username)
    if user is None or not verify_password(req.password, user["password_hash"]):
        failures.append(time.monotonic())
        # The same answer for an unknown account and a wrong password.
        raise HTTPException(status_code=401, detail="Wrong ID or password.")
    if not user["active"]:
        raise HTTPException(
            status_code=403, detail="This account is disabled. Contact the system administrator."
        )
    _failures.pop(key, None)
    _start_session(user, req.remember, request, response)
    return {"user": store.public_user(user)}


def _start_session(user: dict, remember: bool, request: Request, response: Response) -> None:
    lifetime = REMEMBERED_SESSION if remember else BROWSER_SESSION
    token = store.create_session(user["id"], lifetime)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        # Without "remember me" the cookie goes when the browser closes.
        max_age=int(lifetime.total_seconds()) if remember else None,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )


@router.post("/auth/register", status_code=201)
def register(req: SignUpRequest, request: Request, response: Response):
    """A student creates their own account and is signed in straight away."""
    if not ALLOW_SIGNUP:
        raise HTTPException(status_code=403, detail="Sign-up is turned off. Ask the system administrator for an account.")
    if SIGNUPS_PER_HOUR > 0:
        now = time.monotonic()
        if len(_signups) > 5000:
            _signups.clear()
        hits = _signups[_client_address(request)]
        while hits and now - hits[0] > 3600:
            hits.popleft()
        if len(hits) >= SIGNUPS_PER_HOUR:
            raise HTTPException(status_code=429, detail="Too many new accounts from this device. Try again later.")
    try:
        user = store.create_user(req.username, req.name, "student", req.password, gender=req.gender)
    except store.UsernameTaken:
        raise HTTPException(
            status_code=409,
            detail="An account with this university ID already exists. Sign in instead, or ask the administrator to reset its password.",
        )
    if SIGNUPS_PER_HOUR > 0:
        _signups[_client_address(request)].append(time.monotonic())
    # Imported here: it loads the scheduling module.
    from .samples import ensure_sample_record

    ensure_sample_record(user)
    store.assign_least_loaded(user)
    _start_session(user, req.remember, request, response)
    return {"user": store.public_user(user)}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        store.delete_session(token)
        forget_sessions()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: dict = Depends(signed_in_user)):
    return {"user": store.public_user(user)}


@router.post("/auth/password")
def change_password(req: PasswordChange, request: Request, user: dict = Depends(signed_in_user)):
    if not verify_password(req.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="The current password is wrong.")
    if req.new_password == req.current_password:
        raise HTTPException(status_code=400, detail="Choose a password different from the current one.")
    store.set_password(
        user["id"], req.new_password, must_change_password=False,
        keep_token=request.cookies.get(SESSION_COOKIE),
    )
    forget_sessions()
    return {"ok": True}


# ---------------------------------------------------- my profile and chats


class ProfileUpdate(BaseModel):
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    major: str | None = Field(default=None, max_length=120)
    level: str | None = Field(default=None, max_length=40)


class PlannerState(BaseModel):
    # The schedule page's own state (chosen courses, locks, time range...),
    # stored as it is and handed back on the next sign-in.
    planner: dict


class ChatSave(BaseModel):
    chat: dict


@router.get("/me/profile")
def my_profile(user: dict = Depends(current_user)):
    return {"user": store.public_user(user), "profile": store.get_profile(user["id"])}


@router.put("/me/profile")
def update_my_profile(req: ProfileUpdate, user: dict = Depends(current_user)):
    changes = {k: v.strip() for k, v in req.model_dump(exclude_none=True).items()}
    return {"profile": store.update_profile(user["id"], changes)}


@router.put("/me/planner")
def save_my_planner(req: PlannerState, user: dict = Depends(current_user)):
    try:
        store.update_profile(user["id"], {"planner": req.planner})
    except ValueError as e:
        raise HTTPException(status_code=413, detail=str(e))
    return {"ok": True}


@router.get("/me/chats")
def my_chats(user: dict = Depends(current_user)):
    return {"chats": store.list_chats(user["id"])}


@router.put("/me/chats/{chat_id}")
def save_my_chat(chat_id: str, req: ChatSave, user: dict = Depends(current_user)):
    if not CHAT_ID_PATTERN.match(chat_id):
        raise HTTPException(status_code=422, detail="Invalid chat id.")
    try:
        store.save_chat(user["id"], chat_id, req.chat)
    except ValueError as e:
        raise HTTPException(status_code=413, detail=str(e))
    return {"ok": True}


@router.delete("/me/chats/{chat_id}")
def delete_my_chat(chat_id: str, user: dict = Depends(current_user)):
    store.delete_chat(user["id"], chat_id)
    return {"ok": True}


@router.delete("/me/chats")
def delete_my_chats(user: dict = Depends(current_user)):
    store.delete_chat(user["id"])
    return {"ok": True}


# ---------------------------------------------------------------- advisor


def _student_summary(student: dict, profile: dict) -> dict:
    transcript = profile.get("transcript") or {}
    return {
        **store.public_user(student),
        "major": profile.get("major") or (transcript.get("student") or {}).get("major") or "",
        "gpa": transcript.get("gpa"),
        "earned_hours": transcript.get("earned_hours"),
        "completed_count": len(transcript.get("completed") or []),
        "has_transcript": bool(transcript),
    }


def _own_students_only(staff: dict) -> str | None:
    """An advisor sees their own group of students; an admin sees everyone."""
    return staff["id"] if staff["role"] == "advisor" else None


@router.get("/advisor/students")
def students(staff: dict = Depends(require_advisor)):
    rows = store.students_with_profiles(advisor_id=_own_students_only(staff))
    return {"students": [_student_summary(s, p) for s, p in rows]}


def student_detail(student_id: str) -> dict | None:
    """What an advisor sees about a student (also shown with their tickets)."""
    user = store.get_user(student_id)
    if user is None or user["role"] != "student":
        return None
    # The academic profile and the saved schedule choices. Chat messages stay
    # private to the student; only their number is shown.
    return {
        "user": store.public_user(user),
        "profile": store.get_profile(student_id),
        "chat_count": store.count_chats(student_id),
    }


@router.get("/advisor/students/{student_id}")
def student(student_id: str, staff: dict = Depends(require_advisor)):
    detail = student_detail(student_id)
    mine = _own_students_only(staff)
    # Another advisor's student answers like a missing one.
    if detail is None or (mine and detail["user"].get("advisor_id") != mine):
        raise HTTPException(status_code=404, detail="Student not found.")
    return detail


# ------------------------------------------------------- admin: accounts


class NewUser(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    name: str = Field(min_length=1, max_length=120)
    role: Literal["student", "advisor"]
    gender: Literal["male", "female"] | None = None


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: bool | None = None
    role: Literal["student", "advisor", "admin"] | None = None
    # A student's academic advisor: an advisor's id, or "" / null for none.
    # Leaving the field out keeps the current advisor.
    advisor_id: str | None = Field(default=None, max_length=64)
    # "male", "female", or "" for not given. Leaving it out keeps it.
    gender: Literal["male", "female", ""] | None = None


@router.get("/admin/users")
def users(_: dict = Depends(require_admin)):
    all_users = store.list_users()
    names = {u["id"]: u["name"] for u in all_users if u["role"] == "advisor"}
    counts = store.advisor_counts()
    result = []
    for u in all_users:
        item = store.public_user(u)
        item["advisor_name"] = names.get(u.get("advisor_id")) if u["role"] == "student" else None
        if u["role"] == "advisor":
            item["student_count"] = counts.get(u["id"], 0)
        result.append(item)
    return {"users": result}


@router.post("/admin/users", status_code=201)
def add_user(req: NewUser, _: dict = Depends(require_admin)):
    password = temporary_password()
    try:
        user = store.create_user(
            req.username, req.name, req.role, password, must_change_password=True, gender=req.gender
        )
    except store.UsernameTaken:
        raise HTTPException(status_code=409, detail="This ID is already used by another account.")
    # Imported here: it loads the scheduling module.
    from .samples import ensure_sample_record

    ensure_sample_record(user)
    store.assign_least_loaded(user)
    user = store.get_user(user["id"])
    # Shown to the admin once; only its hash is stored.
    return {"user": store.public_user(user), "temporary_password": password}


def _managed_user(user_id: str) -> dict:
    user = store.get_user(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found.")
    return user


@router.patch("/admin/users/{user_id}")
def edit_user(user_id: str, req: UserUpdate, admin: dict = Depends(require_admin)):
    user = _managed_user(user_id)
    if req.active is False and user["id"] == admin["id"]:
        raise HTTPException(status_code=400, detail="You can't disable your own account.")
    # Also keeps at least one admin: the one making the change stays admin.
    if req.role is not None and req.role != user["role"] and user["id"] == admin["id"]:
        raise HTTPException(status_code=400, detail="You can't change your own role.")
    new_role = req.role if req.role != user["role"] else None
    change_gender = "gender" in req.model_fields_set
    gender = (req.gender or None) if change_gender else user["gender"]
    advisor_id = None
    change_advisor = "advisor_id" in req.model_fields_set
    if change_advisor:
        if user["role"] != "student" or new_role is not None:
            raise HTTPException(status_code=400, detail="Only a student account can have an academic advisor.")
        advisor_id = (req.advisor_id or "").strip() or None
        if advisor_id:
            advisor = store.get_user(advisor_id)
            if advisor is None or advisor["role"] != "advisor" or not advisor["active"]:
                raise HTTPException(status_code=400, detail="Choose an active advisor account.")
            if not store.same_gender({"gender": gender}, advisor):
                raise HTTPException(
                    status_code=400,
                    detail="Female students are advised by female advisors and male students by male advisors.",
                )
    store.update_user(user_id, name=req.name, active=req.active, role=new_role)
    if change_gender and gender != user["gender"]:
        store.set_gender(user_id, gender)
    if change_advisor:
        store.set_advisor(user_id, advisor_id)
    forget_sessions()
    return {"user": store.public_user(store.get_user(user_id))}


@router.post("/admin/users/{user_id}/reset-password")
def reset_password(user_id: str, admin: dict = Depends(require_admin)):
    user = _managed_user(user_id)
    if user["id"] == admin["id"]:
        raise HTTPException(
            status_code=400, detail="Change your own password from the account menu instead."
        )
    password = temporary_password()
    store.set_password(user_id, password, must_change_password=True)
    forget_sessions()
    return {"temporary_password": password}
