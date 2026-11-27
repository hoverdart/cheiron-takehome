import { useEffect, useRef } from 'react'
import { init, use } from 'echarts/core'
import { BarChart, GraphChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { LabelLayout } from 'echarts/features'
import { SVGRenderer } from 'echarts/renderers'
import type { QueryResponse } from '../api/client'
import { label } from '../format'
import { chartAdapters, colors, datumId, graphColors, plotHeight, usesHorizontalBars } from './options'
import { countChannel, graphFields } from './data'
import type { Datum } from './data'

use([BarChart, GraphChart, LineChart, GridComponent, TooltipComponent, LabelLayout, SVGRenderer])

type Props = { response: QueryResponse; data: Datum[]; onSelect: (datum: Datum) => void }

export default function Chart({ response, data, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const spec = response.visualization
  const height = plotHeight(response)
  const horizontal = usesHorizontalBars(response)

  useEffect(() => {
    const element = container.current
    if (!element) return
    const chart = init(element, undefined, { renderer: 'svg' })
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    const byId = new Map(data.map((datum) => [datum.id, datum]))
    let compact: boolean | undefined
    function draw(force = false) {
      if (!element) return
      const next = element.clientWidth < 480
      chart.resize()
      if (force || compact !== next) {
        compact = next
        chart.setOption(chartAdapters[spec.type]({ response, compact, reduced: motion.matches, data }), true)
      }
    }
    chart.on('click', (params) => {
      const datum = byId.get(datumId(params) ?? '')
      if (datum) {
        element.focus({ preventScroll: true })
        onSelect(datum)
      }
    })
    draw(true)
    const observer = new ResizeObserver(() => draw())
    observer.observe(element)
    const updateMotion = () => draw(true)
    motion.addEventListener('change', updateMotion)
    return () => {
      observer.disconnect()
      motion.removeEventListener('change', updateMotion)
      chart.dispose()
    }
  }, [data, onSelect, response, spec.type])

  return (
    <figure className="chart">
      <div className="chart-key">
        <span>{spec.type === 'network_graph' ? 'Distinct studies per relationship' : (horizontal ? spec.encoding.x.label : countChannel(spec).label)}</span>
        {spec.type === 'network_graph'
          ? <div className="legend">{[...new Set(spec.data.nodes.map((node) => node[graphFields(spec).node_group]))]
            .sort((a, b) => a === b ? 0 : a === 'lead_sponsor' ? -1 : 1)
            .map((group) => <span key={group}><i data-shape={group === 'lead_sponsor' ? 'square' : 'circle'}
              style={{ background: graphColors[group === 'lead_sponsor' ? 0 : 1] }} />{label(group)}</span>)}</div>
          : spec.encoding.series && <div className="legend">{response.meta.cohorts.map((cohort, i) => (
            <span key={cohort.id}><i data-shape={spec.type === 'time_series' ? ['circle', 'diamond', 'triangle'][i] : 'square'}
              style={{ background: colors[i % colors.length] }} />
              {spec.data.find((row) => row.cohort_id === cohort.id)?.series ?? cohort.label}</span>
          ))}</div>}
      </div>
      <div className="plot-scroll" role={height > 440 ? 'region' : undefined}
        aria-label={height > 440 ? 'Scrollable chart' : undefined} tabIndex={height > 440 ? 0 : undefined}>
        <div className="plot" ref={container} style={{ height }} tabIndex={-1} role="img" aria-label={spec.title} />
      </div>
      {spec.type !== 'network_graph' && <div className="axis-caption">{horizontal ? countChannel(spec).label : spec.encoding.x.label}</div>}
      <figcaption>{spec.type === 'network_graph'
        ? 'Select a node or connection to see source studies. Use Data to browse entities and connections by name.'
        : 'Select a mark to see source studies. The Data view contains the same values.'}
      </figcaption>
    </figure>
  )
}
