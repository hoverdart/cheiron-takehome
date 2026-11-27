import type { Filters } from './api/client'

const words: Record<string, string> = {
  DRUG: 'Drug', BIOLOGICAL: 'Biological', lead_sponsor: 'Lead sponsor', drug: 'Drug',
  EARLY_PHASE1: 'Early Phase 1', PHASE1: 'Phase 1', PHASE2: 'Phase 2',
  PHASE3: 'Phase 3', PHASE4: 'Phase 4', NA: 'Not applicable',
  RECRUITING: 'Recruiting', COMPLETED: 'Completed',
  NOT_YET_RECRUITING: 'Not yet recruiting', ACTIVE_NOT_RECRUITING: 'Active, not recruiting',
  ENROLLING_BY_INVITATION: 'Enrolling by invitation', INTERVENTIONAL: 'Interventional',
  OBSERVATIONAL: 'Observational', EXPANDED_ACCESS: 'Expanded access',
}

export function label(value: string | number): string {
  return Object.hasOwn(words, value) ? words[value]! : String(value)
}

export const count = new Intl.NumberFormat('en-US').format

export function utcDate(value: string, time = false): string {
  const normalized = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : value + 'Z'
  const date = new Date(normalized)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat('en-GB', {
    dateStyle: 'medium', ...(time ? { timeStyle: 'short' } : {}), timeZone: 'UTC',
  }).format(date) + (time ? ' UTC' : '')
}

export function filterLabels(filters: Filters): string[] {
  const entries = [
    filters.drug_name, filters.condition, filters.sponsor, filters.country,
    filters.study_type && label(filters.study_type),
    filters.phases?.map(label).join(' or '),
    filters.statuses?.map(label).join(' or '),
    filters.start_year != null && filters.end_year != null
      ? `${filters.start_year}–${filters.end_year}`
      : filters.start_year != null ? `Since ${filters.start_year}`
      : filters.end_year != null ? `Through ${filters.end_year}` : null,
  ]
  return entries.filter((entry): entry is string => Boolean(entry))
}
