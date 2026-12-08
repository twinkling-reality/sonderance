"""Verified Tier-1 archival & statistical source adapters and foundational Public Domain seed corpus."""

from sonderance.ingestion.adapters.base import (
    ArchivalUpstreamError,
    IngestedSourceBundle,
    SlidingWindowRateLimiter,
    SourceAdapter,
    index_fts_document_if_available,
    persist_source_artifact,
)
from sonderance.ingestion.adapters.bjs_ncvs import (
    KNOWN_NCVS_MEASUREMENT_BREAKS,
    NCVS_PARQUET_SCHEMA,
    BjsNcvsAdapter,
    NcvsValidationError,
    compute_weighted_nonreporting_summary,
    parse_ncvs_notify,
    validate_and_normalize_ncvs_row,
)
from sonderance.ingestion.adapters.curated_corpus import (
    CuratedCorpusManifest,
    create_synthetic_test_source,
    load_foundational_public_domain_corpus,
)
from sonderance.ingestion.adapters.loc import (
    LibraryOfCongressAdapter,
    extract_loc_years,
    is_public_domain_loc_item,
    normalize_loc_edtf,
)
from sonderance.ingestion.adapters.wikidata import (
    ParsedWikidataClaim,
    ParsedWikidataEntity,
    WikidataEntityAdapter,
    WikidataIngestionResult,
)

__all__ = [
    "ArchivalUpstreamError",
    "BjsNcvsAdapter",
    "CuratedCorpusManifest",
    "IngestedSourceBundle",
    "KNOWN_NCVS_MEASUREMENT_BREAKS",
    "LibraryOfCongressAdapter",
    "NCVS_PARQUET_SCHEMA",
    "NcvsValidationError",
    "ParsedWikidataClaim",
    "ParsedWikidataEntity",
    "SlidingWindowRateLimiter",
    "SourceAdapter",
    "WikidataEntityAdapter",
    "WikidataIngestionResult",
    "compute_weighted_nonreporting_summary",
    "create_synthetic_test_source",
    "extract_loc_years",
    "index_fts_document_if_available",
    "is_public_domain_loc_item",
    "load_foundational_public_domain_corpus",
    "normalize_loc_edtf",
    "parse_ncvs_notify",
    "persist_source_artifact",
    "validate_and_normalize_ncvs_row",
]
