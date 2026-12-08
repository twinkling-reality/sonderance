"""National Archives (NARA), Federal Statutory, and CourtListener Civil-Rights Landmark Adapters.

Enforces DATA_SOURCE_AUDIT.md Tier-1 / Tier-2 governance:
- NARA keyless AWS S3 bulk JSON manifests & rate-limited Catalog API v2 (`nara_max_rpm=10`),
  EDTF normalization, Record Group attribution (RG 210 WRA, RG 85 Chinese Exclusion, RG 60 DOJ,
  RG 75 BIA, RG 11 Treaties/Statutes), and `useRestriction` public-domain verification.
- Federal Register API v1 (`federalregister.gov/api/v1/`) & U.S. Statutes at Large citations.
- CourtListener Appellate vs. Trial-Docket Privacy Filter: ingests Public Domain appellate and
  precedential opinions under the Government Edicts Doctrine from keyless S3 bulk snapshots or
  rate-limited REST v4 (`courtlistener_max_rpm=4`) while rejecting raw modern RECAP trial-docket
  filings that risk exposing unredacted living-witness PII.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import (
    ArchivalUpstreamError,
    IngestedSourceBundle,
    SlidingWindowRateLimiter,
    persist_source_artifact,
)
from sonderance.ingestion.security import RestrictedSourcePolicyError, assert_domain_permitted
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import canonical_json_bytes
from sonderance.kernel.models import SourceArtifact

NO_COPYRIGHT_US_URI = "http://rightsstatements.org/vocab/NoC-US/1.0/"
PUBLIC_DOMAIN_MARK_URI = "https://creativecommons.org/publicdomain/mark/1.0/"

_YEAR_RE = re.compile(r"\b(1[6-9]\d{2}|20\d{2})\b")
_ISO_DATE_PREFIX_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")
_RG_NUMBER_RE = re.compile(r"\b(?:RG|Record\s+Group)\s*[-:#]?\s*(\d{1,4})\b", re.IGNORECASE)

NARA_RECORD_GROUP_CATALOG: dict[str, dict[str, str]] = {
    "11": {
        "record_group": "RG 11",
        "title": "General Records of the United States Government (Ratified Treaties & Statutes)",
        "agency": "Department of State / National Archives",
    },
    "60": {
        "record_group": "RG 60",
        "title": "General Records of the Department of Justice (Civil Rights & Enforcement)",
        "agency": "U.S. Department of Justice",
    },
    "75": {
        "record_group": "RG 75",
        "title": "Records of the Bureau of Indian Affairs (Treaties, Dawes Rolls & Boarding Schools)",
        "agency": "Bureau of Indian Affairs (Department of the Interior)",
    },
    "85": {
        "record_group": "RG 85",
        "title": "Records of the Immigration and Naturalization Service (Chinese Exclusion Files)",
        "agency": "Immigration and Naturalization Service",
    },
    "105": {
        "record_group": "RG 105",
        "title": "Records of the Bureau of Refugees, Freedmen, and Abandoned Lands",
        "agency": "Freedmen's Bureau (War Department)",
    },
    "174": {
        "record_group": "RG 174",
        "title": "General Records of the Department of Labor (Bracero Program Administration)",
        "agency": "U.S. Department of Labor",
    },
    "210": {
        "record_group": "RG 210",
        "title": "Records of the War Relocation Authority (WWII Japanese American Incarceration)",
        "agency": "War Relocation Authority",
    },
}

_NARA_RESTRICTED_USE_MARKERS: tuple[str, ...] = (
    "restricted - fully",
    "restricted - partly",
    "donor restricted",
    "copyright restricted",
    "in copyright",
    "all rights reserved",
    "permission of copyright",
    "foia (b)(6) privacy",
    "security classified",
)

_NARA_UNRESTRICTED_USE_MARKERS: tuple[str, ...] = (
    "unrestricted",
    "no known copyright",
    "public domain",
    "17 u.s.c. 105",
    "17 u.s.c. § 105",
    "u.s. government work",
    "noc-us",
)

_RECAP_TRIAL_DOCKET_TYPES: frozenset[str] = frozenset(
    {
        "recap",
        "recap_document",
        "recap_documents",
        "recap_docket",
        "docket_entry",
        "docket_entries",
        "pacer_filing",
        "pacer_attachment",
        "trial_motion",
        "trial_pleading",
        "witness_affidavit",
        "criminal_complaint_attachment",
    }
)

_PERMITTED_PRECEDENTIAL_STATUSES: frozenset[str] = frozenset(
    {
        "published",
        "precedential",
        "officially published",
        "public_domain_opinion",
    }
)

_REJECTED_NONPRECEDENTIAL_TRIAL_STATUSES: frozenset[str] = frozenset(
    {
        "recap",
        "pacer",
        "trial_docket",
        "unpublished_trial_filing",
        "sealed",
        "restricted",
        "in-chambers-sealed",
    }
)


class CourtListenerPrivacyFilterError(RestrictedSourcePolicyError):
    """Raised when a CourtListener record is a raw RECAP trial-docket filing rather than a
    published appellate or precedential judicial opinion.
    """


@dataclass(frozen=True, slots=True)
class NaraRecordGroupInfo:
    """Normalized NARA Record Group attribution metadata."""

    record_group_number: str
    record_group_code: str
    record_group_title: str
    creating_agency: str | None = None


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
        for v in value.values():
            out.extend(_flatten_strings(v))
        return out
    return [str(value)]


def _parse_single_date_atom(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        yr = raw.get("year")
        mo = raw.get("month")
        dy = raw.get("day")
        if yr is not None:
            try:
                y_i = int(str(yr).strip())
                if mo is not None and dy is not None:
                    cand = f"{y_i:04d}-{int(str(mo)):02d}-{int(str(dy)):02d}"
                    parse_edtf(cand)
                    return cand
                if mo is not None:
                    cand = f"{y_i:04d}-{int(str(mo)):02d}"
                    parse_edtf(cand)
                    return cand
                cand = f"{y_i:04d}"
                parse_edtf(cand)
                return cand
            except (ValueError, EDTFParseError):
                pass
        if "logicalDate" in raw:
            return _parse_single_date_atom(raw["logicalDate"])

    text = str(raw).strip()
    if not text:
        return None
    m_iso = _ISO_DATE_PREFIX_RE.match(text)
    if m_iso:
        y_s, m_s, d_s = m_iso.group(1), m_iso.group(2), m_iso.group(3)
        if y_s and m_s and d_s:
            cand = f"{int(y_s):04d}-{int(m_s):02d}-{int(d_s):02d}"
        elif y_s and m_s:
            cand = f"{int(y_s):04d}-{int(m_s):02d}"
        else:
            cand = f"{int(y_s):04d}"
        try:
            parse_edtf(cand)
            return cand
        except EDTFParseError:
            pass

    try:
        parse_edtf(text)
        return text
    except EDTFParseError:
        years = [int(m.group(1)) for m in _YEAR_RE.finditer(text)]
        if not years:
            return None
        cand = f"{years[0]:04d}" if len(years) == 1 else f"{min(years):04d}/{max(years):04d}"
        parse_edtf(cand)
        return cand


def normalize_nara_edtf(record: Mapping[str, Any] | str | None) -> str | None:
    """Normalize NARA Catalog v2 / S3 date structures (`inclusiveDates`, `coverageDates`,
    `productionDates`, or date strings) into a valid ISO 8601-2:2019 EDTF string.
    """
    if record is None:
        return None
    if isinstance(record, str):
        return _parse_single_date_atom(record)

    # Check direct EDTF / date fields
    for direct_key in ("reported_edtf", "edtf", "date", "logicalDate", "productionDate"):
        if record.get(direct_key) is not None:
            parsed = _parse_single_date_atom(record[direct_key])
            if parsed is not None:
                return parsed

    # Check NARA `inclusiveDates` / `coverageDates` structures (either top-level or nested under `record`)
    inner = record.get("record") if isinstance(record.get("record"), Mapping) else record
    assert isinstance(inner, Mapping)

    inc = inner.get("inclusiveDates")
    if isinstance(inc, Mapping):
        start_s = _parse_single_date_atom(inc.get("inclusiveStartDate"))
        end_s = _parse_single_date_atom(inc.get("inclusiveEndDate"))
        if start_s and end_s:
            if start_s == end_s:
                return start_s
            cand = f"{start_s}/{end_s}"
            try:
                parse_edtf(cand)
                return cand
            except EDTFParseError:
                return start_s
        if start_s or end_s:
            return start_s or end_s

    for arr_key in ("coverageDates", "productionDates", "broadcastDates"):
        arr = inner.get(arr_key)
        if isinstance(arr, (list, tuple)) and arr:
            atoms = [a for item in arr if (a := _parse_single_date_atom(item)) is not None]
            if atoms:
                if len(atoms) == 1:
                    return atoms[0]
                years = sorted(
                    {int(m.group(1)) for atom in atoms for m in _YEAR_RE.finditer(atom)}
                )
                if years:
                    cand = (
                        f"{years[0]:04d}"
                        if len(years) == 1
                        else f"{years[0]:04d}/{years[-1]:04d}"
                    )
                    parse_edtf(cand)
                    return cand

    return None


def extract_nara_record_group(record: Mapping[str, Any]) -> NaraRecordGroupInfo | None:
    """Extract Record Group metadata (e.g., RG 210 WRA, RG 85 INS, RG 60 DOJ, RG 75 BIA)."""
    inner = record.get("record") if isinstance(record.get("record"), Mapping) else record
    assert isinstance(inner, Mapping)

    rg_num: str | None = None
    rg_title_override: str | None = None
    agency_override: str | None = None

    raw_rg = (
        inner.get("recordGroupNumber")
        or inner.get("record_group_number")
        or inner.get("record_group")
        or record.get("record_group")
    )
    if raw_rg is not None:
        raw_str = str(raw_rg).strip()
        if raw_str.isdigit():
            rg_num = str(int(raw_str))
        else:
            m_rg = _RG_NUMBER_RE.search(raw_str)
            if m_rg:
                rg_num = str(int(m_rg.group(1)))

    ancestors = inner.get("ancestors")
    if isinstance(ancestors, (list, tuple)):
        for anc in ancestors:
            if not isinstance(anc, Mapping):
                continue
            level = str(anc.get("levelOfDescription") or anc.get("level") or "").lower()
            if "record group" in level or anc.get("recordGroupNumber") is not None:
                cand_num = anc.get("recordGroupNumber")
                if cand_num is not None and str(cand_num).strip().isdigit():
                    rg_num = rg_num or str(int(str(cand_num).strip()))
                title_val = anc.get("title")
                if isinstance(title_val, str) and title_val.strip():
                    rg_title_override = rg_title_override or title_val.strip()
                creators = _flatten_strings(anc.get("creators"))
                if creators:
                    agency_override = agency_override or creators[0].strip()

    if rg_num is None:
        search_surface = " | ".join(
            _flatten_strings(inner.get("title"))
            + _flatten_strings(inner.get("parentRecordGroup"))
            + _flatten_strings(record.get("series_title"))
        )
        m_surf = _RG_NUMBER_RE.search(search_surface)
        if m_surf:
            rg_num = str(int(m_surf.group(1)))

    if rg_num is None:
        return None

    catalog_entry = NARA_RECORD_GROUP_CATALOG.get(rg_num, {})
    return NaraRecordGroupInfo(
        record_group_number=rg_num,
        record_group_code=f"RG {rg_num}",
        record_group_title=(
            rg_title_override
            or catalog_entry.get("title")
            or f"National Archives Record Group {rg_num}"
        ),
        creating_agency=agency_override or catalog_entry.get("agency"),
    )


def is_public_domain_nara_record(record: Mapping[str, Any]) -> bool:
    """Verify NARA `useRestriction` and `accessRestriction` confirm unrestricted Public Domain status."""
    inner = record.get("record") if isinstance(record.get("record"), Mapping) else record
    assert isinstance(inner, Mapping)

    restriction_strings = (
        _flatten_strings(inner.get("useRestriction"))
        + _flatten_strings(inner.get("use_restriction"))
        + _flatten_strings(inner.get("accessRestriction"))
        + _flatten_strings(inner.get("access_restriction"))
        + _flatten_strings(inner.get("rights"))
        + _flatten_strings(record.get("useRestriction"))
        + _flatten_strings(record.get("accessRestriction"))
    )
    combined = " | ".join(restriction_strings).lower()

    if any(marker in combined for marker in _NARA_RESTRICTED_USE_MARKERS):
        return False

    # Federal records in numbered Record Groups default to 17 U.S.C. § 105 Public Domain unless
    # donated personal/corporate papers carry an explicit useRestriction or missing clearance.
    collection_id = inner.get("collectionIdentifier") or record.get("collectionIdentifier")
    has_unrestricted = any(marker in combined for marker in _NARA_UNRESTRICTED_USE_MARKERS)

    if collection_id is not None and not has_unrestricted:
        # Donated collections outside federal Record Groups require explicit unrestricted status
        return False

    return not combined.strip() or has_unrestricted


class NaraArchivalAdapter:
    """Verified adapter for NARA keyless AWS S3 bulk JSON manifests & Catalog API v2."""

    adapter_name: str = "nara_catalog"
    CATALOG_SEARCH_URL: str = "https://catalog.archives.gov/api/v2/records/search"
    CATALOG_RECORD_BASE_URL: str = "https://catalog.archives.gov/id"
    S3_BULK_BASE_URL: str = "https://s3.amazonaws.com/NARAprodstorage"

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
        self._client = client or httpx.Client(
            timeout=self._timeout,
            follow_redirects=True,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=settings.nara_max_rpm,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _get_json(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        require_api_key_header: bool = False,
    ) -> Any:
        assert_domain_permitted(url)
        self.rate_limiter.acquire()
        headers: dict[str, str] = {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }
        if self._api_key:
            headers["x-api-key"] = self._api_key
        elif require_api_key_header:
            raise ArchivalUpstreamError(
                "NARA Catalog REST API v2 requires an `x-api-key` credential; use keyless "
                "AWS S3 bulk manifests (`s3://NARAprodstorage`) or configure `api_key`."
            )

        response = self._client.get(url, params=params, headers=headers)
        if response.status_code in {401, 403, 429}:
            raise ArchivalUpstreamError(
                f"NARA endpoint returned HTTP {response.status_code}; halting cleanly."
            )
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError(
                "NARA Catalog endpoint returned SPA HTML fallback instead of JSON "
                "(missing `x-api-key` or upstream gateway challenge); halting cleanly."
            )
        response.raise_for_status()
        return response.json()

    def record_to_bundle(self, record: Mapping[str, Any]) -> IngestedSourceBundle:
        """Convert a verified Public Domain NARA record dictionary into an `IngestedSourceBundle`."""
        if not is_public_domain_nara_record(record):
            raise RestrictedSourcePolicyError(
                "NARA record failed `useRestriction` / `accessRestriction` Public Domain gate."
            )

        inner = record.get("record") if isinstance(record.get("record"), Mapping) else record
        assert isinstance(inner, Mapping)

        na_id_raw = inner.get("naId") or record.get("naId") or record.get("na_id")
        explicit_uri = str(record.get("uri") or record.get("url") or "").strip()
        if explicit_uri:
            canonical_uri = explicit_uri
        elif na_id_raw is not None and str(na_id_raw).strip():
            canonical_uri = f"{self.CATALOG_RECORD_BASE_URL}/{str(na_id_raw).strip()}"
        else:
            raise ArchivalUpstreamError("NARA archival record missing `naId` and canonical `uri`.")
        assert_domain_permitted(canonical_uri)

        title_vals = _flatten_strings(inner.get("title") or record.get("title"))
        title = title_vals[0].strip() if title_vals else f"NARA Archival Record ({canonical_uri})"

        rg_info = extract_nara_record_group(record)
        reported_edtf = normalize_nara_edtf(record)

        text_parts = (
            _flatten_strings(inner.get("scopeAndContentNote"))
            + _flatten_strings(inner.get("extractedText"))
            + _flatten_strings(record.get("raw_text"))
            + _flatten_strings(record.get("transcription"))
            + _flatten_strings(record.get("description"))
        )
        raw_text = "\n\n".join(p.strip() for p in text_parts if p.strip()) or title

        gen_types = " ".join(
            _flatten_strings(inner.get("generalRecordsTypeArray"))
            + _flatten_strings(record.get("source_type"))
        ).lower()
        if "treaty" in gen_types or (rg_info and rg_info.record_group_number == "11" and "treaty" in title.lower()):
            source_type = "TREATY"
        elif "statute" in gen_types:
            source_type = "STATUTE"
        else:
            source_type = "ARCHIVAL_DOCUMENT"

        meta: dict[str, Any] = {
            "adapter": self.adapter_name,
            "na_id": str(na_id_raw).strip() if na_id_raw is not None else None,
        }
        if rg_info is not None:
            meta["record_group"] = rg_info.record_group_code
            meta["record_group_number"] = rg_info.record_group_number
            meta["record_group_title"] = rg_info.record_group_title
            meta["creating_agency"] = rg_info.creating_agency

        for iiif_key in ("iiif_canvas_uri", "iiif_xywh"):
            if record.get(iiif_key):
                meta[iiif_key] = record[iiif_key]

        return IngestedSourceBundle(
            uri=canonical_uri,
            title=title,
            source_type=source_type,
            raw_bytes=canonical_json_bytes(dict(record)),
            raw_text=raw_text,
            holding_institution="National Archives and Records Administration (NARA)",
            reported_edtf=reported_edtf,
            copyright_status_uri=NO_COPYRIGHT_US_URI,
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
            metadata=meta,
        )

    def parse_bulk_records(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        skip_restricted: bool = True,
    ) -> list[IngestedSourceBundle]:
        """Parse keyless AWS S3 bulk JSON manifest entries into verified Public Domain bundles."""
        bundles: list[IngestedSourceBundle] = []
        for rec in records:
            if not is_public_domain_nara_record(rec):
                if skip_restricted:
                    continue
                raise RestrictedSourcePolicyError(
                    "Restricted NARA record encountered in bulk manifest with skip_restricted=False."
                )
            bundles.append(self.record_to_bundle(rec))
        return bundles

    def fetch_s3_bulk_manifest(self, manifest_url: str) -> list[IngestedSourceBundle]:
        """Fetch a keyless Tier-1 NARA AWS S3 JSON export file and parse Public Domain bundles."""
        payload = self._get_json(manifest_url, require_api_key_header=False)
        if isinstance(payload, list):
            raw_list = [r for r in payload if isinstance(r, Mapping)]
        elif isinstance(payload, Mapping):
            items = payload.get("records") or payload.get("hits") or payload.get("data") or []
            raw_list = [r for r in items if isinstance(r, Mapping)] if isinstance(items, list) else [payload]
        else:
            raise ArchivalUpstreamError("Unexpected JSON structure in NARA S3 bulk manifest.")
        return self.parse_bulk_records(raw_list, skip_restricted=True)

    def search_catalog(
        self,
        query: str,
        *,
        record_group: str | int | None = None,
        limit: int = 10,
    ) -> list[IngestedSourceBundle]:
        """Query rate-limited NARA Catalog API v2 (`catalog.archives.gov/api/v2/records/search`)."""
        params: dict[str, str] = {
            "q": query.strip(),
            "limit": str(max(1, min(limit, 100))),
        }
        if record_group is not None:
            rg_clean = re.sub(r"[^0-9]", "", str(record_group))
            if rg_clean:
                params["recordGroupNumber"] = rg_clean

        payload = self._get_json(
            self.CATALOG_SEARCH_URL,
            params=params,
            require_api_key_header=True,
        )
        if not isinstance(payload, Mapping):
            raise ArchivalUpstreamError("Expected JSON object from NARA Catalog API v2.")

        body = payload.get("body") if isinstance(payload.get("body"), Mapping) else payload
        assert isinstance(body, Mapping)
        hits_container = body.get("hits")
        if isinstance(hits_container, Mapping) and isinstance(hits_container.get("hits"), list):
            raw_hits = hits_container["hits"]
        elif isinstance(body.get("results"), list):
            raw_hits = body["results"]
        else:
            raw_hits = []

        cleaned_records: list[Mapping[str, Any]] = []
        for entry in raw_hits:
            if not isinstance(entry, Mapping):
                continue
            src_doc = entry.get("_source") if isinstance(entry.get("_source"), Mapping) else entry
            assert isinstance(src_doc, Mapping)
            cleaned_records.append(src_doc)
        return self.parse_bulk_records(cleaned_records, skip_restricted=True)

    def fetch_bundles(self, query: str, *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        return self.search_catalog(query, limit=limit)

    def ingest_records(
        self,
        session: Session,
        cas: ContentAddressedStore,
        records: Sequence[Mapping[str, Any]],
    ) -> list[SourceArtifact]:
        """Persist verified Public Domain NARA records into CAS + Kernel."""
        bundles = self.parse_bulk_records(records, skip_restricted=False)
        return [persist_source_artifact(session, cas, b) for b in bundles]


class FederalStatutoryAdapter:
    """Verified Tier-1 adapter for Federal Register API v1 and U.S. Statutes at Large citations."""

    adapter_name: str = "federal_statutory"
    FEDERAL_REGISTER_API_URL: str = "https://www.federalregister.gov/api/v1/documents.json"
    GOVINFO_STATUTE_BASE_URL: str = "https://www.govinfo.gov/content/pkg"

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
    ) -> None:
        settings = get_settings()
        self._owns_client = client is None
        self._user_agent = user_agent or settings.user_agent
        self._timeout = (
            settings.http_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        self._client = client or httpx.Client(
            timeout=self._timeout,
            follow_redirects=True,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=20,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    @classmethod
    def format_statutes_at_large_uri(cls, volume: int, page: int) -> str:
        """Build canonical GovInfo U.S. Statutes at Large package URI (`{vol} Stat. {page}`)."""
        if volume < 1 or page < 1:
            raise ValueError(f"Statutes at Large volume ({volume}) and page ({page}) must be >= 1.")
        return f"{cls.GOVINFO_STATUTE_BASE_URL}/STATUTE-{volume}/pdf/STATUTE-{volume}-Pg{page}.pdf"

    def build_statutes_at_large_bundle(
        self,
        *,
        volume: int,
        page: int,
        title: str,
        enacted_edtf: str,
        verbatim_text: str,
        public_law: str | None = None,
        usc_citation: str | None = None,
        is_treaty: bool = False,
    ) -> IngestedSourceBundle:
        """Construct a verified Public Domain `IngestedSourceBundle` for a U.S. Statute or Treaty."""
        parse_edtf(enacted_edtf)
        uri = self.format_statutes_at_large_uri(volume, page)
        assert_domain_permitted(uri)
        citation = f"{volume} Stat. {page}"
        payload = {
            "citation": citation,
            "volume": volume,
            "page": page,
            "title": title,
            "enacted_edtf": enacted_edtf,
            "public_law": public_law,
            "usc_citation": usc_citation,
            "verbatim_text": verbatim_text,
        }
        return IngestedSourceBundle(
            uri=uri,
            title=title,
            source_type="TREATY" if is_treaty else "STATUTE",
            raw_bytes=canonical_json_bytes(payload),
            raw_text=verbatim_text,
            holding_institution="U.S. Government Publishing Office (Statutes at Large)",
            reported_edtf=enacted_edtf,
            copyright_status_uri=NO_COPYRIGHT_US_URI,
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
            metadata={
                "adapter": self.adapter_name,
                "statutes_at_large_citation": citation,
                "public_law": public_law,
                "usc_citation": usc_citation,
            },
        )

    def search_federal_register(
        self,
        query: str,
        *,
        limit: int = 10,
    ) -> list[IngestedSourceBundle]:
        """Search keyless Tier-1 Federal Register API v1 (`federalregister.gov/api/v1/`)."""
        assert_domain_permitted(self.FEDERAL_REGISTER_API_URL)
        self.rate_limiter.acquire()

        params: dict[str, str] = {
            "conditions[term]": query.strip(),
            "per_page": str(max(1, min(limit, 100))),
        }
        response = self._client.get(
            self.FEDERAL_REGISTER_API_URL,
            params=params,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        if response.status_code == 429:
            raise ArchivalUpstreamError("Federal Register API v1 returned HTTP 429.")
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError("Federal Register API v1 returned unexpected HTML.")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ArchivalUpstreamError("Expected JSON object from Federal Register API v1.")

        results = payload.get("results")
        if not isinstance(results, list):
            return []

        bundles: list[IngestedSourceBundle] = []
        for doc in results:
            if not isinstance(doc, Mapping):
                continue
            doc_num = str(doc.get("document_number") or "").strip()
            html_url = str(doc.get("html_url") or "").strip()
            uri = html_url or (
                f"https://www.federalregister.gov/d/{doc_num}" if doc_num else ""
            )
            if not uri:
                continue
            assert_domain_permitted(uri)
            title = str(doc.get("title") or uri).strip()
            pub_date = _parse_single_date_atom(
                doc.get("publication_date") or doc.get("signing_date")
            )
            abstract = str(
                doc.get("body_html_url_text")
                or doc.get("excerpts")
                or doc.get("abstract")
                or title
            ).strip()
            bundles.append(
                IngestedSourceBundle(
                    uri=uri,
                    title=title,
                    source_type="FEDERAL_REGISTER",
                    raw_bytes=canonical_json_bytes(dict(doc)),
                    raw_text=abstract,
                    holding_institution="Office of the Federal Register (NARA)",
                    reported_edtf=pub_date,
                    copyright_status_uri=NO_COPYRIGHT_US_URI,
                    risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
                    metadata={
                        "adapter": self.adapter_name,
                        "document_number": doc_num or None,
                        "citation": doc.get("citation"),
                        "type": doc.get("type"),
                    },
                )
            )
        return bundles

    def fetch_bundles(self, query: str, *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        return self.search_federal_register(query, limit=limit)


def is_permitted_appellate_precedential_record(
    record: Mapping[str, Any],
) -> tuple[bool, str]:
    """Enforce DATA_SOURCE_AUDIT.md Section 3.1 Appellate vs. Trial-Docket Privacy Filter.

    Allows published appellate & precedential opinions (100% Public Domain under the Government
    Edicts Doctrine, *Georgia v. Public.Resource.Org*, 590 U.S. 255 [2020]) while rejecting raw
    modern RECAP PACER trial-docket filings that may contain unredacted living-witness PII.
    """
    if bool(record.get("is_recap_trial_filing", False)) or bool(record.get("is_pacer_docket", False)):
        return (
            False,
            "Record flagged as raw RECAP / PACER trial-docket filing; blocked under living-witness PII filter.",
        )

    rec_type = str(record.get("record_type") or record.get("object_type") or "").strip().lower()
    if rec_type in _RECAP_TRIAL_DOCKET_TYPES:
        return (
            False,
            f"CourtListener record_type={rec_type!r} is a RECAP/PACER trial-docket artifact rather than a judicial opinion.",
        )

    if "recap_documents" in record or "docket_entries" in record or "pacer_doc_id" in record:
        return (
            False,
            "CourtListener payload contains raw PACER/RECAP docket entries or attachments; blocked to protect living-witness PII.",
        )

    source_code = str(record.get("source") or "").strip().upper()
    if source_code in {"R", "RECAP", "PACER"}:
        return (
            False,
            f"CourtListener cluster source={source_code!r} originates from RECAP PACER trial dockets.",
        )

    uri_surface = str(record.get("absolute_url") or record.get("uri") or record.get("resource_uri") or "").lower()
    if "/docket/" in uri_surface or "/recap/" in uri_surface or "/docket-entries/" in uri_surface:
        return (
            False,
            f"CourtListener URI {uri_surface!r} targets a trial docket rather than a published opinion cluster.",
        )

    prec_status = str(
        record.get("precedential_status")
        or record.get("status")
        or ""
    ).strip().lower()
    if prec_status in _REJECTED_NONPRECEDENTIAL_TRIAL_STATUSES:
        return (
            False,
            f"CourtListener precedential_status={prec_status!r} rejected by appellate/precedential privacy filter.",
        )

    if prec_status and prec_status not in _PERMITTED_PRECEDENTIAL_STATUSES:
        return (
            False,
            f"CourtListener opinion carries non-precedential status {prec_status!r}; automated ingestion requires published/precedential status.",
        )

    return (
        True,
        "Verified published/precedential judicial opinion under Government Edicts Doctrine.",
    )


class CourtListenerLandmarkAdapter:
    """Verified adapter for CourtListener Public Domain judicial opinions (S3 Bulk + REST v4).

    Enforces `courtlistener_max_rpm=4` (safely below Free Law Project's May 2026 5 req/min quota)
    and strictly enforces the Appellate vs. Trial-Docket Privacy Filter.
    """

    adapter_name: str = "courtlistener_landmarks"
    S3_BULK_BASE_URL: str = "https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/bulk-data"
    REST_V4_SEARCH_URL: str = "https://www.courtlistener.com/api/rest/v4/search/"

    def __init__(
        self,
        *,
        api_token: str | None = None,
        client: httpx.Client | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
    ) -> None:
        settings = get_settings()
        self._api_token = api_token
        self._owns_client = client is None
        self._user_agent = user_agent or settings.user_agent
        self._timeout = (
            settings.http_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        self._client = client or httpx.Client(
            timeout=self._timeout,
            follow_redirects=True,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=settings.courtlistener_max_rpm,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def opinion_to_bundle(self, record: Mapping[str, Any]) -> IngestedSourceBundle:
        """Validate Appellate vs. Trial-Docket Privacy Filter and normalize opinion into bundle."""
        permitted, reason = is_permitted_appellate_precedential_record(record)
        if not permitted:
            raise CourtListenerPrivacyFilterError(reason)

        cluster_id = record.get("cluster_id") or record.get("id")
        abs_url = str(record.get("absolute_url") or "").strip()
        explicit_uri = str(record.get("uri") or record.get("download_url") or "").strip()

        if explicit_uri.startswith(("https://", "http://")):
            canonical_uri = explicit_uri.replace("http://", "https://")
        elif abs_url:
            rel = abs_url if abs_url.startswith("/") else f"/{abs_url}"
            canonical_uri = f"https://www.courtlistener.com{rel}"
        elif cluster_id is not None:
            canonical_uri = f"https://www.courtlistener.com/opinion/{cluster_id}/"
        else:
            raise ArchivalUpstreamError("CourtListener opinion record missing `id` and `uri`.")
        assert_domain_permitted(canonical_uri)

        case_name = str(
            record.get("caseName")
            or record.get("case_name")
            or record.get("case_name_full")
            or canonical_uri
        ).strip()
        citations = _flatten_strings(record.get("citation") or record.get("citations"))
        cite_str = citations[0].strip() if citations else ""
        date_filed = _parse_single_date_atom(
            record.get("dateFiled") or record.get("date_filed") or record.get("date")
        )

        title = case_name
        if cite_str and cite_str not in title:
            title = f"{title}, {cite_str}"
        if date_filed and date_filed[:4] not in title:
            title = f"{title} ({date_filed[:4]})"

        raw_text = str(
            record.get("plain_text")
            or record.get("opinion_text")
            or record.get("syllabus")
            or record.get("snippet")
            or title
        ).strip()
        court_id = str(record.get("court_id") or record.get("court") or "U.S. Appellate Court").strip()

        return IngestedSourceBundle(
            uri=canonical_uri,
            title=title,
            source_type="COURT_OPINION",
            raw_bytes=canonical_json_bytes(dict(record)),
            raw_text=raw_text,
            holding_institution=f"Free Law Project / CourtListener ({court_id})",
            reported_edtf=date_filed,
            copyright_status_uri=PUBLIC_DOMAIN_MARK_URI,
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
            metadata={
                "adapter": self.adapter_name,
                "court_id": court_id,
                "citations": citations,
                "precedential_status": str(
                    record.get("precedential_status") or "Published"
                ),
                "government_edicts_doctrine": True,
                "privacy_filter_audit": reason,
            },
        )

    def parse_bulk_opinions(
        self,
        records: Sequence[Mapping[str, Any]] | str,
        *,
        reject_on_trial_docket: bool = False,
    ) -> list[IngestedSourceBundle]:
        """Parse keyless S3 bulk JSON/JSONL opinion snapshots, enforcing the trial-docket filter."""
        parsed_dicts: list[Mapping[str, Any]] = []
        if isinstance(records, str):
            for raw_line in records.splitlines():
                stripped = raw_line.strip()
                if not stripped:
                    continue
                obj = json.loads(stripped)
                if isinstance(obj, Mapping):
                    parsed_dicts.append(obj)
        else:
            parsed_dicts = list(records)

        bundles: list[IngestedSourceBundle] = []
        for rec in parsed_dicts:
            permitted, reason = is_permitted_appellate_precedential_record(rec)
            if not permitted:
                if reject_on_trial_docket:
                    raise CourtListenerPrivacyFilterError(reason)
                continue
            bundles.append(self.opinion_to_bundle(rec))
        return bundles

    def search_rest_v4(
        self,
        query: str,
        *,
        limit: int = 10,
    ) -> list[IngestedSourceBundle]:
        """Execute low-volume authenticated REST v4 opinion search (`type=o`, `stat_Published=on`)
        capped at `courtlistener_max_rpm=4`.
        """
        assert_domain_permitted(self.REST_V4_SEARCH_URL)
        self.rate_limiter.acquire()

        headers: dict[str, str] = {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }
        if self._api_token:
            headers["Authorization"] = f"Token {self._api_token}"

        params: dict[str, str] = {
            "q": query.strip(),
            "type": "o",  # Strictly judicial opinions ('o'), NEVER RECAP trial dockets ('r')!
            "stat_Published": "on",
            "page_size": str(max(1, min(limit, 20))),
        }
        response = self._client.get(self.REST_V4_SEARCH_URL, params=params, headers=headers)
        if response.status_code == 401:
            raise ArchivalUpstreamError(
                "CourtListener REST v4 returned HTTP 401 (anonymous access gated since May 2026); "
                "use keyless AWS S3 bulk snapshots or supply `api_token`."
            )
        if response.status_code == 429:
            raise ArchivalUpstreamError(
                "CourtListener REST v4 returned HTTP 429 quota limit (5 req/min, 125 req/day)."
            )
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError("CourtListener REST v4 returned HTML instead of JSON.")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ArchivalUpstreamError("Expected JSON object from CourtListener REST v4.")

        results = payload.get("results")
        if not isinstance(results, list):
            return []

        raw_records = [r for r in results if isinstance(r, Mapping)]
        return self.parse_bulk_opinions(raw_records, reject_on_trial_docket=False)

    def fetch_bundles(self, query: str, *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        return self.search_rest_v4(query, limit=limit)

    def ingest_opinions(
        self,
        session: Session,
        cas: ContentAddressedStore,
        records: Sequence[Mapping[str, Any]],
    ) -> list[SourceArtifact]:
        """Validate every record against the Appellate Privacy Filter and persist to CAS + Kernel."""
        bundles = self.parse_bulk_opinions(records, reject_on_trial_docket=True)
        return [persist_source_artifact(session, cas, b) for b in bundles]
