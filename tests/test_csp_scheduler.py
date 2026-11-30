# -*- coding: utf-8 -*-
"""
اختبار انحدار لـ csp_scheduler.py: يغطي node consistency (H5/H6/H7)، التعارض
(H2/H3)، forward checking، وتشخيص سبب الفشل — بمقررات وهمية بسيطة بدل الاعتماد
على course_data.py الكامل، حتى يبقى الاختبار سريعاً ومعزولاً عن تغييرات الخطة.
"""
import pytest

from backend.scheduling.csp_scheduler import StudentCSPScheduler, evaluate_schedule
from backend.scheduling.models import Course, CourseSection, Student, TimeSlot

SUN_0800 = TimeSlot(1, "08:00", "09:15", "الأحد 08:00-09:15", days=["الأحد"])
SUN_1000 = TimeSlot(2, "10:00", "11:15", "الأحد 10:00-11:15", days=["الأحد"])
MON_0800 = TimeSlot(3, "08:00", "09:15", "الاثنين 08:00-09:15", days=["الاثنين"])


def course(code, *sections, **kwargs):
    return Course(code, f"مقرر {code}", 3, [], list(sections), **kwargs)


def scheduler_for(*courses, **options):
    return StudentCSPScheduler(Student("s1", [], list(courses)), **options)


def section_ids(scheduler, code):
    return [s.section_id for s in scheduler.domains[code]]


@pytest.fixture
def two_courses():
    """مقرران بلا تعارض."""
    return (
        course("A", CourseSection("A1", "A", [SUN_0800], "د. أحمد"),
               CourseSection("A2", "A", [SUN_1000], "د. سارة")),
        course("B", CourseSection("B1", "B", [MON_0800], "د. خالد")),
    )


@pytest.fixture
def sunday_or_monday():
    """مقرر واحد: شعبة يوم الأحد وشعبة يوم الاثنين."""
    return course("E", CourseSection("E1", "E", [SUN_0800], "د. فهد"),
                  CourseSection("E2", "E", [MON_0800], "د. نورة"))


def test_courses_without_a_clash_get_a_schedule(two_courses):
    scheduler = scheduler_for(*two_courses)
    assert scheduler.solve_all(limit=5) is True
    assert scheduler.failure_reason is None


def test_h5_full_section_is_not_offered():
    scheduler = scheduler_for(course(
        "A", CourseSection("A1", "A", [SUN_0800], "د. أحمد", capacity=30, enrolled=30),
        CourseSection("A2", "A", [SUN_1000], "د. سارة", capacity=30, enrolled=29)))
    assert section_ids(scheduler, "A") == ["A2"]


def test_h2_clashing_only_sections_fail_with_a_reason():
    scheduler = scheduler_for(course("C", CourseSection("C1", "C", [SUN_0800], "د. منى")),
                              course("D", CourseSection("D1", "D", [SUN_0800], "د. ريم")))
    assert scheduler.solve_all(limit=5) is False
    assert scheduler.failure_reason is not None


def test_h6_pinned_section_is_the_only_one(sunday_or_monday):
    scheduler = scheduler_for(sunday_or_monday, pinned_sections={"E": "E2"})
    assert section_ids(scheduler, "E") == ["E2"]


def test_h7_section_on_an_off_day_is_not_offered(sunday_or_monday):
    scheduler = scheduler_for(sunday_or_monday, off_days=["الاثنين"])
    assert section_ids(scheduler, "E") == ["E1"]


def test_schedule_score_is_between_0_and_100(two_courses):
    scheduler = scheduler_for(*two_courses)
    scheduler.solve_all(limit=5)
    schedule = scheduler.get_all_schedules()[0]
    assert 0 <= evaluate_schedule(schedule) <= 100
    assert 0 <= evaluate_schedule(schedule, preferred_instructors={"A": "د. أحمد"}) <= 100
