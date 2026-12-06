<script lang="ts">
  import { ApiClientError } from '../api/client'
  import {
    getResearchExperiments,
    type ResearchExperimentSummary,
  } from '../api/researchAudit'
  import ResearchEvidenceContext from '../components/ResearchEvidenceContext.svelte'

  type Status = 'loading' | 'available' | 'empty' | 'unavailable' | 'error'

  let status = $state<Status>('loading')
  let reason = $state<string | null>(null)
  let experiments = $state<ResearchExperimentSummary[]>([])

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
            <td>{experiment.executions}</td>
            <td>{experiment.units}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  {/if}
</section>
