# Smart Academic Advising System (GP2, Group M3)

A web system for students, academic advisors and admins at the College of
Computer and Information Sciences, Imam Mohammad Ibn Saud Islamic University
(IMSIU). Its core is an Arabic RAG chatbot that answers questions about the
university's academic regulations **only from the official documents**, with a
citation (document, page and article) for every answer.

---

## 1. The problem and what the project does

Students ask the same regulation questions again and again (withdrawal,
academic warning, internal transfer, study plans...). The answers are spread
over dozens of PDFs and web pages, often scanned, and advisors spend their
time answering them by hand. General chatbots make answers up.

This system:

- **Answers regulation questions in Arabic** from the official IMSIU documents
  in [`docs/`](docs/), and shows where each answer came from. If the documents
  don't answer a question, it says so instead of guessing.
- **Asks the student to clarify** an unclear question (up to 2 times), then
  offers to open an **advising ticket** with the student's own academic advisor.
- **Builds a study schedule** for next semester with a constraint solver (CSP),
  from the student's transcript and the offered course sections.
- Gives **advisors** a ticket inbox and each student's academic profile, and
  gives **admins** document management (upload, replace, OCR) and accounts.

## 2. Technologies and versions

| part | technology | version |
| --- | --- | --- |
| Language | Python | 3.11 – 3.13 |
| Backend API | FastAPI + Uvicorn | FastAPI 0.115+, Uvicorn 0.30+ |
| RAG framework | LlamaIndex | core 0.14.x |
| Answer model (default) | Qwen3.8 27B via Groq (any OpenAI-compatible API) | `qwen/qwen3.8-27b` |
| Offline fallback model | Ollama `llama3.2:3b` | — |
| Embeddings | Ollama `bge-m3` (1024-dim, multilingual) | — |
| Vector store + app database | Supabase Postgres + pgvector | — |
| PDF reading / OCR | PyMuPDF 1.28+, pdfplumber 0.11+, EasyOCR 1.7+ | — |
| Frontend | Plain HTML, CSS and JavaScript (no build step) | — |
| Public link (optional) | ngrok via pyngrok | 7.x |
| Package manager | uv | latest |
| Tests | pytest 8.3+, RAGAS 0.4.3 | — |

Exact versions are pinned in [`pyproject.toml`](pyproject.toml) and
[`uv.lock`](uv.lock).

## 3. Requirements and dependencies

Install these first:

