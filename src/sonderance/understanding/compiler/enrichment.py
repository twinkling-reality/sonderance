"""Case classification, R3 firewall, and cross-modal regional context enrichment."""

from __future__ import annotations

import math
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import is_synthetic_uuid
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    Place,
    R3ContemporaryCaseEnvelope,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_assertion_usable,
    _is_entity_usable,
    _is_source_usable,
    _published_assertions_for_entity_or_corpus,
)
from sonderance.understanding.compiler.hashing import _compute_binding_target_sha256
from sonderance.understanding.compiler.lexicons import (
    _CASE_NY_STATE_MARKERS,
    _CASE_NYC_CONTEXTUAL_MARKERS,
    _CASE_NYC_UNAMBIGUOUS_MARKERS,
    _FORECAST_NY_DCJS_RECORD_MARKERS,
    _FORECAST_NYC_RECORD_MARKERS,
    _NY_STATE_REGIONAL_ANALYSIS_KEYS,
    _NYC_REGIONAL_ANALYSIS_KEYS,
    _badge_for_evidentiary_status,
    _normalize_analytical_haystack,
    _normalize_failed_gate,
    _sanitize_template_prose,
)
from sonderance.understanding.compiler.resolver import _extract_analytical_run_rows
from sonderance.understanding.compiler.retrieval import _select_explicit_named_entity
from sonderance.understanding.compiler.types import UnderstandingQuery
from sonderance.understanding.contracts import (
    AbstentionDiagnosticBlock,
    AnchoredTextRun,
    ChannelEncoding,
    ChannelSemanticType,
    DataBindingRef,
    DisclosureDepth,
    EpistemicBadge,
    FreshnessStatus,
    GrammarVisualBlock,
    MetricTokenPointer,
    QueryModality,
    RelationalSubgraphBlock,
    UncertaintySemantics,
    ViewBlock,
)


