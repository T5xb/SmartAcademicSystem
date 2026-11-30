# Architecture & Design Decisions

Reference for the team (Group M3) and raw material for the GP2 report.
Covers how the RAG chatbot works end to end, and *why* each piece is the
way it is. Code comments stay short and point here.

---

## 1. What this is (and what it is not)

No model was trained or fine-tuned. This is **Retrieval-Augmented
Generation (RAG)**: a general-purpose LLM is handed the relevant passage
from the official regulations *inside each prompt*, and answers only from
that. Fine-tuning would need large training sets and GPU hours, and would
still leave answers unattributable — RAG keeps every answer traceable to a
document, page and article, which is what an academic-regulations
assistant actually needs.

Implements GP1 Use Case 2 (*Ask Academic Question via Chatbot*) and
Use Case 3 (*Receive Source-Based Answer*). CSP study-schedule generation
and transcript import are in `backend/scheduling/` (section 7); accounts and
role-based access (student, advisor, admin) are in `backend/accounts/`.

## 2. Request flow

```
Arabic question
      │
      ▼  bge-m3 via local Ollama
question → 1024-dim vector
      │
      ▼  cosine distance, exact scan over all chunks
Supabase Postgres + pgvector → top 14 chunks
      │
      ▼  ScopeFilter: drop graduate-studies files unless asked (§4.8)
top 8 chunks
      │
      ▼  Arabic prompt: chunks + question + strict rules
Qwen3.8 27B via Groq (OpenAI-compatible API)
      │
      ▼  code (not the LLM) resolves citation ids → real sources
answer + "المصادر" section
```

Files: [backend/settings.py](../backend/settings.py) (models) →
[backend/chatbot/vector_store.py](../backend/chatbot/vector_store.py) (vector store) →
[backend/chatbot/query_engine.py](../backend/chatbot/query_engine.py) (retriever) →
[backend/chatbot/citation.py](../backend/chatbot/citation.py) (prompts + citations) →
[backend/chatbot/clarify.py](../backend/chatbot/clarify.py) (unclear questions, §4.6) →
[backend/chatbot/chat_workflow.py](../backend/chatbot/chat_workflow.py) (orchestration).

## 3. Indexing pipeline (`build-index`)

[backend/chatbot/build_index.py](../backend/chatbot/build_index.py) loads `knowledge_base/`, chunks it, embeds it and
writes to Supabase. Three loaders, because Arabic documents break the
defaults:

| Input | Problem | Solution |
| --- | --- | --- |
| Text PDFs | LlamaIndex's default pypdf reader scrambles RTL word order | PyMuPDF instead ([backend/document_loaders/pdf_loader.py](../backend/document_loaders/pdf_loader.py)) |
| Scanned PDF (35 pages) | No text layer at all — `get_text()` returned 0 chars | EasyOCR (ar+en) via [scripts/ocr_pdf.py](../scripts/ocr_pdf.py), run from the admin page or by hand |
| `.docx` | none | `SimpleDirectoryReader` |

Both PDF and OCR loaders emit **one Document per page**, so `page_label`
survives into chunk metadata — that is where citation page numbers come
from.

OCR needed two engineering fixes: it kept dying from out-of-memory
(solved with `dpi=130` and `canvas_size=1280`, since the detector's
memory scales with the square of canvas size), and a crash lost all
progress (solved by flushing each page to disk immediately and skipping
already-completed pages on restart).

**Chunking:** 400 chars with 80 overlap. The default 1024 merged
unrelated content into one chunk (a cover page + a decree + several
definitions), which confused the model even when the right fact was
present. Overlap prevents an article being cut mid-sentence.

**FAQ files** are first split into one document per question and its
answer (`_split_faq` in build_index.py). Split by size, a one-line answer
ended up at the tail of an unrelated chunk and ranked ninth — outside the
top 8 (found by the RAGAS tests, §5). Built into table
`data_academic_advising_v3`, which `backend/.env` uses since the final RAGAS
run (the old v2 table is kept as a fallback).

## 4. Key decisions

### 4.1 Embeddings: `bge-m3`, kept local

Originally `nomic-embed-text`, which is English-trained. Arabic questions
matched the right Arabic chunk only weakly — the correct article often
ranked low, which is why `TOP_K` had been pushed to 12 just to catch
it. `bge-m3` is explicitly multilingual and ranks the correct article
near the top in spot checks, so `TOP_K` came down to 8 (less noise in
the context).

