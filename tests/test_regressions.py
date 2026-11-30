"""Regression tests for the fixes from the project review (no LLM or DB needed)."""

from datetime import date

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from backend.chatbot import build_index, quick_answers, vector_store
from backend.chatbot.quick_answers import date_reply
from backend.chatbot.student_style import formal_terms

TODAY = date(2026, 11, 10)


# ------------------------------------------------------------ glossary


def test_glossary_does_not_match_inside_other_words():
    assert "مرتبة الشرف" not in formal_terms("مين المشرف على المشروع")
    assert "شعب المقررات والجدول الدراسي" not in formal_terms("متى يبدأ شهر شعبان")


def test_glossary_still_matches_the_real_words():
    assert "مرتبة الشرف" in formal_terms("كم لازم معدلي عشان اخذ مرتبة الشرف؟")
    assert "مرتبة الشرف" in formal_terms("وش شروط الشرف")
    for question in ("وين القى قروبات الشعب؟", "ابي اغير شعبتي", "شعبه الدكتور مقفله"):
        assert "شعب المقررات والجدول الدراسي" in formal_terms(question)


# ------------------------------------------------------------ calendar


def test_semester_is_read_from_the_semester_words_only():
    # "ثانية" here is "another university", not the second semester.
    other_university = date_reply("متى التحويل الخارجي من جامعة ثانية", TODAY)
    plain = date_reply("متى التحويل الخارجي", TODAY)
    assert other_university == plain
    assert "17/01/2027" in date_reply("متى يبدأ الترم الثاني؟", TODAY)
    assert "17/01/2027" in date_reply("متى تبدأ الدراسة ثاني ترم", TODAY)
    first = date_reply("متى يبدأ الفاينل للترم الاول؟", TODAY)
    assert "الفصل الدراسي الأول" in first


def test_missing_calendar_file_falls_back_to_rag(monkeypatch):
    def missing():
        raise FileNotFoundError("no calendar")

    monkeypatch.setattr(quick_answers, "_calendar", missing)
    assert date_reply("متى يبدأ الحذف؟", TODAY) is None


# ------------------------------------------------------------ vector_store


class _FakeEngine:
    def __init__(self, error):
        self.error = error

    def connect(self):
        raise self.error

    def dispose(self):
        pass


def _use_engine(monkeypatch, error):
    monkeypatch.setattr(vector_store, "sqlalchemy_urls", lambda: ("postgresql://x", "postgresql://x"))
    monkeypatch.setattr(vector_store, "create_engine", lambda url: _FakeEngine(error))


def test_missing_table_counts_as_empty_index(monkeypatch):
    _use_engine(monkeypatch, ProgrammingError("select", {}, Exception("relation does not exist")))
    assert vector_store.count_indexed_chunks() == 0


def test_database_failure_is_not_reported_as_empty_index(monkeypatch):
    _use_engine(monkeypatch, OperationalError("select", {}, Exception("password authentication failed")))
    with pytest.raises(OperationalError):
        vector_store.count_indexed_chunks()


# ------------------------------------------------------------ build_index


class _FakeEmbedding:
    def __init__(self, vector=None, error=None):
        self.vector, self.error = vector, error

    def get_text_embedding(self, text):
        if self.error:
            raise self.error
        return self.vector


def test_embedding_check_stops_before_the_table_is_dropped(monkeypatch):
    from llama_index.core import Settings

    monkeypatch.setattr(Settings, "_embed_model", _FakeEmbedding(error=ConnectionError("down")))
    with pytest.raises(RuntimeError, match="left unchanged"):
        build_index._check_embedding(1024)

    monkeypatch.setattr(Settings, "_embed_model", _FakeEmbedding(vector=[0.0] * 768))
    with pytest.raises(RuntimeError, match="768"):
        build_index._check_embedding(1024)

    monkeypatch.setattr(Settings, "_embed_model", _FakeEmbedding(vector=[0.0] * 1024))
    build_index._check_embedding(1024)


# ------------------------------------------------------------ rate limit


def test_chat_rate_limit(monkeypatch, sign_in):
    import main
    from backend.chatbot.chat_workflow import DirectQueryWorkflow
    from tests.test_clarify import FakeTool

    monkeypatch.setattr(main, "workflow", DirectQueryWorkflow(FakeTool()))
    monkeypatch.setattr(main, "CHAT_RATE_LIMIT", 2)
    main._chat_hits.clear()
    client = sign_in("441000001")

    ask = lambda headers=None: client.post(  # noqa: E731
        "/api/chat", json={"message": "السلام عليكم"}, headers=headers or {}
    ).status_code
    assert [ask(), ask(), ask()] == [200, 200, 429]
    # Another visitor behind the public tunnel is counted on their own.
    assert ask({"X-Forwarded-For": "203.0.113.7"}) == 200

    monkeypatch.setattr(main, "CHAT_RATE_LIMIT", 0)
    assert ask() == 200
    main._chat_hits.clear()


# ------------------------------------------------ files read by quick answers


def test_rebuilding_the_index_also_rereads_the_quick_answer_files(monkeypatch):
    import main
    from backend.chatbot import chat_workflow, contacts

    readers = (contacts.load_contacts, quick_answers._calendar, quick_answers.load_cs_plan)
    for read in readers:
        read()
    monkeypatch.setattr(chat_workflow, "create_workflow", lambda: "new workflow")
    monkeypatch.setattr(main, "workflow", None)
    main._load_workflow()  # what documents.on_index_rebuilt runs
    assert main.workflow == "new workflow"
    assert [read.cache_info().currsize for read in readers] == [0, 0, 0]


def test_ticket_reply_does_not_name_the_button_in_one_language():
    # The button's label follows the page language, so the reply only points at it.
    from backend.chatbot.clarify import ticket_reply

    assert "Open an advising ticket" not in ticket_reply()


# ------------------------------------------------------------ profiles


def test_profile_changes_made_at_the_same_time_are_all_kept(monkeypatch):
    import json
    import threading
    import time
    from types import SimpleNamespace

    from backend.accounts import store

    store.get_profile("u1")  # creates the tables before the threads start

    def slow_dumps(*args, **kwargs):
        time.sleep(0.05)  # between reading the profile and writing it back
        return json.dumps(*args, **kwargs)

    monkeypatch.setattr(store, "json", SimpleNamespace(loads=json.loads, dumps=slow_dumps))
    threads = [
        threading.Thread(target=store.update_profile, args=("u1", {f"key{i}": i})) for i in range(5)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert store.get_profile("u1") == {f"key{i}": i for i in range(5)}


def test_a_profile_that_is_too_large_is_not_saved():
    from backend.accounts import db, store

    with pytest.raises(ValueError):
        store.update_profile("new", {"x": "a" * store.MAX_PROFILE_BYTES})
    assert db.fetch_one("SELECT * FROM sas_profiles WHERE user_id = 'new'") is None
    store.update_profile("old", {"major": "CS"})
    with pytest.raises(ValueError):
        store.update_profile("old", {"x": "a" * store.MAX_PROFILE_BYTES})
    assert store.get_profile("old") == {"major": "CS"}
