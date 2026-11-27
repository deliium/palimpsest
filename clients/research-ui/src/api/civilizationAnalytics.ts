/** Read-only civilization-analytics client. */

import { apiFetch } from './client'

export type CivilizationAnalyticsCoverage = {
  lane: string
  status: string
  expected: number
  observed: number
  reason_code: string | null
}

export type CivilizationAnalyticsSource = {
  lane: string
  source_kind: string
  source_version: string
  covered_start: number
  covered_end: number
  status: string
  digest: string | null
  reason_code: string | null
}

export type CivilizationAnalyticsPanel = {
  region_id: string
  occupant_count: number
  cohort_counts: [string, number][]
  institution_count: number
  institution_owner_denominator: number
  exchange_counts: [string, number][]
  exchange_receipt_denominator: number
  cultural_counts: [string, number][]
  cultural_owner_denominator: number
}

export type CivilizationAnalyticsWindow = {
  window_index: number
  tick_start: number
  tick_end: number
  status: string
  coverage: CivilizationAnalyticsCoverage[]
}

export type CivilizationAnalyticsCandidate = {
  civilization_id: string
  window_index: number
  window_start: number
  window_end: number
  annotation: string | null
  region_ids: string[]
  panels: CivilizationAnalyticsPanel[]
  proof_witness_ids: string[]
}

export type CivilizationAnalyticsTransition = {
  transition_id: string
  source_id: string
  target_id: string
  source_window_start: number
  target_window_start: number
  labels: string[]
  added_region_ids: string[]
  removed_region_ids: string[]
  shared_owner_count: number
  previous_owner_count: number
  current_owner_count: number
  institution_witness_id: string | null
  cultural_witness_id: string | null
}

export type CivilizationAnalyticsWitness = {
  witness_id: string
  lane: string
  carrier_kind: string
  window_start: number
  window_end: number
  region_ids: string[]
}

export type CivilizationAnalyticsSummary = {
  snapshot_digest: string
  run_id: string
  study_id: string
  policy_version: string
  ticks_committed: number
  region_ids: string[]
  window_count: number
  candidate_count: number
  transition_count: number
  source_manifest: CivilizationAnalyticsSource[]
}

export type CivilizationAnalyticsPage<T> = {
  snapshot_digest: string
  run_id: string
  study_id?: string
  limit: number
  offset: number
  items: T[]
  next_cursor: string | null
}

export type CivilizationAnalyticsCandidatesPage = CivilizationAnalyticsPage<CivilizationAnalyticsCandidate> & {
  as_of_tick: number
  selection_status: string
  window_index: number | null
  region_id: string | null
}

const CAPABILITY = 'subjective_debug' as const

function base(runId: string): string {
  return `/v1/simulations/${encodeURIComponent(runId)}/civilization-analytics`
}

export function getCivilizationAnalyticsSummary(
  runId: string,
  snapshot: string,
): Promise<CivilizationAnalyticsSummary> {
  return apiFetch<CivilizationAnalyticsSummary>(base(runId), {
    capability: CAPABILITY,
    query: { snapshot },
  })
}

export function getCivilizationAnalyticsWindows(
  runId: string,
  snapshot: string,
  options: { throughTick?: number | null; limit?: number; cursor?: string | null } = {},
): Promise<CivilizationAnalyticsPage<CivilizationAnalyticsWindow> & { through_tick: number | null }> {
  return apiFetch(base(runId) + '/windows', {
    capability: CAPABILITY,
    query: {
      snapshot,
      through_tick: options.throughTick ?? undefined,
      limit: options.limit,
      cursor: options.cursor ?? undefined,
    },
  })
}

export function getCivilizationAnalyticsCandidates(
  runId: string,
  snapshot: string,
  options: {
    asOfTick?: number | null
    regionId?: string | null
    limit?: number
    cursor?: string | null
  } = {},
): Promise<CivilizationAnalyticsCandidatesPage> {
  return apiFetch(base(runId) + '/candidates', {
    capability: CAPABILITY,
    query: {
      snapshot,
      as_of_tick: options.asOfTick ?? undefined,
      region_id: options.regionId ?? undefined,
      limit: options.limit,
      cursor: options.cursor ?? undefined,
    },
  })
}

export function getCivilizationAnalyticsHistory(
  runId: string,
  snapshot: string,
  civilizationId: string,
  options: { throughTick?: number | null; limit?: number; cursor?: string | null } = {},
): Promise<CivilizationAnalyticsPage<CivilizationAnalyticsCandidate> & {
  civilization_id: string
}> {
  return apiFetch(
    base(runId) + `/candidates/${encodeURIComponent(civilizationId)}/history`,
    {
      capability: CAPABILITY,
      query: {
        snapshot,
        through_tick: options.throughTick ?? undefined,
        limit: options.limit,
        cursor: options.cursor ?? undefined,
      },
    },
  )
}

export function getCivilizationAnalyticsTransitions(
  runId: string,
  snapshot: string,
  options: {
    civilizationId?: string | null
    throughTick?: number | null
    limit?: number
    cursor?: string | null
  } = {},
): Promise<CivilizationAnalyticsPage<CivilizationAnalyticsTransition> & {
  civilization_id: string | null
}> {
  return apiFetch(base(runId) + '/transitions', {
    capability: CAPABILITY,
    query: {
      snapshot,
      civilization_id: options.civilizationId ?? undefined,
      through_tick: options.throughTick ?? undefined,
      limit: options.limit,
      cursor: options.cursor ?? undefined,
    },
  })
}

export function getCivilizationAnalyticsWitness(
  runId: string,
  snapshot: string,
  witnessId: string,
): Promise<CivilizationAnalyticsWitness> {
  return apiFetch(
    base(runId) + `/witnesses/${encodeURIComponent(witnessId)}`,
    { capability: CAPABILITY, query: { snapshot } },
  )
}
