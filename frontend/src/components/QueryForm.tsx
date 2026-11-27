import { useId, useState } from 'react'
import type { Dispatch, FormEvent, SetStateAction } from 'react'
import { ArrowRight, ChevronDown, CircleStop, History, SlidersHorizontal } from 'lucide-react'
import type { Filters, QueryRequest } from '../api/client'
import { validRequest } from '../api/client'
import { examples } from '../api/examples'
import { label } from '../format'

export type Draft = { query: string; filters: Filters }

const textFields = { condition: 'Condition', drug_name: 'Drug', sponsor: 'Lead sponsor', country: 'Site country' } as const
const years = { start_year: 'From start year', end_year: 'Through start year' } as const
const phases = ['EARLY_PHASE1', 'PHASE1', 'PHASE2', 'PHASE3', 'PHASE4', 'NA'] as const
const statuses = [
  'RECRUITING', 'NOT_YET_RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION',
  'COMPLETED', 'SUSPENDED', 'TERMINATED', 'WITHDRAWN', 'AVAILABLE', 'NO_LONGER_AVAILABLE',
  'TEMPORARILY_NOT_AVAILABLE', 'APPROVED_FOR_MARKETING', 'WITHHELD', 'UNKNOWN',
] as const

export function toRequest(draft: Draft): QueryRequest {
  const query = draft.query.replace(/[\r\n\t]+/gu, ' ').trim()
  const filters = Object.fromEntries(
    Object.entries(draft.filters)
      .map(([key, value]) => [key, typeof value === 'string' ? value.trim() : value])
      .filter(([, v]) => v != null && v !== '' && (!Array.isArray(v) || v.length > 0)),
  )
  return Object.keys(filters).length ? { query, filters } : { query }
}

type Props = {
  draft: Draft
  setDraft: Dispatch<SetStateAction<Draft>>
  pending: boolean
  run: (request: QueryRequest) => void
  openRecorded: (index: number) => void
  cancel: () => void
}

export function QueryForm({ draft, setDraft, pending, run, openRecorded, cancel }: Props) {
  const id = useId()
  const [formError, setError] = useState('')
  const request = toRequest(draft)
  const exampleIndex = examples.findIndex((example) => example.request.query === request.query)
  const canOpenRecorded = exampleIndex >= 0

  function filter<K extends keyof Filters>(key: K, value: Filters[K]) {
    setError('')
    setDraft((old) => ({ ...old, filters: { ...old.filters, [key]: value } }))
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    if (!validRequest(request)) {
      setError('Enter a question and check the filters. Use whole years from 1900 to 2100.')
      return
    }
    if (request.filters?.start_year != null && request.filters.end_year != null
      && request.filters.start_year > request.filters.end_year) {
      setError('The end year must be at or after the start year.')
      return
    }
    setError('')
    run(request)
  }

  return (
    <form className="query-form" onSubmit={submit} aria-label="Ask about clinical trials">
      <div className="composer">
        <label htmlFor={id}>Your research question</label>
        <textarea id={id} value={draft.query} rows={2} maxLength={2000} required
          placeholder="Which countries have the most recruiting melanoma studies since 2025?"
          aria-describedby={formError ? id + '-error' : undefined}
          aria-keyshortcuts="Control+Enter Meta+Enter"
          onChange={(event) => {
            setError('')
            setDraft((old) => ({ ...old, query: event.target.value }))
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }
          }}
        />
        <div className="composer-actions">
          {canOpenRecorded && <button type="button" className="button quiet" disabled={pending}
            onClick={() => openRecorded(exampleIndex)}><History /> View recorded result</button>}
          {pending
            ? <button type="button" className="button primary" onClick={(event) => { event.preventDefault(); cancel() }}><CircleStop /> Cancel</button>
            : <button type="submit" className="button primary">Run live <ArrowRight /></button>}
        </div>
      </div>
      {formError && <p id={id + '-error'} className="field-error" role="alert">{formError}</p>}
      <div className="query-controls">
        <div className="examples">
          <span className="examples-label">Try an example</span>
          <div className="example-list">
            {examples.map((example) => (
              <button key={example.label} type="button" className="button example"
                aria-pressed={request.query === example.request.query}
                onClick={() => { setDraft((old) => ({ ...old, query: example.request.query })); setError('') }}>
                {example.label}
              </button>
            ))}
          </div>
        </div>
        <details className="filters">
          <summary><SlidersHorizontal /> Filters{request.filters ? ' applied' : ''}<ChevronDown className="chevron" /></summary>
          <div className="filter-fields">
            {Object.entries(textFields).map(([field, name]) => {
              const key = field as keyof typeof textFields
              return <label key={key}>{name}<input maxLength={200} value={draft.filters[key] ?? ''}
                onChange={(event) => filter(key, event.target.value)} /></label>
            })}
            {Object.entries(years).map(([field, name]) => {
              const key = field as keyof typeof years
              return <label key={key}>{name}<input type="number" inputMode="numeric" min={1900} max={2100}
                value={draft.filters[key] ?? ''}
                onChange={(event) => filter(key, event.target.value ? event.target.valueAsNumber : null)} /></label>
            })}
            <label>Study type<select value={draft.filters.study_type ?? ''} onChange={(event) => {
              filter('study_type', (event.target.value || null) as Filters['study_type'])
            }}>
              <option value="">Any</option>
              {(['INTERVENTIONAL', 'OBSERVATIONAL', 'EXPANDED_ACCESS'] as const).map((value) => (
                <option value={value} key={value}>{label(value)}</option>
              ))}
            </select></label>
            <button className="button quiet clear-filters" type="button" disabled={!request.filters}
              onClick={() => { setDraft((old) => ({ ...old, filters: {} })); setError('') }}>Clear filters</button>
            <details className="filter-options">
              <summary>Trial phases <ChevronDown className="chevron" /></summary>
              <div>{phases.map((phase) => {
                const selected = draft.filters.phases ?? []
                return <label key={phase}><input type="checkbox" checked={selected.includes(phase)}
                  onChange={() => filter('phases', selected.includes(phase)
                    ? selected.filter((value) => value !== phase) : [...selected, phase])} />{label(phase)}</label>
              })}</div>
            </details>
            <details className="filter-options">
              <summary>Overall statuses <ChevronDown className="chevron" /></summary>
              <div>{statuses.map((status) => {
                const selected = draft.filters.statuses ?? []
                return <label key={status}><input type="checkbox" checked={selected.includes(status)}
                  onChange={() => filter('statuses', selected.includes(status)
                    ? selected.filter((value) => value !== status) : [...selected, status])} />{label(status)}</label>
              })}</div>
            </details>
          </div>
          <p className="filter-hint">Filters apply to the next live run and intersect with your question.</p>
        </details>
      </div>
      {canOpenRecorded && request.filters && <p className="recorded-scope">
        The recorded example uses its saved scope. Your filters apply to live runs.
      </p>}
    </form>
  )
}
