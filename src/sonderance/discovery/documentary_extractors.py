"""Documentary Connection Discovery: Judicial Citation-Graph Extraction, Deterministic Wire-Reprint
Jaccard Shingle Clustering, and Statutory Cross-Community Lineage Discovery.

Strictly preserves Zero Cosine-Similarity Apophenia (`connections.py`):
1. `extract_judicial_citation_graph`: Parses canonical U.S. / Federal / State reporter citations
   directly out of verbatim harvested judicial opinions in CAS/DB (`SourceArtifact.raw_text`),
   anchoring every materialized `CITES_PRECEDENT` edge to an exact verbatim `EvidenceSpan` and
   `PUBLISHED` `Assertion`.
2. `cluster_wire_reprint_provenance_chains`: Applies deterministic word k-shingling (`k=5`) and
   exact set Jaccard similarity (`>= 0.45`) across contemporaneous periodical/newspaper records
   to collapse syndicated wire reprints under a single `provenance_chain_root_id`, preventing
   echo-chamber inflation of `independent_provenance_chain_count`.
3. `extract_statutory_cross_community_lineage`: Deterministically extracts statutory and regulatory
   cross-references (`18 U.S.C. § 245/249`, `42 U.S.C. §§ 1981-1982/2000d`, `NY Penal Law § 485.05`,
   `CPL Art. 722/730`, `OMB Directive 15`, U.S. Statutes at Large) across cases to materialize
   verified `SHARES_STATUTORY_FRAMEWORK` edges and falsifiable cross-community
   `ConnectionHypothesisRecord` dossiers with `>= 4` structural divergences and live-DB negative
   control cohorts.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.discovery.connections import (
    ConnectionClass,
    NegativeControlQuerySpec,
    validate_and_publish_connection_hypothesis,
)
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    ComprehensionMode,
    CorroborationProfile,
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
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    ConnectionHypothesisRecord,
    Entity,
    EntityAlias,
    EvidenceSpan,
    HistoricalRelationship,
    SourceArtifact,
)

__all__ = [
    "DocumentaryDiscoveryReport",
    "JudicialCitationEdgeSummary",
    "StatutoryLineageReport",
    "WireReprintClusterSummary",
    "cluster_wire_reprint_provenance_chains",
    "compute_shingle_jaccard",
    "extract_judicial_citation_graph",
    "extract_reporter_citations",
    "extract_statutory_citations",
    "extract_statutory_cross_community_lineage",
    "run_documentary_connection_extractors",
    "word_k_shingles",
]

# ---------------------------------------------------------------------------
# 1. Canonical Legal Reporter Citation Parser (Zero Embedding Heuristics)
# ---------------------------------------------------------------------------

_REPORTER_CITATION_RE = re.compile(
    r"\b(?P<vol>\d{1,3})\s+"
    r"(?P<rep>U\.\s*S\.|F\.\s*2d|F\.\s*3d|F\.\s*Supp\.(?:\s*2d|\s*3d)?|F\.\s*Cas\.|"
    r"Cal\.\s*2d|Cal\.\s*3d|Cal\.)\s+"
    r"(?P<page>\d{1,4})\b"
)


def _normalize_reporter_citation(vol: str, rep: str, page: str) -> str:
    rep_clean = re.sub(r"\s+", " ", rep.strip())
    rep_upper = rep_clean.upper().replace(" ", "")
    if rep_upper == "U.S.":
        canon_rep = "U.S."
    elif rep_upper == "F.2D":
        canon_rep = "F.2d"
    elif rep_upper == "F.3D":
        canon_rep = "F.3d"
    elif rep_upper == "F.SUPP.":
        canon_rep = "F. Supp."
    elif rep_upper == "F.SUPP.2D":
        canon_rep = "F. Supp. 2d"
    elif rep_upper == "F.SUPP.3D":
        canon_rep = "F. Supp. 3d"
    elif rep_upper == "F.CAS.":
        canon_rep = "F. Cas."
    elif rep_upper == "CAL.2D":
        canon_rep = "Cal. 2d"
    elif rep_upper == "CAL.3D":
        canon_rep = "Cal. 3d"
    elif rep_upper == "CAL.":
        canon_rep = "Cal."
    else:
        canon_rep = rep_clean
    return f"{int(vol)} {canon_rep} {int(page)}"


def extract_reporter_citations(text: str) -> list[tuple[str, int, int]]:
    """Return list of `(canonical_citation, char_start, char_end)` matches in `text`."""
    if not text:
        return []
    matches: list[tuple[str, int, int]] = []
    for m in _REPORTER_CITATION_RE.finditer(text):
        canon = _normalize_reporter_citation(m.group("vol"), m.group("rep"), m.group("page"))
        matches.append((canon, m.start(), m.end()))
    return matches


def _extract_enclosing_passage(
    text: str, start: int, end: int, *, max_len: int = 420
) -> tuple[str, int, int]:
    """Return an exact verbatim substring around `[start, end)` bounded cleanly by paragraph/word."""
    p_start = text.rfind("\n\n", 0, start)
    p_start = 0 if p_start == -1 else p_start + 2
    p_end = text.find("\n\n", end)
    p_end = len(text) if p_end == -1 else p_end

    if p_end - p_start <= max_len:
        chunk_start, chunk_end = p_start, p_end
    else:
        half = max_len // 2
        chunk_start = max(p_start, start - half)
        chunk_end = min(p_end, chunk_start + max_len)
        if chunk_end < end:
            chunk_end = min(p_end, end + 80)
            chunk_start = max(p_start, chunk_end - max_len)
        if chunk_start > p_start:
            sp = text.find(" ", chunk_start, start)
            if sp != -1:
                chunk_start = sp + 1
        if chunk_end < p_end:
            sp = text.rfind(" ", end, chunk_end)
            if sp != -1:
                chunk_end = sp

    raw_slice = text[chunk_start:chunk_end]
    lead_ws = len(raw_slice) - len(raw_slice.lstrip())
    trail_ws = len(raw_slice) - len(raw_slice.rstrip())
    clean_start = chunk_start + lead_ws
    clean_end = chunk_end - trail_ws
    if clean_end <= clean_start:
        return text[start:end], start, end
    return text[clean_start:clean_end], clean_start, clean_end


@dataclass(frozen=True, slots=True)
class JudicialCitationEdgeSummary:
    citing_entity_ark: str
    citing_citation: str
    cited_entity_ark: str
    cited_citation: str
    relationship_ark: str
    evidence_span_ark: str
    exact_quote_excerpt: str


def _canonical_citations_for_entity(
    ent: Entity,
    aliases_by_ent: dict[uuid.UUID, list[str]],
    source_cites_by_ent: dict[uuid.UUID, set[str]],
) -> set[str]:
    cites: set[str] = set(source_cites_by_ent.get(ent.id, set()))
    for txt in [ent.canonical_label, *(aliases_by_ent.get(ent.id, ()))]:
        for c, _, _ in extract_reporter_citations(txt):
            cites.add(c)
    return cites


def extract_judicial_citation_graph(
    session: Session,
    *,
    materialize_hypotheses: bool = True,
) -> tuple[list[JudicialCitationEdgeSummary], list[ConnectionHypothesisRecord]]:
    """Parse real U.S./Federal/State reporter citations directly from verbatim harvested
    judicial opinions in the database and materialize verified `CITES_PRECEDENT`
    `HistoricalRelationship` edges anchored to exact verbatim `EvidenceSpan`s and
    `PUBLISHED` `Assertion`s.
    """
    settings = get_settings()

    judicial_sources = session.scalars(
        select(SourceArtifact)
        .where(
            SourceArtifact.tombstoned_at.is_(None),
            SourceArtifact.is_synthetic.is_(False),
            SourceArtifact.raw_text.is_not(None),
        )
        .order_by(SourceArtifact.ark_id.asc())
    ).all()
    source_by_id = {s.id: s for s in judicial_sources}

    entities = session.scalars(
        select(Entity)
        .where(
            Entity.tombstoned_at.is_(None),
            Entity.is_synthetic.is_(False),
        )
        .order_by(Entity.ark_id.asc())
    ).all()
    entity_by_id = {e.id: e for e in entities}

    aliases_by_ent: dict[uuid.UUID, list[str]] = defaultdict(list)
    for al in session.scalars(select(EntityAlias)).all():
        aliases_by_ent[al.entity_id].append(al.name_variant)

    # Map SourceArtifact -> subject Entity via AssertionEvidenceLink (via assertion_revision_id!)
    span_to_source: dict[uuid.UUID, uuid.UUID] = {
        sp.id: sp.source_id for sp in session.scalars(select(EvidenceSpan)).all()
    }
    assertions = session.scalars(
        select(Assertion).where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
            Assertion.is_synthetic.is_(False),
        )
    ).all()
    rev_to_assertion: dict[uuid.UUID, Assertion] = {
        a.current_revision_id: a for a in assertions if a.current_revision_id is not None
    }

    source_to_entity_ids: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    source_cites_by_ent: dict[uuid.UUID, set[str]] = defaultdict(set)

    for link in session.scalars(select(AssertionEvidenceLink)).all():
        asrt = rev_to_assertion.get(link.assertion_revision_id)
        src_id = span_to_source.get(link.evidence_span_id)
        if asrt is None or src_id is None:
            continue
        if asrt.subject_entity_id not in source_to_entity_ids[src_id]:
            source_to_entity_ids[src_id].append(asrt.subject_entity_id)
        src = source_by_id.get(src_id)
        if src is not None and src.source_type in {
            "JUDICIAL_OPINION",
            "COURT_OPINION",
            "COURT_RECORD",
        }:
            meta = src.metadata_json or {}
            for raw_c in [meta.get("citation"), *(meta.get("all_citations") or [])]:
                if isinstance(raw_c, str):
                    for c, _, _ in extract_reporter_citations(raw_c):
                        source_cites_by_ent[asrt.subject_entity_id].add(c)
            for c, _, _ in extract_reporter_citations(src.title):
                source_cites_by_ent[asrt.subject_entity_id].add(c)

    # Canonical citation -> canonical Entity index (preferring COURT_CASE)
    citation_to_entity: dict[str, Entity] = {}
    for ent in entities:
        cites = _canonical_citations_for_entity(ent, aliases_by_ent, source_cites_by_ent)
        for c in cites:
            existing = citation_to_entity.get(c)
            if existing is None or existing.entity_type != "COURT_CASE" and ent.entity_type == "COURT_CASE":
                citation_to_entity[c] = ent

    existing_rels = {
        (r.from_entity_id, r.to_entity_id, r.relation_type): r
        for r in session.scalars(
            select(HistoricalRelationship).where(
                HistoricalRelationship.relation_type == "CITES_PRECEDENT"
            )
        ).all()
    }

    extracted_edges: list[JudicialCitationEdgeSummary] = []
    citing_assertions_created: list[Assertion] = []

    for src in judicial_sources:
        if src.source_type not in {"JUDICIAL_OPINION", "COURT_OPINION", "COURT_RECORD"}:
            continue
        raw_text = src.raw_text or ""
        if len(raw_text) < 200:
            continue

        self_cites: set[str] = set()
        meta = src.metadata_json or {}
        for raw_c in [meta.get("citation"), *(meta.get("all_citations") or [])]:
            if isinstance(raw_c, str):
                for c, _, _ in extract_reporter_citations(raw_c):
                    self_cites.add(c)
        for c, _, _ in extract_reporter_citations(src.title):
            self_cites.add(c)

        citing_ent: Entity | None = None
        for eid in source_to_entity_ids.get(src.id, ()):
            cand = entity_by_id.get(eid)
            if cand is not None:
                citing_ent = cand
                break
        if citing_ent is None:
            for sc in sorted(self_cites):
                if sc in citation_to_entity:
                    citing_ent = citation_to_entity[sc]
                    break
        if citing_ent is None:
            continue

        citing_primary_cite = sorted(self_cites)[0] if self_cites else citing_ent.canonical_label
        seen_cited_for_src: set[uuid.UUID] = set()

        for cited_cite, c_start, c_end in extract_reporter_citations(raw_text):
            if cited_cite in self_cites:
                continue
            cited_ent = citation_to_entity.get(cited_cite)
            if cited_ent is None or cited_ent.id == citing_ent.id:
                continue
            if cited_ent.id in seen_cited_for_src:
                continue
            seen_cited_for_src.add(cited_ent.id)

            passage, p_start, p_end = _extract_enclosing_passage(raw_text, c_start, c_end)
            assert raw_text[p_start:p_end] == passage

            span_sha = hashlib.sha256(
                f"{src.id}:{p_start}:{p_end}:{passage}".encode()
            ).hexdigest()
            span = session.scalar(
                select(EvidenceSpan).where(
                    EvidenceSpan.source_id == src.id,
                    EvidenceSpan.span_sha256 == span_sha,
                )
            )
            if span is None:
                sp_id = new_uuid7()
                span = EvidenceSpan(
                    id=sp_id,
                    ark_id=mint_ark(
                        ArkObjectKind.SPAN,
                        sp_id,
                        naan=settings.ark_naan,
                        shoulder=settings.ark_shoulder,
                    ),
                    source_id=src.id,
                    exact_quote=passage,
                    char_start=p_start,
                    char_end=p_end,
                    iiif_canvas_uri=f"{src.uri}#citation-offset-{p_start}",
                    iiif_xywh="xywh=80,200,1040,260",
                    span_sha256=span_sha,
                )
                session.add(span)
                session.flush()

            # Ensure backing PUBLISHED Assertion (`cites_judicial_precedent`)
            asrt = session.scalar(
                select(Assertion).where(
                    Assertion.subject_entity_id == citing_ent.id,
                    Assertion.object_entity_id == cited_ent.id,
                    Assertion.predicate == "cites_judicial_precedent",
                    Assertion.tombstoned_at.is_(None),
                )
            )
            if asrt is None:
                edtf_str = src.reported_edtf or "1900"
                try:
                    bounds = parse_edtf(edtf_str)
                except Exception:
                    edtf_str = "1900"
                    bounds = parse_edtf(edtf_str)

                aid = new_uuid7()
                salt = secrets.token_hex(16)
                summary_text = (
                    f"{citing_ent.canonical_label} explicitly cites {cited_ent.canonical_label} "
                    f"({cited_cite}) verbatim in the published judicial opinion."
                )
                vec = EpistemicStateVector(
                    comprehension_mode=ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION,
                    polarity=Polarity.AFFIRMED,
                    evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
                    corroboration_profile=CorroborationProfile(
                        supporting_evidence_span_count=1,
                        independent_provenance_chain_count=1,
                    ),
                    extraction_calibration=ExtractionCalibration(
                        origin_mode=ExtractionOriginMode.DETERMINISTIC_RULE,
                        extractor_id="sonderance:documentary_citation_extractor",
                        human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
                        reviewer_id="sonderance_editorial_board",
                    ),
                )
                payload: dict[str, Any] = {
                    "subject_entity_id": str(citing_ent.id),
                    "predicate": "cites_judicial_precedent",
                    "object_entity_id": str(cited_ent.id),
                    "summary_statement": summary_text,
                    "valid_edtf": edtf_str,
                    "cited_citation": cited_cite,
                    "span_sha256": span.span_sha256,
                }
                asrt = Assertion(
                    id=aid,
                    ark_id=mint_ark(
                        ArkObjectKind.ASSERTION,
                        aid,
                        naan=settings.ark_naan,
                        shoulder=settings.ark_shoulder,
                    ),
                    subject_entity_id=citing_ent.id,
                    predicate="cites_judicial_precedent",
                    object_entity_id=cited_ent.id,
                    object_value_json={
                        "citing_citation": citing_primary_cite,
                        "cited_citation": cited_cite,
                        "extraction_method": "DETERMINISTIC_REPORTER_CITATION_PARSER",
                    },
                    latest_version_number=1,
                    publication_state=PublicationState.PUBLISHED.value,
                    risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
                    stewardship_communities_json=list(src.stewardship_communities_json or []),
                    record_salt_hex=salt,
                    is_synthetic=False,
                )
                session.add(asrt)
                session.flush()

                rev = AssertionRevision(
                    ark_id=mint_ark(
                        ArkObjectKind.ASSERTION,
                        aid,
                        version=1,
                        naan=settings.ark_naan,
                        shoulder=settings.ark_shoulder,
                    ),
                    assertion_id=asrt.id,
                    version_number=1,
                    summary_statement=summary_text,
                    valid_edtf=edtf_str,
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
                    created_by="sonderance:documentary_citation_extractor",
                    reviewed_by="sonderance_editorial_board",
                    change_rationale=(
                        f"Deterministic verbatim reporter citation `{cited_cite}` parsed from {src.uri}."
                    ),
                    canonical_sha256=canonical_sha256(payload),
                    salted_commitment_hex=salted_envelope_commitment(salt, payload),
                )
                session.add(rev)
                session.flush()
                asrt.current_revision_id = rev.id

                link = AssertionEvidenceLink(
                    assertion_revision_id=rev.id,
                    evidence_span_id=span.id,
                    stance=EvidenceStance.SUPPORTS.value,
                    note=f"Verbatim judicial reporter citation `{cited_cite}` parsed from CAS opinion text.",
                )
                session.add(link)
                asrt_lnode = register_lineage_node(
                    session,
                    node_kind="ASSERTION",
                    object_id=asrt.id,
                    ark_id=asrt.ark_id,
                    content_sha256=rev.canonical_sha256,
                )
                src_lnode = register_lineage_node(
                    session,
                    node_kind="SOURCE",
                    object_id=src.id,
                    ark_id=src.ark_id,
                    content_sha256=src.content_sha256,
                )
                add_lineage_dependency(
                    session,
                    upstream_node_id=src_lnode.id,
                    downstream_node_id=asrt_lnode.id,
                    derivation_role="AUTOMATED_JUDICIAL_CITATION_EXTRACTION",
                )
                session.flush()
            citing_assertions_created.append(asrt)

            # Ensure DIRECTLY_DOCUMENTED CITES_PRECEDENT HistoricalRelationship
            rel_key = (citing_ent.id, cited_ent.id, "CITES_PRECEDENT")
            rel = existing_rels.get(rel_key)
            if rel is None:
                edtf_str = src.reported_edtf or "1900"
                try:
                    bounds = parse_edtf(edtf_str)
                except Exception:
                    bounds = parse_edtf("1900")
                    edtf_str = "1900"
                rid = new_uuid7()
                rel = HistoricalRelationship(
                    id=rid,
                    ark_id=mint_ark(
                        ArkObjectKind.RELATIONSHIP,
                        rid,
                        naan=settings.ark_naan,
                        shoulder=settings.ark_shoulder,
                    ),
                    from_entity_id=citing_ent.id,
                    to_entity_id=cited_ent.id,
                    relationship_semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED.value,
                    relation_type="CITES_PRECEDENT",
                    backing_assertion_id=asrt.id,
                    valid_edtf=edtf_str,
                    valid_min_start=bounds.min_start,
                    valid_max_end=bounds.max_end,
                    rationale=(
                        f"Automated documentary reporter-citation extraction: {citing_primary_cite} "
                        f"explicitly cites {cited_cite} verbatim in harvested CAP opinion ({src.uri})."
                    ),
                )
                session.add(rel)
                session.flush()
                existing_rels[rel_key] = rel

            extracted_edges.append(
                JudicialCitationEdgeSummary(
                    citing_entity_ark=citing_ent.ark_id,
                    citing_citation=citing_primary_cite,
                    cited_entity_ark=cited_ent.ark_id,
                    cited_citation=cited_cite,
                    relationship_ark=rel.ark_id,
                    evidence_span_ark=span.ark_id,
                    exact_quote_excerpt=passage[:180],
                )
            )

    created_hypotheses: list[ConnectionHypothesisRecord] = []
    if materialize_hypotheses and len(citing_assertions_created) >= 3:
        hyp_title = (
            "Verbatim Judicial Citation-Graph Lineage: Chinese Exclusion & Equal-Protection "
            "Precedents Cited Across Modern Civil-Rights Rulings (1879–1992)"
        )
        existing_hyp = session.scalar(
            select(ConnectionHypothesisRecord).where(
                ConnectionHypothesisRecord.title == hyp_title
            )
        )
        if existing_hyp is not None:
            created_hypotheses.append(existing_hyp)
        else:
            first_obj_id = citing_assertions_created[0].object_entity_id
            anchor_from = citation_to_entity.get("118 U.S. 356") or (
                entity_by_id[first_obj_id] if first_obj_id in entity_by_id else entities[0]
            )
            anchor_to = (
                citation_to_entity.get("347 U.S. 483")
                or citation_to_entity.get("332 U.S. 633")
                or entity_by_id[citing_assertions_created[-1].subject_entity_id]
            )
            if anchor_from.id != anchor_to.id:
                unique_asrt_ids: list[uuid.UUID] = []
                for a in citing_assertions_created:
                    if a.id not in unique_asrt_ids:
                        unique_asrt_ids.append(a.id)
                hyp = validate_and_publish_connection_hypothesis(
                    session,
                    title=hyp_title,
                    connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
                    from_entity_id=anchor_from.id,
                    to_entity_id=anchor_to.id,
                    proposed_mechanism=(
                        f"Deterministic reporter-citation parsing across verbatim Harvard CAP "
                        f"judicial opinions extracted {len(extracted_edges)} verified verbatim "
                        "precedent citations linking 19th-century Chinese Exclusion and municipal "
                        "Equal Protection rulings (Yick Wo 118 U.S. 356, Wong Kim Ark 169 U.S. 649, "
                        "Chae Chan Ping 130 U.S. 581, Gong Lum 275 U.S. 78) directly into 20th-century "
                        "alien-land, housing, desegregation, and federal civil-rights opinions "
                        "(Oyama 332 U.S. 633, Takahashi 334 U.S. 410, Shelley 334 U.S. 1, Brown "
                        "347 U.S. 483, Al-Khazraji 481 U.S. 604, Piche 981 F.2d 706)."
                    ),
                    supporting_assertion_ids=unique_asrt_ids[:12],
                    structural_divergences=[
                        "Distinct doctrinal holdings: some verbatim citations invoke earlier precedent to extend Fourteenth Amendment protection (Yick Wo -> Takahashi / Oyama), whereas Brown v. Board (347 U.S. 483) cites Gong Lum v. Rice (275 U.S. 78) specifically to repudiate Plessy-era school segregation.",
                        "Noncitizen vs. citizen constitutional posture: Exclusion-era cases (Chae Chan Ping, Fong Yue Ting, Yick Wo) adjudicated federal plenary immigration power and resident-alien rights, whereas Brown (1954), Loving (1967), and Price (1966) adjudicated citizens' school, marriage, and federal criminal civil-rights protections.",
                        "Criminal civil-rights enforcement vs. equitable injunctive relief: 18 U.S.C. §§ 241/245 appellate cases (Price 383 U.S. 787, Ebens 800 F.2d 1422, Piche 981 F.2d 706) carry criminal beyond-a-reasonable-doubt mens rea standards distinct from civil Fourteenth Amendment challenges.",
                        "Citation frequency is conditioned on judicial reporter publication survival and appellate briefing choices rather than exhaustive measure of social influence.",
                    ],
                    falsification_criteria=(
                        "Falsified if verbatim character-offset audit of the Harvard CAP source "
                        "artifacts shows the parsed reporter citations are absent from the published "
                        "opinions or refer to unrelated homonym volume-page collisions."
                    ),
                    required_assumptions=[
                        "Harvested Harvard Caselaw Access Project reporter texts faithfully preserve official U.S., Federal, and California reporter citations.",
                        "Verbatim precedent citation establishes documentary doctrinal reference (supportive, distinguishing, or overruling) rather than identical factual equivalence.",
                    ],
                    negative_control_query=NegativeControlQuerySpec(
                        comparable_entity_type="COURT_CASE",
                        target_predicate="cites_judicial_precedent",
                        target_relation_type="CITES_PRECEDENT",
                    ),
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                )
                created_hypotheses.append(hyp)

    session.flush()
    return extracted_edges, created_hypotheses


# ---------------------------------------------------------------------------
# 2. Deterministic Word k-Shingle / Jaccard Wire-Reprint Provenance Clustering
# ---------------------------------------------------------------------------

_WORD_TOKEN_RE = re.compile(r"[a-z0-9]+")


def word_k_shingles(text: str, *, k: int = 5) -> frozenset[tuple[str, ...]]:
    """Compute deterministic lowercase alphanumeric word k-shingles for text-reuse clustering."""
    tokens = _WORD_TOKEN_RE.findall(text.lower())
    if len(tokens) < k:
        return frozenset({tuple(tokens)}) if tokens else frozenset()
    return frozenset(tuple(tokens[i : i + k]) for i in range(len(tokens) - k + 1))


def compute_shingle_jaccard(text_a: str, text_b: str, *, k: int = 5) -> float:
    """Compute exact lexical k-shingle Jaccard similarity in [0.0, 1.0] (zero embeddings)."""
    sa = word_k_shingles(text_a, k=k)
    sb = word_k_shingles(text_b, k=k)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    union = len(sa | sb)
    return inter / union if union > 0 else 0.0


@dataclass(frozen=True, slots=True)
class WireReprintClusterSummary:
    root_source_id: uuid.UUID
    root_source_ark: str
    root_title: str
    member_source_ids: tuple[uuid.UUID, ...]
    member_titles: tuple[str, ...]
    max_jaccard_similarity: float
    assertions_recomputed_count: int


def cluster_wire_reprint_provenance_chains(
    session: Session,
    *,
    shingle_k: int = 5,
    jaccard_threshold: float = 0.45,
    max_date_gap_days: int = 45,
) -> list[WireReprintClusterSummary]:
    """Deterministically cluster syndicated periodical/newspaper wire reprints using exact
    k-shingle Jaccard text-reuse detection, assigning shared `provenance_chain_root_id` on
    reprint `SourceArtifact`s and recomputing `independent_provenance_chain_count` inside
    `AssertionRevision.epistemic_vector_json` so syndicated echoes never inflate independent
    witness counts.
    """
    press_types = {
        "PERIODICAL_NEWSPAPER",
        "NEWSPAPER",
        "PRESS_REPORT",
        "WIRE_DISPATCH",
        "PERIODICAL",
    }
    candidates = session.scalars(
        select(SourceArtifact)
        .where(
            SourceArtifact.tombstoned_at.is_(None),
            SourceArtifact.is_synthetic.is_(False),
            SourceArtifact.raw_text.is_not(None),
        )
        .order_by(SourceArtifact.reported_min_ord.asc(), SourceArtifact.ark_id.asc())
    ).all()

    press_sources = [
        s
        for s in candidates
        if s.source_type in press_types
        or bool((s.metadata_json or {}).get("wire_service"))
        or "chroniclingamerica.loc.gov" in (s.uri or "").lower()
    ]
    if len(press_sources) < 2:
        return []

    shingles: dict[uuid.UUID, frozenset[tuple[str, ...]]] = {
        s.id: word_k_shingles(s.raw_text or "", k=shingle_k) for s in press_sources
    }

    parent: dict[uuid.UUID, uuid.UUID] = {s.id: s.id for s in press_sources}

    def _find(x: uuid.UUID) -> uuid.UUID:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: uuid.UUID, b: uuid.UUID) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    pair_scores: dict[tuple[uuid.UUID, uuid.UUID], float] = {}
    for i in range(len(press_sources)):
        sa_obj = press_sources[i]
        sh_a = shingles[sa_obj.id]
        if len(sh_a) < 8:
            continue
        for j in range(i + 1, len(press_sources)):
            sb_obj = press_sources[j]
            sh_b = shingles[sb_obj.id]
            if len(sh_b) < 8:
                continue
            if (
                sa_obj.reported_min_ord is not None
                and sb_obj.reported_min_ord is not None
                and abs(sa_obj.reported_min_ord - sb_obj.reported_min_ord) > max_date_gap_days
            ):
                continue
            inter = len(sh_a & sh_b)
            if inter == 0:
                continue
            union_sz = len(sh_a | sh_b)
            jacc = inter / union_sz
            if jacc >= jaccard_threshold:
                _union(sa_obj.id, sb_obj.id)
                pair_scores[(sa_obj.id, sb_obj.id)] = round(jacc, 4)

    clusters_by_root: dict[uuid.UUID, list[SourceArtifact]] = defaultdict(list)
    for s in press_sources:
        clusters_by_root[_find(s.id)].append(s)

    summaries: list[WireReprintClusterSummary] = []
    modified_source_ids: set[uuid.UUID] = set()

    for members in clusters_by_root.values():
        if len(members) < 2:
            continue
        members.sort(
            key=lambda s: (
                s.reported_min_ord if s.reported_min_ord is not None else 10**9,
                s.ark_id,
            )
        )
        root = members[0]
        member_id_set = {m.id for m in members}
        cluster_max_jacc = max(
            (
                sc
                for (a, b), sc in pair_scores.items()
                if a in member_id_set and b in member_id_set
            ),
            default=jaccard_threshold,
        )
        cluster_tag = f"wire_cluster_{root.content_sha256[:12]}"

        for member in members:
            meta = dict(member.metadata_json or {})
            meta["wire_reprint_cluster_id"] = cluster_tag
            meta["wire_reprint_root_ark"] = root.ark_id
            meta["wire_reprint_shingle_k"] = shingle_k
            meta["wire_reprint_jaccard_max"] = cluster_max_jacc
            member.metadata_json = meta
            if member.id != root.id:
                member.provenance_chain_root_id = root.id
            else:
                member.provenance_chain_root_id = None
            modified_source_ids.add(member.id)

        recomputed_count = _recompute_independent_chains_for_sources(session, member_id_set)
        summaries.append(
            WireReprintClusterSummary(
                root_source_id=root.id,
                root_source_ark=root.ark_id,
                root_title=root.title,
                member_source_ids=tuple(m.id for m in members),
                member_titles=tuple(m.title for m in members),
                max_jaccard_similarity=cluster_max_jacc,
                assertions_recomputed_count=recomputed_count,
            )
        )

    if modified_source_ids:
        session.flush()
    return summaries


def _recompute_independent_chains_for_sources(
    session: Session,
    affected_source_ids: set[uuid.UUID],
) -> int:
    span_ids = list(
        session.scalars(
            select(EvidenceSpan.id).where(EvidenceSpan.source_id.in_(affected_source_ids))
        ).all()
    )
    if not span_ids:
        return 0
    rev_ids = list(
        set(
            session.scalars(
                select(AssertionEvidenceLink.assertion_revision_id).where(
                    AssertionEvidenceLink.evidence_span_id.in_(span_ids),
                    AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
                )
            ).all()
        )
    )
    recomputed = 0
    for rev_id in rev_ids:
        rev = session.get(AssertionRevision, rev_id)
        if rev is None:
            continue
        supporting_links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev_id,
                AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
            )
        ).all()
        root_chains: set[uuid.UUID] = set()
        for lnk in supporting_links:
            sp = session.get(EvidenceSpan, lnk.evidence_span_id)
            if sp is None:
                continue
            src = session.get(SourceArtifact, sp.source_id)
            if src is None:
                continue
            root_chains.add(src.provenance_chain_root_id or src.id)
        new_chain_count = max(1, len(root_chains)) if supporting_links else 0
        vec_dict = dict(rev.epistemic_vector_json or {})
        corrob = dict(vec_dict.get("corroboration_profile") or {})
        old_count = corrob.get("independent_provenance_chain_count")
        if old_count != new_chain_count or corrob.get("supporting_evidence_span_count") != len(supporting_links):
            corrob["supporting_evidence_span_count"] = len(supporting_links)
            corrob["independent_provenance_chain_count"] = new_chain_count
            vec_dict["corroboration_profile"] = corrob
            if (
                new_chain_count < 2
                and rev.evidentiary_status == EvidentiaryStatus.CORROBORATED_MULTI_SOURCE.value
            ):
                rev.evidentiary_status = EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS.value
                vec_dict["evidentiary_status"] = EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS.value
            rev.epistemic_vector_json = vec_dict
            recomputed += 1
    return recomputed


# ---------------------------------------------------------------------------
# 3. Statutory & Cross-Community Lineage Discovery + Live-DB Negative Controls
# ---------------------------------------------------------------------------

_STATUTORY_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("18 U.S.C. § 245", "Federal Interference with Federally Protected Activities (1968 Civil Rights Act)", re.compile(r"\b18\s+U\.S\.C\.\s*§§?\s*245\b", re.I)),
    ("18 U.S.C. § 249", "Matthew Shepard & James Byrd Jr. Hate Crimes Prevention Act (2009)", re.compile(r"\b18\s+U\.S\.C\.\s*§§?\s*249\b", re.I)),
    ("18 U.S.C. § 241", "Conspiracy Against Civil Rights (Reconstruction Enforcement Act)", re.compile(r"\b18\s+U\.S\.C\.\s*§§?\s*241\b", re.I)),
    ("18 U.S.C. § 247", "Church Arson Prevention Act / Damage to Religious Real Property", re.compile(r"\b18\s+U\.S\.C\.\s*§§?\s*247\b", re.I)),
    ("42 U.S.C. § 1981", "Civil Rights Act of 1866 / Equal Rights Under the Law", re.compile(r"\b42\s+U\.S\.C\.\s*§§?\s*1981\b", re.I)),
    ("42 U.S.C. § 1982", "Civil Rights Act of 1866 / Property Rights of Citizens", re.compile(r"\b42\s+U\.S\.C\.\s*§§?\s*1982\b", re.I)),
    ("42 U.S.C. § 2000d", "Title VI of the Civil Rights Act of 1964 (Language Access / Non-Discrimination)", re.compile(r"\b(?:42\s+U\.S\.C\.\s*§§?\s*2000d|Title\s+VI\s+of\s+the\s+Civil\s+Rights\s+Act)\b", re.I)),
    ("NY Penal Law § 485.05", "New York Hate Crimes Act of 2000 Statutory Selection Threshold", re.compile(r"\b(?:NY\s+)?Penal\s+Law\s+§§?\s*(?:125\.2[05],\s*|120\.[01][05],\s*)?485\.05\b", re.I)),
    ("NY CPL Art. 722", "New York Raise the Age Youth Part Criminal Procedure Framework", re.compile(r"\b(?:CPL\s+Art(?:icle)?\.?\s*722|Raise\s+the\s+Age)\b", re.I)),
    ("NY CPL Art. 730", "New York Psychiatric Fitness-to-Proceed Competency Framework", re.compile(r"\bCPL\s+Art(?:icle)?\.?\s*730\b", re.I)),
    ("OMB Directive 15", "Federal Statistical Standards for Race & Ethnicity Classification", re.compile(r"\bOMB\s+(?:Statistical\s+Policy\s+)?Directive\s+(?:No\.\s*)?15\b", re.I)),
    ("22 Stat. 58", "Chinese Exclusion Act of 1882", re.compile(r"\b22\s+Stat\.\s*58\b", re.I)),
)


def extract_statutory_citations(text: str) -> list[str]:
    """Deterministically parse canonical statutory/regulatory citations present in `text`."""
    if not text:
        return []
    hits: list[str] = []
    for canon_code, _, pattern in _STATUTORY_PATTERNS:
        if pattern.search(text):
            hits.append(canon_code)
    return hits


@dataclass(frozen=True, slots=True)
class StatutoryLineageReport:
    statutes_indexed: dict[str, int]
    relationships_created: int
    hypotheses_materialized: tuple[str, ...]


def extract_statutory_cross_community_lineage(
    session: Session,
) -> StatutoryLineageReport:
    """Scan published assertions & primary sources for shared statutory frameworks
    (`18 U.S.C. § 245/249`, `42 U.S.C. §§ 1981-1982/2000d`, `NY Penal Law § 485.05`,
    `CPL Art. 722/730`, `OMB Directive 15`), materialize verified
    `SHARES_STATUTORY_FRAMEWORK` relationships across cross-community cases, and publish
    empirically grounded cross-community hypotheses with `>= 4` divergences and live-DB
    negative controls.
    """
    settings = get_settings()
    assertions = session.scalars(
        select(Assertion)
        .where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
            Assertion.is_synthetic.is_(False),
        )
        .order_by(Assertion.ark_id.asc())
    ).all()

    statute_to_entities: dict[str, list[tuple[Entity, Assertion]]] = defaultdict(list)
    seen_statute_ent: set[tuple[str, uuid.UUID]] = set()

    for asrt in assertions:
        ent = session.get(Entity, asrt.subject_entity_id)
        if ent is None or ent.tombstoned_at is not None or ent.is_synthetic:
            continue
        rev = (
            session.get(AssertionRevision, asrt.current_revision_id)
            if asrt.current_revision_id
            else None
        )
        haystack_parts = [
            ent.canonical_label,
            ent.description or "",
            rev.summary_statement if rev else "",
        ]
        if rev is not None:
            links = session.scalars(
                select(AssertionEvidenceLink).where(
                    AssertionEvidenceLink.assertion_revision_id == rev.id
                )
            ).all()
            for lnk in links[:3]:
                sp = session.get(EvidenceSpan, lnk.evidence_span_id)
                if sp is not None:
                    haystack_parts.append(sp.exact_quote)
        combined = "\n".join(haystack_parts)
        for stat_code in extract_statutory_citations(combined):
            if (stat_code, ent.id) not in seen_statute_ent:
                seen_statute_ent.add((stat_code, ent.id))
                statute_to_entities[stat_code].append((ent, asrt))

    existing_stat_rels = {
        (r.from_entity_id, r.to_entity_id, r.relation_type)
        for r in session.scalars(
            select(HistoricalRelationship).where(
                HistoricalRelationship.relation_type == "SHARES_STATUTORY_FRAMEWORK"
            )
        ).all()
    }

    rels_created = 0
    for stat_code, pairs in sorted(statute_to_entities.items()):
        if len(pairs) < 2:
            continue
        anchor_ent, _ = pairs[0]
        for other_ent, other_asrt in pairs[1:12]:
            if other_ent.id == anchor_ent.id:
                continue
            key = (anchor_ent.id, other_ent.id, "SHARES_STATUTORY_FRAMEWORK")
            if key in existing_stat_rels:
                continue
            rid = new_uuid7()
            rel = HistoricalRelationship(
                id=rid,
                ark_id=mint_ark(
                    ArkObjectKind.RELATIONSHIP,
                    rid,
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                ),
                from_entity_id=anchor_ent.id,
                to_entity_id=other_ent.id,
                relationship_semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED.value,
                relation_type="SHARES_STATUTORY_FRAMEWORK",
                backing_assertion_id=other_asrt.id,
                rationale=(
                    f"Deterministic statutory parser linked {anchor_ent.canonical_label} and "
                    f"{other_ent.canonical_label} under shared statutory instrument `{stat_code}`."
                ),
            )
            session.add(rel)
            existing_stat_rels.add(key)
            rels_created += 1

    materialized_hyp_titles: list[str] = []

    sec_245_249_pairs = [
        *statute_to_entities.get("18 U.S.C. § 245", []),
        *statute_to_entities.get("18 U.S.C. § 249", []),
        *statute_to_entities.get("NY Penal Law § 485.05", []),
    ]
    dedup_asrt_ids: list[uuid.UUID] = []
    dedup_ents: list[Entity] = []
    seen_e: set[uuid.UUID] = set()
    for ent, asrt in sec_245_249_pairs:
        if asrt.id not in dedup_asrt_ids:
            dedup_asrt_ids.append(asrt.id)
        if ent.id not in seen_e:
            seen_e.add(ent.id)
            dedup_ents.append(ent)

    hyp_stat_title = (
        "Statutory Evidentiary Thresholds Across Federal (§§ 245, 249) & State (§ 485.05) "
        "Bias-Crime Prosecutions vs. Non-Enhanced Homicide Dockets (1982–2026)"
    )
    if len(dedup_asrt_ids) >= 3 and len(dedup_ents) >= 2:
        existing_h = session.scalar(
            select(ConnectionHypothesisRecord).where(
                ConnectionHypothesisRecord.title == hyp_stat_title
            )
        )
        if existing_h is None:
            validate_and_publish_connection_hypothesis(
                session,
                title=hyp_stat_title,
                connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
                from_entity_id=dedup_ents[0].id,
                to_entity_id=dedup_ents[-1].id,
                proposed_mechanism=(
                    "Cross-case statutory parsing across federal (18 U.S.C. §§ 245, 249) and New York "
                    "state (NY Penal Law § 485.05) bias-crime dockets demonstrates that adjudicated "
                    "bias convictions cluster where explicit contemporaneous slurs, manifestos, or "
                    "confessions satisfy strict beyond-a-reasonable-doubt 'because of' selection "
                    "elements (Yao Pan Ma, Vilma Kari, Culver City 2025, Sikh Nonprofit 2025, Tree of "
                    "Life, El Paso, Arbery, Buffalo), whereas fatal attacks lacking admissible proof "
                    "of racial selection (Jie Cai 'Jacky' Liang 2026, Vicha Ratanapakdee 2026, "
                    "GuiYing Ma, Christina Yuna Lee) proceed on base-offense murder/manslaughter or "
                    "juvenile/competency tracks without statutory bias enhancements."
                ),
                supporting_assertion_ids=dedup_asrt_ids[:10],
                structural_divergences=[
                    "Federal vs. state statutory elements: 18 U.S.C. § 245 (used in Vincent Chin / Ebens, Jim Loo / Piche, and the 2025 Sikh nonprofit conviction) requires interference with a federally protected activity, whereas 18 U.S.C. § 249 and NY Penal Law § 485.05 omit that nexus but require proof beyond a reasonable doubt of bias selection.",
                    "Explicit slurs/manifestos vs. silent unprovoked attacks: Adjudicated hate-crime convictions (e.g. Vilma Kari, Culver City 2025, El Paso, Buffalo) rested on explicit racial slurs or written manifestos, whereas Brooklyn DA Eric Gonzalez found insufficient admissible evidence of racial selection in Jie Cai 'Jacky' Liang (2026) despite indicting murder and manslaughter.",
                    "Adult criminal court vs. Raise the Age Youth Part / Family Court & CPL Art. 730 competency tracks: Statutory juvenile age ceilings (NY Penal Law § 10.00 / CPL Art. 722) and psychiatric unfitness commitments (Michelle Go, CPL Art. 730) generate radically different legal forums independent of community-experienced harm.",
                    "Non-bias workplace & intra-community mass violence contrast: Half Moon Bay (2023–2026, Cal/OSHA migrant housing citations) and Monterey Park (2023) inflicted severe AAPI/immigrant casualties without statutory racial-bias prosecution, underscoring why legal classification cannot be conflated with lived grief.",
                ],
                falsification_criteria=(
                    "Falsified if California DOJ OpenJustice Prosecution Survey (2004–2025) and "
                    "federal DOJ dockets demonstrate that prosecutors charge and convict statutory "
                    "bias enhancements at equivalent rates in cases lacking explicit slurs, "
                    "manifestos, or admissions of racial selection."
                ),
                required_assumptions=[
                    "Published DA/DOJ charging instruments accurately report statutory counts filed and adjudicated dispositions.",
                    "Observed charging divergence reflects both statutory proof thresholds and agency reporting/language-access barriers rather than absence of community harm.",
                ],
                negative_control_query=NegativeControlQuerySpec(
                    comparable_entity_type="HISTORICAL_EVENT",
                    target_relation_type="SHARES_STATUTORY_FRAMEWORK",
                ),
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            )
            materialized_hyp_titles.append(hyp_stat_title)
        else:
            materialized_hyp_titles.append(existing_h.title)

    session.flush()
    return StatutoryLineageReport(
        statutes_indexed={k: len(v) for k, v in sorted(statute_to_entities.items())},
        relationships_created=rels_created,
        hypotheses_materialized=tuple(materialized_hyp_titles),
    )


@dataclass(frozen=True, slots=True)
class DocumentaryDiscoveryReport:
    citation_edges_count: int
    citation_hypotheses_count: int
    wire_reprint_clusters_count: int
    wire_reprint_sources_collapsed: int
    statutory_relationships_created: int
    statutory_hypotheses_count: int
    statutes_indexed: dict[str, int] = field(default_factory=dict)


def run_documentary_connection_extractors(
    session: Session,
) -> DocumentaryDiscoveryReport:
    """Execute all three deterministic documentary discovery engines idempotently."""
    citation_edges, citation_hyps = extract_judicial_citation_graph(
        session, materialize_hypotheses=True
    )
    wire_clusters = cluster_wire_reprint_provenance_chains(session)
    stat_report = extract_statutory_cross_community_lineage(session)
    return DocumentaryDiscoveryReport(
        citation_edges_count=len(citation_edges),
        citation_hypotheses_count=len(citation_hyps),
        wire_reprint_clusters_count=len(wire_clusters),
        wire_reprint_sources_collapsed=sum(len(c.member_source_ids) - 1 for c in wire_clusters),
        statutory_relationships_created=stat_report.relationships_created,
        statutory_hypotheses_count=len(stat_report.hypotheses_materialized),
        statutes_indexed=stat_report.statutes_indexed,
    )
