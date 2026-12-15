import { useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  CorpusSearchHit,
  DatasetSummary,
  EntitySummary,
  ForecastRegistrationResponse,
  StewardshipHeaders,
} from '../../api/types'
import {
  QueryModality_VALUES,
  type QueryModality,
} from '../../generated/contracts'
import { shortenArk } from '../../utils/formatting'

interface CustomInquiryFormProps {
  queryText: string
  onQueryTextChange: (value: string) => void
  modalityHint: QueryModality
  onModalityHintChange: (value: QueryModality) => void
  selectedEntityId: string
  onSelectedEntityIdChange: (value: string) => void
  selectedDatasetId: string
  onSelectedDatasetIdChange: (value: string) => void
  selectedRunId: string
  onSelectedRunIdChange: (value: string) => void
  selectedForecastId: string
  onSelectedForecastIdChange: (value: string) => void
  entities: EntitySummary[]
  datasets: DatasetSummary[]
  runs: AnalyticalRunResponse[]
  forecasts: ForecastRegistrationResponse[]
  loading: boolean
  stewardship: StewardshipHeaders
  onSubmit: (e: React.FormEvent) => void
  onInspectArk: (arkId: string) => void
}

export function CustomInquiryForm({
  queryText,
  onQueryTextChange,
  modalityHint,
  onModalityHintChange,
  selectedEntityId,
  onSelectedEntityIdChange,
  selectedDatasetId,
  onSelectedDatasetIdChange,
  selectedRunId,
  onSelectedRunIdChange,
  selectedForecastId,
  onSelectedForecastIdChange,
  entities,
  datasets,
  runs,
  forecasts,
  loading,
  stewardship,
  onSubmit,
  onInspectArk,
}: CustomInquiryFormProps) {
  const [searchTerm, setSearchTerm] = useState<string>('')
  const [searching, setSearching] = useState<boolean>(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [searchHits, setSearchHits] = useState<CorpusSearchHit[] | null>(null)
  const [filteredCount, setFilteredCount] = useState<number>(0)

  const handleCorpusLookup = async () => {
    const trimmed = searchTerm.trim()
    if (!trimmed) return
    setSearching(true)
    setSearchError(null)
    try {
      const res = await sonderanceApi.searchCorpus(trimmed, 10, stewardship)
      setSearchHits(res.hits)
      setFilteredCount(res.filtered_by_stewardship_count)
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setSearchError(`${err.code}: ${err.message}`)
      } else {
        setSearchError(
          err instanceof Error ? err.message : 'Corpus search failed.',
        )
      }
    } finally {
      setSearching(false)
    }
  }

  return (
    <div
      className="folio-panel-subtle"
      data-testid="custom-inquiry-drawer"
      aria-label="Custom inquiry scope and archival corpus search"
    >
      <form
        onSubmit={onSubmit}
        aria-label="Custom UnderstandingPlan inquiry compiler"
      >
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr) auto',
            gap: '0.75rem',
            alignItems: 'end',
            marginBottom: '0.75rem',
          }}
        >
          <label className="field-label" htmlFor="understanding-query-input">
            <span>Scholarly Inquiry or Research Question</span>
            <input
              id="understanding-query-input"
              type="text"
              value={queryText}
              onChange={(e) => onQueryTextChange(e.target.value)}
              placeholder="Ask a historical, spatial, relational, contested, causal, or forecast-eligibility question…"
            />
          </label>
          <button
            type="submit"
            id="compile-understanding-btn"
            className="btn btn-primary"
            disabled={loading}
          >
            {loading ? 'Compiling…' : 'Compile Verified Plan'}
          </button>
        </div>

        <div className="form-grid">
          <label className="field-label" htmlFor="modality-hint-select">
            <span>Modality Classification</span>
            <select
              id="modality-hint-select"
              value={modalityHint}
              onChange={(e) =>
                onModalityHintChange(e.target.value as QueryModality)
              }
            >
              {QueryModality_VALUES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>

          <label className="field-label" htmlFor="focal-entity-select">
            <span>Focal Historical Entity</span>
            <select
              id="focal-entity-select"
              value={selectedEntityId}
              onChange={(e) => onSelectedEntityIdChange(e.target.value)}
            >
              <option value="">Auto-select from corpus</option>
              {entities.map((ent) => (
                <option key={ent.id} value={ent.id}>
                  {ent.canonical_label} ({ent.entity_type})
                </option>
              ))}
            </select>
          </label>

          <label className="field-label" htmlFor="focal-dataset-select">
            <span>Focal Statistical Dataset</span>
            <select
              id="focal-dataset-select"
              value={selectedDatasetId}
              onChange={(e) => onSelectedDatasetIdChange(e.target.value)}
            >
              <option value="">Auto-select Parquet panel</option>
              {datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  {ds.title} (v{ds.version})
                </option>
              ))}
            </select>
          </label>

          <label className="field-label" htmlFor="focal-run-select">
            <span>Focal Econometric Run</span>
            <select
              id="focal-run-select"
              value={selectedRunId}
              onChange={(e) => onSelectedRunIdChange(e.target.value)}
            >
              <option value="">Latest verified run</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.method_family} ({shortenArk(r.ark_id)})
                </option>
              ))}
            </select>
          </label>

          <label className="field-label" htmlFor="focal-forecast-select">
            <span>Focal Forecast Registration</span>
            <select
              id="focal-forecast-select"
              value={selectedForecastId}
              onChange={(e) => onSelectedForecastIdChange(e.target.value)}
            >
              <option value="">Latest forecast ledger</option>
              {forecasts.map((fc) => (
                <option key={fc.id} value={fc.id}>
                  {fc.eligibility_gate_passed
                    ? 'ELIGIBLE'
                    : fc.failed_gate_code}{' '}
                  — {fc.target_quantity ?? shortenArk(fc.ark_id)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </form>

      {/* Collapsible Full-Text Corpus Lookup (/api/v1/search) — strictly hidden when custom drawer is closed */}
      <div
        style={{
          marginTop: '1rem',
          paddingTop: '0.85rem',
          borderTop: '1px solid var(--border-subtle)',
        }}
        data-testid="collapsible-corpus-search-panel"
      >
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr) auto',
            gap: '0.65rem',
            alignItems: 'end',
          }}
        >
          <label className="field-label" htmlFor="corpus-hybrid-search-input">
            <span>
              Full-Text Archival Corpus Lookup (BM25 / FTS5, respects R2/R3 stewardship gate)
            </span>
            <input
              id="corpus-hybrid-search-input"
              data-testid="corpus-search-input"
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  void handleCorpusLookup()
                }
              }}
              placeholder="Search entities, assertions, primary witnesses, or statutes (e.g., Rosenwald, Chin, NIBRS)…"
            />
          </label>
          <button
            type="button"
            id="run-corpus-search-btn"
            data-testid="corpus-search-btn"
            className="btn btn-compact"
            disabled={searching || !searchTerm.trim()}
            onClick={() => void handleCorpusLookup()}
          >
            {searching ? 'Searching…' : 'Search Corpus'}
          </button>
        </div>

        {searchError && (
          <div className="structured-alert" role="alert" style={{ marginTop: '0.6rem', marginBottom: 0 }}>
            <strong>Search Notice:</strong> {searchError}
          </div>
        )}

        {searchHits !== null && (
          <div style={{ marginTop: '0.7rem' }} data-testid="corpus-search-results">
            <div
              className="mono"
              style={{
                fontSize: '0.74rem',
                color: 'var(--grey)',
                marginBottom: '0.45rem',
              }}
            >
              {searchHits.length} matching verified record(s)
              {filteredCount > 0
                ? `, ${filteredCount} gated by current R2/R3 stewardship posture`
                : ''}
            </div>

            {searchHits.length === 0 ? (
              <p style={{ fontSize: '0.84rem', color: 'var(--grey)', margin: 0 }}>
                No archival records matched this query under your active stewardship headers.
              </p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
                {searchHits.map((hit) => (
                  <div
                    key={`${hit.doc_kind}-${hit.object_id}`}
                    style={{
                      padding: '0.55rem 0.7rem',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: '4px',
                      background: 'var(--surface-paper)',
                      display: 'flex',
                      flexWrap: 'wrap',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: '0.5rem',
                    }}
                  >
                    <div style={{ minWidth: 0, flex: '1 1 280px' }}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.2rem' }}>
                        <span className="epistemic-tag">{hit.doc_kind}</span>
                        {hit.valid_edtf && (
                          <span className="epistemic-tag">{hit.valid_edtf}</span>
                        )}
                        {hit.evidentiary_status && (
                          <span className="epistemic-tag">{hit.evidentiary_status}</span>
                        )}
                      </div>
                      <div style={{ fontSize: '0.88rem', fontWeight: 400 }}>
                        {hit.title_or_predicate}
                      </div>
                      {hit.snippet && (
                        <div style={{ fontSize: '0.8rem', color: 'var(--grey)', marginTop: '0.15rem' }}>
                          {hit.snippet.slice(0, 180)}
                          {hit.snippet.length > 180 ? '…' : ''}
                        </div>
                      )}
                    </div>

                    <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                      {hit.doc_kind.toUpperCase() === 'ENTITY' && (
                        <button
                          type="button"
                          className="btn btn-compact"
                          onClick={() => {
                            onSelectedEntityIdChange(hit.object_id)
                            onQueryTextChange(
                              `Synthesize verified historical evidence regarding ${hit.title_or_predicate}.`,
                            )
                          }}
                        >
                          Scope to Entity
                        </button>
                      )}
                      {hit.ark_id && (
                        <button
                          type="button"
                          className="citation-badge"
                          data-testid="citation-badge"
                          onClick={() => onInspectArk(hit.ark_id)}
                        >
                          {shortenArk(hit.ark_id)}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
