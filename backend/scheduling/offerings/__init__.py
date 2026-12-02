"""
The offered courses and sections (times, instructors, CRNs, seats), editable
by the admin as an Excel file.

    defaults.py  the built-in data: the whole study plan with made-up sections,
                 times and seats, used until the admin uploads a file
    excel.py     the Excel file: writing it, and reading and checking an upload
                 (a file is only saved when no row has a problem)
    storage.py   the saved data and file, in the shared database (sas_meta), so
                 every server on the team's database shows the same seats
    courses.py   the plain data as the scheduler's Course objects

A section is closed when its taken seats reach its seat count; the schedule
page then won't pick it.

Plain data is a list of course dicts:
    {"code", "name", "credits", "prerequisites": [...], "final_exam",
     "sections": [{"id", "crn", "instructor", "capacity", "enrolled",
                   "meetings": [{"days": [...], "start": "HH:MM", "end": "HH:MM"}]}]}
"""
from .courses import is_closed, to_courses
from .defaults import default_offerings
from .excel import COLUMNS, SHEET_NAME, OfferingsError, parse_excel, to_excel
from .storage import DEFAULT_FILE, clear_saved, default_file, load_file, load_saved, save, save_file

__all__ = [
    "COLUMNS", "DEFAULT_FILE", "SHEET_NAME", "OfferingsError", "clear_saved", "default_file",
    "default_offerings", "is_closed", "load_file", "load_saved", "parse_excel", "save",
    "save_file", "to_courses", "to_excel",
]
