import { lazy, Suspense, useMemo, useState } from 'react'
import { ChartNoAxesColumnIncreasing, Download, History, Radio, Table2 } from 'lucide-react'
import type { Result } from '../api/client'
import { describeData, visualizationLabels } from '../charts/data'
import type { Datum } from '../charts/data'
import { utcDate } from '../format'
import { Coverage } from './Coverage'
import { DataView } from './DataView'
import { Evidence } from './Evidence'

const Chart = lazy(() => import('../charts/Chart'))

function download(result: Result) {
  const blob = new Blob([result.raw], { type: 'application/json' })
  const link = document.createElement('a')
  const url = URL.createObjectURL(blob)
  link.href = url
  link.download = `trialscope-${result.source}-${result.data.meta.data_timestamp.slice(0, 10).replace(/[^0-9-]/g, '')}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function Results({ result, previous }: { result: Result; previous: boolean }) {
  const { data: response } = result
  const spec = response.visualization
  const [view, setView] = useState<'chart' | 'data'>('chart')
  const [active, setActive] = useState<Datum | null>(null)
  const data = useMemo(() => describeData(response), [response])
  const empty = response.meta.no_data
  const plotNotes = response.meta.dimension === 'country' ? [response.meta.interpretation]
    : spec.type === 'time_series'
    ? (response.meta.warnings ?? []).filter((warning) => /recorded start dates|calendar year/i.test(warning))
    : []
  return (
    <section id="results" className="results" aria-labelledby="results-title">
      <div className="results-heading">
        <h2 id="results-title">{previous ? 'Previous result' : 'Results'}</h2>
        <div className="result-origin">
          {result.source === 'recorded' ? <History /> : <Radio />}
          <span>{result.source === 'recorded' ? 'Recorded example' : 'Live result'}</span>
          <span className="origin-divider" aria-hidden="true" />
          <time dateTime={response.meta.data_timestamp}>{utcDate(response.meta.data_timestamp)}</time>
        </div>
      </div>
      {previous && <p className="previous-query">For “{result.request.query}”</p>}
      <div className="result-grid">
        <article className="visualization" aria-labelledby="chart-title">
          <header className="figure-header">
            <div>
              <h3 id="chart-title">{spec.title}</h3>
              <p>{visualizationLabels[spec.type]}</p>
            </div>
            <div className="chart-actions">
              <div className="segmented" role="group" aria-label="Result view">
                <button type="button" className="button" aria-pressed={view === 'chart'} onClick={() => setView('chart')}>
                  <ChartNoAxesColumnIncreasing /> Chart
                </button>
                <button type="button" className="button" aria-pressed={view === 'data'} onClick={() => setView('data')}>
                  <Table2 /> Data
                </button>
              </div>
              <button type="button" className="button outline download" onClick={() => download(result)}>
                <Download /> JSON<span className="sr-only"> download</span>
              </button>
            </div>
          </header>
          {plotNotes.length > 0 && <ul className="chart-notes" aria-label="Chart interpretation">
            {plotNotes.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>}
          {view === 'data' ? <DataView response={response} data={data} pick={setActive} />
            : empty ? <div className="empty-chart"><h4>No studies contribute to this result</h4>
              <p>Review the resolved scope or try changing the terms or date range.</p></div>
            : <Suspense fallback={<div className="chart-placeholder" role="status">Loading chart…</div>}>
              <Chart response={response} data={data} onSelect={setActive} />
            </Suspense>}
        </article>
        <Coverage meta={response.meta} />
      </div>
      {active && <Evidence key={active.id} datum={active} dismiss={() => setActive(null)} />}
    </section>
  )
}
