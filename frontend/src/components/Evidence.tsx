import { useEffect, useId, useRef, useState } from 'react'
import { ArrowUpRight, ChevronDown, X } from 'lucide-react'
import type { Citation } from '../api/client'
import type { Datum } from '../charts/data'
import { count } from '../format'
import { Pager } from './Pager'

const PAGE_SIZE = 15

function StudyRecord({ citation, first }: { citation: Citation; first: boolean }) {
  const expected = `https://clinicaltrials.gov/study/${citation.nct_id}`
  const link = /^NCT[0-9]{8}$/.test(citation.nct_id) && citation.url === expected
  return (
    <details className="study-record" open={first || undefined}>
      <summary><span>{citation.nct_id}</span><span className="muted">{citation.fields.length} fields</span><ChevronDown className="chevron" /></summary>
      {link && <a href={expected} target="_blank" rel="noreferrer">
        Open {citation.nct_id} on ClinicalTrials.gov <ArrowUpRight />
      </a>}
      <dl>{citation.fields.map((field) => (
        <div key={field.path}><dt>{field.path}</dt><dd><pre>{JSON.stringify(field.value, null, 2)}</pre></dd></div>
      ))}</dl>
    </details>
  )
}

export function Evidence({ datum, dismiss }: { datum: Datum; dismiss: () => void }) {
  const id = useId()
  const modal = useRef<HTMLDialogElement>(null)
  const close = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [page, setPage] = useState(0)

  useEffect(() => {
    const dialog = modal.current
    const previous = document.activeElement
    dialog?.showModal()
    close.current?.focus()
    return () => {
      dialog?.close()
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true })
    }
  }, [])

  return (
    <dialog className="evidence" ref={modal} aria-labelledby={id}
      onCancel={(event) => { event.preventDefault(); dismiss() }}
      onClick={(event) => { if (event.target === event.currentTarget) dismiss() }}>
      <div className="drawer">
        <header>
          <h2 id={id}>Source evidence</h2>
          <button ref={close} type="button" className="button icon" aria-label="Close evidence" onClick={dismiss}><X /></button>
        </header>
        <div className="evidence-heading">
          <h3>{datum.title}</h3>
          <p>{datum.group && <><span>{datum.group}</span><span aria-hidden="true"> · </span></>}
            {count(datum.value)} distinct {datum.value === 1 ? 'study' : 'studies'}
          </p>
        </div>
        <div className="study-list" ref={list}>
          {datum.citations.length === 0 ? <p>No studies contributed to this value.</p>
            : datum.citations.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map((citation, index) => (
              <StudyRecord key={citation.nct_id} citation={citation} first={index === 0} />
            ))}
        </div>
        <Pager page={page} size={PAGE_SIZE} total={datum.citations.length} unit="source"
          onPage={(next) => { setPage(next); list.current?.scrollTo({ top: 0 }) }} />
      </div>
    </dialog>
  )
}
