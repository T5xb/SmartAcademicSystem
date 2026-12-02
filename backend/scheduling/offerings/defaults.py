"""
The built-in data: every course in the IMSIU Computer Science study plan
with made-up sections, times, doctors and seats (see plan_offerings.py).
Used until the admin uploads an Excel file.
"""
from typing import List


def default_offerings() -> List[dict]:
    """
    Every course in the IMSIU Computer Science study plan with made-up
    sections, times, doctors and seats (see plan_offerings.py).
    """
    from ..plan_offerings import build_offerings

    return build_offerings()
