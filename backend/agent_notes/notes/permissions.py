"""Permission evaluation. The notes layer (NoteStore) is the only place this runs."""
from __future__ import annotations

from .models import PermLevel, SubjectType, UserContext


def subject_matches(ctx: UserContext, subject_type: SubjectType, subject_id: int) -> bool:
    if subject_type == SubjectType.PUBLIC:
        return True
    if subject_type == SubjectType.AUTHENTICATED:
        return ctx.is_authenticated
    if subject_type == SubjectType.USER:
        return ctx.user_id == subject_id
    return False


def level_satisfies(have: PermLevel, want: PermLevel) -> bool:
    if want == PermLevel.READ:
        return have in (PermLevel.READ, PermLevel.EDIT)
    return have == PermLevel.EDIT
