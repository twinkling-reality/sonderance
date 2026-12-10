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
 * Ultra-quiet borderless lineage note when FRESH (zero pulsing status dots,
 * zero bordered box clutter), expanding calmly into a clear warning rule ONLY
 * when an upstream assertion, dataset, or run changes (STALE_DEPENDENCY).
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
        className="lineage-quiet-line is-fresh"
        data-testid="staleness-banner"
        role="status"
      >
        <div className="lineage-quiet-meta">
          <span className="lineage-status-label">
            Lineage DAG: {freshnessBanner.status}
          </span>
          <span className="lineage-hash mono">
            {shortenHash(lineageManifest.merkle_lineage_sha256, 10)}
          </span>
        </div>

        {canSimulateUpstreamRevision && (
          <button
            type="button"
            className="lineage-subtle-link"
            id="simulate-upstream-revision-btn"
            disabled={simulatingRevision}
            onClick={onSimulateUpstreamRevision}
          >
            {simulatingRevision ? 'Updating record…' : 'Simulate record update'}
          </button>
        )}
      </div>
    )
  }

  return (
    <div
      className="lineage-stale-notice"
      data-testid="staleness-banner"
      role="status"
    >
      <div className="lineage-stale-copy">
        <div className="lineage-stale-head">
          <span className="lineage-stale-tag">
            Lineage DAG: {freshnessBanner.status}
          </span>
          <span className="mono lineage-hash">
            {shortenHash(lineageManifest.merkle_lineage_sha256, 12)}
          </span>
        </div>

        <p className="lineage-stale-msg">
          <strong>Stale Upstream Dependency Warning:</strong>{' '}
          {freshnessBanner.banner_message ??
            'An upstream archival record or data frame changed after this page was compiled.'}
        </p>

        {staleArks.length > 0 && (
          <div className="lineage-stale-arks">
            <span>Changed records:</span>
            {staleArks.map((ark) => (
              <button
                key={ark}
                type="button"
                className="source-ref-link witness-span"
                data-testid="citation-badge"
                onClick={() => onInspectArk(ark)}
              >
                {shortenArk(ark)}
              </button>
            ))}
          </div>
        )}
      </div>

      <button
        type="button"
        className="btn-editorial-accent"
        id="recompile-fresh-plan-btn"
        onClick={onRecompileFresh}
      >
        Recompile Fresh Plan
      </button>
    </div>
  )
}
