import { apiFetch } from './client'

export type ResearchAuditRow = {
  run_id: string
  workflow_kind: string
  experiment_id: string
  native_execution_id: string
  unit_id: string
  unit_state: string
  roster_status: string
  attempt_count: number
  outcome: string | null
  finality: string | null
  coverage: string
  start_digest: string
  latest_report_digest: string | null
}

export type ResearchAuditPage = {
  run_id: string
  rows: ResearchAuditRow[]
}

export type ResearchExperimentSummary = {
  experiment_id: string
  units: number
  workflow_kinds: string[]
  executions: number
  execution_rows: ResearchExperimentExecution[]
}

export type ResearchExperimentExecution = {
  workflow_kind: string
  native_execution_id: string
  units: number
}

export type ResearchExperimentRows = {
  workflow_kind: string
  experiment_id: string
  native_execution_id: string
  rows: ResearchAuditRow[]
}

export type ResearchExperimentCatalogue = {
  experiments: ResearchExperimentSummary[]
}

const CAPABILITY = 'subjective_debug' as const

export function getRunResearchAudit(
  runId: string,
  options: { digest?: string; limit?: number } = {},
): Promise<ResearchAuditPage> {
  return apiFetch<ResearchAuditPage>(
    `/v1/simulations/${encodeURIComponent(runId)}/research/audit`,
    {
      capability: CAPABILITY,
      query: { digest: options.digest, limit: options.limit ?? 50 },
    },
  )
}

export function getResearchExperiments(): Promise<ResearchExperimentCatalogue> {
  return apiFetch<ResearchExperimentCatalogue>('/v1/research/experiments', {
    capability: CAPABILITY,
  })
}

export function getResearchExperiment(
  workflowKind: string,
  experimentId: string,
  executionId: string,
  options: { reportDigest?: string } = {},
): Promise<ResearchExperimentRows> {
  return apiFetch<ResearchExperimentRows>(
    `/v1/research/experiments/${encodeURIComponent(workflowKind)}/${encodeURIComponent(experimentId)}/${encodeURIComponent(executionId)}`,
    {
      capability: CAPABILITY,
      query: { report_digest: options.reportDigest },
    },
  )
}
