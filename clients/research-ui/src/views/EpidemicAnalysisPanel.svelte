<script lang="ts">
  import { ApiClientError } from '../api/client'
  import {
    EPIDEMIC_FAMILIES,
    getObserverResearchModes,
    type EpidemicFamily,
    type ResearchModeEnvelope,
  } from '../api/environmentalResearch'
  import type { ResearchSelection } from '../research/selection'
  import ResearchEvidenceContext from '../components/ResearchEvidenceContext.svelte'

  interface Props {
    runId: string
    selection: ResearchSelection
  }

  let { runId, selection }: Props = $props()

  let family = $state<EpidemicFamily>('epidemic_infections')
  let envelope = $state<ResearchModeEnvelope | null>(null)
  let status = $state<'loading' | 'available' | 'unavailable' | 'error'>('loading')
  let reason = $state<string | null>(null)

  async function load(): Promise<void> {
    status = 'loading'
    reason = null
    envelope = null
    try {
      envelope = await getObserverResearchModes(runId, family, {
        boundary: selection.tick ?? 0,
      })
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
      reason = 'epidemic_read_failed'
      status = 'error'
    }
  }

  $effect(() => {
    void runId
    void family
    void selection.tick
    void load()
  })
</script>

<section class="epidemic-analysis">
  <header>
    <h1>Epidemic analysis</h1>
    <p class="note">
      Retained epidemic evidence only. Symptom cues remain owner-visible and
      aggregate rows never become a client-side case registry.
    </p>
  </header>
  <label>
    Family
    <select bind:value={family}>
      {#each EPIDEMIC_FAMILIES as option (option)}
        <option value={option}>{option}</option>
      {/each}
    </select>
  </label>
  <ResearchEvidenceContext
    evidenceClass="owner_scoped"
    method="epidemic-research-modes"
    unit="observations"
  />
  {#if status === 'loading'}
    <p>Loading epidemic evidence…</p>
  {:else if status === 'unavailable'}
    <p class="unavailable">Epidemic evidence is unavailable ({reason}).</p>
  {:else if status === 'error'}
    <p class="error">Epidemic read failed ({reason}).</p>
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
