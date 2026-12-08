"""Verified Library of Congress & Chronicling America Public Domain JSON Adapter."""

from __future__ import annotations

import re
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

_YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20\d{2})\b")
_YEAR_RANGE_RE = re.compile(r"^\s*(\d{4})\s*-\s*(\d{4})\s*$")

_RESTRICTED_RIGHTS_MARKERS: tuple[str, ...] = (
    "in copyright",
    "rightsstatements.org/vocab/inc",
    "copyright restricted",
    "all rights reserved",
    "permission required",
)

_PUBLIC_DOMAIN_OR_USGOV_MARKERS: tuple[str, ...] = (
    "public domain",
    "noc-us",
    "rightsstatements.org/vocab/noc-us",
    "no known restrictions",
    "no known copyright",
    "not in copyright",
    "17 u.s.c.",
    "united states government",
    "u.s. government",
    "federal government",
    "war relocation authority",
    "statutes at large",
    "japanese-american-internment-camp-newspapers",
    "chronicling america",
)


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
    if isinstance(value, dict):
        out = []
        for v in value.values():
            out.extend(_flatten_strings(v))
        return out
    return [str(value)]


def extract_loc_years(item: dict[str, Any]) -> list[int]:
    """Extract all 4-digit publication years referenced in a LoC JSON item's date fields."""
    candidates: list[str] = []
    for key in ("date", "dates", "created_published"):
        candidates.extend(_flatten_strings(item.get(key)))
    years = {int(m.group(1)) for text in candidates for m in _YEAR_RE.finditer(text)}
    return sorted(years)


def normalize_loc_edtf(raw_date: Any) -> str | None:
    """Normalize a Library of Congress `date` value into a valid ISO 8601-2:2019 EDTF string."""
    strings = _flatten_strings(raw_date)
    if not strings:
        return None
    primary = strings[0].strip()
    if not primary:
        return None

    # Convert "1942-1945" year ranges (which look like YYYY-MM if 2 digits, or invalid atom if 4 digits)
    range_match = _YEAR_RANGE_RE.match(primary)
    if range_match:
        candidate = f"{range_match.group(1)}/{range_match.group(2)}"
        parse_edtf(candidate)
        return candidate

    try:
        parse_edtf(primary)
        return primary
    except EDTFParseError:
        years = [int(m.group(1)) for m in _YEAR_RE.finditer(primary)]
        if not years:
            return None
        fallback = f"{years[0]:04d}" if len(years) == 1 else f"{min(years):04d}/{max(years):04d}"
        parse_edtf(fallback)
        return fallback


def is_public_domain_loc_item(
    item: dict[str, Any],
    *,
    public_domain_cutoff_year: int = 1930,
) -> bool:
    """Verify `access_restricted == False` and pre-1931 or US-Government Public Domain status."""
    if bool(item.get("access_restricted", False)):
        return False

    rights_texts = " | ".join(
        _flatten_strings(item.get("rights"))
        + _flatten_strings(item.get("rights_advisory"))
        + _flatten_strings(item.get("rights_information"))
        + _flatten_strings(item.get("access_advisory"))
    ).lower()

    if any(marker in rights_texts for marker in _RESTRICTED_RIGHTS_MARKERS):
        return False

    context_texts = " | ".join(
        [rights_texts]
        + _flatten_strings(item.get("partof"))
        + _flatten_strings(item.get("contributor"))
    ).lower()
    has_pd_or_usgov_marker = any(
        marker in context_texts for marker in _PUBLIC_DOMAIN_OR_USGOV_MARKERS
    )

    years = extract_loc_years(item)
    if years and max(years) <= public_domain_cutoff_year:
        return True

    return has_pd_or_usgov_marker


