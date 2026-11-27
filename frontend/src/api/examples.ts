import years from '../../../examples/01-start-years.request.json'
import phases from '../../../examples/02-phases.request.json'
import compare from '../../../examples/03-compare-phases.request.json'
import countries from '../../../examples/04-recruiting-countries.request.json'
import network from '../../../examples/05-sponsor-drug-network.request.json'
import { parseResult } from './client'
import type { QueryRequest, Result } from './client'

type Example = { label: string; request: QueryRequest; load: () => Promise<{ default: string }> }

export const examples: Example[] = [
  { label: 'Start years', request: years, load: () => import('../../../examples/01-start-years.response.json?raw') },
  { label: 'Phases', request: phases, load: () => import('../../../examples/02-phases.response.json?raw') },
  { label: 'Compare drugs', request: compare, load: () => import('../../../examples/03-compare-phases.response.json?raw') },
  { label: 'Recruiting countries', request: countries, load: () => import('../../../examples/04-recruiting-countries.response.json?raw') },
  { label: 'Sponsor network', request: network, load: () => import('../../../examples/05-sponsor-drug-network.response.json?raw') },
]

export async function recordedResult(example: Example): Promise<Result> {
  return parseResult((await example.load()).default, example.request, 'recorded')
}
