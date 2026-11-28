"""Normalize registry data with JSON Pointers into the exact fetched projection."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from pydantic import JsonValue

from .registry import record_id, registry_error
from .schemas.plan import DateMode, LocationMode
from .schemas.request import Filters

Path = tuple[str | int, ...]
Evidence = dict[str, JsonValue]

PROTOCOL: Path = ("protocolSection",)
ID: Path = (*PROTOCOL, "identificationModule", "nctId")
START: Path = (*PROTOCOL, "statusModule", "startDateStruct")
STATUS: Path = (*PROTOCOL, "statusModule", "overallStatus")
PHASE: Path = (*PROTOCOL, "designModule", "phases")
STUDY_TYPE: Path = (*PROTOCOL, "designModule", "studyType")
CONDITION: Path = (*PROTOCOL, "conditionsModule", "conditions")
INTERVENTIONS: Path = (*PROTOCOL, "armsInterventionsModule", "interventions")
SPONSOR: Path = (*PROTOCOL, "sponsorCollaboratorsModule", "leadSponsor")
LOCATIONS: Path = (*PROTOCOL, "contactsLocationsModule", "locations")

# Registry submitters record many antibodies and other biologic drugs as BIOLOGICAL rather than
# DRUG (e.g. pembrolizumab, nivolumab). Both types define drug identity; the cited `type` field
# keeps the distinction visible in every citation.
DRUG_TYPES = frozenset({"DRUG", "BIOLOGICAL"})

PARTIAL_DATE = re.compile(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?")


def name_key(value: str) -> str:
    """Match only case, Unicode, and whitespace variants of submitted names."""
    return display_name(value).casefold()


def display_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def pointer(path: Path) -> str:
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in path)


def raw_at(raw: dict[str, JsonValue], path: Path) -> tuple[bool, JsonValue]:
    """Distinguish a missing pointer from a present field whose value is null."""
    value: JsonValue = raw
    for part in path:
        if isinstance(part, int) and isinstance(value, list) and 0 <= part < len(value):
            value = value[part]
        elif isinstance(part, str) and isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return False, None
    return True, value


def string(value: JsonValue) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise registry_error("A projected registry text field has an unexpected type.")
    return value if value.strip() else None


def strings(value: JsonValue) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise registry_error("A projected registry list has an unexpected type.")
    return tuple(item for item in value if isinstance(item, str) and item.strip())


def objects(value: JsonValue) -> list[dict[str, JsonValue]]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise registry_error("A projected registry record list has an unexpected type.")
    return [item for item in value if isinstance(item, dict)]


@dataclass(frozen=True)
class Intervention:
    index: int
    kind: str | None
    name: str | None
    aliases: tuple[str, ...]

    @property
    def path(self) -> Path:
        return (*INTERVENTIONS, self.index)


@dataclass(frozen=True)
class Site:
    index: int
    country: str | None
    status: str | None

    @property
    def path(self) -> Path:
        return (*LOCATIONS, self.index)


@dataclass(frozen=True)
class Study:
    nct_id: str
    raw: dict[str, JsonValue]
    year: int | None
    date_type: str | None
    phases: tuple[str, ...]
    overall_status: str | None
    study_type: str | None
    sponsor: str | None
    sponsor_class: str | None
    interventions: tuple[Intervention, ...]
    sites: tuple[Site, ...]

    def evidence(self, *paths: Path) -> Evidence:
        fields: Evidence = {}
        for path in paths:
            present, value = raw_at(self.raw, path)
            if present:
                fields[pointer(path)] = value
        return fields

    def missing_evidence(self, path: Path) -> Evidence:
        # Cite the closest present module, null, or empty collection without inventing a field.
        while len(path) > 1:
            evidence = self.evidence(path)
            if evidence:
                return evidence
            path = path[:-1]
        return self.evidence(ID)

    def matching_sites(self, mode: LocationMode) -> tuple[Site, ...]:
        if mode == "recruiting_site":
            return tuple(site for site in self.sites if site.status == "RECRUITING")
        return self.sites


def start_date(raw: dict[str, JsonValue]) -> tuple[int | None, str | None]:
    _, struct = raw_at(raw, START)
    if struct is None:
        return None, None
    if not isinstance(struct, dict):
        raise registry_error("A registry study start date has an unexpected shape.")
    date_type = string(struct.get("type"))
    text = string(struct.get("date"))
    if text is None:
        return None, date_type
    if PARTIAL_DATE.fullmatch(text):
        try:
            normalized = {4: text + "-01-01", 7: text + "-01"}.get(len(text), text)
            return date.fromisoformat(normalized).year, date_type
        except ValueError:
            pass
    raise registry_error("A registry study has an invalid recorded start date.")


def normalize_study(raw: dict[str, JsonValue]) -> Study:
    """Preserve array indices even when several entries share a country or name."""
    nct_id = record_id(raw)
    year, date_type = start_date(raw)
    interventions = objects(raw_at(raw, INTERVENTIONS)[1])
    sites = objects(raw_at(raw, LOCATIONS)[1])
    return Study(
        nct_id=nct_id,
        raw=raw,
        year=year,
        date_type=date_type,
        phases=strings(raw_at(raw, PHASE)[1]),
        overall_status=string(raw_at(raw, STATUS)[1]),
        study_type=string(raw_at(raw, STUDY_TYPE)[1]),
        sponsor=string(raw_at(raw, (*SPONSOR, "name"))[1]),
        sponsor_class=string(raw_at(raw, (*SPONSOR, "class"))[1]),
        interventions=tuple(
            Intervention(
                i,
                string(item.get("type")),
                string(item.get("name")),
                strings(item.get("otherNames")),
            )
            for i, item in enumerate(interventions)
        ),
        sites=tuple(
            Site(i, string(item.get("country")), string(item.get("status")))
            for i, item in enumerate(sites)
        ),
    )


def eligibility(
    study: Study, filters: Filters, *, location_mode: LocationMode, date_mode: DateMode
) -> Evidence | None:
    """Return the raw predicates supporting membership, or reject the candidate."""
    paths = [ID]
    for allowed, value, path in (
        (filters.statuses, study.overall_status, STATUS),
        ([filters.study_type] if filters.study_type else [], study.study_type, STUDY_TYPE),
    ):
        if allowed:
            if value not in allowed:
                return None
            paths.append(path)
    if filters.phases:
        if not set(filters.phases).intersection(study.phases):
            return None
        paths.append(PHASE)
    if filters.start_year is not None or filters.end_year is not None or date_mode == "actual":
        if study.year is None:
            return None
        if filters.start_year is not None and study.year < filters.start_year:
            return None
        if filters.end_year is not None and study.year > filters.end_year:
            return None
        if date_mode == "actual" and study.date_type != "ACTUAL":
            return None
        paths.append(START)
    if filters.condition:
        # The search establishes concept membership. This is the submitted label, when present.
        paths.append(CONDITION)
    if filters.sponsor:
        if study.sponsor is None or name_key(study.sponsor) != name_key(filters.sponsor):
            return None
        paths.append((*SPONSOR, "name"))
    if filters.drug_name:
        target = name_key(filters.drug_name)
        drug_paths: list[Path] = []
        for entry in study.interventions:
            if entry.kind not in DRUG_TYPES:
                continue
            if entry.name and name_key(entry.name) == target:
                drug_paths.extend([(*entry.path, "name"), (*entry.path, "type")])
            elif any(name_key(alias) == target for alias in entry.aliases):
                drug_paths.extend([(*entry.path, "otherNames"), (*entry.path, "type")])
        if not drug_paths:
            return None
        paths.extend(drug_paths)
    if filters.country or location_mode == "recruiting_site":
        target_country = name_key(filters.country) if filters.country else None
        matches = [
            site
            for site in study.matching_sites(location_mode)
            if target_country is None or (site.country and name_key(site.country) == target_country)
        ]
        if not matches:
            return None
        # One witness proves eligibility. Bucket evidence uses a witness in that bucket's country.
        if filters.country:
            paths.append((*matches[0].path, "country"))
        if location_mode == "recruiting_site":
            paths.append((*matches[0].path, "status"))
    return study.evidence(*paths)
