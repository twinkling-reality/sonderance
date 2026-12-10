import { useMemo, useState } from 'react'
import { relationshipStrokeStyle, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

export interface ProvenanceEdgeRow {
  edge_ark?: string
  from_entity_label: string
  to_entity_label: string
  relation_type: string
  relationship_semantics?: string
  hop_depth?: number
  supporting_span_count?: number
  independent_chain_count?: number
  valid_edtf?: string
  structural_divergences?: string[]
}

interface ProvenanceLineageDagChartProps {
  title: string
  maxVerifiedHops?: number
  edges: ProvenanceEdgeRow[]
  onInspectArk?: (arkId: string) => void
}

function wrapNodeLabel(label: string, maxCharsPerLine = 27): string[] {
  const clean = label.trim()
  if (clean.length <= maxCharsPerLine) return [clean]
  const words = clean.split(/\s+/)
  const lines: string[] = []
  let current = ''
  for (let wi = 0; wi < words.length; wi++) {
    const w = words[wi]
    const candidate = current ? `${current} ${w}` : w
    if (candidate.length <= maxCharsPerLine) {
      current = candidate
    } else {
      if (current) lines.push(current)
      if (lines.length === 1) {
        const rest = words.slice(wi).join(' ')
        if (rest.length <= maxCharsPerLine + 2) {
          lines.push(rest)
        } else {
          lines.push(`${rest.slice(0, maxCharsPerLine - 1).trimEnd()}…`)
        }
        return lines
      }
      current = w
    }
  }
  if (current) lines.push(current)
  return lines.slice(0, 2)
}

export function ProvenanceLineageDagChart({
  title,
  maxVerifiedHops = 2,
  edges,
  onInspectArk,
}: ProvenanceLineageDagChartProps) {
  const [selectedEdgeIdx, setSelectedEdgeIdx] = useState<number>(0)

  const layout = useMemo(() => {
    const nodeOrder: string[] = []
    const ensureNode = (lbl: string) => {
      if (!nodeOrder.includes(lbl)) nodeOrder.push(lbl)
    }
    for (const e of edges) {
      ensureNode(e.from_entity_label)
      ensureNode(e.to_entity_label)
    }

    // Topological longest-path column assignment (cycle-safe) so directed source -> target flows strictly Left -> Right
    const nodeLevels = new Map<string, number>()
    for (const lbl of nodeOrder) {
      nodeLevels.set(lbl, 0)
    }
    const maxPass = Math.max(1, nodeOrder.length)
    for (let pass = 0; pass < maxPass; pass++) {
      let changed = false
      for (const e of edges) {
        if (e.from_entity_label === e.to_entity_label) continue
        const fromLvl = nodeLevels.get(e.from_entity_label) ?? 0
        const toLvl = nodeLevels.get(e.to_entity_label) ?? 0
        if (toLvl <= fromLvl && fromLvl + 1 < nodeOrder.length) {
          nodeLevels.set(e.to_entity_label, fromLvl + 1)
          changed = true
        }
      }
      if (!changed) break
    }

    const byCol = new Map<number, string[]>()
    for (const lbl of nodeOrder) {
      const lvl = nodeLevels.get(lbl) ?? 0
      const list = byCol.get(lvl) ?? []
      list.push(lbl)
      byCol.set(lvl, list)
    }

    const cols = Array.from(byCol.keys()).sort((a, b) => a - b)
    const nodeW = 208
    const nodeH = 58
    const halfW = nodeW / 2
    const halfH = nodeH / 2
    const colGap = 132
    const padX = 28
    const width = Math.max(820, padX * 2 + cols.length * nodeW + Math.max(0, cols.length - 1) * colGap)
    const maxNodesInCol = Math.max(1, ...Array.from(byCol.values()).map((c) => c.length))
    const rowStep = 104
    const topMargin = 46
    const bottomMargin = 34
    const height = Math.max(220, topMargin + bottomMargin + maxNodesInCol * rowStep)

    const nodePos = new Map<string, { x: number; y: number; level: number }>()
    cols.forEach((col, cIdx) => {
      const cx =
        cols.length === 1
          ? width / 2
          : padX + halfW + (cIdx / (cols.length - 1)) * (width - padX * 2 - nodeW)
      const labels = byCol.get(col) ?? []
      labels.forEach((lbl, rIdx) => {
        const usableH = height - topMargin - bottomMargin
        const cy = topMargin + ((rIdx + 0.5) / labels.length) * usableH
        nodePos.set(lbl, { x: cx, y: cy, level: col })
      })
    })

    return {
      width,
      height,
      nodeW,
      nodeH,
      halfW,
      halfH,
      nodePos,
      nodes: Array.from(nodePos.entries()),
    }
  }, [edges])

  const totalSpans = edges.reduce((acc, e) => acc + (e.supporting_span_count ?? 1), 0)
  const totalChains = edges.reduce((acc, e) => acc + (e.independent_chain_count ?? 1), 0)
  const collapsedReprints = Math.max(0, totalSpans - totalChains)

  const activeEdge = edges[selectedEdgeIdx] ?? edges[0] ?? null

  // Precompute routed edge geometry and de-collided badge positions
  const routedEdges = useMemo(() => {
    const placedBadges: Array<{ x: number; y: number }> = []
    return edges
      .map((e, idx) => {
        const p1 = layout.nodePos.get(e.from_entity_label)
        const p2 = layout.nodePos.get(e.to_entity_label)
        if (!p1 || !p2) return null

        const isSelfLoop = e.from_entity_label === e.to_entity_label
        let dPath: string
        let midX: number
        let midY: number

        if (isSelfLoop) {
          dPath = `M ${p1.x - 16} ${p1.y - layout.halfH} C ${p1.x - 48} ${p1.y - layout.halfH - 54}, ${p1.x + 48} ${p1.y - layout.halfH - 54}, ${p1.x + 16} ${p1.y - layout.halfH - 3}`
          midX = p1.x
          midY = p1.y - layout.halfH - 42
        } else if (p2.x > p1.x + 4) {
          const sx = p1.x + layout.halfW
          const ex = p2.x - layout.halfW - 4
          const ctrlX = (sx + ex) / 2
          dPath = `M ${sx} ${p1.y} C ${ctrlX} ${p1.y}, ${ctrlX} ${p2.y}, ${ex} ${p2.y}`
          midX = ctrlX
          midY = (p1.y + p2.y) / 2 - 14
        } else if (Math.abs(p2.x - p1.x) <= 4) {
          const sx = p1.x + layout.halfW
          const arcX = Math.min(layout.width - 68, sx + 68)
          dPath = `M ${sx} ${p1.y} C ${arcX} ${p1.y}, ${arcX} ${p2.y}, ${sx + 4} ${p2.y}`
          midX = arcX
          midY = (p1.y + p2.y) / 2
        } else {
          // Back-edge (right -> left): arch cleanly underneath both nodes
          const sx = p1.x - layout.halfW
          const ex = p2.x + layout.halfW + 4
          const archY = Math.min(layout.height - 22, Math.max(p1.y, p2.y) + layout.halfH + 34)
          dPath = `M ${sx} ${p1.y + 8} C ${(sx + ex) / 2} ${archY}, ${(sx + ex) / 2} ${archY}, ${ex} ${p2.y + 8}`
          midX = (sx + ex) / 2
          midY = archY - 12
        }

        // Prevent two edge badges from colliding vertically
        for (const prev of placedBadges) {
          if (Math.abs(prev.x - midX) < 118 && Math.abs(prev.y - midY) < 22) {
            midY = prev.y + 24
          }
        }
        midY = Math.max(36, Math.min(layout.height - 16, midY))
        placedBadges.push({ x: midX, y: midY })

        return { e, idx, dPath, midX, midY }
      })
      .filter((item): item is NonNullable<typeof item> => item !== null)
  }, [edges, layout])

  return (
    <figure
      className="chart-figure"
      aria-label={title}
      data-testid="provenance-lineage-dag"
    >
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <div className="chart-subtitle">
            Bounded {maxVerifiedHops}-hop verified provenance lineage DAG (zero ungrounded
            embedding edges; syndicated wire reprints collapsed to independent root chains)
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-prussian">
            {totalSpans} Witness Span(s) → {totalChains} Independent Chain(s)
          </span>
          {collapsedReprints > 0 && (
            <span className="epistemic-tag status-contested">
              {collapsedReprints} Syndicated Reprint(s) Collapsed
            </span>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="violet"
        lead="Copied newspaper wire stories collapse into a single root provenance chain."
        detail="Click or hover any directed edge to inspect how many raw spans resolve to independent primary records — plus mandatory structural divergences."
      />

      {edges.length === 0 ? (
        <div className="folio-panel-subtle">
          No verified relational lineage edges recorded for this focal inquiry.
        </div>
      ) : (
        <div className="chart-svg-wrap">
          <svg
            className="chart-svg"
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            role="group"
            aria-label={title}
          >
            <title>{title}</title>
            <desc>
              Directed acyclic provenance and relationship graph showing verified edges,
              relationship semantics, and independent provenance chain counts.
            </desc>

            <defs>
              <marker
                id="dag-arrow-prussian"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--signal-prussian)" />
              </marker>
              <marker
                id="dag-arrow-oxblood"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--signal-oxblood)" />
              </marker>
            </defs>

            {/* Caption strip */}
            <text x="20" y="20" fontSize="10" fill="var(--grey)">
              Left → Right: Directed Provenance Lineage (Source Record / Precedent → Linked Target; Click any edge to inspect ARK witness)
            </text>

            {/* Layer 1: Edge Curves */}
            {routedEdges.map(({ e, idx, dPath }) => {
              const sem = e.relationship_semantics ?? 'DIRECTLY_DOCUMENTED'
              const st = relationshipStrokeStyle(sem)
              const isSelected = idx === selectedEdgeIdx
              return (
                <path
                  key={`edge-path-${e.edge_ark ?? e.relation_type}-${idx}`}
                  d={dPath}
                  fill="none"
                  stroke={isSelected ? 'var(--signal-oxblood)' : 'var(--signal-prussian)'}
                  strokeWidth={isSelected ? 2.2 : 1.5}
                  strokeDasharray={st.dashArray}
                  markerEnd={isSelected ? 'url(#dag-arrow-oxblood)' : 'url(#dag-arrow-prussian)'}
                />
              )
            })}

            {/* Layer 2: Entity Nodes (multi-line wrapped, never overlapping edge badges) */}
            {layout.nodes.map(([label, pos]) => {
              const lines = wrapNodeLabel(label, 27)
              return (
                <g key={label} transform={`translate(${pos.x}, ${pos.y})`}>
                  <rect
                    x={-layout.halfW}
                    y={-layout.halfH}
                    width={layout.nodeW}
                    height={layout.nodeH}
                    rx={3}
                    fill="var(--bg)"
                    stroke={pos.level === 0 ? 'var(--signal-oxblood)' : 'var(--rule-strong)'}
                    strokeWidth={pos.level === 0 ? 1.8 : 1.2}
                  />
                  {lines.length === 1 ? (
                    <text
                      x={0}
                      y={-4}
                      textAnchor="middle"
                      fontSize="10.2"
                      fill="var(--ink)"
                    >
                      {lines[0]}
                    </text>
                  ) : (
                    <>
                      <text
                        x={0}
                        y={-10}
                        textAnchor="middle"
                        fontSize="9.8"
                        fill="var(--ink)"
                      >
                        {lines[0]}
                      </text>
                      <text
                        x={0}
                        y={4}
                        textAnchor="middle"
                        fontSize="9.8"
                        fill="var(--ink)"
                      >
                        {lines[1]}
                      </text>
                    </>
                  )}
                  <text
                    x={0}
                    y={19}
                    textAnchor="middle"
                    fontSize="8.3"
                    fill="var(--grey)"
                  >
                    Stage {pos.level + 1}
                  </text>
                </g>
              )
            })}

            {/* Layer 3: Interactive Edge Badges (strictly above curves, never occluded by nodes) */}
            {routedEdges.map(({ e, idx, midX, midY }) => {
              const isSelected = idx === selectedEdgeIdx
              const spanCnt = e.supporting_span_count ?? 1
              const chainCnt = e.independent_chain_count ?? 1
              return (
                <g
                  key={`edge-badge-${e.edge_ark ?? e.relation_type}-${idx}`}
                  tabIndex={0}
                  role="button"
                  aria-label={`${e.from_entity_label} ${e.relation_type} ${e.to_entity_label}: ${spanCnt} supporting spans collapsed to ${chainCnt} independent chains`}
                  onClick={() => {
                    setSelectedEdgeIdx(idx)
                    if (e.edge_ark && onInspectArk) {
                      onInspectArk(e.edge_ark)
                    }
                  }}
                  onKeyDown={(ev) => {
                    if (ev.key === 'Enter' || ev.key === ' ') {
                      ev.preventDefault()
                      setSelectedEdgeIdx(idx)
                      if (e.edge_ark && onInspectArk) {
                        onInspectArk(e.edge_ark)
                      }
                    }
                  }}
                  style={{ cursor: 'pointer' }}
                >
                  <rect
                    x={midX - 56}
                    y={midY - 10}
                    width={112}
                    height={19}
                    rx={2}
                    fill="var(--bg-elevated)"
                    stroke={isSelected ? 'var(--signal-oxblood)' : 'var(--rule)'}
                    strokeWidth="0.9"
                  />
                  <text
                    x={midX}
                    y={midY + 3}
                    textAnchor="middle"
                    fontSize="8.8"
                    fill={isSelected ? 'var(--signal-oxblood)' : 'var(--ink)'}
                  >
                    {spanCnt} span → {chainCnt} chain
                  </text>
                </g>
              )
            })}
          </svg>
        </div>
      )}

      {activeEdge && (
        <div className="chart-controls-bar">
          <div style={{ fontSize: '0.82rem', maxWidth: '64ch' }}>
            <strong className="mono">{activeEdge.relation_type}</strong> —{' '}
            {activeEdge.from_entity_label} → {activeEdge.to_entity_label}
            {activeEdge.valid_edtf ? ` (${activeEdge.valid_edtf})` : ''} |{' '}
            <span className="mono">
              {activeEdge.supporting_span_count ?? 1} span(s) /{' '}
              {activeEdge.independent_chain_count ?? 1} independent provenance chain(s)
            </span>
          </div>
          {activeEdge.edge_ark && onInspectArk && (
            <button
              type="button"
              className="citation-badge"
              data-testid="citation-badge"
              onClick={() => onInspectArk(activeEdge.edge_ark!)}
            >
              Inspect Edge {shortenArk(activeEdge.edge_ark)}
            </button>
          )}
        </div>
      )}

      {activeEdge?.structural_divergences && activeEdge.structural_divergences.length > 0 && (
        <div className="legal-divergence-callout" style={{ marginTop: '0.6rem' }}>
          <strong>Mandatory Structural Divergences:</strong>
          <ul style={{ margin: '0.3rem 0 0', paddingLeft: '1.1rem' }}>
            {activeEdge.structural_divergences.slice(0, 3).map((div, dIdx) => (
              <li key={dIdx}>{div}</li>
            ))}
          </ul>
        </div>
      )}

      <figcaption className="chart-footnote">
        Syndicated newspaper wire reprints sharing an identical upstream dispatch collapse to a
        single root provenance chain (<code>independent_provenance_chain_count</code>), preventing
        echo-chamber inflation of historical corroboration counts.
      </figcaption>
    </figure>
  )
}
