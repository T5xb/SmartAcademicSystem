"""Helpers on the plain data, and turning it into the scheduler's objects."""
from typing import Dict, List, Tuple

from ..models import UNKNOWN, Course, CourseSection, TimeSlot, meetings_overlap


def same_time(a: dict, b: dict) -> bool:
    """True when two meetings ({"days", "start", "end"}) clash."""
    return meetings_overlap(a["days"], a["start"], a["end"], b["days"], b["start"], b["end"])


def is_closed(section: dict) -> bool:
    """True when every seat is taken (no seat count means no limit)."""
    return section.get("capacity") is not None and (section.get("enrolled") or 0) >= section["capacity"]


def to_courses(offerings: List[dict]) -> List[Course]:
    """Course/CourseSection objects for the scheduler. Each distinct
    (days, start, end) gets its own TimeSlot index."""
    slots: Dict[Tuple, TimeSlot] = {}

    def slot(meeting: dict) -> TimeSlot:
        key = (tuple(meeting["days"]), meeting["start"], meeting["end"])
        if key not in slots:
            label = f"{'/'.join(meeting['days'])} {meeting['start']}-{meeting['end']}"
            slots[key] = TimeSlot(len(slots) + 1, meeting["start"], meeting["end"], label,
                                  days=list(meeting["days"]))
        return slots[key]

    courses = []
    for c in offerings:
        sections = [
            CourseSection(
                s["id"], c["code"], [slot(m) for m in s["meetings"]],
                s.get("instructor") or UNKNOWN,
                capacity=s.get("capacity"), enrolled=s.get("enrolled") or 0,
                crn=s.get("crn") or s["id"],
            )
            for s in c["sections"]
        ]
        courses.append(Course(c["code"], c["name"], c["credits"], list(c.get("prerequisites") or []),
                              sections, final_exam=c.get("final_exam") or UNKNOWN))
    return courses
