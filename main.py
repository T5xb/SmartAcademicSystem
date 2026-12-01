
import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv("backend/.env")

# Imported after load_dotenv() so DATA_DIR picks up an .env override, if any.
from backend.accounts import documents, store  # noqa: E402
from backend.accounts.api import router as accounts_router  # noqa: E402
from backend.accounts.deps import current_user  # noqa: E402
from backend.accounts.tickets import router as tickets_router  # noqa: E402
from backend.chatbot.clarify import MAX_HISTORY  # noqa: E402
from backend.chatbot.vector_store import DATA_DIR  # noqa: E402
from backend.scheduling.api import admin_router as courses_admin_router  # noqa: E402
from backend.scheduling.api import router as schedule_router  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gp2-chatbot")

workflow = None
# Suggested questions for the chat page, read once from .env at startup.
starter_questions: list = []


def _load_workflow() -> None:
    global workflow
    from backend.chatbot.chat_workflow import create_workflow

    workflow = create_workflow()


def _warm_up_embeddings() -> None:
    """
    Ollama loads bge-m3 into memory on the first embedding, which made the
    first student question after a start take ~40 s. Embedding one phrase in
    the background right after startup moves that wait off the first user.
    """
    from llama_index.core import Settings

    started = time.monotonic()
    try:
        Settings.embed_model.get_query_embedding("الإنذار الأكاديمي")
        logger.info("Embedding model warmed up in %.1f s", time.monotonic() - started)
    except Exception:
        # Only an optimisation: the first real question still works, just slower.
        logger.warning("Embedding warm-up failed (is Ollama running?)", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global starter_questions

    created = store.seed_preset_accounts()
    if created:
        logger.info("Created preset accounts: %s", ", ".join(created))
    linked = store.assign_unlinked_once()
    if linked:
        logger.info("Gave %d existing students an academic advisor", linked)
    from backend.accounts.samples import seed_sample_records

    sampled = seed_sample_records()
    if sampled:
        logger.info("Added sample academic records for: %s", ", ".join(sampled))

    logger.info("Loading index and building workflow...")
    try:
        _load_workflow()
    except Exception:
        # Without the chatbot (missing key in backend/.env, Ollama not
        # running...) the other pages still work; /api/chat says what is wrong.
        logger.exception(
            "The chatbot could not start. Check backend/.env (LLM_API_KEY, "
            "OLLAMA_BASE_URL, SUPABASE_DB_URL) and that Ollama is running. "
            "The other pages still work."
        )
    threading.Thread(target=_warm_up_embeddings, name="embed-warmup", daemon=True).start()
    # After the admin rebuilds the index, the chatbot switches to it.
    documents.on_index_rebuilt = _load_workflow

    starter_raw = os.getenv("NEXT_PUBLIC_STARTER_QUESTIONS", "[]")
    try:
        starter_questions = json.loads(starter_raw)
    except json.JSONDecodeError:
        starter_questions = []

    logger.info("Ready.")
    yield


app = FastAPI(title="GP2 RAG Chatbot", lifespan=lifespan)

# The GP2 pages are served by this server (/app). Signing in needs that: the
# session cookie is only sent to the server the page came from, so a page
# opened straight from disk (file://) reaches the public routes only.
# Override with a comma-separated CORS_ORIGINS list to lock this down.
cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# Sign-in, the user's own data, advisors, user management, source files.
app.include_router(accounts_router)
app.include_router(documents.router)
# Advising tickets: students open them, advisors answer and close them.
app.include_router(tickets_router)

# Study-schedule generator (CSP) used by frontend/schedule-page; signed-in
# users only.
app.include_router(schedule_router, dependencies=[Depends(current_user)])
# The admin edits the offered courses, sections and seats as an Excel file.
app.include_router(courses_admin_router)

# The source documents. The chat links to the study-plan files here, so the
# mount is needed for those links to open.
app.mount("/data", StaticFiles(directory=DATA_DIR), name="data")

# The GP2 web pages (sign-in, welcome, chatbot, schedule) are served from the
# same server, so one run and one link (local or public) is all a user needs.
# The folder layout is kept, so the pages' relative links keep working.
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend")


class _FreshStaticFiles(StaticFiles):
    """Pages and scripts are checked with the server on every load, so a
    browser never keeps running an old script after the pages change."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/app", _FreshStaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


class ChatTurn(BaseModel):
    role: Literal["user", "bot"]
    text: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    # The conversation so far (oldest first), used only to count the bot's
    # clarifying questions in this chat. Not stored.
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)


class ChatResponse(BaseModel):
    response: str
    # {"summary": question} when the reply suggests an advising ticket; the
    # chat page offers to open the ticket form pre-filled with it.
    ticket: dict | None = None


@app.get("/api/health")
async def health():
    return {"status": "ok", "ready": workflow is not None}


@app.get("/api/starters")
async def starters():
    return {"questions": starter_questions}


# Chat questions allowed per minute from one address (0 = no limit). Each
# question can cost a call to the hosted LLM, and the public link is open.
CHAT_RATE_LIMIT = int(os.getenv("CHAT_RATE_LIMIT", "60"))
_chat_hits: dict[str, deque] = defaultdict(deque)


def _client_address(request: Request) -> str:
    # Through the ngrok tunnel every visitor arrives from 127.0.0.1; the
    # tunnel adds the visitor's own address at the end of X-Forwarded-For.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _check_chat_rate(request: Request) -> None:
    if CHAT_RATE_LIMIT <= 0:
        return
    now = time.monotonic()
    if len(_chat_hits) > 5000:  # forget addresses that went quiet
        for address in [a for a, h in _chat_hits.items() if not h or now - h[-1] > 60]:
            del _chat_hits[address]
    hits = _chat_hits[_client_address(request)]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= CHAT_RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too many questions in a short time. Please wait a minute and try again.",
        )
    hits.append(now)


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request, _: dict = Depends(current_user)):
    _check_chat_rate(request)
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message is empty.")
    if workflow is None:
        raise HTTPException(
            status_code=503,
            detail="The chatbot is not running: check backend/.env and that Ollama is running, then restart the server.",
        )
    try:
        history = [t.model_dump() for t in req.history[-MAX_HISTORY:]]
        response, ticket = await workflow.respond(message, history)
    except Exception:
        # Retrieval or the LLM provider failed (rate limit, network, DB);
        # the front end shows this detail in its error card.
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=502,
            detail="The advising service could not generate an answer right now. Please try again.",
        )
    return ChatResponse(response=response, ticket=ticket)


@app.get("/", include_in_schema=False)
async def index():
    # The welcome page sends visitors without a session to sign-in first.
    return RedirectResponse("/app/welcome-page/index.html?v=2")


def _start_public_tunnel(port: int) -> str | None:
    """
    Open an ngrok tunnel to this server and return its public https URL.

    Uses NGROK_AUTHTOKEN from backend/.env, or a token already saved in ngrok's
    own config. NGROK_DOMAIN (optional) pins a free static ngrok domain so
    the link stays the same between runs.
    """
    from pyngrok import ngrok

    token = os.getenv("NGROK_AUTHTOKEN")
    if token:
        ngrok.set_auth_token(token)
    domain = (os.getenv("NGROK_DOMAIN") or "").strip()
    options = {"domain": domain} if domain else {}
    try:
        return ngrok.connect(port, "http", **options).public_url
    except Exception:
        logger.exception("Could not open the public ngrok tunnel")
        return None


if __name__ == "__main__":
    import sys
    import threading
    import webbrowser

    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    local_url = f"http://localhost:{port}"
    print(f"\n>>> Local (this machine):  {local_url}", flush=True)

    if "--public" in sys.argv:
        public_url = _start_public_tunnel(port)
        if public_url:
            print(f">>> Public (share it):     {public_url}\n", flush=True)
        else:
            print(">>> No public link: check NGROK_AUTHTOKEN in backend/.env\n", flush=True)

    # --no-open wins, so the auto-start shortcut doesn't pop a browser at login.
    if "--open" in sys.argv and "--no-open" not in sys.argv:
        # Give the index a few seconds to load before the browser asks for pages.
        threading.Timer(3.0, webbrowser.open, args=(local_url,)).start()

    uvicorn.run(app, host="0.0.0.0", port=port)
