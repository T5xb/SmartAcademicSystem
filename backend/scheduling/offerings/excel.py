"""
The Excel file of the offered courses: one row per section (a section with
different times has one row per time).

To add a column, add it to COLUMNS and WIDTHS, write its value in _row_values
and read it in _SheetReader; everything else finds columns by their key.
"""
import io
import re
from datetime import datetime, time as dtime
from typing import Dict, List, Optional, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..models import (
    DAYS, EXAM_DATETIME_FORMAT, NO_EXAM_SENTINELS, UNKNOWN, parse_exam_datetime, to_minutes,
)
from .courses import is_closed, same_time

_DAY_ALIASES = {
    "الأحد": 0, "الاحد": 0, "أحد": 0, "احد": 0, "sun": 0, "sunday": 0,
    "الاثنين": 1, "الإثنين": 1, "اثنين": 1, "إثنين": 1, "mon": 1, "monday": 1,
    "الثلاثاء": 2, "ثلاثاء": 2, "tue": 2, "tues": 2, "tuesday": 2,
    "الأربعاء": 3, "الاربعاء": 3, "أربعاء": 3, "اربعاء": 3, "wed": 3, "wednesday": 3,
    "الخميس": 4, "خميس": 4, "thu": 4, "thur": 4, "thurs": 4, "thursday": 4,
}

# The schedule page draws 07:00 to 24:00 (some IMSIU lectures start at 07:30).
EARLIEST = 7 * 60
LATEST = 24 * 60

# (key, Arabic header, other accepted headers)
COLUMNS = [
    ("code", "رمز المقرر", ["course code", "code"]),
    ("name", "اسم المقرر", ["course name", "name"]),
    ("credits", "الساعات", ["الساعات المعتمدة", "credits", "credit hours"]),
    ("prerequisites", "المتطلبات السابقة", ["prerequisites"]),
    ("final_exam", "الاختبار النهائي", ["final exam"]),
    ("section", "الشعبة", ["section"]),
    ("crn", "الرقم المرجعي (CRN)", ["الرقم المرجعي", "crn"]),
    ("days", "الأيام", ["days"]),
    ("start", "من", ["البداية", "start"]),
    ("end", "إلى", ["النهاية", "end"]),
    ("instructor", "اسم الدكتور", ["الدكتور", "المحاضر", "instructor"]),
    ("capacity", "عدد المقاعد", ["المقاعد", "capacity", "seats"]),
    ("enrolled", "المقاعد المأخوذة", ["المسجلون", "enrolled", "taken"]),
]
# Column widths; "remaining" is the formula column after COLUMNS.
WIDTHS = {
    "code": 12, "name": 32, "credits": 9, "prerequisites": 20, "final_exam": 22, "section": 9,
    "crn": 16, "days": 18, "start": 8, "end": 8, "instructor": 24, "capacity": 12, "enrolled": 15,
    "remaining": 15,
}
REMAINING_HEADER = "المقاعد المتبقية"   # a formula column, only for reading
REQUIRED_COLUMNS = {"code", "name", "credits", "section", "crn", "days", "start", "end"}
SHEET_NAME = "المقررات"
MAX_ROWS = 2000


class OfferingsError(ValueError):
    """The file can't be read at all (not an Excel file, no header row...)."""


# ---------------------------------------------------------------- writing

# The column number of each key, e.g. {"code": 1, "name": 2, ...}.
_POSITION = {key: number for number, (key, _, _) in enumerate(COLUMNS, start=1)}
_REMAINING_POSITION = len(COLUMNS) + 1

_CENTER = Alignment(horizontal="center", vertical="center")
_ROW_BORDER = Border(bottom=Side(style="thin", color="C8D3CD"))
_CLOSED_FILL = PatternFill("solid", fgColor="FDE2E2")
_SHADE_FILL = PatternFill("solid", fgColor="F3F7F5")   # every second course

