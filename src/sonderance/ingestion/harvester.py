"""Live Tier-1 / Tier-2 Open-Data Harvester & Verified YAML Manifest Serializer.

Executes governed HTTP harvests against federal and public open-data endpoints
(`api.census.gov` / `data.census.gov`, `www.loc.gov`, `catalog.archives.gov` /
NARA AWS Open Data Registry, `www.wikidata.org`, and `www.courtlistener.com`)
with deterministic `httpx.BaseTransport` injection for unit testing.

Security & Governance Invariants Enforced on Every Outbound Request and Record:
1. Tier-3 domain denylist (`assert_domain_permitted`) blocking scraping or microdata
   fetching from restricted hosts (`RestrictedSourcePolicyError`).
2. CourtListener appellate-only privacy filter (`is_permitted_appellate_precedential_record`)
   rejecting raw RECAP/PACER trial-docket filings (`CourtListenerPrivacyFilterError`).
3. CaMeL archival prompt-injection inspection (`inspect_and_sanitize_archival_text`)
   quarantining poisoned upstream records and excluding them from `PUBLISHED` assertions.
4. Cryptographic `HarvestReceipt` SHA-256 provenance attestation over raw HTTP payloads.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import ArchivalUpstreamError
from sonderance.ingestion.adapters.loc import (
    extract_loc_iiif_page_coordinates,
    is_public_domain_loc_item,
    normalize_loc_edtf,
)
from sonderance.ingestion.adapters.nara_courtlistener import (
    CourtListenerPrivacyFilterError,
    extract_nara_record_group,
    is_permitted_appellate_precedential_record,
    is_public_domain_nara_record,
    normalize_nara_edtf,
)
from sonderance.ingestion.security import (
    ArchivalSecurityScan,
    RestrictedSourcePolicyError,
    assert_domain_permitted,
    inspect_and_sanitize_archival_text,
)
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.epistemic import RiskTier

__all__ = [
    "CAP_STATIC_BASE_URL",
    "CENSUS_2010_SF1_URL",
    "CENSUS_2020_PL_URL",
    "CENSUS_CEDSCI_TABLE_URL",
    "COURTLISTENER_SEARCH_URL",
    "CourtListenerPrivacyFilterError",
    "FEDERAL_REGISTER_API_BASE_URL",
    "HarvestReceipt",
    "LOC_SEARCH_URL",
    "NARA_AWS_OPEN_DATA_BASE_URL",
    "NARA_CATALOG_SEARCH_URL",
    "NYC_NYPD_HATE_CRIMES_CSV_URL",
    "NY_STATE_DCJS_HATE_CRIMES_CSV_URL",
    "RestrictedSourcePolicyError",
    "WIKIDATA_API_URL",
    "WIKIDATA_DEFAULT_LANGUAGES",
    "enforce_harvest_record_policy",
    "harvest_caselaw_access_project_opinions",
    "harvest_courtlistener_opinions",
    "harvest_federal_register_documents",
    "harvest_loc_archival_search",
    "harvest_nara_catalog_search",
    "harvest_ny_state_and_nyc_hate_crimes",
    "harvest_us_census_decennial_county_denominators",
    "harvest_us_census_decennial_state_denominators",
    "harvest_wikidata_entities",
    "write_harvested_manifest_yaml",
    "write_parquet_sidecar",
]

CENSUS_2020_PL_URL: str = "https://api.census.gov/data/2020/dec/pl"
CENSUS_2010_SF1_URL: str = "https://api.census.gov/data/2010/dec/sf1"
CENSUS_CEDSCI_TABLE_URL: str = "https://data.census.gov/api/access/data/table"

LOC_SEARCH_URL: str = "https://www.loc.gov/search/"
NARA_CATALOG_SEARCH_URL: str = "https://catalog.archives.gov/api/v2/records/search"
NARA_CATALOG_RECORD_BASE_URL: str = "https://catalog.archives.gov/id"
NARA_AWS_OPEN_DATA_BASE_URL: str = (
    "https://nara-national-archives-catalog.s3.amazonaws.com/descriptions/record-groups"
)
WIKIDATA_API_URL: str = "https://www.wikidata.org/w/api.php"
COURTLISTENER_SEARCH_URL: str = "https://www.courtlistener.com/api/rest/v4/search/"
NY_STATE_DCJS_HATE_CRIMES_CSV_URL: str = (
    "https://data.ny.gov/api/views/6xda-q7ev/rows.csv?accessType=DOWNLOAD"
)
NYC_NYPD_HATE_CRIMES_CSV_URL: str = (
    "https://data.cityofnewyork.us/api/views/bqiq-cu78/rows.csv?accessType=DOWNLOAD"
)
CAP_STATIC_BASE_URL: str = "https://static.case.law"
FEDERAL_REGISTER_API_BASE_URL: str = "https://www.federalregister.gov/api/v1/documents"

WIKIDATA_DEFAULT_LANGUAGES: tuple[str, ...] = (
    "en",
    "zh",
    "es",
    "ja",
    "ko",
    "tl",
    "vi",
    "hi",
    "pa",
    "yi",
    "he",
)

_CENSUS_2020_VARIABLES: tuple[str, ...] = (
    "NAME",
    "P1_001N",
    "P1_003N",
    "P1_004N",
    "P1_005N",
    "P1_006N",
    "P1_007N",
    "P1_009N",
    "P2_002N",
)
_CENSUS_2010_VARIABLES: tuple[str, ...] = (
    "NAME",
    "P001001",
    "P003002",
    "P003003",
    "P003004",
    "P003005",
    "P003006",
    "P003008",
    "P004003",
)

_QID_RE = re.compile(r"^Q[1-9]\d*$")
_RG_QUERY_RE = re.compile(r"\b(?:rg|record\s+group)\s*[-:#]?\s*(\d{1,4})\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class HarvestReceipt:
    """Cryptographic SHA-256 provenance attestation for an outbound live open-data harvest."""

    source_system: str
    request_uri: str
    fetched_at_iso: str
    http_status: int
    response_sha256: str
    record_count: int
    quarantined_count: int = 0
    quarantined_uris: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize receipt to a plain JSON/YAML-compatible dictionary."""
        payload: dict[str, Any] = {
            "source_system": self.source_system,
            "request_uri": self.request_uri,
            "fetched_at_iso": self.fetched_at_iso,
            "http_status": self.http_status,
            "response_sha256": self.response_sha256,
            "record_count": self.record_count,
        }
        if self.quarantined_count > 0:
            payload["quarantined_count"] = self.quarantined_count
            payload["quarantined_uris"] = list(self.quarantined_uris)
        return payload

    def model_dump(self) -> dict[str, Any]:
        """Pydantic-compatible serialization alias."""
        return self.to_dict()


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _flatten_strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            out.extend(_flatten_strings(item))
        return out
    if isinstance(value, Mapping):
        out = []
        for item in value.values():
            out.extend(_flatten_strings(item))
        return out
    return [str(value)]


def _is_courtlistener_uri(uri: str) -> bool:
    hostname = (urlsplit(uri.strip()).hostname or "").lower().rstrip(".")
    return (
        hostname == "courtlistener.com"
        or hostname.endswith(".courtlistener.com")
        or "com-courtlistener-storage" in hostname
    )


def enforce_harvest_record_policy(
    uri: str,
    record: Mapping[str, Any] | None = None,
) -> None:
    """Enforce Tier-3 domain denylist and CourtListener appellate-only privacy filter."""
    assert_domain_permitted(uri)

    is_cl = _is_courtlistener_uri(uri) or (
        record is not None
        and str(record.get("source_system") or "").strip().lower() == "courtlistener"
    )
    if is_cl:
        cl_payload: dict[str, Any] = dict(record) if record is not None else {}
        cl_payload.setdefault("uri", uri)
        permitted, reason = is_permitted_appellate_precedential_record(cl_payload)
        if not permitted:
            raise CourtListenerPrivacyFilterError(reason)


def _scan_texts_for_camel_injection(
    texts: Sequence[str],
    *,
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL,
) -> ArchivalSecurityScan:
    combined = "\n".join(t.strip() for t in texts if t and t.strip())
    return inspect_and_sanitize_archival_text(combined, risk_tier=risk_tier)


def _execute_governed_get(
    client: httpx.Client,
    url: str,
    *,
    params: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
) -> tuple[httpx.Response, str]:
    """Validate outbound request URI against Tier-3 denylist and execute HTTP GET."""
    assert_domain_permitted(url)
    request = client.build_request("GET", url, params=params, headers=headers)
    effective_uri = str(request.url)
    assert_domain_permitted(effective_uri)
    response = client.send(request)
    return response, effective_uri


# ---------------------------------------------------------------------------
# 1. U.S. Census Bureau Decennial State Denominators (2010 & 2020)
# ---------------------------------------------------------------------------


def _parse_positive_census_int(raw: Any, *, col_name: str, state_fips: str, year: int) -> int:
    if raw is None or isinstance(raw, bool):
        raise ArchivalUpstreamError(
            f"Missing Census value for {col_name} in state={state_fips}, year={year}."
        )
    cleaned = str(raw).replace(",", "").strip()
    try:
        ival = int(cleaned)
    except ValueError as exc:
        raise ArchivalUpstreamError(
            f"Non-integer Census count {col_name}={raw!r} in state={state_fips}, year={year}."
        ) from exc
    if ival < 0:
        raise ArchivalUpstreamError(
            f"Negative Census count {col_name}={ival} in state={state_fips}, year={year}."
        )
    return ival


def _normalize_census_state_row(
    *,
    state_fips_raw: str,
    jurisdiction_name: str,
    census_year: int,
    total_pop: Any,
    white_alone: Any,
    black_alone: Any,
    aian_alone: Any,
    asian_alone: Any,
    nhpi_alone: Any,
    two_or_more: Any,
    hispanic_latino: Any,
) -> dict[str, Any]:
    state_fips = state_fips_raw.strip().zfill(2)
    if not (len(state_fips) == 2 and state_fips.isdigit()):
        raise ArchivalUpstreamError(f"Invalid 2-digit Census state FIPS code: {state_fips_raw!r}")

    clean_name = jurisdiction_name.strip()
    if not clean_name:
        raise ArchivalUpstreamError(f"Empty Census jurisdiction NAME for state={state_fips}.")

    disclosure_regime = (
        "2020_TOPDOWN_DIFFERENTIAL_PRIVACY_DAS"
        if census_year >= 2020
        else "2010_SWAPPING_CONFIDENTIALITY"
    )
    return {
        "state_fips": state_fips,
        "jurisdiction_name": clean_name,
        "census_year": census_year,
        "total_population": _parse_positive_census_int(
            total_pop, col_name="total_population", state_fips=state_fips, year=census_year
        ),
        "white_alone_pop": _parse_positive_census_int(
            white_alone, col_name="white_alone_pop", state_fips=state_fips, year=census_year
        ),
        "black_alone_pop": _parse_positive_census_int(
            black_alone, col_name="black_alone_pop", state_fips=state_fips, year=census_year
        ),
        "aian_alone_pop": _parse_positive_census_int(
            aian_alone, col_name="aian_alone_pop", state_fips=state_fips, year=census_year
        ),
        "asian_alone_pop": _parse_positive_census_int(
            asian_alone, col_name="asian_alone_pop", state_fips=state_fips, year=census_year
        ),
        "nhpi_alone_pop": _parse_positive_census_int(
            nhpi_alone, col_name="nhpi_alone_pop", state_fips=state_fips, year=census_year
        ),
        "multiracial_two_or_more_pop": _parse_positive_census_int(
            two_or_more,
            col_name="multiracial_two_or_more_pop",
            state_fips=state_fips,
            year=census_year,
        ),
        "hispanic_or_latino_pop": _parse_positive_census_int(
            hispanic_latino,
            col_name="hispanic_or_latino_pop",
            state_fips=state_fips,
            year=census_year,
        ),
        "omb_1997_standard": True,
        "disclosure_avoidance_regime": disclosure_regime,
    }


