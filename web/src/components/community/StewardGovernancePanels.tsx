import { useCallback, useEffect, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AuditChainVerifyResponse,
  AuthMeResponse,
  BundledManifestItem,
  DurableJobItem,
  ExecuteManifestResponse,
  GovernanceAuditEventItem,
  SeedFullCatalogResponse,
  StewardIdentityItem,
  StewardshipHeaders,
  StewardshipPolicyItem,
} from '../../api/types'
import { shortenArk, shortenHash } from '../../utils/formatting'
import { MultimodalQuarantinePanel } from './MultimodalQuarantinePanel'

interface StewardGovernancePanelsProps {
  editionReadyVersion: number
  stewardship?: StewardshipHeaders
  onInspectArk: (arkId: string) => void
}

const WORKER_JOB_OPTIONS: ReadonlyArray<{
  jobType: string
  label: string
  minRole: 'STEWARD' | 'ADMIN'
  defaultPayload: string
}> = [
  {
    jobType: 'prioritize_research_tasks',
    label: 'prioritize_research_tasks (EPIG Scan — STEWARD)',
    minRole: 'STEWARD',
    defaultPayload: '{"persist": true}',
  },
  {
    jobType: 'extract_source_candidates',
    label: 'extract_source_candidates (OCR Candidate Extraction — STEWARD)',
    minRole: 'STEWARD',
    defaultPayload: '{}',
  },
  {
    jobType: 'analytical_run',
    label: 'analytical_run (Declarative AST Run — STEWARD)',
    minRole: 'STEWARD',
    defaultPayload: '{}',
  },
  {
    jobType: 'harmonize_spatial_crosswalk',
    label: 'harmonize_spatial_crosswalk (Boundary Crosswalk — STEWARD)',
    minRole: 'STEWARD',
    defaultPayload: '{}',
  },
  {
    jobType: 'materialize_catalog_intelligence',
    label: 'materialize_catalog_intelligence (Catalog Analyses — ADMIN)',
    minRole: 'ADMIN',
    defaultPayload: '{"execute_bundled_manifests": false}',
  },
  {
    jobType: 'ingest_batch_manifest',
    label: 'ingest_batch_manifest (Bundled YAML Manifest — ADMIN)',
    minRole: 'ADMIN',
    defaultPayload: '{"bundled_manifest": "all", "dry_run": true}',
  },
  {
    jobType: 'run_verified_backup',
    label: 'run_verified_backup (Verified DB + CAS Backup — ADMIN)',
    minRole: 'ADMIN',
    defaultPayload: '{}',
  },
  {
    jobType: 'export_archival_edition',
    label: 'export_archival_edition (30-Year Pet-Rock Export — ADMIN)',
    minRole: 'ADMIN',
    defaultPayload: '{}',
  },
  {
    jobType: 'seed_curated_corpus',
    label: 'seed_curated_corpus (Foundational Public-Domain Corpus — ADMIN)',
    minRole: 'ADMIN',
    defaultPayload: '{}',
  },
]

function generateRandomEd25519Hex(): string {
  const bytes = new Uint8Array(32)
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = (i * 37 + 19) & 0xff
    }
  }
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

