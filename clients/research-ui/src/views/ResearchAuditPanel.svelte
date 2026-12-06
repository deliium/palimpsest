<script lang="ts">
  import { ApiClientError } from '../api/client'
  import {
    getRunResearchAudit,
    type ResearchAuditRow,
  } from '../api/researchAudit'

  interface Props {
    runId: string
  }

  let { runId }: Props = $props()

  type Status = 'loading' | 'available' | 'empty' | 'unavailable' | 'error'

  let status = $state<Status>('loading')
  let reason = $state<string | null>(null)
  let rows = $state<ResearchAuditRow[]>([])

  async function load(): Promise<void> {
    status = 'loading'
    reason = null
    try {
      const page = await getRunResearchAudit(runId, { limit: 50 })
      rows = page.rows
      status = rows.length === 0 ? 'empty' : 'available'
    } catch (error) {
      if (error instanceof ApiClientError) {
        reason = error.code
        status = error.code === 'research_audit_disabled' ? 'unavailable' : 'error'
        return
      }
      reason = 'research_audit_read_failed'
      status = 'error'
    }
  }

  $effect(() => {
    void runId
    void load()
  })
</script>

<section class="research-audit">
  <header>
    <h1>Research audit</h1>
    <p class="note">
      Immutable provenance for trusted V4 launches. Integrity, endpoint
      verification, objective replay, and exact-reproduction eligibility are
      separate claims.
    </p>
  </header>

  {#if status === 'loading'}
    <p>Loading research audit…</p>
  {:else if status === 'unavailable'}
    <p class="unavailable">Research audit is disabled ({reason}).</p>
  {:else if status === 'empty'}
    <p class="empty">No audit records for this run.</p>
  {:else if status === 'error'}
    <p class="error">Research audit read failed ({reason}).</p>
  {:else}
    <table>
      <thead>
        <tr>
          <th scope="col">Workflow</th>
          <th scope="col">Experiment</th>
          <th scope="col">Execution</th>
          <th scope="col">Unit</th>
          <th scope="col">State</th>
          <th scope="col">Attempts</th>
          <th scope="col">Coverage</th>
        </tr>
      </thead>
      <tbody>
        {#each rows as row (row.start_digest)}
          <tr>
            <td>{row.workflow_kind}</td>
            <td>{row.experiment_id}</td>
            <td>{row.native_execution_id}</td>
            <td>{row.unit_id}</td>
            <td>{row.unit_state}</td>
            <td>{row.attempt_count}</td>
            <td>{row.coverage}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p class="note">
      Audit summaries expose no prompts, messages, recording keys, or raw
      configuration. Use the offline verify command for exact eligibility.
    </p>
  {/if}
</section>
