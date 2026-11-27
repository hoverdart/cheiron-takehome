import type { EChartsOption, LineSeriesOption, BarSeriesOption, GraphSeriesOption } from 'echarts'
import type { Graph, QueryResponse, TableChart, Visualization } from '../api/client'
import { count, label } from '../format'
import { countChannel, graphFields, orderedRows } from './data'
import type { Datum } from './data'

const colors = ['#2844b9', '#086d62', '#7d4384']
const graphColors = ['#2844b9', '#086d62']
const ink = '#19253d'
const secondary = '#516079'
const gridLine = '#e2e7ef'
const symbols = ['circle', 'diamond', 'triangle']

type ChartInput = { response: QueryResponse; compact: boolean; reduced: boolean; data: Datum[] }
type ChartAdapter = (input: ChartInput) => EChartsOption

function textTooltip(data: Datum[]) {
  const byId = new Map(data.map((datum) => [datum.id, datum]))
  return {
    trigger: 'item' as const, renderMode: 'richText' as const, confine: true,
    backgroundColor: '#fff', borderColor: '#b5bfcd', textStyle: { color: ink, fontSize: 12 },
    formatter: (params: unknown) => {
      const datum = byId.get(datumId(params) ?? '')
      return datum ? [datum.title, datum.group, `${count(datum.value)} distinct studies`].filter(Boolean).join('\n') : ''
    },
  }
}

export function datumId(event: unknown): string | null {
  if (typeof event !== 'object' || !event || !('data' in event)) return null
  const item = event.data
  return typeof item === 'object' && item && 'datumId' in item && typeof item.datumId === 'string'
    ? item.datumId : null
}

function tabular(input: ChartInput, mark: 'line' | 'bar'): EChartsOption {
  const { response, compact, reduced, data } = input
  const spec = response.visualization as TableChart
  const { x, series } = spec.encoding
  const y = countChannel(spec)
  const rows = orderedRows(response)
  const categories = new Map(rows.map((row) => [row.category_key, label(row[x.field])]))
  const keys = [...categories.keys()]
  const byCohort = new Map<string, Map<string, TableChart['data'][number]>>()
  for (const row of rows) {
    let group = byCohort.get(row.cohort_id)
    if (!group) {
      group = new Map()
      byCohort.set(row.cohort_id, group)
    }
    group.set(row.category_key, row)
  }
  const horizontal = usesHorizontalBars(response)
  const marks: Array<LineSeriesOption | BarSeriesOption> = response.meta.cohorts.map((cohort, i) => {
    const group = byCohort.get(cohort.id)
    const entries = keys.map((key) => {
      const row = group?.get(key)
      return row ? { datumId: row.datum_id, value: row[y.field] } : null
    })
    const first = group?.values().next().value
    const name = first && series ? first[series.field] : cohort.label
    const color = colors[i % colors.length]
    if (mark === 'line') {
      return {
        name, type: 'line', data: entries, symbol: symbols[i], symbolSize: 9,
        lineStyle: { width: 2.5, color, type: i === 1 ? 'dashed' : i === 2 ? 'dotted' : 'solid' },
        itemStyle: { color, borderColor: '#fff', borderWidth: 1.5 },
        areaStyle: byCohort.size === 1 ? { color, opacity: 0.07 } : undefined,
        emphasis: { scale: 1.4 },
      }
    }
    return {
      name, type: 'bar', data: entries, barMaxWidth: horizontal ? 22 : 36,
      itemStyle: { color, borderRadius: horizontal ? [0, 3, 3, 0] : [3, 3, 0, 0] },
    }
  })
  const category = {
    type: 'category' as const,
    data: keys,
    inverse: horizontal,
    boundaryGap: mark !== 'line' || keys.length === 1,
    axisTick: { show: false },
    axisLine: { lineStyle: { color: '#aebaca' } },
    axisLabel: {
      color: secondary, fontSize: compact ? 11 : 12, hideOverlap: true,
      width: horizontal ? (compact ? 86 : 150) : compact ? 40 : 112, overflow: 'truncate' as const,
      rotate: !horizontal && compact && x.type !== 'year' && keys.length > 4 ? 35 : 0,
      formatter: (value: string) => categories.get(value) ?? value,
    },
  }
  const quantitative = {
    type: 'value' as const, min: 0, minInterval: 1, splitNumber: 5,
    axisLabel: { color: secondary, fontSize: 11, formatter: (value: number) => count(value) },
    splitLine: { lineStyle: { color: gridLine, type: 'dashed' as const } },
  }
  return {
    animation: !reduced, animationDuration: 200,
    textStyle: { fontFamily: 'DM Sans Variable, sans-serif' },
    aria: { enabled: false }, // The adjacent HTML data table is the equivalent keyboard path.
    grid: horizontal
      ? { left: compact ? 100 : 168, right: 36, top: 12, bottom: 30 }
      : { left: compact ? 42 : 52, right: compact ? 20 : 30, top: 14, bottom: compact && mark === 'bar' ? 58 : 34 },
    xAxis: horizontal ? quantitative : category,
    yAxis: horizontal ? category : quantitative,
    series: marks,
    tooltip: textTooltip(data),
  }
}

