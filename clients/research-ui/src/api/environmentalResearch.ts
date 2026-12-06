import { apiFetch } from './client'

export const EPIDEMIC_FAMILIES = [
  'epidemic_infections',
  'epidemic_symptoms',
  'epidemic_spread',
] as const

export const ECOLOGY_FAMILIES = ['ecology_changes', 'ecology_disasters'] as const

export type EpidemicFamily = (typeof EPIDEMIC_FAMILIES)[number]
export type EcologyFamily = (typeof ECOLOGY_FAMILIES)[number]

export type ResearchModeRow = {
  row_id: string
  row_kind: string
  [key: string]: unknown
}

export type ResearchModeEnvelope = {
  schema_version: string
  family: string
  run_id: string
  boundary: number
  window_start: number | null
  evidence_class: string
  availability: string
  reason: string | null
  revision: string | null
  publication_id: string | null
  rows: ResearchModeRow[]
  next_after_key: string | null
}

export function getObserverResearchModes(
  runId: string,
  family: EpidemicFamily | EcologyFamily,
  options: { boundary: number; windowStart?: number; limit?: number },
): Promise<ResearchModeEnvelope> {
  return apiFetch<ResearchModeEnvelope>(
    `/v1/simulations/${encodeURIComponent(runId)}/observer/research-modes`,
    {
      capability: family.startsWith('ecology_')
        ? 'objective_inspection'
        : 'subjective_debug',
      query: {
        family,
        boundary: options.boundary,
        window_start: options.windowStart,
        limit: options.limit ?? 25,
      },
    },
  )
}
