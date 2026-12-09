import { useEffect, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type { StewardshipHeaders, StructuredErrorDetail } from '../../api/types'
import type {
  EvidenceDossierResponse,
  EvidenceSpanWitness,
} from '../../generated/contracts'
import {
  parseIiifRegion,
  riskTierClass,
  riskTierShortLabel,
  shortenArk,
  shortenHash,
} from '../../utils/formatting'
import { LegalScopeBanner } from '../community/LegalScopeBanner'

type CitationTab = 'bibtex' | 'csl_json' | 'apa_7th' | 'json_ld' | 'ark_receipt'

interface EvidenceDrawerProps {
  activeArk: string | null
  stewardship: StewardshipHeaders
  onClose: () => void
  onSelectArk: (arkId: string) => void
  onAcknowledgeTraumaGate: (acknowledged: boolean) => void
}

export function EvidenceDrawer({
  activeArk,
  stewardship,
  onClose,
  onSelectArk,
  onAcknowledgeTraumaGate,
}: EvidenceDrawerProps) {
  const requestKey = activeArk
    ? `${activeArk}::${String(stewardship.acknowledgeTraumaGate)}::${stewardship.communities.join(',')}::${stewardship.roles.join(',')}`
    : null

  const [resolvedState, setResolvedState] = useState<{
    key: string
    dossier: EvidenceDossierResponse | null
    gateBlockedError: StructuredErrorDetail | null
    otherError: StructuredErrorDetail | null
  } | null>(null)
  const [selectedWitnessIdx, setSelectedWitnessIdx] = useState<number>(0)
  const [iiifZoom, setIiifZoom] = useState<number>(1)
  const [citationTab, setCitationTab] = useState<CitationTab>('bibtex')
  const [copiedFlag, setCopiedFlag] = useState<boolean>(false)

  useEffect(() => {
    if (!activeArk || !requestKey) {
      return
    }

    let cancelled = false

    sonderanceApi
      .getEvidenceByArk(activeArk, stewardship)
      .then((res) => {
        if (cancelled) return
        setSelectedWitnessIdx(0)
        setIiifZoom(1)
        setResolvedState({
          key: requestKey,
          dossier: res,
          gateBlockedError: null,
          otherError: null,
        })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (err instanceof ApiHttpError) {
          if (
            err.status === 403 &&
            err.code === 'TRAUMA_CONTENT_GATE_REQUIRED'
          ) {
            setResolvedState({
              key: requestKey,
              dossier: null,
              gateBlockedError: err.detail,
              otherError: null,
            })
            return
          }
          setResolvedState({
            key: requestKey,
            dossier: null,
            gateBlockedError: null,
            otherError: err.detail,
          })
          return
        }
        setResolvedState({
          key: requestKey,
          dossier: null,
          gateBlockedError: null,
          otherError: {
            code: 'NETWORK_ERROR',
            message:
              err instanceof Error
                ? err.message
                : 'Unable to load primary witness dossier.',
          },
        })
      })

    return () => {
      cancelled = true
    }
  }, [activeArk, requestKey, stewardship])

  const loading = Boolean(requestKey && resolvedState?.key !== requestKey)
  const currentMatches = resolvedState?.key === requestKey
  const dossier = currentMatches ? resolvedState.dossier : null
  const gateBlockedError = currentMatches ? resolvedState.gateBlockedError : null
  const otherError = currentMatches ? resolvedState.otherError : null

  useEffect(() => {
    if (!activeArk) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [activeArk, onClose])

  if (!activeArk) {
    return null
  }

  // Client-side defense-in-depth trauma gate check when stewardship metadata requires opt-in
  const requiresClientTraumaInterstitial =
    Boolean(gateBlockedError) ||
    Boolean(
      dossier?.stewardship?.requires_trauma_content_gate &&
        !stewardship.acknowledgeTraumaGate,
    )

  const allWitnesses: EvidenceSpanWitness[] = dossier?.witness
    ? [dossier.witness]
    : dossier?.witnesses ?? []
  const activeWitness: EvidenceSpanWitness | undefined =
    allWitnesses[selectedWitnessIdx] ?? allWitnesses[0]

  const primaryAssertion =
    dossier?.assertion ??
    (dossier?.linked_assertions && dossier.linked_assertions.length > 0
      ? {
          id: dossier.linked_assertions[0].assertion_id,
          ark_id: dossier.linked_assertions[0].ark_id,
          revision_ark_id: dossier.linked_assertions[0].revision_ark_id,
          version_number: 1,
          latest_version_number: 1,
          publication_state: 'PUBLISHED' as const,
          risk_tier:
            activeWitness?.source.risk_tier ?? ('R0_PUBLIC_ARCHIVAL' as const),
          subject_entity_id: '',
          subject_label: null,
          predicate: dossier.linked_assertions[0].predicate,
          object_entity_id: null,
          object_label: null,
          object_value: null,
          place_name: null,
          summary_statement: dossier.linked_assertions[0].summary_statement,
          valid_edtf: dossier.linked_assertions[0].valid_edtf,
          valid_bounds: {
            min_start: 0,
            max_start: 0,
            min_end: 0,
            max_end: 0,
            precision: 'DAY',
            set_semantics: 'SINGLE',
          },
          epistemic_effective_edtf: null,
          epistemic_state: dossier.linked_assertions[0].epistemic_state,
          independent_provenance_chain_count:
            dossier.linked_assertions[0].epistemic_state.corroboration_profile
              ?.independent_provenance_chain_count ?? 1,
          canonical_sha256: activeWitness?.span_sha256 ?? '',
          stewardship_attribution_notices:
            dossier.stewardship?.attribution_notices ?? [],
        }
      : null)

  const epistemicVec = primaryAssertion?.epistemic_state

  const iiifInfo = parseIiifRegion(
    activeWitness?.iiif_canvas_uri,
    activeWitness?.iiif_xywh,
  )

  const formatCitationText = (): string => {
    if (!dossier) return ''
    const cb = dossier.citation_bundle
    if (cb.status === 'TOMBSTONED_REDACTED' && cb.tombstone) {
      return JSON.stringify(cb.tombstone, null, 2)
    }
    switch (citationTab) {
      case 'bibtex':
        return (
          cb.bibtex ??
          `@misc{sonderance_${dossier.ark_id.replace(/[^a-zA-Z0-9]/g, '_')},\n  title = {${activeWitness?.source.title ?? dossier.ark_id}},\n  howpublished = {${dossier.ark_id}}\n}`
        )
      case 'csl_json':
        return JSON.stringify(cb.csl_json ?? { id: dossier.ark_id }, null, 2)
      case 'apa_7th':
        return (
          cb.apa_7th ??
          `${activeWitness?.source.holding_institution ?? 'Sonderance Archive'}. (${activeWitness?.source.reported_edtf ?? 'n.d.'}). ${activeWitness?.source.title ?? dossier.ark_id}. Persistent ARK: ${dossier.ark_id}`
        )
      case 'json_ld':
        return JSON.stringify(
          cb.json_ld ?? { '@context': 'https://linked.art/ns/v1/linked-art.json', id: dossier.ark_id },
          null,
          2,
        )
      case 'ark_receipt':
        return JSON.stringify(
          {
            ark_id: dossier.ark_id,
            kind: dossier.kind,
            source_content_sha256: activeWitness?.source.content_sha256 ?? null,
            span_sha256: activeWitness?.span_sha256 ?? null,
            assertion_canonical_sha256: primaryAssertion?.canonical_sha256 ?? null,
            copyright_status_uri: activeWitness?.source.copyright_status_uri ?? null,
          },
          null,
          2,
        )
    }
  }

  const handleCopyCitation = async () => {
    const text = formatCitationText()
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text)
      }
    } catch {
      // Fallback safely in restricted clipboard contexts
    }
    setCopiedFlag(true)
    window.setTimeout(() => setCopiedFlag(false), 2000)
  }

  return (
    <aside
      className="evidence-drawer"
      aria-label="Primary-Source Split-Screen Evidence Drawer"
      data-testid="evidence-drawer"
    >
      <div className="folio-header-row">
        <div>
          <div className="chart-subtitle" style={{ marginTop: 0, marginBottom: '0.15rem' }}>
            Primary-Source Witness and Custody Folio
          </div>
          <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>
            {activeArk}
          </div>
        </div>
        <button
          type="button"
          className="btn btn-compact"
          id="close-evidence-drawer-btn"
          onClick={onClose}
          aria-label="Close primary-source evidence drawer"
        >
          Close Folio ×
        </button>
      </div>

      {loading && (
        <div className="folio-panel-subtle" role="status">
          Verifying content-addressed SHA-256 custody and Two-Lattice stewardship policies…
        </div>
      )}

      {!loading && requiresClientTraumaInterstitial && (
        <div
          className="trauma-gate-card"
          data-testid="trauma-content-gate"
          role="region"
          aria-labelledby="trauma-gate-heading"
        >
          <div className="chart-subtitle" style={{ marginTop: 0, marginBottom: '0.2rem' }}>
            Contextual Stewardship and Historical Harm Advisory
          </div>
          <h3 id="trauma-gate-heading" style={{ marginTop: '0.2rem', fontWeight: 400 }}>
            Opt-In Archival Witness Record (
            {riskTierShortLabel(
              String(
                gateBlockedError?.risk_tier ??
                  activeWitness?.source.risk_tier ??
                  'R2_SENSITIVE_TRAUMA_OR_CULTURAL',
              ),
            )}
            )
          </h3>
          <p style={{ fontSize: '0.92rem', color: 'var(--ink-secondary)' }}>
            This primary historical witness documents racial violence, forced displacement, or
            sensitive descendant-stewarded testimony. Consistent with Sonderance’s anti-spectacle
            covenant, verbatim testimony and archival facsimiles remain gated until explicitly
            requested by the reader.
          </p>

          {((gateBlockedError?.attribution_notices?.length ?? 0) > 0 ||
            (dossier?.stewardship?.attribution_notices?.length ?? 0) > 0) && (
            <div className="folio-panel-subtle" style={{ padding: '0.75rem', marginBottom: '0.75rem' }}>
              <h4>Community Stewardship Attribution Notices</h4>
              <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: '0.82rem' }}>
                {(
                  gateBlockedError?.attribution_notices ??
                  dossier?.stewardship?.attribution_notices ??
                  []
                ).map((notice, idx) => (
                  <li key={idx}>{notice}</li>
                ))}
              </ul>
            </div>
          )}

          {((gateBlockedError?.active_tk_bc_labels?.length ?? 0) > 0 ||
            (dossier?.stewardship?.active_tk_bc_labels?.length ?? 0) > 0) && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.85rem' }}>
              {(
                gateBlockedError?.active_tk_bc_labels ??
                dossier?.stewardship?.active_tk_bc_labels ??
                []
              ).map((lbl) => (
                <span key={lbl} className="epistemic-tag status-r2">
                  Local Contexts Protocol: {lbl}
                </span>
              ))}
            </div>
          )}

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem', marginTop: '1rem' }}>
            <button
              type="button"
              className="btn btn-oxblood"
              id="acknowledge-trauma-gate-btn"
              onClick={() => onAcknowledgeTraumaGate(true)}
            >
              Acknowledge Context &amp; View Primary Archival Record
            </button>
            <button
              type="button"
              className="btn"
              id="keep-trauma-gated-btn"
              onClick={onClose}
            >
              Keep Content Gated
            </button>
          </div>
        </div>
      )}

      {!loading && !requiresClientTraumaInterstitial && otherError && (
        <div className="structured-alert" role="alert">
          <strong>{otherError.code}:</strong> {otherError.message}
        </div>
      )}

      {!loading && !requiresClientTraumaInterstitial && dossier && (
        <div>
          {(dossier.kind === 'TOMBSTONED_ASSERTION' ||
            dossier.kind === 'TOMBSTONED_SOURCE' ||
            dossier.citation_bundle.status === 'TOMBSTONED_REDACTED') && (
            <div className="structured-alert" role="status">
              <strong>COAR / DataCite Cryptographic Tombstone Envelope:</strong> This record’s
              underlying salt and CAS payload underwent NIST SP 800-88 cryptographic erasure while
              preserving snapshot Merkle verifiability.
            </div>
          )}

          {/* Witness Span Switcher when multiple primary spans corroborate/contest */}
          {allWitnesses.length > 1 && (
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '0.35rem',
                marginBottom: '0.85rem',
              }}
              role="tablist"
              aria-label="Supporting primary witness spans"
            >
              {allWitnesses.map((w, idx) => (
                <button
                  key={w.span_id}
                  type="button"
                  role="tab"
                  aria-selected={idx === selectedWitnessIdx}
                  className={
                    idx === selectedWitnessIdx ? 'btn btn-primary btn-compact' : 'btn btn-compact'
                  }
                  onClick={() => setSelectedWitnessIdx(idx)}
                >
                  Witness {idx + 1} ({w.stance})
                </button>
              ))}
            </div>
          )}

          {/* 1. SourceArtifact Custody Header */}
          {activeWitness && (
            <section
              className="folio-panel-subtle"
              aria-label="SourceArtifact Archival Custody Metadata"
            >
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.45rem' }}>
                <span className={riskTierClass(activeWitness.source.risk_tier)}>
                  {riskTierShortLabel(activeWitness.source.risk_tier)}
                </span>
                <span className="epistemic-tag">
                  {activeWitness.source.source_type}
                </span>
                {activeWitness.source.reported_edtf && (
                  <span className="epistemic-tag status-prussian">
                    Reporting T2: {activeWitness.source.reported_edtf}
                  </span>
                )}
                {activeWitness.source.tk_bc_labels.map((tk) => (
                  <span key={tk} className="epistemic-tag status-r2">
                    TK/BC: {tk}
                  </span>
                ))}
              </div>

              <h3 style={{ marginBottom: '0.3rem', fontWeight: 400 }}>{activeWitness.source.title}</h3>
              <div
                style={{
                  fontFamily: 'var(--font-sans)',
                  fontSize: '0.81rem',
                  color: 'var(--ink-secondary)',
                  display: 'grid',
                  gap: '0.25rem',
                }}
              >
                <div>
                  <strong>Holding Institution:</strong>{' '}
                  {activeWitness.source.holding_institution ?? 'Public Archival Repository'}
                </div>
                <div>
                  <strong>Rights Statement:</strong>{' '}
                  <span className="mono" style={{ fontSize: '0.75rem' }}>
                    {activeWitness.source.copyright_status_uri}
                  </span>
                </div>
                <div>
                  <strong>CAS SHA-256 Digest:</strong>{' '}
                  <code style={{ fontSize: '0.75rem' }}>
                    {shortenHash(activeWitness.source.content_sha256, 16)}
                  </code>
                </div>
                <div>
                  <strong>OCR / Diplomatic Legibility:</strong>{' '}
                  {activeWitness.source.ocr_legibility_score !== null
                    ? `${Math.round(activeWitness.source.ocr_legibility_score * 100)}% verified`
                    : '100% Curated Diplomatic Transcription'}
                </div>
                <div
                  style={{
                    marginTop: '0.3rem',
                    paddingTop: '0.35rem',
                    borderTop: '1px solid var(--rule)',
                  }}
                >
                  <strong>Genealogical Wire-Reprint Lineage:</strong> Root witness{' '}
                  <em>{activeWitness.source.provenance_root_title}</em> (
                  <span className="mono">
                    {primaryAssertion?.independent_provenance_chain_count ?? 1} independent
                    provenance chain(s)
                  </span>
                  {activeWitness.source.provenance_chain_root_id
                    ? '; derivative wire reprint deduplicated'
                    : '; primary root'}
                  )
                </div>
              </div>
            </section>
          )}

          {/* 2. Verbatim EvidenceSpan Diplomatic Quote */}
          {activeWitness && (
            <section style={{ marginBottom: '1.1rem' }} aria-label="Verbatim Diplomatic Quote">
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'baseline',
                  flexWrap: 'wrap',
                  gap: '0.4rem',
                }}
              >
                <h4>Verbatim W3C Diplomatic Witness Span</h4>
                <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)' }}>
                  TextPositionSelector [{activeWitness.char_start ?? 0}..
                  {activeWitness.char_end ?? activeWitness.exact_quote.length}]
                </span>
              </div>

              {activeWitness.contains_harmful_historical_language && (
                <div
                  className="legal-divergence-callout"
                  style={{ marginBottom: '0.45rem', fontSize: '0.78rem' }}
                >
                  <strong>Anti-Bowdlerization Diplomatic Notice:</strong> Preserves period archival
                  terminology verbatim for evidentiary audit; indexed via SKOS-XL reparative
                  descriptors.
                </div>
              )}

              {activeWitness.is_uncertain_transcription && (
                <div
                  className="folio-panel-subtle"
                  style={{ padding: '0.45rem 0.65rem', marginBottom: '0.45rem', fontSize: '0.78rem' }}
                >
                  <strong>Paleographic Notice:</strong> Contains degraded newsprint or uncertain
                  character readings flagged during diplomatic collation.
                </div>
              )}

              <blockquote className="diplomatic-quote-box">
                {activeWitness.prefix_context && (
                  <span style={{ color: 'var(--grey)' }}>
                    …{activeWitness.prefix_context}
                  </span>
                )}
                <mark
                  className="diplomatic-exact-highlight"
                  data-testid="evidence-exact-quote"
                >
                  {activeWitness.exact_quote}
                </mark>
                {activeWitness.suffix_context && (
                  <span style={{ color: 'var(--grey)' }}>
                    {activeWitness.suffix_context}…
                  </span>
                )}
              </blockquote>

              {activeWitness.translation_en && (
                <div
                  className="folio-panel-subtle"
                  style={{ padding: '0.6rem 0.75rem', fontSize: '0.85rem' }}
                >
                  <strong>Scholarly English Translation:</strong> {activeWitness.translation_en}
                </div>
              )}

              <div className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                Span ARK: {activeWitness.span_ark} | span_sha256:{' '}
                {shortenHash(activeWitness.span_sha256, 14)}
              </div>
            </section>
          )}

          {/* 3. IIIF 3.0 Scan Region Viewer */}
          {activeWitness && (
            <section
              className="folio-panel-subtle"
              data-testid="iiif-region-viewer"
              aria-label="IIIF 3.0 Archival Facsimile Region Viewer"
            >
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '0.4rem',
                  marginBottom: '0.5rem',
                }}
              >
                <h4 style={{ margin: 0 }}>IIIF 3.0 Facsimile Canvas &amp; xywh Crop</h4>
                <div style={{ display: 'flex', gap: '0.3rem' }}>
                  {[1, 1.5, 2].map((z) => (
                    <button
                      key={z}
                      type="button"
                      className={
                        iiifZoom === z ? 'btn btn-primary btn-compact' : 'btn btn-compact'
                      }
                      onClick={() => setIiifZoom(z)}
                    >
                      {z}×
                    </button>
                  ))}
                </div>
              </div>

              <div
                style={{
                  border: '1px solid var(--rule)',
                  backgroundColor: 'var(--bg-subtle)',
                  overflow: 'hidden',
                  borderRadius: '2px',
                }}
              >
                <svg
                  viewBox="0 0 1000 540"
                  role="img"
                  aria-label={`Archival folio scan region highlighting xywh ${iiifInfo.x},${iiifInfo.y},${iiifInfo.w},${iiifInfo.h}`}
                  style={{
                    width: '100%',
                    height: 'auto',
                    display: 'block',
                    transform: `scale(${iiifZoom})`,
                    transformOrigin: `${((iiifInfo.x + iiifInfo.w / 2) / 1000) * 100}% ${((iiifInfo.y + iiifInfo.h / 2) / 540) * 100}%`,
                    transition: 'transform 180ms ease',
                  }}
                >
                  <title>IIIF 3.0 Archival Witness Sheet</title>
                  <desc>
                    Archival folio sheet highlighting witness bounding box xywh={iiifInfo.x},
                    {iiifInfo.y},{iiifInfo.w},{iiifInfo.h}
                  </desc>
                  <rect x="24" y="18" width="952" height="504" fill="var(--bg-elevated)" stroke="var(--rule-strong)" strokeWidth="2" />
                  <line x1="60" y1="78" x2="940" y2="78" stroke="var(--rule-strong)" strokeWidth="2" />
                  <line x1="60" y1="84" x2="940" y2="84" stroke="var(--rule)" strokeWidth="0.8" />
                  <text x="64" y="62" fontSize="20" fontFamily="var(--font-serif)" fill="var(--ink)">
                    {activeWitness.source.title.slice(0, 68)}
                  </text>
                  {[115, 142, 169, 430, 458, 484].map((ry) => (
                    <rect
                      key={ry}
                      x="64"
                      y={ry}
                      width="860"
                      height="9"
                      fill="var(--rule)"
                      rx="1"
                    />
                  ))}
                  {/* Highlighted IIIF xywh region */}
                  {(() => {
                    const rx = Math.min(540, Math.max(64, Math.round(iiifInfo.x * 0.42)))
                    const ry = Math.min(235, Math.max(110, Math.round(iiifInfo.y * 0.28)))
                    const rw = Math.min(936 - rx, Math.max(360, Math.round(iiifInfo.w * 0.62)))
                    const rh = Math.min(415 - ry, Math.max(145, Math.round(iiifInfo.h * 0.68)))
                    return (
                      <>
                        <rect
                          x={rx}
                          y={ry}
                          width={rw}
                          height={rh}
                          fill="var(--wash-oxblood)"
                          stroke="var(--signal-oxblood)"
                          strokeWidth="3"
                          strokeDasharray="8 4"
                        />
                        <foreignObject
                          x={rx + 18}
                          y={ry + 16}
                          width={Math.max(120, rw - 36)}
                          height={Math.max(80, rh - 32)}
                        >
                          <div
                            style={{
                              fontFamily: 'var(--font-serif)',
                              fontSize: '17px',
                              lineHeight: 1.38,
                              color: 'var(--ink)',
                              overflow: 'hidden',
                            }}
                          >
                            “{activeWitness.exact_quote.slice(0, 185)}”
                          </div>
                        </foreignObject>
                      </>
                    )
                  })()}
                </svg>
              </div>

              <div
                className="mono"
                style={{
                  marginTop: '0.45rem',
                  fontSize: '0.71rem',
                  color: 'var(--ink-secondary)',
                  overflowWrap: 'anywhere',
                }}
              >
                <div>
                  Region Selector: xywh={iiifInfo.x},{iiifInfo.y},{iiifInfo.w},{iiifInfo.h}{' '}
                  {iiifInfo.hasExplicitRegion
                    ? '(Verified Canvas Coordinates)'
                    : '(Folio Registration Frame)'}
                </div>
                <div>
                  IIIF Image API 3.0 Crop URI:{' '}
                  {iiifInfo.cropUri ??
                    `${activeWitness.source.uri.replace(/\/+$/, '')}/iiif/canvas/p1/${iiifInfo.x},${iiifInfo.y},${iiifInfo.w},${iiifInfo.h}/max/0/default.jpg`}
                </div>
              </div>
            </section>
          )}

          {/* 4. 5D Epistemic Vector Badge & Decomposition */}
          {epistemicVec && (
            <section
              style={{ marginBottom: '1.1rem' }}
              data-testid="epistemic-5d-vector"
              aria-label="5D Epistemic State Vector Decomposition"
            >
              <h4>5D Epistemic State Vector Decomposition</h4>
              {primaryAssertion && (
                <p style={{ fontSize: '0.88rem', marginBottom: '0.55rem' }}>
                  <strong>Evaluated Proposition (v{primaryAssertion.version_number}):</strong>{' '}
                  {primaryAssertion.summary_statement}
                </p>
              )}

              <div className="vector-grid">
                <div className="vector-cell">
                  <span className="vector-cell-label">1. Comprehension Mode (CRMinf)</span>
                  <strong className="mono" style={{ fontSize: '0.75rem' }}>
                    {epistemicVec.comprehension_mode ?? 'EVALUATED_HISTORICAL_ASSERTION'}
                  </strong>
                  <div style={{ fontSize: '0.74rem', color: 'var(--grey)', marginTop: '0.15rem' }}>
                    {epistemicVec.comprehension_mode === 'SOURCE_INTENDED_MEANING'
                      ? 'CRMinf I13: What the archival document itself asserts'
                      : 'CRMinf I2: Evaluated multi-witness scholarly conclusion'}
                  </div>
                </div>

                <div className="vector-cell">
                  <span className="vector-cell-label">2. Polarity &amp; Anti-Seshat Scope</span>
                  <strong className="mono" style={{ fontSize: '0.75rem' }}>
                    {epistemicVec.polarity ?? 'AFFIRMED'}
                  </strong>
                  <div style={{ fontSize: '0.74rem', color: 'var(--grey)', marginTop: '0.15rem' }}>
                    {epistemicVec.corroboration_profile?.absence_of_evidence_scope
                      ? `Absence Scope (NA ≠ 0): ${epistemicVec.corroboration_profile.absence_of_evidence_scope}`
                      : 'Explicitly distinguishes missing archival records (NA) from empirical zero (0)'}
                  </div>
                </div>

                <div className="vector-cell">
                  <span className="vector-cell-label">3. Evidentiary Status</span>
                  <strong className="mono" style={{ fontSize: '0.75rem' }}>
                    {epistemicVec.evidentiary_status ?? 'PRIMARY_CONTEMPORANEOUS'}
                  </strong>
                </div>

                <div className="vector-cell">
                  <span className="vector-cell-label">4. Legal Determination Scope</span>
                  <strong className="mono" style={{ fontSize: '0.75rem' }}>
                    {epistemicVec.legal_determination?.applicable
                      ? (epistemicVec.legal_determination.outcome ?? 'APPLICABLE')
                      : 'NOT_APPLICABLE_HISTORICAL'}
                  </strong>
                  {epistemicVec.legal_determination?.jurisdiction_label && (
                    <div style={{ fontSize: '0.73rem', color: 'var(--grey)', marginTop: '0.15rem' }}>
                      {epistemicVec.legal_determination.jurisdiction_label}
                    </div>
                  )}
                </div>

                <div className="vector-cell" style={{ gridColumn: '1 / -1' }}>
                  <span className="vector-cell-label">
                    5. Corroboration &amp; Calibration
                  </span>
                  <div className="mono" style={{ fontSize: '0.75rem' }}>
                    {primaryAssertion?.independent_provenance_chain_count ??
                      epistemicVec.corroboration_profile?.independent_provenance_chain_count ??
                      1}{' '}
                    independent chain(s) /{' '}
                    {epistemicVec.corroboration_profile?.supporting_evidence_span_count ??
                      allWitnesses.length}{' '}
                    span(s)
                  </div>
                  <div style={{ fontSize: '0.73rem', color: 'var(--grey)', marginTop: '0.15rem' }}>
                    Origin: {epistemicVec.extraction_calibration?.origin_mode ?? 'CURATED_HUMAN'} (
                    {epistemicVec.extraction_calibration?.human_review_status ??
                      'VERIFIED_BY_REVIEWER'}
                    )
                  </div>
                </div>
              </div>

              {/* Dimension 4 Detailed Scope Callout */}
              <LegalScopeBanner legalDetermination={epistemicVec.legal_determination} />
            </section>
          )}

          {/* Linked Assertions quick navigation */}
          {dossier.linked_assertions && dossier.linked_assertions.length > 0 && (
            <section style={{ marginBottom: '1rem' }}>
              <h4>Assertions Grounded in This Witness</h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                {dossier.linked_assertions.map((la) => (
                  <button
                    key={la.assertion_id}
                    type="button"
                    className="case-question-row"
                    onClick={() => onSelectArk(la.ark_id)}
                  >
                    <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--signal-prussian)' }}>
                      {shortenArk(la.ark_id)} ({la.valid_edtf})
                    </span>
                    <span style={{ fontSize: '0.84rem' }}>{la.summary_statement}</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          {/* 5. Copyable Cryptographic Citation Receipt */}
          <section
            className="folio-panel-subtle"
            data-testid="citation-receipt"
            aria-label="Copyable Cryptographic Citation Receipt"
          >
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: '0.4rem',
                marginBottom: '0.5rem',
              }}
            >
              <h4 style={{ margin: 0 }}>Cryptographic Citation Receipt</h4>
              <button
                type="button"
                className="btn btn-primary btn-compact"
                id="copy-citation-receipt-btn"
                onClick={handleCopyCitation}
              >
                {copiedFlag ? 'Copied' : 'Copy Citation'}
              </button>
            </div>

            <div
              style={{ display: 'flex', flexWrap: 'wrap', gap: '0.25rem', marginBottom: '0.5rem' }}
              role="tablist"
              aria-label="Citation format tabs"
            >
              {(
                [
                  ['bibtex', 'BibTeX'],
                  ['csl_json', 'CSL-JSON'],
                  ['apa_7th', 'APA 7th'],
                  ['json_ld', 'LOUD JSON-LD 1.1'],
                  ['ark_receipt', 'ARK Receipt'],
                ] as const
              ).map(([tabKey, label]) => (
                <button
                  key={tabKey}
                  type="button"
                  role="tab"
                  aria-selected={citationTab === tabKey}
                  className={
                    citationTab === tabKey ? 'btn btn-oxblood btn-compact' : 'btn btn-compact'
                  }
                  onClick={() => setCitationTab(tabKey)}
                >
                  {label}
                </button>
              ))}
            </div>

            <pre
              tabIndex={0}
              aria-label="Formatted cryptographic citation receipt"
              style={{
                margin: 0,
                padding: '0.65rem',
                backgroundColor: 'var(--bg-paper-elevated)',
                border: '1px solid var(--rule-hairline)',
                borderRadius: '2px',
                fontSize: '0.73rem',
                lineHeight: 1.45,
                overflowX: 'auto',
                maxHeight: '200px',
              }}
            >
              {formatCitationText()}
            </pre>
          </section>
        </div>
      )}
    </aside>
  )
}
