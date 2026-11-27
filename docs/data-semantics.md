# ClinicalTrials.gov source and semantics

The authoritative source is the ClinicalTrials.gov v2 JSON API. The verification on November 27, 2026 returned API version `2.0.5` and index timestamp `2026-11-27T10:00:05`. These values are observed snapshots. [API reference](https://clinicaltrials.gov/data-api/api), [study metadata](https://clinicaltrials.gov/api/v2/studies/metadata), [study data dictionary](https://clinicaltrials.gov/data-api/about-api/study-data-structure), [version endpoint](https://clinicaltrials.gov/api/v2/version).

## Verified request parameters

| Parameter | Verified behavior |
| --- | --- |
| `query.cond`, `query.intr`, `query.spons` | Accepted quoted registry phrases in condition, intervention and sponsor search areas. These are registry searches, including registry indexing rules and synonyms. |
| `filter.overallStatus` | Accepted a single `RECRUITING` and multiple pipe-separated values. |
| `filter.advanced` | Accepted `AREA[StartDate]RANGE[2025-01-01, MAX]` and `AREA[StudyType]INTERVENTIONAL`, including a conjunction and a closed whole-year range. NCT00002455 stores a month-only date, `1971-04`, which was included by a whole-1971 range. |
| `fields` | Accepted the production projection below. `StartDateStruct` preserves the date type, which the narrower `StartDate` projection omitted. |
| `pageSize`, `countTotal`, `pageToken` | Size two returned an opaque `nextPageToken`; the initial `countTotal=true` returned `totalCount`. Replaying the search parameters and passing the token returned two additional records. |
| `query.locn`, `sort` | Probes accepted a quoted location phrase and `StartDate:asc`. `NCTId:asc` was rejected. Production uses the registry's default traversal and local country eligibility. |

## Projected source fields

Paths below are relative to `protocolSection`. Citation pointers are relative to the projected study object, including the `/protocolSection/` prefix. Array indices refer to the retrieved projection.

| Projection | Verified values and fields |
| --- | --- |
| `NCTId,BriefTitle` | `identificationModule.nctId`, `briefTitle`. NCT ID is the deduplication key. |
| `StartDateStruct,OverallStatus` | `statusModule.startDateStruct.date` and optional `type`, plus `statusModule.overallStatus`. Start dates have year, month or day precision. Type can be ACTUAL, ESTIMATED, or absent. |
| `Phase,StudyType` | `designModule.phases` and `studyType`. Phase is a list. `NA` is a recorded value. |
| `Condition` | `conditionsModule.conditions` records submitted labels. |
| `Intervention` | `armsInterventionsModule.interventions[]` preserves `name`, `type`, optional `otherNames`, and optional `armGroupLabels`. |
| `LeadSponsor` | `sponsorCollaboratorsModule.leadSponsor.name` and `class`. |
| `LocationCountry,LocationStatus` | `contactsLocationsModule.locations[]` holds optional `country` and site `status`. These are distinct from overall study status. |

## Public fixture provenance

[First page](fixtures/projected-page-1.json) and [second page](fixtures/projected-page-2.json) are unchanged HTTP response bodies captured at 2026-11-27T20:51:55Z. They are pagination probes, with more pages available. Request `GET /api/v2/studies` with `query.cond="Pancreatic Cancer"`, `filter.overallStatus=RECRUITING`, `pageSize=2` and the projection above. The first request used `countTotal=true`. The second omitted it and passed the first response's `nextPageToken` as `pageToken`.

These pages include a study with phase `NA`, a study with multiple phases, repeated locations within one country and site statuses that differ from overall status. See the [captured version response](fixtures/version.json), [NCT04498767](https://clinicaltrials.gov/study/NCT04498767) and [NCT06483555](https://clinicaltrials.gov/study/NCT06483555).