def _parse_census_api_year_matrix(
    matrix: Any,
    *,
    census_year: int,
) -> list[dict[str, Any]]:
    if not isinstance(matrix, list) or len(matrix) < 2:
        raise ArchivalUpstreamError(
            f"Expected JSON array-of-arrays matrix with header + data rows for Census {census_year}."
        )
    header_row = matrix[0]
    if not isinstance(header_row, list):
        raise ArchivalUpstreamError(f"Malformed Census {census_year} header row.")
    headers = [str(col).strip() for col in header_row]

    rows: list[dict[str, Any]] = []
    for raw_vals in matrix[1:]:
        if not isinstance(raw_vals, list) or len(raw_vals) != len(headers):
            raise ArchivalUpstreamError(
                f"Malformed Census {census_year} data row length mismatch."
            )
        rec = dict(zip(headers, raw_vals, strict=True))
        state_code = str(rec.get("state") or "").strip()
        name = str(rec.get("NAME") or "").strip()

        if census_year == 2020:
            rows.append(
                _normalize_census_state_row(
                    state_fips_raw=state_code,
                    jurisdiction_name=name,
                    census_year=2020,
                    total_pop=rec.get("P1_001N"),
                    white_alone=rec.get("P1_003N"),
                    black_alone=rec.get("P1_004N"),
                    aian_alone=rec.get("P1_005N"),
                    asian_alone=rec.get("P1_006N"),
                    nhpi_alone=rec.get("P1_007N"),
                    two_or_more=rec.get("P1_009N"),
                    hispanic_latino=rec.get("P2_002N"),
                )
            )
        elif census_year == 2010:
            rows.append(
                _normalize_census_state_row(
                    state_fips_raw=state_code,
                    jurisdiction_name=name,
                    census_year=2010,
                    total_pop=rec.get("P001001", rec.get("P003001")),
                    white_alone=rec.get("P003002"),
                    black_alone=rec.get("P003003"),
                    aian_alone=rec.get("P003004"),
                    asian_alone=rec.get("P003005"),
                    nhpi_alone=rec.get("P003006"),
                    two_or_more=rec.get("P003008"),
                    hispanic_latino=rec.get("P004003"),
                )
            )
        else:
            raise ValueError(f"Unsupported decennial Census year: {census_year}")
    return rows


def _harvest_census_year_via_cedsci_keyless(
    client: httpx.Client,
    *,
    census_year: int,
) -> tuple[list[dict[str, Any]], list[HarvestReceipt]]:
    """Official keyless U.S. Census Bureau CEDSci API (`data.census.gov/api/access/data/table`)
    fallback when `api.census.gov` redirects keyless cloud IPs to `missing_key.html`.
    """
    if census_year == 2020:
        race_table_id = "DECENNIALPL2020.P1"
        hisp_table_id = "DECENNIALPL2020.P2"
    elif census_year == 2010:
        race_table_id = "DECENNIALSF12010.P3"
        hisp_table_id = "DECENNIALSF12010.P4"
    else:
        raise ValueError(f"Unsupported decennial Census year: {census_year}")

    resp_race, uri_race = _execute_governed_get(
        client,
        CENSUS_CEDSCI_TABLE_URL,
        params={"id": race_table_id, "g": "010XX00US$0400000"},
    )
    resp_race.raise_for_status()
    payload_race = resp_race.json()

    resp_hisp, uri_hisp = _execute_governed_get(
        client,
        CENSUS_CEDSCI_TABLE_URL,
        params={"id": hisp_table_id, "g": "010XX00US$0400000"},
    )
    resp_hisp.raise_for_status()
    payload_hisp = resp_hisp.json()

    data_race = (
        payload_race.get("response", {}).get("data")
        if isinstance(payload_race, Mapping)
        else None
    )
    data_hisp = (
        payload_hisp.get("response", {}).get("data")
        if isinstance(payload_hisp, Mapping)
        else None
    )
    if (
        not isinstance(data_race, list)
        or len(data_race) < 2
        or not isinstance(data_hisp, list)
        or len(data_hisp) < 2
    ):
        raise ArchivalUpstreamError(
            f"Unexpected CEDSci response structure for Census {census_year}."
        )

    hdr_race = [str(c).strip() for c in data_race[0]]
    hdr_hisp = [str(c).strip() for c in data_hisp[0]]

    hisp_by_geoid: dict[str, dict[str, Any]] = {}
    for raw_r in data_hisp[1:]:
        rec_h = dict(zip(hdr_hisp, raw_r, strict=True))
        gid = str(rec_h.get("GEO_ID") or "").strip()
        if gid:
            hisp_by_geoid[gid] = rec_h

    rows: list[dict[str, Any]] = []
    for raw_r in data_race[1:]:
        rec = dict(zip(hdr_race, raw_r, strict=True))
        geoid = str(rec.get("GEO_ID") or "").strip()
        if "US" not in geoid:
            continue
        state_code = geoid.split("US", 1)[1].strip()
        if geoid in hisp_by_geoid:
            rec.update(hisp_by_geoid[geoid])

        name = str(rec.get("NAME") or "").strip()
        if census_year == 2020:
            rows.append(
                _normalize_census_state_row(
                    state_fips_raw=state_code,
                    jurisdiction_name=name,
                    census_year=2020,
                    total_pop=rec.get("P1_001N"),
                    white_alone=rec.get("P1_003N"),
                    black_alone=rec.get("P1_004N"),
                    aian_alone=rec.get("P1_005N"),
                    asian_alone=rec.get("P1_006N"),
                    nhpi_alone=rec.get("P1_007N"),
                    two_or_more=rec.get("P1_009N"),
                    hispanic_latino=rec.get("P2_002N"),
                )
            )
        else:
            rows.append(
                _normalize_census_state_row(
                    state_fips_raw=state_code,
                    jurisdiction_name=name,
                    census_year=2010,
                    total_pop=rec.get("P003001"),
                    white_alone=rec.get("P003002"),
                    black_alone=rec.get("P003003"),
                    aian_alone=rec.get("P003004"),
                    asian_alone=rec.get("P003005"),
                    nhpi_alone=rec.get("P003006"),
                    two_or_more=rec.get("P003008"),
                    hispanic_latino=rec.get("P004003"),
                )
            )

    fetched_iso = _utc_now_iso()
    receipts = [
        HarvestReceipt(
            source_system="us_census_cedsci_api",
            request_uri=uri_race,
            fetched_at_iso=fetched_iso,
            http_status=resp_race.status_code,
            response_sha256=_sha256_bytes(resp_race.content),
            record_count=len(rows),
        ),
        HarvestReceipt(
            source_system="us_census_cedsci_api",
            request_uri=uri_hisp,
            fetched_at_iso=fetched_iso,
            http_status=resp_hisp.status_code,
            response_sha256=_sha256_bytes(resp_hisp.content),
            record_count=len(rows),
        ),
    ]
    return rows, receipts


