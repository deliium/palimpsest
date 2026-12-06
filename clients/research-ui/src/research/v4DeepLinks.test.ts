import { describe, expect, it } from 'vitest'
import { buildGodotObserverUrl, parseResearchUiQuery } from '../deeplink'

describe('V4 research navigation views', () => {
  it.each([
    'research-audit',
    'macro-patterns',
    'epidemics',
    'ecology',
    'economic-cascades',
    'research-audit',
  ])('accepts the run-scoped %s view', (view) => {
    const parsed = parseResearchUiQuery(`run_id=run-1&view=${view}`)
    expect(parsed.ok).toBe(true)
    if (parsed.ok) {
      expect(parsed.state.view).toBe(view)
    }
  })

  it('preserves an exact event target and sequence', () => {
    const url = buildGodotObserverUrl({
      runId: 'run-1',
      tick: 12,
      eventId: 'evt-1',
      sequence: 3,
      agentId: null,
      debugger: false,
    })
    expect(url).toContain('run_id=run-1')
    expect(url).toContain('tick=12')
    expect(url).toContain('event_id=evt-1')
    expect(url).toContain('sequence=3')
    expect(url).not.toContain('token')
  })

  it('keeps analytical views run-scoped without a fabricated event', () => {
    const parsed = parseResearchUiQuery(
      'run_id=run-1&view=macro-patterns&tick=12',
    )
    expect(parsed.ok).toBe(true)
    if (parsed.ok) {
      expect(parsed.state.eventId).toBeNull()
      expect(parsed.state.sequence).toBeNull()
    }
  })
})
