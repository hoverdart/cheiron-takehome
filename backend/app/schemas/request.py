"""Versioned public input and shared registry filter vocabulary."""

import unicodedata
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Phase = Literal["EARLY_PHASE1", "PHASE1", "PHASE2", "PHASE3", "PHASE4", "NA"]
Status = Literal[
    "ACTIVE_NOT_RECRUITING",
    "COMPLETED",
    "ENROLLING_BY_INVITATION",
    "NOT_YET_RECRUITING",
    "RECRUITING",
    "SUSPENDED",
    "TERMINATED",
    "WITHDRAWN",
    "AVAILABLE",
    "NO_LONGER_AVAILABLE",
    "TEMPORARILY_NOT_AVAILABLE",
    "APPROVED_FOR_MARKETING",
    "WITHHELD",
    "UNKNOWN",
]
StudyType = Literal["INTERVENTIONAL", "OBSERVATIONAL", "EXPANDED_ACCESS"]
Year = Annotated[int, Field(strict=True, ge=1900, le=2100)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


def plain_text(value: str) -> str:
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise ValueError("Control characters are invalid")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Text must contain a non-whitespace character")
    return cleaned


def literal_term(value: str) -> str:
    # Normalize before checking so compatibility characters cannot become search operators.
    value = " ".join(unicodedata.normalize("NFKC", plain_text(value)).split())
    if any(char in value for char in '"\\*?[]{}'):
        raise ValueError("Use a plain name without quotes, backslashes, or search operators")
    if not value or not any(char.isalnum() for char in value):
        raise ValueError("A filter name must contain a letter or digit")
    if len(value) > 200:
        raise ValueError("A normalized filter name may have at most 200 characters")
    return value


QueryText = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=2000), AfterValidator(plain_text)
]
Label = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=160), AfterValidator(plain_text)
]
Term = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=200), AfterValidator(literal_term)
]


class Filters(Contract):
    drug_name: Term | None = None
    condition: Term | None = None
    sponsor: Term | None = None
    country: Term | None = None
    phases: Annotated[list[Phase], Field(max_length=6)] = Field(default_factory=list)
    statuses: Annotated[list[Status], Field(max_length=14)] = Field(default_factory=list)
    start_year: Year | None = None
    end_year: Year | None = None
    study_type: StudyType | None = None

    @model_validator(mode="after")
    def validate_interval(self) -> Self:
        if self.start_year is not None and self.end_year is not None:
            if self.start_year > self.end_year:
                raise ValueError("start_year must be at or before end_year")
        return self


class QueryRequest(Contract):
    query: QueryText
    filters: Filters = Field(default_factory=Filters)
