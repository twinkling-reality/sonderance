"""Deterministic modality classification and Ring-1 entity/run/forecast retrieval."""

from __future__ import annotations

import unicodedata
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.models import (
    AnalyticalRun,
    Entity,
    EntityAlias,
    ForecastRegistration,
    StatisticalDataset,
)
from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_entity_usable,
    _published_assertions_for_entity_or_corpus,
)
from sonderance.understanding.compiler.lexicons import (
    _ANALYTICAL_DOMAIN_MARKERS,
    _ANALYTICAL_ESTIMATOR_FAMILIES,
    _DID_UPPER_RE,
    _DISPUTE_KEYWORDS,
    _EVERYDAY_ENTITY_SHORTHAND_MAP,
    _EXPLICIT_ENTITY_GENERIC_TOKENS,
    _FORECAST_EXPLICIT_SURVEY_TOKENS,
    _FORECAST_KEYWORDS,
    _FORECAST_NATIONAL_FBI_MARKERS,
    _FORECAST_NY_DCJS_RECORD_MARKERS,
    _FORECAST_NY_STATE_QUERY_MARKERS,
    _FORECAST_NYC_QUERY_MARKERS,
    _FORECAST_NYC_RECORD_MARKERS,
    _FORECAST_POLICE_ADMIN_QUERY_MARKERS,
    _FORECAST_SURVEY_QUERY_MARKERS,
    _RELATIONAL_KEYWORDS,
    _SPATIAL_KEYWORDS,
    _STATISTICAL_KEYWORDS,
    _STATISTICAL_POLICY_ENTITY_MARKERS,
    _fold_token,
    _has_non_latin,
    _normalize_analytical_haystack,
    _phrase_in_text,
    _tokenize_query_text,
)
from sonderance.understanding.compiler.types import (
    PlanVerificationError,
    UnderstandingQuery,
    _ensure_query,
)
from sonderance.understanding.contracts import FreshnessStatus, QueryModality


def classify_modality(query: UnderstandingQuery | str) -> QueryModality:
    q = _ensure_query(query)
    if q.modality_hint is not None:
        return q.modality_hint
    if q.focal_forecast_id is not None:
        return QueryModality.FORECAST_OR_ABSTENTION
    if q.focal_analytical_run_id is not None:
        return QueryModality.STATISTICAL_CAUSAL
    if len(q.competing_assertion_ids) >= 2:
        return QueryModality.EVIDENTIARY_DISPUTE

    text_lower = f" {q.query_text.lower()} "
    if any(kw in text_lower for kw in _FORECAST_KEYWORDS):
        return QueryModality.FORECAST_OR_ABSTENTION
    is_policy_statistical_ref = any(
        marker in text_lower for marker in _STATISTICAL_POLICY_ENTITY_MARKERS
    )
    if (
        any(kw in text_lower for kw in _STATISTICAL_KEYWORDS)
        or _DID_UPPER_RE.search(q.query_text) is not None
        or ("statistical" in text_lower and not is_policy_statistical_ref)
    ):
        return QueryModality.STATISTICAL_CAUSAL
    if any(kw in text_lower for kw in _DISPUTE_KEYWORDS):
        return QueryModality.EVIDENTIARY_DISPUTE
    if any(kw in text_lower for kw in _RELATIONAL_KEYWORDS):
        return QueryModality.RELATIONAL
    if any(kw in text_lower for kw in _SPATIAL_KEYWORDS):
        return QueryModality.SPATIAL
    if q.focal_dataset_id is not None and q.focal_entity_id is None:
        return QueryModality.STATISTICAL_CAUSAL
    return QueryModality.CHRONOLOGICAL

