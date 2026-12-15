"""U.S. Census Bureau Population Denominator Panel Adapter & Historical Racial Taxonomy Breaks.

Supports Tier-1 Public Domain Census bulk table parsing (`www2.census.gov`) and Tier-2 Census
Data API (`api.census.gov/data/`, `census_max_rpm=20` with cloud-IP `missing_key.html` detection),
registering verified `StatisticalDataset` denominator panels via `register_statistical_dataset`
annotated with `HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS`.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.dynamics.specs import (
    MissingnessRegime,
    SourceModality,
    register_statistical_dataset,
)
from sonderance.ingestion.adapters.base import (
    ArchivalUpstreamError,
    IngestedSourceBundle,
    SlidingWindowRateLimiter,
    persist_source_artifact,
)
from sonderance.ingestion.security import RestrictedSourcePolicyError, assert_domain_permitted
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import canonical_json_bytes
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import StatisticalDataset

NO_COPYRIGHT_US_URI = "http://rightsstatements.org/vocab/NoC-US/1.0/"


class CensusDenominatorValidationError(ValueError):
    """Raised when Census population denominator rows contain non-positive or malformed values."""


HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS: tuple[dict[str, Any], ...] = (
    {
        "year": 1870,
        "edtf": "1870",
        "code": "1870_EXPANSION_OF_CHINESE_ENUMERATION",
        "description": (
            "Expansion of national 'Chinese' and taxed 'Indian' racial schedule categories on "
            "the 1870 decennial census schedule (non-taxed reservation Indigenous nations "
            "remained omitted from general population schedules until 1890)."
        ),
        "comparability_impact": "SUBGROUP_ONSET_AND_RESERVATION_EXCLUSION",
    },
    {
        "year": 1930,
        "edtf": "1930",
        "code": "1930_SEPARATE_MEXICAN_RACIAL_CATEGORY",
        "description": (
            "Introduction of a separate 'Mexican' category on the 1930 decennial race item via "
            "enumerator blood-and-birthplace instructions, breaking continuity with 1920 'White' totals."
        ),
        "comparability_impact": "RACE_ETHNICITY_RECLASSIFICATION",
    },
    {
        "year": 1940,
        "edtf": "1940",
        "code": "1940_REMOVAL_OF_MEXICAN_RACIAL_CATEGORY",
        "description": (
            "Elimination of the 1930 'Mexican' racial category following Mexican diplomatic and "
            "Mexican-American civil-rights protest, returning Mexican-origin residents to 'White' "
            "unless classified as Indigenous or another non-white group."
        ),
        "comparability_impact": "RACE_ETHNICITY_RECLASSIFICATION",
    },
    {
        "year": 1960,
        "edtf": "1960",
        "code": "1960_MAIL_SELF_ENUMERATION_TRANSITION",
        "description": (
            "Transition from enumerator visual observation to household mail self-enumeration, "
            "substantially shifting Indigenous, Asian, and multiracial population counts."
        ),
        "comparability_impact": "INSTRUMENT_MODE_SHIFT",
    },
    {
        "year": 1977,
        "edtf": "1977",
        "code": "1977_OMB_STATISTICAL_POLICY_DIRECTIVE_15",
        "description": (
            "OMB Statistical Policy Directive No. 15 establishing four minimum federal racial "
            "categories plus an orthogonal Hispanic-origin ethnicity item (implemented in 1980 Census)."
        ),
        "comparability_impact": "FEDERAL_STANDARD_ESTABLISHMENT",
    },
    {
        "year": 2000,
        "edtf": "1997/2000",
        "code": "2000_OMB_1997_MARK_ONE_OR_MORE_MULTIRACE_BREAK",
        "description": (
            "1997 OMB revision implemented in Census 2000 introducing 'Mark one or more' "
            "multiracial responses and splitting 'Asian' from 'Native Hawaiian and Other Pacific "
            "Islander', breaking naive single-race denominator continuity (`race_alone` vs "
            "`race_alone_or_in_combination`)."
        ),
        "comparability_impact": "SINGLE_TO_MULTIRACE_DENOMINATOR_SPLIT",
    },
    {
        "year": 2020,
        "edtf": "2020",
        "code": "2020_DIFFERENTIAL_PRIVACY_DAS_AND_TWO_QUESTION_CODING",
        "description": (
            "2020 Decennial Census TopDown Differential Privacy Disclosure Avoidance System (DAS) "
            "noise injection on small geographic cells paired with revised two-question Hispanic "
            "and detailed race write-in coding."
        ),
        "comparability_impact": "PRIVACY_NOISE_AND_WRITEIN_CODING_SHIFT",
    },
    {
        "year": 2022,
        "edtf": "2022",
        "code": "2022_CONNECTICUT_COUNTY_TO_PLANNING_REGION_FIPS",
        "description": (
            "Replacement of Connecticut's 8 legacy county FIPS codes (09001-09015) with 9 "
            "Councils of Governments planning-region FIPS equivalents (09110-09190)."
        ),
        "comparability_impact": "GEOGRAPHIC_FIPS_BOUNDARY_REPLACEMENT",
    },
)

_CT_LEGACY_COUNTY_FIPS: frozenset[str] = frozenset(
    {"09001", "09003", "09005", "09007", "09009", "09011", "09013", "09015"}
)
_CT_PLANNING_REGION_FIPS: frozenset[str] = frozenset(
    {"09110", "09120", "09130", "09140", "09150", "09160", "09170", "09180", "09190"}
)


def classify_census_racial_taxonomy_regime(year: int) -> str:
    """Return the operative federal Census racial-classification regime label for `year`."""
    if year < 1870:
        return "PRE_1870_ENUMERATOR_LIMITED_SCHEDULE"
    if year < 1930:
        return "1870_1920_ENUMERATOR_EXPANDED_ASIAN_SCHEDULE"
    if year < 1940:
        return "1930_SEPARATE_MEXICAN_RACE_SCHEDULE"
    if year < 1960:
        return "1940_1950_ENUMERATOR_MEXICAN_RECLASSIFIED_WHITE"
    if year < 1980:
        return "1960_1970_MAIL_SELF_ENUMERATION_PRE_OMB15"
    if year < 2000:
        return "1980_1990_OMB_DIRECTIVE_15_SINGLE_RACE"
    if year < 2020:
        return "2000_2019_OMB_1997_MULTIRACE_MARK_ONE_OR_MORE"
    return "2020_PLUS_OMB_1997_DAS_DIFFERENTIAL_PRIVACY"


def select_applicable_census_taxonomy_breaks(
    min_year: int,
    max_year: int,
    *,
    include_connecticut_fips_break: bool = True,
) -> list[dict[str, Any]]:
    """Select all cataloged Census racial-taxonomy & FIPS breaks falling in `[min_year, max_year]`."""
    lo, hi = min(min_year, max_year), max(min_year, max_year)
    selected: list[dict[str, Any]] = []
    for brk in HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS:
        b_yr = int(brk["year"])
        if brk["code"] == "2022_CONNECTICUT_COUNTY_TO_PLANNING_REGION_FIPS" and not include_connecticut_fips_break:
            continue
        # Include breaks occurring inside or immediately defining the panel's baseline regime
        if lo <= b_yr <= hi or (brk["code"] == "2000_OMB_1997_MARK_ONE_OR_MORE_MULTIRACE_BREAK" and lo <= 2000 <= hi):
            selected.append(dict(brk))
    if not selected:
        # Always document the operative baseline regime boundary nearest <= lo
        prior = [b for b in HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS if int(b["year"]) <= lo]
        if prior:
            selected.append(dict(prior[-1]))
    return selected


def validate_and_normalize_census_denominator_row(
    row: Mapping[str, Any],
    *,
    index: int = 0,
) -> dict[str, Any]:
    """Validate and normalize a Census geographic population denominator record."""
    raw_year = row.get("year")
    if raw_year is None or str(raw_year).strip() == "":
        raise CensusDenominatorValidationError(f"Census row {index} missing `year`.")
    try:
        year = int(float(str(raw_year).strip()))
    except ValueError as exc:
        raise CensusDenominatorValidationError(
            f"Census row {index} has non-integer `year`: {raw_year!r}"
        ) from exc
    if not (1790 <= year <= 2100):
        raise CensusDenominatorValidationError(
            f"Census row {index} `year`={year} outside U.S. Census horizon [1790, 2100]."
        )

    raw_pop = (
        row.get("population")
        if row.get("population") is not None
        else row.get("pop_denominator", row.get("P1_001N", row.get("P001001", row.get("B01003_001E"))))
    )
    if raw_pop is None or isinstance(raw_pop, bool) or str(raw_pop).strip() == "":
        raise CensusDenominatorValidationError(
            f"Census row {index} missing mandatory positive population denominator."
        )
    try:
        population = float(str(raw_pop).replace(",", "").strip())
    except ValueError as exc:
        raise CensusDenominatorValidationError(
            f"Census row {index} has non-numeric population={raw_pop!r}."
        ) from exc
    if not math.isfinite(population) or population <= 0.0:
        raise CensusDenominatorValidationError(
            f"Census row {index} population must be finite and > 0, got {population!r}."
        )

    state_fips = str(row.get("state") or row.get("state_fips") or "").strip()
    county_fips = str(row.get("county") or row.get("county_fips") or "").strip()
    explicit_fips = str(
        row.get("fips") or row.get("geoid") or row.get("unit_id") or ""
    ).strip()
    if explicit_fips:
        unit_id = explicit_fips
    elif state_fips and county_fips:
        unit_id = f"{state_fips.zfill(2)}{county_fips.zfill(3)}"
    elif state_fips:
        unit_id = state_fips.zfill(2)
    else:
        unit_id = f"geo_{index:04d}"

    geo_name = str(
        row.get("geography_name") or row.get("NAME") or row.get("name") or unit_id
    ).strip()

    ct_fips_regime = "STANDARD_FIPS"
    if unit_id in _CT_LEGACY_COUNTY_FIPS:
        ct_fips_regime = "CT_LEGACY_8_COUNTY_PRE_2022"
    elif unit_id in _CT_PLANNING_REGION_FIPS:
        ct_fips_regime = "CT_9_PLANNING_REGION_2022_PLUS"

    normalized: dict[str, Any] = {
        "unit_id": unit_id,
        "fips": unit_id,
        "geography_name": geo_name,
        "year": year,
        "population": population,
        "racial_taxonomy_regime": str(
            row.get("racial_taxonomy_regime") or classify_census_racial_taxonomy_regime(year)
        ),
        "fips_boundary_regime": ct_fips_regime,
    }

    # Preserve optional non-negative incident count or subgroup denominator columns
    for count_key in ("count", "incident_count", "anti_asian_incidents"):
        if row.get(count_key) is not None:
            c_val = float(str(row[count_key]).replace(",", "").strip())
            if not math.isfinite(c_val) or c_val < 0.0:
                raise CensusDenominatorValidationError(
                    f"Census row {index} `{count_key}` must be >= 0 and finite, got {c_val!r}."
                )
            normalized[count_key] = c_val

    for str_key in ("state_abbr", "source_system"):
        if row.get(str_key) is not None and str(row[str_key]).strip():
            normalized[str_key] = str(row[str_key]).strip()

    for sub_key in (
        "race_concept",
        "pop_asian_alone",
        "asian_alone_pop_2020",
        "pop_black_alone",
        "pop_indigenous_alone",
        "pop_hispanic_latino",
        "pop_white_non_hispanic",
        "pop_two_or_more_races",
    ):
        if row.get(sub_key) is not None:
            val = row[sub_key]
            if sub_key == "race_concept":
                normalized[sub_key] = str(val).strip()
            else:
                s_val = float(str(val).replace(",", "").strip())
                if not math.isfinite(s_val) or s_val < 0.0:
                    raise CensusDenominatorValidationError(
                        f"Census row {index} subgroup `{sub_key}` must be >= 0, got {s_val!r}."
                    )
                normalized[sub_key] = s_val

    return normalized


def parse_census_api_matrix(
    matrix: Sequence[Sequence[Any]],
    *,
    year: int,
) -> list[dict[str, Any]]:
    """Parse a U.S. Census Data API array-of-arrays `[headers, row1, ...]` into normalized rows."""
    if len(matrix) < 2:
        raise CensusDenominatorValidationError(
            "Census Data API matrix must include a header row and at least one data row."
        )
    headers = [str(col).strip() for col in matrix[0]]
    rows_out: list[dict[str, Any]] = []
    for idx, values in enumerate(matrix[1:]):
        if len(values) != len(headers):
            raise CensusDenominatorValidationError(
                f"Census Data API row {idx} length ({len(values)}) does not match header ({len(headers)})."
            )
        row_dict: dict[str, Any] = dict(zip(headers, values, strict=True))
        row_dict.setdefault("year", year)
        rows_out.append(validate_and_normalize_census_denominator_row(row_dict, index=idx))
    return rows_out


def parse_census_csv_text(csv_text: str) -> list[dict[str, Any]]:
    """Parse a keyless Tier-1 `www2.census.gov` CSV extract into normalized denominator rows."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    normalized = [
        validate_and_normalize_census_denominator_row(raw, index=idx)
        for idx, raw in enumerate(reader)
    ]
    if not normalized:
        raise CensusDenominatorValidationError("Census CSV contained zero denominator rows.")
    return normalized


