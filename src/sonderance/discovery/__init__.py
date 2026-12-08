"""Hybrid Knowledge Discovery, Falsifiable Connection Hypotheses & EPIG Research Prioritization."""

from __future__ import annotations

from sonderance.discovery.catalog_hypotheses import (
    CatalogHypothesisMaterializationReport,
    materialize_cross_community_hypotheses,
)
from sonderance.discovery.connections import (
    ConnectionClass,
    ConnectionEpistemicViolationError,
    NegativeControlQuerySpec,
    discover_candidate_connections,
    execute_negative_control_query,
    validate_and_publish_connection_hypothesis,
)
from sonderance.discovery.prioritization import (
    ALLOWED_PRIORITY_FACTOR_KEYS,
    DEFAULT_PRIORITY_WEIGHTS,
    KnowledgeGapCategory,
    PriorityEthicsViolationError,
    scan_knowledge_gaps_and_prioritize_tasks,
    validate_priority_weights,
)
from sonderance.discovery.search import (
    AllenFilterMode,
    CompetingAssertionSummary,
    DeterministicCharNgramEmbedder,
    EmbeddingAdapterProtocol,
    HybridSearchResponse,
    SearchDocKind,
    SearchHit,
    SpatialBoundingBox,
    SubgraphEdge,
    SubgraphExplorationResult,
    SubgraphNode,
    cosine_similarity_unit_vectors,
    explore_entity_subgraph,
    hybrid_search,
    sync_fts5_knowledge_index,
)

__all__ = [
    "ALLOWED_PRIORITY_FACTOR_KEYS",
    "AllenFilterMode",
    "CatalogHypothesisMaterializationReport",
    "CompetingAssertionSummary",
    "ConnectionClass",
    "ConnectionEpistemicViolationError",
    "DEFAULT_PRIORITY_WEIGHTS",
    "DeterministicCharNgramEmbedder",
    "EmbeddingAdapterProtocol",
    "HybridSearchResponse",
    "KnowledgeGapCategory",
    "NegativeControlQuerySpec",
    "PriorityEthicsViolationError",
    "SearchDocKind",
    "SearchHit",
    "SpatialBoundingBox",
    "SubgraphEdge",
    "SubgraphExplorationResult",
    "SubgraphNode",
    "cosine_similarity_unit_vectors",
    "discover_candidate_connections",
    "execute_negative_control_query",
    "explore_entity_subgraph",
    "hybrid_search",
    "materialize_cross_community_hypotheses",
    "scan_knowledge_gaps_and_prioritize_tasks",
    "sync_fts5_knowledge_index",
    "validate_and_publish_connection_hypothesis",
    "validate_priority_weights",
]