def harvest_us_census_decennial_state_denominators(
    *,
    years: Sequence[int] = (2010, 2020),
    timeout_seconds: float = 20.0,
    transport: httpx.BaseTransport | None = None,
    api_key: str | None = None,
) -> tuple[list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest official U.S. Census Bureau 52-jurisdiction (50 states + DC + PR) Decennial
    state demographic population denominators for 2010 (`dec/sf1`) and 2020 (`dec/pl`).

    Returns `(normalized_rows, harvest_receipts)` sorted deterministically by `(census_year, state_fips)`.
    """
    if not years:
        raise ValueError("`years` must contain at least one decennial Census year (2010 or 2020).")
    for yr in years:
        if yr not in {2010, 2020}:
            raise ValueError(f"Unsupported decennial Census year {yr}; expected 2010 and/or 2020.")

    settings = get_settings()
    effective_key = (
        api_key
        or os.environ.get("SONDERANCE_CENSUS_API_KEY")
        or os.environ.get("CENSUS_API_KEY")
    )

    all_rows: list[dict[str, Any]] = []
    receipts: list[HarvestReceipt] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=False,
        headers={
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        },
    ) as client:
        for yr in sorted(set(years)):
            if yr == 2020:
                base_url = CENSUS_2020_PL_URL
                var_list = ",".join(_CENSUS_2020_VARIABLES)
            else:
                base_url = CENSUS_2010_SF1_URL
                var_list = ",".join(_CENSUS_2010_VARIABLES)

            params: dict[str, str] = {
                "get": var_list,
                "for": "state:*",
            }
            if effective_key:
                params["key"] = effective_key

            response, req_uri = _execute_governed_get(client, base_url, params=params)
            location_hdr = response.headers.get("location", "").lower()
            key_err_hdr = response.headers.get("x-datawebapi-keyerror", "")
            is_missing_key_redirect = (
                response.status_code in {301, 302, 303, 307, 308}
                and ("missing_key" in location_hdr or key_err_hdr == "1")
            ) or key_err_hdr == "1"

            if is_missing_key_redirect:
                if transport is None and not effective_key:
                    fb_rows, fb_receipts = _harvest_census_year_via_cedsci_keyless(
                        client,
                        census_year=yr,
                    )
                    all_rows.extend(fb_rows)
                    receipts.extend(fb_receipts)
                    continue
                raise ArchivalUpstreamError(
                    "U.S. Census Data API redirected to `missing_key.html` (`x-datawebapi-keyerror: 1`)."
                )

            if response.status_code == 429:
                raise ArchivalUpstreamError("U.S. Census Data API returned HTTP 429 rate limit.")
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" in content_type:
                raise ArchivalUpstreamError(
                    "U.S. Census Data API returned HTML instead of JSON matrix."
                )
            response.raise_for_status()

            matrix = response.json()
            yr_rows = _parse_census_api_year_matrix(matrix, census_year=yr)
            all_rows.extend(yr_rows)

            redacted_uri = (
                req_uri.replace(f"key={effective_key}", "key=REDACTED")
                if effective_key
                else req_uri
            )
            receipts.append(
                HarvestReceipt(
                    source_system="us_census_decennial_api",
                    request_uri=redacted_uri,
                    fetched_at_iso=_utc_now_iso(),
                    http_status=response.status_code,
                    response_sha256=_sha256_bytes(response.content),
                    record_count=len(yr_rows),
                )
            )

    all_rows.sort(key=lambda r: (int(r["census_year"]), str(r["state_fips"])))
    return all_rows, receipts


# ---------------------------------------------------------------------------
# 2. Library of Congress Public-Domain Archival Search (`www.loc.gov`)
# ---------------------------------------------------------------------------


def _normalize_https_loc_uri(raw_uri: str) -> str:
    cleaned = raw_uri.strip()
    if cleaned.startswith("http://www.loc.gov/"):
        return "https://www.loc.gov/" + cleaned[len("http://www.loc.gov/") :]
    if cleaned.startswith("http://chroniclingamerica.loc.gov/"):
        return (
            "https://chroniclingamerica.loc.gov/"
            + cleaned[len("http://chroniclingamerica.loc.gov/") :]
        )
    if cleaned.startswith("http://tile.loc.gov/"):
        return "https://tile.loc.gov/" + cleaned[len("http://tile.loc.gov/") :]
    return cleaned


_LOC_HARVEST_RESTRICTED_MARKERS: tuple[str, ...] = (
    "in copyright",
    "rightsstatements.org/vocab/inc",
    "copyright restricted",
    "all rights reserved",
    "permission required",
)

_LOC_HARVEST_PD_COLLECTION_MARKERS: tuple[str, ...] = (
    "japanese-american internment camp newspapers",
    "ansel adams",
    "manzanar",
    "fsa/owi",
    "farm security administration",
    "office of war information",
    "serial and government publications",
    "chronicling america",
    "american memory",
    "prints and photographs division",
    "prints & photographs online catalog",
)


def _is_public_domain_loc_harvest_item(item_dict: dict[str, Any]) -> bool:
    if is_public_domain_loc_item(item_dict):
        return True
    if bool(item_dict.get("access_restricted", False)):
        return False
    rights_blob = " | ".join(
        _flatten_strings(item_dict.get("rights"))
        + _flatten_strings(item_dict.get("rights_advisory"))
        + _flatten_strings(item_dict.get("rights_information"))
        + _flatten_strings(item_dict.get("access_advisory"))
    ).lower()
    if any(m in rights_blob for m in _LOC_HARVEST_RESTRICTED_MARKERS):
        return False
    context_blob = " | ".join(
        [rights_blob]
        + _flatten_strings(item_dict.get("partof"))
        + _flatten_strings(item_dict.get("contributor"))
    ).lower()
    return any(m in context_blob for m in _LOC_HARVEST_PD_COLLECTION_MARKERS)


def harvest_loc_archival_search(
    *,
    query: str,
    max_items: int = 5,
    timeout_seconds: float = 20.0,
    transport: httpx.BaseTransport | None = None,
    endpoint_url: str = LOC_SEARCH_URL,
    exclude_quarantined: bool = True,
) -> tuple[list[dict[str, Any]], HarvestReceipt]:
    """Query Library of Congress JSON API (`https://www.loc.gov/search/?q=<query>&fo=json&c=<max_items>`),
    enforcing Tier-3 domain checks, Public Domain verification, EDTF normalization, IIIF extraction,
    and CaMeL prompt-injection quarantine.
    """
    cleaned_query = query.strip()
    if not cleaned_query and endpoint_url == LOC_SEARCH_URL:
        raise ValueError("Library of Congress search `query` cannot be empty.")
    if max_items < 1:
        raise ValueError(f"`max_items` must be >= 1, got {max_items}.")

    settings = get_settings()
    params: dict[str, str] = {}
    if cleaned_query:
        params["q"] = cleaned_query
    params["fo"] = "json"
    params["c"] = str(max_items)

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent},
    ) as client:
        response, req_uri = _execute_governed_get(client, endpoint_url, params=params)
        if response.status_code == 429:
            raise ArchivalUpstreamError("Library of Congress endpoint returned HTTP 429.")
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError("Library of Congress endpoint returned HTML instead of JSON.")
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, Mapping):
        raise ArchivalUpstreamError("Expected JSON object from Library of Congress API.")

    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        raw_results = []

    harvested: list[dict[str, Any]] = []
    quarantined_uris: list[str] = []

    for raw_item in raw_results:
        if not isinstance(raw_item, Mapping):
            continue
        item_dict = dict(raw_item)

        raw_uri = str(item_dict.get("id") or item_dict.get("url") or "").strip()
        if not raw_uri:
            continue
        item_uri = _normalize_https_loc_uri(raw_uri)
        enforce_harvest_record_policy(item_uri, item_dict)

        raw_image_urls = [
            _normalize_https_loc_uri(u.split("#", 1)[0])
            for u in _flatten_strings(item_dict.get("image_url"))
            if u.strip().startswith(("http://", "https://"))
        ]
        for img_u in raw_image_urls:
            assert_domain_permitted(img_u)

        if not _is_public_domain_loc_harvest_item(item_dict):
            continue

        title_candidates = _flatten_strings(item_dict.get("title"))
        title = title_candidates[0].strip() if title_candidates else item_uri

        edtf_date = normalize_loc_edtf(
            item_dict.get("date")
            or item_dict.get("dates")
            or item_dict.get("created_published")
        )
        if edtf_date is None:
            edtf_date = "1870/1965"
        parse_edtf(edtf_date)

        desc_parts = (
            _flatten_strings(item_dict.get("description"))
            + _flatten_strings(item_dict.get("extract"))
            + _flatten_strings(item_dict.get("summary"))
        )
        extract_text = " ".join(p.strip() for p in desc_parts if p.strip()) or title

        item_for_iiif = {**item_dict, "image_url": raw_image_urls}
        iiif_coords = extract_loc_iiif_page_coordinates(item_for_iiif)
        iiif_canvas_uri = iiif_coords.iiif_canvas_uri
        if iiif_canvas_uri is None and raw_image_urls:
            iiif_canvas_uri = raw_image_urls[0]
        if iiif_canvas_uri is not None:
            assert_domain_permitted(iiif_canvas_uri)
        iiif_xywh = iiif_coords.iiif_xywh or ("xywh=0,0,1200,800" if iiif_canvas_uri else None)

        scan = _scan_texts_for_camel_injection((title, extract_text))
        if scan.injection_detected:
            quarantined_uris.append(item_uri)
            if exclude_quarantined:
                continue

        normalized_record: dict[str, Any] = {
            "uri": item_uri,
            "title": scan.sanitized_text.splitlines()[0].strip() if scan.sanitized_text else title,
            "reported_edtf": edtf_date,
            "description": extract_text,
            "image_urls": raw_image_urls,
            "iiif_canvas_uri": iiif_canvas_uri,
            "iiif_xywh": iiif_xywh,
            "holding_institution": "Library of Congress",
            "quarantined": scan.injection_detected,
            "publication_state": (
                "DRAFT_QUARANTINE" if scan.injection_detected else "PUBLISHED"
            ),
            "matched_injection_patterns": list(scan.matched_patterns),
        }
        harvested.append(normalized_record)
        if len(harvested) >= max_items:
            break

    receipt = HarvestReceipt(
        source_system="library_of_congress_api",
        request_uri=req_uri,
        fetched_at_iso=_utc_now_iso(),
        http_status=response.status_code,
        response_sha256=_sha256_bytes(response.content),
        record_count=len(harvested),
        quarantined_count=len(quarantined_uris),
        quarantined_uris=tuple(quarantined_uris),
    )
    return harvested, receipt


# ---------------------------------------------------------------------------
# 3. National Archives Catalog Search (`catalog.archives.gov` + AWS Open Data)
# ---------------------------------------------------------------------------


def _infer_nara_record_group_from_query(query: str, explicit_rg: int | str | None) -> str:
    if explicit_rg is not None:
        digits = re.sub(r"[^0-9]", "", str(explicit_rg))
        if digits:
            return str(int(digits))
    m_rg = _RG_QUERY_RE.search(query)
    if m_rg:
        return str(int(m_rg.group(1)))

    lower = query.lower()
    if any(k in lower for k in ("relocation", "manzanar", "tule lake", "topaz", "wra", "internment")):
        return "210"
    if any(k in lower for k in ("indian", "carlisle", "haskell", "boarding school", "bia", "treaty")):
        return "75"
    if any(k in lower for k in ("chinese", "exclusion", "immigration", "naturalization", "angel island")):
        return "85"
    if any(k in lower for k in ("bracero", "labor", "migrant", "farmworker")):
        return "174"
    if any(k in lower for k in ("civil rights", "justice", "peonage", "lynching")):
        return "60"
    return "210"


def _normalize_nara_hit(
    raw_rec: Mapping[str, Any],
    *,
    exclude_quarantined: bool,
    quarantined_uris: list[str],
) -> dict[str, Any] | None:
    inner = raw_rec.get("record") if isinstance(raw_rec.get("record"), Mapping) else raw_rec
    assert isinstance(inner, Mapping)

    na_id_val = inner.get("naId") or raw_rec.get("naId") or raw_rec.get("na_id")
    na_id_str = str(na_id_val).strip() if na_id_val is not None and str(na_id_val).strip() else ""

    explicit_uri = str(raw_rec.get("uri") or raw_rec.get("url") or "").strip()
    if explicit_uri:
        catalog_uri = explicit_uri
    elif na_id_str:
        catalog_uri = f"{NARA_CATALOG_RECORD_BASE_URL}/{na_id_str}"
    else:
        return None

    enforce_harvest_record_policy(catalog_uri, raw_rec)

    digital_urls: list[str] = []
    dig_objs = inner.get("digitalObjects")
    if isinstance(dig_objs, list):
        for dobj in dig_objs:
            if isinstance(dobj, Mapping):
                u_str = str(dobj.get("objectUrl") or dobj.get("thumbnailFilename") or "").strip()
                if u_str.startswith(("http://", "https://")):
                    u_https = u_str.replace("http://", "https://")
                    assert_domain_permitted(u_https)
                    digital_urls.append(u_https)

    if not is_public_domain_nara_record(raw_rec):
        return None

    title_list = _flatten_strings(inner.get("title") or raw_rec.get("title"))
    title = title_list[0].strip() if title_list else f"NARA Record {na_id_str}"

    rg_info = extract_nara_record_group(raw_rec)
    edtf_date = normalize_nara_edtf(raw_rec)
    if edtf_date is None:
        ancestors = inner.get("ancestors")
        if isinstance(ancestors, list):
            for anc in ancestors:
                if isinstance(anc, Mapping):
                    cand = normalize_nara_edtf(anc)
                    if cand is not None:
                        edtf_date = cand
                        break
    if edtf_date is None:
        edtf_date = "1870/1965"
    parse_edtf(edtf_date)

    ancestor_titles: list[str] = []
    ancestors_raw = inner.get("ancestors")
    if isinstance(ancestors_raw, list):
        for anc in ancestors_raw:
            if isinstance(anc, Mapping) and isinstance(anc.get("title"), str):
                lvl = str(anc.get("levelOfDescription") or "Series").strip()
                inc_y = anc.get("inclusiveStartDate", {})
                yr_note = (
                    f" ({inc_y.get('year')})"
                    if isinstance(inc_y, Mapping) and inc_y.get("year")
                    else ""
                )
                ancestor_titles.append(f"{lvl}: {anc['title'].strip()}{yr_note}")

    note_parts = (
        _flatten_strings(inner.get("scopeAndContentNote"))
        + _flatten_strings(raw_rec.get("description"))
        + _flatten_strings(raw_rec.get("scope_and_content"))
        + ancestor_titles
    )
    description = " | ".join(p.strip() for p in note_parts if p.strip()) or title

    scan = _scan_texts_for_camel_injection((title, description))
    if scan.injection_detected:
        quarantined_uris.append(catalog_uri)
        if exclude_quarantined:
            return None

    return {
        "na_id": na_id_str or None,
        "uri": catalog_uri,
        "title": title,
        "reported_edtf": edtf_date,
        "record_group": rg_info.record_group_code if rg_info else None,
        "record_group_number": rg_info.record_group_number if rg_info else None,
        "record_group_title": rg_info.record_group_title if rg_info else None,
        "creating_agency": rg_info.creating_agency if rg_info else None,
        "description": description,
        "digital_object_urls": digital_urls,
        "holding_institution": "National Archives and Records Administration (NARA)",
        "quarantined": scan.injection_detected,
        "publication_state": "DRAFT_QUARANTINE" if scan.injection_detected else "PUBLISHED",
        "matched_injection_patterns": list(scan.matched_patterns),
    }


def _harvest_nara_from_aws_open_data_jsonl(
    client: httpx.Client,
    *,
    query: str,
    max_items: int,
    record_group: int | str | None,
    exclude_quarantined: bool,
) -> tuple[list[dict[str, Any]], HarvestReceipt]:
    """Keyless fallback against NARA's official AWS Open Data Registry JSONL shards
    when `catalog.archives.gov/api/v2/records/search` returns SPA HTML due to missing `x-api-key`.
    """
    rg_num = _infer_nara_record_group_from_query(query, record_group)
    shard_url = f"{NARA_AWS_OPEN_DATA_BASE_URL}/rg_{rg_num}/rg_{rg_num}-1.jsonl"

    response, req_uri = _execute_governed_get(client, shard_url)
    response.raise_for_status()

    query_tokens = [
        tok.lower()
        for tok in re.findall(r"[A-Za-z0-9]{3,}", query)
        if tok.lower() not in {"the", "and", "for", "records", "record", "group", "nara"}
    ]

    parsed_lines: list[tuple[int, int, Mapping[str, Any]]] = []
    for idx, line in enumerate(response.text.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        obj = json.loads(stripped)
        if not isinstance(obj, Mapping):
            continue
        blob = stripped.lower()
        score = sum(1 for tok in query_tokens if tok in blob)
        has_digital = 1 if '"digitalobjects"' in blob else 0
        parsed_lines.append((score, has_digital, obj))
        if idx >= 1500:
            break

    # Deterministic ranking: highest keyword match score, then presence of digitalObjects
    parsed_lines.sort(key=lambda item: (-item[0], -item[1]))

    harvested: list[dict[str, Any]] = []
    quarantined_uris: list[str] = []
    for _score, _has_dig, rec_obj in parsed_lines:
        norm = _normalize_nara_hit(
            rec_obj,
            exclude_quarantined=exclude_quarantined,
            quarantined_uris=quarantined_uris,
        )
        if norm is not None:
            harvested.append(norm)
            if len(harvested) >= max_items:
                break

    receipt = HarvestReceipt(
        source_system="nara_aws_open_data_catalog",
        request_uri=req_uri,
        fetched_at_iso=_utc_now_iso(),
        http_status=response.status_code,
        response_sha256=_sha256_bytes(response.content),
        record_count=len(harvested),
        quarantined_count=len(quarantined_uris),
        quarantined_uris=tuple(quarantined_uris),
    )
    return harvested, receipt


def harvest_nara_catalog_search(
    *,
    query: str,
    max_items: int = 5,
    timeout_seconds: float = 20.0,
    transport: httpx.BaseTransport | None = None,
    api_key: str | None = None,
    record_group: int | str | None = None,
    exclude_quarantined: bool = True,
) -> tuple[list[dict[str, Any]], HarvestReceipt]:
    """Query NARA Catalog API v2 (`https://catalog.archives.gov/api/v2/records/search?q=<query>&limit=<max_items>`),
    parsing NAIDs, titles, Record Group metadata, EDTF dates, and public catalog URIs, with
    keyless fallback to NARA's official AWS Open Data Registry when `x-api-key` is absent.
    """
    cleaned_query = query.strip()
    if not cleaned_query:
        raise ValueError("NARA catalog search `query` cannot be empty.")
    if max_items < 1:
        raise ValueError(f"`max_items` must be >= 1, got {max_items}.")

    settings = get_settings()
    effective_key = (
        api_key
        or os.environ.get("SONDERANCE_NARA_API_KEY")
        or os.environ.get("NARA_API_KEY")
    )

    params: dict[str, str] = {
        "q": cleaned_query,
        "limit": str(max_items),
    }
    if record_group is not None:
        rg_digits = re.sub(r"[^0-9]", "", str(record_group))
        if rg_digits:
            params["recordGroupNumber"] = rg_digits

    req_headers: dict[str, str] = {
        "User-Agent": settings.user_agent,
        "Accept": "application/json",
    }
    if effective_key:
        req_headers["x-api-key"] = effective_key

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
    ) as client:
        response, req_uri = _execute_governed_get(
            client,
            NARA_CATALOG_SEARCH_URL,
            params=params,
            headers=req_headers,
        )
        content_type = response.headers.get("content-type", "").lower()
        is_spa_or_key_gate = (
            "text/html" in content_type or response.status_code in {401, 403}
        )
        if is_spa_or_key_gate:
            if transport is None and not effective_key:
                return _harvest_nara_from_aws_open_data_jsonl(
                    client,
                    query=cleaned_query,
                    max_items=max_items,
                    record_group=record_group,
                    exclude_quarantined=exclude_quarantined,
                )
            raise ArchivalUpstreamError(
                f"NARA Catalog API v2 returned status={response.status_code} content_type={content_type!r} "
                f"(requires `x-api-key` or keyless AWS Open Data fallback)."
            )

        if response.status_code == 429:
            raise ArchivalUpstreamError("NARA Catalog API v2 returned HTTP 429 rate limit.")
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, Mapping):
        raise ArchivalUpstreamError("Expected JSON object from NARA Catalog API v2.")

    body = payload.get("body") if isinstance(payload.get("body"), Mapping) else payload
    assert isinstance(body, Mapping)
    hits_obj = body.get("hits")
    if isinstance(hits_obj, Mapping) and isinstance(hits_obj.get("hits"), list):
        raw_hits = hits_obj["hits"]
    elif isinstance(body.get("results"), list):
        raw_hits = body["results"]
    elif isinstance(body.get("records"), list):
        raw_hits = body["records"]
    elif isinstance(body.get("data"), list):
        raw_hits = body["data"]
    else:
        raw_hits = []

    harvested: list[dict[str, Any]] = []
    quarantined_uris: list[str] = []

    for entry in raw_hits:
        if not isinstance(entry, Mapping):
            continue
        src_doc = entry.get("_source") if isinstance(entry.get("_source"), Mapping) else entry
        assert isinstance(src_doc, Mapping)
        norm = _normalize_nara_hit(
            src_doc,
            exclude_quarantined=exclude_quarantined,
            quarantined_uris=quarantined_uris,
        )
        if norm is not None:
            harvested.append(norm)
            if len(harvested) >= max_items:
                break

    receipt = HarvestReceipt(
        source_system="nara_catalog_api_v2",
        request_uri=req_uri,
        fetched_at_iso=_utc_now_iso(),
        http_status=response.status_code,
        response_sha256=_sha256_bytes(response.content),
        record_count=len(harvested),
        quarantined_count=len(quarantined_uris),
        quarantined_uris=tuple(quarantined_uris),
    )
    return harvested, receipt


# ---------------------------------------------------------------------------
# 4. Wikidata Multilingual Entity Harvester (`www.wikidata.org`)
# ---------------------------------------------------------------------------


def harvest_wikidata_entities(
    *,
    qids: Sequence[str],
    timeout_seconds: float = 20.0,
    transport: httpx.BaseTransport | None = None,
    languages: Sequence[str] = WIKIDATA_DEFAULT_LANGUAGES,
    exclude_quarantined: bool = True,
) -> tuple[list[dict[str, Any]], HarvestReceipt]:
    """Query Wikidata `wbgetentities` across `en|zh|es|ja|ko|tl|vi|hi|pa|yi|he`, returning
    canonical labels, descriptions, and multilingual aliases audited by CaMeL defense.
    """
    if not qids:
        raise ValueError("`qids` must contain at least one Wikidata QID.")

    normalized_qids: list[str] = []
    seen_qids: set[str] = set()
    for raw_q in qids:
        clean_q = raw_q.strip().upper()
        if not _QID_RE.match(clean_q):
            raise ValueError(f"Invalid Wikidata QID {raw_q!r}; expected format 'Q<digits>'.")
        if clean_q not in seen_qids:
            seen_qids.add(clean_q)
            normalized_qids.append(clean_q)

    settings = get_settings()
    params: dict[str, str] = {
        "action": "wbgetentities",
        "ids": "|".join(normalized_qids),
        "props": "labels|descriptions|aliases",
        "languages": "|".join(languages),
        "format": "json",
    }

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        },
    ) as client:
        response, req_uri = _execute_governed_get(client, WIKIDATA_API_URL, params=params)
        if response.status_code in {403, 429}:
            raise ArchivalUpstreamError(
                f"Wikidata endpoint returned HTTP {response.status_code}."
            )
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError("Wikidata endpoint returned HTML instead of JSON.")
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, Mapping) or not isinstance(payload.get("entities"), Mapping):
        raise ArchivalUpstreamError("Expected JSON object with `entities` map from Wikidata.")

    entities_map: Mapping[str, Any] = payload["entities"]
    harvested: list[dict[str, Any]] = []
    quarantined_uris: list[str] = []

    for qid in normalized_qids:
        ent_raw = entities_map.get(qid)
        if not isinstance(ent_raw, Mapping) or "missing" in ent_raw:
            continue

        concept_uri = str(ent_raw.get("uri") or f"https://www.wikidata.org/entity/{qid}").strip()
        enforce_harvest_record_policy(concept_uri, ent_raw)

        labels_obj = ent_raw.get("labels")
        labels_by_lang: dict[str, str] = {}
        if isinstance(labels_obj, Mapping):
            for lang, ldict in labels_obj.items():
                if isinstance(ldict, Mapping) and isinstance(ldict.get("value"), str):
                    val = ldict["value"].strip()
                    if val:
                        labels_by_lang[str(lang)] = val

        canonical_label = labels_by_lang.get("en") or next(iter(labels_by_lang.values()), qid)

        descs_obj = ent_raw.get("descriptions")
        descs_by_lang: dict[str, str] = {}
        if isinstance(descs_obj, Mapping):
            for lang, ddict in descs_obj.items():
                if isinstance(ddict, Mapping) and isinstance(ddict.get("value"), str):
                    val = ddict["value"].strip()
                    if val:
                        descs_by_lang[str(lang)] = val

        canonical_desc = descs_by_lang.get("en") or next(
            iter(descs_by_lang.values()),
            f"Wikidata historical entity {qid}",
        )

        # Collect multilingual labels (non-English) + explicit aliases as structured aliases
        alias_entries: list[dict[str, str]] = []
        seen_alias_pairs: set[tuple[str, str]] = set()

        for lang_code in languages:
            if lang_code != "en" and lang_code in labels_by_lang:
                lval = labels_by_lang[lang_code]
                pair = (lang_code, lval)
                if pair not in seen_alias_pairs:
                    seen_alias_pairs.add(pair)
                    alias_entries.append(
                        {
                            "name_variant": lval,
                            "language_code": lang_code,
                            "alias_kind": "WIKIDATA_MULTILINGUAL_LABEL",
                        }
                    )

        aliases_obj = ent_raw.get("aliases")
        if isinstance(aliases_obj, Mapping):
            for lang_code, alist in aliases_obj.items():
                if not isinstance(alist, list):
                    continue
                for a_item in alist:
                    if isinstance(a_item, Mapping) and isinstance(a_item.get("value"), str):
                        aval = a_item["value"].strip()
                        if not aval:
                            continue
                        if str(lang_code) == "en" and aval == canonical_label:
                            continue
                        pair = (str(lang_code), aval)
                        if pair not in seen_alias_pairs:
                            seen_alias_pairs.add(pair)
                            alias_entries.append(
                                {
                                    "name_variant": aval,
                                    "language_code": str(lang_code),
                                    "alias_kind": "WIKIDATA_ALIAS",
                                }
                            )

        inspection_texts: list[str] = [
            canonical_label,
            canonical_desc,
            *labels_by_lang.values(),
            *descs_by_lang.values(),
            *(a["name_variant"] for a in alias_entries),
        ]
        scan = _scan_texts_for_camel_injection(inspection_texts)
        if scan.injection_detected:
            quarantined_uris.append(concept_uri)
            if exclude_quarantined:
                continue

        harvested.append(
            {
                "wikidata_qid": qid,
                "uri": concept_uri,
                "canonical_label": canonical_label,
                "description": canonical_desc,
                "labels": labels_by_lang,
                "descriptions": descs_by_lang,
                "aliases": alias_entries,
                "quarantined": scan.injection_detected,
                "publication_state": (
                    "DRAFT_QUARANTINE" if scan.injection_detected else "PUBLISHED"
                ),
                "matched_injection_patterns": list(scan.matched_patterns),
            }
        )

    receipt = HarvestReceipt(
        source_system="wikidata_wbgetentities",
        request_uri=req_uri,
        fetched_at_iso=_utc_now_iso(),
        http_status=response.status_code,
        response_sha256=_sha256_bytes(response.content),
        record_count=len(harvested),
        quarantined_count=len(quarantined_uris),
        quarantined_uris=tuple(quarantined_uris),
    )
    return harvested, receipt


# ---------------------------------------------------------------------------
# 5. CourtListener Appellate-Only Opinion Harvester (`www.courtlistener.com`)
# ---------------------------------------------------------------------------


def harvest_courtlistener_opinions(
    *,
    query: str,
    max_items: int = 5,
    timeout_seconds: float = 20.0,
    transport: httpx.BaseTransport | None = None,
    api_token: str | None = None,
    strict_reject_trial_dockets: bool = True,
    exclude_quarantined: bool = True,
) -> tuple[list[dict[str, Any]], HarvestReceipt]:
    """Query CourtListener REST v4 opinions (`type=o`, `stat_Published=on`) while enforcing
    `is_permitted_appellate_precedential_record` against raw RECAP/PACER trial-docket filings.
    """
    cleaned_query = query.strip()
    if not cleaned_query:
        raise ValueError("CourtListener `query` cannot be empty.")
    if max_items < 1:
        raise ValueError(f"`max_items` must be >= 1, got {max_items}.")

    settings = get_settings()
    headers: dict[str, str] = {
        "User-Agent": settings.user_agent,
        "Accept": "application/json",
    }
    if api_token:
        headers["Authorization"] = f"Token {api_token}"

    params: dict[str, str] = {
        "q": cleaned_query,
        "type": "o",
        "stat_Published": "on",
        "page_size": str(min(max_items, 20)),
    }

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
    ) as client:
        response, req_uri = _execute_governed_get(
            client,
            COURTLISTENER_SEARCH_URL,
            params=params,
            headers=headers,
        )
        if response.status_code in {401, 429}:
            raise ArchivalUpstreamError(
                f"CourtListener REST v4 returned HTTP {response.status_code}."
            )
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, Mapping):
        raise ArchivalUpstreamError("Expected JSON object from CourtListener REST v4.")

    results = payload.get("results")
    if not isinstance(results, list):
        results = []

    harvested: list[dict[str, Any]] = []
    quarantined_uris: list[str] = []

    for rec in results:
        if not isinstance(rec, Mapping):
            continue
        permitted, reason = is_permitted_appellate_precedential_record(rec)
        if not permitted:
            if strict_reject_trial_dockets:
                raise CourtListenerPrivacyFilterError(reason)
            continue

        abs_url = str(rec.get("absolute_url") or "").strip()
        explicit_uri = str(rec.get("uri") or "").strip()
        cluster_id = rec.get("cluster_id") or rec.get("id")
        if explicit_uri.startswith(("http://", "https://")):
            canonical_uri = explicit_uri.replace("http://", "https://")
        elif abs_url:
            rel = abs_url if abs_url.startswith("/") else f"/{abs_url}"
            canonical_uri = f"https://www.courtlistener.com{rel}"
        elif cluster_id is not None:
            canonical_uri = f"https://www.courtlistener.com/opinion/{cluster_id}/"
        else:
            continue

        enforce_harvest_record_policy(canonical_uri, rec)

        case_name = str(rec.get("caseName") or rec.get("case_name") or canonical_uri).strip()
        raw_text = str(
            rec.get("plain_text") or rec.get("opinion_text") or rec.get("snippet") or case_name
        ).strip()
        date_filed = normalize_nara_edtf(
            str(rec.get("dateFiled") or rec.get("date_filed") or "1900")
        ) or "1900"

        scan = _scan_texts_for_camel_injection((case_name, raw_text))
        if scan.injection_detected:
            quarantined_uris.append(canonical_uri)
            if exclude_quarantined:
                continue

        harvested.append(
            {
                "uri": canonical_uri,
                "title": case_name,
                "reported_edtf": date_filed,
                "raw_text": raw_text,
                "court_id": str(rec.get("court_id") or rec.get("court") or "scotus"),
                "precedential_status": str(rec.get("precedential_status") or "Published"),
                "quarantined": scan.injection_detected,
                "publication_state": (
                    "DRAFT_QUARANTINE" if scan.injection_detected else "PUBLISHED"
                ),
            }
        )
        if len(harvested) >= max_items:
            break

    receipt = HarvestReceipt(
        source_system="courtlistener_rest_v4",
        request_uri=req_uri,
        fetched_at_iso=_utc_now_iso(),
        http_status=response.status_code,
        response_sha256=_sha256_bytes(response.content),
        record_count=len(harvested),
        quarantined_count=len(quarantined_uris),
        quarantined_uris=tuple(quarantined_uris),
    )
    return harvested, receipt


# ---------------------------------------------------------------------------
# 6. Deterministic Governed YAML Manifest Serializer
# ---------------------------------------------------------------------------


def _validate_manifest_edtf(edtf_val: Any, *, label: str) -> None:
    if not isinstance(edtf_val, str) or not edtf_val.strip():
        raise ValueError(f"Expected non-empty EDTF string for {label}, got {edtf_val!r}.")
    try:
        parse_edtf(edtf_val.strip())
    except EDTFParseError as exc:
        raise ValueError(f"Invalid EDTF {edtf_val!r} in {label}: {exc}") from exc


def write_harvested_manifest_yaml(
    manifest_payload: Mapping[str, Any],
    output_path: Path | str,
    *,
    receipts: Sequence[HarvestReceipt] = (),
) -> Path:
    """Validate policy gates (Tier-3 denylist, CourtListener trial-docket filter, CaMeL
    prompt-injection quarantine excluding poisoned items from `PUBLISHED` assertions, and
    EDTF/span integrity) and write deterministic `yaml.safe_load`-verified YAML manifest.
    """
    manifest: dict[str, Any] = copy.deepcopy(dict(manifest_payload))

    if "created_edtf" in manifest:
        _validate_manifest_edtf(manifest["created_edtf"], label="manifest.created_edtf")
    if "license_uri" in manifest and isinstance(manifest["license_uri"], str):
        assert_domain_permitted(manifest["license_uri"])

    # 1. Validate & CaMeL-filter `sources`
    poisoned_source_keys: set[str] = set()
    poisoned_span_keys: set[str] = set()
    if isinstance(manifest.get("sources"), list):
        clean_sources: list[dict[str, Any]] = []
        for raw_src in manifest["sources"]:
            if not isinstance(raw_src, Mapping):
                continue
            src = dict(raw_src)
            src_key = str(src.get("key") or "").strip()
            src_uri = str(src.get("uri") or "").strip()
            meta_raw = src.get("metadata")
            meta_dict: dict[str, Any] = dict(meta_raw) if isinstance(meta_raw, Mapping) else {}
            enforce_harvest_record_policy(
                src_uri,
                {**meta_dict, "source_type": src.get("source_type")},
            )
            _validate_manifest_edtf(
                src.get("reported_edtf"),
                label=f"sources[{src_key}].reported_edtf",
            )

            raw_text = str(src.get("raw_text") or "")
            title = str(src.get("title") or "")
            spans_val = src.get("spans")
            spans_raw: list[Any] = list(spans_val) if isinstance(spans_val, list) else []

            span_texts: list[str] = []
            for sp in spans_raw:
                if not isinstance(sp, Mapping):
                    continue
                sp_key = str(sp.get("key") or "").strip()
                quote = str(sp.get("exact_quote") or "")
                if not quote or raw_text.find(quote) < 0:
                    raise ValueError(
                        f"Span {sp_key!r} exact_quote not found in source {src_key!r} raw_text."
                    )
                canvas_u = sp.get("iiif_canvas_uri")
                if isinstance(canvas_u, str) and canvas_u.strip():
                    assert_domain_permitted(canvas_u)
                span_texts.append(quote)

            scan = _scan_texts_for_camel_injection((title, raw_text, *span_texts))
            parent_key = src.get("provenance_parent_key")
            is_poisoned = (
                bool(src.get("quarantined", False))
                or scan.injection_detected
                or (isinstance(parent_key, str) and parent_key in poisoned_source_keys)
            )
            if is_poisoned:
                poisoned_source_keys.add(src_key)
                for sp in spans_raw:
                    if isinstance(sp, Mapping) and sp.get("key"):
                        poisoned_span_keys.add(str(sp["key"]))
                continue

            src.pop("quarantined", None)
            clean_sources.append(src)
        manifest["sources"] = clean_sources

    # 2. Validate & CaMeL-filter `entities`
    poisoned_entity_keys: set[str] = set()
    if isinstance(manifest.get("entities"), list):
        clean_entities: list[dict[str, Any]] = []
        for raw_ent in manifest["entities"]:
            if not isinstance(raw_ent, Mapping):
                continue
            ent = dict(raw_ent)
            ent_key = str(ent.get("key") or "").strip()
            alias_texts = [
                str(a.get("name_variant") or "")
                for a in (ent.get("aliases") or [])
                if isinstance(a, Mapping)
            ]
            scan = _scan_texts_for_camel_injection(
                (
                    str(ent.get("canonical_label") or ""),
                    str(ent.get("description") or ""),
                    *alias_texts,
                )
            )
            if bool(ent.get("quarantined", False)) or scan.injection_detected:
                poisoned_entity_keys.add(ent_key)
                continue
            ent.pop("quarantined", None)
            clean_entities.append(ent)
        manifest["entities"] = clean_entities

    # 3. Exclude poisoned upstream items from emitted `PUBLISHED` assertions!
    quarantined_assertion_keys: set[str] = set()
    if isinstance(manifest.get("assertions"), list):
        clean_assertions: list[dict[str, Any]] = []
        for raw_asrt in manifest["assertions"]:
            if not isinstance(raw_asrt, Mapping):
                continue
            asrt = dict(raw_asrt)
            asrt_key = str(asrt.get("key") or "").strip()
            _validate_manifest_edtf(asrt.get("valid_edtf"), label=f"assertions[{asrt_key}].valid_edtf")

            cited_spans = [
                *(asrt.get("supporting_span_keys") or []),
                *(asrt.get("contradicting_span_keys") or []),
                *(asrt.get("qualifying_span_keys") or []),
            ]
            subj_k = str(asrt.get("subject_entity_key") or "")
            obj_k = str(asrt.get("object_entity_key") or "")
            scan = _scan_texts_for_camel_injection((str(asrt.get("summary_statement") or ""),))

            cites_poisoned = (
                any(str(sk) in poisoned_span_keys for sk in cited_spans)
                or subj_k in poisoned_entity_keys
                or (bool(obj_k) and obj_k in poisoned_entity_keys)
                or scan.injection_detected
                or bool(asrt.get("quarantined", False))
            )
            pub_state = str(asrt.get("publication_state") or "PUBLISHED").strip().upper()
            if cites_poisoned and pub_state == "PUBLISHED":
                quarantined_assertion_keys.add(asrt_key)
                continue
            if cites_poisoned:
                quarantined_assertion_keys.add(asrt_key)
                continue
            asrt.pop("quarantined", None)
            clean_assertions.append(asrt)
        manifest["assertions"] = clean_assertions

    # 4. Maintain referential integrity across `relationships` and `case_profiles`
    if isinstance(manifest.get("relationships"), list):
        clean_rels: list[dict[str, Any]] = []
        for raw_rel in manifest["relationships"]:
            if not isinstance(raw_rel, Mapping):
                continue
            rel = dict(raw_rel)
            if (
                str(rel.get("from_entity_key") or "") in poisoned_entity_keys
                or str(rel.get("to_entity_key") or "") in poisoned_entity_keys
                or str(rel.get("backing_assertion_key") or "") in quarantined_assertion_keys
                or str(rel.get("competing_assertion_key") or "") in quarantined_assertion_keys
            ):
                continue
            if rel.get("valid_edtf") is not None:
                _validate_manifest_edtf(
                    rel["valid_edtf"],
                    label=f"relationships[{rel.get('key')}].valid_edtf",
                )
            clean_rels.append(rel)
        manifest["relationships"] = clean_rels

    if isinstance(manifest.get("case_profiles"), list):
        clean_profiles: list[dict[str, Any]] = []
        for raw_cp in manifest["case_profiles"]:
            if not isinstance(raw_cp, Mapping):
                continue
            cp = dict(raw_cp)
            if str(cp.get("event_entity_key") or "") in poisoned_entity_keys:
                continue
            clean_profiles.append(cp)
        manifest["case_profiles"] = clean_profiles

    # 5. Validate `statistical_datasets` source URIs and EDTF ranges
    if isinstance(manifest.get("statistical_datasets"), list):
        for ds in manifest["statistical_datasets"]:
            if not isinstance(ds, Mapping):
                continue
            src_u = ds.get("source_uri")
            if isinstance(src_u, str) and src_u.strip():
                assert_domain_permitted(src_u)
            lic_u = ds.get("license_uri")
            if isinstance(lic_u, str) and lic_u.strip():
                assert_domain_permitted(lic_u)
            _validate_manifest_edtf(
                ds.get("temporal_coverage_edtf"),
                label=f"statistical_datasets[{ds.get('slug')}].temporal_coverage_edtf",
            )

    header_lines: list[str] = [
        "# Verified Public-Domain Declarative Batch Manifest generated by sonderance.ingestion.harvester",
    ]
    for idx, rcpt in enumerate(receipts, start=1):
        header_lines.append(
            f"# HarvestReceipt[{idx}]: system={rcpt.source_system} status={rcpt.http_status} "
            f"records={rcpt.record_count} sha256={rcpt.response_sha256} uri={rcpt.request_uri}"
        )

    yaml_body = yaml.safe_dump(
        manifest,
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    full_yaml = "\n".join(header_lines) + "\n" + yaml_body

    # Round-trip safety check using yaml.safe_load only
    roundtrip = yaml.safe_load(full_yaml)
    if not isinstance(roundtrip, dict):
        raise ValueError("Serialized YAML manifest did not round-trip to a mapping via safe_load.")

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(full_yaml, encoding="utf-8")
    return target


# ---------------------------------------------------------------------------
# 7. Content-Hashed Zstd Parquet Sidecar Serializer
# ---------------------------------------------------------------------------


def write_parquet_sidecar(
    rows: Sequence[Mapping[str, Any]],
    output_path: Path | str,
) -> tuple[Path, str]:
    """Write `rows` as a Zstandard-compressed Apache Parquet sidecar and return `(resolved_path, sha256_hex)`."""
    if not rows:
        raise ValueError("Cannot write Parquet sidecar from empty `rows`.")

    materialized = [dict(r) for r in rows]
    table = pa.Table.from_pylist(materialized)

    target = Path(output_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f"{target.name}.tmp")
    pq.write_table(
        table,
        tmp_path,
        compression="zstd",
        write_statistics=True,
        store_schema=True,
    )
    tmp_path.replace(target)

    digest = _sha256_bytes(target.read_bytes())
    return target, digest


# ---------------------------------------------------------------------------
# 8. Nationwide U.S. Census Decennial County Denominators (2010 & 2020 CEDSci)
# ---------------------------------------------------------------------------

_COUNTY_GEOID_RE = re.compile(r"US(\d{5})$")
_CAP_CASE_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]+\.json$")
_FR_DOC_NUMBER_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _normalize_edtf_date(raw_value: Any, *, field_label: str) -> str:
    """Normalize an upstream date value into a validated EDTF string."""
    if isinstance(raw_value, str):
        cleaned = raw_value.strip()
        if cleaned:
            try:
                parse_edtf(cleaned)
                return cleaned
            except EDTFParseError:
                pass
    candidate = normalize_nara_edtf(raw_value) or normalize_loc_edtf(raw_value)
    if candidate is not None:
        try:
            parse_edtf(candidate)
            return candidate
        except EDTFParseError:
            pass
    raise ArchivalUpstreamError(
        f"Unable to normalize {field_label}={raw_value!r} into a valid EDTF date."
    )


def _normalize_census_county_row(
    *,
    county_fips_raw: str,
    county_name: str,
    census_year: int,
    total_pop: Any,
    white_alone: Any,
    black_alone: Any,
    aian_alone: Any,
    asian_alone: Any,
    nhpi_alone: Any,
    two_or_more: Any,
    hispanic_latino: Any,
) -> dict[str, Any]:
    county_fips = county_fips_raw.strip()
    if not (len(county_fips) == 5 and county_fips.isdigit()):
        raise ArchivalUpstreamError(
            f"Invalid 5-digit Census county FIPS code: {county_fips_raw!r}"
        )

    state_fips = county_fips[:2]
    county_code = county_fips[2:]
    clean_name = county_name.strip()
    if not clean_name:
        raise ArchivalUpstreamError(
            f"Empty Census county NAME for county_fips={county_fips}, year={census_year}."
        )

    total_int = _parse_positive_census_int(
        total_pop, col_name="total_population", state_fips=county_fips, year=census_year
    )
    if total_int < 1:
        raise ArchivalUpstreamError(
            f"County total_population must be >= 1, got {total_int} for county_fips={county_fips}, "
            f"year={census_year}."
        )

    disclosure_regime = (
        "2020_TOPDOWN_DIFFERENTIAL_PRIVACY_DAS"
        if census_year >= 2020
        else "2010_SWAPPING_CONFIDENTIALITY"
    )
    return {
        "county_fips": county_fips,
        "state_fips": state_fips,
        "county_code": county_code,
        "county_name": clean_name,
        "census_year": census_year,
        "total_population": total_int,
        "white_alone_pop": _parse_positive_census_int(
            white_alone, col_name="white_alone_pop", state_fips=county_fips, year=census_year
        ),
        "black_alone_pop": _parse_positive_census_int(
            black_alone, col_name="black_alone_pop", state_fips=county_fips, year=census_year
        ),
        "aian_alone_pop": _parse_positive_census_int(
            aian_alone, col_name="aian_alone_pop", state_fips=county_fips, year=census_year
        ),
        "asian_alone_pop": _parse_positive_census_int(
            asian_alone, col_name="asian_alone_pop", state_fips=county_fips, year=census_year
        ),
        "nhpi_alone_pop": _parse_positive_census_int(
            nhpi_alone, col_name="nhpi_alone_pop", state_fips=county_fips, year=census_year
        ),
        "multiracial_two_or_more_pop": _parse_positive_census_int(
            two_or_more,
            col_name="multiracial_two_or_more_pop",
            state_fips=county_fips,
            year=census_year,
        ),
        "hispanic_or_latino_pop": _parse_positive_census_int(
            hispanic_latino,
            col_name="hispanic_or_latino_pop",
            state_fips=county_fips,
            year=census_year,
        ),
        "omb_1997_standard": True,
        "disclosure_avoidance_regime": disclosure_regime,
    }


def _fetch_cedsci_table_matrix(
    client: httpx.Client,
    *,
    table_id: str,
    geo_spec: str,
    census_year: int,
) -> tuple[list[list[Any]], httpx.Response, str]:
    response, req_uri = _execute_governed_get(
        client,
        CENSUS_CEDSCI_TABLE_URL,
        params={"id": table_id, "g": geo_spec},
    )
    if response.status_code == 429:
        raise ArchivalUpstreamError("U.S. Census CEDSci API returned HTTP 429 rate limit.")
    content_type = response.headers.get("content-type", "").lower()
    if "text/html" in content_type:
        raise ArchivalUpstreamError("U.S. Census CEDSci API returned HTML instead of JSON.")
    response.raise_for_status()

    payload = response.json()
    data = payload.get("response", {}).get("data") if isinstance(payload, Mapping) else None
    if not isinstance(data, list) or len(data) < 2:
        raise ArchivalUpstreamError(
            f"Unexpected CEDSci response structure for table={table_id}, g={geo_spec}, "
            f"year={census_year}."
        )
    return data, response, req_uri


def harvest_us_census_decennial_county_denominators(
    *,
    years: Sequence[int] = (2010, 2020),
    state_fips: Sequence[str] | None = None,
    timeout_seconds: float = 35.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest official keyless U.S. Census Bureau Decennial county population denominators
    for 2010 (`DECENNIALSF12010.P3` + `P4`) and 2020 (`DECENNIALPL2020.P1` + `P2`) via CEDSci.

    Returns `(normalized_rows, harvest_receipts)` sorted deterministically by `(census_year, county_fips)`.
    """
    if not years:
        raise ValueError("`years` must contain at least one decennial Census year (2010 or 2020).")
    for yr in years:
        if yr not in {2010, 2020}:
            raise ValueError(f"Unsupported decennial Census year {yr}; expected 2010 and/or 2020.")

    allowed_states: set[str] | None = None
    geo_specs: list[str]
    if state_fips is None:
        geo_specs = ["010XX00US$0500000"]
    else:
        if not state_fips:
            raise ValueError("`state_fips` cannot be empty when specified.")
        normalized_states: list[str] = []
        for raw_sf in state_fips:
            sf = str(raw_sf).strip().zfill(2)
            if not (len(sf) == 2 and sf.isdigit()):
                raise ValueError(f"Invalid 2-digit Census state FIPS code: {raw_sf!r}")
            normalized_states.append(sf)
        unique_states = sorted(set(normalized_states))
        allowed_states = set(unique_states)
        if len(unique_states) <= 10:
            geo_specs = [f"040XX00US{sf}$0500000" for sf in unique_states]
        else:
            geo_specs = ["010XX00US$0500000"]

    settings = get_settings()
    all_rows: list[dict[str, Any]] = []
    receipts: list[HarvestReceipt] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        },
    ) as client:
        for yr in sorted(set(years)):
            if yr == 2020:
                race_table_id = "DECENNIALPL2020.P1"
                hisp_table_id = "DECENNIALPL2020.P2"
            else:
                race_table_id = "DECENNIALSF12010.P3"
                hisp_table_id = "DECENNIALSF12010.P4"

            for geo_spec in geo_specs:
                data_race, resp_race, uri_race = _fetch_cedsci_table_matrix(
                    client,
                    table_id=race_table_id,
                    geo_spec=geo_spec,
                    census_year=yr,
                )
                data_hisp, resp_hisp, uri_hisp = _fetch_cedsci_table_matrix(
                    client,
                    table_id=hisp_table_id,
                    geo_spec=geo_spec,
                    census_year=yr,
                )

                hdr_race = [str(c).strip() for c in data_race[0]]
                hdr_hisp = [str(c).strip() for c in data_hisp[0]]

                hisp_by_geoid: dict[str, dict[str, Any]] = {}
                for raw_h in data_hisp[1:]:
                    if not isinstance(raw_h, list) or len(raw_h) != len(hdr_hisp):
                        raise ArchivalUpstreamError(
                            f"Malformed CEDSci {yr} Hispanic row length mismatch for {geo_spec}."
                        )
                    rec_h = dict(zip(hdr_hisp, raw_h, strict=True))
                    gid = str(rec_h.get("GEO_ID") or "").strip()
                    if gid:
                        hisp_by_geoid[gid] = rec_h

                geo_rows: list[dict[str, Any]] = []
                for raw_r in data_race[1:]:
                    if not isinstance(raw_r, list) or len(raw_r) != len(hdr_race):
                        raise ArchivalUpstreamError(
                            f"Malformed CEDSci {yr} race row length mismatch for {geo_spec}."
                        )
                    rec = dict(zip(hdr_race, raw_r, strict=True))
                    geoid = str(rec.get("GEO_ID") or "").strip()
                    match = _COUNTY_GEOID_RE.search(geoid)
                    if match is None:
                        continue
                    county_fips = match.group(1)
                    if allowed_states is not None and county_fips[:2] not in allowed_states:
                        continue

                    if geoid in hisp_by_geoid:
                        rec.update(hisp_by_geoid[geoid])

                    county_name = str(rec.get("NAME") or "").strip()
                    if yr == 2020:
                        geo_rows.append(
                            _normalize_census_county_row(
                                county_fips_raw=county_fips,
                                county_name=county_name,
                                census_year=2020,
                                total_pop=rec.get("P1_001N"),
                                white_alone=rec.get("P1_003N"),
                                black_alone=rec.get("P1_004N"),
                                aian_alone=rec.get("P1_005N"),
                                asian_alone=rec.get("P1_006N"),
                                nhpi_alone=rec.get("P1_007N"),
                                two_or_more=rec.get("P1_009N"),
                                hispanic_latino=rec.get("P2_002N"),
                            )
                        )
                    else:
                        total_2010 = rec.get("P003001")
                        if total_2010 is None:
                            total_2010 = rec.get("P001001")
                        geo_rows.append(
                            _normalize_census_county_row(
                                county_fips_raw=county_fips,
                                county_name=county_name,
                                census_year=2010,
                                total_pop=total_2010,
                                white_alone=rec.get("P003002"),
                                black_alone=rec.get("P003003"),
                                aian_alone=rec.get("P003004"),
                                asian_alone=rec.get("P003005"),
                                nhpi_alone=rec.get("P003006"),
                                two_or_more=rec.get("P003008"),
                                hispanic_latino=rec.get("P004003"),
                            )
                        )

                all_rows.extend(geo_rows)
                fetched_iso = _utc_now_iso()
                receipts.extend(
                    [
                        HarvestReceipt(
                            source_system="us_census_cedsci_county_api",
                            request_uri=uri_race,
                            fetched_at_iso=fetched_iso,
                            http_status=resp_race.status_code,
                            response_sha256=_sha256_bytes(resp_race.content),
                            record_count=len(geo_rows),
                        ),
                        HarvestReceipt(
                            source_system="us_census_cedsci_county_api",
                            request_uri=uri_hisp,
                            fetched_at_iso=fetched_iso,
                            http_status=resp_hisp.status_code,
                            response_sha256=_sha256_bytes(resp_hisp.content),
                            record_count=len(geo_rows),
                        ),
                    ]
                )

    all_rows.sort(key=lambda r: (int(r["census_year"]), str(r["county_fips"])))
    return all_rows, receipts


