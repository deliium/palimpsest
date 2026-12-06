<script lang="ts">
  interface Props {
    evidenceClass: 'objective' | 'owner_scoped' | 'analytical' | 'subjective'
    method: string
    unit: string
    window?: string | null
    revision?: string | null
    eligible?: number | null
    observed?: number | null
    excluded?: number | null
    coverageReason?: string | null
    anchorHref?: string | null
  }

  let {
    evidenceClass,
    method,
    unit,
    window = null,
    revision = null,
    eligible = null,
    observed = null,
    excluded = null,
    coverageReason = null,
    anchorHref = null,
  }: Props = $props()
</script>

<aside class="evidence-context" aria-label="Evidence context">
  <span class="chip">{evidenceClass}</span>
  <span>method {method}</span>
  <span>unit {unit}</span>
  {#if window !== null}<span>window {window}</span>{/if}
  {#if revision !== null}<span>revision {revision.slice(0, 12)}…</span>{/if}
  {#if eligible !== null || observed !== null || excluded !== null}
    <span>
      eligible {eligible ?? 'not reported'} / observed {observed ?? 'not reported'}
      / excluded {excluded ?? 'not reported'}
    </span>
  {/if}
  {#if coverageReason !== null}<span>coverage {coverageReason}</span>{/if}
  {#if anchorHref !== null}
    <a href={anchorHref}>anchor</a>
  {:else}
    <span class="unlinked">no proved anchor</span>
  {/if}
</aside>

<style>
  .evidence-context {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem 0.75rem;
    align-items: center;
    padding: 0.45rem 0.65rem;
    border: 1px solid rgba(46, 92, 110, 0.25);
    border-radius: 0.4rem;
    background: rgba(255, 255, 255, 0.55);
    font-size: 0.8rem;
  }
  .chip {
    text-transform: uppercase;
    letter-spacing: 0.04em;
    font-weight: 600;
    color: #2e5c6e;
  }
  .unlinked {
    color: #7a5a2a;
  }
</style>
