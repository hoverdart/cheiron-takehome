import { readFileSync } from 'node:fs'
import { describe, expect, test } from 'vitest'
import { parseResult, validRequest } from '../src/api/client'
import { describeData } from '../src/charts/data'
import { chartAdapters } from '../src/charts/options'
import { label } from '../src/format'

const examples = [
  '01-start-years', '02-phases', '03-compare-phases', '04-recruiting-countries', '05-sponsor-drug-network',
]
const fixture = (name: string) =>
  readFileSync(new URL(`../../examples/${name}.response.json`, import.meta.url), 'utf8')

describe('OpenAPI and chart presentation', () => {
  test.each(examples)('validates and preserves the values in %s', (name) => {
    const raw = fixture(name)
    const result = parseResult(raw, { query: name }, 'recorded')
    expect(result.raw).toBe(raw)
    const spec = result.data.visualization
    const data = describeData(result.data)
    const options = chartAdapters[spec.type]({ response: result.data, compact: false, reduced: true, data })
    expect(options.animation).toBe(false)

    if (spec.type === 'network_graph') {
      expect(data.map((datum) => datum.value)).toEqual([
        ...spec.data.nodes.map((node) => node.weight),
        ...spec.data.edges.map((edge) => edge.weight),
      ])
      for (const edge of spec.data.edges) {
        expect(data.find((item) => item.id === edge.id)?.citations).toEqual(edge.citations)
      }
    } else {
      const widgets = new Map(data.map((datum) => [datum.id, datum]))
      for (const row of spec.data) {
        expect(widgets.get(row.datum_id)?.value).toBe(row.trial_count)
        expect(widgets.get(row.datum_id)?.title).toBe(label(row.category))
        expect(widgets.get(row.datum_id)?.citations).toBe(row.citations)
      }
      expect(data.length).toBe(spec.data.length)
    }
  })

  test('rejects an unsupported version, malformed visualization, and invalid filter', () => {
    const raw = fixture(examples[0]!)
    expect(() => parseResult(raw.replace('"1.0"', '"0.1"'), { query: 'test' }, 'live')).toThrow()
    expect(() => parseResult(raw.replace('"time_series"', '"unknown"'), { query: 'test' }, 'live')).toThrow()
    expect(validRequest({ query: 'count studies', filters: { start_year: 1870 } })).toBe(false)
    expect(validRequest({ query: 'count studies', filters: { start_year: 2025 } })).toBe(true)
    expect(label('constructor')).toBe('constructor')
  })
})
