"""
Checks for the schedule API layer (backend/scheduling/service.py) on the real plan data.

Run:
    .venv/Scripts/python.exe -m tests.test_schedule_service
"""
from backend.scheduling import service
from backend.scheduling.course_data import course_db


def _sections(code):
    return service.COURSE_BY_CODE[code].available_sections


def _clashing_pair(code_a, code_b):
    """(section of A, section of B) that meet at the same time, if any."""
    from backend.scheduling.csp_scheduler import StudentCSPScheduler

    for x in _sections(code_a):
        for y in _sections(code_b):
            if StudentCSPScheduler._is_conflict(None, x, y):
                return x.section_id, y.section_id
    return None


def test_catalog_shape():
    data = service.catalog()
    codes = {c["code"] for c in data["courses"]}
    # Every course of the study plan: the major's 49 and the university ones.
    assert {c.code for c in course_db} <= codes and len(codes) == 86
    assert {"قرا 1001", "نحو 1001", "نهج 1001", "نفس 1308"} <= codes
    assert all(2 <= len(c["sections"]) <= 5 for c in data["courses"])
    oop = next(c for c in data["courses"] if c.get("code") == "عال 1241")
    assert oop["credits"] == 4 and oop["exam"]["date"].startswith(("2026-12", "2027-01"))
    assert all(0 <= m["day"] <= 4 for s in oop["sections"] for m in s["meetings"])


def test_generate_finds_clash_free_schedules():
    # Every level of the plan fits in one schedule.
    from backend.scheduling.course_data import LEVEL_MAP

    for level in set(LEVEL_MAP.values()):
        codes = [c for c, lv in LEVEL_MAP.items() if lv == level]
        res = service.generate(codes)
        assert res["errors"] == [] and res["schedules"], level
    # With a section pinned, a section that clashes with it is never picked.
    pair = next(p for p in (_clashing_pair("عال 1241", c) for c in ("عال 1100", "عال 1140", "ريض 1113", "فيز 1104")) if p)
    other = next(c for c in ("عال 1100", "عال 1140", "ريض 1113", "فيز 1104") if _clashing_pair("عال 1241", c) == pair)
    res = service.generate(["عال 1241", other], locks={other: pair[1]})
    for sched in res["schedules"]:
        picks = {p["code"]: p["section"] for p in sched["picks"]}
        assert picks[other] == pair[1] and picks["عال 1241"] != pair[0]


def test_exam_clash_is_a_hard_constraint():
    # Two courses with the same final exam can't be taken together.
    from copy import deepcopy

    data = deepcopy(service.DEFAULT_OFFERINGS)
    by_code = {c["code"]: c for c in data}
    by_code["عال 1242"]["final_exam"] = by_code["عال 1241"]["final_exam"]
    try:
        service._apply(data)
        res = service.generate(["عال 1241", "عال 1242"])
        assert res["schedules"] == [] and [p["kind"] for p in res["problems"]] == ["exam_clash"]
    finally:
        service.use_defaults()


def test_min_days_off():
    # Pin one section of each course: the days they use decide how many days off fit.
    from backend.scheduling.csp_scheduler import StudentCSPScheduler

    x, y = next((x, y) for x in _sections("عال 1201") for y in _sections("عال 1111")
                if x.has_open_seats() and y.has_open_seats() and not StudentCSPScheduler._is_conflict(None, x, y))
    locks = {"عال 1201": x.section_id, "عال 1111": y.section_id}
    used = {d for code, sid in locks.items() for s in _sections(code) if s.section_id == sid
            for ts in s.time_slots for d in ts.days}
    assert service.generate(list(locks), locks=locks, min_days_off=5 - len(used))["schedules"]
    assert not service.generate(list(locks), locks=locks, min_days_off=6 - len(used))["schedules"]


def test_prerequisites_only_checked_with_transcript():
    assert service.generate(["عال 1242"])["errors"] == []
    assert service.generate(["عال 1242"], completed_courses=[])["errors"]


def test_credit_limit():
    res = service.generate(["ريض 1112", "ريض 1113", "عال 1140"], max_credit_hours=10)
    assert res["errors"]


def test_unknown_code_rejected():
    try:
        service.generate(["XYZ 999"])
    except service.ScheduleRequestError:
        return
    raise AssertionError("unknown course code was accepted")


def test_suggestion_is_schedulable():
    suggested = service._suggest(set())
    assert suggested
    assert service.generate(suggested, completed_courses=[])["schedules"]


def test_transcript_rows():
    from backend.scheduling.code_mapping import map_transcript_codes
    from backend.scheduling.transcript_parser import _parse_course_row

    # Normal row, with the extra empty title column some pages export.
    row = _parse_course_row(["CS 1141", "Object-Oriented Programming", None, "4", "12", "C"])
    assert row.code == "CS 1141" and row.credit_hours == 4 and row.passed
    assert not _parse_course_row(["PH 1104", "Applied Physics", None, "0", "0", "W"]).passed
    # Equivalency table: code | title | hours, no grade -> counted as passed.
    eq = _parse_course_row(["CS 114", "Discrete structures 1", "3"])
    assert eq.passed and eq.grade == "EQ"
    assert _parse_course_row(["Equivalent Credit Hours Sum:", None, "9"]) is None
    # Old and newer English codes both reach the plan's Arabic codes.
    mapped, unmapped = map_transcript_codes({"CS 252", "CS 1242", "CS 1141", "QUR 1001"})
    assert mapped == {"عال 1242", "عال 1241"} and unmapped == {"QUR 1001"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


def test_each_problem_is_named_when_nothing_fits():
    """When no schedule fits, the page is told exactly what is wrong."""
    def kinds(res):
        assert res["schedules"] == []
        return [p["kind"] for p in res["problems"]]

    assert kinds(service.generate(["عال 1472"], completed_courses=[])) == ["prereq"]
    # The 4-hour courses have no evening sections.
    assert kinds(service.generate(["عال 1241"], time_from="20:00", time_to="24:00")) == ["outside_time"]
    first = _sections("عال 1241")[0]
    late = min(ts.start_minutes() for ts in first.time_slots) + 30
    assert kinds(service.generate(["عال 1241"], locks={"عال 1241": first.section_id},
                                  time_from=f"{late // 60:02d}:{late % 60:02d}")) == ["locked_time"]
    other = next(c for c in ("عال 1100", "عال 1140", "ريض 1113", "فيز 1104") if _clashing_pair("عال 1241", c))
    a, b = _clashing_pair("عال 1241", other)
    res = service.generate(["عال 1241", other], locks={"عال 1241": a, other: b})
    assert kinds(res) == ["time_clash"] and res["problems"][0]["locked"]
    assert kinds(service.generate(["عال 1241", "عال 1100", "عال 1111"], min_days_off=4)) == ["days_off"]
    # A schedule that fits has no problems.
    assert service.generate(["عال 1241"])["problems"] == []