def _load_usable_entities_and_aliases(
    session: Session,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
) -> tuple[set[UUID], list[Entity], list[Entity], dict[UUID, list[str]]]:
    pairs = _published_assertions_for_entity_or_corpus(
        session,
        entity_id=None,
        caller_communities=comms,
        caller_roles=roles,
        allow_synthetic=syn_ok,
    )
    published_entity_ids: set[UUID] = set()
    fallback_published_subjects: list[Entity] = []
    seen_fallback_ids: set[UUID] = set()
    for asrt, _ in pairs:
        published_entity_ids.add(asrt.subject_entity_id)
        if asrt.object_entity_id is not None:
            published_entity_ids.add(asrt.object_entity_id)
        if asrt.subject_entity_id not in seen_fallback_ids:
            subj = session.get(Entity, asrt.subject_entity_id)
            if subj is not None:
                ok, _ = _is_entity_usable(
                    session,
                    subj,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                if ok:
                    seen_fallback_ids.add(subj.id)
                    fallback_published_subjects.append(subj)

    all_entities = session.scalars(select(Entity).order_by(Entity.ark_id.asc())).all()
    usable_entities: list[Entity] = []
    for ent in all_entities:
        ok, _ = _is_entity_usable(
            session, ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        if ok:
            usable_entities.append(ent)

    aliases_by_entity: dict[UUID, list[str]] = {}
    for alias_row in session.scalars(
        select(EntityAlias).order_by(EntityAlias.entity_id.asc(), EntityAlias.name_variant.asc())
    ).all():
        aliases_by_entity.setdefault(alias_row.entity_id, []).append(alias_row.name_variant)

    return published_entity_ids, fallback_published_subjects, usable_entities, aliases_by_entity

def _match_entity_tiers_1_2(
    *,
    query_text: str,
    usable_entities: list[Entity],
    published_entity_ids: set[UUID],
    aliases_by_entity: dict[UUID, list[str]],
) -> Entity | None:
    q_lower = (
        unicodedata.normalize("NFC", query_text)
        .lower()
        .replace('"', "'")
        .replace("\u201c", "'")
        .replace("\u201d", "'")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .strip()
    )
    q_folded_lower = _fold_token(q_lower) if not _has_non_latin(q_lower) else q_lower
    q_tokens_list = _tokenize_query_text(query_text, filter_stopwords=True)
    q_non_latin_tokens: list[str] = [
        tok for tok in q_tokens_list if _has_non_latin(tok) and len(tok) >= 2
    ]
    if _has_non_latin(q_lower) and len(q_lower) >= 2 and q_lower not in q_non_latin_tokens:
        q_non_latin_tokens.append(q_lower)

    # Tier 1: Exact full substring match of Entity.canonical_label.lower() in q_lower
    tier1_matches: list[tuple[int, int, str, Entity]] = []
    for ent in usable_entities:
        label_lower = unicodedata.normalize("NFC", ent.canonical_label).lower().strip()
        min_len = 2 if _has_non_latin(label_lower) else 3
        if len(label_lower) >= min_len and (
            _phrase_in_text(label_lower, q_lower)
            or (
                not _has_non_latin(label_lower)
                and _phrase_in_text(_fold_token(label_lower), q_folded_lower)
            )
        ):
            pub_rank = 0 if ent.id in published_entity_ids else 1
            tier1_matches.append((-len(label_lower), pub_rank, ent.ark_id, ent))
    if tier1_matches:
        tier1_matches.sort(key=lambda item: (item[0], item[1], item[2]))
        return tier1_matches[0][3]

    # Tier 2: Exact full substring match of any EntityAlias.name_variant.lower() in q_lower
    # (plus non-Latin query token match inside multilingual EntityAlias strings, e.g. "高慧民")
    tier2_matches: list[tuple[int, int, int, str, Entity]] = []
    for ent in usable_entities:
        best_subtier = 0
        best_len = 0
        for alias_raw in aliases_by_entity.get(ent.id, ()):
            alias_lower = unicodedata.normalize("NFC", alias_raw).lower().strip()
            if not alias_lower:
                continue
            is_nl = _has_non_latin(alias_lower)
            min_len = 2 if is_nl else 3
            if len(alias_lower) >= min_len and (
                _phrase_in_text(alias_lower, q_lower)
                or (not is_nl and _phrase_in_text(_fold_token(alias_lower), q_folded_lower))
            ):
                if (2, len(alias_lower)) > (best_subtier, best_len):
                    best_subtier = 2
                    best_len = len(alias_lower)
            elif is_nl and q_non_latin_tokens:
                matched_nl_len = sum(len(tok) for tok in q_non_latin_tokens if tok in alias_lower)
                if matched_nl_len > 0 and (1, matched_nl_len) > (best_subtier, best_len):
                    best_subtier = 1
                    best_len = matched_nl_len
        if best_subtier > 0:
            pub_rank = 0 if ent.id in published_entity_ids else 1
            tier2_matches.append((-best_subtier, -best_len, pub_rank, ent.ark_id, ent))
    if tier2_matches:
        tier2_matches.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        return tier2_matches[0][4]

    # Tier 2B: Everyday general-reader shorthand expansion (e.g., "Brown v. Board" -> Brown v. Board of Education)
    # Prioritize earliest-mentioned focal subject when comparing two cases (e.g., Jacky Liang vs. Vincent Chin)
    shorthand_matches: list[tuple[int, int, int, str, Entity]] = []
    for shorthand, canonical_substr in _EVERYDAY_ENTITY_SHORTHAND_MAP:
        pos = q_lower.find(shorthand)
        if pos < 0:
            pos = q_folded_lower.find(_fold_token(shorthand))
        if pos >= 0 and (
            _phrase_in_text(shorthand, q_lower)
            or _phrase_in_text(_fold_token(shorthand), q_folded_lower)
        ):
            for ent in usable_entities:
                lbl_l = unicodedata.normalize("NFC", ent.canonical_label).lower()
                if canonical_substr in lbl_l:
                    pub_rank = 0 if ent.id in published_entity_ids else 1
                    shorthand_matches.append((pos, -len(shorthand), pub_rank, ent.ark_id, ent))
    if shorthand_matches:
        shorthand_matches.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        return shorthand_matches[0][4]

    return None

def _select_anchor_entity(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
) -> Entity:
    if q.focal_entity_id is not None:
        ent = session.get(Entity, q.focal_entity_id)
        if ent is None:
            raise PlanVerificationError(f"Focal Entity {q.focal_entity_id} not found.")
        ok, err = _is_entity_usable(
            session, ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        if not ok:
            raise PlanVerificationError(err or f"Entity {ent.id} unusable.")
        return ent

    (
        published_entity_ids,
        fallback_published_subjects,
        usable_entities,
        aliases_by_entity,
    ) = _load_usable_entities_and_aliases(
        session, comms=comms, roles=roles, syn_ok=syn_ok
    )

    if not usable_entities:
        raise PlanVerificationError("No published, accessible Entity available to compile plan.")

    matched_12 = _match_entity_tiers_1_2(
        query_text=q.query_text,
        usable_entities=usable_entities,
        published_entity_ids=published_entity_ids,
        aliases_by_entity=aliases_by_entity,
    )
    if matched_12 is not None:
        return matched_12

    q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))

    # Tier 3: Discriminative token-overlap scoring across canonical_label (3.0),
    # aliases (2.5), and description (0.5)
    if q_tokens:
        tier3_matches: list[tuple[float, int, str, Entity]] = []
        for ent in usable_entities:
            label_lower = unicodedata.normalize("NFC", ent.canonical_label).lower()
            label_tokens = set(_tokenize_query_text(ent.canonical_label, filter_stopwords=True))

            ent_aliases = aliases_by_entity.get(ent.id, ())
            alias_lowers = [unicodedata.normalize("NFC", a).lower() for a in ent_aliases]
            alias_tokens: set[str] = set()
            for alias_raw in ent_aliases:
                alias_tokens.update(_tokenize_query_text(alias_raw, filter_stopwords=True))

            desc_text = ent.description or ""
            desc_lower = unicodedata.normalize("NFC", desc_text).lower()
            desc_tokens = set(_tokenize_query_text(desc_text, filter_stopwords=True))

            label_hits = sum(
                1
                for tok in q_tokens
                if tok in label_tokens
                or (_has_non_latin(tok) and len(tok) >= 2 and tok in label_lower)
            )
            alias_hits = sum(
                1
                for tok in q_tokens
                if tok in alias_tokens
                or (
                    _has_non_latin(tok)
                    and len(tok) >= 2
                    and any(tok in al for al in alias_lowers)
                )
            )
            desc_hits = sum(
                1
                for tok in q_tokens
                if tok in desc_tokens
                or (_has_non_latin(tok) and len(tok) >= 2 and tok in desc_lower)
            )
            if (label_hits + alias_hits >= 1) or (desc_hits >= 2):
                score = 3.0 * label_hits + 2.5 * alias_hits + 0.5 * desc_hits
                pub_rank = 0 if ent.id in published_entity_ids else 1
                tier3_matches.append((-score, pub_rank, ent.ark_id, ent))
        if tier3_matches:
            tier3_matches.sort(key=lambda item: (item[0], item[1], item[2]))
            return tier3_matches[0][3]

    # Tier 4: Fallback to first usable published entity (exact existing fallback order)
    if fallback_published_subjects:
        return fallback_published_subjects[0]
    return usable_entities[0]

def _select_explicit_named_entity(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
) -> Entity | None:
    """Return an `Entity` only when explicitly referenced via focal ID or Tiers 1-3 matching.

    Unlike `_select_anchor_entity`, this helper NEVER falls back to an arbitrary Tier 4
    corpus entity and filters generic statistical/geographic vocabulary in Tier 3 so
    purely aggregate statistical or forecast queries do not attach unrelated case envelopes.
    """
    if q.focal_entity_id is not None:
        ent = session.get(Entity, q.focal_entity_id)
        if ent is None:
            return None
        ok, _ = _is_entity_usable(
            session, ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
        )
        return ent if ok else None

    (
        published_entity_ids,
        _,
        usable_entities,
        aliases_by_entity,
    ) = _load_usable_entities_and_aliases(
        session, comms=comms, roles=roles, syn_ok=syn_ok
    )
    if not usable_entities:
        return None

    matched_12 = _match_entity_tiers_1_2(
        query_text=q.query_text,
        usable_entities=usable_entities,
        published_entity_ids=published_entity_ids,
        aliases_by_entity=aliases_by_entity,
    )
    if matched_12 is not None:
        return matched_12

    q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))
    disc_q_tokens = {
        tok
        for tok in q_tokens
        if tok not in _EXPLICIT_ENTITY_GENERIC_TOKENS and not tok.isdigit()
    }
    if not disc_q_tokens:
        return None

    # Precompute label/alias token sets and corpus frequency to guard single-token matches
    ent_token_sets: list[tuple[Entity, str, set[str], list[str], set[str], str, set[str]]] = []
    token_entity_freq: dict[str, int] = {}
    for ent in usable_entities:
        label_lower = unicodedata.normalize("NFC", ent.canonical_label).lower()
        label_tokens = set(_tokenize_query_text(ent.canonical_label, filter_stopwords=True))

        ent_aliases = aliases_by_entity.get(ent.id, ())
        alias_lowers = [unicodedata.normalize("NFC", a).lower() for a in ent_aliases]
        alias_tokens: set[str] = set()
        for alias_raw in ent_aliases:
            alias_tokens.update(_tokenize_query_text(alias_raw, filter_stopwords=True))

        desc_text = ent.description or ""
        desc_lower = unicodedata.normalize("NFC", desc_text).lower()
        desc_tokens = set(_tokenize_query_text(desc_text, filter_stopwords=True))

        ent_token_sets.append(
            (ent, label_lower, label_tokens, alias_lowers, alias_tokens, desc_lower, desc_tokens)
        )
        for tok in label_tokens | alias_tokens:
            token_entity_freq[tok] = token_entity_freq.get(tok, 0) + 1

    tier3_matches: list[tuple[float, int, str, Entity]] = []
    for (
        ent,
        label_lower,
        label_tokens,
        alias_lowers,
        alias_tokens,
        desc_lower,
        desc_tokens,
    ) in ent_token_sets:
        matched_label_tokens = {
            tok
            for tok in disc_q_tokens
            if tok in label_tokens
            or (_has_non_latin(tok) and len(tok) >= 2 and tok in label_lower)
        }
        matched_alias_tokens = {
            tok
            for tok in disc_q_tokens
            if tok in alias_tokens
            or (
                _has_non_latin(tok)
                and len(tok) >= 2
                and any(tok in al for al in alias_lowers)
            )
        }
        matched_name_tokens = matched_label_tokens | matched_alias_tokens
        if not matched_name_tokens:
            continue

        distinct_name_hits = len(matched_name_tokens)
        has_non_latin_hit = any(
            _has_non_latin(tok) and len(tok) >= 2 for tok in matched_name_tokens
        )
        has_unique_proper_label_hit = any(
            len(tok) >= 6 and token_entity_freq.get(tok, 0) == 1
            for tok in matched_label_tokens
        )
        if not (distinct_name_hits >= 2 or has_non_latin_hit or has_unique_proper_label_hit):
            continue

        desc_hits = sum(
            1
            for tok in disc_q_tokens
            if tok in desc_tokens
            or (_has_non_latin(tok) and len(tok) >= 2 and tok in desc_lower)
        )
        score = (
            3.0 * len(matched_label_tokens)
            + 2.5 * len(matched_alias_tokens)
            + 0.5 * desc_hits
        )
        pub_rank = 0 if ent.id in published_entity_ids else 1
        tier3_matches.append((-score, pub_rank, ent.ark_id, ent))

    if tier3_matches:
        tier3_matches.sort(key=lambda item: (item[0], item[1], item[2]))
        return tier3_matches[0][3]
    return None

