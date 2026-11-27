import { ArrowUpRight, Check, ChevronDown } from 'lucide-react'
import type { QueryResponse } from '../api/client'
import { count, filterLabels, utcDate } from '../format'

export function Coverage({ meta }: { meta: QueryResponse['meta'] }) {
  return (
    <aside className="coverage" aria-label="Registry coverage">
      <div className="coverage-heading">
        <h3>Registry coverage</h3>
        {meta.complete && <span className="complete"><Check /> Retrieval complete</span>}
      </div>
      {meta.dimension !== 'country' && <p className="interpretation">{meta.interpretation}</p>}
      {meta.cohorts.map((cohort) => {
        const filters = filterLabels(cohort.filters)
        return <section className="cohort" key={cohort.id} aria-label={cohort.label}>
          {meta.cohorts.length > 1 && <h4>{cohort.label}</h4>}
          {filters.length > 0 && <div className="filter-tags">{filters.map((filter, index) => <span key={index}>{filter}</span>)}</div>}
          <dl className="measures">
            <div><dt>Eligible studies</dt><dd>{count(cohort.eligible_studies)}</dd></div>
            <div><dt>Registry matches</dt><dd>{count(cohort.registry_total)}</dd></div>
            <div><dt>Pages retrieved</dt><dd>{count(cohort.pages)}</dd></div>
            {cohort.missing_dimension > 0 && <div><dt>Missing chart field</dt><dd>{count(cohort.missing_dimension)}</dd></div>}
          </dl>
          <details className="parameters">
            <summary>Search parameters <ChevronDown className="chevron" /></summary>
            <pre>{JSON.stringify(cohort.params, null, 2)}</pre>
          </details>
        </section>
      })}
      <div className="registry-snapshot">
        <div>Source <a href="https://clinicaltrials.gov/data-api/api" target="_blank" rel="noreferrer">ClinicalTrials.gov <ArrowUpRight /></a></div>
        <div>Registry index <time dateTime={meta.data_timestamp}>{utcDate(meta.data_timestamp, true)}</time></div>
        <div>API version <span>{meta.api_version}</span></div>
      </div>
      <details className="method">
        <summary>Counting and limitations <ChevronDown className="chevron" /></summary>
        <p>{meta.counting_rule}</p>
        <p>Retrieved <time dateTime={meta.retrieval_finished_at}>{utcDate(meta.retrieval_finished_at, true)}</time>.</p>
        {!!meta.omitted_categories && <p>{count(meta.omitted_categories)} categories outside the display limit.</p>}
        {meta.graph && <p>Edges need at least {count(meta.graph.min_edge_weight)} shared studies.
          {' '}{count(meta.graph.edges_below_threshold)} edges below threshold and {count(meta.graph.edges_omitted_by_display_limit)} outside the display limit.</p>}
        {Boolean(meta.warnings?.length) && <ul>{meta.warnings?.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
      </details>
    </aside>
  )
}
