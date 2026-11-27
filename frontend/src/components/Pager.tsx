import { ChevronLeft, ChevronRight } from 'lucide-react'
import { count } from '../format'

export function Pager({ page, size, total, onPage, unit }: {
  page: number; size: number; total: number; onPage: (page: number) => void; unit: string
}) {
  if (total <= size) return null
  return <nav className="pager" aria-label={`${unit} pages`}>
    <span role="status">{count(page * size + 1)}–{count(Math.min((page + 1) * size, total))} of {count(total)}</span>
    <div>
      <button type="button" className="button icon" aria-label={`Previous ${unit} page`}
        disabled={page === 0} onClick={() => onPage(page - 1)}><ChevronLeft /></button>
      <button type="button" className="button icon" aria-label={`Next ${unit} page`}
        disabled={(page + 1) * size >= total} onClick={() => onPage(page + 1)}><ChevronRight /></button>
    </div>
  </nav>
}
