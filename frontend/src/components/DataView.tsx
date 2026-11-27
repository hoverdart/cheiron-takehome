import { useState } from 'react'
import { ArrowUpRight } from 'lucide-react'
import type { QueryResponse } from '../api/client'
import type { Datum } from '../charts/data'
import { count } from '../format'
import { Pager } from './Pager'

const PAGE_SIZE = 18

export function DataView({ response, data, pick }: {
  response: QueryResponse; data: Datum[]; pick: (datum: Datum) => void
}) {
  const [mode, setMode] = useState<'node' | 'edge'>('node')
  const [page, setPage] = useState(0)
  const spec = response.visualization
  const graph = spec.type === 'network_graph'
  const grouped = !graph && Boolean(spec.encoding.series)
  const rows = graph ? data.filter((datum) => datum.kind === mode) : data
  const caption = graph ? (mode === 'node' ? 'Network nodes' : 'Network relationships') : 'Chart data'
  return <>
    {graph && <div className="data-choice" role="group" aria-label="Network data">
      <button type="button" className="button quiet" aria-pressed={mode === 'node'}
        onClick={() => { setMode('node'); setPage(0) }}>Nodes</button>
      <button type="button" className="button quiet" aria-pressed={mode === 'edge'}
        onClick={() => { setMode('edge'); setPage(0) }}>Relationships</button>
    </div>}
    <div className="table-scroll">
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead><tr>
          <th scope="col">{graph ? (mode === 'node' ? 'Entity' : 'Relationship') : spec.encoding.x.label}</th>
          {(grouped || (graph && mode === 'node')) && <th scope="col">{graph ? 'Type' : 'Cohort'}</th>}
          <th scope="col" className="numeric">Distinct studies</th>
          <th scope="col">Sources</th>
        </tr></thead>
        <tbody>{rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map((datum) => (
          <tr key={datum.id}>
            <th scope="row">{datum.title}</th>
            {(grouped || (graph && mode === 'node')) && <td>{datum.group}</td>}
            <td className="numeric">{count(datum.value)}</td>
            <td><button type="button" className="button source-button"
              aria-label={`View sources for ${datum.title}${datum.group ? ', ' + datum.group : ''}`}
              onClick={() => pick(datum)}><span>View</span><ArrowUpRight /></button></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
    {rows.length === 0 && <p className="muted">This result has no {graph ? (mode === 'node' ? 'nodes' : 'relationships') : 'rows'}.</p>}
    <Pager page={page} size={PAGE_SIZE} total={rows.length} onPage={setPage} unit="data" />
  </>
}