def _first_usable_span_ids(
    session: Session,
    rev_id: UUID,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
) -> tuple[UUID, ...]:
    lnks = session.scalars(
        select(AssertionEvidenceLink).where(
            AssertionEvidenceLink.assertion_revision_id == rev_id
        )
    ).all()
    out: list[UUID] = []
    for lnk in lnks:
        sp = session.get(EvidenceSpan, lnk.evidence_span_id)
        if sp is None:
            continue
        src = session.get(SourceArtifact, sp.source_id)
        if src is None:
            continue
        ok, _ = _is_source_usable(
            session, src, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        if ok:
            out.append(sp.id)
    return tuple(out)

def _append_entity_classification_and_r3_runs(
    session: Session,
    *,
    ent: Entity,
    pairs: list[tuple[Assertion, AssertionRevision]],
    lead_asrt: Assertion,
    span_ids: tuple[UUID, ...],
    badge: EpistemicBadge,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    narrative_runs: list[AnchoredTextRun],
) -> None:
    """Ground `CaseClassificationProfile` & `R3ContemporaryCaseEnvelope` onto verified spans."""
    entity_pairs = [
        (a, rev)
        for a, rev in pairs
        if a.subject_entity_id == ent.id or a.object_entity_id == ent.id
    ]
    if not entity_pairs:
        return

    supporting_assertion_ids = tuple(a.id for a, _ in entity_pairs)
    ordered_spans: list[UUID] = list(span_ids)
    seen_spans: set[UUID] = set(ordered_spans)
    for _, rev in entity_pairs:
        for sp_id in _first_usable_span_ids(
            session, rev.id, comms=comms, roles=roles, syn_ok=syn_ok
        ):
            if sp_id not in seen_spans:
                seen_spans.add(sp_id)
                ordered_spans.append(sp_id)

    if not ordered_spans:
        return
    supporting_span_ids = tuple(ordered_spans)
    existing_segment_ids = {run.segment_id for run in narrative_runs}

    # 1. R3 Contemporary Case Legal-Scope Firewall Disclosure
    r3 = session.scalar(
        select(R3ContemporaryCaseEnvelope).where(
            R3ContemporaryCaseEnvelope.event_entity_id == ent.id
        )
    )
    if (
        r3 is not None
        and (syn_ok or not is_synthetic_uuid(r3.id))
        and "seg_r3_legal_scope" not in existing_segment_ids
    ):
        charges_count = len(r3.official_charges_json or [])
        motives_count = len(r3.alleged_motives_json or [])
        findings_count = len(r3.adjudicated_findings_json or [])
        bias_status_label = (
            "Statutory bias motive established by verified adjudication"
            if r3.bias_motive_established_in_law
            else "Statutory bias motive NOT established in law"
        )
        if r3.private_living_persons_redacted:
            safe_summary = _sanitize_template_prose(
                r3.documented_event_summary, redact_r3_pii=True
            )
        else:
            safe_summary = (
                "Documented event summary withheld pending living-person PII redaction check."
            )

        narrative_runs.append(
            AnchoredTextRun(
                segment_id="seg_r3_legal_scope",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=(
                    f"R3 Contemporary Legal-Scope Firewall ({ent.canonical_label}): "
                    f"Documented event summary: {safe_summary} "
                    f"Quadripartite legal scope: {charges_count} official charge track(s) "
                    "(under presumption of innocence pending final adjudication), "
                    f"{motives_count} attributed alleged motive statement(s), and "
                    f"{findings_count} adjudicated finding(s). "
                    f"Bias determination: {bias_status_label} "
                    f"(bias_motive_established_in_law={r3.bias_motive_established_in_law}). "
                    "Privacy firewall: private_living_persons_redacted=True "
                    "(minor and private living-person PII strictly redacted). "
                    "Grounded at EDTF {{metric:r3_valid_edtf}} across "
                    "{{metric:r3_supporting_spans}} verified witness span(s)."
                ),
                assertion_ids=supporting_assertion_ids,
                evidence_span_ids=supporting_span_ids,
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="r3_valid_edtf",
                        assertion_id=lead_asrt.id,
                        metric_name="valid_edtf",
                    ),
                    MetricTokenPointer(
                        token_key="r3_supporting_spans",
                        assertion_id=lead_asrt.id,
                        metric_name="supporting_evidence_span_count",
                    ),
                ),
                epistemic_status=badge,
            )
        )
        existing_segment_ids.add("seg_r3_legal_scope")

    # 2. Multi-Factor CaseClassificationProfile & Heterogeneous Completeness Disclosure
    profile = session.scalar(
        select(CaseClassificationProfile).where(
            CaseClassificationProfile.event_entity_id == ent.id
        )
    )
    if (
        profile is not None
        and _check_synthetic_guard(
            allow_synthetic=syn_ok,
            record_label=f"CaseClassificationProfile {profile.ark_id}",
            record_id=profile.id,
            is_synthetic_flag=profile.is_synthetic,
        )
        is None
        and "seg_case_classification_profile" not in existing_segment_ids
    ):
        needs_r3_redaction = (
            ent.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
            or profile.redacted_dimension_count > 0
            or r3 is not None
        )
        safe_note = _sanitize_template_prose(
            profile.scope_and_completeness_note, redact_r3_pii=needs_r3_redaction
        )
        narrative_runs.append(
            AnchoredTextRun(
                segment_id="seg_case_classification_profile",
                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                template_text=(
                    f"Case Classification & Completeness Profile ({profile.ark_id}): "
                    f"scale_stratum={profile.scale_stratum}; "
                    f"media_salience_tier={profile.media_salience_tier}; "
                    f"legal_track_posture={profile.legal_track_posture}; "
                    f"observed_dimension_ratio={profile.observed_dimension_ratio:.3f}; "
                    f"unobserved_dimension_count={profile.unobserved_dimension_count}; "
                    f"redacted_dimension_count={profile.redacted_dimension_count}. "
                    f"Scope & completeness note: {safe_note} "
                    "Anchored across {{metric:profile_supporting_spans}} verified witness span(s)."
                ),
                assertion_ids=supporting_assertion_ids,
                evidence_span_ids=supporting_span_ids,
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="profile_supporting_spans",
                        assertion_id=lead_asrt.id,
                        metric_name="supporting_evidence_span_count",
                    ),
                ),
                epistemic_status=badge,
            )
        )