# ---------------------------------------------------------------------------
# 9. NY State DCJS & NYC NYPD Official Hate-Crime Panels (Zero-PII Aggregation)
# ---------------------------------------------------------------------------

_DCJS_EXACT_BIAS_MAP: dict[str, str] = {
    "anti-black": "anti_black",
    "anti-jewish": "anti_jewish",
    "anti-asian": "anti_asian",
    "anti-hispanic": "anti_hispanic",
    "anti-white": "anti_white",
    "anti-american indian/alaskan native": "anti_aian",
    "anti-american indian/alaska native": "anti_aian",
    "anti-islamic (muslim)": "anti_islamic",
    "anti-islamic": "anti_islamic",
    "anti-catholic": "anti_catholic",
    "anti-gay male": "anti_lgbtq_combined",
    "anti-gay female": "anti_lgbtq_combined",
    "anti-gay (male and female)": "anti_lgbtq_combined",
    "anti-bisexual": "anti_lgbtq_combined",
    "anti-transgender": "anti_lgbtq_combined",
    "anti-gender non-conforming": "anti_lgbtq_combined",
    "anti-lgbtq": "anti_lgbtq_combined",
    "anti-male": "anti_gender_combined",
    "anti-female": "anti_gender_combined",
    "anti-physical disability": "anti_disability_combined",
    "anti-mental disability": "anti_disability_combined",
}

