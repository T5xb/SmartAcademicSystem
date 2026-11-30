"""
The built-in data: the study plan in course_data.py with made-up CRNs and
seat numbers. Used until the admin uploads an Excel file.
"""
import hashlib
from typing import List

from ..course_data import course_db
from ..models import UNKNOWN
from .courses import same_time

# Lecture times for the extra sections of the built-in data (days, start, end).
EXTRA_SLOTS = [
    (["الأحد", "الثلاثاء"], "08:00", "09:15"),
    (["الاثنين", "الأربعاء"], "10:00", "11:15"),
    (["الاثنين", "الأربعاء"], "08:00", "09:15"),
    (["الأحد", "الثلاثاء"], "10:00", "11:15"),
    (["الأحد", "الثلاثاء"], "11:30", "12:45"),
    (["الاثنين", "الأربعاء"], "11:30", "12:45"),
    (["الأحد", "الثلاثاء"], "13:00", "14:15"),
    (["الاثنين", "الأربعاء"], "13:00", "14:15"),
    (["الأحد", "الثلاثاء"], "14:30", "15:45"),
    (["الاثنين", "الأربعاء"], "14:30", "15:45"),
    (["الخميس"], "08:00", "11:00"),
    (["الخميس"], "12:00", "15:00"),
]


def _stable(text: str) -> int:
    """A number from the text that is the same on every run (unlike hash())."""
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16)


def _section_count(code: str, current: int) -> int:
    """2, 3 or 4 sections per course, never fewer than the plan has."""
    return max(current, (2, 3, 2, 4, 3)[_stable(code) % 5])


def default_offerings() -> List[dict]:
    """
    The study plan in course_data.py, with made-up CRNs and seats. Every
    course gets 2 to 4 sections: the plan's own sections first (same times
    and doctors), then extra ones at other times with other doctors.
    """
    doctors = sorted({
        s.doctor_name for c in course_db for s in c.available_sections
        if s.doctor_name.startswith("د.")
    })
    courses = []
    number = 0

    def seats(section: dict) -> dict:
        nonlocal number
        number += 1
        capacity = (30, 35, 40, 45)[number % 4]
        # Made-up but stable: between about a third and nine tenths taken.
        enrolled = capacity * (3 + (number * 7) % 7) // 10
        section.update(crn=str(40000 + number * 7 + (number % 3)), capacity=capacity,
                       enrolled=min(enrolled, capacity - 1))
        return section

    # The plan's own sections first, numbered as before, so their CRNs and
    # seats stay the same; the extra sections are numbered after them.
    for course in course_db:
        courses.append({
            "code": course.code,
            "name": course.name,
            "credits": course.credit_hours,
            "prerequisites": list(course.prerequisites),
            "final_exam": course.final_exam,
            "sections": [
                seats({
                    "id": section.section_id,
                    "instructor": "" if section.doctor_name == UNKNOWN else section.doctor_name,
                    "meetings": [
                        {"days": list(ts.days), "start": ts.start_time, "end": ts.end_time}
                        for ts in section.time_slots
                    ],
                })
                for section in course.available_sections
            ],
        })
    for course in courses:
        sections = course["sections"]
        wanted = _section_count(course["code"], len(sections))
        seed = _stable(course["code"])
        known_doctor = any(s["instructor"] for s in sections)
        for k in range(len(EXTRA_SLOTS)):
            if len(sections) >= wanted:
                break
            days, start, end = EXTRA_SLOTS[(seed + k * 5) % len(EXTRA_SLOTS)]
            meeting = {"days": list(days), "start": start, "end": end}
            if any(same_time(meeting, m) for s in sections for m in s["meetings"]):
                continue
            taken = {s["instructor"] for s in sections}
            free = [d for d in doctors if d not in taken]
            doctor = free[(seed + len(sections)) % len(free)] if known_doctor and free else ""
            sections.append(seats({
                "id": f"{sections[0]['id']}-{len(sections) + 1}",
                "instructor": doctor,
                "meetings": [meeting],
            }))
    return courses