def _select_analytical_run(
    session: Session,
    q: UnderstandingQuery,
    *,
    syn_ok: bool,
    require_positive_match: bool = False,
    min_score: float = 0.0,
) -> AnalyticalRun | None:
    """Deterministically select the best matching usable `AnalyticalRun` for `q`."""
    if q.focal_analytical_run_id is not None:
        explicit = session.get(AnalyticalRun, q.focal_analytical_run_id)
        if explicit is None:
            return None
        if explicit.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            return None
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"AnalyticalRun {explicit.ark_id}",
                record_id=explicit.id,
            )
            is not None
        ):
            return None
        return explicit

    stmt = select(AnalyticalRun).where(
        AnalyticalRun.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value
    )
    if q.focal_dataset_id is not None:
        stmt = stmt.where(AnalyticalRun.dataset_id == q.focal_dataset_id)
    stmt = stmt.order_by(AnalyticalRun.created_at.desc(), AnalyticalRun.ark_id.asc())

    usable_candidates: list[tuple[AnalyticalRun, StatisticalDataset]] = []
    for candidate in session.scalars(stmt).all():
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"AnalyticalRun {candidate.ark_id}",
                record_id=candidate.id,
            )
            is not None
        ):
            continue
        ds = session.get(StatisticalDataset, candidate.dataset_id)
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
        usable_candidates.append((candidate, ds))

    if not usable_candidates:
        return None

    q_lower = q.query_text.lower()
    q_norm = _normalize_analytical_haystack(q.query_text)
    q_has_upper_did = _DID_UPPER_RE.search(q.query_text) is not None
    q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))

    scored: list[tuple[float, float, str, AnalyticalRun]] = []
    for run, ds in usable_candidates:
        spec_ast = run.spec_ast_json if isinstance(run.spec_ast_json, dict) else {}
        raw_method_cfg = spec_ast.get("method_config")
        method_cfg: dict[str, Any] = (
            raw_method_cfg if isinstance(raw_method_cfg, dict) else {}
        )
        estimates_map = run.estimates_json if isinstance(run.estimates_json, dict) else {}
        extra_spec = getattr(run, "spec_json", None)
        extra_spec_map = extra_spec if isinstance(extra_spec, dict) else {}

        analysis_key = str(
            spec_ast.get("analysis_key")
            or extra_spec_map.get("analysis_key")
            or estimates_map.get("analysis_key")
            or ""
        )
        estimator_parts = [
            run.method_family or "",
            str(getattr(run, "estimator_name", "") or ""),
            analysis_key,
            str(spec_ast.get("estimand_label") or ""),
            str(spec_ast.get("estimator") or ""),
            str(spec_ast.get("estimator_name") or ""),
            str(method_cfg.get("method") or ""),
            str(estimates_map.get("estimator_name") or ""),
        ]
        dataset_parts = [
            ds.slug or "",
            ds.title or "",
            ds.geographic_scope or "",
            ds.unit_of_analysis or "",
            str(spec_ast.get("unit_of_analysis") or ""),
        ]
        question_text = run.research_question or ""

        est_tokens = set(_tokenize_query_text(" ".join(estimator_parts), filter_stopwords=True))
        ds_tokens = set(_tokenize_query_text(" ".join(dataset_parts), filter_stopwords=True))
        rq_tokens = set(_tokenize_query_text(question_text, filter_stopwords=True))

        score = (
            4.0 * len(q_tokens & est_tokens)
            + 2.5 * len(q_tokens & ds_tokens)
            + 1.0 * len(q_tokens & rq_tokens)
        )

        run_norm = _normalize_analytical_haystack(
            " ".join([*estimator_parts, *dataset_parts, question_text])
        )
        for q_markers, run_markers in _ANALYTICAL_ESTIMATOR_FAMILIES:
            is_cs_did_family = "callaway" in q_markers
            q_hit = any(m in q_norm for m in q_markers) or (
                is_cs_did_family and q_has_upper_did and "synthetic" not in q_norm
            )
            r_hit = any(m in run_norm for m in run_markers)
            if q_hit and r_hit:
                score += 8.0

        for domain_markers in _ANALYTICAL_DOMAIN_MARKERS:
            if any(m in q_norm for m in domain_markers) and any(
                m in run_norm for m in domain_markers
            ):
                score += 4.0

        if analysis_key and analysis_key.lower() in q_lower:
            score += 10.0
        if ds.slug and ds.slug.lower() in q_lower:
            score += 10.0

        created_ts = run.created_at.timestamp() if run.created_at is not None else 0.0
        scored.append((-score, -created_ts, run.ark_id, run))

    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    best_neg_score, _, _, best_run = scored[0]
    best_score = -best_neg_score
    if best_score > 0.0 and best_score >= min_score:
        return best_run
    if require_positive_match:
        return None
    return usable_candidates[0][0]