_NYC_COUNTY_TO_FIPS: dict[str, tuple[str, str]] = {
    "NEW YORK": ("36061", "New York"),
    "MANHATTAN": ("36061", "New York"),
    "KINGS": ("36047", "Kings"),
    "BROOKLYN": ("36047", "Kings"),
    "QUEENS": ("36081", "Queens"),
    "BRONX": ("36005", "Bronx"),
    "RICHMOND": ("36085", "Richmond"),
    "STATEN ISLAND": ("36085", "Richmond"),
}


def _normalize_csv_header(raw_header: str) -> str:
    cleaned = raw_header.lstrip("\ufeff").replace("*", "").strip().lower()
    return re.sub(r"\s+", " ", cleaned)


def _parse_csv_nonneg_int(raw_val: Any, *, col_name: str, context: str) -> int:
    if raw_val is None:
        return 0
    cleaned = str(raw_val).replace(",", "").strip()
    if not cleaned:
        return 0
    try:
        ival = int(cleaned)
    except ValueError as exc:
        raise ArchivalUpstreamError(
            f"Non-integer value {raw_val!r} in CSV column {col_name!r} ({context})."
        ) from exc
    if ival < 0:
        raise ArchivalUpstreamError(
            f"Negative integer {ival} in CSV column {col_name!r} ({context})."
        )
    return ival


