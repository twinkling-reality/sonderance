import type {
  FreshnessBanner,
  LineageFreshnessManifest,
} from '../../generated/contracts'
import { shortenArk, shortenHash } from '../../utils/formatting'

interface StalenessBannerProps {
  freshnessBanner: FreshnessBanner
  lineageManifest: LineageFreshnessManifest
  canSimulateUpstreamRevision: boolean
  simulatingRevision: boolean
  onSimulateUpstreamRevision: () => void
  onRecompileFresh: () => void
  onInspectArk: (arkId: string) => void
}

/**
 * Serene single-line lineage verification strip when FRESH (eliminating developer-console
 * noise above the fold) that expands cleanly into a prominent editorial warning ONLY when
 * an upstream assertion, dataset, or run changes (STALE_DEPENDENCY).
 */
export function StalenessBanner({
  freshnessBanner,
  lineageManifest,
  canSimulateUpstreamRevision,
  simulatingRevision,
  onSimulateUpstreamRevision,
  onRecompileFresh,
  onInspectArk,
}: StalenessBannerProps) {
  const isStale =
    freshnessBanner.status !== 'FRESH' || Boolean(freshnessBanner.warning_active)
  const staleArks =
    freshnessBanner.stale_upstream_arks &&
    freshnessBanner.stale_upstream_arks.length > 0
      ? freshnessBanner.stale_upstream_arks
      : (lineageManifest.stale_upstream_triggers ?? [])

  if (!isStale) {
    return (
      <div
        className="freshness-strip is-fresh"
        data-testid="staleness-banner"
        role="status"
      >
        <div className="freshness-strip-left">
          <span className="freshness-dot is-fresh" aria-hidden="true" />
          <span className="freshness-status-text">
            Lineage DAG: {freshnessBanner.status}
          </span>
          <span className="freshness-divider" aria-hidden="true">
            ·
          </span>
          <span className="freshness-quiet-note">
            Every citation &amp; Parquet slice matches its compile-time SHA-256 commitment
          </span>
          <span className="freshness-hash mono">
            {shortenHash(lineageManifest.merkle_lineage_sha256, 10)}
          </span>
        </div>

        {canSimulateUpstreamRevision && (
          <button
            type="button"
            className="freshness-audit-link"
            id="simulate-upstream-revision-btn"
            disabled={simulatingRevision}
            onClick={onSimulateUpstreamRevision}
          >
            {simulatingRevision
              ? 'Propagating revision…'
              : 'Test lineage staleness'}
          </button>
        )}
      </div>
    )
  }

  return (
    <div
      className="freshness-banner is-stale"
      data-testid="staleness-banner"
      role="status"
    >
      <div style={{ flex: 1, minWidth: '240px' }}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            gap: '0.5rem',
          }}
        >
          <span className="epistemic-tag status-stale">
            Lineage DAG: {freshnessBanner.status}
          </span>
          <span className="mono" style={{ fontSize: '0.74rem', color: 'var(--grey)' }}>
            merkle_lineage: {shortenHash(lineageManifest.merkle_lineage_sha256, 12)}
          </span>
        </div>

        <div style={{ marginTop: '0.4rem' }}>
          <strong>Stale Upstream Dependency Warning:</strong>{' '}
          {freshnessBanner.banner_message ??
            'An upstream assertion, dataset, or analytical run was revised after plan compilation.'}
          {staleArks.length > 0 && (
            <div
              style={{
                marginTop: '0.35rem',
                display: 'flex',
                flexWrap: 'wrap',
                gap: '0.3rem',
                alignItems: 'center',
              }}
            >
              <span style={{ fontSize: '0.77rem', fontWeight: 500 }}>
                Triggering Upstream ARKs:
              </span>
              {staleArks.map((ark) => (
                <button
                  key={ark}
                  type="button"
                  className="citation-badge witness-span"
                  data-testid="citation-badge"
                  onClick={() => onInspectArk(ark)}
                >
                  {shortenArk(ark)}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
        <button
          type="button"
          className="btn btn-oxblood btn-compact"
          id="recompile-fresh-plan-btn"
          onClick={onRecompileFresh}
        >
          Recompile Fresh Plan
        </button>
      </div>
    </div>
  )
}