def _append_named_entity_r3_context_if_matched(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    narrative_runs: list[AnchoredTextRun],
    upstream_specs: list[tuple[str, UUID, str, str, str]],
) -> None:
    """Attach R3 firewall & CaseClassificationProfile when a statistical/forecast query names an entity."""
    named_ent = _select_explicit_named_entity(
        session, q, comms=comms, roles=roles, syn_ok=syn_ok
    )
    if named_ent is None:
        return
    named_pairs = _published_assertions_for_entity_or_corpus(
        session,
        entity_id=named_ent.id,
        caller_communities=comms,
        caller_roles=roles,
        allow_synthetic=syn_ok,
    )
    entity_scoped_pairs = [
        (a, rev)
        for a, rev in named_pairs
        if a.subject_entity_id == named_ent.id or a.object_entity_id == named_ent.id
    ]
    if not entity_scoped_pairs:
        return
    named_lead_asrt, named_lead_rev = entity_scoped_pairs[0]
    named_spans = _first_usable_span_ids(
        session, named_lead_rev.id, comms=comms, roles=roles, syn_ok=syn_ok
    )
    named_badge = _badge_for_evidentiary_status(named_lead_rev.evidentiary_status)
    before_count = len(narrative_runs)
    _append_entity_classification_and_r3_runs(
        session,
        ent=named_ent,
        pairs=entity_scoped_pairs,
        lead_asrt=named_lead_asrt,
        span_ids=named_spans,
        badge=named_badge,
        comms=comms,
        roles=roles,
        syn_ok=syn_ok,
        narrative_runs=narrative_runs,
    )
    if len(narrative_runs) > before_count:
        for a, rev in entity_scoped_pairs:
            upstream_specs.append(
                ("ASSERTION", a.id, a.ark_id, rev.canonical_sha256, "CITED_ASSERTION")
            )

def _detect_entity_region(
    session: Session,
    ent: Entity,
    entity_pairs: list[tuple[Assertion, AssertionRevision]],
) -> Literal["NYC", "NY_STATE"] | None:
    """Detect whether `ent` has a verified NYC or New York State geographic match."""
    text_parts: list[str] = [ent.canonical_label or "", ent.description or ""]
    seen_place_ids: set[UUID] = set()
    for asrt, _ in entity_pairs:
        if asrt.place_id is not None and asrt.place_id not in seen_place_ids:
            seen_place_ids.add(asrt.place_id)
            place = session.get(Place, asrt.place_id)
            if place is not None and place.canonical_name:
                text_parts.append(place.canonical_name)

    region_norm = _normalize_analytical_haystack(" ".join(text_parts))
    region_norm = region_norm.replace(" new york times ", " ")

    if any(m in region_norm for m in _CASE_NYC_UNAMBIGUOUS_MARKERS):
        return "NYC"
    if (" new york " in region_norm or " ny " in region_norm) and any(
        m in region_norm for m in _CASE_NYC_CONTEXTUAL_MARKERS
    ):
        return "NYC"
    if any(m in region_norm for m in _CASE_NY_STATE_MARKERS):
        return "NY_STATE"
    return None

def _find_regional_analytical_run(
    session: Session,
    *,
    region_code: Literal["NYC", "NY_STATE"],
    syn_ok: bool,
) -> tuple[AnalyticalRun, StatisticalDataset] | None:
    """Find the highest-priority non-retracted regional `AnalyticalRun` for `region_code`."""
    target_keys = (
        _NYC_REGIONAL_ANALYSIS_KEYS
        if region_code == "NYC"
        else _NY_STATE_REGIONAL_ANALYSIS_KEYS
    )
    candidates = session.scalars(
        select(AnalyticalRun)
        .where(AnalyticalRun.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value)
        .order_by(AnalyticalRun.created_at.desc(), AnalyticalRun.ark_id.asc())
    ).all()

    usable_by_key: dict[str, tuple[AnalyticalRun, StatisticalDataset]] = {}
    for run in candidates:
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"AnalyticalRun {run.ark_id}",
                record_id=run.id,
            )
            is not None
        ):
            continue
        ds = session.get(StatisticalDataset, run.dataset_id)
        if ds is None:
            continue
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"StatisticalDataset {ds.ark_id}",
                record_id=ds.id,
                is_synthetic_flag=ds.is_synthetic,
            )
            is not None
        ):
            continue
        spec_ast = run.spec_ast_json if isinstance(run.spec_ast_json, dict) else {}
        estimates_map = run.estimates_json if isinstance(run.estimates_json, dict) else {}
        run_key = str(spec_ast.get("analysis_key") or estimates_map.get("analysis_key") or "")
        if run_key in target_keys and run_key not in usable_by_key:
            usable_by_key[run_key] = (run, ds)

    for key in target_keys:
        if key in usable_by_key:
            return usable_by_key[key]
    return None

