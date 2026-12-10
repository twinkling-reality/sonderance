import { useCallback, useEffect, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AuditChainVerifyResponse,
  AuthMeResponse,
  BundledManifestItem,
  DurableJobItem,
  GovernanceAuditEventItem,
  StewardIdentityItem,
} from '../../api/types'
import { shortenArk, shortenHash } from '../../utils/formatting'

interface StewardGovernancePanelsProps {
  editionReadyVersion: number
  onInspectArk: (arkId: string) => void
}

export function StewardGovernancePanels({
  editionReadyVersion,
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

  const [manifests, setManifests] = useState<BundledManifestItem[]>([])
  const [jobs, setJobs] = useState<DurableJobItem[]>([])
  const [selectedJobDetail, setSelectedJobDetail] =
    useState<DurableJobItem | null>(null)
  const [busyAction, setBusyAction] = useState<string | null>(null)

  const loadGovernanceTelemetry = useCallback(
    async (withRevoked: boolean) => {
      const [meRes, chainRes, stewardsRes, manifestsRes, jobsRes] =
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
          sonderanceApi.listIngestionManifests().catch(() => ({
            count: 0,
            items: [],
          })),
          sonderanceApi.listJobs(undefined, 20).catch(() => ({
            count: 0,
            items: [],
          })),
        ])
      return { meRes, chainRes, stewardsRes, manifestsRes, jobsRes }
    },
    [],
  )

  useEffect(() => {
    let cancelled = false
    void loadGovernanceTelemetry(includeRevoked).then((res) => {
      if (cancelled) return
      setAuthMe(res.meRes)
      setAuditEvents(res.chainRes.items)
      setStewards(res.stewardsRes.items)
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
    try {
      await sonderanceApi.cancelJob(jobId)
      const [detail, listRes] = await Promise.all([
        sonderanceApi.getJob(jobId).catch(() => null),
        sonderanceApi.listJobs(undefined, 20),
      ])
      if (detail) setSelectedJobDetail(detail)
      setJobs(listRes.items)
    } finally {
      setBusyAction(null)
    }
  }

  const canOperateJobs =
    !authMe ||
    authMe.effective_auth_mode !== 'enforced' ||
    authMe.role === 'ADMIN' ||
    authMe.role === 'STEWARD'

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
          <span className="epistemic-tag status-corroborated">
            Role: {authMe?.role ?? 'PUBLIC_READER'}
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

      {/* Ed25519 Cryptographic Audit-Chain Verifier & Steward Identity Roster */}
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
              No governance audit events recorded yet. Submit a review, adjudicate a contribution, or revise an assertion to append signed chain links.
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

        {/* Registered Steward Identity Roster */}
        <div className="folio-panel" data-testid="steward-roster-panel">
          <div className="folio-header-row">
            <div>
              <h2 style={{ margin: 0, fontWeight: 400 }}>
                Steward Identity Roster ({stewards.length})
              </h2>
              <div className="chart-subtitle">
                Ed25519 key fingerprints, ORCID attestations, and revocation status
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

          {stewards.length === 0 ? (
            <p style={{ fontSize: '0.86rem', color: 'var(--grey)', margin: 0 }}>
              No cryptographic steward keys registered yet on this local instance.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {stewards.map((st) => (
                <article
                  key={st.id}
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
                    <strong>{st.display_label}</strong>
                    <span
                      className={
                        st.revoked_at
                          ? 'epistemic-tag status-contested'
                          : 'epistemic-tag status-corroborated'
                      }
                    >
                      {st.revoked_at ? 'REVOKED' : st.attestation_mode}
                    </span>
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
                </article>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Progressive Disclosure: Bundled Ingestion Manifests (11) & Durable Background Jobs */}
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
            Offline Corpus Ingestion Manifests ({manifests.length}) &amp; Durable Jobs ({jobs.length})
          </span>
          <span className="epistemic-tag">
            {canOperateJobs ? 'Steward / Admin Operational View' : 'Read-Only Role'}
          </span>
        </summary>

        <div className="two-col-grid" style={{ marginTop: '1rem' }}>
          <div>
            <h3 style={{ marginTop: 0, fontWeight: 400 }}>
              Bundled Deterministic YAML Manifests
            </h3>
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
                      <th>Version</th>
                      <th>Inventory</th>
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
                              {m.manifest_slug}
                            </div>
                          </td>
                          <td className="mono" style={{ fontSize: '0.74rem' }}>
                            {m.manifest_version}
                          </td>
                          <td style={{ fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>
                            {summaryParts.join(', ') || '0 items'}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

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
                      {canOperateJobs &&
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
      </details>
    </>
  )
}
