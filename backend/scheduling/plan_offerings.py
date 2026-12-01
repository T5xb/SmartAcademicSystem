"""
The built-in course offerings: every course in the IMSIU Computer Science
study plan (male students), with made-up sections.

The courses, codes and credit hours come from the plan
("الخطة الدراسية - بكالوريوس علوم الحاسب", الفصل الأول 1447). Everything else is
made up but the same on every run: 2 to 5 sections per course, lecture
times, CRNs, final exams, male doctors (about half the sections have none
yet, shown as "سيُعلن لاحقًا"), and 20, 25 or 30 seats with some sections full.

The admin replaces all of it by uploading an Excel file.
"""
import hashlib
import random
from datetime import date, timedelta
from typing import Dict, List, Tuple

# (code, name, credits) for the courses outside the major; the major's 49
# courses (with their prerequisites) are in course_data.py, as in the plan.
UNIVERSITY_COURSES: List[Tuple[str, str, int]] = [
    # متطلب جامعي إجباري
    ("قرا 1001", "القرآن الكريم", 2),
    ("نحو 1001", "المهارات اللغوية", 2),
    # المعارف والقيم الإسلامية
    ("اصل 1001", "مقاصد الشريعة", 2),
    ("سنه 1001", "دراسات في السنة النبوية", 2),
    ("عقد 1001", "العقيدة", 2),
    ("فقه 1001", "فقه العبادات والأسرة", 2),
    # قيم تاريخية ووطنية واجتماعية
    ("ترخ 1001", "دراسات في السيرة النبوية", 2),
    ("ترخ 1002", "التاريخ الوطني", 2),
    ("ثقف 1001", "فقه الحقوق والواجبات", 2),
    ("جغر 1001", "البيئة والتنمية المستدامة", 2),
    ("خدم 1001", "مهارات العمل التطوعي", 2),
    # المهارات المهنية وسوق العمل
    ("ادت 1001", "مهارات القيادة", 2),
    ("دار 1001", "الابتكار وريادة الأعمال", 2),
    ("رحب 1001", "قيم العمل وأخلاقياته", 2),
    ("مال 1001", "مهارات التخطيط المالي", 2),
    ("نجل 1001", "مهارات اللغة الإنجليزية", 2),
    # المهارات التواصلية والشخصية
    ("ادب 1001", "مهارات التحرير والخطاب", 2),
    ("حيا 1001", "الثقافة الصحية", 2),
    ("ذاع 1001", "مهارات الاتصال", 2),
    ("نفس 1001", "الصحة النفسية", 2),
    # متطلب جامعي 5
    ("احص 1001", "أساسيات الإحصاء", 2),
    ("اصت 1001", "مهارات التفكير", 2),
    ("بلغ 1001", "مهارات القراءة", 2),
    ("نهج 1001", "مهارات التعلم الجامعي", 2),
    # مقررات حرة لكلية الحاسب
    ("ترخ 1320", "كتابة المحتوى التاريخي", 2),
    ("ترخ 1328", "مدخل لتاريخ العلوم الأمنية", 2),
    ("جغر 1104", "مدخل إلى نظم المعلومات الجغرافية", 2),
    ("جمع 1447", "التنمية الحضرية وأنسنة المدن", 2),
    ("خدم 1217", "التوجيه والإرشاد الأسري", 2),
    ("خدم 1218", "الابتكار والتسويق الاجتماعي", 2),
    ("خدم 1231", "قياس تجربة العميل", 2),
    ("صحف 1101", "الإعلام السعودي", 2),
    ("صحف 1103", "الكتابة لوسائل الإعلام", 2),
    ("صحف 1204", "الأنظمة والأخلاقيات الإعلامية", 2),
    ("علق 1308", "الرأي العام", 2),
    ("علق 2207", "الإعلام وقضايا المجتمع", 2),
    ("نفس 1308", "علم النفس الإيجابي", 2),
]

# Made-up doctors; all men, since this is the male students' section.
DOCTORS = [
    "د. أحمد القحطاني", "د. محمد العتيبي", "د. عبدالله الشمري", "د. فهد الدوسري",
    "د. سعد الحربي", "د. خالد المطيري", "د. عبدالرحمن الغامدي", "د. ناصر الزهراني",
    "د. ماجد السبيعي", "د. تركي العنزي", "د. سلطان الشهري", "د. بندر العمري",
    "د. يوسف الرشيدي", "د. إبراهيم المالكي", "د. عمر الجهني", "د. صالح البقمي",
    "د. علي القرني", "د. حمد السهلي", "د. منصور الحارثي", "د. وليد الثبيتي",
    "د. فيصل المحمادي", "د. نايف الشهراني", "د. هشام الزامل", "د. طارق الخالدي",
    "د. مشعل العصيمي", "د. بدر الهاجري", "د. عادل الأحمري", "د. رائد الخثلان",
    "د. مازن البلوي", "د. زياد العسيري", "د. سامي الرويلي", "د. حسن الفيفي",
    "د. عبدالعزيز الدخيل", "د. مساعد العجمي", "د. ياسر الحمدان", "د. أنس الصالح",
]

DAYS_SUN_TUE_THU = ["الأحد", "الثلاثاء", "الخميس"]
DAYS_MON_WED = ["الاثنين", "الأربعاء"]
DAYS_SUN_TUE = ["الأحد", "الثلاثاء"]