def _find_regional_abstained_forecast(
    session: Session,
    *,
    region_code: Literal["NYC", "NY_STATE"],
    syn_ok: bool,
) -> tuple[ForecastRegistration, StatisticalDataset] | None:
    """Find a matching non-retracted abstained regional `ForecastRegistration`."""
    candidates = session.scalars(
        select(ForecastRegistration)
        .where(
            ForecastRegistration.eligibility_gate_passed.is_(False),
            ForecastRegistration.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value,
        )
        .order_by(
            ForecastRegistration.preregistered_at.desc(),
            ForecastRegistration.ark_id.asc(),
        )
    ).all()

    nyc_match: tuple[ForecastRegistration, StatisticalDataset] | None = None
    ny_dcjs_match: tuple[ForecastRegistration, StatisticalDataset] | None = None
    for fc in candidates:
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"ForecastRegistration {fc.ark_id}",
                record_id=fc.id,
            )
            is not None
        ):
            continue
        ds = session.get(StatisticalDataset, fc.dataset_id)
        if ds is None:
            continue
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"StatisticalDataset {ds.ark_id}",
                record_id=ds.id,
                is_synthetic_flag=ds.is_synthetic,
            )
            is not None
        ):
            continue
        model_spec = fc.model_spec_json if isinstance(fc.model_spec_json, dict) else {}
        forecast_key = str(model_spec.get("forecast_key") or "")
        fc_scope_norm = _normalize_analytical_haystack(
            " ".join(
                [
                    ds.slug or "",
                    fc.target_quantity or "",
                    fc.geographic_scope or "",
                    forecast_key,
                ]
            )
        )
        fc_is_nyc = any(m in fc_scope_norm for m in _FORECAST_NYC_RECORD_MARKERS)
        fc_is_ny_dcjs = (not fc_is_nyc) and any(
            m in fc_scope_norm for m in _FORECAST_NY_DCJS_RECORD_MARKERS
        )
        if fc_is_nyc and nyc_match is None:
            nyc_match = (fc, ds)
        elif fc_is_ny_dcjs and ny_dcjs_match is None:
            ny_dcjs_match = (fc, ds)

    if region_code == "NYC":
        return nyc_match or ny_dcjs_match
    return ny_dcjs_match