- **Python 3.11, 3.12 or 3.13**
- **[uv](https://docs.astral.sh/uv/)** – `python -m pip install uv`
- **[Ollama](https://ollama.com/download)** – runs the embedding model locally
  (about 1.2 GB for `bge-m3`)
- **A Supabase project** (free tier is enough) – holds the vector index and
  the accounts, chats and tickets
- **A Groq API key** (free) – https://console.groq.com/keys
- *(optional)* an **ngrok** account for a public link

Python packages are installed by `uv sync` from `pyproject.toml`. Extra groups:
`dev` (pytest, mypy) and `eval` (RAGAS).

## 4. Installation and running, step by step

```bash
# 1) Get the code
git clone https://github.com/T5xb/SmartAcademicSystem.git
cd SmartAcademicSystem

# 2) Install Python packages (creates .venv)
python -m pip install uv
uv sync --extra dev

# 3) Download the embedding model
ollama pull bge-m3

# 4) Create your settings file, then fill it in (see section 5)
copy src\.env.example src\.env        # Windows
# cp src/.env.example src/.env        # macOS / Linux

# 5) Build the search index from docs/ (first time only)
.venv/Scripts/python.exe -c "from src.generate import generate_index; generate_index()"

# 6) Start the server
.venv/Scripts/python.exe fastapi_app.py
```

Then open **http://localhost:8000** and sign in (see section 6).

On Windows you can double-click instead of step 6:

- `Start-API.bat` – starts the server and opens the browser.
- `Start-Public.bat` – the same, plus a public ngrok link to share
  (`.venv/Scripts/python.exe fastapi_app.py --public`).

> **Teammates:** the team's Supabase index is already built. Skip step 5 —
> it drops and rebuilds the shared table.

Notes:

- Open the pages from the server address, not from disk: the sign-in cookie
  only works with the server the page came from.
- Step 5 rebuilds the `data_academic_advising` table from scratch every time.
  The admin page can also rebuild it after documents change.

## 5. Environment variables

All settings live in `src/.env` (git-ignored — **never commit it**). Copy
[`src/.env.example`](src/.env.example) and fill in your own values. Get the
team's real keys privately, never through the repository.

| variable | required | what it is | example / default |
| --- | --- | --- | --- |
| `LLM_PROVIDER` | no | `hosted` or `ollama`; blank = `hosted` if a key exists | `hosted` |
| `LLM_API_BASE` | yes (hosted) | OpenAI-compatible API address | `https://api.groq.com/openai/v1` |
| `LLM_API_KEY` | yes (hosted) | your API key | `<your-groq-key>` |
| `LLM_MODEL` | yes (hosted) | model name | `qwen/qwen3.8-27b` |
| `MODEL` | no | local Ollama model for the offline fallback | `llama3.2:3b` |
| `EMBEDDING_PROVIDER` | no | `ollama` (local) or `openai` | `ollama` |
| `EMBEDDING_MODEL` | no | embedding model | `bge-m3` |
| `EMBED_DIM` | no | vector width, must match the model | `1024` |
| `OLLAMA_BASE_URL` | no | Ollama address | `http://127.0.0.1:11434` |
| `SUPABASE_DB_URL` | **yes** | Supabase Postgres connection string (Project Settings → Database → URI) | `postgresql://postgres.<ref>:<password>@<host>:5432/postgres` |
| `PGVECTOR_TABLE` | no | index table name | `academic_advising_v3` |
| `TOP_K` | no | document chunks retrieved per question | `8` |
| `MAX_CLARIFY_ATTEMPTS` | no | clarifying questions before suggesting a ticket | `2` |
| `PRESET_PASSWORD` | no | password of the preset accounts | `test12345` |
| `NEXT_PUBLIC_STARTER_QUESTIONS` | no | suggested questions on the chat page (JSON list) | see `.env.example` |
| `CHAT_RATE_LIMIT` | no | chat questions per minute per address (0 = off) | `60` |
| `LOGIN_ATTEMPTS` | no | wrong passwords allowed per 5 minutes (0 = off) | `8` |
| `CORS_ORIGINS` | no | other sites allowed to call the API (comma-separated) | — |
| `NGROK_AUTHTOKEN` | no | for the public link | `<your-ngrok-token>` |
| `NGROK_DOMAIN` | no | free ngrok static domain, keeps the same link | — |
| `RAGAS_JUDGE_MODEL` | no | judge model for the RAGAS tests | `openai/gpt-oss-20b` |

Only public regulation text is sent to the hosted model — never student data.

## 6. How to use it and main features

### Sign in

The first start creates preset accounts, all with the password in
`PRESET_PASSWORD` (default `test12345`). Students can also create their own
account from the sign-up form.

| ID | role | what they can do |
| --- | --- | --- |
| `admin` | admin | source documents (view, upload, replace, remove, OCR), index rebuild, accounts (add, disable, reset password), course offerings Excel file |
| `advisor` … `advisor5` | academic advisor | tickets from their own students, student list and each student's academic profile |
| `441000001` … `441000025` | student | chatbot, schedule planner, profile, advising tickets |

Each advisor has five students; female students have female advisors and male
students male advisors.

### Main features

- **Chatbot** (`chatbot-page`) – ask in Arabic, get an answer with the source
  document, page and article. Chats are saved to the account.
- **Clarify, then ticket** – an unclear question gets up to 2 clarifying
  questions, then an "Open an advising ticket" button with the question filled in.
- **Advising tickets** – a round button on every student page. The student
  chats with their advisor inside the ticket; the advisor can reply, resolve
  and reopen it, and sees the student's academic profile.
- **Schedule planner** (`schedule-page`) – upload or read the transcript, pick
  courses, and the CSP solver builds a schedule with no time clashes; it
  explains why a schedule is not possible when it isn't.
- **Admin page** – manage source documents (with OCR for scanned PDFs),
  rebuild the index, manage accounts and the course offerings Excel file.
- **Arabic / English interface** and **dark / light mode** on every page.

### Using the API directly

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"ما هي إجراءات الانسحاب من مقرر؟"}'
```

Other routes: `GET /api/health` (server status), `GET /api/starters`
(suggested questions), `/api/schedule/*` (schedule planner). Full design:
[ARCHITECTURE.md](ARCHITECTURE.md).

## 7. Screenshots and demo

Screenshots are in [`docs/screenshots/`](docs/screenshots/).

**Chatbot** – an Arabic answer with numbered citations and its source document:

![Chatbot answering with a citation](docs/screenshots/chatbot.jpg)

**Schedule planner** – four courses picked, 24 clash-free schedules generated:

![Schedule planner](docs/screenshots/schedule.jpg)

**Sign in / create account:**

![Sign-in page](docs/screenshots/sign-in.jpg)

**Live demo:** there is no permanent hosted demo. Run `Start-Public.bat` to
get a public link; it works only while that window and the laptop stay on.

## 8. Running the tests

**Unit tests** (pytest, no external services needed for most of them):

```bash
uv sync --extra dev
uv run pytest
```

**RAGAS evaluation** – 50 test cases against the real running system (live
index, Ollama and the hosted model, with a throwaway accounts database). RAG
answers are scored by an LLM judge; the other tasks by RAGAS ExactMatch /
StringPresence.

```bash
uv sync --extra eval
.venv/Scripts/python.exe -m evaluation.ragas_suite                  # all 50 cases
.venv/Scripts/python.exe -m evaluation.ragas_suite --only TC-11     # chosen cases
```

Results go to `output/ragas/`. A full run uses about 160K of the judge's 200K
free daily tokens, so re-run only the cases you changed.

---

## Project structure

| path | what it is |
| --- | --- |
| `fastapi_app.py` | server entry point (API + web pages on port 8000) |
| `src/` | RAG pipeline: settings, indexing, retrieval, citations, clarifying questions |
| `src/accounts/` | accounts, sessions, roles, tickets, document management |
| `src/scheduling/` | CSP schedule generator and transcript import |
| `frontend/` | web pages: sign-in, welcome, chatbot, schedule, profile, advisor, admin |
| `docs/` | official regulation documents the answers come from |
| `scripts/ocr_pdf.py` | OCR for scanned PDFs |
| `tests/` | pytest suite |
| `evaluation/` | RAGAS test suite |

## Architecture in short

| layer | where it runs |
| --- | --- |
| Answer generation | hosted, any OpenAI-compatible API (default Qwen3.8 27B on Groq) |
| Vector store, accounts, tickets | Supabase Postgres + pgvector (tables `data_*` and `sas_*`) |
| Embeddings | local Ollama `bge-m3`, at index time and for every question |
| OCR | local, when documents are added |

Switching the hosted provider (Groq → OpenRouter, Together, vLLM...) is three
variables (`LLM_API_BASE`, `LLM_API_KEY`, `LLM_MODEL`), no code change. With
`LLM_PROVIDER` blank and no key, it falls back to local Ollama so the demo
still answers. To go fully hosted, set `EMBEDDING_PROVIDER=openai`,
`OPENAI_API_KEY` and `EMBED_DIM=1536`, then rebuild the index.

Passwords are stored as scrypt hashes; the session is an HttpOnly cookie.
