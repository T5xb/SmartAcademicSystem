"""Clarifying questions before the ticket suggestion (no LLM or DB needed)."""

import asyncio
from types import SimpleNamespace

from backend.chatbot.citation import NO_ANSWER_SENTINEL
from backend.chatbot.clarify import (
    CLARIFY_MARK,
    MAX_CLARIFY_ATTEMPTS,
    TICKET_MARK,
    clarify_streak,
    is_vague,
    pending_question,
    unanswered_reply,
)
from backend.chatbot.chat_workflow import DirectQueryWorkflow


class FakeTool:
    """Stands in for the RAG query tool: records queries, returns a fixed answer."""

    def __init__(self, answer=NO_ANSWER_SENTINEL):
        self.answer = answer
        self.queries = []

    async def acall(self, input):
        self.queries.append(input)
        return SimpleNamespace(content=self.answer, raw_output=SimpleNamespace(source_nodes=[]))


def chat(workflow, message, history=None):
    return asyncio.run(workflow.respond(message, history or []))


# ------------------------------------------------------------ detection


def test_vague_messages():
    for q in ["عندي مشكلة", "ممكن سؤال؟", "السلام عليكم عندي استفسار ضروري", "احد يعرف؟",
              "ساعدوني", "؟؟", "الجامعة", "عندي مشكلة بالتسجيل"]:
        assert is_vague(q), q


def test_clear_questions_are_not_vague():
    for q in ["كم نسبة الغياب؟", "تحويل", "ابي اعرف رؤية الجامعة", "عندي مشكلة بالحذف",
              "وش شروط التحويل من نظم لعلوم الحاسب؟", "ما هي رؤية الجامعة؟"]:
        assert not is_vague(q), q


# ------------------------------------------------------------ counting


def history_with(clarifications):
    h = [{"role": "user", "text": "عندي مشكلة"}]
    for i in range(clarifications):
        h.append({"role": "bot", "text": f"{CLARIFY_MARK} وضّح أكثر {i}"})
        h.append({"role": "user", "text": f"توضيح {i}"})
    return h[:-1] if clarifications else h


def test_streak_counts_only_the_latest_run_of_clarifications():
    assert clarify_streak([]) == 0
    assert clarify_streak(history_with(1)) == 1
    assert clarify_streak(history_with(2)) == 2
    reset = history_with(2) + [{"role": "user", "text": "x"},
                               {"role": "bot", "text": "الجواب الكامل\n\nالمصادر:\n[1] ملف"}]
    assert clarify_streak(reset) == 0


def test_greeting_before_the_mark_still_counts():
    h = [{"role": "user", "text": "السلام عليكم عندي مشكلة"},
         {"role": "bot", "text": f"وعليكم السلام ورحمة الله وبركاته 🌷\n\n{CLARIFY_MARK} وضّح"}]
    assert clarify_streak(h) == 1


def test_pending_question_joins_the_students_answers():
    h = [{"role": "user", "text": "عندي مشكلة بالتسجيل"},
         {"role": "bot", "text": f"{CLARIFY_MARK} وضّح"}]
    assert pending_question(h, "ما قدرت انزل مادة") == "عندي مشكلة بالتسجيل\nما قدرت انزل مادة"
    # No clarification pending: only the new message.
    assert pending_question([], "كم الغياب؟") == "كم الغياب؟"


def test_ticket_only_after_the_allowed_attempts():
    for n in range(MAX_CLARIFY_ATTEMPTS):
        assert CLARIFY_MARK in unanswered_reply("عندي مشكلة", history_with(n))
    out = unanswered_reply("عندي مشكلة", history_with(MAX_CLARIFY_ATTEMPTS))
    assert TICKET_MARK in out and "تذكرة" in out
    assert "@" not in out  # no longer points straight at the e-mail


# ------------------------------------------------------------ whole flow


def test_vague_question_is_clarified_without_a_search():
    tool = FakeTool()
    reply, ticket = chat(DirectQueryWorkflow(tool), "عندي مشكلة")
    assert CLARIFY_MARK in reply and ticket is None
    assert tool.queries == []  # saved a model call


def test_unanswered_question_clarifies_then_suggests_a_ticket():
    wf = DirectQueryWorkflow(FakeTool())  # the documents never have the answer
    history = []
    for msg in ["وش نظام المواقف في الكلية؟", "اقصد مواقف السيارات للطلاب", "وين اوقف سيارتي"]:
        reply, ticket = chat(wf, msg, history)
        history += [{"role": "user", "text": msg}, {"role": "bot", "text": reply}]
    replies = [m["text"] for m in history if m["role"] == "bot"]
    assert [CLARIFY_MARK in r for r in replies] == [True, True, False]
    assert TICKET_MARK in replies[-1]
    assert set(ticket) == {"summary"}
    assert "مواقف السيارات" in ticket["summary"]


def test_clarified_question_is_searched_with_the_earlier_message():
    tool = FakeTool(answer="تقدر تضيف المقرر في فترة التسجيل الإلحاقي.")
    h = [{"role": "user", "text": "عندي مشكلة بالتسجيل"},
         {"role": "bot", "text": f"{CLARIFY_MARK} وضّح"}]
    reply, ticket = chat(DirectQueryWorkflow(tool), "ما قدرت انزل مادة", h)
    assert "الإلحاقي" in reply and ticket is None
    assert tool.queries[0].startswith("عندي مشكلة بالتسجيل\nما قدرت انزل مادة")


def test_answered_question_is_unchanged():
    tool = FakeTool(answer="الغياب المسموح 25%.")
    reply, ticket = chat(DirectQueryWorkflow(tool), "كم نسبة الغياب؟")
    assert reply == "الغياب المسموح 25%." and ticket is None


# ------------------------------------------------------------ API


def test_chat_api_passes_history_and_returns_ticket(monkeypatch, sign_in):
    import main

    monkeypatch.setattr(main, "workflow", DirectQueryWorkflow(FakeTool()))
    client = sign_in("441000001")
    history = history_with(MAX_CLARIFY_ATTEMPTS)
    r = client.post("/api/chat", json={"message": "ما زالت المشكلة", "history": history})
    assert r.status_code == 200
    body = r.json()
    assert TICKET_MARK in body["response"] and body["ticket"]["summary"]


def test_chat_says_what_is_wrong_when_the_chatbot_did_not_start(monkeypatch, sign_in):
    # Missing keys in backend/.env or Ollama not running: the server still
    # starts, and the chat page gets a clear message instead of a crash.
    import main

    monkeypatch.setattr(main, "workflow", None)
    r = sign_in("441000001").post("/api/chat", json={"message": "كم نسبة الغياب؟", "history": []})
    assert r.status_code == 503 and "backend/.env" in r.json()["detail"]