def _append_cross_modal_case_context(
    session: Session,
    *,
    modality: QueryModality,
    ent: Entity,
    pairs: list[tuple[Assertion, AssertionRevision]],
    lead_asrt: Assertion,
    span_ids: tuple[UUID, ...],
    badge: EpistemicBadge,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    bindings: list[DataBindingRef],
    narrative_runs: list[AnchoredTextRun],
    view_blocks: list[ViewBlock],
    upstream_specs: list[tuple[str, UUID, str, str, str]],
) -> None:
    """Enrich entity case briefings with relational constellation, regional econometrics, and forecast abstention."""
    entity_pairs = [
        (a, rev)
        for a, rev in pairs
        if a.subject_entity_id == ent.id or a.object_entity_id == ent.id
    ]
    if not entity_pairs:
        return

    supporting_assertion_ids = tuple(a.id for a, _ in entity_pairs)
    ordered_spans: list[UUID] = list(span_ids)
    seen_spans: set[UUID] = set(ordered_spans)
    for _, rev in entity_pairs:
        for sp_id in _first_usable_span_ids(
            session, rev.id, comms=comms, roles=roles, syn_ok=syn_ok
        ):
            if sp_id not in seen_spans:
                seen_spans.add(sp_id)
                ordered_spans.append(sp_id)
    if not ordered_spans:
        return

    supporting_span_ids = tuple(ordered_spans)
    case_lead_asrt = (
        lead_asrt
        if (lead_asrt.subject_entity_id == ent.id or lead_asrt.object_entity_id == ent.id)
        else entity_pairs[0][0]
    )
    needs_r3_redaction = ent.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value or any(
        a.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value for a, _ in entity_pairs
    )
    safe_ent_label = _sanitize_template_prose(
        ent.canonical_label, redact_r3_pii=needs_r3_redaction
    )

    existing_segment_ids = {run.segment_id for run in narrative_runs}
    existing_binding_ids = {b.binding_id for b in bindings}
    existing_block_ids = {blk.block_id for blk in view_blocks}

    # ------------------------------------------------------------------
    # A. Verified Relational Constellation & Linked Falsifiable Hypotheses
    # ------------------------------------------------------------------
    incident_rels = session.scalars(
        select(HistoricalRelationship)
        .where(
            (HistoricalRelationship.from_entity_id == ent.id)
            | (HistoricalRelationship.to_entity_id == ent.id)
        )
        .order_by(HistoricalRelationship.ark_id.asc())
    ).all()

    usable_rels: list[HistoricalRelationship] = []
    neighbor_labels: list[str] = []
    seen_neighbor_ids: set[UUID] = set()
    for rel in incident_rels:
        if not syn_ok and is_synthetic_uuid(rel.id):
            continue
        if rel.backing_assertion_id is not None:
            b_asrt = session.get(Assertion, rel.backing_assertion_id)
            if b_asrt is None:
                continue
            b_ok, _ = _is_assertion_usable(
                session,
                b_asrt,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            if not b_ok:
                continue
        from_ent = session.get(Entity, rel.from_entity_id)
        to_ent = session.get(Entity, rel.to_entity_id)
        if from_ent is None or to_ent is None:
            continue
        f_ok, _ = _is_entity_usable(
            session, from_ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        t_ok, _ = _is_entity_usable(
            session, to_ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        if not (f_ok and t_ok):
            continue
        usable_rels.append(rel)
        neighbor = to_ent if rel.from_entity_id == ent.id else from_ent
        if neighbor.id != ent.id and neighbor.id not in seen_neighbor_ids:
            seen_neighbor_ids.add(neighbor.id)
            n_redact = (
                neighbor.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
                or neighbor.is_living_person
            )
            neighbor_labels.append(
                _sanitize_template_prose(neighbor.canonical_label, redact_r3_pii=n_redact)
            )

    entity_assertion_id_strs = {str(a.id) for a, _ in entity_pairs}
    linked_hyps: list[ConnectionHypothesisRecord] = []
    hyp_titles: list[str] = []
    seen_hyp_titles: set[str] = set()
    for hyp in session.scalars(
        select(ConnectionHypothesisRecord).order_by(ConnectionHypothesisRecord.ark_id.asc())
    ).all():
        if not syn_ok and is_synthetic_uuid(hyp.id):
            continue
        if (hyp.status or "").upper() in {"RETRACTED", "TOMBSTONED", "INVALIDATED"}:
            continue
        supp_strs = {str(x) for x in (hyp.supporting_assertion_ids_json or [])}
        matches_ent = (
            hyp.from_entity_id == ent.id
            or hyp.to_entity_id == ent.id
            or bool(supp_strs & entity_assertion_id_strs)
        )
        if not matches_ent:
            continue
        h_from = session.get(Entity, hyp.from_entity_id)
        h_to = session.get(Entity, hyp.to_entity_id)
        if h_from is None or h_to is None:
            continue
        hf_ok, _ = _is_entity_usable(
            session, h_from, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        ht_ok, _ = _is_entity_usable(
            session, h_to, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        if not (hf_ok and ht_ok):
            continue
        linked_hyps.append(hyp)
        safe_title = _sanitize_template_prose(hyp.title, redact_r3_pii=needs_r3_redaction)
        if safe_title and safe_title not in seen_hyp_titles:
            seen_hyp_titles.add(safe_title)
            hyp_titles.append(safe_title)
        for peer in (h_from, h_to):
            if peer.id != ent.id and peer.id not in seen_neighbor_ids:
                seen_neighbor_ids.add(peer.id)
                p_redact = (
                    peer.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
                    or peer.is_living_person
                )
                neighbor_labels.append(
                    _sanitize_template_prose(peer.canonical_label, redact_r3_pii=p_redact)
                )

    if usable_rels or linked_hyps:
        if (
            modality != QueryModality.RELATIONAL
            and "case_relational_subgraph" not in existing_binding_ids
            and "blk_case_relational_constellation" not in existing_block_ids
        ):
            rel_sha = _compute_binding_target_sha256(
                session,
                source_kind="entity_lineage_subgraph",
                target_artifact_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            bindings.append(
                DataBindingRef(
                    binding_id="case_relational_subgraph",
                    source_kind="entity_lineage_subgraph",
                    target_artifact_id=ent.id,
                    expected_content_sha256=rel_sha,
                    projected_fields=(
                        "edge_ark",
                        "from_entity_label",
                        "to_entity_label",
                        "relation_type",
                        "relationship_semantics",
                        "hop_depth",
                        "supporting_span_count",
                        "independent_chain_count",
                        "valid_edtf",
                    ),
                )
            )
            existing_binding_ids.add("case_relational_subgraph")
            view_blocks.append(
                RelationalSubgraphBlock(
                    block_id="blk_case_relational_constellation",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    title_semantic=f"Verified Relational Constellation: {ent.canonical_label}",
                    data_binding_id="case_relational_subgraph",
                    max_verified_hops=2,
                    allowed_connection_classes=(
                        "INSTITUTIONAL_OR_LEGAL_LINEAGE",
                        "ACTOR_OR_CAPITAL_CONTINUITY",
                        "SPATIAL_BOUNDARY_PERSISTENCE",
                        "SHARED_CAUSAL_MECHANISM_HYPOTHESIS",
                    ),
                    require_edge_evidence_counts=True,
                    require_contrast_and_negative_controls=True,
                )
            )
            existing_block_ids.add("blk_case_relational_constellation")

        if "seg_case_connections" not in existing_segment_ids:
            neighbor_clause = (
                f" Connected entities: {'; '.join(neighbor_labels[:5])}."
                if neighbor_labels
                else ""
            )
            hyp_clause = (
                f" Linked falsifiable connection hypotheses ({len(linked_hyps)}): "
                f"{'; '.join(hyp_titles[:3])}."
                if hyp_titles
                else ""
            )
            narrative_runs.append(
                AnchoredTextRun(
                    segment_id="seg_case_connections",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=(
                        f"Verified Relational Constellation ({safe_ent_label}): "
                        f"{len(usable_rels)} verified historical relationship edge(s)."
                        f"{neighbor_clause}{hyp_clause} "
                        "Corroborated across {{metric:case_conn_independent_chains}} "
                        "independent provenance chain(s)."
                    ),
                    assertion_ids=supporting_assertion_ids,
                    evidence_span_ids=supporting_span_ids,
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="case_conn_independent_chains",
                            assertion_id=case_lead_asrt.id,
                            metric_name="independent_provenance_chain_count",
                        ),
                    ),
                    epistemic_status=badge,
                )
            )
            existing_segment_ids.add("seg_case_connections")

    # ------------------------------------------------------------------
    # B. Regional Econometric Context (CONTEXTUAL)
    # ------------------------------------------------------------------
    region_code = _detect_entity_region(session, ent, entity_pairs)
    if region_code is None:
        return
    region_label = "New York City (5 Boroughs)" if region_code == "NYC" else "New York State (62 Counties)"

    emitted_stat_block = False
    reg_is_manski = False
    reg_match = _find_regional_analytical_run(
        session, region_code=region_code, syn_ok=syn_ok
    )
    if (
        reg_match is not None
        and "case_regional_analytical_run" not in existing_binding_ids
        and "seg_case_statistical_context" not in existing_segment_ids
        and "blk_case_statistical_context" not in existing_block_ids
    ):
        reg_run, reg_ds = reg_match
        reg_is_manski = (
            "MANSKI" in reg_run.method_family.upper()
            or "PARTIAL" in reg_run.method_family.upper()
            or "manski_bounds" in (reg_run.uncertainty_json or {})
            or str((reg_run.uncertainty_json or {}).get("uncertainty_semantics", "")).upper()
            == "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS"
        )
        reg_badge = (
            EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS
            if reg_is_manski
            else EpistemicBadge.CORROBORATED
        )
        reg_rows_preview = _extract_analytical_run_rows(reg_run)
        reg_cols = (
            tuple(reg_rows_preview[0].keys())
            if reg_rows_preview
            else ("metric", "estimate", "lower_bound", "upper_bound")
        )
        reg_first_est_key = next(
            (
                k
                for k, v in sorted((reg_run.estimates_json or {}).items())
                if isinstance(v, (int, float))
                and not isinstance(v, bool)
                and (not isinstance(v, float) or math.isfinite(v))
            ),
            next(
                (
                    k
                    for k, v in sorted((reg_run.estimates_json or {}).items())
                    if isinstance(v, str)
                ),
                "method_family",
            ),
        )

        bindings.append(
            DataBindingRef(
                binding_id="case_regional_analytical_run",
                source_kind="analytical_run_table",
                target_artifact_id=reg_run.id,
                expected_content_sha256=reg_run.canonical_sha256,
                projected_fields=reg_cols,
            )
        )
        existing_binding_ids.add("case_regional_analytical_run")

        safe_ds_title = _sanitize_template_prose(reg_ds.title)
        backdrop_note = (
            "Partial-identification Manski bounds enforce forbid_central_point_line=True "
            "under MNAR police non-reporting regimes and provide ecological context only "
            "(never inferring individual motive from aggregate rates)."
            if reg_is_manski
            else "Aggregate county/borough econometric context provides ecological background "
            "only and never infers individual motive from regional rates."
        )
        narrative_runs.append(
            AnchoredTextRun(
                segment_id="seg_case_statistical_context",
                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                template_text=(
                    f"Regional Econometric Context ({region_label}) for {safe_ent_label}: "
                    f"Verified run ({reg_run.method_family}) on {safe_ds_title} reports "
                    f"{reg_first_est_key} = {{{{metric:case_stat_est}}}} across "
                    "{{metric:case_stat_rows}} observation row(s). "
                    f"{backdrop_note}"
                ),
                assertion_ids=supporting_assertion_ids,
                evidence_span_ids=supporting_span_ids,
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="case_stat_est",
                        analytical_run_id=reg_run.id,
                        metric_name=reg_first_est_key,
                    ),
                    MetricTokenPointer(
                        token_key="case_stat_rows",
                        dataset_id=reg_ds.id,
                        metric_name="row_count",
                    ),
                ),
                epistemic_status=reg_badge,
            )
        )
        existing_segment_ids.add("seg_case_statistical_context")

        reg_x_field = "year" if "year" in reg_cols else reg_cols[0]
        reg_x_sem: ChannelSemanticType = (
            "temporal_instant" if reg_x_field == "year" else "nominal_category"
        )
        if reg_is_manski:
            reg_lo = (
                "lower_bound"
                if "lower_bound" in reg_cols
                else reg_cols[min(1, len(reg_cols) - 1)]
            )
            reg_hi = (
                "upper_bound" if "upper_bound" in reg_cols else reg_cols[-1]
            )
            view_blocks.append(
                GrammarVisualBlock(
                    block_id="blk_case_statistical_context",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    modality=QueryModality.STATISTICAL_CAUSAL,
                    title_semantic=(
                        f"Regional Partial-Identification Bounds ({region_label}): "
                        f"{reg_run.research_question}"
                    ),
                    data_binding_id="case_regional_analytical_run",
                    mark_intent="manski_bounds_bracket",
                    encodings={
                        "x": ChannelEncoding(
                            field=reg_x_field,
                            semantic_type=reg_x_sem,
                        ),
                        "y_lower": ChannelEncoding(
                            field=reg_lo,
                            semantic_type="quantitative_measure",
                            denominator_note=reg_ds.denominator_methodology,
                        ),
                        "y_upper": ChannelEncoding(
                            field=reg_hi,
                            semantic_type="quantitative_measure",
                            denominator_note=reg_ds.denominator_methodology,
                        ),
                    },
                    uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
                    forbid_central_point_line=True,
                )
            )
        else:
            reg_y_field = (
                "estimate"
                if "estimate" in reg_cols
                else reg_cols[min(1, len(reg_cols) - 1)]
            )
            view_blocks.append(
                GrammarVisualBlock(
                    block_id="blk_case_statistical_context",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    modality=QueryModality.STATISTICAL_CAUSAL,
                    title_semantic=(
                        f"Regional Econometric Backdrop ({region_label}): "
                        f"{reg_run.research_question}"
                    ),
                    data_binding_id="case_regional_analytical_run",
                    mark_intent="distribution_interval_strip",
                    encodings={
                        "x": ChannelEncoding(
                            field=reg_x_field,
                            semantic_type=reg_x_sem,
                        ),
                        "y": ChannelEncoding(
                            field=reg_y_field,
                            semantic_type="quantitative_measure",
                            denominator_note=reg_ds.denominator_methodology,
                        ),
                    },
                    uncertainty_semantics=UncertaintySemantics.SAMPLING_CONFIDENCE_INTERVAL,
                )
            )
        existing_block_ids.add("blk_case_statistical_context")
        emitted_stat_block = True

        upstream_specs.append(
            (
                "DATASET",
                reg_ds.id,
                reg_ds.ark_id,
                reg_ds.parquet_sha256,
                "REGIONAL_CONTEXT_DATASET",
            )
        )
        upstream_specs.append(
            (
                "ANALYTICAL_RUN",
                reg_run.id,
                reg_run.ark_id,
                reg_run.canonical_sha256,
                "REGIONAL_CONTEXT_RUN",
            )
        )

    # ------------------------------------------------------------------
    # C. Regional Forecast Abstention Companion (SCHOLARLY)
    # ------------------------------------------------------------------
    fc_match = _find_regional_abstained_forecast(
        session, region_code=region_code, syn_ok=syn_ok
    )
    if (
        fc_match is not None
        and "blk_case_forecast_abstention" not in existing_block_ids
        and "seg_case_forecast_abstention" not in existing_segment_ids
    ):
        reg_fc, reg_fc_ds = fc_match
        gate_code = _normalize_failed_gate(reg_fc.failed_gate_code)
        raw_rationale = (reg_fc.abstention_rationale or "").strip()
        if raw_rationale:
            safe_rationale = _sanitize_template_prose(raw_rationale)
            obs_template = (
                f"{safe_rationale} "
                "(Evaluated across {{metric:case_fc_obs_horizon}} horizon period(s); "
                "gate: {{metric:case_fc_obs_gate}}.)"
            )
        else:
            obs_template = (
                "Observed regional administrative counts confound latent incidence with "
                "unidentified institutional reporting probability across "
                "{{metric:case_fc_obs_horizon}} horizon period(s) "
                "({{metric:case_fc_obs_gate}})."
            )
        obs_run = AnchoredTextRun(
            segment_id="seg_case_forecast_obstruction",
            min_disclosure_depth=DisclosureDepth.SCHOLARLY,
            template_text=obs_template,
            metric_tokens=(
                MetricTokenPointer(
                    token_key="case_fc_obs_horizon",
                    forecast_registration_id=reg_fc.id,
                    metric_name="horizon_periods",
                ),
                MetricTokenPointer(
                    token_key="case_fc_obs_gate",
                    forecast_registration_id=reg_fc.id,
                    metric_name="failed_gate_code",
                ),
            ),
            epistemic_status=EpistemicBadge.METHODOLOGICAL_ABSTENTION,
        )
        unlock_reqs = tuple(
            str(item)
            for item in (reg_fc.invalidation_conditions_json or [])
            if str(item).strip()
        ) or (
            "Independent capture-recapture (MSE) or representative victimization survey audit",
            "Consistent reporting regime without unmodeled statutory reclassification",
        )
        view_blocks.append(
            AbstentionDiagnosticBlock(
                block_id="blk_case_forecast_abstention",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                failed_gate=gate_code,
                requested_target_description=(
                    f"{reg_fc.target_quantity} ({reg_fc.geographic_scope})"
                ),
                formal_obstruction_summary=obs_run,
                fallback_bounds_block_id=(
                    "blk_case_statistical_context"
                    if (emitted_stat_block and reg_is_manski)
                    else None
                ),
                unlock_requirements=unlock_reqs,
            )
        )
        existing_block_ids.add("blk_case_forecast_abstention")

        safe_fc_target = _sanitize_template_prose(reg_fc.target_quantity)
        safe_fc_scope = _sanitize_template_prose(reg_fc.geographic_scope)
        narrative_runs.append(
            AnchoredTextRun(
                segment_id="seg_case_forecast_abstention",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    f"Regional Forecast Abstention Companion ({region_label}): "
                    f"Sonderance abstains from point/fan forecasting of {safe_fc_target} "
                    f"({safe_fc_scope}) over {{{{metric:case_fc_horizon}}}} horizon period(s) "
                    "due to {{metric:case_fc_gate}}, directing readers to partial-identification "
                    "bounds rather than unidentifiable police-count extrapolations."
                ),
                assertion_ids=supporting_assertion_ids,
                evidence_span_ids=supporting_span_ids,
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="case_fc_gate",
                        forecast_registration_id=reg_fc.id,
                        metric_name="failed_gate_code",
                    ),
                    MetricTokenPointer(
                        token_key="case_fc_horizon",
                        forecast_registration_id=reg_fc.id,
                        metric_name="horizon_periods",
                    ),
                ),
                epistemic_status=EpistemicBadge.METHODOLOGICAL_ABSTENTION,
            )
        )
        existing_segment_ids.add("seg_case_forecast_abstention")

        upstream_specs.append(
            (
                "DATASET",
                reg_fc_ds.id,
                reg_fc_ds.ark_id,
                reg_fc_ds.parquet_sha256,
                "REGIONAL_FORECAST_DATASET",
            )
        )
        upstream_specs.append(
            (
                "FORECAST",
                reg_fc.id,
                reg_fc.ark_id,
                reg_fc.preregistration_sha256,
                "REGIONAL_FORECAST_ABSTENTION",
            )
        )

