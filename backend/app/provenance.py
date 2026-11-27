"""Shared matched-study representation and bounded citation materialization."""

from dataclasses import dataclass

from .registry import scope_error
from .schemas.response import Citation, CohortCoverage, SourceValue
from .studies import Evidence, Study


@dataclass(frozen=True)
class MatchedStudy:
    study: Study
    fields: Evidence


@dataclass(frozen=True)
class Cohort:
    coverage: CohortCoverage
    studies: tuple[MatchedStudy, ...]


type Members = dict[str, Evidence]


class CitationBudget:
    """Charge for intermediate memberships and final encoded evidence independently."""

    def __init__(self) -> None:
        self.placements = 0
        self.remaining_bytes = 6 * 1024 * 1024

    def add(self, members: Members, match: MatchedStudy, dimension: Evidence) -> None:
        nct_id = match.study.nct_id
        if nct_id not in members:
            self.placements += 1
            if self.placements > 100_000:
                raise scope_error("The query exceeds the study-to-bucket evidence budget.")
            members[nct_id] = match.fields | dimension

    def citations(self, members: Members) -> list[Citation]:
        result = []
        for nct_id, fields in sorted(members.items()):
            citation = Citation(
                nct_id=nct_id,
                url=f"https://clinicaltrials.gov/study/{nct_id}",
                fields=[
                    SourceValue(path=path, value=value) for path, value in sorted(fields.items())
                ],
            )
            self.remaining_bytes -= len(citation.model_dump_json().encode("utf-8"))
            if self.remaining_bytes < 0:
                raise scope_error("The complete evidence exceeds the response byte budget.")
            result.append(citation)
        return result