class CensusDenominatorAdapter:
    """Verified adapter for Public Domain U.S. Census Bureau population denominator panels."""

    adapter_name: str = "us_census_denominators"
    CENSUS_API_BASE_URL: str = "https://api.census.gov/data"
    CENSUS_BULK_FTP_BASE_URL: str = "https://www2.census.gov/programs-surveys/popest/datasets"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key
        self._owns_client = client is None
        self._user_agent = user_agent or settings.user_agent
        self._timeout = (
            settings.http_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        # Disable auto-redirect on Census API calls so HTTP 302 -> missing_key.html is caught cleanly!
        self._client = client or httpx.Client(
            timeout=self._timeout,
            follow_redirects=False,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=settings.census_max_rpm,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def fetch_api_table(
        self,
        *,
        year: int = 2020,
        dataset_path: str = "dec/pl",
        variables: Sequence[str] = ("NAME", "P1_001N"),
        for_geography: str = "state:*",
        in_geography: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query `api.census.gov/data/{year}/{dataset_path}` with cloud-IP `missing_key.html` guard."""
        clean_path = dataset_path.strip("/")
        url = f"{self.CENSUS_API_BASE_URL}/{year}/{clean_path}"
        assert_domain_permitted(url)
        self.rate_limiter.acquire()

        params: dict[str, str] = {
            "get": ",".join(variables),
            "for": for_geography,
        }
        if in_geography:
            params["in"] = in_geography
        if self._api_key:
            params["key"] = self._api_key

        response = self._client.get(
            url,
            params=params,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        location_hdr = response.headers.get("location", "").lower()
        key_err_hdr = response.headers.get("x-datawebapi-keyerror", "")
        if (
            response.status_code in {301, 302, 303, 307, 308}
            and ("missing_key" in location_hdr or key_err_hdr == "1")
        ) or key_err_hdr == "1":
            raise ArchivalUpstreamError(
                "U.S. Census Data API redirected to `missing_key.html` (`x-datawebapi-keyerror: 1`); "
                "supply `CENSUS_API_KEY` or ingest keyless Public Domain files from `www2.census.gov`."
            )
        if response.status_code == 429:
            raise ArchivalUpstreamError("U.S. Census Data API returned HTTP 429 rate-limit status.")
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError(
                "U.S. Census Data API returned HTML instead of JSON matrix."
            )
        response.raise_for_status()
        matrix = response.json()
        if not isinstance(matrix, list):
            raise ArchivalUpstreamError("Expected JSON array-of-arrays matrix from U.S. Census API.")
        return parse_census_api_matrix(matrix, year=year)

    def fetch_bundles(self, query: str = "state:*", *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        for_geo = query.strip() or "state:*"
        rows = self.fetch_api_table(for_geography=for_geo)[: max(1, limit)]
        uri = f"{self.CENSUS_API_BASE_URL}/2020/dec/pl?for={for_geo}"
        return [
            IngestedSourceBundle(
                uri=uri,
                title="U.S. Census Bureau Decennial Redistricting (P.L. 94-171) Denominator Extract",
                source_type="CENSUS_TABLE",
                raw_bytes=canonical_json_bytes(rows),
                raw_text=(
                    f"U.S. Census P.L. 94-171 population denominators (2020): {len(rows)} geographies."
                ),
                holding_institution="U.S. Census Bureau (Department of Commerce)",
                reported_edtf="2020",
                copyright_status_uri=NO_COPYRIGHT_US_URI,
                risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
                metadata={
                    "adapter": self.adapter_name,
                    "row_count": len(rows),
                },
            )
        ]

    def materialize_denominator_panel(
        self,
        session: Session,
        cas: ContentAddressedStore,
        *,
        rows: Sequence[Mapping[str, Any]],
        slug: str = "us-census-population-denominators",
        version: str = "2026.12",
        title: str = "U.S. Census Bureau Harmonized Population Denominator Panel",
        unit_of_analysis: str = "county-decade",
        geographic_scope: str = "United States (County & Planning-Region FIPS)",
        universe_definition: str = (
            "Total resident population enumerated by U.S. Decennial Census and Intercensal "
            "Population Estimates across historical OMB racial-taxonomy regimes."
        ),
        source_origin: str = "us_census_public_domain",
        allow_derived_nhgis_internal_only: bool = False,
    ) -> StatisticalDataset:
        """Validate Census denominator rows, attach `HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS`,
        and register a CAS-backed `StatisticalDataset` via `register_statistical_dataset`.
        """
        if source_origin.strip().lower() == "ipums_nhgis" and not allow_derived_nhgis_internal_only:
            raise RestrictedSourcePolicyError(
                "Raw IPUMS NHGIS extracts prohibit public redistribution without written IPUMS "
                "permission (`DERIVED_ONLY_NO_RAW_EXPORT`); use Public Domain `census.gov` tables "
                "for redistributable editions."
            )

        existing = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == slug,
                StatisticalDataset.version == version,
            )
        )
        if existing is not None:
            return existing

        normalized = [
            validate_and_normalize_census_denominator_row(r, index=idx)
            for idx, r in enumerate(rows)
        ]
        if not normalized:
            raise CensusDenominatorValidationError("Cannot materialize empty Census denominator panel.")

        years = sorted({int(r["year"]) for r in normalized})
        temporal_edtf = (
            f"{years[0]:04d}" if len(years) == 1 else f"{years[0]:04d}/{years[-1]:04d}"
        )
        parse_edtf(temporal_edtf)

        has_ct_codes = any(str(r["fips"]).startswith("09") for r in normalized) or years[-1] >= 2022
        applicable_breaks = select_applicable_census_taxonomy_breaks(
            years[0],
            years[-1],
            include_connecticut_fips_break=has_ct_codes,
        )

        source_uri = f"{self.CENSUS_BULK_FTP_BASE_URL}/{slug}-{version}.json"
        backing_src = persist_source_artifact(
            session,
            cas,
            uri=source_uri,
            title=f"{title} ({version})",
            source_type="CENSUS_DATASET",
            raw_bytes=canonical_json_bytes(normalized),
            raw_text=(
                f"U.S. Census Bureau population denominator panel ({temporal_edtf}): "
                f"{len(normalized)} rows across {len({r['unit_id'] for r in normalized})} geographic units; "
                f"{len(applicable_breaks)} cataloged historical taxonomy/FIPS breaks."
            ),
            holding_institution="U.S. Census Bureau",
            reported_edtf=f"{years[-1]:04d}",
            copyright_status_uri=NO_COPYRIGHT_US_URI,
            metadata={
                "adapter": self.adapter_name,
                "source_origin": source_origin,
                "redistribution_policy": (
                    "DERIVED_ONLY_NO_RAW_EXPORT"
                    if source_origin.strip().lower() == "ipums_nhgis"
                    else "PUBLIC_DOMAIN_UNRESTRICTED"
                ),
                "taxonomy_breaks": applicable_breaks,
            },
        )
        src_lnode = register_lineage_node(
            session,
            node_kind="SOURCE",
            object_id=backing_src.id,
            ark_id=backing_src.ark_id,
            content_sha256=backing_src.content_sha256,
        )

        count_cols = [c for c in ("count", "incident_count") if c in normalized[0]]
        dataset = register_statistical_dataset(
            session,
            cas,
            slug=slug,
            version=version,
            title=title,
            unit_of_analysis=unit_of_analysis,
            universe_definition=universe_definition,
            denominator_methodology=(
                "U.S. Census Bureau resident population counts (`population`) tagged by operative "
                "racial-classification regime (`racial_taxonomy_regime`) and FIPS boundary era "
                "(`fips_boundary_regime`), prohibiting unbridged single-race splicing across the "
                "1997/2000 OMB multiracial boundary."
            ),
            temporal_coverage_edtf=temporal_edtf,
            geographic_scope=geographic_scope,
            source_modality=SourceModality.CENSUS_HARMONIZED_PANEL,
            license_uri=NO_COPYRIGHT_US_URI,
            rows=normalized,
            missingness_regime=MissingnessRegime.MAR,
            known_measurement_breaks=applicable_breaks,
            population_cols=("population",),
            count_cols=count_cols,
            is_synthetic=False,
            source_uri=source_uri,
        )
        ds_lnode = register_lineage_node(
            session,
            node_kind="DATASET",
            object_id=dataset.id,
            ark_id=dataset.ark_id,
            content_sha256=dataset.parquet_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=src_lnode.id,
            downstream_node_id=ds_lnode.id,
            derivation_role="CENSUS_DENOMINATOR_MATERIALIZATION",
        )
        session.flush()
        return dataset
