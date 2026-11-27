import type { Citation, Graph, QueryResponse, TableChart, Visualization } from '../api/client'
import { label } from '../format'

// These are the defaults in the published v1 encoding when an optional channel is absent.
export function countChannel(spec: TableChart) {
  return spec.encoding.y ?? { field: 'trial_count', label: 'Distinct studies', type: 'quantitative' } as const
}

export function graphFields(spec: Graph): NonNullable<Graph['encoding']> {
  return spec.encoding ?? {
    node_id: 'id', node_label: 'label', node_group: 'entity_type', node_weight: 'weight',
    edge_source: 'source', edge_target: 'target', edge_weight: 'weight',
  }
}

export type Datum = {
  id: string
  title: string
  kind: 'row' | 'node' | 'edge'
  group?: string
  value: number
  citations: Citation[]
}

export function orderedRows(response: QueryResponse) {
  const spec = response.visualization
  if (spec.type === 'network_graph') return []
  const order = new Map(response.meta.category_order?.map((key, index) => [key, index]))
  return [...spec.data].sort((a, b) => (order.get(a.category_key) ?? Infinity)
    - (order.get(b.category_key) ?? Infinity))
}

export function describeData(response: QueryResponse): Datum[] {
  const spec = response.visualization
  if (spec.type !== 'network_graph') {
    const { x, series } = spec.encoding
    const y = countChannel(spec)
    return orderedRows(response).map((row) => ({
      id: row.datum_id, title: label(row[x.field]), kind: 'row', value: row[y.field],
      group: series ? row[series.field] : undefined, citations: row.citations,
    }))
  }
  const fields = graphFields(spec)
  const names = new Map(spec.data.nodes.map((node) => [node[fields.node_id], node[fields.node_label]]))
  const nodes = spec.data.nodes.map((node): Datum => ({
    id: node[fields.node_id], title: node[fields.node_label], kind: 'node',
    group: label(node[fields.node_group]), value: node[fields.node_weight], citations: node.citations,
  }))
  const edges = spec.data.edges.map((edge): Datum => ({
    id: edge.id, kind: 'edge', group: 'Relationship', value: edge[fields.edge_weight],
    title: `${names.get(edge[fields.edge_source]) ?? edge[fields.edge_source]} ↔ ${names.get(edge[fields.edge_target]) ?? edge[fields.edge_target]}`,
    citations: edge.citations,
  }))
  return [...nodes, ...edges]
}

export const visualizationLabels: Record<Visualization['type'], string> = {
  time_series: 'Time series', bar_chart: 'Bar chart', grouped_bar_chart: 'Grouped bars',
  network_graph: 'Network',
}
