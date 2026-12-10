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
      : lineageManifest.stale_upstream_triggers ?? []

  return (
    <div
      className={`freshness-banner ${isStale ? 'is-stale' : 'is-fresh'}`}
      data-testid="staleness-banner"
      role="status"
    >
      <div style={{ flex: 1, minWidth: '240px' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.5rem' }}>
          <span
            className={
              isStale
                ? 'epistemic-tag status-stale'
                : 'epistemic-tag status-fresh'
            }
          >
            Lineage DAG: {freshnessBanner.status}
          </span>
          <span className="mono" style={{ fontSize: '0.74rem' }}>
            merkle_lineage_sha256: {shortenHash(lineageManifest.merkle_lineage_sha256, 12)}
          </span>
        </div>

        {isStale ? (
          <div style={{ marginTop: '0.35rem' }}>
            <strong>Stale Upstream Dependency Warning:</strong>{' '}
            {freshnessBanner.banner_message ??
              'An upstream assertion, dataset, or analytical run was revised after plan compilation.'}
            {staleArks.length > 0 && (
              <div style={{ marginTop: '0.3rem', display: 'flex', flexWrap: 'wrap', gap: '0.3rem', alignItems: 'center' }}>
                <span style={{ fontSize: '0.77rem', fontWeight: 600 }}>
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
        ) : (
          <div style={{ marginTop: '0.25rem', fontSize: '0.8rem' }}>
            All cited assertions, CAS Parquet digests, and econometric runs match their verified
            compile-time SHA-256 commitments.
          </div>
        )}
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
        {!isStale && canSimulateUpstreamRevision && (
          <button
            type="button"
            className="btn btn-compact"
            id="simulate-upstream-revision-btn"
            disabled={simulatingRevision}
            onClick={onSimulateUpstreamRevision}
          >
            {simulatingRevision
              ? 'Propagating Revision…'
              : 'Audit: Simulate Upstream Revision'}
          </button>
        )}
        {isStale && (
          <button
            type="button"
            className="btn btn-oxblood btn-compact"
            id="recompile-fresh-plan-btn"
            onClick={onRecompileFresh}
          >
            Recompile Fresh Plan
          </button>
        )}
      </div>
    </div>
  )
}