Kept local rather than hosted: no extra key or spend, reproducible
offline, and query embedding is fast enough on CPU. **Cost of this
choice:** embeddings run per *query* too, not only at index time, so a
deployed instance needs a reachable Ollama — the system is not purely
serverless. To go fully hosted: `EMBEDDING_PROVIDER=openai`,
`EMBED_DIM=1536`, install `llama-index-embeddings-openai` (not in the
project's dependencies), then re-run `build-index` (vectors must be rebuilt;
pgvector fixes column width at creation).

### 4.2 LLM: Qwen3.8 27B, hosted, provider-agnostic

Tried on real questions from `knowledge_base/` rather than chosen by reputation
(spot checks, not a scored benchmark):

| Model | Outcome |
| --- | --- |
| `qwen/qwen3.8-27b` | full answer, **a citation per fact** — chosen |
| `openai/gpt-oss-120b` | correct, but lumps all citations at the end |
| `allam-2-7b` (SDAIA) | repeated itself, no usable citations |
| `llama3.2:3b` (local baseline) | mixes languages mid-sentence, drops citations |

ALLaM was tried specifically because a Saudi Arabic-first model suits an
IMSIU project — it failed on merit (7B, 4096-token context), so the
decision rests on what it produced, not preference.

Built on `OpenAILike`, **not** a vendor-specific client, so moving to
OpenRouter / Together / self-hosted vLLM is three env vars and no code
change. Qwen stays the model family; only the provider is swappable.

Why hosted at all — GP1 §3.3.2 requires *"respond within an acceptable
time"* and *"support multiple users simultaneously"*. A CPU-only local
model is slow and serves one user. "Fully local" appears nowhere in
GP1; the hosted path violates no stated requirement, and only public
regulation text is ever sent (no student data).

The local Ollama path is kept as the offline fallback and as the
baseline for the report.

### 4.3 Vector store: Supabase Postgres + pgvector

Replaced a local `chroma_db/` folder, which meant every app instance
needed its own copy on its own disk and lost it on restart with ephemeral
storage. Managed Postgres is shared, durable and reachable by several
instances — what "multiple users simultaneously" actually requires.

Uses `llama-index-vector-stores-postgres` (`PGVectorStore`) rather than
the `-supabase` package: Supabase *is* Postgres with pgvector so both
reach the same database, but the postgres integration is actively
maintained, has real metadata-filter support (our citations depend on
metadata), and keeps any Postgres host viable later.

**Similarity:** pgvector's `cosine_distance` (`<=>`). Worth noting for the
report — the previous Chroma setup defaulted to L2, which only *ranked*
equivalently to cosine because bge-m3 vectors are unit-normalised. This
is now literally cosine similarity.

**No ANN index on purpose.** No `hnsw_kwargs`, so pgvector does an exact
scan. At this corpus size that is cheap, and it is more
accurate — HNSW is approximate and can miss the true nearest chunk, which
for a cited answer is a wrong-source risk. Revisit at thousands of chunks
(parameters are in [backend/chatbot/vector_store.py](../backend/chatbot/vector_store.py)).

### 4.4 Two connection gotchas (both were silent failures)

1. **Direct connection is unusable on our network.** Supabase serves
   `db.<ref>.supabase.co` over **IPv6 only**, and the dev machine has no
   IPv6 route (100% packet loss). The **session pooler** host
   (`aws-0-ap-southeast-1.pooler.supabase.com:5432`, IPv4) is required —
   Supabase's own dashboard recommends it "when connecting via an IPv4
   network".
2. **`sslmode` and prepared statements.** Supabase URIs carry
   `?sslmode=require`, which psycopg2 understands and asyncpg rejects — so
   the async URL is stripped of it (TLS is still negotiated). And the
   transaction-mode pooler (port 6543) cannot keep per-session prepared
   statements, which asyncpg uses by default; that surfaces as
   intermittent `prepared statement ... already exists` errors under
   concurrency — exactly what a shared demo produces. Fixed with
   `prepared_statement_cache_size=0` (SQLAlchemy's documented fix for
   pgbouncer-style poolers). See `sqlalchemy_urls` in
   [backend/chatbot/vector_store.py](../backend/chatbot/vector_store.py).

### 4.5 Citations are built by code, never by the LLM

