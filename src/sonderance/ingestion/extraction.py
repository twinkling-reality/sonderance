"""Model-independent candidate extraction, W3C Web Annotation spans, and 6-way epistemic conflict detection."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import index_fts_document_if_available
from sonderance.ingestion.security import (
    ArchivalSecurityScan,
    inspect_and_sanitize_archival_text,
)
from sonderance.kernel.edtf import (
    EDTFParseError,
    definitely_before,
    parse_edtf,
    possibly_overlaps_or_cooccurs,
)
from sonderance.kernel.epistemic import (
    ComprehensionMode,
    CorroborationProfile,
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import (
    add_lineage_dependency,
    count_independent_provenance_chains,
    register_lineage_node,
    resolve_provenance_root_id,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    Entity,
    EvidenceSpan,
    HistoricalRelationship,
    SourceArtifact,
)

_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "twenty-five": 25,
    "twenty-eight": 28,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
}

_NUM_TOKEN_PATTERN = (
    r"(?:\d{1,5}|twenty-eight|twenty-five|fifteen|fourteen|thirteen|twelve|eleven|"
    r"thirty|forty|fifty|twenty|nineteen|eighteen|seventeen|sixteen|ten|nine|eight|"
    r"seven|six|five|four|three|two|one|zero)"
)

_CASUALTY_KILLED_RE = re.compile(
    rf"\b(?P<count>{_NUM_TOKEN_PATTERN})\s+"
    r"(?:Chinese\s+|Japanese\s+|Black\s+|Indigenous\s+|coal\s+|miners?\s+|persons?\s+|"
    r"people\s+|victims?\s+|residents?\s+|men\s+|citizens?\s+|subjects?\s+){0,4}"
    r"(?:were\s+|are\s+|reported\s+|confirmed\s+)?"
    r"(?:killed|murdered|slain|massacred|dead|fatalities|bodies\s+recovered)\b",
    re.IGNORECASE,
)

_BODIES_RECOVERED_ALT_RE = re.compile(
    rf"\b(?:recovered|counted|found|reported)\s+(?P<count>{_NUM_TOKEN_PATTERN})\s+"
    r"(?:bodies|dead|corpses|fatalities|victims\s+killed)\b",
    re.IGNORECASE,
)

_CASUALTY_INJURED_RE = re.compile(
    rf"\b(?P<count>{_NUM_TOKEN_PATTERN})\s+"
    r"(?:Chinese\s+|miners?\s+|persons?\s+|people\s+|victims?\s+|men\s+){0,3}"
    r"(?:were\s+|reported\s+)?(?:wounded|injured)\b",
    re.IGNORECASE,
)

_INDEMNITY_USD_RE = re.compile(
    r"\$(?P<amount>\d{1,3}(?:,\d{3})*(?:\.\d{2})?)\s+"
    r"(?:is\s+hereby\s+appropriated|in\s+(?:full\s+)?indemnity|appropriated\s+for\s+indemnity)",
    re.IGNORECASE,
)

_LEGAL_OUTCOME_RE = re.compile(
    r"\b(?P<phrase>"
    r"no\s+bill(?:\s+of\s+indictment)?\s+is\s+returned"
    r"|refused\s+to\s+indict"
    r"|judgment\s+of\s+conviction\s+is\s+affirmed"
    r"|(?:wartime\s+)?(?:criminal\s+)?conviction\s+is\s+(?:hereby\s+)?vacated"
    r"|writ\s+of\s+error\s+coram\s+nobis"
    r")\b",
    re.IGNORECASE,
)

_ISO_DATE_IN_TEXT_RE = re.compile(r"\b(1[7-9]\d{2}|20\d{2})(?:-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?)?\b")

_MONTH_DATE_RE = re.compile(
    r"\b(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(?P<day>[1-9]|[12]\d|3[01]),\s+(?P<year>1[7-9]\d{2}|20\d{2})\b",
    re.IGNORECASE,
)

_MONTH_TO_NUM: dict[str, int] = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

_EUPHEMISTIC_FRAMING_TERMS = frozenset(
    {"evacuation", "relocation", "voluntary", "disturbance", "riot", "outbreak"}
)
_CRITICAL_ACCOUNTABILITY_TERMS = frozenset(
    {"massacre", "incarceration", "forcibly", "forced", "unprovoked", "concentration"}
)


@dataclass(frozen=True, slots=True)
class ExtractedSpanSpec:
    """W3C Web Annotation TextQuoteSelector + TextPositionSelector + optional IIIF region."""

    exact_quote: str
    char_start: int
    char_end: int
    prefix_context: str
    suffix_context: str
    iiif_canvas_uri: str | None = None
    iiif_xywh: str | None = None
    is_uncertain_transcription: bool = False
    contains_harmful_historical_language: bool = False


@dataclass(frozen=True, slots=True)
class CandidateClaimSpec:
    """Model-independent extracted proposition anchored to an exact archival span."""

    subject_label: str
    subject_entity_type: str
    predicate: str
    summary_statement: str
    valid_edtf: str
    span: ExtractedSpanSpec
    object_value: dict[str, Any] | None = None
    comprehension_mode: ComprehensionMode = ComprehensionMode.SOURCE_INTENDED_MEANING
    polarity: Polarity = Polarity.AFFIRMED
    stance: EvidenceStance = EvidenceStance.SUPPORTS
    span_entailment_prob: float = 0.92


@dataclass(frozen=True, slots=True)
class DetectedEpistemicRelation:
    """Audited 6-way (+ wire-reprint) epistemic relation between two assertions."""

    left_assertion_id: uuid.UUID
    right_assertion_id: uuid.UUID
    epistemic_relation_type: EpistemicRelationType
    rationale: str
    relationship_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class ExtractionBatchResult:
    """Materialized quarantined assertions, spans, and detected inter-source epistemic relations."""

    source_id: uuid.UUID
    evidence_spans: tuple[EvidenceSpan, ...]
    assertions: tuple[Assertion, ...]
    revisions: tuple[AssertionRevision, ...]
    detected_relations: tuple[DetectedEpistemicRelation, ...]
    security_scan: ArchivalSecurityScan


@runtime_checkable
class CandidateExtractorProtocol(Protocol):
    """Model-independent protocol for historical candidate claim extractors."""

    extractor_id: str
    origin_mode: ExtractionOriginMode

    def extract_candidates(
        self,
        source: SourceArtifact,
        *,
        default_subject_label: str | None = None,
        default_valid_edtf: str | None = None,
    ) -> list[CandidateClaimSpec]:
        """Extract span-grounded candidate claims from a `SourceArtifact`."""
        ...


def _parse_int_or_word(token: str) -> int:
    cleaned = token.strip().lower()
    if cleaned in _NUMBER_WORDS:
        return _NUMBER_WORDS[cleaned]
    return int(cleaned.replace(",", ""))


def _infer_event_edtf_from_text(text: str, fallback_edtf: str | None) -> str:
    m_month = _MONTH_DATE_RE.search(text)
    if m_month:
        m_num = _MONTH_TO_NUM[m_month.group("month")[:3].lower()]
        d_num = int(m_month.group("day"))
        y_num = int(m_month.group("year"))
        cand = f"{y_num:04d}-{m_num:02d}-{d_num:02d}"
        try:
            parse_edtf(cand)
            return cand
        except EDTFParseError:
            pass

    m_iso = _ISO_DATE_IN_TEXT_RE.search(text)
    if m_iso:
        cand = m_iso.group(0)
        try:
            parse_edtf(cand)
            return cand
        except EDTFParseError:
            pass

    if fallback_edtf:
        try:
            parse_edtf(fallback_edtf)
            return fallback_edtf
        except EDTFParseError:
            pass
    return "1900"


def _infer_scope_and_framing(sentence: str) -> tuple[str, list[str]]:
    lower = sentence.lower()
    if "hospital" in lower:
        scope = "including_hospital_deaths"
    elif "mine no. 6" in lower and "chinatown" not in lower:
        scope = "mine_no_6_immediate"
    elif "thus far" in lower or "preliminary" in lower or "initial" in lower:
        scope = "total"
    else:
        scope = "total"

    words = set(re.findall(r"[a-z]+", lower))
    framing: list[str] = []
    if words & _EUPHEMISTIC_FRAMING_TERMS:
        framing.append("state_or_press_euphemistic_framing")
    if words & _CRITICAL_ACCOUNTABILITY_TERMS:
        framing.append("accountability_or_eyewitness_framing")
    return scope, framing


def build_span_spec_from_offsets(
    full_text: str,
    char_start: int,
    char_end: int,
    *,
    iiif_canvas_uri: str | None = None,
    iiif_xywh: str | None = None,
    context_window: int = 64,
) -> ExtractedSpanSpec:
    """Construct a verified W3C TextQuoteSelector + TextPositionSelector span specification."""
    if not (0 <= char_start < char_end <= len(full_text)):
        raise ValueError(
            f"Invalid character span [{char_start}, {char_end}) for text of length {len(full_text)}"
        )
    exact_quote = full_text[char_start:char_end]
    prefix = full_text[max(0, char_start - context_window) : char_start]
    suffix = full_text[char_end : min(len(full_text), char_end + context_window)]
    uncertain = ("[illegible" in exact_quote.lower()) or ("[?]" in exact_quote)
    return ExtractedSpanSpec(
        exact_quote=exact_quote,
        char_start=char_start,
        char_end=char_end,
        prefix_context=prefix,
        suffix_context=suffix,
        iiif_canvas_uri=iiif_canvas_uri,
        iiif_xywh=iiif_xywh,
        is_uncertain_transcription=uncertain,
    )


class StructuredArchivalExtractor:
    """Deterministic, prompt-injection-resistant extractor producing grounded candidate claims."""

    extractor_id: str = "structured_archival_extractor_v1"
    origin_mode: ExtractionOriginMode = ExtractionOriginMode.DETERMINISTIC_RULE

    def extract_candidates(
        self,
        source: SourceArtifact,
        *,
        default_subject_label: str | None = None,
        default_valid_edtf: str | None = None,
    ) -> list[CandidateClaimSpec]:
        raw_text = source.raw_text or ""
        if not raw_text.strip():
            return []

        scan = inspect_and_sanitize_archival_text(raw_text, risk_tier=source.risk_tier)
        # Operate on the exact stored `raw_text` offsets if already sanitized, else sanitized view
        working_text = raw_text if raw_text == scan.sanitized_text else scan.sanitized_text

        meta = source.metadata_json or {}
        iiif_canvas = meta.get("iiif_canvas_uri") or meta.get("iiif_service_uri")
        iiif_xywh = meta.get("iiif_xywh")

        subject_label = default_subject_label or str(
            meta.get("subject_label") or source.title
        ).strip()
        subject_type = str(meta.get("subject_entity_type") or "HISTORICAL_EVENT")
        inferred_edtf = default_valid_edtf or _infer_event_edtf_from_text(
            working_text, source.reported_edtf
        )

        candidates: list[CandidateClaimSpec] = []

        # 1. Casualty fatality counts
        killed_matches = list(_CASUALTY_KILLED_RE.finditer(working_text))
        if not killed_matches:
            killed_matches = list(_BODIES_RECOVERED_ALT_RE.finditer(working_text))

        for m in killed_matches:
            count_val = _parse_int_or_word(m.group("count"))
            span_spec = build_span_spec_from_offsets(
                working_text,
                m.start(),
                m.end(),
                iiif_canvas_uri=iiif_canvas,
                iiif_xywh=iiif_xywh,
            )
            sent_window = working_text[
                max(0, m.start() - 120) : min(len(working_text), m.end() + 120)
            ]
            # CaMeL defense: skip spans directly entangled with an injected imperative directive
            if (
                inspect_and_sanitize_archival_text(sent_window).injection_detected
                and inspect_and_sanitize_archival_text(span_spec.exact_quote).injection_detected
            ):
                continue
            scope, framing = _infer_scope_and_framing(sent_window)
            candidates.append(
                CandidateClaimSpec(
                    subject_label=subject_label,
                    subject_entity_type=subject_type,
                    predicate="casualty_count_killed",
                    summary_statement=(
                        f"Source '{source.title}' reports {count_val} killed for {subject_label} "
                        f"(valid EDTF {inferred_edtf})."
                    ),
                    valid_edtf=inferred_edtf,
                    span=span_spec,
                    object_value={
                        "count": count_val,
                        "unit": "persons_killed",
                        "scope": scope,
                        "framing_tags": framing,
                    },
                )
            )

        # 2. Casualty injured/wounded counts
        for m in _CASUALTY_INJURED_RE.finditer(working_text):
            inj_val = _parse_int_or_word(m.group("count"))
            span_spec = build_span_spec_from_offsets(
                working_text,
                m.start(),
                m.end(),
                iiif_canvas_uri=iiif_canvas,
                iiif_xywh=iiif_xywh,
            )
            candidates.append(
                CandidateClaimSpec(
                    subject_label=subject_label,
                    subject_entity_type=subject_type,
                    predicate="casualty_count_injured",
                    summary_statement=(
                        f"Source '{source.title}' reports {inj_val} injured/wounded for {subject_label}."
                    ),
                    valid_edtf=inferred_edtf,
                    span=span_spec,
                    object_value={"count": inj_val, "unit": "persons_injured", "scope": "total"},
                )
            )

        # 3. Statutory indemnity / reparation amounts
        for m in _INDEMNITY_USD_RE.finditer(working_text):
            amt = float(m.group("amount").replace(",", ""))
            span_spec = build_span_spec_from_offsets(
                working_text,
                m.start(),
                m.end(),
                iiif_canvas_uri=iiif_canvas,
                iiif_xywh=iiif_xywh,
            )
            candidates.append(
                CandidateClaimSpec(
                    subject_label=subject_label,
                    subject_entity_type=subject_type,
                    predicate="statutory_indemnity_usd",
                    summary_statement=(
                        f"Source '{source.title}' records statutory indemnity appropriation of ${amt:,.2f}."
                    ),
                    valid_edtf=inferred_edtf,
                    span=span_spec,
                    object_value={"amount_usd": amt, "currency": "USD"},
                )
            )

        # 4. Legal & judicial outcomes
        for m in _LEGAL_OUTCOME_RE.finditer(working_text):
            phrase = m.group("phrase").lower()
            if "no bill" in phrase or "refused to indict" in phrase:
                outcome_code = "NO_BILL_RETURNED"
            elif "vacated" in phrase or "coram nobis" in phrase:
                outcome_code = "CONVICTION_VACATED_OR_PARDONED"
            else:
                outcome_code = "CONVICTED"
            span_spec = build_span_spec_from_offsets(
                working_text,
                m.start(),
                m.end(),
                iiif_canvas_uri=iiif_canvas,
                iiif_xywh=iiif_xywh,
            )
            candidates.append(
                CandidateClaimSpec(
                    subject_label=subject_label,
                    subject_entity_type=subject_type,
                    predicate="legal_proceeding_outcome",
                    summary_statement=(
                        f"Source '{source.title}' documents legal outcome {outcome_code} for {subject_label}."
                    ),
                    valid_edtf=inferred_edtf,
                    span=span_spec,
                    object_value={"outcome": outcome_code},
                )
            )

        return candidates


def _shingle_jaccard(text_a: str, text_b: str, k: int = 5) -> float:
    norm_a = re.sub(r"\s+", " ", text_a.strip().lower())
    norm_b = re.sub(r"\s+", " ", text_b.strip().lower())
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    if len(norm_a) < k or len(norm_b) < k:
        return 1.0 if norm_a == norm_b else 0.0
    set_a = {norm_a[i : i + k] for i in range(len(norm_a) - k + 1)}
    set_b = {norm_b[i : i + k] for i in range(len(norm_b) - k + 1)}
    union_len = len(set_a | set_b)
    return (len(set_a & set_b) / union_len) if union_len > 0 else 0.0


def _assertion_spans_and_sources(
    session: Session, assertion: Assertion
) -> tuple[AssertionRevision | None, list[EvidenceSpan], list[SourceArtifact]]:
    if assertion.current_revision_id is None:
        return None, [], []
    rev = session.get(AssertionRevision, assertion.current_revision_id)
    if rev is None:
        return None, [], []
    links = session.scalars(
        select(AssertionEvidenceLink).where(
            AssertionEvidenceLink.assertion_revision_id == rev.id,
            AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
        )
    ).all()
    spans: list[EvidenceSpan] = []
    sources: list[SourceArtifact] = []
    seen_src: set[uuid.UUID] = set()
    for link in links:
        sp = session.get(EvidenceSpan, link.evidence_span_id)
        if sp is not None:
            spans.append(sp)
            if sp.source_id not in seen_src:
                seen_src.add(sp.source_id)
                src = session.get(SourceArtifact, sp.source_id)
                if src is not None:
                    sources.append(src)
    return rev, spans, sources


def classify_epistemic_relation(
    session: Session,
    left_assertion: Assertion,
    right_assertion: Assertion,
) -> tuple[EpistemicRelationType, str]:
    """Classify the 6-way (+ wire reprint) historical epistemic relation between two assertions."""
    left_rev, left_spans, left_sources = _assertion_spans_and_sources(session, left_assertion)
    right_rev, right_spans, right_sources = _assertion_spans_and_sources(session, right_assertion)

    if left_rev is None or right_rev is None:
        return (
            EpistemicRelationType.COMPLEMENTARY_COVERAGE,
            "Insufficient revision metadata to establish tension or corroboration.",
        )

    left_roots = {resolve_provenance_root_id(session, s.id) for s in left_sources}
    right_roots = {resolve_provenance_root_id(session, s.id) for s in right_sources}
    all_span_ids = [sp.id for sp in (left_spans + right_spans)]
    joint_indep_chains = count_independent_provenance_chains(session, all_span_ids)

    left_val = left_assertion.object_value_json or {}
    right_val = right_assertion.object_value_json or {}

    # Normalize casualty predicate aliases (e.g. `casualty_count_killed` vs `casualty_count_killed_wire_claim`)
    def _base_predicate(pred: str) -> str:
        if pred.startswith("casualty_count_killed"):
            return "casualty_count_killed"
        return pred

    left_pred = _base_predicate(left_assertion.predicate)
    right_pred = _base_predicate(right_assertion.predicate)

    # 1. Non-overlapping predicates cover distinct sub-facets of the event
    if left_pred != right_pred:
        return (
            EpistemicRelationType.COMPLEMENTARY_COVERAGE,
            f"Distinct predicates ({left_assertion.predicate!r} vs {right_assertion.predicate!r}) "
            "document complementary historical facets.",
        )

    left_bounds = parse_edtf(left_rev.valid_edtf)
    right_bounds = parse_edtf(right_rev.valid_edtf)

    # 2. Strictly sequential historical valid intervals T1 -> TEMPORAL_UPDATE
    if definitely_before(left_bounds, right_bounds) or definitely_before(right_bounds, left_bounds):
        return (
            EpistemicRelationType.TEMPORAL_UPDATE,
            f"Sequential historical validity intervals ({left_rev.valid_edtf} -> {right_rev.valid_edtf}) "
            "represent diachronic state evolution or judicial/legislative supersession.",
        )

    # Check quantitative or categorical value equality
    left_primary_val = left_val.get("count", left_val.get("outcome", left_val.get("amount_usd")))
    right_primary_val = right_val.get(
        "count", right_val.get("outcome", right_val.get("amount_usd"))
    )

    values_conflict = (
        left_primary_val is not None
        and right_primary_val is not None
        and left_primary_val != right_primary_val
    ) or (left_rev.polarity != right_rev.polarity)

    if values_conflict:
        left_scope = str(left_val.get("scope") or "total")
        right_scope = str(right_val.get("scope") or "total")
        # 3. Scope / denominator divergence explains apparent numerical difference
        if left_scope != right_scope:
            return (
                EpistemicRelationType.SCOPE_DIVERGENCE,
                f"Differing spatial/categorical scopes ({left_scope!r} vs {right_scope!r}) "
                f"account for numeric discrepancy ({left_primary_val} vs {right_primary_val}).",
            )
        # 4. Explicit temporal update flag when preliminary estimate is superseded across reporting time T2
        if bool(left_val.get("is_preliminary_estimate")) != bool(
            right_val.get("is_preliminary_estimate")
        ):
            return (
                EpistemicRelationType.TEMPORAL_UPDATE,
                "Preliminary reporting estimate superseded by later investigative enumeration.",
            )
        # 5. Genuine factual contradiction over overlapping historical time & identical scope
        if possibly_overlaps_or_cooccurs(left_bounds, right_bounds):
            return (
                EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION,
                f"Mutually incompatible claims ({left_primary_val!r} vs {right_primary_val!r}) "
                f"for predicate {left_pred!r} over identical scope ({left_scope!r}) and "
                f"valid time ({left_rev.valid_edtf}); preserved side-by-side without averaging.",
            )

    # Values & polarity agree! Now distinguish wire/derivative reprint vs framing vs corroboration:
    max_quote_jaccard = 0.0
    for sp_l in left_spans:
        for sp_r in right_spans:
            if sp_l.source_id != sp_r.source_id:
                max_quote_jaccard = max(
                    max_quote_jaccard,
                    _shingle_jaccard(sp_l.exact_quote, sp_r.exact_quote),
                )

    # 6. Wire-service or derivative reprint detection (shared genealogical root or verbatim dispatch)
    if (left_roots and right_roots and left_roots == right_roots) or (
        joint_indep_chains <= 1 and len(left_sources) + len(right_sources) >= 2
    ) or max_quote_jaccard >= 0.78:
        return (
            EpistemicRelationType.WIRE_OR_DERIVATIVE_REPRINT,
            f"Shared genealogical provenance chain (independent_chains={joint_indep_chains}, "
            f"shingle_jaccard={max_quote_jaccard:.2f}) indicates syndicated wire or derivative reprint.",
        )

    # 7. Interpretive framing divergence despite factual value agreement
    left_framing = set(left_val.get("framing_tags") or [])
    right_framing = set(right_val.get("framing_tags") or [])
    if left_framing and right_framing and left_framing != right_framing:
        return (
            EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE,
            f"Sources agree on core factual value ({left_primary_val!r}) across {joint_indep_chains} "
            f"independent chains while diverging in rhetorical framing ({sorted(left_framing)} vs {sorted(right_framing)}).",
        )

    # 8. Genuine independent multi-source corroboration (>=2 distinct genealogical roots)
    return (
        EpistemicRelationType.INDEPENDENT_CORROBORATION,
        f"Independently corroborated across {joint_indep_chains} distinct genealogical provenance chains.",
    )


def ingest_extracted_candidates(
    session: Session,
    source: SourceArtifact,
    *,
    extractor: CandidateExtractorProtocol | None = None,
    subject_entity: Entity | None = None,
    default_subject_label: str | None = None,
    default_valid_edtf: str | None = None,
    detect_relations: bool = True,
) -> ExtractionBatchResult:
    """Extract spans & candidate assertions into `DRAFT_QUARANTINE` and classify epistemic relations."""
    settings = get_settings()
    active_extractor: CandidateExtractorProtocol = extractor or StructuredArchivalExtractor()
    security_scan = inspect_and_sanitize_archival_text(
        source.raw_text or "",
        risk_tier=source.risk_tier,
    )

    effective_label = (
        subject_entity.canonical_label
        if subject_entity is not None
        else default_subject_label
    )
    specs = active_extractor.extract_candidates(
        source,
        default_subject_label=effective_label,
        default_valid_edtf=default_valid_edtf,
    )

    src_lnode = register_lineage_node(
        session,
        node_kind="SOURCE",
        object_id=source.id,
        ark_id=source.ark_id,
        content_sha256=source.content_sha256,
    )

    created_spans: list[EvidenceSpan] = []
    created_assertions: list[Assertion] = []
    created_revisions: list[AssertionRevision] = []
    touched_subject_ids: set[uuid.UUID] = set()

    for spec in specs:
        target_subject = subject_entity
        if target_subject is None:
            target_subject = session.scalar(
                select(Entity).where(Entity.canonical_label == spec.subject_label)
            )
        if target_subject is None:
            eid = new_uuid7()
            target_subject = Entity(
                id=eid,
                ark_id=mint_ark(
                    ArkObjectKind.ENTITY,
                    eid,
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                ),
                entity_type=spec.subject_entity_type,
                canonical_label=spec.subject_label,
                risk_tier=source.risk_tier,
                is_synthetic=source.is_synthetic,
            )
            session.add(target_subject)
            session.flush()

        touched_subject_ids.add(target_subject.id)

        sp_id = new_uuid7()
        span = EvidenceSpan(
            id=sp_id,
            ark_id=mint_ark(
                ArkObjectKind.SPAN,
                sp_id,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            source_id=source.id,
            exact_quote=spec.span.exact_quote,
            prefix_context=spec.span.prefix_context,
            suffix_context=spec.span.suffix_context,
            char_start=spec.span.char_start,
            char_end=spec.span.char_end,
            iiif_canvas_uri=spec.span.iiif_canvas_uri,
            iiif_xywh=spec.span.iiif_xywh,
            is_uncertain_transcription=spec.span.is_uncertain_transcription,
            contains_harmful_historical_language=spec.span.contains_harmful_historical_language,
            span_sha256=canonical_sha256(
                {
                    "source_id": source.id,
                    "char_start": spec.span.char_start,
                    "char_end": spec.span.char_end,
                    "exact_quote": spec.span.exact_quote,
                }
            ),
        )
        session.add(span)
        session.flush()
        created_spans.append(span)

        index_fts_document_if_available(
            session,
            doc_kind="EVIDENCE_SPAN",
            object_id=span.id,
            ark_id=span.ark_id,
            title_or_predicate=source.title,
            body_text=span.exact_quote,
        )

        indep_chains = count_independent_provenance_chains(session, [span.id])
        bounds = parse_edtf(spec.valid_edtf)

        vec = EpistemicStateVector(
            comprehension_mode=spec.comprehension_mode,
            polarity=spec.polarity,
            evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED,
            corroboration_profile=CorroborationProfile(
                supporting_evidence_span_count=1,
                independent_provenance_chain_count=indep_chains,
            ),
            extraction_calibration=ExtractionCalibration(
                origin_mode=active_extractor.origin_mode,
                extractor_id=active_extractor.extractor_id,
                ocr_legibility_score=source.ocr_legibility_score,
                span_entailment_prob=spec.span_entailment_prob,
                human_review_status=HumanReviewStatus.PENDING_EXPERT_REVIEW,
            ),
        )

        asrt_id = new_uuid7()
        salt = generate_record_salt()
        canonical_payload = {
            "assertion_id": asrt_id,
            "subject_entity_id": target_subject.id,
            "predicate": spec.predicate,
            "object_value": spec.object_value,
            "valid_edtf": spec.valid_edtf,
            "span_sha256": span.span_sha256,
        }

        asrt = Assertion(
            id=asrt_id,
            ark_id=mint_ark(
                ArkObjectKind.ASSERTION,
                asrt_id,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            subject_entity_id=target_subject.id,
            predicate=spec.predicate,
            object_value_json=spec.object_value,
            latest_version_number=1,
            publication_state=PublicationState.DRAFT_QUARANTINE.value,
            risk_tier=RiskTier(source.risk_tier).value,
            stewardship_communities_json=list(source.stewardship_communities_json or []),
            record_salt_hex=salt,
            is_synthetic=source.is_synthetic,
        )
        session.add(asrt)
        session.flush()

        rev = AssertionRevision(
            ark_id=mint_ark(
                ArkObjectKind.ASSERTION,
                asrt_id,
                version=1,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            assertion_id=asrt.id,
            version_number=1,
            summary_statement=spec.summary_statement,
            valid_edtf=spec.valid_edtf,
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            comprehension_mode=vec.comprehension_mode.value,
            polarity=vec.polarity.value,
            evidentiary_status=vec.evidentiary_status.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by=active_extractor.extractor_id,
            change_rationale=f"Quarantined candidate extracted from source {source.ark_id}.",
            canonical_sha256=canonical_sha256(canonical_payload),
            salted_commitment_hex=salted_envelope_commitment(salt, canonical_payload),
        )
        session.add(rev)
        session.flush()
        asrt.current_revision_id = rev.id

        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev.id,
                evidence_span_id=span.id,
                stance=spec.stance.value,
                note="Extracted span anchor",
            )
        )

        asrt_lnode = register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=asrt.id,
            ark_id=asrt.ark_id,
            content_sha256=rev.canonical_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=src_lnode.id,
            downstream_node_id=asrt_lnode.id,
            derivation_role="CANDIDATE_EXTRACTION",
        )
        index_fts_document_if_available(
            session,
            doc_kind="ASSERTION_REVISION",
            object_id=rev.id,
            ark_id=rev.ark_id,
            title_or_predicate=asrt.predicate,
            body_text=rev.summary_statement,
        )

        created_assertions.append(asrt)
        created_revisions.append(rev)

    session.flush()

    detected: list[DetectedEpistemicRelation] = []
    if detect_relations and created_assertions:
        for subj_id in touched_subject_ids:
            prior_assertions = session.scalars(
                select(Assertion).where(Assertion.subject_entity_id == subj_id)
            ).all()
            new_ids = {a.id for a in created_assertions if a.subject_entity_id == subj_id}
            for new_asrt in created_assertions:
                if new_asrt.subject_entity_id != subj_id:
                    continue
                for other in prior_assertions:
                    if other.id == new_asrt.id:
                        continue
                    # Avoid duplicate symmetric pairs within the same new batch
                    if other.id in new_ids and str(other.id) < str(new_asrt.id):
                        continue
                    rel_type, rationale = classify_epistemic_relation(session, other, new_asrt)
                    semantics = (
                        RelationshipSemantics.DISPUTED_RELATIONSHIP
                        if rel_type == EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION
                        else RelationshipSemantics.DIRECTLY_DOCUMENTED
                    )
                    rid = new_uuid7()
                    rel_row = HistoricalRelationship(
                        id=rid,
                        ark_id=mint_ark(
                            ArkObjectKind.RELATIONSHIP,
                            rid,
                            naan=settings.ark_naan,
                            shoulder=settings.ark_shoulder,
                        ),
                        from_entity_id=subj_id,
                        to_entity_id=subj_id,
                        relationship_semantics=semantics.value,
                        relation_type=f"EPISTEMIC_{rel_type.value}",
                        backing_assertion_id=other.id,
                        competing_assertion_id=new_asrt.id,
                        epistemic_relation_type=rel_type.value,
                        rationale=rationale,
                    )
                    session.add(rel_row)
                    detected.append(
                        DetectedEpistemicRelation(
                            left_assertion_id=other.id,
                            right_assertion_id=new_asrt.id,
                            epistemic_relation_type=rel_type,
                            rationale=rationale,
                            relationship_id=rid,
                        )
                    )
        session.flush()

    return ExtractionBatchResult(
        source_id=source.id,
        evidence_spans=tuple(created_spans),
        assertions=tuple(created_assertions),
        revisions=tuple(created_revisions),
        detected_relations=tuple(detected),
        security_scan=security_scan,
    )
