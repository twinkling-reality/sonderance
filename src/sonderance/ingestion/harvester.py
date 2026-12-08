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
import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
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
    "CENSUS_2010_SF1_URL",
    "CENSUS_2020_PL_URL",
    "COURTLISTENER_SEARCH_URL",
    "CourtListenerPrivacyFilterError",
    "HarvestReceipt",
    "LOC_SEARCH_URL",
    "NARA_AWS_OPEN_DATA_BASE_URL",
    "NARA_CATALOG_SEARCH_URL",
    "RestrictedSourcePolicyError",
    "WIKIDATA_API_URL",
    "WIKIDATA_DEFAULT_LANGUAGES",
    "enforce_harvest_record_policy",
    "harvest_courtlistener_opinions",
    "harvest_loc_archival_search",
    "harvest_nara_catalog_search",
    "harvest_us_census_decennial_state_denominators",
    "harvest_wikidata_entities",
    "write_harvested_manifest_yaml",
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
