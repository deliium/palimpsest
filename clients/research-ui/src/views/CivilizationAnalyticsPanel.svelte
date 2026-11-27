<script lang="ts">
  import { ApiClientError } from '../api/client'
  import {
    getCivilizationAnalyticsCandidates,
    getCivilizationAnalyticsSummary,
    getCivilizationAnalyticsTransitions,
    getCivilizationAnalyticsWitness,
    getCivilizationAnalyticsWindows,
    type CivilizationAnalyticsCandidate,
    type CivilizationAnalyticsSummary,
    type CivilizationAnalyticsTransition,
    type CivilizationAnalyticsWindow,
    type CivilizationAnalyticsWitness,
  } from '../api/civilizationAnalytics'
  import { ExplicitPager } from '../research/paging'
  import {
    ResearchScopeController,
    StaleResearchResponse,
  } from '../research/requests'
  import type { ResearchSelection } from '../research/selection'

  interface Props {
    runId: string
    selection: ResearchSelection
  }

  let { runId }: Props = $props()

  type Status =
    | 'idle'
    | 'loading'
    | 'available'
    | 'empty'
    | 'unavailable'
    | 'missing'
    | 'error'
    | 'stale'

  let digestDraft = $state('')
  let appliedDigest = $state('')
  let throughTick = $state<number | null>(null)
  let regionId = $state<string | null>(null)
  let status = $state<Status>('idle')
  let reason = $state<string | null>(null)
  let summary = $state<CivilizationAnalyticsSummary | null>(null)
  let windows = $state<CivilizationAnalyticsWindow[]>([])
  let candidates = $state<CivilizationAnalyticsCandidate[]>([])
  let transitions = $state<CivilizationAnalyticsTransition[]>([])
  let nextCursor = $state<string | null>(null)
  let witness = $state<CivilizationAnalyticsWitness | null>(null)
  let witnessError = $state<string | null>(null)

  const scope = new ResearchScopeController({
    runId: '',
    view: 'civilization-analytics',
    tick: null,
    evidenceClass: 'analytical',
    ownerId: null,
    publicationId: null,
    filters: {},
  })

  function validDigest(value: string): boolean {
    return /^[0-9a-f]{64}$/.test(value)
  }

  async function load(reset: boolean): Promise<void> {
    if (!validDigest(appliedDigest)) {
      status = 'idle'
      reason = null
      return
    }
    const token = scope.begin()
    status = 'loading'
    reason = null
    witness = null
    try {
      const nextSummary = await getCivilizationAnalyticsSummary(runId, appliedDigest)
      scope.accept(token, nextSummary)
      summary = nextSummary
      const [windowPage, candidatePage, transitionPage] = await Promise.all([
        getCivilizationAnalyticsWindows(runId, appliedDigest, {
          throughTick,
          limit: 25,
        }),
        getCivilizationAnalyticsCandidates(runId, appliedDigest, {
          asOfTick: throughTick,
          regionId,
          limit: 25,
        }),
        getCivilizationAnalyticsTransitions(runId, appliedDigest, {
          civilizationId: null,
          throughTick,
          limit: 25,
        }),
      ])
      scope.accept(token, windowPage)
      scope.accept(token, candidatePage)
      scope.accept(token, transitionPage)
      if (reset) {
        windows = [...windowPage.items]
        candidates = [...candidatePage.items]
        transitions = [...transitionPage.items]
      }
      nextCursor = transitionPage.next_cursor
      status =
        candidatePage.items.length === 0 &&
        candidatePage.selection_status !== 'selected'
          ? 'empty'
          : 'available'
    } catch (error) {
      if (error instanceof StaleResearchResponse) {
        // A newer selection owns the visible state; do not overwrite it.
        return
      }
      if (error instanceof ApiClientError) {
        reason = error.code
        if (error.code === 'civilization_analytics_disabled') {
          status = 'unavailable'
        } else if (error.code.includes('snapshot_missing')) {
          status = 'missing'
        } else if (error.code.includes('cursor')) {
          status = 'error'
        } else {
          status = 'error'
        }
        return
      }
      reason = 'civilization_analytics_read_failed'
      status = 'error'
    }
  }

  function applyDigest(): void {
    appliedDigest = digestDraft.trim()
    scope.setScope({
      runId,
      view: 'civilization-analytics',
      tick: throughTick,
      evidenceClass: 'analytical',
      ownerId: regionId,
      publicationId: appliedDigest || null,
      filters: { region: regionId },
    })
    void load(true)
  }

  async function loadMore(): Promise<void> {
    if (nextCursor === null) {
      return
    }
    const cursor = nextCursor
    const pager = new ExplicitPager<CivilizationAnalyticsTransition>(
      async (next) => {
        const page = await getCivilizationAnalyticsTransitions(runId, appliedDigest, {
          throughTick,
          limit: 25,
          cursor: next,
        })
        return { items: page.items, nextCursor: page.next_cursor }
      },
      { keyOf: (item) => item.transition_id },
    )
    pager.reset()
    const page = await pager.loadMore()
    transitions = [...transitions, ...page.items]
    nextCursor = page.nextCursor
  }

  async function selectWitness(witnessId: string): Promise<void> {
    witnessError = null
    try {
      witness = await getCivilizationAnalyticsWitness(
        runId,
        appliedDigest,
        witnessId,
      )
    } catch (error) {
      witness = null
      witnessError =
        error instanceof ApiClientError
          ? error.code
          : 'civilization_analytics_witness_failed'
    }
  }

  $effect(() => {
    void runId
    digestDraft = ''
    appliedDigest = ''
    summary = null
    windows = []
    candidates = []
    transitions = []
    witness = null
    status = 'idle'
    scope.setScope({
      runId,
      view: 'civilization-analytics',
      tick: null,
      evidenceClass: 'analytical',
      ownerId: null,
      publicationId: null,
      filters: {},
    })
  })