The model emits only an opaque `[citation:<node_id>]` tag. Our code maps
that id back to the **actual retrieved chunk** and prints its real file
name, page and article. Asking an LLM to transcribe a filename and page
number invites a confidently wrong source; copying an opaque id it was
just given is a far easier task. Tags matching no retrieved node are
dropped rather than shown.

Article numbers are extracted by regex from chunk text. The original
pattern matched `المادة` + one token, which collapsed **المادة الثانية
عشرة** (art. 12), **المادة الثانية والعشرون** (art. 22) and **المادة
الثانية** (art. 2) into the same label — citations pointed at the wrong
article — and also matched OCR noise like `المادة )`. The current pattern
uses a closed ordinal set plus an optional "tens" tail (including the
missing-waw spelling the OCR produces): 50 articles matched, zero noise.

### 4.6 Unclear or unanswered questions: clarify first, then a ticket

When the documents don't answer, or the message has no topic at all
("عندي مشكلة"، "ممكن سؤال؟"), the bot asks the student to clarify instead of
sending them straight to advising ([backend/chatbot/clarify.py](../backend/chatbot/clarify.py)):

1. Detection: the model's no-answer sentinel (as before, emitted by the
   model, interpreted by code), or a message that only says "I have a
   question" with no topic word — that one skips retrieval and the LLM.
2. Up to `MAX_CLARIFY_ATTEMPTS` (default 2) short clarifying questions in
   the group's style. The student's answers are searched together with
   their first message, so "عندي مشكلة بالغياب" + "كم النسبة اللي تحرمني؟"
   is one question.
3. Still nothing: the reply suggests opening a ticket with academic
   advising, and the chat page offers an "Open an advising ticket" button.

The attempt count comes from the last messages the chat page sends with
each question (`history` in `POST /api/chat`), so nothing is stored on the
server. Clarifying replies carry a fixed marker (`🤔|`) that code, not the
model, writes and later counts.

**Advising tickets** ([backend/accounts/tickets.py](../backend/accounts/tickets.py)):
when the reply suggests a ticket, `/api/chat` also returns `ticket:
{summary}`, which pre-fills the student's ticket form
([frontend/shared/tickets.js](../frontend/shared/tickets.js), a floating button
on every student page). Tickets (`sas_tickets`) and their messages
(`sas_ticket_messages`) live in the accounts database; the student's name and
university ID are taken from the account. Statuses: `new` → `in_progress`
(first advisor reply) → `closed` (shown as "Resolved"; set by "Mark
resolved" or by a reply sent with `close: true`), and an advisor can reopen
it. Students use `GET/POST /api/tickets`, `GET /api/tickets/{id}` and
`POST /api/tickets/{id}/messages`; advisors and admins use
`/api/advisor/tickets` (list, `overview`, `{id}` with the student's academic
profile, `{id}/messages`, `{id}/close`, `{id}/reopen`).

### 4.7 Free-tier limits shaped two settings

Groq's free tier enforces an output-tokens-per-minute budget against each
request's *expected* output. With `max_tokens` unset, that expectation is
the model's full 16384-token limit, which alone exceeds the budget and
returns 429 **before generating any text**. Hence `max_tokens=900`
(a grounded answer runs ~300) and `max_retries=3`.

`context_window` is the model's real limit (131042, read from Groq's live
model list), not LlamaIndex's 3900-token fallback for unknown model ids —
that fallback would have split our retrieved chunks across several needless
"refine" calls.

### 4.8 Answer scope: undergraduate rules, only what was asked

Graduate-studies regulations use nearly the same wording as the
undergraduate ones but different numbers (an academic warning below 3.75,
not 2.00), so they ranked high and leaked into answers. `ScopeFilter`
([backend/chatbot/query_engine.py](../backend/chatbot/query_engine.py)) retrieves `TOP_K + 6` chunks, drops chunks
from graduate-studies files unless the question mentions graduate studies,
and keeps the best `TOP_K`. The prompt ([backend/chatbot/citation.py](../backend/chatbot/citation.py))
also says the student is an undergraduate, to answer only what was asked,
and to write a closing action line only when the context states it (the
model had been inventing general advice). Rule questions that start with
"متى" (يحرم، شروط، نسبة…) skip the calendar shortcut, and "متى" alone no
longer adds the calendar term to the query. `CCIS_Academic_Advising_Guide`
counts as graduate: it is the Information Management master's guide,
although its name does not say so. The answer's first line must be a full
sentence about the question's own subject (not a fragment such as «مقرر
أو مقررين فقط»), and تأجيل / اعتذار / «بدون عذر» no longer share glossary
terms.

