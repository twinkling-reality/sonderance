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
      <div className="freshness-banner-main">
        <span
          className={`siterra-status-dot ${isStale ? 'is-stale' : 'is-fresh'}`}
          aria-hidden="true"
        />
        <span className="freshness-status-text">
          {isStale ? (
            <>
              <strong>Lineage DAG: {freshnessBanner.status}</strong>
              {' — Stale Upstream Dependency Warning: '}
              {freshnessBanner.banner_message ||
                'Upstream record revised since compilation.'}
            </>
          ) : (
            <>
              <span className="sr-only">
                Lineage DAG: {freshnessBanner.status}.{' '}
              </span>
              Verified against primary witnesses and Parquet commitments
            </>
          )}
        </span>
        <span className="freshness-digest mono">
          {shortenHash(lineageManifest.merkle_lineage_sha256, 10)}
        </span>

        {isStale && staleArks.length > 0 && (
          <div className="freshness-stale-arks">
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

      <div className="freshness-banner-actions">
        {!isStale && canSimulateUpstreamRevision && (
          <button
            type="button"
            className="freshness-quiet-action"
            id="simulate-upstream-revision-btn"
            disabled={simulatingRevision}
            onClick={onSimulateUpstreamRevision}
          >
            {simulatingRevision ? 'Propagating…' : 'Test staleness'}
          </button>
        )}
        {isStale && (
          <button
            type="button"
            className="btn btn-oxblood btn-compact"
            id="recompile-fresh-plan-btn"
            onClick={onRecompileFresh}
          >
            Recompile fresh plan
          </button>
        )}
      </div>
    </div>
  )
}