export function StewardGovernancePanels({
  editionReadyVersion,
  stewardship,
  onInspectArk,
}: StewardGovernancePanelsProps) {
  const [authMe, setAuthMe] = useState<AuthMeResponse | null>(null)
  const [devActorId, setDevActorId] = useState<string>('local_steward')
  const [devRole, setDevRole] = useState<'STEWARD' | 'ADMIN'>('STEWARD')
  const [authNotice, setAuthNotice] = useState<{
    kind: 'success' | 'error'
    text: string
  } | null>(null)

  const [auditEvents, setAuditEvents] = useState<GovernanceAuditEventItem[]>([])
  const [auditVerification, setAuditVerification] =
    useState<AuditChainVerifyResponse | null>(null)
  const [stewards, setStewards] = useState<StewardIdentityItem[]>([])
  const [includeRevoked, setIncludeRevoked] = useState<boolean>(false)

  // Key registration & revocation state
  const [newStewardActorId, setNewStewardActorId] = useState<string>('')
  const [newStewardDisplayLabel, setNewStewardDisplayLabel] =
    useState<string>('')
  const [newStewardKeyHex, setNewStewardKeyHex] = useState<string>(
    '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
  )
  const [newStewardMode, setNewStewardMode] = useState<
    'PSEUDONYMOUS_STEWARD_KEY' | 'ORCID_VERIFIED' | 'INSTITUTIONAL_ROLE'
  >('PSEUDONYMOUS_STEWARD_KEY')
  const [newStewardOrcid, setNewStewardOrcid] = useState<string>('')
  const [newStewardRoles, setNewStewardRoles] = useState<string>(
    'archival_reviewer',
  )
  const [newStewardInstitution, setNewStewardInstitution] =
    useState<string>('')
  const [revokingActorId, setRevokingActorId] = useState<string | null>(null)
  const [revokeReason, setRevokeReason] = useState<string>(
    'Scheduled steward key rotation.',
  )
  const [stewardKeyNotice, setStewardKeyNotice] = useState<{
    kind: 'success' | 'error'
    text: string
  } | null>(null)

  // Community TK/BC Stewardship Policies state
  const [policies, setPolicies] = useState<StewardshipPolicyItem[]>([])
  const [policySlug, setPolicySlug] = useState<string>('')
  const [policyName, setPolicyName] = useState<string>('')
  const [policyAccessLevel, setPolicyAccessLevel] = useState<
    StewardshipPolicyItem['access_level']
  >('ATTRIBUTION_AND_WARNING_REQUIRED')
  const [policyTraumaGate, setPolicyTraumaGate] = useState<boolean>(false)
  const [policyForbidGenAi, setPolicyForbidGenAi] = useState<boolean>(true)
  const [policyAttribution, setPolicyAttribution] = useState<string>('')
  const [policyNotice, setPolicyNotice] = useState<{
    kind: 'success' | 'error'
    text: string
  } | null>(null)

  // Manifests & Durable Background Jobs state
  const [manifests, setManifests] = useState<BundledManifestItem[]>([])
  const [manifestDryRun, setManifestDryRun] = useState<boolean>(true)
  const [manifestReceipt, setManifestReceipt] =
    useState<ExecuteManifestResponse | null>(null)
  const [fullCatalogReceipt, setFullCatalogReceipt] =
    useState<SeedFullCatalogResponse | null>(null)
  const [opsNotice, setOpsNotice] = useState<{
    kind: 'success' | 'error'
    text: string
  } | null>(null)

  const [jobs, setJobs] = useState<DurableJobItem[]>([])
  const [selectedJobDetail, setSelectedJobDetail] =
    useState<DurableJobItem | null>(null)
  const [enqueueJobType, setEnqueueJobType] = useState<string>(
    'prioritize_research_tasks',
  )
  const [enqueueJobPayload, setEnqueueJobPayload] = useState<string>(
    '{"persist": true}',
  )
  const [busyAction, setBusyAction] = useState<string | null>(null)

  const loadGovernanceTelemetry = useCallback(
    async (withRevoked: boolean) => {
      const [meRes, chainRes, stewardsRes, policiesRes, manifestsRes, jobsRes] =
        await Promise.all([
          sonderanceApi.getAuthMe().catch(() => null),
          sonderanceApi.listAuditChain(30).catch(() => ({
            count: 0,
            offset: 0,
            limit: 30,
            items: [],
          })),
          sonderanceApi.listStewards(withRevoked).catch(() => ({
            count: 0,
            items: [],
          })),
          sonderanceApi.listStewardshipPolicies().catch(() => ({
            count: 0,
            items: [],
          })),
          sonderanceApi.listIngestionManifests().catch(() => ({
            count: 0,
            items: [],
          })),
          sonderanceApi.listJobs(undefined, 20).catch(() => ({
            count: 0,
            items: [],
          })),
        ])
      return {
        meRes,
        chainRes,
        stewardsRes,
        policiesRes,
        manifestsRes,
        jobsRes,
      }
    },
    [],
  )

  const refreshGovernanceState = useCallback(
    async (withRevoked: boolean) => {
      const res = await loadGovernanceTelemetry(withRevoked)
      setAuthMe(res.meRes)
      setAuditEvents(res.chainRes.items)
      setStewards(res.stewardsRes.items)
      setPolicies(res.policiesRes.items)
      setManifests(res.manifestsRes.items)
      setJobs(res.jobsRes.items)
    },
    [loadGovernanceTelemetry],
  )

  useEffect(() => {
    let cancelled = false
    void loadGovernanceTelemetry(includeRevoked).then((res) => {
      if (cancelled) return
      setAuthMe(res.meRes)
      setAuditEvents(res.chainRes.items)
      setStewards(res.stewardsRes.items)
      setPolicies(res.policiesRes.items)
      setManifests(res.manifestsRes.items)
      setJobs(res.jobsRes.items)
    })
    return () => {
      cancelled = true
    }
  }, [editionReadyVersion, includeRevoked, loadGovernanceTelemetry])

  const handleStartDevSession = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusyAction('dev-session')
    setAuthNotice(null)
    try {
      const res = await sonderanceApi.startDevStewardSession(
        devActorId.trim() || 'local_steward',
        devRole,
      )
      const me = await sonderanceApi.getAuthMe().catch(() => null)
      setAuthMe(me)
      setAuthNotice({
        kind: 'success',
        text: `Signed in local steward session as ${res.principal.actor_id} (${res.principal.role}).`,
      })
    } catch (err: unknown) {
      setAuthNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Unable to start local steward session.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleStartOrcidLogin = async () => {
    setBusyAction('orcid-login')
    setAuthNotice(null)
    try {
      const res = await sonderanceApi.startOrcidLogin()
      setAuthNotice({
        kind: 'success',
        text: `ORCID OAuth 2.0 PKCE (${res.pkce_method}) flow initialized. Redirect target: ${res.authorize_url}`,
      })
    } catch (err: unknown) {
      setAuthNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'ORCID OAuth login is not configured on this instance.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleLogout = async () => {
    setBusyAction('logout')
    setAuthNotice(null)
    try {
      await sonderanceApi.logout()
      const me = await sonderanceApi.getAuthMe().catch(() => null)
      setAuthMe(me)
      setAuthNotice({
        kind: 'success',
        text: 'Cleared active steward session cookie.',
      })
    } catch (err: unknown) {
      setAuthNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Logout failed.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleVerifyAuditChain = async () => {
    setBusyAction('verify-chain')
    try {
      const report = await sonderanceApi.verifyAuditChain()
      setAuditVerification(report)
    } finally {
      setBusyAction(null)
    }
  }

  const handleRegisterSteward = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusyAction('register-steward')
    setStewardKeyNotice(null)
    try {
      const created = await sonderanceApi.registerStewardIdentity({
        actor_id: newStewardActorId.trim(),
        display_label: newStewardDisplayLabel.trim(),
        ed25519_public_key_hex: newStewardKeyHex.trim().toLowerCase(),
        attestation_mode: newStewardMode,
        orcid_id: newStewardOrcid.trim() || null,
        orcid_verified:
          newStewardMode === 'ORCID_VERIFIED' &&
          newStewardOrcid.trim().length > 0,
        roles: newStewardRoles
          .split(',')
          .map((r) => r.trim())
          .filter(Boolean),
        affiliation_institution: newStewardInstitution.trim() || null,
      })
      setStewardKeyNotice({
        kind: 'success',
        text: `Registered Ed25519 steward key for ${created.actor_id} (fingerprint ${shortenHash(created.key_fingerprint_sha256 ?? '', 12)}).`,
      })
      setNewStewardActorId('')
      setNewStewardDisplayLabel('')
      await refreshGovernanceState(includeRevoked)
    } catch (err: unknown) {
      setStewardKeyNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Steward key registration failed.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleRevokeSteward = async (actorId: string) => {
    setBusyAction(`revoke-${actorId}`)
    setStewardKeyNotice(null)
    try {
      const out = await sonderanceApi.revokeStewardIdentity(actorId, {
        reason: revokeReason.trim() || 'Administrative key revocation',
        revoked_by: authMe?.actor_id || 'local_admin',
      })
      setStewardKeyNotice({
        kind: 'success',
        text: `Revoked steward key for ${out.actor_id} (${out.revocation_reason ?? 'revoked'}).`,
      })
      setRevokingActorId(null)
      await refreshGovernanceState(true)
      setIncludeRevoked(true)
    } catch (err: unknown) {
      setStewardKeyNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Steward key revocation failed.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleCreatePolicy = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusyAction('create-policy')
    setPolicyNotice(null)
    try {
      const created = await sonderanceApi.createStewardshipPolicy({
        community_slug: policySlug.trim(),
        community_name: policyName.trim(),
        access_level: policyAccessLevel,
        require_trauma_content_gate: policyTraumaGate,
        forbid_generative_training: policyForbidGenAi,
        required_attribution_notice: policyAttribution.trim() || null,
      })
      setPolicyNotice({
        kind: 'success',
        text: `Created TK/BC stewardship policy for ${created.community_slug} (${created.access_level}).`,
      })
      setPolicySlug('')
      setPolicyName('')
      setPolicyAttribution('')
      await refreshGovernanceState(includeRevoked)
    } catch (err: unknown) {
      setPolicyNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Unable to create community stewardship policy.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleExecuteManifest = async (slug: string) => {
    setBusyAction(`manifest-${slug}`)
    setOpsNotice(null)
    setFullCatalogReceipt(null)
    try {
      const res = await sonderanceApi.executeBatchManifest({
        bundled_manifest: slug,
        resume: true,
        dry_run: manifestDryRun,
      })
      setManifestReceipt(res)
      setOpsNotice({
        kind: 'success',
        text: `Executed ${slug} (${res.dry_run ? 'dry-run' : 'live'}): ${res.ingested_count} ingested, ${res.skipped_idempotent_count} skipped idempotently, ${res.quarantined_count} quarantined.`,
      })
    } catch (err: unknown) {
      setOpsNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Manifest execution failed.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleSeedFullCatalog = async () => {
    setBusyAction('seed-full-catalog')
    setOpsNotice(null)
    setManifestReceipt(null)
    try {
      const res = await sonderanceApi.seedFullCatalog({
        include_curated: true,
        mint_snapshot: true,
      })
      setFullCatalogReceipt(res)
      setOpsNotice({
        kind: 'success',
        text: `Full-catalog refresh completed across ${res.manifests_executed_count} manifests (${res.manifest_items_ingested} ingested, ${res.manifest_items_skipped} idempotent, ${res.fts_indexed_count} FTS docs indexed).`,
      })
      await refreshGovernanceState(includeRevoked)
    } catch (err: unknown) {
      setOpsNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Full-catalog refresh failed.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleEnqueueJob = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusyAction('enqueue-job')
    setOpsNotice(null)
    try {
      let parsedPayload: Record<string, unknown> = {}
      if (enqueueJobPayload.trim()) {
        parsedPayload = JSON.parse(enqueueJobPayload) as Record<string, unknown>
      }
      const created = await sonderanceApi.enqueueJob({
        job_type: enqueueJobType,
        payload: parsedPayload,
      })
      setOpsNotice({
        kind: 'success',
        text: `Enqueued durable background job ${created.id.slice(0, 8)} (${created.job_type} -> ${created.status}).`,
      })
      const listRes = await sonderanceApi.listJobs(undefined, 20)
      setJobs(listRes.items)
    } catch (err: unknown) {
      setOpsNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : err instanceof Error
              ? err.message
              : 'Unable to enqueue durable job.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleRefreshJob = async (jobId: string) => {
    setBusyAction(`job-${jobId}`)
    try {
      const [detail, listRes] = await Promise.all([
        sonderanceApi.getJob(jobId),
        sonderanceApi.listJobs(undefined, 20),
      ])
      setSelectedJobDetail(detail)
      setJobs(listRes.items)
    } finally {
      setBusyAction(null)
    }
  }

  const handleCancelJob = async (jobId: string) => {
    setBusyAction(`cancel-${jobId}`)
    setOpsNotice(null)
    try {
      await sonderanceApi.cancelJob(jobId)
      const [detail, listRes] = await Promise.all([
        sonderanceApi.getJob(jobId).catch(() => null),
        sonderanceApi.listJobs(undefined, 20),
      ])
      if (detail) setSelectedJobDetail(detail)
      setJobs(listRes.items)
    } catch (err: unknown) {
      setOpsNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Unable to cancel job.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const isEnforced = authMe?.effective_auth_mode === 'enforced'
  const activeRole = authMe?.role ?? 'PUBLIC_READER'
  const canStewardWrite =
    !isEnforced || activeRole === 'STEWARD' || activeRole === 'ADMIN'
  const canAdminWrite = !isEnforced || activeRole === 'ADMIN'

  const selectedJobSpec =
    WORKER_JOB_OPTIONS.find((j) => j.jobType === enqueueJobType) ??
    WORKER_JOB_OPTIONS[0]
  const canEnqueueSelectedJob =
    selectedJobSpec.minRole === 'ADMIN' ? canAdminWrite : canStewardWrite

  return (
    <>
      {/* Session & ORCID Identity Status Panel */}
      <div className="folio-panel" data-testid="auth-session-panel">
        <div className="folio-header-row">
          <div>
            <h2 style={{ margin: 0, fontWeight: 400 }}>
              Steward Session &amp; ORCID Identity Status
            </h2>
            <div className="chart-subtitle">
              Live principal state from /api/v1/auth/me with fail-closed PKCE S256 ORCID OAuth and local development steward mode
            </div>
          </div>
          <span className="epistemic-tag status-prussian">
            Mode: {authMe?.effective_auth_mode ?? 'open_local'}
          </span>
        </div>

        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.6rem',
            alignItems: 'center',
            marginBottom: '0.8rem',
          }}
        >
          <span className="epistemic-tag">
            Principal: {authMe?.actor_id ?? 'anonymous'}
          </span>
          <span
            className={
              activeRole === 'ADMIN'
                ? 'epistemic-tag status-corroborated'
                : activeRole === 'STEWARD'
                  ? 'epistemic-tag status-prussian'
                  : 'epistemic-tag'
            }
            data-testid="active-principal-role"
          >
            Role: {activeRole}
          </span>
          <span className="epistemic-tag">
            Auth Method: {authMe?.auth_method ?? 'local_open'}
          </span>
          {authMe?.orcid_id && (
            <span className="epistemic-tag status-prussian">
              ORCID: {authMe.orcid_id}
            </span>
          )}
        </div>

        {authNotice && (
          <div
            className={
              authNotice.kind === 'success'
                ? 'structured-alert is-success'
                : 'structured-alert'
            }
            role="alert"
            style={{ marginBottom: '0.75rem' }}
          >
            {authNotice.text}
          </div>
        )}

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', alignItems: 'end' }}>
          {authMe?.orcid_oauth_configured && (
            <button
              type="button"
              id="orcid-oauth-login-btn"
              data-testid="orcid-login-btn"
              className="btn btn-primary btn-compact"
              disabled={busyAction !== null}
              onClick={() => void handleStartOrcidLogin()}
            >
              Sign in with ORCID (PKCE S256)
            </button>
          )}

          {authMe?.dev_steward_session_available && (
            <form
              onSubmit={(e) => void handleStartDevSession(e)}
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '0.5rem',
                alignItems: 'end',
              }}
            >
              <label className="field-label" htmlFor="dev-steward-actor-input">
                <span>Local Steward Actor ID</span>
                <input
                  id="dev-steward-actor-input"
                  type="text"
                  value={devActorId}
                  onChange={(e) => setDevActorId(e.target.value)}
                />
              </label>
              <label className="field-label" htmlFor="dev-steward-role-select">
                <span>Role</span>
                <select
                  id="dev-steward-role-select"
                  value={devRole}
                  onChange={(e) =>
                    setDevRole(e.target.value as 'STEWARD' | 'ADMIN')
                  }
                >
                  <option value="STEWARD">STEWARD</option>
                  <option value="ADMIN">ADMIN</option>
                </select>
              </label>
              <button
                type="submit"
                id="start-dev-steward-session-btn"
                data-testid="start-dev-session-btn"
                className="btn btn-primary btn-compact"
                disabled={busyAction !== null}
              >
                Start Local Steward Session
              </button>
            </form>
          )}

          {authMe &&
            (authMe.auth_method === 'dev_steward_session' ||
              authMe.auth_method === 'orcid_session_cookie') && (
              <button
                type="button"
                id="steward-logout-btn"
                className="btn btn-compact"
                disabled={busyAction !== null}
                onClick={() => void handleLogout()}
              >
                Sign Out Session
              </button>
            )}
        </div>
      </div>

      {/* Ed25519 Cryptographic Audit-Chain Verifier & Steward Identity Key Lifecycle Roster */}
      <div className="two-col-grid">
        <div className="folio-panel" data-testid="audit-chain-panel">
          <div className="folio-header-row">
            <div>
              <h2 style={{ margin: 0, fontWeight: 400 }}>
                Ed25519 Governance Audit Chain ({auditEvents.length})
              </h2>
              <div className="chart-subtitle">
                Tamper-evident hash-linked ledger of revisions, adjudications, and steward key events
              </div>
            </div>
            <button
              type="button"
              id="verify-audit-chain-btn"
              data-testid="verify-audit-chain-btn"
              className="btn btn-oxblood btn-compact"
              disabled={busyAction !== null}
              onClick={() => void handleVerifyAuditChain()}
            >
              Verify Hash Chain
            </button>
          </div>

          {auditVerification && (
            <div
              className={
                auditVerification.is_valid
                  ? 'structured-alert is-success'
                  : 'structured-alert'
              }
              data-testid="audit-chain-verification-result"
              style={{ marginBottom: '0.8rem' }}
            >
              <strong>
                {auditVerification.is_valid
                  ? `Ed25519 Audit Chain Verified (${auditVerification.checked_event_count} events intact)`
                  : `Audit Chain Integrity Failure at sequence #${auditVerification.first_broken_sequence}`}
              </strong>
              {auditVerification.head_event_sha256 && (
                <div className="mono" style={{ fontSize: '0.73rem', marginTop: '0.2rem' }}>
                  head_event_sha256: {shortenHash(auditVerification.head_event_sha256, 20)}
                </div>
              )}
              {auditVerification.violation_detail && (
                <div style={{ fontSize: '0.8rem', marginTop: '0.2rem' }}>
                  {auditVerification.violation_detail}
                </div>
              )}
            </div>
          )}

          {auditEvents.length === 0 ? (
            <p style={{ fontSize: '0.86rem', color: 'var(--grey)', margin: 0 }}>
              No governance audit events recorded yet. Submit a review, adjudicate a contribution, or register a steward key to append signed chain links.
            </p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <th>Seq</th>
                    <th>Event &amp; Actor</th>
                    <th>Mode</th>
                    <th>Hash</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEvents.slice(-10).reverse().map((ev) => (
                    <tr key={ev.id}>
                      <td className="mono">#{ev.sequence_number}</td>
                      <td>
                        <div>{ev.event_type}</div>
                        <div className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                          {ev.actor_id}
                          {ev.target_ark_id && (
                            <>
                              {' '}
                              <button
                                type="button"
                                className="citation-badge"
                                onClick={() => onInspectArk(ev.target_ark_id!)}
                              >
                                {shortenArk(ev.target_ark_id)}
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: '0.72rem' }}>
                        {ev.attestation_mode}
                      </td>
                      <td className="mono" style={{ fontSize: '0.72rem' }}>
                        {shortenHash(ev.event_sha256, 10)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Registered Steward Identity Roster + Key Registration / Revocation */}
        <div className="folio-panel" data-testid="steward-roster-panel">
          <div className="folio-header-row">
            <div>
              <h2 style={{ margin: 0, fontWeight: 400 }}>
                Steward Identity &amp; Key Lifecycle ({stewards.length})
              </h2>
              <div className="chart-subtitle">
                Ed25519 key fingerprints, ORCID attestations, and Admin key registration / revocation
              </div>
            </div>
            <label
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '0.35rem',
                fontSize: '0.78rem',
                color: 'var(--grey)',
              }}
            >
              <input
                type="checkbox"
                checked={includeRevoked}
                onChange={(e) => setIncludeRevoked(e.target.checked)}
              />
              <span>Include revoked</span>
            </label>
          </div>

          {stewardKeyNotice && (
            <div
              className={
                stewardKeyNotice.kind === 'success'
                  ? 'structured-alert is-success'
                  : 'structured-alert'
              }
              data-testid="steward-key-notice"
              role="alert"
              style={{ marginBottom: '0.75rem' }}
            >
              {stewardKeyNotice.text}
            </div>
          )}

          {stewards.length === 0 ? (
            <p style={{ fontSize: '0.86rem', color: 'var(--grey)', marginBottom: '0.75rem' }}>
              No cryptographic steward keys registered yet on this instance.
            </p>
          ) : (
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '0.6rem',
                marginBottom: '0.85rem',
              }}
            >
              {stewards.map((st) => (
                <article
                  key={st.id}
                  className="folio-panel-subtle"
                  data-testid={`steward-card-${st.actor_id}`}
                  style={{ marginBottom: 0 }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      flexWrap: 'wrap',
                      gap: '0.35rem',
                      alignItems: 'center',
                    }}
                  >
                    <strong>{st.display_label}</strong>
                    <div style={{ display: 'flex', gap: '0.35rem', alignItems: 'center' }}>
                      <span
                        className={
                          st.revoked_at
                            ? 'epistemic-tag status-contested'
                            : 'epistemic-tag status-corroborated'
                        }
                      >
                        {st.revoked_at ? 'REVOKED' : st.attestation_mode}
                      </span>
                      {!st.revoked_at && (
                        <button
                          type="button"
                          className="btn btn-compact"
                          data-testid={`revoke-steward-open-${st.actor_id}`}
                          disabled={!canAdminWrite || busyAction !== null}
                          onClick={() =>
                            setRevokingActorId(
                              revokingActorId === st.actor_id
                                ? null
                                : st.actor_id,
                            )
                          }
                        >
                          Revoke Key
                        </button>
                      )}
                    </div>
                  </div>
                  <div
                    className="mono"
                    style={{
                      fontSize: '0.73rem',
                      color: 'var(--grey)',
                      marginTop: '0.2rem',
                    }}
                  >
                    actor: {st.actor_id}
                    {st.orcid_id ? `, ORCID: ${st.orcid_id}` : ''}
                    {st.key_fingerprint_sha256
                      ? `, key: ${shortenHash(st.key_fingerprint_sha256, 12)}`
                      : ''}
                  </div>
                  {st.revocation_reason && (
                    <div
                      style={{
                        fontSize: '0.78rem',
                        color: 'var(--signal-oxblood)',
                        marginTop: '0.2rem',
                      }}
                    >
                      Revocation reason: {st.revocation_reason}
                    </div>
                  )}
                  {st.roles.length > 0 && (
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: '0.3rem',
                        marginTop: '0.35rem',
                      }}
                    >
                      {st.roles.map((r) => (
                        <span key={r} className="epistemic-tag">
                          {r}
                        </span>
                      ))}
                    </div>
                  )}

                  {revokingActorId === st.actor_id && (
                    <div
                      style={{
                        marginTop: '0.55rem',
                        paddingTop: '0.5rem',
                        borderTop: '1px solid var(--rule-subtle)',
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: '0.45rem',
                        alignItems: 'end',
                      }}
                    >
                      <label
                        className="field-label"
                        htmlFor={`revoke-reason-${st.actor_id}`}
                        style={{ flex: '1 1 200px' }}
                      >
                        <span>Revocation Reason (Audit Chain Logged)</span>
                        <input
                          id={`revoke-reason-${st.actor_id}`}
                          type="text"
                          value={revokeReason}
                          onChange={(e) => setRevokeReason(e.target.value)}
                        />
                      </label>
                      <button
                        type="button"
                        className="btn btn-oxblood btn-compact"
                        data-testid={`confirm-revoke-${st.actor_id}`}
                        disabled={!canAdminWrite || busyAction !== null}
                        onClick={() => void handleRevokeSteward(st.actor_id)}
                      >
                        Confirm Revoke
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}

          {/* Progressive Disclosure: Register Ed25519 Steward Key (Admin-gated) */}
          <details
            data-testid="register-steward-details"
            style={{
              borderTop: '1px solid var(--rule)',
              paddingTop: '0.75rem',
            }}
          >
            <summary
              style={{
                cursor: 'pointer',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                fontSize: '0.92rem',
                fontWeight: 400,
              }}
            >
              <span>Register Ed25519 Steward Key</span>
              <span
                className={
                  canAdminWrite
                    ? 'epistemic-tag status-corroborated'
                    : 'epistemic-tag status-contested'
                }
              >
                {canAdminWrite ? 'ADMIN Enabled' : 'ADMIN Required'}
              </span>
            </summary>

            <form
              onSubmit={(e) => void handleRegisterSteward(e)}
              data-testid="register-steward-form"
              style={{ display: 'grid', gap: '0.5rem', marginTop: '0.65rem' }}
            >
              <div className="form-grid">
                <label className="field-label" htmlFor="reg-steward-actor-id">
                  <span>Steward Actor ID</span>
                  <input
                    id="reg-steward-actor-id"
                    type="text"
                    placeholder="steward_archival_01"
                    value={newStewardActorId}
                    onChange={(e) => setNewStewardActorId(e.target.value)}
                    required
                  />
                </label>
                <label className="field-label" htmlFor="reg-steward-label">
                  <span>Display Label</span>
                  <input
                    id="reg-steward-label"
                    type="text"
                    placeholder="Dr. Mei-Ling Zhou"
                    value={newStewardDisplayLabel}
                    onChange={(e) => setNewStewardDisplayLabel(e.target.value)}
                    required
                  />
                </label>
              </div>
              <label className="field-label" htmlFor="reg-steward-pubkey">
                <span>Ed25519 Public Key (64 lowercase hex characters)</span>
                <div style={{ display: 'flex', gap: '0.4rem' }}>
                  <input
                    id="reg-steward-pubkey"
                    type="text"
                    className="mono"
                    minLength={64}
                    maxLength={64}
                    value={newStewardKeyHex}
                    onChange={(e) => setNewStewardKeyHex(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="btn btn-compact"
                    onClick={() =>
                      setNewStewardKeyHex(generateRandomEd25519Hex())
                    }
                  >
                    Generate Hex
                  </button>
                </div>
              </label>
              <div className="form-grid">
                <label className="field-label" htmlFor="reg-steward-mode">
                  <span>Attestation Mode</span>
                  <select
                    id="reg-steward-mode"
                    value={newStewardMode}
                    onChange={(e) =>
                      setNewStewardMode(
                        e.target.value as
                          | 'PSEUDONYMOUS_STEWARD_KEY'
                          | 'ORCID_VERIFIED'
                          | 'INSTITUTIONAL_ROLE',
                      )
                    }
                  >
                    <option value="PSEUDONYMOUS_STEWARD_KEY">
                      PSEUDONYMOUS_STEWARD_KEY
                    </option>
                    <option value="ORCID_VERIFIED">ORCID_VERIFIED</option>
                    <option value="INSTITUTIONAL_ROLE">INSTITUTIONAL_ROLE</option>
                  </select>
                </label>
                <label className="field-label" htmlFor="reg-steward-orcid">
                  <span>ORCID iD (optional)</span>
                  <input
                    id="reg-steward-orcid"
                    type="text"
                    placeholder="0000-0002-1825-0097"
                    value={newStewardOrcid}
                    onChange={(e) => setNewStewardOrcid(e.target.value)}
                  />
                </label>
              </div>
              <div className="form-grid">
                <label className="field-label" htmlFor="reg-steward-roles">
                  <span>Roles (comma-separated)</span>
                  <input
                    id="reg-steward-roles"
                    type="text"
                    value={newStewardRoles}
                    onChange={(e) => setNewStewardRoles(e.target.value)}
                  />
                </label>
                <label className="field-label" htmlFor="reg-steward-inst">
                  <span>Institutional Affiliation</span>
                  <input
                    id="reg-steward-inst"
                    type="text"
                    value={newStewardInstitution}
                    onChange={(e) => setNewStewardInstitution(e.target.value)}
                  />
                </label>
              </div>
              <button
                type="submit"
                data-testid="register-steward-submit-btn"
                className="btn btn-primary btn-compact"
                disabled={!canAdminWrite || busyAction !== null}
              >
                Register Ed25519 Steward Identity
              </button>
            </form>
          </details>
        </div>
      </div>

      {/* Progressive Disclosure: Bundled Ingestion Manifests (11), Full-Catalog Refresh & Durable Jobs */}
      <details
        className="folio-panel"
        data-testid="manifests-jobs-panel"
        style={{ cursor: 'default' }}
      >
        <summary
          style={{
            cursor: 'pointer',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '0.5rem',
            fontWeight: 400,
            fontSize: '1.05rem',
          }}
        >
          <span>
            Offline Corpus Ingestion Manifests ({manifests.length}) &amp; Durable Background Jobs ({jobs.length})
          </span>
          <span
            className={
              canAdminWrite
                ? 'epistemic-tag status-corroborated'
                : canStewardWrite
                  ? 'epistemic-tag status-prussian'
                  : 'epistemic-tag status-contested'
            }
          >
            {canAdminWrite
              ? 'ADMIN Full Ops Enabled'
              : canStewardWrite
                ? 'STEWARD Job Enqueue Only (Manifests require ADMIN)'
                : 'Read-Only Role'}
          </span>
        </summary>

        <div style={{ marginTop: '0.9rem' }}>
          {opsNotice && (
            <div
              className={
                opsNotice.kind === 'success'
                  ? 'structured-alert is-success'
                  : 'structured-alert'
              }
              data-testid="steward-ops-notice"
              role="alert"
              style={{ marginBottom: '0.85rem' }}
            >
              {opsNotice.text}
            </div>
          )}

          <div className="two-col-grid">
            {/* Left: Bundled Manifests Execution + Full-Catalog Refresh */}
            <div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '0.5rem',
                  marginBottom: '0.55rem',
                }}
              >
                <h3 style={{ margin: 0, fontWeight: 400 }}>
                  Bundled Deterministic YAML Manifests
                </h3>
                <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
                  <label
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '0.35rem',
                      fontSize: '0.8rem',
                    }}
                  >
                    <input
                      type="checkbox"
                      data-testid="manifest-dry-run-toggle"
                      checked={manifestDryRun}
                      onChange={(e) => setManifestDryRun(e.target.checked)}
                    />
                    <span>Dry-run mode</span>
                  </label>
                  <button
                    type="button"
                    data-testid="seed-full-catalog-btn"
                    className="btn btn-primary btn-compact"
                    disabled={!canAdminWrite || busyAction !== null}
                    onClick={() => void handleSeedFullCatalog()}
                  >
                    Full-Catalog Refresh
                  </button>
                </div>
              </div>

              {manifestReceipt && (
                <div
                  className="folio-panel-subtle"
                  data-testid="manifest-execution-receipt"
                  style={{ marginBottom: '0.65rem', fontSize: '0.8rem' }}
                >
                  <strong>
                    Manifest Receipt ({manifestReceipt.manifest_slug ?? manifestReceipt.mode}):
                  </strong>{' '}
                  <code>{manifestReceipt.dry_run ? 'DRY_RUN' : 'COMMITTED'}</code> | total{' '}
                  {manifestReceipt.total_items}, ingested {manifestReceipt.ingested_count},
                  skipped {manifestReceipt.skipped_idempotent_count}, quarantined{' '}
                  {manifestReceipt.quarantined_count}
                </div>
              )}

              {fullCatalogReceipt && (
                <div
                  className="folio-panel-subtle"
                  data-testid="full-catalog-receipt"
                  style={{ marginBottom: '0.65rem', fontSize: '0.8rem' }}
                >
                  <strong>Full-Catalog Refresh Receipt:</strong>{' '}
                  {fullCatalogReceipt.manifests_executed_count} manifests,{' '}
                  {fullCatalogReceipt.analytical_runs_created} new runs,{' '}
                  {fullCatalogReceipt.forecasts_created} new forecasts,{' '}
                  {fullCatalogReceipt.fts_indexed_count} FTS docs indexed.
                </div>
              )}

              {manifests.length === 0 ? (
                <p style={{ fontSize: '0.84rem', color: 'var(--grey)' }}>
                  No manifests returned by /api/v1/ingestion/manifests.
                </p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Manifest</th>
                        <th>Inventory</th>
                        <th>Action (ADMIN)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {manifests.map((m) => {
                        const summaryParts = Object.entries(m.counts)
                          .filter(([, count]) => count > 0)
                          .map(([k, count]) => `${count} ${k.replace(/_/g, ' ')}`)
                        return (
                          <tr key={m.manifest_slug}>
                            <td>
                              <div style={{ fontWeight: 500 }}>{m.title}</div>
                              <div className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                                {m.manifest_slug} (v{m.manifest_version})
                              </div>
                            </td>
                            <td style={{ fontSize: '0.76rem', color: 'var(--ink-secondary)' }}>
                              {summaryParts.join(', ') || '0 items'}
                            </td>
                            <td>
                              <button
                                type="button"
                                className="btn btn-compact"
                                data-testid={`execute-manifest-${m.manifest_slug}`}
                                disabled={!canAdminWrite || busyAction !== null}
                                onClick={() =>
                                  void handleExecuteManifest(m.manifest_slug)
                                }
                              >
                                {manifestDryRun ? 'Dry-Run' : 'Execute'}
                              </button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Right: Enqueue Durable Job + Inspect/Cancel Queue */}
            <div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '0.5rem',
                  marginBottom: '0.5rem',
                }}
              >
                <h3 style={{ margin: 0, fontWeight: 400 }}>
                  Durable Background Worker Jobs
                </h3>
                <button
                  type="button"
                  className="btn btn-compact"
                  onClick={() =>
                    void sonderanceApi
                      .listJobs(undefined, 20)
                      .then((res) => setJobs(res.items))
                      .catch(() => {})
                  }
                >
                  Refresh Queue
                </button>
              </div>

              <form
                onSubmit={(e) => void handleEnqueueJob(e)}
                data-testid="enqueue-job-form"
                className="folio-panel-subtle"
                style={{
                  display: 'grid',
                  gap: '0.5rem',
                  marginBottom: '0.75rem',
                }}
              >
                <label className="field-label" htmlFor="enqueue-job-type-select">
                  <span>Enqueue Durable Worker Job (/api/v1/jobs)</span>
                  <select
                    id="enqueue-job-type-select"
                    data-testid="enqueue-job-type-select"
                    value={enqueueJobType}
                    onChange={(e) => {
                      const nextType = e.target.value
                      setEnqueueJobType(nextType)
                      const found = WORKER_JOB_OPTIONS.find(
                        (j) => j.jobType === nextType,
                      )
                      if (found) setEnqueueJobPayload(found.defaultPayload)
                    }}
                  >
                    {WORKER_JOB_OPTIONS.map((opt) => (
                      <option key={opt.jobType} value={opt.jobType}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field-label" htmlFor="enqueue-job-payload-input">
                  <span>JSON Job Payload</span>
                  <input
                    id="enqueue-job-payload-input"
                    type="text"
                    className="mono"
                    value={enqueueJobPayload}
                    onChange={(e) => setEnqueueJobPayload(e.target.value)}
                  />
                </label>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                  <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)' }}>
                    Minimum role: {selectedJobSpec.minRole}
                  </span>
                  <button
                    type="submit"
                    data-testid="enqueue-job-submit-btn"
                    className="btn btn-primary btn-compact"
                    disabled={!canEnqueueSelectedJob || busyAction !== null}
                  >
                    Enqueue Background Job
                  </button>
                </div>
              </form>

              {jobs.length === 0 ? (
                <p style={{ fontSize: '0.84rem', color: 'var(--grey)' }}>
                  No durable jobs queued yet. Background ingestion, materialization, and archival export jobs appear here.
                </p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                  {jobs.map((job) => (
                    <article
                      key={job.id}
                      className="folio-panel-subtle"
                      style={{ marginBottom: 0 }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          flexWrap: 'wrap',
                          gap: '0.35rem',
                        }}
                      >
                        <span className="mono" style={{ fontSize: '0.78rem', fontWeight: 500 }}>
                          {job.job_type}
                        </span>
                        <span className="epistemic-tag">
                          {job.status} ({job.progress_pct}%)
                        </span>
                      </div>
                      {job.progress_message && (
                        <div style={{ fontSize: '0.8rem', color: 'var(--grey)', marginTop: '0.2rem' }}>
                          {job.progress_message}
                        </div>
                      )}
                      <div style={{ display: 'flex', gap: '0.4rem', marginTop: '0.45rem' }}>
                        <button
                          type="button"
                          className="btn btn-compact"
                          disabled={busyAction !== null}
                          onClick={() => void handleRefreshJob(job.id)}
                        >
                          Inspect Job
                        </button>
                        {canAdminWrite &&
                          (job.status === 'QUEUED' || job.status === 'RUNNING') && (
                            <button
                              type="button"
                              className="btn btn-compact"
                              disabled={busyAction !== null}
                              onClick={() => void handleCancelJob(job.id)}
                            >
                              Cancel
                            </button>
                          )}
                      </div>
                    </article>
                  ))}
                </div>
              )}

              {selectedJobDetail && (
                <div
                  className="folio-panel-subtle"
                  style={{ marginTop: '0.75rem', marginBottom: 0 }}
                  data-testid="selected-job-detail"
                >
                  <div className="mono" style={{ fontSize: '0.74rem' }}>
                    Job {selectedJobDetail.id.slice(0, 8)} — {selectedJobDetail.job_type} [{selectedJobDetail.status}, {selectedJobDetail.progress_pct}%]
                  </div>
                  {selectedJobDetail.error_message && (
                    <div style={{ color: 'var(--signal-oxblood)', fontSize: '0.8rem', marginTop: '0.25rem' }}>
                      {selectedJobDetail.error_message}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </details>

      {/* Progressive Disclosure: Community TK/BC Stewardship Policies */}
      <details
        className="folio-panel"
        data-testid="stewardship-policies-panel"
        style={{ cursor: 'default' }}
      >
        <summary
          style={{
            cursor: 'pointer',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '0.5rem',
            fontWeight: 400,
            fontSize: '1.05rem',
          }}
        >
          <span>
            Community TK/BC Stewardship Policies ({policies.length})
          </span>
          <span
            className={
              canAdminWrite
                ? 'epistemic-tag status-corroborated'
                : 'epistemic-tag'
            }
          >
            Lattice-B CARE / Local Contexts Governance
          </span>
        </summary>

        <div className="two-col-grid" style={{ marginTop: '0.9rem' }}>
          <div>
            <h3 style={{ marginTop: 0, fontWeight: 400 }}>
              Active Community Governance Policies
            </h3>
            {policies.length === 0 ? (
              <p style={{ fontSize: '0.84rem', color: 'var(--grey)' }}>
                No custom community stewardship policies registered yet.
              </p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem' }}>
                {policies.map((pol) => (
                  <article
                    key={pol.id}
                    className="folio-panel-subtle"
                    data-testid={`policy-card-${pol.community_slug}`}
                    style={{ marginBottom: 0 }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        flexWrap: 'wrap',
                        gap: '0.35rem',
                      }}
                    >
                      <strong>{pol.community_name}</strong>
                      <span className="epistemic-tag status-prussian">
                        {pol.access_level}
                      </span>
                    </div>
                    <div className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)', marginTop: '0.2rem' }}>
                      slug: {pol.community_slug} | trauma gate:{' '}
                      {pol.require_trauma_content_gate ? 'required' : 'optional'} | forbid AI
                      training: {pol.forbid_generative_training ? 'yes' : 'no'}
                    </div>
                    {pol.required_attribution_notice && (
                      <p style={{ fontSize: '0.82rem', color: 'var(--ink-secondary)', margin: '0.35rem 0 0' }}>
                        {pol.required_attribution_notice}
                      </p>
                    )}
                  </article>
                ))}
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => void handleCreatePolicy(e)}
            data-testid="create-policy-form"
          >
            <h3 style={{ marginTop: 0, fontWeight: 400 }}>
              Register Community TK/BC Policy (ADMIN)
            </h3>
            {policyNotice && (
              <div
                className={
                  policyNotice.kind === 'success'
                    ? 'structured-alert is-success'
                    : 'structured-alert'
                }
                role="alert"
                style={{ marginBottom: '0.6rem' }}
              >
                {policyNotice.text}
              </div>
            )}
            <div style={{ display: 'grid', gap: '0.5rem' }}>
              <div className="form-grid">
                <label className="field-label" htmlFor="policy-slug-input">
                  <span>Community Slug</span>
                  <input
                    id="policy-slug-input"
                    type="text"
                    placeholder="shoshone_bannock_archive"
                    value={policySlug}
                    onChange={(e) => setPolicySlug(e.target.value)}
                    required
                  />
                </label>
                <label className="field-label" htmlFor="policy-name-input">
                  <span>Community Display Name</span>
                  <input
                    id="policy-name-input"
                    type="text"
                    placeholder="Shoshone-Bannock Historical Archive"
                    value={policyName}
                    onChange={(e) => setPolicyName(e.target.value)}
                    required
                  />
                </label>
              </div>
              <label className="field-label" htmlFor="policy-access-select">
                <span>Access Governance Tier</span>
                <select
                  id="policy-access-select"
                  value={policyAccessLevel}
                  onChange={(e) =>
                    setPolicyAccessLevel(
                      e.target.value as StewardshipPolicyItem['access_level'],
                    )
                  }
                >
                  <option value="PUBLIC_OPEN">PUBLIC_OPEN</option>
                  <option value="ATTRIBUTION_AND_WARNING_REQUIRED">
                    ATTRIBUTION_AND_WARNING_REQUIRED
                  </option>
                  <option value="COMMUNITY_STEWARD_GATED">
                    COMMUNITY_STEWARD_GATED
                  </option>
                  <option value="EMBARGOED_OR_SACRED">EMBARGOED_OR_SACRED</option>
                </select>
              </label>
              <label className="field-label" htmlFor="policy-attribution-input">
                <span>Required Attribution Notice</span>
                <input
                  id="policy-attribution-input"
                  type="text"
                  placeholder="Stewarded under Local Contexts TK Attribution protocol."
                  value={policyAttribution}
                  onChange={(e) => setPolicyAttribution(e.target.value)}
                />
              </label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.9rem', fontSize: '0.8rem' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
                  <input
                    type="checkbox"
                    checked={policyTraumaGate}
                    onChange={(e) => setPolicyTraumaGate(e.target.checked)}
                  />
                  <span>Require trauma content gate</span>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
                  <input
                    type="checkbox"
                    checked={policyForbidGenAi}
                    onChange={(e) => setPolicyForbidGenAi(e.target.checked)}
                  />
                  <span>Forbid generative AI training (TK Non-Commercial / CARE)</span>
                </label>
              </div>
              <button
                type="submit"
                data-testid="create-policy-submit-btn"
                className="btn btn-primary btn-compact"
                disabled={!canAdminWrite || busyAction !== null}
              >
                Register Stewardship Policy
              </button>
            </div>
          </form>
        </div>
      </details>

      {/* Progressive Disclosure: Multimodal Source Ingestion & ALTO-IIIF Quarantine Workbench */}
      <MultimodalQuarantinePanel
        editionReadyVersion={editionReadyVersion}
        stewardship={stewardship}
        canStewardWrite={canStewardWrite}
        roleLabel={activeRole}
        onInspectArk={onInspectArk}
      />
    </>
  )
}
