<script lang="ts">
  import { ApiClientError } from '../api/client'
  import {
    getResearchExperiment,
    getResearchExperiments,
    type ResearchAuditRow,
    type ResearchExperimentExecution,
    type ResearchExperimentSummary,
  } from '../api/researchAudit'
  import ResearchEvidenceContext from '../components/ResearchEvidenceContext.svelte'

  type Status = 'loading' | 'available' | 'empty' | 'unavailable' | 'error'

  let status = $state<Status>('loading')
  let reason = $state<string | null>(null)
  let experiments = $state<ResearchExperimentSummary[]>([])
  let selected = $state<ResearchExperimentExecution | null>(null)
  let selectedExperiment = $state<string | null>(null)
  let rows = $state<ResearchAuditRow[]>([])
  let detailStatus = $state<'idle' | 'loading' | 'available' | 'error'>('idle')
  let detailReason = $state<string | null>(null)

  async function load(): Promise<void> {
    status = 'loading'
    reason = null
    try {
      const catalogue = await getResearchExperiments()
      experiments = catalogue.experiments
      status = experiments.length === 0 ? 'empty' : 'available'
    } catch (error) {
      if (error instanceof ApiClientError) {
        reason = error.code
        status = error.code === 'research_audit_disabled' ? 'unavailable' : 'error'
        return
      }
      reason = 'research_experiments_read_failed'
      status = 'error'
    }
  }

  async function selectExecution(
    experiment: ResearchExperimentSummary,
    execution: ResearchExperimentExecution,
  ): Promise<void> {
    selected = execution
    selectedExperiment = experiment.experiment_id
    rows = []
    detailStatus = 'loading'
    detailReason = null
    try {
      const detail = await getResearchExperiment(
        execution.workflow_kind,
        experiment.experiment_id,
        execution.native_execution_id,
      )
      if (
        selected !== execution ||
        selectedExperiment !== experiment.experiment_id
      ) {
        return
      }
      rows = detail.rows
      detailStatus = 'available'
    } catch (error) {
      if (
        selected !== execution ||
        selectedExperiment !== experiment.experiment_id
      ) {
        return
      }
      detailReason =
        error instanceof ApiClientError ? error.code : 'research_experiment_read_failed'
      detailStatus = 'error'
    }
  }

  $effect(() => {
    void load()
  })
</script>

<section class="research-experiments">
  <header>
    <h1>Experiments</h1>
    <p class="note">
      Standalone statistical, causal, and grouped study summaries. These entries
      do not require a manager-backed simulation run.
    </p>
  </header>
  <ResearchEvidenceContext
    evidenceClass="analytical"
    method="research-audit-catalogue"
    unit="uncertainty"
    coverageReason="summary-only; native report remains authoritative"
  />
  {#if status === 'loading'}
    <p>Loading experiment catalogue…</p>
  {:else if status === 'unavailable'}
    <p class="unavailable">Research audit is disabled ({reason}).</p>
  {:else if status === 'empty'}
    <p class="empty">No published experiment audits.</p>
  {:else if status === 'error'}
    <p class="error">Experiment catalogue read failed ({reason}).</p>
  {:else}
    <table>
      <thead>
        <tr>
          <th scope="col">Experiment</th>
          <th scope="col">Workflows</th>
          <th scope="col">Executions</th>
          <th scope="col">Units</th>
        </tr>
      </thead>
      <tbody>
        {#each experiments as experiment (experiment.experiment_id)}
          <tr>
            <td>{experiment.experiment_id}</td>
            <td>{experiment.workflow_kinds.join(', ')}</td>
            <td>
              {#each experiment.execution_rows as execution (`${execution.workflow_kind}:${execution.native_execution_id}`)}
                <button
                  type="button"
                  onclick={() => void selectExecution(experiment, execution)}
                >
                  {execution.native_execution_id} · {execution.units} unit(s)
                </button>
              {/each}
            </td>
            <td>{experiment.units}</td>
          </tr>
        {/each}
      </tbody>
    </table>

    {#if selected !== null && selectedExperiment !== null}
      <h2>{selectedExperiment} · {selected.native_execution_id}</h2>
      <ResearchEvidenceContext
        evidenceClass="analytical"
        method={`${selected.workflow_kind}-audit`}
        unit="units"
        observed={selected.units}
        coverageReason="provenance only; native report remains authoritative"
      />
      {#if detailStatus === 'loading'}
        <p>Loading execution rows…</p>
      {:else if detailStatus === 'error'}
        <p class="error">Execution read failed ({detailReason}).</p>
      {:else if rows.length === 0}
        <p class="empty">No audit rows published for this execution.</p>
      {:else}
        <table>
          <thead>
            <tr>
              <th scope="col">Unit</th>
              <th scope="col">State</th>
              <th scope="col">Attempts</th>
              <th scope="col">Outcome</th>
              <th scope="col">Coverage</th>
              <th scope="col">Report</th>
            </tr>
          </thead>
          <tbody>
            {#each rows as row (row.start_digest)}
              <tr>
                <td>{row.unit_id}</td>
                <td>{row.unit_state}</td>
                <td>{row.attempt_count}</td>
                <td>{row.outcome ?? 'pending'}</td>
                <td>{row.coverage}</td>
                <td>
                  {row.latest_report_digest === null
                    ? 'not published'
                    : `${row.latest_report_digest.slice(0, 12)}…`}
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    {/if}
  {/if}
</section>