## 5. Measured results

Measured with a RAGAS-only suite ([evaluation/ragas_suite.py](../evaluation/ragas_suite.py)):
54 test cases over every task, run against the real server, index and
model. RAG answers are scored on nine golden questions whose reference
answers are copied from the official FAQ; the judge is gpt-oss-20b, a
different model from Qwen.

| Run | Result |
| --- | --- |
| Run 3 (first complete, before fixes) | 42/50 passed. RAG means: faithfulness 0.76, answer relevancy 0.80, context precision 0.56, context recall 0.78, answer correctness 0.65 |
| Run 4 (failed cases, after fixes) | TC-08 answer correctness 0.45 → 0.99; TC-06/TC-41 0.46 → 0.78; TC-50 fixed |
| Run 5 (no-judge cases, index v3) | 40/40 passed |
| Run 6 (all cases, index v3) | 46/50 passed; fragment and second-person answers, too broad glossary terms, and a master's-program guide not caught by ScopeFilter |
| Runs 7–9 (after those fixes) | 4/4, 7/7 and 40/40: **all 50 pass**. RAG means: faithfulness 1.00, answer relevancy 0.84, context precision 0.81, context recall 1.00, answer correctness 0.95 |
| Run 10 (2026-11-28, 54 cases: TC-51…54 added for advisor groups, sign-up, course Excel file, tickets to own advisor) | **54/54 pass** after TC-33/TC-35 were changed to read the current course data (more sections had been added). RAG means: faithfulness 1.00, answer relevancy 0.84, context precision 0.81, context recall 1.00, answer correctness 0.94 |

The pytest unit tests also pass. The defects found and their fixes are
listed in the report's Chapter 6. Response time (2026-11-28, project laptop):
chatbot answer 2.9 s average / 8.1 s slowest over the nine golden questions,
quick answers under 0.1 s, five-course schedule 0.04 s. Concurrency is unmeasured.

## 6. Known gaps

- No conversational memory — each question is answered independently.
- **RAGAS evaluation is expensive on the free tier.** A full run needs
  about 160K judge tokens (about 15 judge calls per golden question),
  close to Groq's free 200K tokens/day per model. Re-run only the changed
  cases (`--only`), or use a paid tier. Concurrency has no
  figures yet.
- Public access currently depends on an ngrok tunnel from a laptop: the
  URL changes every restart and dies when the machine sleeps. Real student
  access needs proper hosting (and then an answer for the local-Ollama
  embedding dependency in §4.1).
- The index table (`data_<PGVECTOR_TABLE>`) has no row-level security. Fine while only the
  server connects, but must be addressed before any public deployment.

## 7. Study-schedule generator (CSP)

`frontend/schedule-page` calls three routes on the same server
([backend/scheduling/api.py](../backend/scheduling/api.py)), so one `Start-API.bat`
runs both the chatbot and the scheduler:

| Route | What it does |
| --- | --- |
| `GET /api/schedule/courses` | the offered courses as JSON: the admin's Excel file, or the built-in plan until one is uploaded |
| `POST /api/schedule/generate` | validates the selection, runs the CSP, returns schedules best-first |
| `POST /api/schedule/transcript` | parses a transcript PDF (pdfplumber), maps its codes to plan codes, suggests next-term courses |

The solver ([csp_scheduler.py](../backend/scheduling/csp_scheduler.py)) is a
backtracking CSP with node consistency, MRV, LCV and forward checking.
Hard constraints: no lecture clash (H2), no two finals in the same slot
(H3), open seats (H5), locked sections (H6), time window and minimum days
off (H7). Before solving, [validation.py](../backend/scheduling/validation.py)
checks the credit-hour limit, the 3-elective limit and, only after a
transcript import, prerequisites. Schedules are ranked by
`evaluate_schedule` (free days, idle gaps, morning preference, instructor
preference).

The transcript PDF is read in memory and not kept; what is read from it
(courses, GPA, hours) is saved in the student's profile, which their advisor
sees. Section times and instructors in `course_data.py` are placeholders,
used until the admin uploads the real offered sections.

Tests: `.venv/Scripts/python.exe -m pytest tests/test_csp_scheduler.py tests/test_schedule_service.py`.