class LibraryOfCongressAdapter:
    """Verified Tier-1 adapter for `loc.gov` JSON & Chronicling America Public Domain items."""

    adapter_name: str = "library_of_congress"
    SEARCH_URL: str = "https://www.loc.gov/search/"
    NEWSPAPERS_URL: str = "https://www.loc.gov/newspapers/"
    COLLECTIONS_URL: str = "https://www.loc.gov/collections"
    ITEM_BASE_URL: str = "https://www.loc.gov/item"
    NO_COPYRIGHT_US_URI: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"
    PUBLIC_DOMAIN_CUTOFF_YEAR: int = 1930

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
            max_requests=settings.loc_max_rpm,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _get_json(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        assert_domain_permitted(url)
        self.rate_limiter.acquire()
        response = self._client.get(
            url,
            params=params,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        if response.status_code == 429:
            raise ArchivalUpstreamError(
                "Library of Congress JSON API returned HTTP 429; halting immediately to avoid IP ban."
            )
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError(
                "Library of Congress endpoint returned HTML instead of JSON; halting per anti-CAPTCHA policy."
            )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ArchivalUpstreamError("Expected JSON object from Library of Congress API.")
        return payload

    def _item_to_bundle(self, item: dict[str, Any]) -> IngestedSourceBundle:
        raw_uri = str(item.get("id") or item.get("url") or "").strip()
        if not raw_uri:
            raise ArchivalUpstreamError("Library of Congress item missing canonical `id` URI.")
        canonical_uri = raw_uri.replace("http://www.loc.gov/", "https://www.loc.gov/")
        assert_domain_permitted(canonical_uri)

        title_vals = _flatten_strings(item.get("title"))
        title = title_vals[0].strip() if title_vals else canonical_uri

        partof_str = " ".join(_flatten_strings(item.get("partof"))).lower()
        orig_formats = " ".join(_flatten_strings(item.get("original_format"))).lower()
        if "newspaper" in partof_str or "newspaper" in orig_formats:
            source_type = "NEWSPAPER"
        elif "legislation" in orig_formats or "statute" in partof_str:
            source_type = "STATUTE"
        else:
            source_type = "ARCHIVAL_DOCUMENT"

        text_parts = (
            _flatten_strings(item.get("fulltext"))
            + _flatten_strings(item.get("extract"))
            + _flatten_strings(item.get("description"))
        )
        raw_text = "\n\n".join(part.strip() for part in text_parts if part.strip()) or None
        reported_edtf = normalize_loc_edtf(item.get("date") or item.get("dates"))

        langs = _flatten_strings(item.get("language"))
        lang_code = "en"
        if langs:
            first_lang = langs[0].strip().lower()
            if first_lang in {"english", "eng", "en"}:
                lang_code = "en"
            elif first_lang in {"japanese", "jpn", "ja"}:
                lang_code = "ja"
            elif first_lang in {"chinese", "zho", "chi", "zh"}:
                lang_code = "zh"
            elif first_lang in {"spanish", "spa", "es"}:
                lang_code = "es"
            else:
                lang_code = first_lang[:8]

        image_urls = _flatten_strings(item.get("image_url"))
        iiif_canvas_uri = next(
            (u for u in image_urls if "tile.loc.gov/image-services/iiif/" in u),
            None,
        )

        raw_bytes = canonical_json_bytes(item)
        return IngestedSourceBundle(
            uri=canonical_uri,
            title=title,
            source_type=source_type,
            raw_bytes=raw_bytes,
            raw_text=raw_text,
            holding_institution="Library of Congress",
            reported_edtf=reported_edtf,
            copyright_status_uri=self.NO_COPYRIGHT_US_URI,
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
            language_code=lang_code,
            metadata={
                "adapter": self.adapter_name,
                "loc_locations": _flatten_strings(item.get("location")),
                "loc_subjects": _flatten_strings(item.get("subject")),
                "loc_partof": _flatten_strings(item.get("partof")),
                "iiif_service_uri": iiif_canvas_uri,
            },
        )

    def search(
        self,
        query: str = "",
        *,
        dates: str | None = None,
        collection: str | None = None,
        newspapers_only: bool = False,
        count: int = 25,
    ) -> list[IngestedSourceBundle]:
        """Search `loc.gov` with `fo=json&at=results,pagination` and filter to verified Public Domain."""
        if collection:
            slug = collection.strip("/")
            url = f"{self.COLLECTIONS_URL}/{slug}/"
        elif newspapers_only:
            url = self.NEWSPAPERS_URL
        else:
            url = self.SEARCH_URL

        params: dict[str, str] = {
            "fo": "json",
            "at": "results,pagination",
            "c": str(max(1, min(count, 500))),
        }
        if query.strip():
            params["q"] = query.strip()
        if dates:
            params["dates"] = dates

        payload = self._get_json(url, params=params)
        raw_items = payload.get("results")
        if not isinstance(raw_items, list):
            raw_items = payload.get("sample", [])
        if not isinstance(raw_items, list):
            return []

        bundles: list[IngestedSourceBundle] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            if not is_public_domain_loc_item(
                entry,
                public_domain_cutoff_year=self.PUBLIC_DOMAIN_CUTOFF_YEAR,
            ):
                continue
            bundles.append(self._item_to_bundle(entry))
        return bundles

    def fetch_item(self, item_url_or_id: str) -> IngestedSourceBundle:
        """Fetch a single LoC item JSON and enforce `access_restricted == False` + NoC-US check."""
        target = item_url_or_id.strip()
        if target.startswith("http://") or target.startswith("https://"):
            url = target.replace("http://www.loc.gov/", "https://www.loc.gov/")
        else:
            slug = target.strip("/")
            url = f"{self.ITEM_BASE_URL}/{slug}/"

        payload = self._get_json(url, params={"fo": "json", "at": "item,resources"})
        item_obj = payload.get("item") if isinstance(payload.get("item"), dict) else payload
        if not isinstance(item_obj, dict):
            raise ArchivalUpstreamError(f"Malformed item payload from {url}")

        if not is_public_domain_loc_item(
            item_obj,
            public_domain_cutoff_year=self.PUBLIC_DOMAIN_CUTOFF_YEAR,
        ):
            raise RestrictedSourcePolicyError(
                f"Library of Congress item {url!r} failed Public Domain / access_restricted gate."
            )
        if "id" not in item_obj and "url" not in item_obj:
            item_obj = {**item_obj, "id": url}
        return self._item_to_bundle(item_obj)

    def fetch_bundles(self, query: str, *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        return self.search(query, count=limit)

    def ingest_search(
        self,
        session: Session,
        cas: ContentAddressedStore,
        query: str,
        *,
        dates: str | None = None,
        collection: str | None = None,
        limit: int = 10,
    ) -> list[SourceArtifact]:
        """Fetch verified Public Domain LoC bundles and persist them into CAS + Kernel."""
        bundles = self.search(query, dates=dates, collection=collection, count=limit)
        return [persist_source_artifact(session, cas, b) for b in bundles]