function network({ response, compact, reduced, data }: ChartInput): EChartsOption {
  const spec = response.visualization as Graph
  const f = graphFields(spec)
  const options: GraphSeriesOption = {
    type: 'graph', layout: 'circular', circular: { rotateLabel: false }, roam: false,
    draggable: false, top: 34, right: compact ? 75 : 138, bottom: 38, left: compact ? 37 : 84,
    symbol: 'circle',
    label: {
      show: true, color: ink, position: 'right',
      width: compact ? 68 : 122, overflow: 'truncate', fontSize: 11,
    },
    labelLayout: { hideOverlap: true },
    emphasis: { focus: 'adjacency', label: { show: true }, lineStyle: { opacity: 1, width: 2 } },
    lineStyle: { color: '#8f9fc0', opacity: 0.5, curveness: 0.16 },
    data: spec.data.nodes.map((node) => ({
      id: node[f.node_id], datumId: node[f.node_id], name: node[f.node_label], value: node[f.node_weight],
      symbol: node[f.node_group] === 'lead_sponsor' ? 'roundRect' : 'circle',
      symbolSize: Math.min(35, 10 + Math.sqrt(node[f.node_weight]) * 3),
      itemStyle: {
        color: graphColors[node[f.node_group] === 'lead_sponsor' ? 0 : 1],
        borderColor: '#fff', borderWidth: 1.5,
      },
    })),
    links: spec.data.edges.map((edge) => ({
      datumId: edge.id, source: edge[f.edge_source], target: edge[f.edge_target], value: edge[f.edge_weight],
      lineStyle: { width: Math.min(6, 0.8 + Math.sqrt(edge[f.edge_weight]) * 0.55) },
    })),
  }
  return {
    animation: !reduced, animationDuration: 200, tooltip: textTooltip(data),
    series: options, textStyle: { fontFamily: 'DM Sans Variable, sans-serif' },
  }
}

export const chartAdapters: Record<Visualization['type'], ChartAdapter> = {
  time_series: (input) => tabular(input, 'line'),
  bar_chart: (input) => tabular(input, 'bar'),
  grouped_bar_chart: (input) => tabular(input, 'bar'),
  network_graph: network,
}

export function usesHorizontalBars(response: QueryResponse): boolean {
  const spec = response.visualization
  return (spec.type === 'bar_chart' || spec.type === 'grouped_bar_chart')
    && (response.meta.dimension === 'country' || new Set(spec.data.map((row) => row.category_key)).size > 9)
}

export function plotHeight(response: QueryResponse): number {
  if (response.visualization.type === 'network_graph') return 380
  const categories = new Set(response.visualization.data.map((row) => row.category_key))
  return usesHorizontalBars(response) ? Math.max(298, 45 + categories.size * (response.meta.cohorts.length > 1 ? 42 : 27)) : 298
}

export { colors, graphColors }
