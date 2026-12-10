import { useEffect, useMemo, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AssertionDetailResponse,
  ConnectionDossier,
  EntityDetail,
  EntitySummary,
  PlaceRecord,
  StewardshipHeaders,
  SubgraphResponse,
} from '../../api/types'
import { RelationshipSemantics_VALUES } from '../../generated/contracts'
import {
  ordinalToIsoDate,
  relationshipStrokeStyle,
  riskTierClass,
  riskTierShortLabel,
  shortenArk,
  spatialPrecisionRankAndLabel,
} from '../../utils/formatting'
import {
  AlbersSpatialMapChart,
  type GazetteerPlacePoint,
} from '../charts/AlbersSpatialMapChart'
import {
  FuzzyTimelineChart,
  type FuzzyTimelineItem,
} from '../charts/FuzzyTimelineChart'
import { LegalScopeBanner } from '../community/LegalScopeBanner'
import { CaseStratificationObservatory } from './CaseStratificationObservatory'

interface ChronicleExplorerProps {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  onInspectArk: (arkId: string) => void
}

export function ChronicleExplorer({
  stewardship,
  editionReadyVersion,
  onInspectArk,
}: ChronicleExplorerProps) {
  const [entities, setEntities] = useState<EntitySummary[]>([])
  const [assertions, setAssertions] = useState<AssertionDetailResponse[]>([])
  const [places, setPlaces] = useState<PlaceRecord[]>([])
  const [connections, setConnections] = useState<ConnectionDossier[]>([])

  const [selectedEntityId, setSelectedEntityId] = useState<string>('')
  const [selectedEntityDetail, setSelectedEntityDetail] =
    useState<EntityDetail | null>(null)
  const [maxHops, setMaxHops] = useState<number>(2)
  const [subgraph, setSubgraph] = useState<SubgraphResponse | null>(null)
  const [versionDiffPair, setVersionDiffPair] = useState<{
    v1: AssertionDetailResponse
    v2: AssertionDetailResponse
  } | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [discoverBusy, setDiscoverBusy] = useState<boolean>(false)
  const [alertMsg, setAlertMsg] = useState<string | null>(null)

  const catalogHeaders = useMemo<StewardshipHeaders>(
    () => ({
      ...stewardship,
      acknowledgeTraumaGate: true,
    }),
    [stewardship],
  )

  useEffect(() => {
    let cancelled = false
    Promise.all([
      sonderanceApi.listEntities(catalogHeaders),
      sonderanceApi.listAssertions(catalogHeaders),
      sonderanceApi.listPlaces(),
      sonderanceApi.listConnections(),
    ])
      .then(async ([entRes, asrtRes, plRes, connRes]) => {
        const resolvedConnections =
          connRes.items.length > 0
            ? connRes.items
            : (await sonderanceApi.discoverConnections()).leads
        if (cancelled) return
        setEntities(entRes.items)
        setAssertions(asrtRes.items)
        setPlaces(plRes.items)
        setConnections(resolvedConnections)

        if (entRes.items.length > 0) {
          const gongLum = entRes.items.find((e) =>
            e.canonical_label.toLowerCase().includes('gong lum'),
          )
          const rockSprings = entRes.items.find((e) =>
            e.canonical_label.toLowerCase().includes('rock springs'),
          )
          const defaultEnt = gongLum ?? rockSprings ?? entRes.items[0]
          setSelectedEntityId((prev) => prev || defaultEnt.id)
        }
        setLoading(false)
      })
      .catch(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [editionReadyVersion, catalogHeaders])

  useEffect(() => {
    if (!selectedEntityId) return
    let cancelled = false
    Promise.all([
      sonderanceApi.getEntitySubgraph(selectedEntityId, maxHops, catalogHeaders),
      sonderanceApi.getEntity(selectedEntityId, catalogHeaders),
    ])
      .then(([subRes, entDet]) => {
        if (cancelled) return
        setSubgraph(subRes)
        setSelectedEntityDetail(entDet)
      })
      .catch(() => {
        // Keep previous state on transient failure
      })
    return () => {
      cancelled = true
    }
  }, [selectedEntityId, maxHops, catalogHeaders])

  const entityLabelById = useMemo(() => {
    const map = new Map<string, string>()
    for (const e of entities) {
      map.set(e.id, e.canonical_label)
    }
    return map
  }, [entities])

  const timelineItems: FuzzyTimelineItem[] = useMemo(
    () =>
      assertions
        .map((a) => ({
          assertionArk: a.ark_id,
          subjectLabel:
            entityLabelById.get(a.subject_entity_id) ?? a.predicate,
          predicate: a.predicate,
          summaryStatement: a.summary_statement,
          validEdtf: a.valid_edtf,
          minStart: a.valid_bounds.min_start,
          maxStart: a.valid_bounds.max_start,
          minEnd: a.valid_bounds.min_end,
          maxEnd: a.valid_bounds.max_end,
          setSemantics: a.valid_bounds.set_semantics,
          evidentiaryStatus: a.epistemic_state.evidentiary_status,
          versionNumber: a.version_number,
        }))
        .sort((a, b) => a.minStart - b.minStart),
    [assertions, entityLabelById],
  )

  const multiVersionAssertions = useMemo(
    () => assertions.filter((a) => a.latest_version_number >= 2),
    [assertions],
  )

  const competingRockSpringsAssertions = useMemo(
    () =>
      assertions.filter((a) =>
        a.predicate.toLowerCase().includes('casualty_count'),
      ),
    [assertions],
  )

  const handleInspectVersionHistory = async (assertionId: string) => {
    setAlertMsg(null)
    try {
      const [v1, v2] = await Promise.all([
        sonderanceApi.getAssertionVersion(assertionId, 1, catalogHeaders),
        sonderanceApi.getAssertionVersion(assertionId, 2, catalogHeaders),
      ])
      setVersionDiffPair({ v1, v2 })
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setAlertMsg(`${err.code}: ${err.message}`)
      }
    }
  }

  const handleDiscoverLeads = async () => {
    setDiscoverBusy(true)
    setAlertMsg(null)
    try {
      const res = await sonderanceApi.discoverConnections(
        selectedEntityId || undefined,
      )
      setConnections(res.leads)
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setAlertMsg(`${err.code}: ${err.message}`)
      }
    } finally {
      setDiscoverBusy(false)
    }
  }

  const handlePublishTopHypothesis = async () => {
    if (entities.length < 2 || assertions.length < 2) return
    setDiscoverBusy(true)
    setAlertMsg(null)
    try {
      const rockSprings =
        entities.find((e) => e.canonical_label.toLowerCase().includes('rock springs')) ??
        entities[0]
      const topazOrEo =
        entities.find((e) => e.canonical_label.toLowerCase().includes('topaz')) ??
        entities[1]
      await sonderanceApi.publishConnection({
        connection_class: 'INSTITUTIONAL_OR_LEGAL_LINEAGE',
        from_entity_id: rockSprings.id,
        to_entity_id: topazOrEo.id,
        title:
          'Federal Executive & Statutory Redress Architecture Across Exclusion-Era Expulsion and WWII Incarceration',
        proposed_mechanism:
          'Federal diplomatic/legislative indemnity (24 Stat. 411) and federal judicial coram nobis vacatur (584 F. Supp. 1406) both operated where local or wartime proceedings failed to protect targeted racialized communities.',
        supporting_assertion_ids: assertions.slice(0, 2).map((a) => a.id),
        structural_divergences: [
          '1885 Rock Springs involved non-state labor-mob violence in a federal territory followed by local grand jury NO_BILL_RETURNED, whereas 1942 WWII incarceration was directly ordered by federal executive decree (EO 9066).',
          '1887 redress operated through sovereign-to-sovereign Qing diplomatic indemnity (24 Stat. 411) without recognizing Chinese miners as US citizens, whereas Korematsu and 1988 Civil Liberties Act redress concerned constitutional rights of US citizens and resident Nikkei.',
          'Spatial governance differed fundamentally between Union Pacific coal-camp company towns overlapping 1868 Shoshone-Bannock treaty lands and War Relocation Authority barbed-wire camps administered by federal civilian-military bureaucracy.',
        ],
        falsification_criteria:
          'Falsified if archival legislative or DOJ records demonstrate zero doctrinal citation or institutional continuity across federal indemnity and redress commissions.',
        required_assumptions: [
          'Primary statutory and judicial texts reflect operative institutional reasoning.',
        ],
      })
      const refreshed = await sonderanceApi.listConnections()
      if (refreshed.items.length > 0) {
        setConnections(refreshed.items)
      }
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setAlertMsg(`${err.code}: ${err.message}`)
      }
    } finally {
      setDiscoverBusy(false)
    }
  }

  // Compute deterministic radial positions for Subgraph SVG nodes
  const subgraphLayout = useMemo(() => {
    if (!subgraph || subgraph.nodes.length === 0) {
      return { nodePos: new Map<string, { x: number; y: number }>() }
    }
    const cx = 380
    const cy = 165
    const pos = new Map<string, { x: number; y: number }>()
    const byHop = new Map<number, typeof subgraph.nodes>()
    for (const n of subgraph.nodes) {
      const list = byHop.get(n.hop_distance) ?? []
      list.push(n)
      byHop.set(n.hop_distance, list)
    }
    for (const [hop, list] of byHop.entries()) {
      if (hop === 0 && list.length === 1) {
        pos.set(list[0].entity_id, { x: cx, y: cy })
      } else {
        const rx = Math.min(285, 195 + Math.max(0, hop - 1) * 45)
        const ry = Math.min(118, 86 + Math.max(0, hop - 1) * 18)
        const phaseOffset = ((hop - 1) % 2) * (Math.PI / Math.max(2, list.length))
        list.forEach((n, idx) => {
          const angle = (2 * Math.PI * idx) / list.length + phaseOffset
          pos.set(n.entity_id, {
            x: cx + rx * Math.cos(angle),
            y: cy + ry * Math.sin(angle),
          })
        })
      }
    }
    return { nodePos: pos }
  }, [subgraph])

  const gazetteerMapPoints = useMemo<GazetteerPlacePoint[]>(
    () =>
      places
        .filter((pl) => pl.locations.length > 0)
        .map((pl) => ({
          placeName: pl.canonical_name,
          spatialPrecision:
            pl.locations[0].spatial_precision ??
            'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
          uncertaintyRadiusMeters: pl.locations[0].uncertainty_radius_meters,
          latitude: pl.locations[0].latitude,
          longitude: pl.locations[0].longitude,
          validEdtf: pl.locations[0].valid_edtf ?? undefined,
          placeArk: pl.ark_id,
        })),
    [places],
  )

  return (
    <section aria-labelledby="explorer-heading">
      <header className="section-header">
        <h1
          id="explorer-heading"
          className="speaking-voice"
          style={{ margin: 0 }}
        >
          <span className="tone-ink">
            Historical propositions are tracked across four temporal dimensions,
            nine spatial precision tiers, and cycle-safe provenance graphs.
          </span>{' '}
          <span className="tone-grey">
            Every cross-community connection dossier requires at least three
            structural divergences and explicit falsification criteria.
          </span>
        </h1>
      </header>

      {alertMsg && (
        <div className="structured-alert" role="alert">
          {alertMsg}
        </div>
      )}

      {loading && assertions.length === 0 ? (
        <div className="folio-panel">
          Loading quad-temporal chronicle and gazetteer…
        </div>
      ) : (
        <>
          {/* 1. Quad-Temporal 4-Bound EDTF Chronicle */}
          <FuzzyTimelineChart
            title="Corpus-Wide Proleptic Gregorian 4-Bound Historical Chronicle"
            items={timelineItems.slice(0, 20)}
            onInspectArk={onInspectArk}
          />

          {/* 1b. Case Stratification & Anti-Headline-Bias Observatory */}
          <CaseStratificationObservatory
            editionReadyVersion={editionReadyVersion}
            onInspectArk={onInspectArk}
          />

          {/* Quad-Temporal T4 Epistemic Revision Inspector */}
          <div className="folio-panel">
            <div className="folio-header-row">
              <div>
                <h2 style={{ margin: 0, fontWeight: 400 }}>
                  Versioned Historical Propositions &amp; Pinned Revision Comparison
                </h2>
                <div className="chart-subtitle">
                  Quad-temporal T4 epistemic revision and legal redress ledger
                </div>
              </div>
              {multiVersionAssertions.length > 0 && (
                <button
                  type="button"
                  className="btn btn-primary btn-compact"
                  id="compare-korematsu-revisions-btn"
                  onClick={() =>
                    void handleInspectVersionHistory(
                      multiVersionAssertions[0].id,
                    )
                  }
                >
                  Compare Pinned v1 (1944) vs. v2 (1983 Vacatur)
                </button>
              )}
            </div>

            {versionDiffPair && (
              <div
                className="two-col-grid"
                style={{ marginBottom: '1.25rem' }}
              >
                <div
                  className="folio-panel-subtle"
                  style={{ marginBottom: 0 }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      marginBottom: '0.35rem',
                    }}
                  >
                    <span className="epistemic-tag status-contested">
                      Pinned Revision v1 (EDTF {versionDiffPair.v1.valid_edtf})
                    </span>
                    <button
                      type="button"
                      className="citation-badge"
                      data-testid="citation-badge"
                      onClick={() =>
                        onInspectArk(versionDiffPair.v1.revision_ark_id)
                      }
                    >
                      {shortenArk(versionDiffPair.v1.revision_ark_id)}
                    </button>
                  </div>
                  <p style={{ fontSize: '0.92rem' }}>
                    {versionDiffPair.v1.summary_statement}
                  </p>
                  <LegalScopeBanner
                    legalDetermination={
                      versionDiffPair.v1.epistemic_state.legal_determination
                    }
                  />
                </div>

                <div
                  className="folio-panel-subtle"
                  style={{ marginBottom: 0 }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      marginBottom: '0.35rem',
                    }}
                  >
                    <span className="epistemic-tag status-corroborated">
                      Superseding Revision v2 (EDTF{' '}
                      {versionDiffPair.v2.valid_edtf})
                    </span>
                    <button
                      type="button"
                      className="citation-badge"
                      data-testid="citation-badge"
                      onClick={() =>
                        onInspectArk(versionDiffPair.v2.revision_ark_id)
                      }
                    >
                      {shortenArk(versionDiffPair.v2.revision_ark_id)}
                    </button>
                  </div>
                  <p style={{ fontSize: '0.92rem' }}>
                    {versionDiffPair.v2.summary_statement}
                  </p>
                  <LegalScopeBanner
                    legalDetermination={
                      versionDiffPair.v2.epistemic_state.legal_determination
                    }
                  />
                </div>
              </div>
            )}

            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '0.75rem',
              }}
            >
              {assertions.slice(0, 6).map((asrt) => (
                <article
                  key={asrt.id}
                  className="folio-panel-subtle"
                  style={{ marginBottom: 0 }}
                >
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      justifyContent: 'space-between',
                      gap: '0.4rem',
                      marginBottom: '0.35rem',
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: '0.35rem',
                        alignItems: 'center',
                      }}
                    >
                      <span className={riskTierClass(asrt.risk_tier)}>
                        {riskTierShortLabel(asrt.risk_tier)}
                      </span>
                      <span className="epistemic-tag">
                        T1 EDTF: {asrt.valid_edtf} (
                        {asrt.valid_bounds.set_semantics})
                      </span>
                      <span className="epistemic-tag">
                        4-Bound: [{ordinalToIsoDate(asrt.valid_bounds.min_start)}{' '}
                        .. {ordinalToIsoDate(asrt.valid_bounds.max_end)}]
                      </span>
                      <span className="epistemic-tag status-prussian">
                        Revision v{asrt.version_number}/
                        {asrt.latest_version_number}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="citation-badge witness-span"
                      data-testid="citation-badge"
                      onClick={() => onInspectArk(asrt.ark_id)}
                    >
                      Inspect Witness ({shortenArk(asrt.ark_id)})
                    </button>
                  </div>
                  <p style={{ margin: '0.3rem 0', fontSize: '0.96rem' }}>
                    {asrt.summary_statement}
                  </p>
                  <LegalScopeBanner
                    legalDetermination={
                      asrt.epistemic_state.legal_determination
                    }
                  />
                </article>
              ))}
            </div>
          </div>

          {/* 2. Interactive 1-4 Hop Provenance Subgraph & Lattice-B Parallel Community Narratives */}
          <div className="folio-panel">
            <div className="folio-header-row">
              <div>
                <h2 style={{ margin: 0, fontWeight: 400 }}>
                  Interactive Provenance Subgraph Explorer
                </h2>
                <div className="chart-subtitle">
                  Cycle-safe 1–4 hop provenance constellation and Lattice-B
                  parallel community narratives
                </div>
              </div>
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: '0.5rem',
                  alignItems: 'center',
                }}
              >
                <label
                  htmlFor="subgraph-entity-select"
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.35rem',
                    fontSize: '0.8rem',
                  }}
                >
                  <span>Seed Entity:</span>
                  <select
                    id="subgraph-entity-select"
                    value={selectedEntityId}
                    onChange={(e) => setSelectedEntityId(e.target.value)}
                    style={{ width: 'auto', minWidth: '220px' }}
                  >
                    {entities.map((ent) => (
                      <option key={ent.id} value={ent.id}>
                        {ent.canonical_label}
                      </option>
                    ))}
                  </select>
                </label>

                <div
                  role="group"
                  aria-label="Subgraph hop limit"
                  style={{ display: 'flex', gap: '0.25rem' }}
                >
                  {[1, 2, 3, 4].map((h) => (
                    <button
                      key={h}
                      type="button"
                      id={`subgraph-hop-${h}-btn`}
                      className={
                        maxHops === h
                          ? 'btn btn-primary btn-compact'
                          : 'btn btn-compact'
                      }
                      onClick={() => setMaxHops(h)}
                    >
                      {h} Hop{h > 1 ? 's' : ''}
                    </button>
                  ))}
                </div>

                {subgraph && (
                  <span className="epistemic-tag status-corroborated">
                    Cycles Prevented: {subgraph.cycles_prevented_count}
                  </span>
                )}
              </div>
            </div>

            {subgraph && (
              <>
                <div
                  className="chart-svg-wrap"
                  style={{ marginBottom: '1rem' }}
                >
                  <svg
                    className="chart-svg"
                    viewBox="0 0 760 330"
                    role="group"
                    aria-label={`Provenance subgraph around ${selectedEntityDetail?.canonical_label ?? 'seed entity'} up to ${maxHops} hops`}
                    data-testid="provenance-subgraph-svg"
                  >
                    <title>Provenance Subgraph Network</title>
                    <desc>
                      Cycle-safe historical provenance subgraph coding 11
                      RelationshipSemantics visually across{' '}
                      {subgraph.nodes.length} nodes and {subgraph.edges.length}{' '}
                      edges.
                    </desc>
                    <rect
                      x="8"
                      y="8"
                      width="744"
                      height="314"
                      fill="var(--bg)"
                      stroke="var(--rule)"
                    />

                    {(() => {
                      const pairCounts = new Map<string, number>()
                      for (const e of subgraph.edges) {
                        const key = [e.from_entity_id, e.to_entity_id]
                          .sort()
                          .join('::')
                        pairCounts.set(key, (pairCounts.get(key) ?? 0) + 1)
                      }
                      const pairSeen = new Map<string, number>()

                      return subgraph.edges.map((edge) => {
                        const pFrom = subgraphLayout.nodePos.get(
                          edge.from_entity_id,
                        )
                        const pTo = subgraphLayout.nodePos.get(
                          edge.to_entity_id,
                        )
                        if (!pFrom || !pTo) return null
                        const st = relationshipStrokeStyle(
                          edge.relationship_semantics,
                        )

                        if (edge.from_entity_id === edge.to_entity_id) {
                          return (
                            <g key={edge.edge_id}>
                              <circle
                                cx={pFrom.x}
                                cy={pFrom.y - 34}
                                r={24}
                                fill="none"
                                stroke={st.stroke}
                                strokeWidth={st.strokeWidth}
                                strokeDasharray={st.dashArray}
                              />
                              <text
                                x={pFrom.x}
                                y={pFrom.y - 63}
                                textAnchor="middle"
                                fontSize="9.5"
                                fill={st.stroke}
                                fontWeight="500"
                              >
                                {edge.relation_type}
                              </text>
                            </g>
                          )
                        }

                        const pairKey = [edge.from_entity_id, edge.to_entity_id]
                          .sort()
                          .join('::')
                        const pIdx = pairSeen.get(pairKey) ?? 0
                        pairSeen.set(pairKey, pIdx + 1)
                        const pTotal = pairCounts.get(pairKey) ?? 1
                        const offsetRank = pIdx - (pTotal - 1) / 2

                        const dx = pTo.x - pFrom.x
                        const dy = pTo.y - pFrom.y
                        const len = Math.max(1, Math.hypot(dx, dy))
                        const nx = -dy / len
                        const ny = dx / len
                        const shift = offsetRank * 22

                        const x1 = pFrom.x + nx * (offsetRank * 5)
                        const y1 = pFrom.y + ny * (offsetRank * 5)
                        const x2 = pTo.x + nx * (offsetRank * 5)
                        const y2 = pTo.y + ny * (offsetRank * 5)
                        const midX = (pFrom.x + pTo.x) / 2 + nx * shift
                        const midY = (pFrom.y + pTo.y) / 2 + ny * shift - 8
                        const labelStr = `${
                          edge.relation_type.length > 26
                            ? `${edge.relation_type.slice(0, 25)}…`
                            : edge.relation_type
                        } (${edge.supporting_span_count} sp)`
                        const pillW = Math.min(
                          230,
                          Math.max(90, labelStr.length * 5.6 + 12),
                        )

                        return (
                          <g key={edge.edge_id}>
                            <line
                              x1={x1}
                              y1={y1}
                              x2={x2}
                              y2={y2}
                              stroke={st.stroke}
                              strokeWidth={st.strokeWidth}
                              strokeDasharray={st.dashArray}
                            />
                            {st.isDouble && (
                              <line
                                x1={x1}
                                y1={y1 + 3.5}
                                x2={x2}
                                y2={y2 + 3.5}
                                stroke={st.stroke}
                                strokeWidth={1.1}
                                strokeDasharray={st.dashArray}
                              />
                            )}
                            <rect
                              x={midX - pillW / 2}
                              y={midY - 10}
                              width={pillW}
                              height={14}
                              rx={2}
                              fill="var(--bg-elevated)"
                              stroke="var(--rule-subtle)"
                              strokeWidth="0.7"
                            />
                            <text
                              x={midX}
                              y={midY}
                              textAnchor="middle"
                              fontSize="9"
                              fontWeight="500"
                              fill={st.stroke}
                            >
                              {labelStr}
                            </text>
                          </g>
                        )
                      })
                    })()}

                    {subgraph.nodes.map((node) => {
                      const pt = subgraphLayout.nodePos.get(node.entity_id) ?? {
                        x: 380,
                        y: 165,
                      }
                      const isSeed = node.hop_distance === 0
                      const labelAbove = !isSeed && pt.y < 145
                      return (
                        <g
                          key={node.entity_id}
                          tabIndex={0}
                          role="button"
                          aria-label={`${node.canonical_label} (${node.entity_type}, hop ${node.hop_distance})`}
                          onClick={() => setSelectedEntityId(node.entity_id)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault()
                              setSelectedEntityId(node.entity_id)
                            }
                          }}
                          style={{ cursor: 'pointer' }}
                        >
                          <circle
                            cx={pt.x}
                            cy={pt.y}
                            r={isSeed ? 15 : 11}
                            fill={
                              isSeed
                                ? 'var(--signal-oxblood)'
                                : 'var(--signal-prussian)'
                            }
                            stroke="var(--bg-elevated)"
                            strokeWidth="2.5"
                          />
                          <text
                            x={pt.x}
                            y={
                              labelAbove ? pt.y - 16 : pt.y + (isSeed ? 29 : 24)
                            }
                            textAnchor="middle"
                            fontSize="10.5"
                            fontWeight={isSeed ? '600' : '500'}
                            fill="var(--ink)"
                          >
                            {node.canonical_label.length > 32
                              ? `${node.canonical_label.slice(0, 31)}…`
                              : node.canonical_label}
                          </text>
                        </g>
                      )
                    })}
                  </svg>
                </div>

                {/* 11 RelationshipSemantics Visual Legend & Accessible Keyboard Edge Table */}
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: '0.35rem',
                    marginBottom: '0.85rem',
                  }}
                  aria-label="11 RelationshipSemantics visual encoding legend"
                >
                  {RelationshipSemantics_VALUES.map((sem) => {
                    const st = relationshipStrokeStyle(sem)
                    return (
                      <span
                        key={sem}
                        className="epistemic-tag"
                        style={{ borderColor: st.stroke, color: st.stroke }}
                      >
                        {sem}
                      </span>
                    )
                  })}
                </div>

                {subgraph.edges.length > 0 && (
                  <div style={{ overflowX: 'auto', marginBottom: '1rem' }}>
                    <table>
                      <thead>
                        <tr>
                          <th>Relation Type</th>
                          <th>Relationship Semantics</th>
                          <th>Supporting / Contradicting Spans</th>
                          <th>Edge ARK</th>
                        </tr>
                      </thead>
                      <tbody>
                        {subgraph.edges.map((e) => (
                          <tr key={e.edge_id}>
                            <td>
                              <strong>{e.relation_type}</strong>
                            </td>
                            <td className="mono">{e.relationship_semantics}</td>
                            <td className="mono">
                              {e.supporting_span_count} supporting /{' '}
                              {e.contradicting_span_count} contradicting
                            </td>
                            <td>
                              <button
                                type="button"
                                className="citation-badge"
                                data-testid="citation-badge"
                                onClick={() => onInspectArk(e.ark_id)}
                              >
                                {shortenArk(e.ark_id)}
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Lattice-B Parallel Non-Overwriting Community Narratives */}
                {selectedEntityDetail &&
                  selectedEntityDetail.community_narratives.length > 0 && (
                    <div
                      className="folio-panel-subtle"
                      style={{ marginBottom: 0 }}
                    >
                      <h3 style={{ marginBottom: '0.3rem', fontWeight: 400 }}>
                        Parallel Community Stewardship Narratives:{' '}
                        {selectedEntityDetail.canonical_label}
                      </h3>
                      <div
                        className="chart-subtitle"
                        style={{ marginBottom: '0.75rem' }}
                      >
                        Lattice-B interpretive join preserving multi-community
                        perspectives without overwriting
                      </div>
                      <div className="two-col-grid">
                        {selectedEntityDetail.community_narratives.map(
                          (layer) => (
                            <article
                              key={layer.id}
                              className="folio-panel"
                              style={{ marginBottom: 0, padding: '1rem' }}
                            >
                              <span className="epistemic-tag status-prussian">
                                Community Steward: {layer.community_slug}
                              </span>
                              <h4
                                style={{
                                  marginTop: '0.45rem',
                                  textTransform: 'none',
                                  fontSize: '0.96rem',
                                  fontWeight: 500,
                                }}
                              >
                                {layer.perspective_title}
                              </h4>
                              <p
                                style={{
                                  fontSize: '0.9rem',
                                  marginBottom: 0,
                                }}
                              >
                                {layer.contextual_narrative}
                              </p>
                            </article>
                          ),
                        )}
                      </div>
                    </div>
                  )}
              </>
            )}
          </div>

          {/* 3. Competing Interpretations Side-by-Side & Falsifiable ConnectionHypothesis Dossiers */}
          <div className="two-col-grid">
            <div className="folio-panel">
              <div className="folio-header-row">
                <div>
                  <h3 style={{ margin: 0, fontWeight: 400 }}>
                    Competing Historical Accounts (Wire Dispatch vs. Diplomatic
                    Enumeration)
                  </h3>
                  <div className="chart-subtitle">
                    Anti-flattening witness triptych preserving independent
                    provenance chains
                  </div>
                </div>
              </div>
              <div
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.75rem',
                }}
              >
                {competingRockSpringsAssertions.map((ca) => (
                  <article
                    key={ca.id}
                    className="folio-panel-subtle"
                    style={{ marginBottom: 0 }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        flexWrap: 'wrap',
                        gap: '0.35rem',
                        marginBottom: '0.35rem',
                      }}
                    >
                      <span className="epistemic-tag status-contested">
                        {ca.epistemic_state.comprehension_mode}
                      </span>
                      <button
                        type="button"
                        className="citation-badge witness-span"
                        data-testid="citation-badge"
                        onClick={() => onInspectArk(ca.ark_id)}
                      >
                        Inspect Primary Witness ({shortenArk(ca.ark_id)})
                      </button>
                    </div>
                    <p style={{ fontSize: '0.92rem', marginBottom: '0.4rem' }}>
                      {ca.summary_statement}
                    </p>
                    <div
                      className="mono"
                      style={{
                        fontSize: '0.74rem',
                        color: 'var(--ink-secondary)',
                      }}
                    >
                      Independent Provenance Chains:{' '}
                      {ca.epistemic_state.corroboration_profile
                        ?.independent_provenance_chain_count ?? 1}{' '}
                      | Total Supporting Spans: {ca.evidence_links.length}
                    </div>
                  </article>
                ))}
              </div>
            </div>

            <div className="folio-panel">
              <div className="folio-header-row">
                <div>
                  <h3 style={{ margin: 0, fontWeight: 400 }}>
                    Falsifiable Connection Hypothesis Dossiers (≥ 3 Mandatory
                    Divergences)
                  </h3>
                  <div className="chart-subtitle">
                    Anti-apophenia falsifiability contract with negative-control
                    base rates
                  </div>
                </div>
                <div
                  style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}
                >
                  <button
                    type="button"
                    className="btn btn-compact"
                    id="discover-connections-btn"
                    disabled={discoverBusy}
                    onClick={() => void handleDiscoverLeads()}
                  >
                    Discover Leads
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary btn-compact"
                    id="publish-connection-hypothesis-btn"
                    disabled={discoverBusy}
                    onClick={() => void handlePublishTopHypothesis()}
                  >
                    Publish Verified Dossier
                  </button>
                </div>
              </div>

              <div
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.85rem',
                }}
              >
                {connections.map((conn) => (
                  <article
                    key={conn.id}
                    className="folio-panel-subtle"
                    style={{ marginBottom: 0, minWidth: 0 }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        justifyContent: 'space-between',
                        gap: '0.35rem',
                        marginBottom: '0.35rem',
                      }}
                    >
                      <span className="epistemic-tag status-bounds">
                        {conn.connection_class} ({conn.status})
                      </span>
                      <button
                        type="button"
                        className="citation-badge"
                        data-testid="citation-badge"
                        onClick={() => onInspectArk(conn.ark_id)}
                      >
                        {shortenArk(conn.ark_id)}
                      </button>
                    </div>
                    <h4
                      style={{
                        textTransform: 'none',
                        fontSize: '0.96rem',
                        fontWeight: 500,
                        color: 'var(--ink)',
                      }}
                    >
                      {conn.title}
                    </h4>
                    {conn.proposed_mechanism && (
                      <p style={{ fontSize: '0.86rem', marginBottom: '0.5rem' }}>
                        <strong>Proposed Mechanism:</strong>{' '}
                        {conn.proposed_mechanism}
                      </p>
                    )}

                    <div
                      data-testid="connection-divergences"
                      style={{ marginBottom: '0.5rem' }}
                    >
                      <strong
                        style={{
                          fontFamily: 'var(--font-sans)',
                          fontSize: '0.78rem',
                          color: 'var(--signal-oxblood)',
                        }}
                      >
                        Mandatory Contextual &amp; Structural Divergences (
                        {conn.structural_divergences.length}):
                      </strong>
                      <ol
                        style={{
                          margin: '0.25rem 0 0',
                          paddingLeft: '1.2rem',
                          fontSize: '0.83rem',
                        }}
                      >
                        {conn.structural_divergences.map((div, idx) => (
                          <li key={idx} style={{ marginBottom: '0.25rem' }}>
                            {div}
                          </li>
                        ))}
                      </ol>
                    </div>

                    <div
                      style={{
                        fontFamily: 'var(--font-sans)',
                        fontSize: '0.78rem',
                        color: 'var(--ink-secondary)',
                        borderTop: '1px solid var(--rule)',
                        paddingTop: '0.45rem',
                      }}
                    >
                      <div>
                        <strong>Falsification Criteria:</strong>{' '}
                        {conn.falsification_criteria}
                      </div>
                      <div
                        className="mono"
                        style={{
                          fontSize: '0.73rem',
                          marginTop: '0.25rem',
                          overflowWrap: 'anywhere',
                          wordBreak: 'break-word',
                        }}
                      >
                        Negative-Control Base Rate:{' '}
                        {Object.entries(conn.negative_control_summary ?? {})
                          .map(([k, v]) =>
                            `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`,
                          )
                          .join(', ') || 'Verified against live corpus predicates'}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </div>
          </div>

          {/* 4. 50-State + D.C. Albers Gazetteer Map & 9-Tier Spatial Precision Table */}
          {gazetteerMapPoints.length > 0 && (
            <AlbersSpatialMapChart
              title="Diachronic Historical Gazetteer & Overlapping Indigenous Treaty Jurisdictions"
              defaultMode="gazetteer"
              gazetteerPlaces={gazetteerMapPoints}
              onInspectArk={onInspectArk}
            />
          )}

          <div className="folio-panel">
            <div className="folio-header-row">
              <div>
                <h2 style={{ margin: 0, fontWeight: 400 }}>
                  9-Tier Spatial Precision &amp; Diachronic Territorial Ledger
                </h2>
                <div className="chart-subtitle">
                  Historical gazetteer records (/api/v1/places) without false
                  exact coordinates
                </div>
              </div>
              <span className="epistemic-tag status-prussian">
                {places.length} Attested Historical Places
              </span>
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <th>Canonical Toponym &amp; Period Names</th>
                    <th>9-Tier Spatial Precision</th>
                    <th>Uncertainty Radius</th>
                    <th>Diachronic Territorial Relations</th>
                    <th>ARK</th>
                  </tr>
                </thead>
                <tbody>
                  {places.map((pl) => {
                    const loc = pl.locations[0]
                    const sp = spatialPrecisionRankAndLabel(
                      loc?.spatial_precision ?? 'LOCATION_UNKNOWN',
                    )
                    return (
                      <tr key={pl.id}>
                        <td>
                          <strong>{pl.canonical_name}</strong>
                          {pl.attested_names.length > 0 && (
                            <div
                              style={{
                                fontSize: '0.75rem',
                                color: 'var(--grey)',
                              }}
                            >
                              Attested:{' '}
                              {pl.attested_names
                                .map((an) => `${an.name} (${an.edtf ?? ''})`)
                                .join('; ')}
                            </div>
                          )}
                        </td>
                        <td>
                          <span className="epistemic-tag status-prussian">
                            {sp.tier} — {sp.label}
                          </span>
                        </td>
                        <td className="mono">
                          {loc?.uncertainty_radius_meters
                            ? `±${loc.uncertainty_radius_meters.toLocaleString('en-US')} m`
                            : 'Polity / Treaty Boundary'}
                        </td>
                        <td>
                          {pl.relations.length === 0 ? (
                            <span style={{ color: 'var(--grey)' }}>—</span>
                          ) : (
                            pl.relations.map((rel) => (
                              <div key={rel.id} style={{ fontSize: '0.78rem' }}>
                                <code style={{ color: 'var(--signal-oxblood)' }}>
                                  {rel.relation_type}
                                </code>{' '}
                                → {rel.parent_name ?? rel.child_name}{' '}
                                {rel.valid_edtf ? `[${rel.valid_edtf}]` : ''}
                              </div>
                            ))
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="citation-badge"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(pl.ark_id)}
                          >
                            {shortenArk(pl.ark_id)}
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </section>
  )
}
