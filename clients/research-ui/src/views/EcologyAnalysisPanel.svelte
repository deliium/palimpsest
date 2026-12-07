<script lang="ts">
  import { ApiClientError } from '../api/client'
  import ResearchEvidenceContext from '../components/ResearchEvidenceContext.svelte'
  import {
    ECOLOGY_FAMILIES,
    getObserverResearchModes,
    type EcologyFamily,
    type ResearchModeEnvelope,
  } from '../api/environmentalResearch'

  interface Props {
    runId: string
    boundary: number
  }

  let { runId, boundary }: Props = $props()

  let family = $state<EcologyFamily>('ecology_changes')
  let envelope = $state<ResearchModeEnvelope | null>(null)
  let status = $state<'loading' | 'available' | 'unavailable' | 'error'>('loading')
  let reason = $state<string | null>(null)

  async function load(): Promise<void> {
    status = 'loading'
    reason = null
    envelope = null
    try {
      envelope = await getObserverResearchModes(runId, family, { boundary })
      status = envelope.availability === 'available' ? 'available' : 'unavailable'
      if (envelope.reason !== null) {
        reason = envelope.reason
      }
    } catch (error) {
      if (error instanceof ApiClientError) {
        reason = error.code
        status = 'error'
        return
      }
      reason = 'ecology_read_failed'
      status = 'error'
    }
  }

  $effect(() => {
    void runId
    void family
    void boundary
    void load()
  })
</script>

<section class="ecology-analysis">
  <header>
    <h1>Ecology analysis</h1>
    <p class="note">
      Objective stock, capacity, and shock windows. Temporal association is not
      a paired effect and disasters remain separate rows.
    </p>
  </header>
  <label>
    Family
    <select bind:value={family}>
      {#each ECOLOGY_FAMILIES as option (option)}
        <option value={option}>{option}</option>
      {/each}
    </select>
  </label>
  <ResearchEvidenceContext
    evidenceClass="objective"
    method="ecology-research-modes"
    unit="observations"
  />
  {#if status === 'loading'}
    <p>Loading ecology evidence…</p>
  {:else if status === 'unavailable'}
    <p class="unavailable">Ecology evidence is unavailable ({reason}).</p>
  {:else if status === 'error'}
    <p class="error">Ecology read failed ({reason}).</p>
  {:else if envelope !== null}
    <dl class="summary">
      <div><dt>Boundary</dt><dd>{envelope.boundary}</dd></div>
      <div><dt>Evidence</dt><dd>{envelope.evidence_class}</dd></div>
      <div><dt>Availability</dt><dd>{envelope.availability}</dd></div>
      {#if envelope.revision !== null}
        <div><dt>Revision</dt><dd>{envelope.revision.slice(0, 12)}…</dd></div>
      {/if}
    </dl>
    <table>
      <thead><tr><th scope="col">Row</th><th scope="col">Kind</th></tr></thead>
      <tbody>
        {#each envelope.rows as row (row.row_id)}
          <tr><td>{row.row_id}</td><td>{row.row_kind}</td></tr>
        {/each}
      </tbody>
    </table>
  {/if}
</section>
