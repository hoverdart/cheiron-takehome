import Ajv2020 from 'ajv/dist/2020'
import addFormats from 'ajv-formats'
import document from '../../../docs/openapi.json'
import type { components } from './schema'

type Schema = components['schemas']
export type QueryRequest = Schema['QueryRequest']
export type Filters = Schema['Filters']
export type QueryResponse = Schema['QueryResponse']
export type ApiError = Schema['ErrorBody']
export type Citation = Schema['Citation']
export type Visualization = QueryResponse['visualization']
export type Graph = Schema['NetworkGraph']
export type TableChart = Exclude<Visualization, Graph>

export type Result = {
  request: QueryRequest
  data: QueryResponse
  raw: string
  source: 'live' | 'recorded'
}

const contractId = 'https://trialscope.local/schema/v1'
const ajv = new Ajv2020({ strict: false, strictNumbers: true, inlineRefs: false })
addFormats(ajv)
ajv.addSchema({ $id: contractId, components: document.components })
const responseSchema = ajv.compile<QueryResponse>({
  $ref: contractId + '#/components/schemas/QueryResponse',
})
const errorSchema = ajv.compile<Schema['ErrorResponse']>({
  $ref: contractId + '#/components/schemas/ErrorResponse',
})
const requestSchema = ajv.compile<QueryRequest>({
  $ref: contractId + '#/components/schemas/QueryRequest',
})

export class QueryError extends Error {
  constructor(readonly detail: ApiError) {
    super(detail.message)
  }
}

export function validRequest(value: unknown): value is QueryRequest {
  return requestSchema(value)
}

export function parseResult(raw: string, request: QueryRequest, source: Result['source']): Result {
  const data: unknown = JSON.parse(raw)
  if (!responseSchema(data) || data.schema_version !== '1.0' || data.visualization.type == null) {
    throw new Error('The response does not match the v1 chart contract.')
  }
  return { request, data, raw, source }
}

export async function queryRegistry(request: QueryRequest, signal: AbortSignal): Promise<Result> {
  const response = await fetch('/api/v1/query', {
    method: 'POST', signal,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(request),
  })
  const raw = await response.text()
  if (response.ok) return parseResult(raw, request, 'live')
  let error: unknown
  try { error = JSON.parse(raw) } catch { /* An unavailable proxy may send HTML. */ }
  if (errorSchema(error)) throw new QueryError(error.error)
  throw new Error(`The live service is unavailable (HTTP ${response.status}).`)
}
