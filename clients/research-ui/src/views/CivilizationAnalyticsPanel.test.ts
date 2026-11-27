import { afterEach, describe, expect, it, vi } from 'vitest'
import { emptyResearchSelection } from '../research/selection'
import { flushSync, render } from '../test/mount'
import CivilizationAnalyticsPanel from './CivilizationAnalyticsPanel.svelte'

const DIGEST = 'a'.repeat(64)

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

async function settle(): Promise<void> {
  await Promise.resolve()
  await new Promise((resolve) => setTimeout(resolve, 0))
  await Promise.resolve()
  flushSync()
}

const summary = {
  snapshot_digest: DIGEST,
  run_id: 'run-1',
  study_id: 'study-1',
  policy_version: 'civilization-analytics-policy-v1',
  ticks_committed: 64,
  region_ids: ['A', 'B'],
  window_count: 2,
  candidate_count: 1,
  transition_count: 1,
  source_manifest: [
    {
      lane: 'institutions',
      source_kind: 'institutions-v1',
      source_version: 'civilization-analytics-policy-v1',
      covered_start: 0,
      covered_end: 64,
      status: 'complete',
      digest: 'b'.repeat(64),
      reason_code: null,
    },
  ],
}

const windows = {
  snapshot_digest: DIGEST,
  run_id: 'run-1',
  study_id: 'study-1',
  ticks_committed: 64,
  through_tick: null,
  limit: 25,
  offset: 0,
  items: [
    {
      window_index: 0,
      tick_start: 0,
      tick_end: 32,
      status: 'matched',
      coverage: [],
    },
  ],
  next_cursor: null,
}

const candidates = {
  snapshot_digest: DIGEST,
  run_id: 'run-1',
  study_id: 'study-1',
  as_of_tick: 64,
  selection_status: 'selected',
  window_index: 0,
  region_id: null,
  limit: 25,
  offset: 0,
  items: [
    {
      civilization_id: 'civ-' + 'c'.repeat(64),
      window_index: 0,
      window_start: 0,
      window_end: 32,
      annotation: 'first_observed',
      region_ids: ['A', 'B'],
      panels: [
        {
          region_id: 'A',
          occupant_count: 2,
          cohort_counts: [['founder', 2]],
          institution_count: 1,
          institution_owner_denominator: 2,
          exchange_counts: [['outbound:grain', 1]],
          exchange_receipt_denominator: 1,
          cultural_counts: [['technology', 1]],
          cultural_owner_denominator: 2,
        },
      ],
      proof_witness_ids: ['civ-wit:' + 'd'.repeat(64)],
    },
  ],
  next_cursor: null,
}

const transitions = {
  snapshot_digest: DIGEST,
  run_id: 'run-1',
  civilization_id: null,
  through_tick: null,
  limit: 25,
  offset: 0,
  items: [
    {
      transition_id: 'civ-tr:1',
      source_id: 'civ-' + 'c'.repeat(64),
      target_id: 'civ-' + 'e'.repeat(64),
      source_window_start: 0,
      target_window_start: 32,
      labels: ['continuation', 'expansion'],
      added_region_ids: ['C'],
      removed_region_ids: [],
      shared_owner_count: 4,
      previous_owner_count: 4,
      current_owner_count: 6,
      institution_witness_id: null,
      cultural_witness_id: null,
    },
  ],
  next_cursor: null,
}

const witness = {
  witness_id: 'civ-wit:' + 'd'.repeat(64),
  lane: 'institutions',
  carrier_kind: 'organization_concept',
  window_start: 0,
  window_end: 32,
  region_ids: ['A', 'B'],
}

function stubFetch(handler?: (url: string) => Response | null): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      const handled = handler?.(url)
      if (handled !== undefined && handled !== null) {
        return handled
      }
      if (url.includes('/witnesses/')) {
        return json(witness)
      }
      if (url.includes('/transitions')) {
        return json(transitions)
      }
      if (url.includes('/candidates')) {
        return json(candidates)
      }
      if (url.includes('/windows')) {
        return json(windows)
      }
      if (url.includes('/civilization-analytics')) {
        return json(summary)
      }
      return json({}, 404)
    }),
  )
}

