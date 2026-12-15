"""Small business rules shared by the sample generator and (in milestone 4) validation."""

import re
from typing import Literal

Flag = Literal["low", "normal", "high"]

_RANGE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[-–]\s*(-?\d+(?:\.\d+)?)\s*$")
_UPPER = re.compile(r"^\s*(<=?|≤)\s*(-?\d+(?:\.\d+)?)\s*$")
_LOWER = re.compile(r"^\s*(>=?|≥)\s*(-?\d+(?:\.\d+)?)\s*$")


def compute_lab_flag(value: float, reference_range: str) -> Flag | None:
    """Flag a lab value against a printed reference range.

    Supports "70-99", "<200", "<=200", ">40", ">=40". Returns None if the range
    can't be parsed (the caller then can't validate the flag).
    """
    if m := _RANGE.match(reference_range):
        low, high = float(m.group(1)), float(m.group(2))
        if value < low:
            return "low"
        if value > high:
            return "high"
        return "normal"
    if m := _UPPER.match(reference_range):
        limit = float(m.group(2))
        inclusive = m.group(1) in ("<=", "≤")
        ok = value <= limit if inclusive else value < limit
        return "normal" if ok else "high"
    if m := _LOWER.match(reference_range):
        limit = float(m.group(2))
        inclusive = m.group(1) in (">=", "≥")
        ok = value >= limit if inclusive else value > limit
        return "normal" if ok else "low"
    return None