_HELP = [
    ("طريقة التعديل", ""),
    ("", "عدّل ورقة «المقررات» ثم ارفع الملف من صفحة الأدمن (تبويب جدول المقررات). تتحدث صفحة الجداول مباشرة."),
    ("صف لكل شعبة", "كل صف شعبة واحدة. لشعبة لها أوقات مختلفة (مثل محاضرة + معمل) أضف صفًا آخر بنفس رمز المقرر والشعبة، واكتب فيه الأيام والوقت فقط."),
    ("إقفال شعبة", "اجعل «المقاعد المأخوذة» مساوية لـ«عدد المقاعد» (أو اجعل عدد المقاعد 0). تظهر الشعبة «ممتلئة» ولا يختارها الطالب."),
    ("مقاعد بلا حد", "اترك «عدد المقاعد» فارغًا."),
    ("الأيام", "الأحد، الاثنين، الثلاثاء، الأربعاء، الخميس — افصل بينها بـ / مثل: الأحد/الثلاثاء"),
    ("الوقت", "بنظام 24 ساعة مثل 08:00 و 13:30، بين 07:00 و 24:00."),
    ("الاختبار النهائي", "بالشكل 15-12-2026 08:00 AM، أو «بدون اختبار»، أو اتركه فارغًا إذا لم يحدد."),
    ("المتطلبات السابقة", "رموز المقررات مفصولة بفاصلة، مثل: عال 1140، عال 1241. يجب أن تكون موجودة في الملف."),
    ("الرقم المرجعي", "أرقام فقط، ولا يتكرر بين شعبتين."),
    ("المقاعد المتبقية", "تُحسب تلقائيًا، ولا تُقرأ عند الرفع."),
    ("حذف أو إضافة", "حذف صفوف مقرر يزيله من صفحة الجداول، وإضافة صفوف جديدة تضيف مقررًا أو شعبة."),
]


def to_excel(offerings: List[dict]) -> bytes:
    wb = Workbook()
    _write_courses(wb.active, offerings)
    _write_help(wb.create_sheet("طريقة التعديل"))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _write_courses(ws, offerings: List[dict]) -> None:
    ws.title = SHEET_NAME
    ws.sheet_view.rightToLeft = True
    _write_header(ws)

    row = 1
    for course_index, course in enumerate(offerings):
        for section in course["sections"]:
            meetings = section["meetings"] or [{"days": [], "start": "", "end": ""}]
            for meeting_index, meeting in enumerate(meetings):
                row += 1
                # The section's own columns are only on its first row.
                first = meeting_index == 0
                values = _row_values(course, section, meeting, first)
                ws.append([values[key] for key, _, _ in COLUMNS] + [_remaining_formula(row) if first else None])
                fill = None
                if first and is_closed(section):
                    fill = _CLOSED_FILL
                elif course_index % 2:
                    fill = _SHADE_FILL
                _style_row(ws, row, fill)

    for key, width in WIDTHS.items():
        ws.column_dimensions[get_column_letter(_POSITION.get(key, _REMAINING_POSITION))].width = width
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(_REMAINING_POSITION)}{max(row, 2)}"


def _write_header(ws) -> None:
    ws.append([header for _, header, _ in COLUMNS] + [REMAINING_HEADER])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0B6E4F")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.cell(1, _REMAINING_POSITION).fill = PatternFill("solid", fgColor="6B7280")


def _row_values(course: dict, section: dict, meeting: dict, first: bool) -> dict:
    return {
        "code": course["code"],
        "name": course["name"],
        "credits": course["credits"],
        "prerequisites": "، ".join(course.get("prerequisites") or []),
        "final_exam": course.get("final_exam") or "",
        "section": section["id"],
        "crn": section["crn"] if first else "",
        "days": "/".join(meeting["days"]),
        "start": meeting["start"],
        "end": meeting["end"],
        "instructor": (section.get("instructor") or "") if first else "",
        "capacity": section.get("capacity") if first else None,
        "enrolled": (section.get("enrolled") or 0) if first else None,
    }