def _parse_ny_dcjs_hate_crimes_csv(csv_text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ArchivalUpstreamError("NY State DCJS hate-crimes CSV is missing header row.")

    norm_headers = {raw_h: _normalize_csv_header(raw_h) for raw_h in reader.fieldnames if raw_h}
    norm_header_values = set(norm_headers.values())
    required_cols = {"county", "year", "crime type", "total incidents"}
    missing_cols = required_cols - norm_header_values
    if missing_cols:
        raise ArchivalUpstreamError(
            f"NY State DCJS CSV missing required columns: {sorted(missing_cols)!r}."
        )

    rows: list[dict[str, Any]] = []
    for line_idx, raw_row in enumerate(reader, start=2):
        norm_row: dict[str, str] = {}
        for raw_key, raw_val in raw_row.items():
            if raw_key is None:
                continue
            norm_key = norm_headers.get(raw_key, _normalize_csv_header(raw_key))
            norm_row[norm_key] = str(raw_val or "").strip()

        county_name = norm_row.get("county", "").strip()
        year_raw = norm_row.get("year", "").strip()
        crime_type = norm_row.get("crime type", "").strip()
        if not county_name and not year_raw and not crime_type:
            continue
        if not county_name or not year_raw or not crime_type:
            raise ArchivalUpstreamError(
                f"NY State DCJS CSV line {line_idx} missing county/year/crime_type."
            )

        year_int = _parse_csv_nonneg_int(year_raw, col_name="year", context=f"line {line_idx}")
        if year_int < 1900 or year_int > 2100:
            raise ArchivalUpstreamError(
                f"NY State DCJS CSV line {line_idx} has implausible year={year_int}."
            )

        bias_totals: dict[str, int] = {
            "anti_black": 0,
            "anti_jewish": 0,
            "anti_asian": 0,
            "anti_hispanic": 0,
            "anti_white": 0,
            "anti_aian": 0,
            "anti_islamic": 0,
            "anti_catholic": 0,
            "anti_lgbtq_combined": 0,
            "anti_gender_combined": 0,
            "anti_disability_combined": 0,
            "anti_other_combined": 0,
        }

        for norm_key, val_str in norm_row.items():
            if not norm_key.startswith("anti-"):
                continue
            target_col = _DCJS_EXACT_BIAS_MAP.get(norm_key, "anti_other_combined")
            bias_totals[target_col] += _parse_csv_nonneg_int(
                val_str,
                col_name=norm_key,
                context=f"NY DCJS {county_name} {year_int} line {line_idx}",
            )

        rows.append(
            {
                "county_name": county_name,
                "year": year_int,
                "crime_type": crime_type,
                "total_incidents": _parse_csv_nonneg_int(
                    norm_row.get("total incidents"),
                    col_name="total incidents",
                    context=f"line {line_idx}",
                ),
                "total_victims": _parse_csv_nonneg_int(
                    norm_row.get("total victims"),
                    col_name="total victims",
                    context=f"line {line_idx}",
                ),
                "total_offenders": _parse_csv_nonneg_int(
                    norm_row.get("total offenders"),
                    col_name="total offenders",
                    context=f"line {line_idx}",
                ),
                **bias_totals,
            }
        )

    rows.sort(key=lambda r: (int(r["year"]), str(r["county_name"]), str(r["crime_type"])))
    return rows


def _parse_and_aggregate_nyc_nypd_hate_crimes_csv(csv_text: str) -> list[dict[str, Any]]:
    """Aggregate NYPD hate-crime incident CSV strictly without retaining PII identifiers
    (`Full Complaint ID` and `Arrest Id` are completely stripped).
    """
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ArchivalUpstreamError("NYC NYPD hate-crimes CSV is missing header row.")

    norm_headers = {raw_h: _normalize_csv_header(raw_h) for raw_h in reader.fieldnames if raw_h}
    norm_header_values = set(norm_headers.values())
    required_cols = {
        "complaint year number",
        "county",
        "bias motive description",
        "offense category",
    }
    missing_cols = required_cols - norm_header_values
    if missing_cols:
        raise ArchivalUpstreamError(
            f"NYC NYPD CSV missing required columns: {sorted(missing_cols)!r}."
        )

    GroupKey = tuple[int, str, str, str, str]
    grouped_incidents: dict[GroupKey, int] = {}
    grouped_arrests: dict[GroupKey, int] = {}
    grouped_precincts: dict[GroupKey, set[str]] = {}

    for line_idx, raw_row in enumerate(reader, start=2):
        norm_row: dict[str, str] = {}
        has_arrest = False
        for raw_key, raw_val in raw_row.items():
            if raw_key is None:
                continue
            norm_key = norm_headers.get(raw_key, _normalize_csv_header(raw_key))
            val_str = str(raw_val or "").strip()
            # Strictly discard complaint/arrest identifiers immediately (zero-PII invariant)
            if norm_key == "full complaint id":
                continue
            if norm_key in {"arrest id", "arrest date"}:
                if val_str:
                    has_arrest = True
                continue
            norm_row[norm_key] = val_str

        raw_county = norm_row.get("county", "").strip().upper()
        year_raw = norm_row.get("complaint year number", "").strip()
        if not raw_county and not year_raw:
            continue
        if raw_county not in _NYC_COUNTY_TO_FIPS:
            raise ArchivalUpstreamError(
                f"NYC NYPD CSV line {line_idx} contains unrecognized NYC county {raw_county!r}."
            )

        year_int = _parse_csv_nonneg_int(
            year_raw, col_name="complaint year number", context=f"NYPD line {line_idx}"
        )
        county_fips, county_name = _NYC_COUNTY_TO_FIPS[raw_county]
        bias_motive = norm_row.get("bias motive description", "").strip() or "UNKNOWN"
        offense_category = norm_row.get("offense category", "").strip() or "UNKNOWN"
        precinct_code = norm_row.get("complaint precinct code", "").strip()

        gkey: GroupKey = (year_int, county_fips, county_name, bias_motive, offense_category)
        grouped_incidents[gkey] = grouped_incidents.get(gkey, 0) + 1
        grouped_arrests[gkey] = grouped_arrests.get(gkey, 0) + (1 if has_arrest else 0)
        precinct_set = grouped_precincts.setdefault(gkey, set())
        if precinct_code:
            precinct_set.add(precinct_code)

    agg_rows: list[dict[str, Any]] = []
    for gkey, inc_count in grouped_incidents.items():
        yr, c_fips, c_name, bias_desc, off_cat = gkey
        agg_rows.append(
            {
                "year": yr,
                "county_fips": c_fips,
                "county_name": c_name,
                "bias_motive_description": bias_desc,
                "offense_category": off_cat,
                "incident_count": inc_count,
                "arrest_recorded_count": grouped_arrests[gkey],
                "distinct_precinct_count": len(grouped_precincts[gkey]),
            }
        )

    agg_rows.sort(
        key=lambda r: (
            int(r["year"]),
            str(r["county_fips"]),
            str(r["bias_motive_description"]),
            str(r["offense_category"]),
        )
    )
    return agg_rows


def harvest_ny_state_and_nyc_hate_crimes(
    *,
    timeout_seconds: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest official keyless NY State DCJS county hate-crime CSV and NYC NYPD hate-crime CSV,
    stripping all complaint/arrest identifiers from NYPD rows via strict zero-PII aggregation.

    Returns `(ny_dcjs_rows, nyc_nypd_agg_rows, harvest_receipts)`.
    """
    settings = get_settings()
    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={
            "User-Agent": settings.user_agent,
            "Accept": "text/csv, text/plain;q=0.9, */*;q=0.8",
        },
    ) as client:
        resp_dcjs, uri_dcjs = _execute_governed_get(client, NY_STATE_DCJS_HATE_CRIMES_CSV_URL)
        if resp_dcjs.status_code == 429:
            raise ArchivalUpstreamError("NY State DCJS CSV endpoint returned HTTP 429.")
        if "text/html" in resp_dcjs.headers.get("content-type", "").lower():
            raise ArchivalUpstreamError("NY State DCJS CSV endpoint returned HTML instead of CSV.")
        resp_dcjs.raise_for_status()

        resp_nypd, uri_nypd = _execute_governed_get(client, NYC_NYPD_HATE_CRIMES_CSV_URL)
        if resp_nypd.status_code == 429:
            raise ArchivalUpstreamError("NYC NYPD CSV endpoint returned HTTP 429.")
        if "text/html" in resp_nypd.headers.get("content-type", "").lower():
            raise ArchivalUpstreamError("NYC NYPD CSV endpoint returned HTML instead of CSV.")
        resp_nypd.raise_for_status()

    ny_dcjs_rows = _parse_ny_dcjs_hate_crimes_csv(resp_dcjs.text)
    nyc_nypd_agg_rows = _parse_and_aggregate_nyc_nypd_hate_crimes_csv(resp_nypd.text)

    fetched_iso = _utc_now_iso()
    receipts = [
        HarvestReceipt(
            source_system="ny_state_dcjs_hate_crimes_csv",
            request_uri=uri_dcjs,
            fetched_at_iso=fetched_iso,
            http_status=resp_dcjs.status_code,
            response_sha256=_sha256_bytes(resp_dcjs.content),
            record_count=len(ny_dcjs_rows),
        ),
        HarvestReceipt(
            source_system="nyc_nypd_hate_crimes_csv",
            request_uri=uri_nypd,
            fetched_at_iso=fetched_iso,
            http_status=resp_nypd.status_code,
            response_sha256=_sha256_bytes(resp_nypd.content),
            record_count=len(nyc_nypd_agg_rows),
        ),
    ]
    return ny_dcjs_rows, nyc_nypd_agg_rows, receipts


# ---------------------------------------------------------------------------
# 10. Harvard Caselaw Access Project (CAP) Static Judicial Opinions
# ---------------------------------------------------------------------------


def _validate_cap_case_path(raw_path: str) -> str:
    cleaned = raw_path.strip()
    if (
        not cleaned
        or cleaned.startswith("/")
        or "://" in cleaned
        or ":" in cleaned
        or "\\" in cleaned
        or "?" in cleaned
        or "#" in cleaned
    ):
        raise ValueError(
            f"Invalid CAP case_path {raw_path!r}: must be a clean relative reporter JSON path."
        )
    posix = PurePosixPath(cleaned)
    if posix.is_absolute() or ".." in posix.parts or posix.name == ".json":
        raise ValueError(
            f"Invalid CAP case_path {raw_path!r}: path traversal or malformed filename rejected."
        )
    if not _CAP_CASE_PATH_RE.fullmatch(cleaned):
        raise ValueError(
            f"Invalid CAP case_path {raw_path!r}: must match '[A-Za-z0-9._/-]+\\.json'."
        )
    return cleaned


def _clean_opinion_paragraphs(raw_text: str) -> str:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [
        re.sub(r"[ \t]+", " ", para).strip()
        for para in re.split(r"\n\s*\n", normalized)
    ]
    return "\n\n".join(p for p in paragraphs if p)


def _truncate_clean_excerpt(text: str, *, max_chars: int = 1200) -> str:
    collapsed = re.sub(r"\s+", " ", text).strip()
    if len(collapsed) <= max_chars:
        return collapsed
    cut = collapsed[: max_chars - 3].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}..." if cut else collapsed[:max_chars]


def harvest_caselaw_access_project_opinions(
    *,
    case_paths: Sequence[str],
    timeout_seconds: float = 25.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest verbatim public-domain judicial opinions from Harvard Caselaw Access Project
    static JSON (`https://static.case.law/<case_path>`), enforcing strict path validation
    and CaMeL prompt-injection quarantine.
    """
    if not case_paths:
        raise ValueError("`case_paths` must contain at least one CAP case path.")

    validated_paths: list[str] = []
    seen_paths: set[str] = set()
    for raw_p in case_paths:
        clean_p = _validate_cap_case_path(raw_p)
        if clean_p not in seen_paths:
            seen_paths.add(clean_p)
            validated_paths.append(clean_p)

    settings = get_settings()
    records: list[dict[str, Any]] = []
    receipts: list[HarvestReceipt] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        },
    ) as client:
        for rel_path in validated_paths:
            url = f"{CAP_STATIC_BASE_URL}/{rel_path}"
            response, req_uri = _execute_governed_get(client, url)
            if response.status_code == 429:
                raise ArchivalUpstreamError("CAP static endpoint returned HTTP 429 rate limit.")
            if "text/html" in response.headers.get("content-type", "").lower():
                raise ArchivalUpstreamError("CAP static endpoint returned HTML instead of JSON.")
            response.raise_for_status()

            payload = response.json()
            if not isinstance(payload, Mapping):
                raise ArchivalUpstreamError(f"Expected JSON object from CAP endpoint {req_uri!r}.")

            raw_id = payload.get("id")
            cap_id: int | str | None
            if isinstance(raw_id, int) and not isinstance(raw_id, bool):
                cap_id = raw_id
            elif raw_id is not None and str(raw_id).strip().isdigit():
                cap_id = int(str(raw_id).strip())
            elif raw_id is not None and str(raw_id).strip():
                cap_id = str(raw_id).strip()
            else:
                cap_id = None

            name = str(payload.get("name") or payload.get("name_abbreviation") or rel_path).strip()
            name_abbrev = str(payload.get("name_abbreviation") or name).strip()
            decision_edtf = _normalize_edtf_date(
                payload.get("decision_date"),
                field_label=f"CAP[{rel_path}].decision_date",
            )
            docket_raw = payload.get("docket_number")
            docket_number = (
                str(docket_raw).strip()
                if docket_raw is not None and str(docket_raw).strip()
                else None
            )

            official_cites: list[str] = []
            fallback_cites: list[str] = []
            raw_citations = payload.get("citations")
            if isinstance(raw_citations, list):
                for c_entry in raw_citations:
                    if isinstance(c_entry, Mapping):
                        cite_str = str(c_entry.get("cite") or "").strip()
                        if not cite_str:
                            continue
                        if (
                            str(c_entry.get("type") or "").strip().lower() == "official"
                            and cite_str not in official_cites
                        ):
                            official_cites.append(cite_str)
                        if cite_str not in fallback_cites:
                            fallback_cites.append(cite_str)
                    elif isinstance(c_entry, str) and c_entry.strip():
                        cite_str = c_entry.strip()
                        if cite_str not in fallback_cites:
                            fallback_cites.append(cite_str)
            citations = official_cites if official_cites else fallback_cites

            court_obj = payload.get("court")
            if isinstance(court_obj, Mapping):
                court_name = str(
                    court_obj.get("name") or court_obj.get("name_abbreviation") or ""
                ).strip()
            else:
                court_name = str(court_obj or "").strip()

            jur_obj = payload.get("jurisdiction")
            if isinstance(jur_obj, Mapping):
                jurisdiction_name = str(
                    jur_obj.get("name_long") or jur_obj.get("name") or ""
                ).strip()
            else:
                jurisdiction_name = str(jur_obj or "").strip()

            casebody = payload.get("casebody")
            opinions_val = casebody.get("opinions") if isinstance(casebody, Mapping) else None
            opinions_raw: list[Any] = opinions_val if isinstance(opinions_val, list) else []
            cleaned_opinions: list[str] = []
            majority_text: str | None = None
            for op in opinions_raw:
                if not isinstance(op, Mapping):
                    continue
                op_raw_text = str(op.get("text") or "").strip()
                if not op_raw_text:
                    continue
                cleaned_op = _clean_opinion_paragraphs(op_raw_text)
                if not cleaned_op:
                    continue
                cleaned_opinions.append(cleaned_op)
                op_type = str(op.get("type") or "").strip().lower()
                if majority_text is None and op_type == "majority":
                    majority_text = cleaned_op

            opinion_text = "\n\n".join(cleaned_opinions)
            if majority_text is None and cleaned_opinions:
                majority_text = cleaned_opinions[0]
            majority_excerpt = _truncate_clean_excerpt(majority_text or name, max_chars=1200)

            scan = _scan_texts_for_camel_injection((name, name_abbrev, opinion_text))
            fetched_iso = _utc_now_iso()
            if scan.injection_detected:
                receipts.append(
                    HarvestReceipt(
                        source_system="caselaw_access_project",
                        request_uri=req_uri,
                        fetched_at_iso=fetched_iso,
                        http_status=response.status_code,
                        response_sha256=_sha256_bytes(response.content),
                        record_count=0,
                        quarantined_count=1,
                        quarantined_uris=(req_uri,),
                    )
                )
                continue

            records.append(
                {
                    "cap_id": cap_id,
                    "uri": req_uri,
                    "name": name,
                    "name_abbreviation": name_abbrev,
                    "decision_date": decision_edtf,
                    "docket_number": docket_number,
                    "citations": citations,
                    "court_name": court_name,
                    "jurisdiction_name": jurisdiction_name,
                    "opinion_text": opinion_text,
                    "majority_excerpt": majority_excerpt,
                    "source_system": "caselaw_access_project",
                }
            )
            receipts.append(
                HarvestReceipt(
                    source_system="caselaw_access_project",
                    request_uri=req_uri,
                    fetched_at_iso=fetched_iso,
                    http_status=response.status_code,
                    response_sha256=_sha256_bytes(response.content),
                    record_count=1,
                    quarantined_count=0,
                    quarantined_uris=(),
                )
            )

    return records, receipts