function applyDigest(target: HTMLElement, digest = DIGEST): void {
  const input = target.querySelector('input[aria-label="Snapshot digest"]')
  if (!(input instanceof HTMLInputElement)) {
    throw new Error('digest input missing')
  }
  input.value = digest
  input.dispatchEvent(new Event('input', { bubbles: true }))
  const form = target.querySelector('form')
  form?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
  flushSync()
}

afterEach(() => vi.unstubAllGlobals())

describe('civilization-analytics panel', () => {
  it('requires an explicit digest before reading', async () => {
    stubFetch()
    const view = render(CivilizationAnalyticsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    await settle()
    expect(view.target.textContent ?? '').toContain('Paste a published digest')
  })

  it('renders a candidate timeline and regional denominators', async () => {
    stubFetch()
    const view = render(CivilizationAnalyticsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    applyDigest(view.target)
    await settle()

    const text = view.target.textContent ?? ''
    expect(text).toContain('Civilization analytics')
    expect(text).toContain('study-1')
    expect(text).toContain('A: occupants 2')
    expect(text).toContain('continuation, expansion')
    expect(text.toLowerCase()).toContain('analytical')
  })

  it('distinguishes disabled from an empty revision', async () => {
    stubFetch((url) =>
      url.endsWith('/civilization-analytics') || url.includes('?snapshot=')
        ? json({ code: 'civilization_analytics_disabled' }, 503)
        : null,
    )
    const view = render(CivilizationAnalyticsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    applyDigest(view.target)
    await settle()
    expect(view.target.textContent ?? '').toContain('disabled')

    stubFetch((url) =>
      url.includes('/candidates')
        ? json({ ...candidates, items: [], selection_status: 'before_first_window' })
        : null,
    )
    const emptyView = render(CivilizationAnalyticsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    applyDigest(emptyView.target)
    await settle()
    expect(emptyView.target.textContent ?? '').toContain('No qualifying candidate')
  })

  it('loads a witness only on explicit selection', async () => {
    stubFetch()
    const view = render(CivilizationAnalyticsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    applyDigest(view.target)
    await settle()
    const button = Array.from(view.target.querySelectorAll('button')).find((item) =>
      item.textContent?.includes('witness'),
    )
    button?.dispatchEvent(new Event('click', { bubbles: true }))
    await settle()
    expect(view.target.textContent ?? '').toContain('organization_concept')
  })
})

  it('ignores a stale response after the digest changes', async () => {
    const firstDigest = 'a'.repeat(64)
    const secondDigest = 'b'.repeat(64)
    const pending: { release: ((response: Response) => void) | null } = {
      release: null,
    }
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes(`snapshot=${firstDigest}`) && url.endsWith('/civilization-analytics?snapshot=' + firstDigest)) {
          return await new Promise<Response>((resolve) => {
            pending.release = resolve
          })
        }
        if (url.includes('/witnesses/')) {
          return json(witness)
        }
        if (url.includes('/transitions')) {
          return json(transitions)
        }
        if (url.includes('/candidates')) {
          return json(candidates)
        }
        if (url.includes('/windows')) {
          return json(windows)
        }
        if (url.includes('/civilization-analytics')) {
          return json({ ...summary, study_id: 'study-B', snapshot_digest: secondDigest })
        }
        return json({}, 404)
      }),
    )
    const view = render(CivilizationAnalyticsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    applyDigest(view.target, firstDigest)
    await Promise.resolve()
    applyDigest(view.target, secondDigest)
    await settle()
    expect(view.target.textContent ?? '').toContain('study-B')
    pending.release?.(json({ ...summary, study_id: 'study-A', snapshot_digest: firstDigest }))
    await settle()
    expect(view.target.textContent ?? '').toContain('study-B')
    expect(view.target.textContent ?? '').not.toContain('study-A')
  })
