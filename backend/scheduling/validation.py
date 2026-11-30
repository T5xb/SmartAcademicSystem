"""
تحقّقات اختيار المقررات: المتطلبات السابقة، الحد الأقصى للساعات، ومجموعة الاختياريات.

كل شرط مكتوب هنا مرة واحدة. كل فحص يرجع قائمة مشاكل بصيغة
{"kind": ..., مع الأسماء والأرقام اللازمة} تترجمها صفحة الجداول، و error_text
تكتب المشكلة نفسها كرسالة عربية. قائمة فارغة تعني أن الاختيار صالح.
"""
from typing import Dict, List, Set

from .models import Course


def check_prerequisites(target_courses: List[Course], completed_courses: List[str],
                        course_by_code: Dict[str, Course]) -> List[dict]:
    """مشكلة لكل متطلب سابق لم يُنجز بعد."""
    problems = []
    for course in target_courses:
        for code in course.prerequisites:
            if code not in completed_courses:
                prereq = course_by_code.get(code)
                problems.append({"kind": "prereq", "course": course.name, "code": course.code,
                                 "prereq": prereq.name if prereq else code})
    return problems


def check_credit_hours(target_courses: List[Course], max_credit_hours: int) -> List[dict]:
    """مشكلة واحدة إن تجاوز مجموع الساعات الحد الأقصى المسموح."""
    total = sum(c.credit_hours for c in target_courses)
    if total > max_credit_hours:
        return [{"kind": "credits", "total": total, "max": max_credit_hours}]
    return []


def check_elective_pool_limit(target_courses: List[Course], elective_pool_codes: Set[str],
                              max_electives: int) -> List[dict]:
    """
    مشكلة واحدة إن اختير أكثر من max_electives من مجموعة المقررات الاختيارية
    (مثال: "علوم حاسب متطلبات اختيارية" التي يختار منها الطالب 3 فقط من أصل 19 حسب الخطة).
    """
    chosen = [c for c in target_courses if c.code in elective_pool_codes]
    if len(chosen) > max_electives:
        return [{"kind": "electives", "n": len(chosen), "max": max_electives,
                 "names": [c.name for c in chosen]}]
    return []


def validate_course_selection(target_courses: List[Course], completed_courses: List[str],
                              course_by_code: Dict[str, Course], max_credit_hours: int,
                              elective_pool_codes: Set[str], max_electives: int) -> List[dict]:
    """كل مشاكل الاختيار: متطلبات سابقة + حد الساعات + حد الاختياريات."""
    return (
        check_prerequisites(target_courses, completed_courses, course_by_code)
        + check_credit_hours(target_courses, max_credit_hours)
        + check_elective_pool_limit(target_courses, elective_pool_codes, max_electives)
    )


def error_text(problem: dict) -> str:
    """مشكلة من الفحوصات أعلاه كرسالة عربية."""
    if problem["kind"] == "prereq":
        return (f"لا يمكنك تسجيل [ **{problem['course']}** ] لأنك لم تجتز متطلبه السابق "
                f"[ **{problem['prereq']}** ]")
    if problem["kind"] == "credits":
        return (f"⚠️ إجمالي الساعات المختارة ({problem['total']} ساعة) يتجاوز الحد الأقصى المسموح "
                f"({problem['max']} ساعة). الرجاء إزالة بعض المقررات.")
    if problem["kind"] == "electives":
        return (f"⚠️ اخترت {problem['n']} مقررات من مجموعة الاختياريات ({'، '.join(problem['names'])})، "
                f"والمسموح به حسب الخطة هو {problem['max']} فقط. الرجاء إزالة البعض.")
    raise ValueError(f"Unknown selection problem: {problem['kind']}")
