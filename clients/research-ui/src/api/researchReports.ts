import { apiFetch } from './client'

export const RESEARCH_REPORT_FAMILIES = [
  'resilience',
  'collapse-recovery',
  'institution-networks',
  'ideology-like',
  'religion-like',
] as const

export type ResearchReportFamily = (typeof RESEARCH_REPORT_FAMILIES)[number]

export type ResearchReportValue = [string, string]

export type ResearchReportRow = {
  row_id: string
  label: string
  values: ResearchReportValue[]
  window_start: number
  window_end: number
  coverage_reason: string | null
}

export type ResearchReportSection = {
  section_id: string
  evidence_class: string
  method_id: string
  method_version: string
  unit: string
  window_start: number
  window_end: number
  eligible: number | null
  observed: number | null
  excluded: number | null
  coverage_reason: string | null
  rows: ResearchReportRow[]
  rows_truncated?: boolean
}

export type ResearchReportView = {
  revision: string
  run_id: string
  family: ResearchReportFamily
  boundary: number
  report_schema: string
  report_digest: string
  audit_report_digest: string | null
  window_start: number
  window_end: number
  coverage_reason: string | null
  sections: ResearchReportSection[]
}

const CAPABILITY = 'subjective_debug' as const

export function getResearchReport(
  runId: string,
  family: ResearchReportFamily,
  options: { revision?: string; section?: string; limit?: number } = {},
): Promise<ResearchReportView> {
  return apiFetch<ResearchReportView>(
    `/v1/simulations/${encodeURIComponent(runId)}/research/reports/${encodeURIComponent(family)}`,
    {
      capability: CAPABILITY,
      query: {
        revision: options.revision,
        section: options.section,
        limit: options.limit ?? 50,
      },
    },
  )
}
