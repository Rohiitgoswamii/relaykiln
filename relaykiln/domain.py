"""Contracts shared by the workers, policy, and persistence layer."""
import re
from dataclasses import dataclass


class WorkflowError(Exception):
    """A problem an operator can act on."""


@dataclass(frozen=True)
class Case:
    case_id: str
    order_id: str
    issue: str
    note: str = ""

    @classmethod
    def parse(cls, value):
        if not isinstance(value, dict) or not {"case_id", "order_id", "issue"} <= value.keys():
            raise WorkflowError("Expected case_id, order_id, and issue.")
        if set(value) - {"case_id", "order_id", "issue", "note"}:
            raise WorkflowError("Case contains unexpected fields.")
        case = cls(**value)
        for key in ("case_id", "order_id"):
            if not isinstance(getattr(case, key), str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,64}", getattr(case, key)
            ):
                raise WorkflowError(f"Invalid {key}.")
        if case.issue not in ("late_delivery", "missing_package", "other"):
            raise WorkflowError("Unsupported issue.")
        if not isinstance(case.note, str) or len(case.note) > 1000:
            raise WorkflowError("Note must be text with at most 1,000 characters.")
        return case