def _remaining_formula(row: int) -> str:
    capacity = get_column_letter(_POSITION["capacity"])
    enrolled = get_column_letter(_POSITION["enrolled"])
    return f'=IF({capacity}{row}="","",{capacity}{row}-{enrolled}{row})'


def _style_row(ws, row: int, fill: Optional[PatternFill]) -> None:
    for cell in ws[row]:
        cell.border = _ROW_BORDER
        cell.alignment = _CENTER
        if fill:
            cell.fill = fill
    ws.cell(row, _POSITION["name"]).alignment = Alignment(horizontal="right", vertical="center")
    for key in ("crn", "start", "end"):
        ws.cell(row, _POSITION[key]).number_format = "@"   # text, so Excel doesn't change it


def _write_help(ws) -> None:
    ws.sheet_view.rightToLeft = True
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 90
    for line in _HELP:
        ws.append(line)
    ws["A1"].font = Font(bold=True, size=14)
    for row in range(3, len(_HELP) + 1):
        ws.cell(row, 1).font = Font(bold=True)
        ws.cell(row, 2).alignment = Alignment(wrap_text=True, vertical="top")


# ---------------------------------------------------------------- reading one cell

def _norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def _int(value) -> Optional[int]:
    """None for an empty cell; raises ValueError for anything not a whole number >= 0."""
    text = _text(value)
    if not text:
        return None
    number = float(text)
    if not number.is_integer() or number < 0:
        raise ValueError(text)
    return int(number)


def _credits(value) -> Optional[int]:
    number = _int(value)
    if number is not None and not 0 < number <= 12:
        raise ValueError(number)
    return number


def _time(value) -> str:
    """'HH:MM' from an Excel time, a datetime, a day fraction or text like 8:00 / 1:30 PM."""
    if isinstance(value, datetime):
        value = value.time()
    if isinstance(value, dtime):
        return f"{value.hour:02d}:{value.minute:02d}"
    if isinstance(value, (int, float)) and 0 <= value <= 1:
        minutes = round(value * 24 * 60)
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    text = _text(value).upper().replace("ص", "AM").replace("م", "PM").replace(".", ":")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)?", text)
    if not m:
        raise ValueError(_text(value))
    hour, minute, half = int(m.group(1)), int(m.group(2)), m.group(3)
    if half == "PM" and hour < 12:
        hour += 12
    if half == "AM" and hour == 12:
        hour = 0
    if minute > 59 or hour > 24 or (hour == 24 and minute):
        raise ValueError(_text(value))
    return f"{hour:02d}:{minute:02d}"


def _days(value) -> List[str]:
    parts = [p for p in re.split(r"[/,،\-\s]+|\s+و", _text(value)) if p]
    indexes = []
    for part in parts:
        index = _DAY_ALIASES.get(part.lower())
        if index is None and part.startswith("و"):
            index = _DAY_ALIASES.get(part[1:])
        if index is None:
            raise ValueError(part)
        if index not in indexes:
            indexes.append(index)
    if not indexes:
        raise ValueError("")
    return [DAYS[i] for i in sorted(indexes)]


def _exam(value) -> str:
    if isinstance(value, datetime):
        return value.strftime(EXAM_DATETIME_FORMAT)
    text = _text(value)
    if not text:
        return UNKNOWN
    if text in NO_EXAM_SENTINELS:
        return text
    # "15/12/2026 8:00 am" is accepted too; it is saved as "15-12-2026 08:00 AM".
    exam = parse_exam_datetime(text.replace("/", "-").upper())
    if exam is None:
        raise ValueError(text)
    return exam.strftime(EXAM_DATETIME_FORMAT)


# ---------------------------------------------------------------- reading the file