# ---------------------------------------------------------------------------
# 11. U.S. Federal Register API v1 Harvester (`www.federalregister.gov`)
# ---------------------------------------------------------------------------


def _format_cfr_references(raw_cfr: Any) -> list[str]:
    if not isinstance(raw_cfr, list):
        return []
    formatted: list[str] = []
    for entry in raw_cfr:
        if isinstance(entry, str) and entry.strip():
            val = entry.strip()
        elif isinstance(entry, Mapping):
            title = entry.get("title")
            part = entry.get("part")
            chapter = entry.get("chapter")
            if title is not None and part is not None:
                val = f"{title} CFR Part {part}"
            elif title is not None and chapter is not None:
                val = f"{title} CFR Ch. {chapter}"
            elif title is not None:
                val = f"{title} CFR"
            else:
                continue
        else:
            continue
        if val not in formatted:
            formatted.append(val)
    return formatted


def _normalize_federal_register_document(
    raw_doc: Mapping[str, Any],
    *,
    fallback_uri: str,
    default_doc_number: str = "",
) -> tuple[dict[str, Any] | None, str | None]:
    doc_num = str(raw_doc.get("document_number") or default_doc_number).strip()
    html_url_raw = str(raw_doc.get("html_url") or "").strip()
    pdf_url_raw = str(raw_doc.get("pdf_url") or "").strip()
    body_html_url_raw = str(raw_doc.get("body_html_url") or "").strip()

    html_url = html_url_raw or None
    pdf_url = pdf_url_raw or None
    body_html_url = body_html_url_raw or None

    for candidate_url in (html_url, pdf_url, body_html_url):
        if candidate_url is not None:
            assert_domain_permitted(candidate_url)

    record_uri = html_url or fallback_uri
    title = str(raw_doc.get("title") or doc_num or record_uri).strip()
    abstract = str(raw_doc.get("abstract") or "").strip()
    citation_raw = raw_doc.get("citation")
    citation = (
        str(citation_raw).strip()
        if citation_raw is not None and str(citation_raw).strip()
        else None
    )
    doc_type = str(raw_doc.get("type") or "").strip() or None
    pub_date_edtf = _normalize_edtf_date(
        raw_doc.get("publication_date"),
        field_label=f"FederalRegister[{doc_num or record_uri}].publication_date",
    )

    agencies: list[str] = []
    raw_agencies = raw_doc.get("agencies")
    if isinstance(raw_agencies, list):
        for ag in raw_agencies:
            if isinstance(ag, Mapping):
                ag_name = str(ag.get("name") or ag.get("raw_name") or "").strip()
            elif isinstance(ag, str):
                ag_name = ag.strip()
            else:
                ag_name = ""
            if ag_name and ag_name not in agencies:
                agencies.append(ag_name)

    cfr_references = _format_cfr_references(raw_doc.get("cfr_references"))

    scan = _scan_texts_for_camel_injection((title, abstract))
    if scan.injection_detected:
        return None, record_uri

    return (
        {
            "document_number": doc_num,
            "citation": citation,
            "title": title,
            "type": doc_type,
            "publication_date": pub_date_edtf,
            "agencies": agencies,
            "abstract": abstract,
            "html_url": html_url,
            "pdf_url": pdf_url,
            "body_html_url": body_html_url,
            "cfr_references": cfr_references,
            "source_system": "federal_register",
        },
        None,
    )


