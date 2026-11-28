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

## Cohort eligibility and date interpretation

- `query.cond` supplies condition membership under the registry's search behavior. The category label in an individual study can differ from the search phrase. Citation fields show the submitted labels when available and cohort metadata preserves the actual search term.
- `query.intr` and `query.spons` are candidate discovery. A drug cohort also requires an exact normalized match to an intervention with `type` `DRUG` or `BIOLOGICAL`, using its name or a submitted `otherNames` value. Biologics such as pembrolizumab and nivolumab are often submitted as `BIOLOGICAL`; on 2026-11-27, 43 of the 157 exact-name pembrolizumab studies starting in 2024 used that type. Citations include the matched `type` field. Other types (procedures, devices, `OTHER`) are not drugs. A sponsor cohort also requires an exact match to the lead sponsor name. Names use Unicode NFKC, whitespace collapse and casefolding. The service has no synonym expansion of its own and depends on the registry discovering the candidate. Drug grouping and graph identities use the submitted intervention name.
- Country is matched to a registry site country. In `any_site`, a study with the requested overall `RECRUITING` status can contribute to a country whose listed sites have a different status. In `recruiting_site`, each counted country needs a site in that country whose status is `RECRUITING`. The country and status must come from the same location object. A separate country filter scopes the cohort. A geographic breakdown of that cohort can still show other eligible countries in its studies.
- Start-year bins use the first four digits of a valid recorded start date. The service retains full raw date precision and separate date types, including ACTUAL, ESTIMATED and unspecified. Explicit actual-only mode requires `type=ACTUAL`. An undated record (absent, null or empty date) cannot qualify for a date-constrained cohort and does not produce a time bucket in an unconstrained search. A present date that is not `YYYY`, `YYYY-MM` or `YYYY-MM-DD`, or is not a string, fails the whole query with `REGISTRY_ERROR` rather than being guessed or silently dropped. Explicit closed year ranges are zero-filled after complete retrieval. Open ranges show observed years. Estimates may include future starts.
- Structured and planned name constraints must agree after normalization. Enum arrays select any listed value, and compatible arrays are intersected during planning. Date ranges are inclusive. Any scalar or nonoverlapping constraint conflict returns an explicit clarification.

## Counting, missing data, and graph semantics

- Each row, graph node, and graph edge counts unique NCT IDs. Multi-phase studies can appear in multiple phase buckets. Repeated sites, intervention types, or drug entries in the same bucket contribute once. Cohorts are counted separately and can overlap. Comparison rows share category order, with zero for a cohort that has no eligible member in a displayed category. A comparison ranking uses the sum of the displayed cohort counts per category.
- Phase `NA` is an upstream value. Missing phase, lead sponsor or class, status and study type use an `Unknown` bucket with the nearest available raw field or containing module as evidence. Where an entire module is absent, the citation retains the registry identifier and the missing-dimension count is reported. Missing country, year, intervention type, and drug names are excluded from that dimension's buckets and counted in coverage.
- A sponsor–drug edge means the lead sponsor and recorded drug occur in the same study. Drug nodes are `DRUG` or `BIOLOGICAL` intervention names. A drug–drug edge means that two different submitted drug names appear in that study. The edge cites both source entities. Node weights include all eligible studies containing the entity, including studies whose relationships are excluded from display. The graph displays only endpoints of retained edges. Graph coverage includes isolated or excluded nodes and threshold/display exclusions. Co-occurrence cannot establish whether drugs were assigned to the same arm or administered together. Display pruning is greedy and deterministic: relationships are taken by descending weight, then key, while both the 40-node and 80-edge limits hold. When the node limit binds, a lighter relationship between already displayed nodes can be shown while a heavier one is omitted; omission counts are reported.
- Citation pointers are relative to the fetched projection. A cited location's index identifies the relevant projected array entry. Each citation contains raw NCT ID evidence plus the selected field witnesses and relevant eligibility fields. An empty citation array is valid for a zero after complete retrieval. An error does not produce an empty success chart.
