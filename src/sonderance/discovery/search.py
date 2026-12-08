"""Hybrid Knowledge Search (FTS5 BM25 + Portable Lexical + Deterministic Char-Ngram Vector Recall),
Quad-Temporal EDTF Allen Filtering, Spatial Precision Filtering, Two-Lattice Stewardship Gating,
and Bounded Cycle-Safe Subgraph Exploration.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
import uuid
from collections import Counter, deque
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import (
    Boolean,
    Integer,
    String,
    Text,
    Uuid,
    and_,
    case,
    cast,
    func,
    literal,
    or_,
    select,
    text,
    union_all,
)
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.kernel.edtf import (
    FuzzyTemporalBounds,
    definitely_before,
    definitely_cooccurs,
    definitely_during,
    parse_edtf,
    possibly_overlaps_or_cooccurs,
)
from sonderance.kernel.epistemic import (
    EpistemicRelationType,
    EvidenceStance,
    EvidentiaryStatus,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    Entity,
    EntityAlias,
    EvidenceSpan,
    HistoricalRelationship,
    Place,
    PlaceLocation,
    SourceArtifact,
)
from sonderance.kernel.stewardship import (
    StewardshipDecision,
    evaluate_two_lattice_stewardship,
    get_joined_community_narratives,
)

AllenFilterMode = Literal[
    "OVERLAPS",
    "DEFINITELY_DURING",
    "DEFINITELY_BEFORE",
    "DEFINITELY_COOCCURS",
]
SearchDocKind = Literal["ASSERTION", "EVIDENCE_SPAN", "ENTITY"]

_WORD_TOKEN_RE = re.compile(r"\w+", flags=re.UNICODE)

_RISK_TIER_RANK: dict[str, int] = {
    RiskTier.R0_PUBLIC_ARCHIVAL.value: 0,
    RiskTier.R1_HISTORICAL_INTERPRETATION.value: 1,
    RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value: 2,
    RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value: 3,
}


def _max_risk_tier(tiers: Sequence[str]) -> str:
    best = RiskTier.R0_PUBLIC_ARCHIVAL.value
    best_rank = 0
    for tier in tiers:
        rank = _RISK_TIER_RANK.get(tier, 0)
        if rank > best_rank:
            best = tier
            best_rank = rank
    return best


# ===========================================================================
# 1. Model-Independent Embedding Protocol & Deterministic Char N-Gram Fallback
# ===========================================================================


@runtime_checkable
class EmbeddingAdapterProtocol(Protocol):
    """Model-independent text embedding adapter contract for retrieval recall."""

    @property
    def dimension(self) -> int:
        """Dimensionality of output vectors."""
        ...

    def embed_text(self, text_input: str) -> NDArray[np.float32]:
        """Embed a single text string into a 1D L2-normalized float32 vector."""
        ...

    def embed_batch(self, texts: Sequence[str]) -> NDArray[np.float32]:
        """Embed a sequence of texts into a 2D (N, dimension) float32 matrix."""
        ...


class DeterministicCharNgramEmbedder:
    """Zero-API deterministic character n-gram + word hashed L2-normalized embedder.

    Uses Weinberger et al. (2009) signed feature hashing over Unicode-normalized
    character n-grams (default 3..5) plus word tokens into a 256-dim float32 vector,
    providing noise-resilient orthographic recall on OCR-degraded proper nouns and
    multilingual scripts with zero external model or network dependencies.
    """

    def __init__(
        self,
        dimension: int = 256,
        ngram_range: tuple[int, int] = (3, 5),
    ) -> None:
        if dimension < 16:
            raise ValueError(f"Embedding dimension must be >= 16, got {dimension}")
        min_n, max_n = ngram_range
        if min_n < 1 or max_n < min_n:
            raise ValueError(f"Invalid ngram_range: {ngram_range!r}")
        self._dimension = dimension
        self._ngram_range = (min_n, max_n)

    @property
    def dimension(self) -> int:
        return self._dimension

    @staticmethod
    def _normalize_text(raw: str) -> str:
        norm = unicodedata.normalize("NFKC", raw).casefold()
        return " ".join(norm.split())

    @staticmethod
    def _hash_feature(feature: str, dimension: int) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, byteorder="little", signed=False)
        bucket = val % dimension
        sign = 1.0 if ((val >> 48) & 1) == 0 else -1.0
        return bucket, sign

    def embed_text(self, text_input: str) -> NDArray[np.float32]:
        cleaned = self._normalize_text(text_input)
        vec = np.zeros(self._dimension, dtype=np.float64)
        if not cleaned:
            return vec.astype(np.float32)

        min_n, max_n = self._ngram_range
        padded = f"<{cleaned}>"
        ngram_counts: Counter[str] = Counter()

        for n in range(min_n, max_n + 1):
            if len(padded) >= n:
                for idx in range(len(padded) - n + 1):
                    ngram_counts[f"c{n}:{padded[idx : idx + n]}"] += 1

        # Support short CJK/Cherokee/syllabary strings shorter than min_n
        if not ngram_counts:
            for ch in cleaned:
                if not ch.isspace():
                    ngram_counts[f"c1:{ch}"] += 1

        for gram, count in ngram_counts.items():
            bucket, sign = self._hash_feature(gram, self._dimension)
            vec[bucket] += sign * (1.0 + math.log(count))

        word_counts = Counter(_WORD_TOKEN_RE.findall(cleaned))
        for word, count in word_counts.items():
            bucket, sign = self._hash_feature(f"w:{word}", self._dimension)
            vec[bucket] += sign * 1.5 * (1.0 + math.log(count))

        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return vec.astype(np.float32)

    def embed_batch(self, texts: Sequence[str]) -> NDArray[np.float32]:
        if not texts:
            return np.zeros((0, self._dimension), dtype=np.float32)
        rows = [self.embed_text(t) for t in texts]
        return np.vstack(rows).astype(np.float32)


def cosine_similarity_unit_vectors(
    vec_a: NDArray[np.float32],
    vec_b: NDArray[np.float32],
) -> float:
    """Compute bounded cosine similarity in [-1, 1] for retrieval recall ranking only."""
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    sim = float(np.dot(vec_a, vec_b) / (norm_a * norm_b))
    return max(-1.0, min(1.0, sim))


# ===========================================================================
# 2. SQLite FTS5 Index Sync & Hybrid Search Data Contracts
# ===========================================================================


@dataclass(frozen=True, slots=True)
class SpatialBoundingBox:
    """WGS84 geographic bounding box filter `[min_lon, min_lat, max_lon, max_lat]`."""

    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float

    def __post_init__(self) -> None:
        if not (-180.0 <= self.min_lon <= self.max_lon <= 180.0):
            raise ValueError(
                f"Invalid longitude bounds [{self.min_lon}, {self.max_lon}]; expected -180..180."
            )
        if not (-90.0 <= self.min_lat <= self.max_lat <= 90.0):
            raise ValueError(
                f"Invalid latitude bounds [{self.min_lat}, {self.max_lat}]; expected -90..90."
            )

    def contains(self, *, lat: float | None, lon: float | None) -> bool:
        if lat is None or lon is None:
            return False
        return (self.min_lat <= lat <= self.max_lat) and (self.min_lon <= lon <= self.max_lon)


@dataclass(frozen=True, slots=True)
class SearchHit:
    """Single provenance-grounded, stewardship-cleared hybrid search result."""

    doc_kind: SearchDocKind
    object_id: uuid.UUID
    ark_id: str
    title_or_predicate: str
    snippet: str
    score: float
    lexical_score: float
    vector_score: float
    revision_ark_id: str | None = None
    valid_edtf: str | None = None
    publication_state: str | None = None
    evidentiary_status: str | None = None
    polarity: str | None = None
    spatial_precision: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    stewardship_decision: StewardshipDecision | None = None
    attribution_notices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HybridSearchResponse:
    """Structured response from `hybrid_search` including stewardship audit metadata."""

    query: str
    hits: list[SearchHit]
    total_hits: int
    filtered_by_stewardship_count: int = 0
    temporal_edtf: str | None = None
    allen_mode: AllenFilterMode = "OVERLAPS"


def _sqlite_fts5_available(session: Session) -> bool:
    bind = session.get_bind()
    if bind.dialect.name != "sqlite":
        return False
    row = session.execute(
        text(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'fts_knowledge_index'"
        )
    ).first()
    return row is not None


def sync_fts5_knowledge_index(session: Session) -> int:
    """Synchronize non-tombstoned PUBLISHED assertions, evidence spans, and entities into FTS5."""
    if not _sqlite_fts5_available(session):
        return 0

    session.execute(text("DELETE FROM fts_knowledge_index"))
    inserted = 0

    pub_assertions = session.scalars(
        select(Assertion).where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
        )
    ).all()
    for asrt in pub_assertions:
        if asrt.current_revision_id is None:
            continue
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            continue
        subj = session.get(Entity, asrt.subject_entity_id)
        if subj is not None and subj.tombstoned_at is not None:
            continue
        subj_label = subj.canonical_label if subj else ""
        session.execute(
            text(
                """
                INSERT INTO fts_knowledge_index (doc_kind, object_id, ark_id, title_or_predicate, body_text)
                VALUES (:doc_kind, :object_id, :ark_id, :title_or_predicate, :body_text)
                """
            ),
            {
                "doc_kind": "ASSERTION",
                "object_id": str(asrt.id),
                "ark_id": asrt.ark_id,
                "title_or_predicate": f"{subj_label} {asrt.predicate}".strip(),
                "body_text": rev.summary_statement,
            },
        )
        inserted += 1

    spans = session.scalars(select(EvidenceSpan)).all()
    for span in spans:
        src = session.get(SourceArtifact, span.source_id)
        if src is None or src.tombstoned_at is not None:
            continue
        body = f"{span.exact_quote} {span.translation_en or ''}".strip()
        session.execute(
            text(
                """
                INSERT INTO fts_knowledge_index (doc_kind, object_id, ark_id, title_or_predicate, body_text)
                VALUES (:doc_kind, :object_id, :ark_id, :title_or_predicate, :body_text)
                """
            ),
            {
                "doc_kind": "EVIDENCE_SPAN",
                "object_id": str(span.id),
                "ark_id": span.ark_id,
                "title_or_predicate": src.title,
                "body_text": body,
            },
        )
        inserted += 1

    entities = session.scalars(select(Entity).where(Entity.tombstoned_at.is_(None))).all()
    for ent in entities:
        aliases = session.scalars(
            select(EntityAlias.name_variant).where(EntityAlias.entity_id == ent.id)
        ).all()
        body = " ".join(filter(None, [ent.canonical_label, ent.description or "", *aliases]))
        session.execute(
            text(
                """
                INSERT INTO fts_knowledge_index (doc_kind, object_id, ark_id, title_or_predicate, body_text)
                VALUES (:doc_kind, :object_id, :ark_id, :title_or_predicate, :body_text)
                """
            ),
            {
                "doc_kind": "ENTITY",
                "object_id": str(ent.id),
                "ark_id": ent.ark_id,
                "title_or_predicate": ent.canonical_label,
                "body_text": body,
            },
        )
        inserted += 1

    session.flush()
    return inserted


def _query_fts5_bm25_scores(
    session: Session,
    query: str,
    limit: int = 200,
) -> dict[tuple[str, str], float]:
    """Query SQLite FTS5 BM25 scores when `fts_knowledge_index` exists and has rows."""
    if not _sqlite_fts5_available(session):
        return {}
    tokens = _WORD_TOKEN_RE.findall(unicodedata.normalize("NFKC", query))
    if not tokens:
        return {}

    match_expr = " OR ".join(f'"{tok}"' for tok in tokens[:24])
    rows = session.execute(
        text(
            """
            SELECT doc_kind, object_id, (-bm25(fts_knowledge_index)) AS score
            FROM fts_knowledge_index
            WHERE fts_knowledge_index MATCH :match_expr
            ORDER BY bm25(fts_knowledge_index) ASC
            LIMIT :limit
            """
        ),
        {"match_expr": match_expr, "limit": limit},
    ).all()

    scores: dict[tuple[str, str], float] = {}
    for doc_kind, obj_id, raw_score in rows:
        scores[(str(doc_kind), str(obj_id))] = max(0.01, float(raw_score))
    return scores


def _query_postgres_fts_trgm_scores(
    session: Session,
    query: str,
    limit: int = 200,
) -> dict[tuple[str, str], float]:
    """Query PostgreSQL English FTS (`ts_rank_cd`) + `pg_trgm` (`word_similarity`) scores."""
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        return {}
    q_clean = " ".join(unicodedata.normalize("NFKC", query).split())
    if not _WORD_TOKEN_RE.findall(q_clean):
        return {}

    session.flush()
    rows = session.execute(
        text(
            """
            WITH q_ctx AS (
                SELECT plainto_tsquery('english', :q) AS tsq,
                       CAST(:q AS TEXT) AS qtxt
            ),
            scored_docs AS (
                SELECT
                    'ASSERTION' AS doc_kind,
                    CAST(a.id AS TEXT) AS object_id,
                    LEAST(
                        2.5,
                        1.5 * ts_rank_cd(to_tsvector('english', ar.summary_statement), q_ctx.tsq)
                        + 0.35 * ts_rank_cd(to_tsvector('english', e.canonical_label), q_ctx.tsq)
                        + 0.85 * word_similarity(q_ctx.qtxt, ar.summary_statement)
                        + 0.20 * word_similarity(q_ctx.qtxt, e.canonical_label)
                    ) AS raw_score
                FROM assertions a
                JOIN assertion_revisions ar ON ar.id = a.current_revision_id
                JOIN entities e ON e.id = a.subject_entity_id
                CROSS JOIN q_ctx
                WHERE a.tombstoned_at IS NULL
                  AND a.publication_state != 'TOMBSTONED_REDACTED'
                  AND e.tombstoned_at IS NULL
                  AND (
                      to_tsvector('english', ar.summary_statement) @@ q_ctx.tsq
                      OR to_tsvector('english', e.canonical_label) @@ q_ctx.tsq
                      OR word_similarity(q_ctx.qtxt, ar.summary_statement) >= :trgm_min
                      OR word_similarity(q_ctx.qtxt, e.canonical_label) >= :trgm_min
                  )

                UNION ALL

                SELECT
                    'EVIDENCE_SPAN' AS doc_kind,
                    CAST(es.id AS TEXT) AS object_id,
                    LEAST(
                        2.5,
                        1.5 * ts_rank_cd(to_tsvector('english', es.exact_quote), q_ctx.tsq)
                        + 0.85 * GREATEST(
                            word_similarity(q_ctx.qtxt, es.exact_quote),
                            word_similarity(q_ctx.qtxt, sa.title)
                        )
                    ) AS raw_score
                FROM evidence_spans es
                JOIN source_artifacts sa ON sa.id = es.source_id
                CROSS JOIN q_ctx
                WHERE sa.tombstoned_at IS NULL
                  AND (
                      to_tsvector('english', es.exact_quote) @@ q_ctx.tsq
                      OR word_similarity(q_ctx.qtxt, es.exact_quote) >= :trgm_min
                      OR word_similarity(q_ctx.qtxt, sa.title) >= :trgm_min
                  )

                UNION ALL

                SELECT
                    'ENTITY' AS doc_kind,
                    CAST(e.id AS TEXT) AS object_id,
                    LEAST(
                        2.5,
                        1.5 * GREATEST(
                            ts_rank_cd(to_tsvector('english', e.canonical_label), q_ctx.tsq),
                            COALESCE(
                                MAX(ts_rank_cd(to_tsvector('english', ea.name_variant), q_ctx.tsq)),
                                0.0
                            )
                        )
                        + 0.85 * GREATEST(
                            word_similarity(q_ctx.qtxt, e.canonical_label),
                            COALESCE(MAX(word_similarity(q_ctx.qtxt, ea.name_variant)), 0.0)
                        )
                    ) AS raw_score
                FROM entities e
                LEFT JOIN entity_aliases ea ON ea.entity_id = e.id
                CROSS JOIN q_ctx
                WHERE e.tombstoned_at IS NULL
                GROUP BY e.id, e.canonical_label, q_ctx.tsq, q_ctx.qtxt
                HAVING (
                    to_tsvector('english', e.canonical_label) @@ q_ctx.tsq
                    OR word_similarity(q_ctx.qtxt, e.canonical_label) >= :trgm_min
                    OR BOOL_OR(
                        ea.id IS NOT NULL AND (
                            to_tsvector('english', ea.name_variant) @@ q_ctx.tsq
                            OR word_similarity(q_ctx.qtxt, ea.name_variant) >= :trgm_min
                        )
                    )
                )
            )
            SELECT doc_kind, object_id, raw_score
            FROM scored_docs
            WHERE raw_score > 0.0
            ORDER BY raw_score DESC, object_id ASC
            LIMIT :limit
            """
        ),
        {"q": q_clean, "trgm_min": 0.42, "limit": limit},
    ).all()

    scores: dict[tuple[str, str], float] = {}
    for doc_kind, obj_id, raw_score in rows:
        scores[(str(doc_kind), str(obj_id))] = max(0.01, float(raw_score))
    return scores


def _portable_lexical_score(query: str, title_text: str, body_text: str) -> float:
    """Portable BM25-inspired token + phrase lexical scorer across SQLite and PostgreSQL."""
    q_norm = unicodedata.normalize("NFKC", query).casefold().strip()
    if not q_norm:
        return 1.0

    q_tokens = _WORD_TOKEN_RE.findall(q_norm)
    haystack_title = unicodedata.normalize("NFKC", title_text).casefold()
    haystack_body = unicodedata.normalize("NFKC", body_text).casefold()
    combined = f"{haystack_title} {haystack_body}".strip()
    if not combined:
        return 0.0

    doc_tokens = Counter(_WORD_TOKEN_RE.findall(combined))
    title_tokens = Counter(_WORD_TOKEN_RE.findall(haystack_title))
    doc_len = max(1, sum(doc_tokens.values()))
    k1 = 1.2
    b = 0.75
    avg_dl = 32.0

    score = 0.0
    matched_tokens = 0
    for qt in q_tokens:
        tf = doc_tokens.get(qt, 0) + 2 * title_tokens.get(qt, 0)
        if tf > 0:
            matched_tokens += 1
            denom = tf + k1 * (1.0 - b + b * (doc_len / avg_dl))
            score += (tf * (k1 + 1.0)) / denom
        elif qt in combined:
            matched_tokens += 1
            score += 0.55

    if q_norm in haystack_title:
        score += 1.5
    elif q_norm in combined:
        score += 1.0

    if q_tokens and matched_tokens > 0:
        coverage = matched_tokens / len(q_tokens)
        score *= 0.5 + 0.5 * coverage

    return score


def _matches_allen_filter(
    candidate_bounds: FuzzyTemporalBounds,
    query_bounds: FuzzyTemporalBounds,
    allen_mode: AllenFilterMode,
) -> bool:
    if allen_mode == "OVERLAPS":
        return possibly_overlaps_or_cooccurs(candidate_bounds, query_bounds)
    if allen_mode == "DEFINITELY_DURING":
        return definitely_during(candidate_bounds, query_bounds)
    if allen_mode == "DEFINITELY_BEFORE":
        return definitely_before(candidate_bounds, query_bounds)
    if allen_mode == "DEFINITELY_COOCCURS":
        return definitely_cooccurs(candidate_bounds, query_bounds)
    raise ValueError(f"Unsupported allen_mode: {allen_mode!r}")


def _place_matches_spatial_filter(
    session: Session,
    *,
    place_id: uuid.UUID | None,
    bbox_obj: SpatialBoundingBox | None,
    allowed_precisions_set: set[str] | None,
    max_uncertainty_radius_meters: float | None,
) -> tuple[bool, PlaceLocation | None]:
    has_spatial_filter = (
        bbox_obj is not None
        or allowed_precisions_set is not None
        or max_uncertainty_radius_meters is not None
    )
    if place_id is None:
        return (not has_spatial_filter), None

    locations = session.scalars(
        select(PlaceLocation).where(PlaceLocation.place_id == place_id)
    ).all()
    if not locations:
        return (not has_spatial_filter), None

    for loc in locations:
        if bbox_obj is not None and not bbox_obj.contains(lat=loc.latitude, lon=loc.longitude):
            continue
        if allowed_precisions_set is not None and loc.spatial_precision not in allowed_precisions_set:
            continue
        if max_uncertainty_radius_meters is not None and (
            loc.uncertainty_radius_meters is None
            or loc.uncertainty_radius_meters > max_uncertainty_radius_meters
        ):
            continue
        return True, loc

    return False, locations[0]


def hybrid_search(
    session: Session,
    *,
    query: str,
    doc_kinds: Sequence[SearchDocKind] = ("ASSERTION", "EVIDENCE_SPAN", "ENTITY"),
    temporal_edtf: str | None = None,
    allen_mode: AllenFilterMode = "OVERLAPS",
    bbox: SpatialBoundingBox | tuple[float, float, float, float] | None = None,
    allowed_spatial_precisions: Sequence[SpatialPrecision | str] | None = None,
    max_uncertainty_radius_meters: float | None = None,
    publication_states: Sequence[PublicationState | str] | None = None,
    caller_communities: set[str] | None = None,
    caller_roles: set[str] | None = None,
    caller_acknowledged_trauma_gate: bool = True,
    enable_vector_recall: bool = True,
    embedder: EmbeddingAdapterProtocol | None = None,
    min_vector_similarity: float = 0.18,
    limit: int = 25,
    allow_synthetic: bool | None = None,
) -> HybridSearchResponse:
    """Execute provenance-grounded hybrid lexical + vector search with EDTF, spatial,
    publication-state, tombstone, synthetic, and Two-Lattice Stewardship enforcement.
    """
    if limit < 1:
        raise ValueError(f"limit must be >= 1, got {limit}")
    if allen_mode not in {
        "OVERLAPS",
        "DEFINITELY_DURING",
        "DEFINITELY_BEFORE",
        "DEFINITELY_COOCCURS",
    }:
        raise ValueError(f"Invalid allen_mode: {allen_mode!r}")

    query_bounds = parse_edtf(temporal_edtf) if temporal_edtf is not None else None
    bbox_obj = (
        SpatialBoundingBox(*bbox) if isinstance(bbox, tuple) else bbox
    )
    allowed_precisions_set: set[str] | None = (
        {
            p.value if isinstance(p, SpatialPrecision) else str(p)
            for p in allowed_spatial_precisions
        }
        if allowed_spatial_precisions is not None
        else None
    )

    # Default strictly to PUBLISHED so DRAFT_QUARANTINE machine candidates never leak!
    if publication_states is None:
        allowed_pub_states = {PublicationState.PUBLISHED.value}
    else:
        allowed_pub_states = {
            s.value if isinstance(s, PublicationState) else str(s)
            for s in publication_states
        }
    # Tombstoned state is unconditionally excluded from search results
    allowed_pub_states.discard(PublicationState.TOMBSTONED_REDACTED.value)

    synthetic_permitted = (
        get_settings().allow_synthetic_records if allow_synthetic is None else allow_synthetic
    )

    active_embedder: EmbeddingAdapterProtocol = (
        embedder if embedder is not None else DeterministicCharNgramEmbedder()
    )
    has_nonempty_query = bool(query.strip())
    query_vec: NDArray[np.float32] | None = (
        active_embedder.embed_text(query)
        if (enable_vector_recall and has_nonempty_query)
        else None
    )

    if not has_nonempty_query:
        fts_scores: dict[tuple[str, str], float] = {}
    elif session.get_bind().dialect.name == "postgresql":
        fts_scores = _query_postgres_fts_trgm_scores(session, query)
    else:
        fts_scores = _query_fts5_bm25_scores(session, query)

    raw_candidates: list[SearchHit] = []
    filtered_by_stewardship = 0
    wanted_kinds = set(doc_kinds)

    # -----------------------------------------------------------------------
    # Candidate Pool 1: Versioned Assertions (Assertion + Current Revision)
    # -----------------------------------------------------------------------
    if "ASSERTION" in wanted_kinds and allowed_pub_states:
        asrt_stmt = select(Assertion).where(
            Assertion.publication_state.in_(allowed_pub_states),
            Assertion.tombstoned_at.is_(None),
        )
        if not synthetic_permitted:
            asrt_stmt = asrt_stmt.where(Assertion.is_synthetic.is_(False))

        for asrt in session.scalars(asrt_stmt).all():
            if asrt.current_revision_id is None:
                continue
            rev = session.get(AssertionRevision, asrt.current_revision_id)
            if rev is None:
                continue

            subj = session.get(Entity, asrt.subject_entity_id)
            if subj is None or subj.tombstoned_at is not None:
                continue
            obj = (
                session.get(Entity, asrt.object_entity_id)
                if asrt.object_entity_id is not None
                else None
            )
            if obj is not None and obj.tombstoned_at is not None:
                continue

            # Quad-Temporal EDTF Allen check
            if query_bounds is not None:
                cand_bounds = parse_edtf(rev.valid_edtf)
                if not _matches_allen_filter(cand_bounds, query_bounds, allen_mode):
                    continue

            # Spatial check
            spatial_ok, matched_loc = _place_matches_spatial_filter(
                session,
                place_id=asrt.place_id,
                bbox_obj=bbox_obj,
                allowed_precisions_set=allowed_precisions_set,
                max_uncertainty_radius_meters=max_uncertainty_radius_meters,
            )
            if not spatial_ok:
                continue

            # Gather linked evidence spans & source governance metadata
            span_links = session.scalars(
                select(AssertionEvidenceLink).where(
                    AssertionEvidenceLink.assertion_revision_id == rev.id
                )
            ).all()
            tk_labels: list[str] = []
            source_types: set[str] = set()
            communities: list[str] = list(asrt.stewardship_communities_json)
            for comm in subj.stewardship_communities_json:
                if comm not in communities:
                    communities.append(comm)
            if obj is not None:
                for comm in obj.stewardship_communities_json:
                    if comm not in communities:
                        communities.append(comm)

            risk_tiers = [asrt.risk_tier, subj.risk_tier]
            if obj is not None:
                risk_tiers.append(obj.risk_tier)

            for sl in span_links:
                sp = session.get(EvidenceSpan, sl.evidence_span_id)
                if sp is not None:
                    src = session.get(SourceArtifact, sp.source_id)
                    if src is not None and src.tombstoned_at is None:
                        risk_tiers.append(src.risk_tier)
                        source_types.add(src.source_type)
                        for lbl in src.tk_bc_labels_json:
                            if lbl not in tk_labels:
                                tk_labels.append(lbl)
                        for comm in src.stewardship_communities_json:
                            if comm not in communities:
                                communities.append(comm)

            effective_source_type = (
                next(iter(source_types)) if len(source_types) == 1 else None
            )
            is_living_private = (
                subj.is_living_person and subj.entity_type != "PUBLIC_OFFICIAL"
            ) or (
                obj is not None
                and obj.is_living_person
                and obj.entity_type != "PUBLIC_OFFICIAL"
            )

            steward_dec = evaluate_two_lattice_stewardship(
                session,
                stewardship_communities=communities,
                tk_bc_labels=tk_labels,
                risk_tier=_max_risk_tier(risk_tiers),
                source_type=effective_source_type,
                is_living_private_person=is_living_private,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                caller_acknowledged_trauma_gate=caller_acknowledged_trauma_gate,
            )
            if not steward_dec.allowed_for_caller:
                filtered_by_stewardship += 1
                continue

            place_obj = session.get(Place, asrt.place_id) if asrt.place_id else None
            title_str = f"{subj.canonical_label} — {asrt.predicate}"
            searchable_body = " ".join(
                filter(
                    None,
                    [
                        rev.summary_statement,
                        subj.canonical_label,
                        obj.canonical_label if obj else "",
                        place_obj.canonical_name if place_obj else "",
                    ],
                )
            )

            port_lex = _portable_lexical_score(query, title_str, searchable_body)
            fts_lex = fts_scores.get(("ASSERTION", str(asrt.id)), 0.0)
            lex_score = (port_lex + (0.25 if fts_lex > 0.0 else 0.0)) if port_lex > 0.0 else 0.5 * fts_lex

            vec_score = 0.0
            if query_vec is not None:
                doc_vec = active_embedder.embed_text(f"{title_str} {searchable_body}")
                vec_score = max(0.0, cosine_similarity_unit_vectors(query_vec, doc_vec))

            if has_nonempty_query and lex_score <= 0.0 and vec_score < min_vector_similarity:
                continue

            combined_score = (0.70 * lex_score + 0.30 * vec_score) if has_nonempty_query else 1.0
            raw_candidates.append(
                SearchHit(
                    doc_kind="ASSERTION",
                    object_id=asrt.id,
                    ark_id=asrt.ark_id,
                    revision_ark_id=rev.ark_id,
                    title_or_predicate=title_str,
                    snippet=rev.summary_statement,
                    score=round(combined_score, 6),
                    lexical_score=round(lex_score, 6),
                    vector_score=round(vec_score, 6),
                    valid_edtf=rev.valid_edtf,
                    publication_state=asrt.publication_state,
                    evidentiary_status=rev.evidentiary_status,
                    polarity=rev.polarity,
                    spatial_precision=matched_loc.spatial_precision if matched_loc else None,
                    latitude=matched_loc.latitude if matched_loc else None,
                    longitude=matched_loc.longitude if matched_loc else None,
                    stewardship_decision=steward_dec,
                    attribution_notices=steward_dec.combined_attribution_notices,
                )
            )

    # -----------------------------------------------------------------------
    # Candidate Pool 2: Witness Evidence Spans
    # -----------------------------------------------------------------------
    if "EVIDENCE_SPAN" in wanted_kinds:
        for span in session.scalars(select(EvidenceSpan)).all():
            src = session.get(SourceArtifact, span.source_id)
            if src is None or src.tombstoned_at is not None:
                continue
            if not synthetic_permitted and src.is_synthetic:
                continue

            # Check linked assertions: if linked exclusively to unapproved/tombstoned assertions, skip
            linked_revs = session.scalars(
                select(AssertionRevision)
                .join(
                    AssertionEvidenceLink,
                    AssertionEvidenceLink.assertion_revision_id == AssertionRevision.id,
                )
                .where(AssertionEvidenceLink.evidence_span_id == span.id)
            ).all()
            linked_assertions = [
                a
                for r in linked_revs
                if (a := session.get(Assertion, r.assertion_id)) is not None
            ]
            if linked_assertions and not any(
                a.publication_state in allowed_pub_states and a.tombstoned_at is None
                for a in linked_assertions
            ):
                continue

            # Temporal check on EvidenceSpan (via linked published revisions or SourceArtifact.reported_edtf)
            span_edtf: str | None = src.reported_edtf
            if query_bounds is not None:
                candidate_edtfs = [
                    r.valid_edtf
                    for r in linked_revs
                    if (a := session.get(Assertion, r.assertion_id)) is not None
                    and a.publication_state in allowed_pub_states
                    and a.tombstoned_at is None
                ]
                if not candidate_edtfs and src.reported_edtf:
                    candidate_edtfs = [src.reported_edtf]
                if not candidate_edtfs:
                    continue
                if not any(
                    _matches_allen_filter(parse_edtf(ed), query_bounds, allen_mode)
                    for ed in candidate_edtfs
                ):
                    continue
                span_edtf = candidate_edtfs[0]

            # Spatial check via linked assertions
            matched_span_loc: PlaceLocation | None = None
            if (
                bbox_obj is not None
                or allowed_precisions_set is not None
                or max_uncertainty_radius_meters is not None
            ):
                place_ids = [
                    a.place_id
                    for a in linked_assertions
                    if a.place_id is not None
                    and a.publication_state in allowed_pub_states
                    and a.tombstoned_at is None
                ]
                if not place_ids:
                    continue
                loc_found = False
                for pid in place_ids:
                    ok, loc = _place_matches_spatial_filter(
                        session,
                        place_id=pid,
                        bbox_obj=bbox_obj,
                        allowed_precisions_set=allowed_precisions_set,
                        max_uncertainty_radius_meters=max_uncertainty_radius_meters,
                    )
                    if ok:
                        loc_found = True
                        matched_span_loc = loc
                        break
                if not loc_found:
                    continue

            steward_dec = evaluate_two_lattice_stewardship(
                session,
                stewardship_communities=list(src.stewardship_communities_json),
                tk_bc_labels=list(src.tk_bc_labels_json),
                risk_tier=src.risk_tier,
                source_type=src.source_type,
                is_living_private_person=False,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                caller_acknowledged_trauma_gate=caller_acknowledged_trauma_gate,
            )
            if not steward_dec.allowed_for_caller:
                filtered_by_stewardship += 1
                continue

            span_body = f"{span.exact_quote} {span.translation_en or ''}".strip()
            port_lex = _portable_lexical_score(query, src.title, span_body)
            fts_lex = fts_scores.get(("EVIDENCE_SPAN", str(span.id)), 0.0)
            lex_score = (port_lex + (0.25 if fts_lex > 0.0 else 0.0)) if port_lex > 0.0 else 0.5 * fts_lex

            vec_score = 0.0
            if query_vec is not None:
                doc_vec = active_embedder.embed_text(f"{src.title} {span_body}")
                vec_score = max(0.0, cosine_similarity_unit_vectors(query_vec, doc_vec))

            if has_nonempty_query and lex_score <= 0.0 and vec_score < min_vector_similarity:
                continue

            combined_score = (0.70 * lex_score + 0.30 * vec_score) if has_nonempty_query else 0.9
            raw_candidates.append(
                SearchHit(
                    doc_kind="EVIDENCE_SPAN",
                    object_id=span.id,
                    ark_id=span.ark_id,
                    title_or_predicate=src.title,
                    snippet=span.exact_quote,
                    score=round(combined_score, 6),
                    lexical_score=round(lex_score, 6),
                    vector_score=round(vec_score, 6),
                    valid_edtf=span_edtf,
                    spatial_precision=(
                        matched_span_loc.spatial_precision if matched_span_loc else None
                    ),
                    latitude=matched_span_loc.latitude if matched_span_loc else None,
                    longitude=matched_span_loc.longitude if matched_span_loc else None,
                    stewardship_decision=steward_dec,
                    attribution_notices=steward_dec.combined_attribution_notices,
                )
            )

    # -----------------------------------------------------------------------
    # Candidate Pool 3: Historical Entities (+ Aliases)
    # -----------------------------------------------------------------------
    if "ENTITY" in wanted_kinds:
        ent_stmt = select(Entity).where(Entity.tombstoned_at.is_(None))
        if not synthetic_permitted:
            ent_stmt = ent_stmt.where(Entity.is_synthetic.is_(False))

        for ent in session.scalars(ent_stmt).all():
            ent_assertions = session.scalars(
                select(Assertion).where(
                    (Assertion.subject_entity_id == ent.id)
                    | (Assertion.object_entity_id == ent.id),
                    Assertion.publication_state.in_(allowed_pub_states),
                    Assertion.tombstoned_at.is_(None),
                )
            ).all()

            ent_edtf: str | None = None
            if query_bounds is not None:
                matched_edtf: str | None = None
                for ea in ent_assertions:
                    if ea.current_revision_id is None:
                        continue
                    erev = session.get(AssertionRevision, ea.current_revision_id)
                    if erev is not None and _matches_allen_filter(
                        parse_edtf(erev.valid_edtf), query_bounds, allen_mode
                    ):
                        matched_edtf = erev.valid_edtf
                        break
                if matched_edtf is None:
                    alias_edtfs = session.scalars(
                        select(EntityAlias.valid_edtf).where(
                            EntityAlias.entity_id == ent.id,
                            EntityAlias.valid_edtf.is_not(None),
                        )
                    ).all()
                    for a_edtf in alias_edtfs:
                        if a_edtf and _matches_allen_filter(
                            parse_edtf(a_edtf), query_bounds, allen_mode
                        ):
                            matched_edtf = a_edtf
                            break
                if matched_edtf is None:
                    continue
                ent_edtf = matched_edtf

            matched_ent_loc: PlaceLocation | None = None
            if (
                bbox_obj is not None
                or allowed_precisions_set is not None
                or max_uncertainty_radius_meters is not None
            ):
                place_ids = [ea.place_id for ea in ent_assertions if ea.place_id is not None]
                if not place_ids:
                    continue
                loc_ok = False
                for pid in place_ids:
                    ok, loc = _place_matches_spatial_filter(
                        session,
                        place_id=pid,
                        bbox_obj=bbox_obj,
                        allowed_precisions_set=allowed_precisions_set,
                        max_uncertainty_radius_meters=max_uncertainty_radius_meters,
                    )
                    if ok:
                        loc_ok = True
                        matched_ent_loc = loc
                        break
                if not loc_ok:
                    continue

            is_living_private = ent.is_living_person and ent.entity_type != "PUBLIC_OFFICIAL"
            steward_dec = evaluate_two_lattice_stewardship(
                session,
                stewardship_communities=list(ent.stewardship_communities_json),
                tk_bc_labels=[],
                risk_tier=ent.risk_tier,
                source_type=None,
                is_living_private_person=is_living_private,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                caller_acknowledged_trauma_gate=caller_acknowledged_trauma_gate,
            )
            if not steward_dec.allowed_for_caller:
                filtered_by_stewardship += 1
                continue

            aliases = session.scalars(
                select(EntityAlias.name_variant).where(EntityAlias.entity_id == ent.id)
            ).all()
            ent_body = " ".join(filter(None, [ent.description or "", ent.entity_type, *aliases]))
            port_lex = _portable_lexical_score(query, ent.canonical_label, ent_body)
            fts_lex = fts_scores.get(("ENTITY", str(ent.id)), 0.0)
            lex_score = (port_lex + (0.25 if fts_lex > 0.0 else 0.0)) if port_lex > 0.0 else 0.5 * fts_lex

            vec_score = 0.0
            if query_vec is not None:
                doc_vec = active_embedder.embed_text(f"{ent.canonical_label} {ent_body}")
                vec_score = max(0.0, cosine_similarity_unit_vectors(query_vec, doc_vec))

            if has_nonempty_query and lex_score <= 0.0 and vec_score < min_vector_similarity:
                continue

            combined_score = (0.70 * lex_score + 0.30 * vec_score) if has_nonempty_query else 0.85
            raw_candidates.append(
                SearchHit(
                    doc_kind="ENTITY",
                    object_id=ent.id,
                    ark_id=ent.ark_id,
                    title_or_predicate=ent.canonical_label,
                    snippet=ent.description or f"{ent.canonical_label} ({ent.entity_type})",
                    score=round(combined_score, 6),
                    lexical_score=round(lex_score, 6),
                    vector_score=round(vec_score, 6),
                    valid_edtf=ent_edtf,
                    spatial_precision=(
                        matched_ent_loc.spatial_precision if matched_ent_loc else None
                    ),
                    latitude=matched_ent_loc.latitude if matched_ent_loc else None,
                    longitude=matched_ent_loc.longitude if matched_ent_loc else None,
                    stewardship_decision=steward_dec,
                    attribution_notices=steward_dec.combined_attribution_notices,
                )
            )

    raw_candidates.sort(key=lambda h: (-h.score, h.ark_id))
    top_hits = raw_candidates[:limit]
    return HybridSearchResponse(
        query=query,
        hits=top_hits,
        total_hits=len(raw_candidates),
        filtered_by_stewardship_count=filtered_by_stewardship,
        temporal_edtf=temporal_edtf,
        allen_mode=allen_mode,
    )


# ===========================================================================
# 3. Bounded Cycle-Safe Graph Explorer (`explore_entity_subgraph`)
# ===========================================================================


@dataclass(frozen=True, slots=True)
class SubgraphNode:
    """Entity vertex in an explored bounded provenance subgraph."""

    entity_id: uuid.UUID
    ark_id: str
    canonical_label: str
    entity_type: str
    hop_distance: int
    risk_tier: str
    supporting_span_count: int
    contradicting_span_count: int
    community_narratives: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SubgraphEdge:
    """Typed semantic relationship or assertion edge in an explored subgraph."""

    edge_id: uuid.UUID
    ark_id: str
    edge_kind: Literal["HISTORICAL_RELATIONSHIP", "ASSERTION"]
    from_entity_id: uuid.UUID
    to_entity_id: uuid.UUID
    relation_type: str
    relationship_semantics: str
    supporting_span_count: int
    contradicting_span_count: int
    epistemic_relation_type: str | None = None
    valid_edtf: str | None = None
    backing_assertion_id: uuid.UUID | None = None
    competing_assertion_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class CompetingAssertionSummary:
    """Disputed or competing scholarly/evidentiary assertion surfaced during graph exploration."""

    assertion_id: uuid.UUID
    ark_id: str
    subject_entity_id: uuid.UUID
    predicate: str
    summary_statement: str
    evidentiary_status: str
    polarity: str
    supporting_span_count: int
    contradicting_span_count: int
    epistemic_relation_type: str | None = None
    paired_assertion_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class SubgraphExplorationResult:
    """Cycle-safe bounded multi-hop subgraph around a seed entity."""

    seed_entity_id: uuid.UUID
    max_hops: int
    nodes: list[SubgraphNode]
    edges: list[SubgraphEdge]
    competing_assertions: list[CompetingAssertionSummary]
    cycles_prevented_count: int = 0
    seed_access_denied: bool = False


def _count_revision_spans(
    session: Session, revision_id: uuid.UUID | None
) -> tuple[int, int]:
    """Return `(supporting_span_count, contradicting_span_count)` for an AssertionRevision."""
    if revision_id is None:
        return 0, 0
    links = session.scalars(
        select(AssertionEvidenceLink).where(
            AssertionEvidenceLink.assertion_revision_id == revision_id
        )
    ).all()
    sup = sum(1 for lnk in links if lnk.stance == EvidenceStance.SUPPORTS.value)
    con = sum(1 for lnk in links if lnk.stance == EvidenceStance.CONTRADICTS.value)
    return sup, con


def _entity_allowed_for_caller(
    session: Session,
    ent: Entity,
    *,
    caller_communities: set[str] | None,
    caller_roles: set[str] | None,
    caller_acknowledged_trauma_gate: bool,
) -> bool:
    if ent.tombstoned_at is not None:
        return False
    is_living_private = ent.is_living_person and ent.entity_type != "PUBLIC_OFFICIAL"
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(ent.stewardship_communities_json),
        risk_tier=ent.risk_tier,
        is_living_private_person=is_living_private,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=caller_acknowledged_trauma_gate,
    )
    return dec.allowed_for_caller


@dataclass(frozen=True, slots=True)
class _ReachableSubgraphCteResult:
    """Dialect-portable SQL WITH RECURSIVE multi-hop subgraph discovery payload."""

    min_hop_by_entity: dict[uuid.UUID, int]
    relationship_ids: tuple[uuid.UUID, ...]
    assertion_ids: tuple[uuid.UUID, ...]
    sql_cycles_terminated: int


def _query_reachable_subgraph_cte(
    session: Session,
    seed_entity_id: uuid.UUID,
    max_hops: int,
    allowed_pub_states: Collection[str],
) -> _ReachableSubgraphCteResult:
    """Execute a dialect-portable SQL `WITH RECURSIVE` cycle-safe multi-hop CTE traversing
    `historical_relationships` and binary `assertions` up to `max_hops` (1..4) with
    cycle-path string tracking (`|id0|id1|...`) identically on PostgreSQL 16/17 and SQLite 3.45+.
    """
    if not (1 <= max_hops <= 4):
        raise ValueError(f"max_hops must satisfy 1 <= max_hops <= 4, got {max_hops}")

    session.flush()
    sorted_states = sorted(allowed_pub_states)

    hr_tbl = HistoricalRelationship.__table__
    asrt_tbl = Assertion.__table__
    ent_src = Entity.__table__.alias("cte_ent_src")
    ent_dst = Entity.__table__.alias("cte_ent_dst")
    ba_tbl = Assertion.__table__.alias("cte_backing_asrt")

    if sorted_states:
        backing_ok = or_(
            hr_tbl.c.backing_assertion_id.is_(None),
            and_(
                ba_tbl.c.id.is_not(None),
                ba_tbl.c.tombstoned_at.is_(None),
                ba_tbl.c.publication_state.in_(sorted_states),
            ),
        )
    else:
        backing_ok = hr_tbl.c.backing_assertion_id.is_(None)

    hr_fwd = (
        select(
            literal("HISTORICAL_RELATIONSHIP").label("edge_kind"),
            hr_tbl.c.id.label("edge_id"),
            hr_tbl.c.from_entity_id.label("src_entity_id"),
            hr_tbl.c.to_entity_id.label("dst_entity_id"),
        )
        .select_from(
            hr_tbl.join(ent_src, ent_src.c.id == hr_tbl.c.from_entity_id)
            .join(ent_dst, ent_dst.c.id == hr_tbl.c.to_entity_id)
            .outerjoin(ba_tbl, ba_tbl.c.id == hr_tbl.c.backing_assertion_id)
        )
        .where(
            ent_src.c.tombstoned_at.is_(None),
            ent_dst.c.tombstoned_at.is_(None),
            backing_ok,
        )
    )

    hr_rev = (
        select(
            literal("HISTORICAL_RELATIONSHIP").label("edge_kind"),
            hr_tbl.c.id.label("edge_id"),
            hr_tbl.c.to_entity_id.label("src_entity_id"),
            hr_tbl.c.from_entity_id.label("dst_entity_id"),
        )
        .select_from(
            hr_tbl.join(ent_src, ent_src.c.id == hr_tbl.c.to_entity_id)
            .join(ent_dst, ent_dst.c.id == hr_tbl.c.from_entity_id)
            .outerjoin(ba_tbl, ba_tbl.c.id == hr_tbl.c.backing_assertion_id)
        )
        .where(
            hr_tbl.c.from_entity_id != hr_tbl.c.to_entity_id,
            ent_src.c.tombstoned_at.is_(None),
            ent_dst.c.tombstoned_at.is_(None),
            backing_ok,
        )
    )

    edge_branches = [hr_fwd, hr_rev]
    if sorted_states:
        asrt_fwd = (
            select(
                literal("ASSERTION").label("edge_kind"),
                asrt_tbl.c.id.label("edge_id"),
                asrt_tbl.c.subject_entity_id.label("src_entity_id"),
                asrt_tbl.c.object_entity_id.label("dst_entity_id"),
            )
            .select_from(
                asrt_tbl.join(ent_src, ent_src.c.id == asrt_tbl.c.subject_entity_id).join(
                    ent_dst, ent_dst.c.id == asrt_tbl.c.object_entity_id
                )
            )
            .where(
                asrt_tbl.c.object_entity_id.is_not(None),
                asrt_tbl.c.current_revision_id.is_not(None),
                asrt_tbl.c.tombstoned_at.is_(None),
                asrt_tbl.c.publication_state.in_(sorted_states),
                ent_src.c.tombstoned_at.is_(None),
                ent_dst.c.tombstoned_at.is_(None),
            )
        )
        asrt_rev = (
            select(
                literal("ASSERTION").label("edge_kind"),
                asrt_tbl.c.id.label("edge_id"),
                asrt_tbl.c.object_entity_id.label("src_entity_id"),
                asrt_tbl.c.subject_entity_id.label("dst_entity_id"),
            )
            .select_from(
                asrt_tbl.join(ent_src, ent_src.c.id == asrt_tbl.c.object_entity_id).join(
                    ent_dst, ent_dst.c.id == asrt_tbl.c.subject_entity_id
                )
            )
            .where(
                asrt_tbl.c.object_entity_id.is_not(None),
                asrt_tbl.c.subject_entity_id != asrt_tbl.c.object_entity_id,
                asrt_tbl.c.current_revision_id.is_not(None),
                asrt_tbl.c.tombstoned_at.is_(None),
                asrt_tbl.c.publication_state.in_(sorted_states),
                ent_src.c.tombstoned_at.is_(None),
                ent_dst.c.tombstoned_at.is_(None),
            )
        )
        edge_branches.extend([asrt_fwd, asrt_rev])

    candidate_edges = union_all(*edge_branches).cte("candidate_edges")
    distinct_neighbors = (
        select(
            candidate_edges.c.src_entity_id,
            candidate_edges.c.dst_entity_id,
        )
        .distinct()
        .cte("distinct_neighbors")
    )

    seed_param = literal(seed_entity_id, type_=Uuid(as_uuid=True))
    seed_token = literal("|") + cast(seed_param, String) + literal("|")
    walk_anchor = select(
        seed_param.label("entity_id"),
        literal(0, type_=Integer).label("hop"),
        cast(seed_token, Text).label("visited_path"),
        literal(False, type_=Boolean).label("is_cycle"),
    )
    walk_cte = walk_anchor.cte(name="reachable_subgraph_walk", recursive=True)

    dst_str = cast(distinct_neighbors.c.dst_entity_id, String)
    dst_token = literal("|") + dst_str + literal("|")
    cycle_hit = walk_cte.c.visited_path.like(literal("%") + dst_token + literal("%"))
    next_path = case(
        (cycle_hit, walk_cte.c.visited_path),
        else_=cast(walk_cte.c.visited_path + dst_str + literal("|"), Text),
    )

    walk_step = (
        select(
            distinct_neighbors.c.dst_entity_id.label("entity_id"),
            (walk_cte.c.hop + literal(1)).label("hop"),
            next_path.label("visited_path"),
            cycle_hit.label("is_cycle"),
        )
        .select_from(
            walk_cte.join(
                distinct_neighbors,
                distinct_neighbors.c.src_entity_id == walk_cte.c.entity_id,
            )
        )
        .where(
            walk_cte.c.hop < literal(max_hops),
            walk_cte.c.is_cycle.is_(False),
        )
    )
    walk_cte = walk_cte.union_all(walk_step)

    walk_rows = session.execute(
        select(
            walk_cte.c.entity_id,
            func.min(
                case((walk_cte.c.is_cycle.is_(False), walk_cte.c.hop), else_=None)
            ).label("min_hop"),
            func.sum(
                case((walk_cte.c.is_cycle.is_(True), 1), else_=0)
            ).label("cycle_hits"),
        ).group_by(walk_cte.c.entity_id)
    ).all()

    min_hop_by_entity: dict[uuid.UUID, int] = {}
    sql_cycles_terminated = 0
    for ent_id, min_hop, cycle_hits in walk_rows:
        uid = ent_id if isinstance(ent_id, uuid.UUID) else uuid.UUID(str(ent_id))
        if min_hop is not None:
            min_hop_by_entity[uid] = int(min_hop)
        sql_cycles_terminated += int(cycle_hits or 0)

    frontier_sq = (
        select(walk_cte.c.entity_id)
        .where(
            walk_cte.c.is_cycle.is_(False),
            walk_cte.c.hop < literal(max_hops),
        )
        .distinct()
        .subquery()
    )
    edge_rows = session.execute(
        select(
            candidate_edges.c.edge_kind,
            candidate_edges.c.edge_id,
        )
        .distinct()
        .join(frontier_sq, frontier_sq.c.entity_id == candidate_edges.c.src_entity_id)
    ).all()

    rel_ids: list[uuid.UUID] = []
    asrt_ids: list[uuid.UUID] = []
    for edge_kind, raw_eid in edge_rows:
        eid = raw_eid if isinstance(raw_eid, uuid.UUID) else uuid.UUID(str(raw_eid))
        if edge_kind == "HISTORICAL_RELATIONSHIP":
            rel_ids.append(eid)
        else:
            asrt_ids.append(eid)

    rel_ids.sort(key=str)
    asrt_ids.sort(key=str)

    return _ReachableSubgraphCteResult(
        min_hop_by_entity=min_hop_by_entity,
        relationship_ids=tuple(rel_ids),
        assertion_ids=tuple(asrt_ids),
        sql_cycles_terminated=sql_cycles_terminated,
    )


def _batch_fetch_by_ids(
    session: Session,
    model_cls: type[Any],
    ids: Collection[uuid.UUID],
    *,
    chunk_size: int = 400,
) -> dict[uuid.UUID, Any]:
    if not ids:
        return {}
    ordered_ids = sorted(set(ids), key=str)
    out: dict[uuid.UUID, Any] = {}
    for offset in range(0, len(ordered_ids), chunk_size):
        chunk = ordered_ids[offset : offset + chunk_size]
        rows = session.scalars(select(model_cls).where(model_cls.id.in_(chunk))).all()
        for row in rows:
            out[row.id] = row
    return out


def explore_entity_subgraph(
    session: Session,
    *,
    seed_entity_id: uuid.UUID,
    max_hops: int = 2,
    max_nodes: int = 200,
    publication_states: Sequence[PublicationState | str] | None = None,
    caller_communities: set[str] | None = None,
    caller_roles: set[str] | None = None,
    caller_acknowledged_trauma_gate: bool = True,
) -> SubgraphExplorationResult:
    """Traverse `HistoricalRelationship` and `Assertion` links up to `max_hops` (1 <= k <= 4)
    using a dialect-portable cycle-safe SQL `WITH RECURSIVE` CTE followed by Two-Lattice
    stewardship gating, returning nodes, typed semantic edges, supporting and contradicting
    evidence span counts, and competing disputed assertions.
    """
    if not (1 <= max_hops <= 4):
        raise ValueError(f"max_hops must satisfy 1 <= max_hops <= 4, got {max_hops}")
    if max_nodes < 1:
        raise ValueError(f"max_nodes must be >= 1, got {max_nodes}")

    seed = session.get(Entity, seed_entity_id)
    if seed is None:
        raise KeyError(f"Seed Entity {seed_entity_id} not found")

    if not _entity_allowed_for_caller(
        session,
        seed,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=caller_acknowledged_trauma_gate,
    ):
        return SubgraphExplorationResult(
            seed_entity_id=seed_entity_id,
            max_hops=max_hops,
            nodes=[],
            edges=[],
            competing_assertions=[],
            cycles_prevented_count=0,
            seed_access_denied=True,
        )

    if publication_states is None:
        allowed_pub_states = {PublicationState.PUBLISHED.value}
    else:
        allowed_pub_states = {
            s.value if isinstance(s, PublicationState) else str(s)
            for s in publication_states
        }
    allowed_pub_states.discard(PublicationState.TOMBSTONED_REDACTED.value)

    cte_subgraph = _query_reachable_subgraph_cte(
        session,
        seed_entity_id=seed_entity_id,
        max_hops=max_hops,
        allowed_pub_states=allowed_pub_states,
    )

    prefetched_entities = _batch_fetch_by_ids(
        session, Entity, cte_subgraph.min_hop_by_entity.keys()
    )
    prefetched_entities[seed_entity_id] = seed
    prefetched_rels = _batch_fetch_by_ids(
        session, HistoricalRelationship, cte_subgraph.relationship_ids
    )
    prefetched_bin_asrts = _batch_fetch_by_ids(
        session, Assertion, cte_subgraph.assertion_ids
    )

    rels_by_entity: dict[uuid.UUID, list[HistoricalRelationship]] = {}
    for rel in sorted(prefetched_rels.values(), key=lambda r: r.ark_id):
        rels_by_entity.setdefault(rel.from_entity_id, []).append(rel)
        if rel.to_entity_id != rel.from_entity_id:
            rels_by_entity.setdefault(rel.to_entity_id, []).append(rel)

    bin_asrts_by_entity: dict[uuid.UUID, list[Assertion]] = {}
    for asrt in sorted(prefetched_bin_asrts.values(), key=lambda a: a.ark_id):
        bin_asrts_by_entity.setdefault(asrt.subject_entity_id, []).append(asrt)
        if asrt.object_entity_id is not None and asrt.object_entity_id != asrt.subject_entity_id:
            bin_asrts_by_entity.setdefault(asrt.object_entity_id, []).append(asrt)

    visited_hops: dict[uuid.UUID, int] = {seed_entity_id: 0}
    entity_cache: dict[uuid.UUID, Entity] = {seed_entity_id: seed}
    allowed_entity_memo: dict[uuid.UUID, bool] = {seed_entity_id: True}
    seen_edge_keys: set[tuple[str, uuid.UUID]] = set()
    edges: list[SubgraphEdge] = []
    cycles_prevented = 0

    competing_map: dict[uuid.UUID, CompetingAssertionSummary] = {}

    def _is_ent_allowed(ent_obj: Entity) -> bool:
        cached = allowed_entity_memo.get(ent_obj.id)
        if cached is not None:
            return cached
        ok = _entity_allowed_for_caller(
            session,
            ent_obj,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            caller_acknowledged_trauma_gate=caller_acknowledged_trauma_gate,
        )
        allowed_entity_memo[ent_obj.id] = ok
        return ok

    def _record_competing_assertion(
        asrt: Assertion,
        *,
        epistemic_rel: str | None = None,
        paired_id: uuid.UUID | None = None,
    ) -> None:
        if (
            asrt.tombstoned_at is not None
            or asrt.publication_state not in allowed_pub_states
            or asrt.current_revision_id is None
        ):
            return
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            return
        sup_c, con_c = _count_revision_spans(session, rev.id)
        competing_map[asrt.id] = CompetingAssertionSummary(
            assertion_id=asrt.id,
            ark_id=asrt.ark_id,
            subject_entity_id=asrt.subject_entity_id,
            predicate=asrt.predicate,
            summary_statement=rev.summary_statement,
            evidentiary_status=rev.evidentiary_status,
            polarity=rev.polarity,
            supporting_span_count=sup_c,
            contradicting_span_count=con_c,
            epistemic_relation_type=epistemic_rel,
            paired_assertion_id=paired_id,
        )

    queue: deque[tuple[uuid.UUID, int]] = deque([(seed_entity_id, 0)])

    while queue:
        curr_ent_id, curr_hop = queue.popleft()
        if curr_hop >= max_hops:
            continue

        # 1. Traverse CTE-discovered HistoricalRelationship edges incident to curr_ent_id
        for rel in rels_by_entity.get(curr_ent_id, ()):
            edge_key = ("HISTORICAL_RELATIONSHIP", rel.id)
            if edge_key in seen_edge_keys:
                continue

            other_id = (
                rel.to_entity_id
                if rel.from_entity_id == curr_ent_id
                else rel.from_entity_id
            )
            other_ent = (
                entity_cache.get(other_id)
                or prefetched_entities.get(other_id)
                or session.get(Entity, other_id)
            )
            if other_ent is None or not _is_ent_allowed(other_ent):
                continue

            backing_asrt: Assertion | None = None
            sup_spans = 0
            con_spans = 0
            if rel.backing_assertion_id is not None:
                backing_asrt = prefetched_bin_asrts.get(
                    rel.backing_assertion_id
                ) or session.get(Assertion, rel.backing_assertion_id)
                if (
                    backing_asrt is None
                    or backing_asrt.tombstoned_at is not None
                    or backing_asrt.publication_state not in allowed_pub_states
                ):
                    continue
                sup_spans, con_spans = _count_revision_spans(
                    session, backing_asrt.current_revision_id
                )

            if other_id in visited_hops:
                cycles_prevented += 1
            elif len(visited_hops) < max_nodes:
                visited_hops[other_id] = curr_hop + 1
                entity_cache[other_id] = other_ent
                queue.append((other_id, curr_hop + 1))
            else:
                continue

            seen_edge_keys.add(edge_key)
            edges.append(
                SubgraphEdge(
                    edge_id=rel.id,
                    ark_id=rel.ark_id,
                    edge_kind="HISTORICAL_RELATIONSHIP",
                    from_entity_id=rel.from_entity_id,
                    to_entity_id=rel.to_entity_id,
                    relation_type=rel.relation_type,
                    relationship_semantics=rel.relationship_semantics,
                    supporting_span_count=sup_spans,
                    contradicting_span_count=con_spans,
                    epistemic_relation_type=rel.epistemic_relation_type,
                    valid_edtf=rel.valid_edtf,
                    backing_assertion_id=rel.backing_assertion_id,
                    competing_assertion_id=rel.competing_assertion_id,
                )
            )

            # Surface competing disputed assertions referenced by this relationship
            is_disputed_rel = (
                rel.competing_assertion_id is not None
                or rel.relationship_semantics == RelationshipSemantics.DISPUTED_RELATIONSHIP.value
                or rel.epistemic_relation_type
                in {
                    EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value,
                    EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE.value,
                    EpistemicRelationType.SCOPE_DIVERGENCE.value,
                }
            )
            if is_disputed_rel:
                if backing_asrt is not None:
                    _record_competing_assertion(
                        backing_asrt,
                        epistemic_rel=rel.epistemic_relation_type,
                        paired_id=rel.competing_assertion_id,
                    )
                if rel.competing_assertion_id is not None:
                    comp_asrt = prefetched_bin_asrts.get(
                        rel.competing_assertion_id
                    ) or session.get(Assertion, rel.competing_assertion_id)
                    if comp_asrt is not None:
                        _record_competing_assertion(
                            comp_asrt,
                            epistemic_rel=rel.epistemic_relation_type,
                            paired_id=rel.backing_assertion_id,
                        )

        # 2. Traverse CTE-discovered Assertion binary entity links incident to curr_ent_id
        if allowed_pub_states:
            for asrt in bin_asrts_by_entity.get(curr_ent_id, ()):
                if asrt.object_entity_id is None or asrt.current_revision_id is None:
                    continue
                edge_key = ("ASSERTION", asrt.id)
                if edge_key in seen_edge_keys:
                    continue

                other_id = (
                    asrt.object_entity_id
                    if asrt.subject_entity_id == curr_ent_id
                    else asrt.subject_entity_id
                )
                other_ent = (
                    entity_cache.get(other_id)
                    or prefetched_entities.get(other_id)
                    or session.get(Entity, other_id)
                )
                if other_ent is None or not _is_ent_allowed(other_ent):
                    continue

                rev = session.get(AssertionRevision, asrt.current_revision_id)
                if rev is None:
                    continue
                sup_spans, con_spans = _count_revision_spans(session, rev.id)

                if other_id in visited_hops:
                    cycles_prevented += 1
                elif len(visited_hops) < max_nodes:
                    visited_hops[other_id] = curr_hop + 1
                    entity_cache[other_id] = other_ent
                    queue.append((other_id, curr_hop + 1))
                else:
                    continue

                seen_edge_keys.add(edge_key)
                edges.append(
                    SubgraphEdge(
                        edge_id=asrt.id,
                        ark_id=asrt.ark_id,
                        edge_kind="ASSERTION",
                        from_entity_id=asrt.subject_entity_id,
                        to_entity_id=asrt.object_entity_id,
                        relation_type=asrt.predicate,
                        relationship_semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED.value,
                        supporting_span_count=sup_spans,
                        contradicting_span_count=con_spans,
                        epistemic_relation_type=None,
                        valid_edtf=rev.valid_edtf,
                        backing_assertion_id=asrt.id,
                        competing_assertion_id=None,
                    )
                )

    # 3. Build SubgraphNode summaries & inspect unary/binary assertions on visited nodes for disputes
    nodes: list[SubgraphNode] = []
    for ent_id, hop_dist in sorted(visited_hops.items(), key=lambda kv: (kv[1], str(kv[0]))):
        ent = entity_cache[ent_id]
        node_sup = 0
        node_con = 0
        by_predicate: dict[str, list[tuple[Assertion, AssertionRevision]]] = {}

        if allowed_pub_states:
            ent_asrts = session.scalars(
                select(Assertion).where(
                    (Assertion.subject_entity_id == ent_id)
                    | (Assertion.object_entity_id == ent_id),
                    Assertion.publication_state.in_(allowed_pub_states),
                    Assertion.tombstoned_at.is_(None),
                )
            ).all()
            for ea in ent_asrts:
                if ea.current_revision_id is None:
                    continue
                erev = session.get(AssertionRevision, ea.current_revision_id)
                if erev is None:
                    continue
                s_cnt, c_cnt = _count_revision_spans(session, erev.id)
                node_sup += s_cnt
                node_con += c_cnt

                if (
                    erev.evidentiary_status == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value
                    or c_cnt > 0
                ):
                    _record_competing_assertion(ea)

                if ea.subject_entity_id == ent_id:
                    by_predicate.setdefault(ea.predicate, []).append((ea, erev))

        # Detect same-subject same-predicate opposing polarities or multi-perspective claims
        for _pred, group in by_predicate.items():
            if len(group) >= 2:
                polarities = {r.polarity for _, r in group}
                has_conflict = (
                    Polarity.AFFIRMED.value in polarities
                    and Polarity.EXPLICITLY_NEGATED.value in polarities
                ) or any(
                    r.evidentiary_status == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value
                    for _, r in group
                )
                if has_conflict:
                    first_id = group[0][0].id
                    for idx, (ga, _gr) in enumerate(group):
                        paired = group[1][0].id if idx == 0 else first_id
                        if ga.id not in competing_map:
                            _record_competing_assertion(
                                ga,
                                epistemic_rel=EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value,
                                paired_id=paired,
                            )

        nodes.append(
            SubgraphNode(
                entity_id=ent.id,
                ark_id=ent.ark_id,
                canonical_label=ent.canonical_label,
                entity_type=ent.entity_type,
                hop_distance=hop_dist,
                risk_tier=ent.risk_tier,
                supporting_span_count=node_sup,
                contradicting_span_count=node_con,
                community_narratives=get_joined_community_narratives(
                    session, target_entity_id=ent.id
                ),
            )
        )

    edges.sort(key=lambda e: e.ark_id)
    competing_list = sorted(competing_map.values(), key=lambda c: c.ark_id)

    return SubgraphExplorationResult(
        seed_entity_id=seed_entity_id,
        max_hops=max_hops,
        nodes=nodes,
        edges=edges,
        competing_assertions=competing_list,
        cycles_prevented_count=cycles_prevented,
        seed_access_denied=False,
    )