</script>

<section class="civilization-analytics">
  <header>
    <h1>Civilization analytics</h1>
    <p class="note">
      Analytical candidate systems derived from five detached histories. These
      are not countries, states, governments, or world identities. Nothing here
      feeds cognition, admission, or replay.
    </p>
  </header>

  <form
    class="controls"
    onsubmit={(event) => {
      event.preventDefault()
      applyDigest()
    }}
  >
    <label>
      Snapshot digest
      <input
        aria-label="Snapshot digest"
        bind:value={digestDraft}
        placeholder="64 lowercase hex characters"
        spellcheck="false"
      />
    </label>
    <label>
      Through tick
      <input
        aria-label="Through tick"
        type="number"
        min="0"
        max="512"
        bind:value={throughTick}
      />
    </label>
    <label>
      Region
      <input aria-label="Region" bind:value={regionId} placeholder="optional" />
    </label>
    <button type="submit">Load revision</button>
  </form>

  {#if status === 'idle'}
    <p class="empty">Paste a published digest to inspect one exact revision.</p>
  {:else if status === 'loading'}
    <p>Loading analytical revision…</p>
  {:else if status === 'unavailable'}
    <p class="unavailable">Civilization analytics is disabled ({reason}).</p>
  {:else if status === 'missing'}
    <p class="empty">No revision exists for this digest ({reason}).</p>
  {:else if status === 'empty'}
    <p class="empty">
      No qualifying candidate for this cutoff. This is not an inferred
      extinction or a zero-sized system.
    </p>
  {:else if status === 'stale'}
    <p class="empty">A newer selection replaced this request.</p>
  {:else if status === 'error'}
    <p class="error">Civilization-analytics read failed ({reason}).</p>
  {:else if summary !== null}
    <dl class="summary">
      <div><dt>Digest</dt><dd>{summary.snapshot_digest.slice(0, 12)}…</dd></div>
      <div><dt>Study</dt><dd>{summary.study_id}</dd></div>
      <div><dt>Policy</dt><dd>{summary.policy_version}</dd></div>
      <div><dt>Windows</dt><dd>{summary.window_count}</dd></div>
      <div><dt>Candidates</dt><dd>{summary.candidate_count}</dd></div>
      <div><dt>Transitions</dt><dd>{summary.transition_count}</dd></div>
      <div><dt>Regions</dt><dd>{summary.region_ids.join(', ')}</dd></div>
    </dl>

    <h2>Source coverage</h2>
    <ul class="sources">
      {#each summary.source_manifest as source (source.lane)}
        <li>
          <strong>{source.lane}</strong>: {source.status}
          {#if source.reason_code}<span class="reason">({source.reason_code})</span>{/if}
        </li>
      {/each}
    </ul>

    <h2>Windows</h2>
    <ul class="windows">
      {#each windows as window (window.window_index)}
        <li>
          [{window.tick_start}, {window.tick_end}) — {window.status}
        </li>
      {/each}
    </ul>

    <h2>Analytical candidates</h2>
    {#if candidates.length === 0}
      <p class="empty">Complete no-match for the selected window.</p>
    {:else}
      <ul class="candidates">
        {#each candidates as candidate (candidate.civilization_id)}
          <li>
            <strong>{candidate.civilization_id.slice(0, 16)}…</strong>
            <span class="muted">
              [{candidate.window_start}, {candidate.window_end}) ·
              {candidate.annotation ?? 'continuation'}
            </span>
            <ul class="regions">
              {#each candidate.panels as panel (panel.region_id)}
                <li>
                  {panel.region_id}: occupants {panel.occupant_count};
                  institutions {panel.institution_count}/{panel.institution_owner_denominator};
                  exchanges {panel.exchange_receipt_denominator};
                  culture {panel.cultural_owner_denominator}
                </li>
              {/each}
            </ul>
            <div class="witnesses">
              {#each candidate.proof_witness_ids as witnessId (witnessId)}
                <button type="button" onclick={() => selectWitness(witnessId)}>
                  witness {witnessId.slice(0, 12)}…
                </button>
              {/each}
            </div>
          </li>
        {/each}
      </ul>
    {/if}

    {#if witness !== null}
      <aside class="witness">
        <h3>Witness summary</h3>
        <p>{witness.lane} · {witness.carrier_kind}</p>
        <p>Window [{witness.window_start}, {witness.window_end})</p>
        <p>Regions: {witness.region_ids.join(', ')}</p>
      </aside>
    {:else if witnessError !== null}
      <p class="error">Witness lookup failed ({witnessError}).</p>
    {/if}

    <h2>Transitions</h2>
    <ul class="transitions">
      {#each transitions as transition (transition.transition_id)}
        <li>
          {transition.source_id.slice(0, 12)}… → {transition.target_id.slice(0, 12)}…
          <span class="labels">{transition.labels.join(', ')}</span>
          {#if transition.added_region_ids.length > 0}
            <span class="muted">+{transition.added_region_ids.join(', ')}</span>
          {/if}
          {#if transition.removed_region_ids.length > 0}
            <span class="muted">−{transition.removed_region_ids.join(', ')}</span>
          {/if}
        </li>
      {/each}
    </ul>
    {#if nextCursor !== null}
      <button type="button" onclick={() => void loadMore()}>Load more transitions</button>
    {/if}
  {/if}
</section>

<style>
  .civilization-analytics {
    display: grid;
    gap: 1rem;
  }
  .controls {
    display: flex;
    flex-wrap: wrap;
    gap: 0.75rem;
    align-items: end;
  }
  .controls label {
    display: grid;
    gap: 0.25rem;
    font-size: 0.85rem;
  }
  .summary {
    display: flex;
    flex-wrap: wrap;
    gap: 1rem;
  }
  .summary div {
    display: grid;
  }
  .summary dt {
    font-size: 0.75rem;
    text-transform: uppercase;
    opacity: 0.7;
  }
  .summary dd {
    margin: 0;
  }
  .muted,
  .reason {
    opacity: 0.7;
  }
  .empty {
    font-style: italic;
  }
  .error {
    color: #b00020;
  }
</style>