def parse_excel(data: bytes) -> Tuple[List[dict], List[dict]]:
    """
    (offerings, problems). `problems` lists {"row", "column", "code", "value"}
    with the Excel row number and the column's header; offerings is only
    usable when problems is empty.
    """
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise OfferingsError("not_excel") from e
    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    if not header:
        raise OfferingsError("no_header")
    position = _find_columns(header)

    reader = _SheetReader()
    for row_number, values in enumerate(rows, start=2):
        if row_number > MAX_ROWS + 1:
            reader.problem(row_number, "code", "too_many_rows", MAX_ROWS)
            break
        reader.add_row(row_number, {
            key: (values[i] if i < len(values) else None) for key, i in position.items()
        })
    reader.check_prerequisites()

    if not reader.courses and not reader.problems:
        raise OfferingsError("empty")
    return list(reader.courses.values()), sorted(reader.problems, key=lambda p: p["row"])


def _find_columns(header) -> Dict[str, int]:
    """{column key: its place in the file}; the order of the columns is free."""
    keys = {}
    for key, arabic, others in COLUMNS:
        for name in [arabic, *others]:
            keys[_norm(name)] = key
    position: Dict[str, int] = {}
    for i, cell in enumerate(header):
        key = keys.get(_norm(cell))
        if key and key not in position:
            position[key] = i
    missing = [arabic for key, arabic, _ in COLUMNS if key in REQUIRED_COLUMNS and key not in position]
    if missing:
        raise OfferingsError("missing_columns:" + "، ".join(missing))
    return position