def harvest_federal_register_documents(
    *,
    document_numbers: Sequence[str] | None = None,
    query: str | None = None,
    per_page: int = 10,
    timeout_seconds: float = 25.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest official U.S. Federal Register API v1 documents either by explicit
    `document_numbers` or by full-text `query`, enforcing CaMeL prompt-injection quarantine.
    """
    has_docs = document_numbers is not None
    has_query = query is not None
    if has_docs == has_query:
        raise ValueError("Specify exactly one of `document_numbers` or `query`.")
    if per_page < 1:
        raise ValueError(f"`per_page` must be >= 1, got {per_page}.")

    settings = get_settings()
    records: list[dict[str, Any]] = []
    receipts: list[HarvestReceipt] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        },
    ) as client:
        if has_docs:
            assert document_numbers is not None
            if not document_numbers:
                raise ValueError("`document_numbers` cannot be empty.")

            normalized_nums: list[str] = []
            seen_nums: set[str] = set()
            for raw_num in document_numbers:
                clean_num = raw_num.strip()
                if (
                    not clean_num
                    or clean_num in {".", ".."}
                    or not _FR_DOC_NUMBER_RE.fullmatch(clean_num)
                ):
                    raise ValueError(f"Invalid Federal Register document_number: {raw_num!r}")
                if clean_num not in seen_nums:
                    seen_nums.add(clean_num)
                    normalized_nums.append(clean_num)

            for doc_num in normalized_nums:
                url = f"{FEDERAL_REGISTER_API_BASE_URL}/{doc_num}.json"
                response, req_uri = _execute_governed_get(client, url)
                if response.status_code == 429:
                    raise ArchivalUpstreamError("Federal Register API returned HTTP 429.")
                if "text/html" in response.headers.get("content-type", "").lower():
                    raise ArchivalUpstreamError(
                        "Federal Register API returned HTML instead of JSON."
                    )
                response.raise_for_status()

                payload = response.json()
                if not isinstance(payload, Mapping):
                    raise ArchivalUpstreamError(
                        f"Expected JSON object from Federal Register endpoint {req_uri!r}."
                    )

                norm_doc, quarantined_uri = _normalize_federal_register_document(
                    payload,
                    fallback_uri=req_uri,
                    default_doc_number=doc_num,
                )
                fetched_iso = _utc_now_iso()
                if quarantined_uri is not None or norm_doc is None:
                    q_uri = quarantined_uri or req_uri
                    receipts.append(
                        HarvestReceipt(
                            source_system="federal_register",
                            request_uri=req_uri,
                            fetched_at_iso=fetched_iso,
                            http_status=response.status_code,
                            response_sha256=_sha256_bytes(response.content),
                            record_count=0,
                            quarantined_count=1,
                            quarantined_uris=(q_uri,),
                        )
                    )
                    continue

                records.append(norm_doc)
                receipts.append(
                    HarvestReceipt(
                        source_system="federal_register",
                        request_uri=req_uri,
                        fetched_at_iso=fetched_iso,
                        http_status=response.status_code,
                        response_sha256=_sha256_bytes(response.content),
                        record_count=1,
                        quarantined_count=0,
                        quarantined_uris=(),
                    )
                )
        else:
            assert query is not None
            cleaned_query = query.strip()
            if not cleaned_query:
                raise ValueError("Federal Register search `query` cannot be empty.")

            search_url = f"{FEDERAL_REGISTER_API_BASE_URL}.json"
            response, req_uri = _execute_governed_get(
                client,
                search_url,
                params={
                    "conditions[term]": cleaned_query,
                    "per_page": str(per_page),
                },
            )
            if response.status_code == 429:
                raise ArchivalUpstreamError("Federal Register API returned HTTP 429.")
            if "text/html" in response.headers.get("content-type", "").lower():
                raise ArchivalUpstreamError("Federal Register API returned HTML instead of JSON.")
            response.raise_for_status()

            payload = response.json()
            if not isinstance(payload, Mapping):
                raise ArchivalUpstreamError("Expected JSON object from Federal Register search API.")

            raw_results = payload.get("results")
            if not isinstance(raw_results, list):
                raw_results = []

            quarantined_uris: list[str] = []
            for raw_item in raw_results:
                if not isinstance(raw_item, Mapping):
                    continue
                item_doc_num = str(raw_item.get("document_number") or "").strip()
                item_fallback_uri = (
                    f"{FEDERAL_REGISTER_API_BASE_URL}/{item_doc_num}.json"
                    if item_doc_num
                    else req_uri
                )
                norm_doc, item_q_uri = _normalize_federal_register_document(
                    raw_item,
                    fallback_uri=item_fallback_uri,
                )
                if item_q_uri is not None or norm_doc is None:
                    quarantined_uris.append(item_q_uri or item_fallback_uri)
                    continue
                records.append(norm_doc)

            receipts.append(
                HarvestReceipt(
                    source_system="federal_register",
                    request_uri=req_uri,
                    fetched_at_iso=_utc_now_iso(),
                    http_status=response.status_code,
                    response_sha256=_sha256_bytes(response.content),
                    record_count=len(records),
                    quarantined_count=len(quarantined_uris),
                    quarantined_uris=tuple(quarantined_uris),
                )
            )

    return records, receipts

