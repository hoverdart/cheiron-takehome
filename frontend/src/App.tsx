import { useEffect, useState } from 'react'
import { ArrowUpRight, ChartNoAxesCombined, CircleAlert, Clock3 } from 'lucide-react'
import { queryRegistry } from './api/client'
import type { QueryRequest } from './api/client'
import { examples, recordedResult } from './api/examples'
import { QueryForm, toRequest } from './components/QueryForm'
import type { Draft } from './components/QueryForm'
import { Results } from './components/Results'
import { useQuery } from './useQuery'

const initial = examples[0]!

export default function App() {
  const [draft, setDraft] = useState<Draft>({ query: initial.request.query, filters: {} })
  const { result, task, start, cancel } = useQuery()
  const pending = task.kind === 'pending'
  const current = toRequest(draft)
  const previous = Boolean(result && (task.kind !== 'idle' || (
    result.source === 'live'
      ? JSON.stringify(result.request) !== JSON.stringify(current)
      : result.request.query !== current.query
  )))

  useEffect(() => { void start('recorded', () => recordedResult(initial)) }, [start])

  function openRecorded(index: number) {
    const example = examples[index]
    if (example) void start('recorded', () => recordedResult(example))
  }

  function run(request: QueryRequest) {
    void start('live', (signal) => queryRegistry(request, signal))
  }

  const failureTitle = task.kind === 'failure'
    ? task.detail?.code === 'SCOPE_LIMIT' ? 'Narrow the research scope'
      : task.detail?.code === 'AMBIGUOUS_QUERY' ? 'Clarify the question'
      : task.detail?.code === 'UNSUPPORTED_QUERY' ? 'This analysis is unavailable'
      : task.source === 'recorded' ? 'Could not open the recorded example' : 'Could not complete the query'
    : ''

  return (
    <>
      <a className="skip-link" href="#main-content">Skip to the explorer</a>
      <header className="masthead">
        <div className="shell masthead-inner">
          <span className="wordmark"><span className="brand-icon"><ChartNoAxesCombined /></span>TrialScope</span>
          <a href="https://clinicaltrials.gov/" target="_blank" rel="noreferrer">ClinicalTrials.gov <ArrowUpRight /></a>
        </div>
      </header>
      <main className="shell" id="main-content">
        <section aria-labelledby="title">
          <div className="intro">
            <h1 id="title">Clinical trial explorer</h1>
            <p>Ask about registered studies and trace each result to its source records.</p>
          </div>
          <QueryForm draft={draft} setDraft={setDraft} pending={pending} run={run}
            openRecorded={openRecorded} cancel={cancel} />
        </section>
        <div className="query-feedback" role="status" aria-live="polite">
          {task.kind === 'pending' && <p className="task-note"><Clock3 />{
            task.source === 'live' ? 'Running the question and retrieving registry records…' : 'Opening a recorded result…'
          }</p>}
          {task.kind === 'canceled' && <p className="task-note">Query canceled. You can edit or run it again.</p>}
          {result && !previous && <span className="sr-only">{result.source === 'live' ? 'Live' : 'Recorded'} result ready. {result.data.visualization.title}.</span>}
        </div>
        {task.kind === 'failure' && <div className="failure" role="alert">
          <CircleAlert />
          <div><h2>{failureTitle}</h2><p>{task.message}</p>
            {task.detail?.clarification && <p>{task.detail.clarification}</p>}
            {task.detail && <details><summary>Request details</summary><code>{task.detail.code} · {task.detail.request_id}</code></details>}
          </div>
        </div>}
        {result && <Results key={result.data.meta.retrieval_finished_at + result.source} result={result} previous={previous} />}
      </main>
    </>
  )
}