class _SheetReader:
    """Collects the courses row by row, and every problem found on the way."""

    _HEADERS = {key: arabic for key, arabic, _ in COLUMNS}

    def __init__(self):
        self.courses: Dict[str, dict] = {}
        self.problems: List[dict] = []
        self._sections: Dict[Tuple[str, str], dict] = {}
        self._crns = set()
        self._prerequisites: List[Tuple[int, str, str]] = []   # (row, course, prerequisite)

    def problem(self, row: int, key: str, code: str, value="") -> None:
        self.problems.append({"row": row, "column": self._HEADERS[key], "code": code,
                              "value": _text(value)[:60]})

    def _read(self, row: int, cell: dict, key: str, convert, error: str):
        """The cell's value, or None (and a problem) when it can't be read."""
        try:
            return convert(cell.get(key))
        except ValueError:
            self.problem(row, key, error, cell.get(key))
            return None

    def add_row(self, row: int, cell: dict) -> None:
        if all(_text(value) == "" for value in cell.values()):
            return   # empty row
        code = _text(cell.get("code"))
        if not code:
            self.problem(row, "code", "missing")
            return
        section_id = _text(cell.get("section"))
        if not section_id:
            self.problem(row, "section", "missing")
        course = self._read_course(row, code, cell)
        meeting = self._read_meeting(row, cell)
        if section_id:
            section = self._read_section(row, course, section_id, cell)
            self._add_meeting(row, section, meeting)

    def _read_course(self, row: int, code: str, cell: dict) -> dict:
        """The course columns: filled on the course's first row; later rows may repeat them."""
        course = self.courses.get(code)
        name = _text(cell.get("name"))
        credits = self._read(row, cell, "credits", _credits, "bad_number")
        exam = None
        if course is None or _text(cell.get("final_exam")):
            exam = self._read(row, cell, "final_exam", _exam, "bad_exam")

        if course is not None:
            if name and name != course["name"]:
                self.problem(row, "name", "course_mismatch", name)
            if credits is not None and credits != course["credits"]:
                self.problem(row, "credits", "course_mismatch", credits)
            if exam is not None and exam != course["final_exam"]:
                self.problem(row, "final_exam", "course_mismatch", cell.get("final_exam"))
            return course

        if not name:
            self.problem(row, "name", "missing")
        if not _text(cell.get("credits")):
            self.problem(row, "credits", "missing")
        prerequisites = [
            p.strip() for p in re.split(r"[,،;\n]+", _text(cell.get("prerequisites"))) if p.strip()
        ]
        self._prerequisites += [(row, code, p) for p in prerequisites]
        course = {"code": code, "name": name, "credits": credits or 0, "prerequisites": prerequisites,
                  "final_exam": exam or UNKNOWN, "sections": []}
        self.courses[code] = course
        return course

    def _read_meeting(self, row: int, cell: dict) -> Optional[dict]:
        """The days and times on this row, or None when they have a problem."""
        try:
            days = _days(cell.get("days"))
        except ValueError as e:
            self.problem(row, "days", "bad_days" if str(e) else "missing", cell.get("days"))
            days = None
        start = self._read_time(row, cell, "start")
        end = self._read_time(row, cell, "end")
        if not (start and end):
            return None
        if to_minutes(end) <= to_minutes(start):
            self.problem(row, "end", "end_before_start", f"{start} - {end}")
            return None
        if to_minutes(start) < EARLIEST or to_minutes(end) > LATEST:
            self.problem(row, "start", "out_of_hours", f"{start} - {end}")
            return None
        return {"days": days, "start": start, "end": end} if days else None

    def _read_time(self, row: int, cell: dict, key: str) -> Optional[str]:
        if not _text(cell.get(key)):
            self.problem(row, key, "missing")
            return None
        return self._read(row, cell, key, _time, "bad_time")

    def _read_section(self, row: int, course: dict, section_id: str, cell: dict) -> dict:
        """The section columns: filled on the section's first row; later rows may repeat them."""
        crn = _text(cell.get("crn"))
        instructor = _text(cell.get("instructor"))
        capacity = self._read(row, cell, "capacity", _int, "bad_number")
        enrolled = self._read(row, cell, "enrolled", _int, "bad_number")

        key = (course["code"], section_id)
        section = self._sections.get(key)
        if section is not None:
            if crn and crn != section["crn"]:
                self.problem(row, "crn", "section_mismatch", crn)
            if instructor and instructor != section["instructor"]:
                self.problem(row, "instructor", "section_mismatch", instructor)
            if capacity is not None and capacity != section["capacity"]:
                self.problem(row, "capacity", "section_mismatch", capacity)
            if enrolled is not None and enrolled != section["enrolled"]:
                self.problem(row, "enrolled", "section_mismatch", enrolled)
            return section

        self._check_crn(row, crn)
        if capacity is not None and enrolled is not None and enrolled > capacity:
            self.problem(row, "enrolled", "over_capacity", f"{enrolled} / {capacity}")
        section = {"id": section_id, "crn": crn, "instructor": instructor,
                   "capacity": capacity, "enrolled": enrolled or 0, "meetings": []}
        self._sections[key] = section
        course["sections"].append(section)
        return section

    def _check_crn(self, row: int, crn: str) -> None:
        if not crn:
            self.problem(row, "crn", "missing")
        elif not re.fullmatch(r"\d{3,10}", crn):
            self.problem(row, "crn", "bad_crn", crn)
        elif crn in self._crns:
            self.problem(row, "crn", "duplicate_crn", crn)
        else:
            self._crns.add(crn)

    def _add_meeting(self, row: int, section: dict, meeting: Optional[dict]) -> None:
        if meeting is None:
            return
        if any(same_time(meeting, other) for other in section["meetings"]):
            self.problem(row, "start", "section_overlap", f"{meeting['start']} - {meeting['end']}")
        else:
            section["meetings"].append(meeting)

    def check_prerequisites(self) -> None:
        """After the last row, when every course in the file is known."""
        for row, code, prerequisite in self._prerequisites:
            if prerequisite not in self.courses:
                self.problem(row, "prerequisites", "unknown_prereq", prerequisite)
            elif prerequisite == code:
                self.problem(row, "prerequisites", "self_prereq", prerequisite)