def _select_forecast_registration(
    session: Session,
    q: UnderstandingQuery,
    *,
    syn_ok: bool,
) -> ForecastRegistration | None:
    """Deterministically select the best matching usable `ForecastRegistration` for `q`."""
    if q.focal_forecast_id is not None:
        explicit = session.get(ForecastRegistration, q.focal_forecast_id)
        if explicit is None:
            return None
        if explicit.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            return None
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"ForecastRegistration {explicit.ark_id}",
                record_id=explicit.id,
            )
            is not None
        ):
            return None
        explicit_ds = session.get(StatisticalDataset, explicit.dataset_id)
        if explicit_ds is None:
            return None
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"StatisticalDataset {explicit_ds.ark_id}",
                record_id=explicit_ds.id,
                is_synthetic_flag=explicit_ds.is_synthetic,
            )
            is not None
        ):
            return None
        return explicit

    stmt = select(ForecastRegistration).where(
        ForecastRegistration.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value
    )
    if q.focal_dataset_id is not None:
        stmt = stmt.where(ForecastRegistration.dataset_id == q.focal_dataset_id)
    stmt = stmt.order_by(
        ForecastRegistration.preregistered_at.desc(),
        ForecastRegistration.ark_id.asc(),
    )

    usable_candidates: list[tuple[ForecastRegistration, StatisticalDataset]] = []
    for candidate in session.scalars(stmt).all():
        if (
            _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"ForecastRegistration {candidate.ark_id}",
                record_id=candidate.id,
            )
            is not None
        ):
            continue
        ds = session.get(StatisticalDataset, candidate.dataset_id)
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
        usable_candidates.append((candidate, ds))

    if not usable_candidates:
        return None

    q_lower = q.query_text.lower()
    q_norm = _normalize_analytical_haystack(q.query_text)
    q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))

    q_has_nyc = any(m in q_norm for m in _FORECAST_NYC_QUERY_MARKERS)
    q_has_ny_state = any(m in q_norm for m in _FORECAST_NY_STATE_QUERY_MARKERS) or (
        " new york " in q_norm and not q_has_nyc
    )
    q_has_survey = any(m in q_norm for m in _FORECAST_SURVEY_QUERY_MARKERS)
    q_has_explicit_survey = any(m in q_norm for m in _FORECAST_EXPLICIT_SURVEY_TOKENS)
    q_has_police_admin = any(m in q_norm for m in _FORECAST_POLICE_ADMIN_QUERY_MARKERS)
    q_has_national_fbi = (
        (not q_has_nyc)
        and (not q_has_ny_state)
        and any(m in q_norm for m in _FORECAST_NATIONAL_FBI_MARKERS)
    )

    scored: list[tuple[float, float, str, ForecastRegistration]] = []
    for fc, ds in usable_candidates:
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
        fc_target_geo_key_norm = _normalize_analytical_haystack(
            " ".join(
                [
                    fc.target_quantity or "",
                    fc.geographic_scope or "",
                    forecast_key,
                ]
            )
        )
        fc_full_norm = _normalize_analytical_haystack(
            " ".join(
                [
                    ds.slug or "",
                    ds.title or "",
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
        fc_is_audited_survey = bool(
            fc.eligibility_gate_passed
            and any(
                m in fc_full_norm
                for m in (" ncvs ", " bjs ", " survey ", " household ", " victimization ")
            )
        )
        fc_is_national_fbi = (
            (not fc.eligibility_gate_passed)
            and (not fc_is_nyc)
            and (not fc_is_ny_dcjs)
            and any(m in fc_target_geo_key_norm for m in _FORECAST_NATIONAL_FBI_MARKERS)
        )

        target_tokens = set(_tokenize_query_text(fc.target_quantity or "", filter_stopwords=True))
        geo_tokens = set(_tokenize_query_text(fc.geographic_scope or "", filter_stopwords=True))
        ds_tokens = set(
            _tokenize_query_text(
                f"{ds.title or ''} {ds.slug or ''} {forecast_key}",
                filter_stopwords=True,
            )
        )

        score = (
            3.0 * len(q_tokens & target_tokens)
            + 2.5 * len(q_tokens & geo_tokens)
            + 1.5 * len(q_tokens & ds_tokens)
        )

        if q_has_nyc and fc_is_nyc:
            score += 18.0
        if q_has_ny_state and fc_is_ny_dcjs:
            score += 14.0 if not q_has_nyc else 8.0
        elif q_has_nyc and fc_is_ny_dcjs:
            score += 6.0
        if q_has_survey and fc_is_audited_survey:
            score += 16.0
        if (
            q_has_police_admin
            and not q_has_explicit_survey
            and not fc.eligibility_gate_passed
        ):
            score += 12.0
        if q_has_national_fbi and not q_has_explicit_survey and fc_is_national_fbi:
            score += 6.0

        if forecast_key and forecast_key.lower() in q_lower:
            score += 10.0
        if ds.slug and ds.slug.lower() in q_lower:
            score += 10.0

        prereg_ts = fc.preregistered_at.timestamp() if fc.preregistered_at is not None else 0.0
        scored.append((-score, -prereg_ts, fc.ark_id, fc))

    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    return scored[0][3]

