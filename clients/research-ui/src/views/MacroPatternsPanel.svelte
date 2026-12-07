<script lang="ts">
  import { ApiClientError } from '../api/client'
  import {
    getResearchReport,
    RESEARCH_REPORT_FAMILIES,
    type ResearchReportFamily,
    type ResearchReportView,
  } from '../api/researchReports'
  import ResearchEvidenceContext from '../components/ResearchEvidenceContext.svelte'

  interface Props {
    runId: string
    section?: string | null
  }

  let { runId, section = null }: Props = $props()

  type Status = 'loading' | 'available' | 'unavailable' | 'error'

  let family = $state<ResearchReportFamily>('resilience')
  let status = $state<Status>('loading')
  let reason = $state<string | null>(null)
  let view = $state<ResearchReportView | null>(null)

  async function load(): Promise<void> {
    status = 'loading'
    reason = null
    view = null
    try {
      const options: { limit: number; section?: string } = { limit: 50 }
      if (section !== null && section !== '') {
        options.section = section
      }
      view = await getResearchReport(runId, family, options)
      status = 'available'
    } catch (error) {
      if (error instanceof ApiClientError) {
        reason = error.code
        status = error.code === 'research_reports_disabled' ? 'unavailable' : 'error'
        return
      }
      reason = 'research_report_read_failed'
      status = 'error'
    }
  }

  $effect(() => {
    void runId
    void family
    void section
    void load()
  })
</script>

<section class="macro-patterns">
  <header>
    <h1>Macro patterns</h1>
    <p class="note">
      Detached report families. Native units, evidence class, coverage, and
      method version remain per family; no composite score is computed here.
    </p>
  </header>

  <label>
    Family
    <select bind:value={family}>
      {#each RESEARCH_REPORT_FAMILIES as option (option)}
        <option value={option}>{option}</option>
      {/each}
    </select>
  </label>

  <ResearchEvidenceContext
    evidenceClass="analytical"
    method="research-report-view"
    unit="sections"
  />

  {#if status === 'loading'}
    <p>Loading report view…</p>
  {:else if status === 'unavailable'}
    <p class="unavailable">Research reports are disabled ({reason}).</p>
  {:else if status === 'error'}
    <p class="error">Report read failed ({reason}).</p>
  {:else if view !== null}
    <dl class="summary">
      <div><dt>Family</dt><dd>{view.family}</dd></div>
      <div><dt>Boundary</dt><dd>{view.boundary}</dd></div>
      <div><dt>Window</dt><dd>{view.window_start}–{view.window_end}</dd></div>
      <div><dt>Report schema</dt><dd>{view.report_schema}</dd></div>
      <div><dt>Revision</dt><dd>{view.revision.slice(0, 12)}…</dd></div>
      {#if view.coverage_reason !== null}
        <div><dt>Coverage</dt><dd>{view.coverage_reason}</dd></div>
      {/if}
    </dl>

    {#each view.sections as reportSection (reportSection.section_id)}
      <article class="section">
        <header>
          <h2>{reportSection.section_id}</h2>
          <p class="note">
            {reportSection.evidence_class} · {reportSection.method_id}/{reportSection.method_version}
            · {reportSection.unit}
          </p>
          <p class="note">
            Eligible {reportSection.eligible ?? 'not reported'} · observed
            {reportSection.observed ?? 'not reported'} · excluded
            {reportSection.excluded ?? 'not reported'}
            {#if reportSection.coverage_reason !== null}
              · {reportSection.coverage_reason}
            {/if}
          </p>
        </header>
        <table>
          <thead>
            <tr><th scope="col">Row</th><th scope="col">Values</th><th scope="col">Window</th></tr>
          </thead>
          <tbody>
            {#each reportSection.rows as row (row.row_id)}
              <tr>
                <td>{row.label}</td>
                <td>
                  {#each row.values as pair (pair[0])}
                    <span>{pair[0]}={pair[1]}</span>
                  {/each}
                </td>
                <td>{row.window_start}–{row.window_end}</td>
              </tr>
            {/each}
          </tbody>
        </table>
        {#if reportSection.rows_truncated}
          <p class="note">Partial page; additional rows are retained but not shown.</p>
        {/if}
      </article>
    {/each}
  {/if}
</section>