def _hm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _meeting(days: List[str], start: int, length: int) -> dict:
    return {"days": list(days), "start": _hm(start), "end": _hm(start + length)}


# Lecture times, by credit hours. 50-minute lectures on Sun/Tue/Thu start on
# the hour; 75-minute ones on Mon/Wed start at 08:00, 09:30, 11:00...
_STT = [h * 60 for h in range(8, 16)]              # 08:00 ... 15:00
_MW = [8 * 60 + 90 * i for i in range(6)]          # 08:00 ... 15:30
_EVENING = [17 * 60, 19 * 60, 20 * 60 + 30]        # 17:00, 19:00, 20:30


def _patterns(credits: int) -> List[List[dict]]:
    if credits >= 4:
        # three lectures + a 100-minute lab
        return [
            [_meeting(DAYS_SUN_TUE_THU, t, 50), _meeting([lab_day], lab, 100)]
            for t in _STT for lab_day in ("الاثنين", "الأربعاء") for lab in (8 * 60, 10 * 60, 13 * 60)
        ] + [
            [_meeting(DAYS_MON_WED, t, 75), _meeting(["الثلاثاء"], lab, 100)]
            for t in _MW for lab in (8 * 60, 10 * 60, 13 * 60)
        ]
    if credits == 3:
        return [[_meeting(DAYS_SUN_TUE_THU, t, 50)] for t in _STT] + \
               [[_meeting(DAYS_MON_WED, t, 75)] for t in _MW]
    # 2 hours: two 50-minute lectures, or one 100-minute evening class
    return [[_meeting(DAYS_SUN_TUE, t, 50)] for t in _STT] + \
           [[_meeting(DAYS_MON_WED, t, 50)] for t in _MW] + \
           [[_meeting([day], t, 100)] for day in ("الأحد", "الاثنين", "الثلاثاء", "الأربعاء") for t in _EVENING]


def _overlap(a: dict, b: dict) -> bool:
    def m(t):
        h, mi = t.split(":")
        return int(h) * 60 + int(mi)
    return bool(set(a["days"]) & set(b["days"])) and m(a["start"]) < m(b["end"]) and m(b["start"]) < m(a["end"])


def _exam_slots() -> List[str]:
    """Exam times, Sunday to Thursday from 20-12-2026, four a day."""
    slots, day = [], date(2026, 12, 20)
    while len(slots) < 200:
        if day.weekday() not in (4, 5):  # not Friday / Saturday
            slots.append(day)
        day += timedelta(days=1)
    return slots


EXAM_TIMES = ["08:00 AM", "10:30 AM", "01:00 PM", "03:30 PM"]


def plan_courses() -> List[Tuple[str, str, int, List[str]]]:
    """(code, name, credits, prerequisites): the major's courses first, by level."""
    from .course_data import course_db

    major = [(c.code, c.name, c.credit_hours, list(c.prerequisites)) for c in course_db]
    return major + [(code, name, credits, []) for code, name, credits in UNIVERSITY_COURSES]


def _rng(code: str) -> random.Random:
    return random.Random(int(hashlib.sha256(code.encode("utf-8")).hexdigest()[:12], 16))


def build_offerings() -> List[dict]:
    courses = plan_courses()
    exam_days = _exam_slots()
    n_days = 22
    courses_out, crn = [], 21000
    for k, (code, name, credits, prereqs) in enumerate(courses):
        rng = _rng(code)
        # Exams: neighbouring courses (same level) on different days.
        exam_day = exam_days[k % n_days]
        exam = f"{exam_day:%d-%m-%Y} {EXAM_TIMES[(k // n_days) % len(EXAM_TIMES)]}"

        count = rng.choice([2, 2, 3, 3, 3, 4, 4, 5])
        patterns = _patterns(credits)
        rng.shuffle(patterns)
        chosen: List[List[dict]] = []
        for p in patterns:
            if len(chosen) == count:
                break
            # Sections of one course don't share a time.
            if any(_overlap(a, b) for other in chosen for a in other for b in p):
                continue
            chosen.append(p)
        chosen.sort(key=lambda p: (p[0]["days"][0] != "الأحد", p[0]["start"]))

        doctors = rng.sample(DOCTORS, len(chosen))
        sections = []
        for i, meetings in enumerate(chosen):
            crn += rng.randint(3, 17)
            capacity = rng.choice([20, 25, 30])
            full = rng.random() < 0.15
            enrolled = capacity if full else rng.randint(capacity // 4, capacity - 1)
            sections.append({
                "id": str(171 + i) if code.startswith("عال") else str(101 + i),
                "crn": str(crn),
                # About half the sections have no doctor announced yet.
                "instructor": doctors[i] if rng.random() < 0.5 else "",
                "capacity": capacity,
                "enrolled": enrolled,
                "meetings": [dict(m) for m in meetings],
            })
        # Every course keeps at least one open section.
        if all(s["enrolled"] >= s["capacity"] for s in sections):
            sections[-1]["enrolled"] = sections[-1]["capacity"] - rng.randint(1, 8)
        courses_out.append({
            "code": code, "name": name, "credits": credits, "prerequisites": prereqs,
            "final_exam": exam, "sections": sections,
        })
    return courses_out


def by_code(offerings: List[dict]) -> Dict[str, dict]:
    return {c["code"]: c for c in offerings}
