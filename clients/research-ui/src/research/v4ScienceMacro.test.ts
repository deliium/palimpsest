import { afterEach, describe, expect, it, vi } from 'vitest'
import { emptyResearchSelection } from './selection'
import { flushSync, render } from '../test/mount'
import MacroPatternsPanel from '../views/MacroPatternsPanel.svelte'
import EpidemicAnalysisPanel from '../views/EpidemicAnalysisPanel.svelte'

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

afterEach(() => vi.unstubAllGlobals())

describe('V4 science and environment evidence context', () => {
  it('exposes all five detached report families with evidence metadata', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json({ code: 'research_reports_disabled' }, 503)),
    )
    const view = render(MacroPatternsPanel as never, { runId: 'run-1' })
    await settle()
    const text = view.target.textContent ?? ''
    expect(text).toContain('research-report-view')
    const options = Array.from(
      view.target.querySelectorAll('select option'),
    ).map((option) => option.textContent)
    expect(options).toEqual([
      'resilience',
      'collapse-recovery',
      'institution-networks',
      'ideology-like',
      'religion-like',
    ])
  })

  it('keeps epidemic evidence owner-scoped and explicit when unavailable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json({ code: 'observer_research_modes_disabled' }, 503)),
    )
    const view = render(EpidemicAnalysisPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    await settle()
    const text = view.target.textContent ?? ''
    expect(text).toContain('owner_scoped')
    expect(text).toContain('epidemic')
  })
})
