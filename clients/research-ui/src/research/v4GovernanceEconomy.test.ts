import { afterEach, describe, expect, it, vi } from 'vitest'
import { emptyResearchSelection } from './selection'
import { flushSync, render } from '../test/mount'
import OrganizationsPanel from '../views/OrganizationsPanel.svelte'
import OrganizedConflictPanel from '../views/OrganizedConflictPanel.svelte'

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

describe('V4 governance and economy evidence context', () => {
  it('labels organization evidence as analytical with coverage', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json({ code: 'organization_disabled' }, 503)),
    )
    const view = render(OrganizationsPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    await settle()
    const text = view.target.textContent ?? ''
    expect(text).toContain('analytical')
    expect(text).toContain('organization-candidate-analysis')
    expect(text).toContain('no proved anchor')
  })

  it('labels organized-conflict evidence and keeps the timeline explicit', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json({ code: 'organized_conflict_disabled' }, 503)),
    )
    const view = render(OrganizedConflictPanel as never, {
      runId: 'run-1',
      selection: emptyResearchSelection(),
    })
    await settle()
    const text = view.target.textContent ?? ''
    expect(text).toContain('organized-conflict-analysis')
    expect(text).toContain('not configured')
  })
})
