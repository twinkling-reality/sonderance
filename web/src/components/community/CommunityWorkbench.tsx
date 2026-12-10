import { useCallback, useEffect, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AdjudicationResponse,
  AssertionDetailResponse,
  ContributionItem,
  PublicationSnapshotItem,
  R3CaseItem,
  ResearchTaskItem,
  SkosConceptItem,
  SnapshotVerificationResponse,
  StewardshipHeaders,
} from '../../api/types'
import {
  ContributionType_VALUES,
  ReviewDecision_VALUES,
  RiskTier_VALUES,
  type ContributionType,
  type ReviewDecision,
  type RiskTier,
} from '../../generated/contracts'
import {
  contributionTypeCode,
  riskTierClass,
  riskTierShortLabel,
  shortenArk,
  shortenHash,
} from '../../utils/formatting'
import { LegalScopeBanner } from './LegalScopeBanner'
import { StewardGovernancePanels } from './StewardGovernancePanels'

interface CommunityWorkbenchProps {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  onInspectArk: (arkId: string) => void
}

export function CommunityWorkbench({
  stewardship,
  editionReadyVersion,
  onInspectArk,
}: CommunityWorkbenchProps) {
  const [r3Cases, setR3Cases] = useState<R3CaseItem[]>([])
  const [divergentAssertions, setDivergentAssertions] = useState<
    AssertionDetailResponse[]
  >([])
  const [tasks, setTasks] = useState<ResearchTaskItem[]>([])
  const [vocabulary, setVocabulary] = useState<SkosConceptItem[]>([])
  const [contributions, setContributions] = useState<ContributionItem[]>([])
  const [snapshots, setSnapshots] = useState<PublicationSnapshotItem[]>([])
  const [verifications, setVerifications] = useState<
    Record<string, SnapshotVerificationResponse>
  >({})

  // Contribution submission state (CT-01..CT-19)
  const [contributionType, setContributionType] = useState<ContributionType>(
    'EVIDENCE_SUBMISSION',
  )
  const [contributorId, setContributorId] = useState<string>(
    'dr_lin_archival_historian',
  )
  const [contributorAffiliation, setContributorAffiliation] = useState<string>(
    'Western Labor & Migration History Clinic',
  )
  const [coiDeclaration, setCoiDeclaration] = useState<string>(
    'No financial, litigant, or personal conflict of interest declared.',
  )
  const [riskTier, setRiskTier] = useState<RiskTier>('R1_HISTORICAL_INTERPRETATION')
  const [researchTaskId, setResearchTaskId] = useState<string>('')
  const [contributionTitle, setContributionTitle] = useState<string>(
    'Consular Register Cross-Check for 1885 Sweetwater Mining Payroll',
  )
  const [contributionNote, setContributionNote] = useState<string>(
    'Collates Union Pacific Coal Department November 1885 voucher entries with Chinese Legation indemnity schedules.',
  )

  // Independent Review & Quorum state
  const [selectedContributionId, setSelectedContributionId] =
    useState<string>('')
  const [reviewerId, setReviewerId] = useState<string>(
    'prof_amara_legal_history_reviewer',
  )
  const [reviewDecision, setReviewDecision] =
    useState<ReviewDecision>('APPROVE')
  const [reviewRationale, setReviewRationale] = useState<string>(
    'Verified primary archival provenance, character offsets, and absence of wire-reprint duplication.',
  )
  const [reviewExpertise, setReviewExpertise] = useState<string>(
    'archival_verification,legal_history',
  )
  const [preservePluralDisagreement, setPreservePluralDisagreement] =
    useState<boolean>(false)

  const [governanceBanner, setGovernanceBanner] = useState<{
    kind: 'error' | 'success'
    code: string
    message: string
  } | null>(null)
  const [lastAdjudication, setLastAdjudication] =
    useState<AdjudicationResponse | null>(null)
  const [busy, setBusy] = useState<boolean>(false)

  const fetchCommunityBundle = useCallback(async () => {
    const permissive: StewardshipHeaders = {
      ...stewardship,
      acknowledgeTraumaGate: true,
    }
    const [r3Res, asrtRes, taskRes, vocabRes, contribRes, snapRes] =
      await Promise.all([
        sonderanceApi.listR3Cases(),
        sonderanceApi.listAssertions(permissive),
        sonderanceApi.listResearchTasks(),
        sonderanceApi.listVocabulary(),
        sonderanceApi.listContributions(),
        sonderanceApi.listSnapshots(),
      ])
    return { r3Res, asrtRes, taskRes, vocabRes, contribRes, snapRes }
  }, [stewardship])

  const applyCommunityBundle = useCallback(
    (bundle: Awaited<ReturnType<typeof fetchCommunityBundle>>) => {
      setR3Cases(bundle.r3Res.items)
      setDivergentAssertions(
        bundle.asrtRes.items.filter(
          (a) => a.epistemic_state.legal_determination?.applicable,
        ),
      )
      setTasks(bundle.taskRes.tasks)
      setVocabulary(bundle.vocabRes.items)
      setContributions(bundle.contribRes.items)
      setSnapshots(bundle.snapRes.items)
      if (bundle.contribRes.items.length > 0) {
        setSelectedContributionId(
          (prev) => prev || bundle.contribRes.items[0].id,
        )
      }
    },
    [],
  )

  const loadCommunityData = useCallback(async () => {
    try {
      const bundle = await fetchCommunityBundle()
      applyCommunityBundle(bundle)
    } catch {
      // Keep graceful UI state if backend is starting
    }
  }, [applyCommunityBundle, fetchCommunityBundle])

  useEffect(() => {
    let cancelled = false
    void fetchCommunityBundle()
      .then((bundle) => {
        if (!cancelled) {
          applyCommunityBundle(bundle)
        }
      })
      .catch(() => {
        // Keep graceful UI state
      })
    return () => {
      cancelled = true
    }
  }, [editionReadyVersion, applyCommunityBundle, fetchCommunityBundle])

  const handlePrepareTaskContribution = (task: ResearchTaskItem) => {
    setResearchTaskId(task.id)
    setContributionType('EVIDENCE_SUBMISSION')
    setContributionTitle(`Archival Evidence Response: ${task.title}`)
    const formEl = document.getElementById('contribution-workbench-form')
    formEl?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const handleSubmitContribution = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setGovernanceBanner(null)
    try {
      const created = await sonderanceApi.submitContribution({
        contribution_type: contributionType,
        contributor_id: contributorId.trim(),
        contributor_affiliation: contributorAffiliation.trim() || null,
        conflict_of_interest_declaration: coiDeclaration.trim(),
        research_task_id: researchTaskId || null,
        risk_tier: riskTier,
        payload: {
          title: contributionTitle.trim(),
          description: contributionNote.trim(),
          evidentiary_note: contributionNote.trim(),
        },
      })
      setGovernanceBanner({
        kind: 'success',
        code: 'CONTRIBUTION_RECORDED',
        message: `Submitted ${contributionTypeCode(contributionType)} (${created.ark_id}) at monotonic tier ${created.risk_tier} [${created.status}].`,
      })
      await loadCommunityData()
      setSelectedContributionId(created.id)
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setGovernanceBanner({
          kind: 'error',
          code: err.code,
          message: err.message,
        })
      }
    } finally {
      setBusy(false)
    }
  }

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedContributionId) return
    setBusy(true)
    setGovernanceBanner(null)
    try {
      const rev = await sonderanceApi.submitContributionReview(
        selectedContributionId,
        {
          reviewer_id: reviewerId.trim(),
          decision: reviewDecision,
          evidentiary_rationale: reviewRationale.trim(),
          reviewer_expertise_tags: reviewExpertise
            .split(',')
            .map((t) => t.trim())
            .filter(Boolean),
          conflict_of_interest_declaration:
            'Independent reviewer; zero co-authorship or financial conflict.',
          has_coi_conflict: false,
          preserve_as_plural_disagreement: preservePluralDisagreement,
        },
      )
      setGovernanceBanner({
        kind: 'success',
        code: 'REVIEW_RECORDED',
        message: `Recorded signed independent review (${rev.decision}) by ${rev.reviewer_id}.`,
      })
      await loadCommunityData()
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setGovernanceBanner({
          kind: 'error',
          code: err.code,
          message: err.message,
        })
      }
    } finally {
      setBusy(false)
    }
  }

  const handleAdjudicate = async (contributionId: string) => {
    setBusy(true)
    setGovernanceBanner(null)
    try {
      const out = await sonderanceApi.adjudicateContribution(contributionId, {
        preserve_as_plural_disagreement: preservePluralDisagreement,
      })
      setLastAdjudication(out)
      setGovernanceBanner({
        kind: 'success',
        code: 'QUORUM_ADJUDICATED',
        message: `Adjudicated ${out.contribution_ark}: ${out.status} (${out.qualified_approval_count}/${out.required_approvals} independent approvals).`,
      })
      await loadCommunityData()
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setGovernanceBanner({
          kind: 'error',
          code: err.code,
          message: err.message,
        })
      }
    } finally {
      setBusy(false)
    }
  }

  const handleVerifySnapshot = async (snapshotId: string) => {
    setBusy(true)
    try {
      const res = await sonderanceApi.verifySnapshot(snapshotId)
      setVerifications((prev) => ({ ...prev, [snapshotId]: res }))
    } finally {
      setBusy(false)
    }
  }

  const handleMintNewSnapshot = async () => {
    if (divergentAssertions.length === 0) return
    setBusy(true)
    try {
      await sonderanceApi.createSnapshot({
        edition_tag: '2026.12',
        title: `Verified Archival Merkle Edition (${new Date().toISOString().slice(0, 10)})`,
        assertion_ids: divergentAssertions.map((a) => a.id),
        responsible_contributors: [
          'sonderance_editorial_board',
          contributorId || 'archival_steward',
        ],
      })
      await loadCommunityData()
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="community-heading">
      <header className="section-header">
        <h1
          id="community-heading"
          className="speaking-voice"
          style={{ margin: 0 }}
        >
          <span className="tone-ink">
            Contemporary legal records enforce quadripartite separation and
            living-person redaction by default.
          </span>{' '}
          <span className="tone-grey">
            Archival evidence gaps are prioritized via Expected Predictive
            Information Gain, all 19 contribution workflows require independent
            signed review quorums, and salted Merkle editions verify 30-year
            permanence.
          </span>
        </h1>
      </header>

      {/* 1. Quadripartite R3 Contemporary Case Envelopes & Historical Legal Divergence Banners */}
      <div className="folio-panel">
        <div className="folio-header-row">
          <div>
            <h2 style={{ margin: 0, fontWeight: 400 }}>
              Quadripartite Contemporary Case Firewalls &amp; Historical Legal Divergences
            </h2>
            <div className="chart-subtitle">
              Invariant P07 fair-report privilege separating documented harm from charging status
              and judicial findings
            </div>
          </div>
          <span className="epistemic-tag status-r3">
            Living Private Persons Redacted by Default
          </span>
        </div>

        {r3Cases.map((r3) => (
          <LegalScopeBanner
            key={r3.id}
            r3Case={r3}
            onInspectArk={onInspectArk}
          />
        ))}

        {divergentAssertions.length > 0 && (
          <div style={{ marginTop: '1rem' }}>
            <h3>Historical Legal Dispositions vs. Primary Archival Documentation</h3>
            {divergentAssertions.map((asrt) => (
              <div key={asrt.id} style={{ marginBottom: '0.75rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: '0.4rem' }}>
                  <strong style={{ fontSize: '0.94rem', fontWeight: 500 }}>{asrt.summary_statement}</strong>
                  <button
                    type="button"
                    className="citation-badge"
                    data-testid="citation-badge"
                    onClick={() => onInspectArk(asrt.ark_id)}
                  >
                    {shortenArk(asrt.ark_id)}
                  </button>
                </div>
                <LegalScopeBanner
                  legalDetermination={asrt.epistemic_state.legal_determination}
                />
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 2. EPIG-Prioritized Open Research Tasks & SKOS-XL Reparative Terminology */}
      <div className="two-col-grid">
        <div className="folio-panel">
          <div className="folio-header-row">
            <div>
              <h2 style={{ margin: 0, fontWeight: 400 }}>
                EPIG-Prioritized Open Research Tasks ({tasks.length})
              </h2>
              <div className="chart-subtitle">
                Where primary archival evidence is missing or requires corroboration
              </div>
            </div>
            <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
              <select
                aria-label="Filter research tasks by status"
                data-testid="research-task-status-filter"
                defaultValue="OPEN"
                onChange={(e) =>
                  void sonderanceApi
                    .listResearchTasks(e.target.value)
                    .then((r) => setTasks(r.tasks))
                    .catch(() => {})
                }
              >
                <option value="OPEN">OPEN</option>
                <option value="IN_REVIEW">IN_REVIEW</option>
                <option value="RESOLVED">RESOLVED</option>
              </select>
              <button
                type="button"
                className="btn btn-compact"
                id="reprioritize-epig-tasks-btn"
                onClick={() =>
                  void sonderanceApi
                    .prioritizeResearchTasks()
                    .then((r) => setTasks(r.tasks))
                }
              >
                Recompute EPIG
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {tasks.map((task) => (
              <article
                key={task.id}
                className="folio-panel-subtle"
                style={{ marginBottom: 0 }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.3rem' }}>
                  <span className="epistemic-tag status-prussian">
                    {task.gap_category}
                  </span>
                  <span className="epistemic-tag status-corroborated">
                    EPIG Priority: {task.priority_score.toFixed(3)}
                  </span>
                </div>
                <h3 style={{ fontSize: '0.98rem', marginBottom: '0.3rem', fontWeight: 400 }}>
                  {task.title}
                </h3>
                {task.description && (
                  <p style={{ fontSize: '0.86rem', color: 'var(--ink-secondary)', marginBottom: '0.45rem' }}>
                    {task.description}
                  </p>
                )}
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '0.4rem',
                  }}
                >
                  <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                    {Object.entries(task.priority_breakdown ?? {})
                      .map(([k, v]) => `${k}=${Number(v).toFixed(2)}`)
                      .join(', ')}
                  </span>
                  <button
                    type="button"
                    className="btn btn-primary btn-compact"
                    onClick={() => handlePrepareTaskContribution(task)}
                  >
                    Prepare Contribution →
                  </button>
                </div>
              </article>
            ))}
          </div>
        </div>

        {/* SKOS-XL Reparative Terminology Reference */}
        <div className="folio-panel">
          <div className="folio-header-row">
            <div>
              <h2 style={{ margin: 0, fontWeight: 400 }}>
                SKOS-XL Controlled Reparative Vocabulary
              </h2>
              <div className="chart-subtitle">
                Invariant P13 anti-euphemism index preserving verbatim archival terms for audit
              </div>
            </div>
            <span className="epistemic-tag">/api/v1/vocabulary</span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {vocabulary.map((sc) => (
              <article
                key={sc.id}
                className="folio-panel-subtle"
                style={{ marginBottom: 0 }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.25rem' }}>
                  <strong style={{ fontSize: '0.96rem', fontWeight: 500 }}>{sc.pref_label_en}</strong>
                  <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                    {shortenArk(sc.ark_id)}
                  </span>
                </div>
                <p style={{ fontSize: '0.85rem', color: 'var(--ink-secondary)', marginBottom: '0.45rem' }}>
                  {sc.scope_note}
                </p>
                {sc.labels_xl.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                    {sc.labels_xl.map((lx, idx) => (
                      <span key={idx} className="epistemic-tag status-contested">
                        Archival Term: “{lx.literal}” ({lx.role ?? lx.lexical_role ?? 'ALT'})
                      </span>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>
        </div>
      </div>

      {/* 3. 19-Type Structured Contribution (CT-01..CT-19) & Multi-Reviewer Quorum Workbench */}
      <div className="folio-panel" id="contribution-workbench-form">
        <div className="folio-header-row">
          <div>
            <h2 style={{ margin: 0, fontWeight: 400 }}>
              19-Type Structured Contribution (CT-01..CT-19) &amp; Independent Review Quorum
            </h2>
            <div className="chart-subtitle">
              Invariant P03 signed evidentiary rationales and spectral reviewer independence
            </div>
          </div>
          <span className="epistemic-tag status-prussian">
            R0/R1 Quorum ≥ 1 | R2/R3 Quorum ≥ 2 Independent Approvals
          </span>
        </div>

        {governanceBanner && (
          <div
            className={
              governanceBanner.kind === 'success'
                ? 'structured-alert is-success'
                : 'structured-alert'
            }
            data-testid="governance-error-banner"
            role="alert"
          >
            <strong>{governanceBanner.code}:</strong> {governanceBanner.message}
          </div>
        )}

        <div className="two-col-grid">
          {/* Submission Form */}
          <form onSubmit={(e) => void handleSubmitContribution(e)}>
            <h3>1. Submit Structured Contribution</h3>
            <div style={{ display: 'grid', gap: '0.65rem' }}>
              <label className="field-label" htmlFor="contribution-type-select">
                <span>Contribution Workflow Type (CT-01 .. CT-19)</span>
                <select
                  id="contribution-type-select"
                  value={contributionType}
                  onChange={(e) =>
                    setContributionType(e.target.value as ContributionType)
                  }
                >
                  {ContributionType_VALUES.map((ct) => (
                    <option key={ct} value={ct}>
                      {contributionTypeCode(ct)} — {ct}
                    </option>
                  ))}
                </select>
              </label>

              <div className="form-grid">
                <label className="field-label" htmlFor="contributor-id-input">
                  <span>Contributor Identifier</span>
                  <input
                    id="contributor-id-input"
                    type="text"
                    value={contributorId}
                    onChange={(e) => setContributorId(e.target.value)}
                    required
                  />
                </label>

                <label className="field-label" htmlFor="risk-tier-select">
                  <span>Monotonic Risk Tier Floor</span>
                  <select
                    id="risk-tier-select"
                    value={riskTier}
                    onChange={(e) => setRiskTier(e.target.value as RiskTier)}
                  >
                    {RiskTier_VALUES.map((rt) => (
                      <option key={rt} value={rt}>
                        {riskTierShortLabel(rt)}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="field-label" htmlFor="contributor-affiliation-input">
                <span>Institutional or Community Stewardship Affiliation</span>
                <input
                  id="contributor-affiliation-input"
                  type="text"
                  value={contributorAffiliation}
                  onChange={(e) => setContributorAffiliation(e.target.value)}
                />
              </label>

              <label className="field-label" htmlFor="coi-declaration-input">
                <span>Mandatory Conflict-of-Interest Declaration</span>
                <input
                  id="coi-declaration-input"
                  type="text"
                  value={coiDeclaration}
                  onChange={(e) => setCoiDeclaration(e.target.value)}
                  required
                />
              </label>

              {researchTaskId && (
                <div className="epistemic-tag status-prussian">
                  Linked Open ResearchTask ID: {researchTaskId.slice(0, 12)}…
                </div>
              )}

              <label className="field-label" htmlFor="contribution-title-input">
                <span>Dossier Title</span>
                <input
                  id="contribution-title-input"
                  type="text"
                  value={contributionTitle}
                  onChange={(e) => setContributionTitle(e.target.value)}
                  required
                />
              </label>

              <label className="field-label" htmlFor="contribution-note-textarea">
                <span>Evidentiary Collation &amp; Provenance Payload</span>
                <textarea
                  id="contribution-note-textarea"
                  rows={3}
                  value={contributionNote}
                  onChange={(e) => setContributionNote(e.target.value)}
                  required
                />
              </label>

              <button
                type="submit"
                id="submit-contribution-btn"
                className="btn btn-primary"
                disabled={busy}
              >
                Submit Contribution Record
              </button>
            </div>
          </form>

          {/* Independent Review & Adjudication Form */}
          <form onSubmit={(e) => void handleSubmitReview(e)}>
            <h3>2. Independent Signed Review &amp; Quorum Adjudication</h3>
            <div style={{ display: 'grid', gap: '0.65rem' }}>
              <label className="field-label" htmlFor="review-target-contribution-select">
                <span>Target Quarantined Contribution</span>
                <select
                  id="review-target-contribution-select"
                  value={selectedContributionId}
                  onChange={(e) => setSelectedContributionId(e.target.value)}
                >
                  <option value="">Select submitted contribution…</option>
                  {contributions.map((c) => (
                    <option key={c.id} value={c.id}>
                      {contributionTypeCode(c.contribution_type)} — {c.contributor_id} (
                      {c.status}, {c.reviews.length} rev)
                    </option>
                  ))}
                </select>
              </label>

              <div className="form-grid">
                <label className="field-label" htmlFor="reviewer-id-input">
                  <span>Independent Reviewer ID</span>
                  <input
                    id="reviewer-id-input"
                    type="text"
                    value={reviewerId}
                    onChange={(e) => setReviewerId(e.target.value)}
                    required
                  />
                </label>

                <label className="field-label" htmlFor="review-decision-select">
                  <span>Evidentiary Decision</span>
                  <select
                    id="review-decision-select"
                    value={reviewDecision}
                    onChange={(e) =>
                      setReviewDecision(e.target.value as ReviewDecision)
                    }
                  >
                    {ReviewDecision_VALUES.map((dec) => (
                      <option key={dec} value={dec}>
                        {dec}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="field-label" htmlFor="reviewer-expertise-input">
                <span>Reviewer Expertise Tags (comma-separated)</span>
                <input
                  id="reviewer-expertise-input"
                  type="text"
                  value={reviewExpertise}
                  onChange={(e) => setReviewExpertise(e.target.value)}
                />
              </label>

              <label className="field-label" htmlFor="review-rationale-textarea">
                <span>Signed Evidentiary Rationale</span>
                <textarea
                  id="review-rationale-textarea"
                  rows={3}
                  value={reviewRationale}
                  onChange={(e) => setReviewRationale(e.target.value)}
                  required
                />
              </label>

              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.45rem',
                  fontFamily: 'var(--font-sans)',
                  fontSize: '0.8rem',
                }}
              >
                <input
                  type="checkbox"
                  checked={preservePluralDisagreement}
                  onChange={(e) =>
                    setPreservePluralDisagreement(e.target.checked)
                  }
                />
                <span>
                  Preserve as admissible plural historical disagreement (never overwrite competing
                  witness)
                </span>
              </label>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                <button
                  type="submit"
                  id="submit-independent-review-btn"
                  className="btn btn-primary"
                  disabled={busy || !selectedContributionId}
                >
                  Record Signed Review
                </button>
                <button
                  type="button"
                  id="adjudicate-contribution-btn"
                  className="btn btn-oxblood"
                  disabled={busy || !selectedContributionId}
                  onClick={() => void handleAdjudicate(selectedContributionId)}
                >
                  Adjudicate Quorum &amp; Incorporate
                </button>
                <button
                  type="button"
                  id="test-self-review-block-btn"
                  className="btn btn-compact"
                  disabled={busy || !selectedContributionId}
                  onClick={() => {
                    const target = contributions.find(
                      (c) => c.id === selectedContributionId,
                    )
                    if (target) {
                      setReviewerId(target.contributor_id)
                    }
                  }}
                >
                  Prefill Self-Review ID (Audit 403 Guard)
                </button>
              </div>
            </div>
          </form>
        </div>

        {lastAdjudication && (
          <div className="folio-panel-subtle" style={{ marginTop: '1rem', marginBottom: 0 }}>
            <strong>Latest Adjudication Receipt:</strong> {lastAdjudication.contribution_ark} →{' '}
            <code>{lastAdjudication.status}</code> ({lastAdjudication.qualified_approval_count}/
            {lastAdjudication.required_approvals} approvals at{' '}
            {lastAdjudication.effective_risk_tier})
          </div>
        )}

        {contributions.length > 0 && (
          <div style={{ overflowX: 'auto', marginTop: '1.25rem' }}>
            <table>
              <thead>
                <tr>
                  <th>Workflow</th>
                  <th>Contributor</th>
                  <th>Risk Tier</th>
                  <th>Status</th>
                  <th>Signed Reviews</th>
                  <th>ARK</th>
                </tr>
              </thead>
              <tbody>
                {contributions.map((c) => (
                  <tr key={c.id}>
                    <td className="mono">
                      {contributionTypeCode(c.contribution_type)} — {c.contribution_type}
                    </td>
                    <td>
                      <strong>{c.contributor_id}</strong>
                      {c.contributor_affiliation ? ` (${c.contributor_affiliation})` : ''}
                    </td>
                    <td>
                      <span className={riskTierClass(c.risk_tier)}>
                        {riskTierShortLabel(c.risk_tier)}
                      </span>
                    </td>
                    <td className="mono">{c.status}</td>
                    <td>
                      {c.reviews.length === 0
                        ? '0 reviews'
                        : c.reviews
                            .map((rv) => `${rv.reviewer_id}: ${rv.decision}`)
                            .join('; ')}
                    </td>
                    <td className="mono">{shortenArk(c.ark_id)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 4. 30-Year Transmission & Salted RFC 6962 Merkle Snapshot Verification */}
      <div className="folio-panel">
        <div className="folio-header-row">
          <div>
            <h2 style={{ margin: 0, fontWeight: 400 }}>
              Salted-Envelope RFC 6962 Merkle Publication Snapshots
            </h2>
            <div className="chart-subtitle">
              30-year archival transmission and redactable cryptographic permanence
            </div>
          </div>
          <button
            type="button"
            className="btn btn-primary btn-compact"
            id="mint-merkle-snapshot-btn"
            disabled={busy}
            onClick={() => void handleMintNewSnapshot()}
          >
            Mint New Merkle Snapshot
          </button>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
          {snapshots.map((snap) => {
            const ver = verifications[snap.id]
            return (
              <article
                key={snap.id}
                className="folio-panel-subtle"
                style={{ marginBottom: 0 }}
              >
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '0.5rem',
                  }}
                >
                  <div>
                    <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center', marginBottom: '0.25rem' }}>
                      <span className="epistemic-tag status-prussian">
                        Edition {snap.edition_tag}
                      </span>
                      <span className="epistemic-tag">
                        {snap.leaf_count} Salted Leaf Commitments
                      </span>
                      <button
                        type="button"
                        className="citation-badge"
                        data-testid="citation-badge"
                        onClick={() => onInspectArk(snap.ark_id)}
                      >
                        {shortenArk(snap.ark_id)}
                      </button>
                    </div>
                    <h3 style={{ margin: 0, fontSize: '1.02rem' }}>{snap.title}</h3>
                    <div className="mono" style={{ fontSize: '0.74rem', color: 'var(--ink-secondary)', marginTop: '0.25rem' }}>
                      merkle_root_sha256: {shortenHash(snap.merkle_root_sha256, 18)}
                    </div>
                  </div>

                  <button
                    type="button"
                    className="btn btn-oxblood btn-compact"
                    id={`verify-snapshot-${snap.id}-btn`}
                    data-testid="verify-merkle-snapshot-btn"
                    disabled={busy}
                    onClick={() => void handleVerifySnapshot(snap.id)}
                  >
                    Verify Cryptographic Merkle Root
                  </button>
                </div>

                {ver && (
                  <div
                    className={
                      ver.verified
                        ? 'structured-alert is-success'
                        : 'structured-alert'
                    }
                    style={{ marginTop: '0.65rem', marginBottom: 0 }}
                    data-testid="merkle-verification-proof"
                  >
                    <strong>
                      {ver.verified
                        ? 'RFC 6962 Salted Merkle Proof Verified (100% Match)'
                        : 'Merkle Root Mismatch Detected'}
                    </strong>
                    <div className="mono" style={{ fontSize: '0.73rem', marginTop: '0.25rem' }}>
                      Stored Root: {ver.stored_merkle_root_sha256}
                      <br />
                      Recomputed ({ver.leaf_count} leaves):{' '}
                      {ver.recomputed_merkle_root_sha256}
                    </div>
                  </div>
                )}
              </article>
            )
          })}
        </div>
      </div>

      {/* 5. Steward Session / ORCID Auth, Ed25519 Audit Chain, Steward Roster & Operational Manifests/Jobs */}
      <StewardGovernancePanels
        editionReadyVersion={editionReadyVersion}
        onInspectArk={onInspectArk}
      />
    </section>
  )
}
