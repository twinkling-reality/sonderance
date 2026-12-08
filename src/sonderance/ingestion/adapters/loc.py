"""Verified Library of Congress & Chronicling America Public Domain JSON Adapter."""

from __future__ import annotations

import dataclasses
import math
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast, overload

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
from sonderance.kernel.ids import canonical_json_bytes, new_uuid7, synthetic_uuid
from sonderance.kernel.models import SourceArtifact

_YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20\d{2})\b")
_YEAR_RANGE_RE = re.compile(r"^\s*(\d{4})\s*-\s*(\d{4})\s*$")
_CHRONICLING_PATH_RE = re.compile(
    r"lccn/(?P<lccn>[a-z0-9]+)/"
    r"(?P<date>\d{4}-\d{2}-\d{2})/"
    r"ed-(?P<ed>\d+)/"
    r"seq-(?P<seq>\d+)",
    re.IGNORECASE,
)
_XYWH_STR_RE = re.compile(
    r"^(?:xywh=)?(?:pixel:|px:)?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,"
    r"\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_IIIF_IMAGE_TAIL_RE = re.compile(
    r"/(?:full|pct:[^/]+|\d+,\d+,\d+,\d+)/(?:full|!\d+,\d+|\d+,\d*|pct:[^/]+)/\d+/"
    r"(?:default|color|gray|bitonal)\.(?:jpg|jpeg|png|tif|webp)$",
    re.IGNORECASE,
)
_ALTO_WC_ATTR_RE = re.compile(r'\bWC\s*=\s*["\']([0-9]+(?:\.[0-9]+)?)["\']', re.IGNORECASE)
_ALTO_BOX_TAG_RE = re.compile(
    r"<(?:TextBlock|TextLine|ComposedBlock|GraphicalElement|Illustration|String)\b[^>]*?"
    r'\bHPOS\s*=\s*["\'](-?\d+(?:\.\d+)?)["\'][^>]*?'
    r'\bVPOS\s*=\s*["\'](-?\d+(?:\.\d+)?)["\'][^>]*?'
    r'\bWIDTH\s*=\s*["\'](\d+(?:\.\d+)?)["\'][^>]*?'
    r'\bHEIGHT\s*=\s*["\'](\d+(?:\.\d+)?)["\']',
    re.IGNORECASE | re.DOTALL,
)
_ALTO_STRING_CONTENT_RE = re.compile(
    r'<String\b[^>]*?\bCONTENT\s*=\s*["\']([^"\']*)["\']',
    re.IGNORECASE,
)
_GARBLE_CHAR_RE = re.compile(r"[\ufffd~^|@#$_*\\<>`=\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_DIGIT_LETTER_GARBLE_RE = re.compile(
    r"\b(?!(?:\d+(?:st|nd|rd|th)|\d{4}s)\b)[A-Za-z]*\d+[A-Za-z]+[A-Za-z0-9]*\b",
    re.IGNORECASE,
)
_ILLEGIBLE_MARKER_RE = re.compile(
    r"(?:\[\s*(?:illegible|unreadable|\?+)\s*\]|\?{2,})",
    re.IGNORECASE,
)
_VOWEL_RE = re.compile(r"[aeiouyAEIOUY]")
_WIRE_HEADER_PREFIX_RE = re.compile(
    r"^\s*(?:\[[^\]]*(?:telegraph|wire|associated\s+press|united\s+press|dispatch|special)[^\]]*\]\s*"
    r"|\([^)]*(?:associated\s+press|united\s+press|ap|up|telegraph|wire)[^)]*\)\s*"
    r"|(?:by\s+(?:the\s+)?(?:associated\s+press|united\s+press|telegraph(?:\s+to\s+[^.—:\n]+)?)|"
    r"special\s+(?:overland\s+)?(?:dispatch|wire)(?:\s+to\s+[^.—:\n]+)?)\s*[.—:-]*\s*)+",
    re.IGNORECASE,
)
_DATELINE_PREFIX_RE = re.compile(
    r"^\s*[A-Z][A-Z\s.,'-]{2,40}?(?:,\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
    r"[a-z.]*\s+\d{1,2}(?:,\s*\d{4})?)?\s*[.—:-]+\s*"
)
_WIRE_MARKER_RE = re.compile(
    r"\b(?:associated\s+press|united\s+press|by\s+telegraph|special\s+overland\s+wire|"
    r"special\s+dispatch|press\s+association|syndicated\s+dispatch|wire\s+dispatch)\b",
    re.IGNORECASE,
)

DEFAULT_CHRONICLING_CANVAS_WIDTH: int = 2400
DEFAULT_CHRONICLING_CANVAS_HEIGHT: int = 3600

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


@dataclass(frozen=True, slots=True)
class LocIiifPageCoordinates:
    """Normalized IIIF 3.0 canvas URI and `xywh=x,y,w,h` region selector for a LoC page/crop."""

    iiif_canvas_uri: str | None
    iiif_xywh: str | None
    lccn: str | None = None
    issue_date: str | None = None
    edition: int | None = None
    page_sequence: int | None = None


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


def _opt_pos_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        ival = int(round(float(str(value).strip())))
    except (TypeError, ValueError):
        return None
    return ival if ival > 0 else None


def _normalize_iiif_canvas_uri(raw_uri: str) -> str:
    cleaned = raw_uri.strip().replace("http://", "https://")
    if cleaned.endswith("/info.json"):
        cleaned = cleaned[: -len("/info.json")]
    cleaned = _IIIF_IMAGE_TAIL_RE.sub("", cleaned)
    return cleaned


def extract_loc_iiif_page_coordinates(
    item_or_page: Mapping[str, Any],
    *,
    page_width: int | None = None,
    page_height: int | None = None,
) -> LocIiifPageCoordinates:
    """Extract IIIF 3.0 `iiif_canvas_uri` and `xywh=x,y,w,h` region selector from Chronicling
    America, ALTO XML, or Newspaper Navigator (`biglam/newspaper-navigator`) page metadata.
    """
    lccn_raw = item_or_page.get("lccn") or item_or_page.get("number_lccn")
    lccn_list = _flatten_strings(lccn_raw)
    lccn = lccn_list[0].strip().lower() if lccn_list and lccn_list[0].strip() else None

    date_raw = (
        item_or_page.get("pub_date")
        or item_or_page.get("issue_date")
        or item_or_page.get("date")
    )
    date_strs = _flatten_strings(date_raw)
    issue_date = date_strs[0].strip() if date_strs and date_strs[0].strip() else None
    if issue_date and len(issue_date) == 8 and issue_date.isdigit():
        issue_date = f"{issue_date[:4]}-{issue_date[4:6]}-{issue_date[6:8]}"

    edition = _opt_pos_int(
        item_or_page.get("edition") or item_or_page.get("ed") or item_or_page.get("edition_seq_num")
    )
    page_seq = _opt_pos_int(
        item_or_page.get("page_seq_num")
        or item_or_page.get("sequence")
        or item_or_page.get("seq")
        or item_or_page.get("page")
        or item_or_page.get("sp")
    )

    # Inspect URLs for Chronicling America `/lccn/<lccn>/<YYYY-MM-DD>/ed-<e>/seq-<s>`
    for url_key in ("url", "id", "page_url", "chronicling_america_url", "filepath"):
        for cand_str in _flatten_strings(item_or_page.get(url_key)):
            m_ca = _CHRONICLING_PATH_RE.search(cand_str)
            if m_ca:
                lccn = lccn or m_ca.group("lccn").lower()
                issue_date = issue_date or m_ca.group("date")
                edition = edition or int(m_ca.group("ed"))
                page_seq = page_seq or int(m_ca.group("seq"))
                break

    # 1. Resolve canonical IIIF 3.0 canvas / service URI
    canvas_uri: str | None = None
    for explicit_key in ("iiif_canvas_uri", "canvas_uri", "iiif_service_uri", "iiif_url"):
        vals = _flatten_strings(item_or_page.get(explicit_key))
        if vals and vals[0].strip():
            canvas_uri = _normalize_iiif_canvas_uri(vals[0])
            break

    if canvas_uri is None:
        image_urls = _flatten_strings(item_or_page.get("image_url")) + _flatten_strings(
            item_or_page.get("resources")
        )
        iiif_hit = next(
            (u for u in image_urls if "tile.loc.gov/image-services/iiif/" in u),
            None,
        )
        if iiif_hit is not None:
            canvas_uri = _normalize_iiif_canvas_uri(iiif_hit)

    if canvas_uri is None and lccn and issue_date:
        ed_num = edition or 1
        seq_num = page_seq or 1
        compact_date = issue_date.replace("-", "")
        canvas_uri = (
            f"https://tile.loc.gov/image-services/iiif/"
            f"service:ndnp:{lccn}:batch_{lccn}_{compact_date}:ed-{ed_num}:seq-{seq_num}"
        )

    # 2. Resolve pixel page dimensions & optional ALTO coordinate-space dimensions
    eff_w = (
        page_width
        or _opt_pos_int(item_or_page.get("page_width"))
        or _opt_pos_int(item_or_page.get("image_width"))
    )
    eff_h = (
        page_height
        or _opt_pos_int(item_or_page.get("page_height"))
        or _opt_pos_int(item_or_page.get("image_height"))
    )
    alto_w = _opt_pos_int(item_or_page.get("alto_page_width")) or _opt_pos_int(
        item_or_page.get("alto_width")
    )
    alto_h = _opt_pos_int(item_or_page.get("alto_page_height")) or _opt_pos_int(
        item_or_page.get("alto_height")
    )

    # 3. Extract region bounding box into integer `xywh=x,y,w,h`
    xywh_selector: str | None = None

    raw_xywh = item_or_page.get("iiif_xywh")
    if raw_xywh is None:
        raw_xywh = item_or_page.get("xywh")

    if isinstance(raw_xywh, str) and raw_xywh.strip():
        m_xy = _XYWH_STR_RE.match(raw_xywh.strip())
        if m_xy:
            x_i = max(0, int(round(float(m_xy.group(1)))))
            y_i = max(0, int(round(float(m_xy.group(2)))))
            w_i = max(1, int(round(float(m_xy.group(3)))))
            h_i = max(1, int(round(float(m_xy.group(4)))))
            xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"
    elif isinstance(raw_xywh, (list, tuple)) and len(raw_xywh) == 4:
        x_i = max(0, int(round(float(raw_xywh[0]))))
        y_i = max(0, int(round(float(raw_xywh[1]))))
        w_i = max(1, int(round(float(raw_xywh[2]))))
        h_i = max(1, int(round(float(raw_xywh[3]))))
        xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"

    # Check ALTO HPOS / VPOS / WIDTH / HEIGHT dictionary attributes
    if xywh_selector is None:
        ci_map = {str(k).upper(): v for k, v in item_or_page.items()}
        if all(k in ci_map and ci_map[k] is not None for k in ("HPOS", "VPOS", "WIDTH", "HEIGHT")):
            hx = float(ci_map["HPOS"])
            vy = float(ci_map["VPOS"])
            hw = float(ci_map["WIDTH"])
            vh = float(ci_map["HEIGHT"])
            scale_x = (eff_w / alto_w) if (eff_w and alto_w and alto_w > 0) else 1.0
            scale_y = (eff_h / alto_h) if (eff_h and alto_h and alto_h > 0) else 1.0
            x_i = max(0, int(round(hx * scale_x)))
            y_i = max(0, int(round(vy * scale_y)))
            w_i = max(1, int(round(hw * scale_x)))
            h_i = max(1, int(round(vh * scale_y)))
            xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"

    # Check embedded ALTO XML snippet (`<TextBlock HPOS=... VPOS=... WIDTH=... HEIGHT=...>`)
    if xywh_selector is None and isinstance(item_or_page.get("alto_xml"), str):
        m_alto = _ALTO_BOX_TAG_RE.search(str(item_or_page["alto_xml"]))
        if m_alto:
            scale_x = (eff_w / alto_w) if (eff_w and alto_w and alto_w > 0) else 1.0
            scale_y = (eff_h / alto_h) if (eff_h and alto_h and alto_h > 0) else 1.0
            x_i = max(0, int(round(float(m_alto.group(1)) * scale_x)))
            y_i = max(0, int(round(float(m_alto.group(2)) * scale_y)))
            w_i = max(1, int(round(float(m_alto.group(3)) * scale_x)))
            h_i = max(1, int(round(float(m_alto.group(4)) * scale_y)))
            xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"

    # Check Newspaper Navigator `box` / `bbox` (`[x_min, y_min, x_max, y_max]`)
    if xywh_selector is None:
        raw_box = item_or_page.get("box")
        if raw_box is None:
            raw_box = item_or_page.get("bbox")
        if isinstance(raw_box, Mapping):
            if all(k in raw_box for k in ("x", "y", "w", "h")):
                raw_xy_list = [raw_box["x"], raw_box["y"], raw_box["w"], raw_box["h"]]
                x_i = max(0, int(round(float(raw_xy_list[0]))))
                y_i = max(0, int(round(float(raw_xy_list[1]))))
                w_i = max(1, int(round(float(raw_xy_list[2]))))
                h_i = max(1, int(round(float(raw_xy_list[3]))))
                xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"
            elif all(k in raw_box for k in ("x1", "y1", "x2", "y2")):
                raw_box = [raw_box["x1"], raw_box["y1"], raw_box["x2"], raw_box["y2"]]

        if xywh_selector is None and isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
            x1, y1, x2, y2 = (float(v) for v in raw_box)
            # Newspaper Navigator uses normalized [0.0, 1.0] [x_min, y_min, x_max, y_max]
            if 0.0 <= x1 <= 1.0 and 0.0 <= y1 <= 1.0 and 0.0 < x2 <= 1.0 and 0.0 < y2 <= 1.0 and x2 >= x1 and y2 >= y1:
                ref_w = eff_w or DEFAULT_CHRONICLING_CANVAS_WIDTH
                ref_h = eff_h or DEFAULT_CHRONICLING_CANVAS_HEIGHT
                x_i = max(0, int(round(x1 * ref_w)))
                y_i = max(0, int(round(y1 * ref_h)))
                w_i = max(1, int(round((x2 - x1) * ref_w)))
                h_i = max(1, int(round((y2 - y1) * ref_h)))
                xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"
            elif x2 > x1 and y2 > y1:
                x_i = max(0, int(round(x1)))
                y_i = max(0, int(round(y1)))
                w_i = max(1, int(round(x2 - x1)))
                h_i = max(1, int(round(y2 - y1)))
                xywh_selector = f"xywh={x_i},{y_i},{w_i},{h_i}"

    return LocIiifPageCoordinates(
        iiif_canvas_uri=canvas_uri,
        iiif_xywh=xywh_selector,
        lccn=lccn,
        issue_date=issue_date,
        edition=edition,
        page_sequence=page_seq,
    )


def _normalize_wc_value(val: float) -> float:
    if not math.isfinite(val):
        return 0.0
    scaled = val / 100.0 if 1.0 < val <= 100.0 else val
    return min(1.0, max(0.0, scaled))


def _estimate_ocr_text_heuristic(text: str) -> float | None:
    stripped = text.strip()
    if not stripped:
        return None

    n_chars = len(stripped)
    garble_chars = len(_GARBLE_CHAR_RE.findall(stripped))
    garble_ratio = garble_chars / n_chars

    tokens = stripped.split()
    if not tokens:
        return None
    n_tokens = len(tokens)

    digit_letter_corrupt = sum(1 for tok in tokens if _DIGIT_LETTER_GARBLE_RE.search(tok))
    illegible_hits = len(_ILLEGIBLE_MARKER_RE.findall(stripped))
    overlong_runs = sum(1 for tok in tokens if len(tok) > 35)

    alpha_tokens = [re.sub(r"[^A-Za-z]", "", tok) for tok in tokens]
    non_empty_alpha = [a for a in alpha_tokens if a]
    vowelless_long = sum(
        1 for a in non_empty_alpha if len(a) >= 5 and not _VOWEL_RE.search(a)
    )
    single_char_noise = sum(
        1
        for tok in tokens
        if len(tok) == 1 and tok.lower() not in {"a", "i", "&", "-", "—"} and not tok.isdigit()
    )

    penalty = (
        min(0.55, 3.2 * garble_ratio)
        + min(0.35, 1.4 * (digit_letter_corrupt / n_tokens))
        + min(0.30, 0.12 * illegible_hits)
        + min(0.25, 1.2 * (vowelless_long / max(1, len(non_empty_alpha))))
        + min(0.20, 0.9 * (single_char_noise / n_tokens))
        + min(0.20, 1.5 * (overlong_runs / n_tokens))
    )
    # Clean prose baseline is ~0.97; subtract calibrated degradation penalty
    raw_score = 0.97 - penalty
    return min(1.0, max(0.0, raw_score))


def estimate_loc_ocr_legibility(
    source_or_text: Mapping[str, Any] | str | None,
    *,
    alto_xml: str | None = None,
    word_confidences: Sequence[float] | None = None,
) -> float | None:
    """Compute a calibrated `[0.0, 1.0]` OCR legibility score from ALTO XML word-confidence
    `WC` attributes, structured confidence arrays, and/or OCR text degradation heuristics.
    """
    wc_values: list[float] = []
    if word_confidences:
        wc_values.extend(_normalize_wc_value(float(v)) for v in word_confidences)

    extracted_text: str | None = None
    effective_alto = alto_xml

    if isinstance(source_or_text, str):
        if "<alto" in source_or_text.lower() or ("<string" in source_or_text.lower() and "wc=" in source_or_text.lower()):
            effective_alto = effective_alto or source_or_text
        else:
            extracted_text = source_or_text
    elif isinstance(source_or_text, Mapping):
        if effective_alto is None and isinstance(source_or_text.get("alto_xml"), str):
            effective_alto = str(source_or_text["alto_xml"])

        for list_key in ("alto_word_confidences", "word_confidences", "wc_scores", "wc"):
            raw_seq = source_or_text.get(list_key)
            if isinstance(raw_seq, (list, tuple)):
                for entry in raw_seq:
                    try:
                        wc_values.append(_normalize_wc_value(float(entry)))
                    except (TypeError, ValueError):
                        continue
            elif isinstance(raw_seq, (int, float)) and not isinstance(raw_seq, bool):
                wc_values.append(_normalize_wc_value(float(raw_seq)))

        for scalar_key in ("ocr_legibility_score", "ocr_confidence", "mean_word_confidence"):
            raw_sc = source_or_text.get(scalar_key)
            if isinstance(raw_sc, (int, float)) and not isinstance(raw_sc, bool):
                wc_values.append(_normalize_wc_value(float(raw_sc)))

        text_parts = (
            _flatten_strings(source_or_text.get("raw_text"))
            + _flatten_strings(source_or_text.get("ocr_text"))
            + _flatten_strings(source_or_text.get("fulltext"))
            + _flatten_strings(source_or_text.get("extract"))
        )
        joined = "\n".join(p.strip() for p in text_parts if p.strip())
        if joined:
            extracted_text = joined

    if effective_alto:
        wc_matches = _ALTO_WC_ATTR_RE.findall(effective_alto)
        for m_val in wc_matches:
            try:
                wc_values.append(_normalize_wc_value(float(m_val)))
            except ValueError:
                continue
        if extracted_text is None:
            alto_tokens = _ALTO_STRING_CONTENT_RE.findall(effective_alto)
            if alto_tokens:
                extracted_text = " ".join(alto_tokens)

    wc_score: float | None = None
    if wc_values:
        # Penalize high variance / heavy low-confidence tail slightly below simple arithmetic mean
        mean_wc = sum(wc_values) / len(wc_values)
        low_tail_share = sum(1 for v in wc_values if v < 0.50) / len(wc_values)
        wc_score = min(1.0, max(0.0, mean_wc - 0.12 * low_tail_share))

    text_score = _estimate_ocr_text_heuristic(extracted_text) if extracted_text else None

    if wc_score is not None and text_score is not None:
        combined = 0.75 * wc_score + 0.25 * text_score
        return round(min(1.0, max(0.0, combined)), 4)
    if wc_score is not None:
        return round(wc_score, 4)
    if text_score is not None:
        return round(text_score, 4)
    return None


def _normalize_dispatch_body_for_shingles(text: str) -> str:
    cleaned = _WIRE_HEADER_PREFIX_RE.sub("", text.strip())
    cleaned = _DATELINE_PREFIX_RE.sub("", cleaned)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _dispatch_shingle_similarity(
    text_a: str,
    text_b: str,
    *,
    shingle_size: int = 5,
) -> float:
    norm_a = _normalize_dispatch_body_for_shingles(text_a)
    norm_b = _normalize_dispatch_body_for_shingles(text_b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    # Character k-shingle Jaccard
    char_jaccard = 0.0
    if len(norm_a) >= shingle_size and len(norm_b) >= shingle_size:
        set_a = {norm_a[i : i + shingle_size] for i in range(len(norm_a) - shingle_size + 1)}
        set_b = {norm_b[i : i + shingle_size] for i in range(len(norm_b) - shingle_size + 1)}
        union_c = len(set_a | set_b)
        char_jaccard = (len(set_a & set_b) / union_c) if union_c > 0 else 0.0

    # Word 3-gram Jaccard (resilient to minor OCR character substitutions across regional presses)
    words_a = norm_a.split()
    words_b = norm_b.split()
    word_jaccard = 0.0
    if len(words_a) >= 3 and len(words_b) >= 3:
        wset_a = {tuple(words_a[i : i + 3]) for i in range(len(words_a) - 2)}
        wset_b = {tuple(words_b[i : i + 3]) for i in range(len(words_b) - 2)}
        union_w = len(wset_a | wset_b)
        word_jaccard = (len(wset_a & wset_b) / union_w) if union_w > 0 else 0.0

    return max(char_jaccard, word_jaccard)


def _reported_t2_sort_key(
    reported_edtf: str | None,
    reported_min_ord: int | None,
    title: str,
    uri: str,
    orig_index: int,
) -> tuple[int, int, int, str]:
    ord_val = reported_min_ord
    if ord_val is None and reported_edtf:
        try:
            ord_val = parse_edtf(reported_edtf).min_start
        except EDTFParseError:
            ord_val = None
    effective_ord = ord_val if ord_val is not None else 999_999_999

    # Tie-break simultaneous same-day dispatches in favor of explicit wire-service root dispatches
    lower_label = f"{title} {uri}".lower()
    is_explicit_wire_origin = (
        0
        if (
            "wire-root" in lower_label
            or "associated press wire dispatch" in lower_label
            or "united press wire dispatch" in lower_label
        )
        and "reprint" not in lower_label
        else 1
    )
    return (effective_ord, is_explicit_wire_origin, orig_index, uri)


@overload
def link_chronicling_america_wire_reprints(
    items: Sequence[IngestedSourceBundle],
    *,
    session: Session | None = None,
    jaccard_threshold: float = 0.55,
    shingle_size: int = 5,
) -> list[IngestedSourceBundle]: ...


@overload
def link_chronicling_america_wire_reprints(
    items: Sequence[SourceArtifact],
    *,
    session: Session | None = None,
    jaccard_threshold: float = 0.55,
    shingle_size: int = 5,
) -> list[SourceArtifact]: ...


def link_chronicling_america_wire_reprints(
    items: Sequence[IngestedSourceBundle] | Sequence[SourceArtifact],
    *,
    session: Session | None = None,
    jaccard_threshold: float = 0.55,
    shingle_size: int = 5,
) -> list[IngestedSourceBundle] | list[SourceArtifact]:
    """Detect syndicated Associated Press / United Press / telegraph wire reprints across
    regional newspaper issues via shingle Jaccard similarity and `T2` reporting-date ordering,
    automatically assigning `provenance_chain_root_id` to the earliest dispatch.
    """
    if not (0.0 < jaccard_threshold <= 1.0):
        raise ValueError(f"jaccard_threshold must lie in (0, 1], got {jaccard_threshold}.")
    if shingle_size < 2:
        raise ValueError(f"shingle_size must be >= 2, got {shingle_size}.")

    n = len(items)
    if n == 0:
        return []
    if n == 1:
        if isinstance(items[0], IngestedSourceBundle):
            return [items[0]]
        return [items[0]]

    texts: list[str] = []
    wire_flagged: list[bool] = []
    for item in items:
        body = (item.raw_text or "").strip()
        title_str = item.title or ""
        texts.append(body)
        wire_flagged.append(bool(_WIRE_MARKER_RE.search(f"{title_str}\n{body}")))

    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        if not texts[i]:
            continue
        for j in range(i + 1, n):
            if not texts[j]:
                continue
            sim = _dispatch_shingle_similarity(texts[i], texts[j], shingle_size=shingle_size)
            # Slightly lower effective threshold when explicit AP/UP/telegraph markers appear
            eff_thresh = (
                max(0.40, jaccard_threshold - 0.08)
                if (wire_flagged[i] or wire_flagged[j])
                else jaccard_threshold
            )
            if sim >= eff_thresh:
                _union(i, j)

    clusters: dict[int, list[int]] = {}
    for idx in range(n):
        clusters.setdefault(_find(idx), []).append(idx)

    first = items[0]
    if isinstance(first, IngestedSourceBundle):
        updated_bundles: list[IngestedSourceBundle] = list(
            cast(Sequence[IngestedSourceBundle], items)
        )

        for members in clusters.values():
            if len(members) < 2:
                continue
            ordered = sorted(
                members,
                key=lambda idx: _reported_t2_sort_key(
                    updated_bundles[idx].reported_edtf,
                    None,
                    updated_bundles[idx].title,
                    updated_bundles[idx].uri,
                    idx,
                ),
            )
            root_idx = ordered[0]
            root_b = updated_bundles[root_idx]
            root_id: uuid.UUID = (
                root_b.provenance_chain_root_id
                or root_b.record_id
                or (synthetic_uuid(root_b.uri) if root_b.is_synthetic else new_uuid7())
            )
            if root_b.record_id is None and root_b.provenance_chain_root_id is None:
                updated_bundles[root_idx] = dataclasses.replace(root_b, record_id=root_id)

            for rep_idx in ordered[1:]:
                rep_b = updated_bundles[rep_idx]
                updated_bundles[rep_idx] = dataclasses.replace(
                    rep_b,
                    provenance_chain_root_id=root_id,
                    metadata={
                        **rep_b.metadata,
                        "wire_reprint_deduplicated": True,
                        "wire_root_uri": root_b.uri,
                    },
                )

        # Order genealogical roots ahead of derivative reprints so sequential persistence satisfies FK
        updated_bundles.sort(key=lambda b: (b.provenance_chain_root_id is not None,))
        return updated_bundles

    artifacts: list[SourceArtifact] = list(cast(Sequence[SourceArtifact], items))
    for members in clusters.values():
        if len(members) < 2:
            continue
        ordered = sorted(
            members,
            key=lambda idx: _reported_t2_sort_key(
                artifacts[idx].reported_edtf,
                artifacts[idx].reported_min_ord,
                artifacts[idx].title,
                artifacts[idx].uri,
                idx,
            ),
        )
        root_art = artifacts[ordered[0]]
        eff_root_id = root_art.provenance_chain_root_id or root_art.id
        for rep_idx in ordered[1:]:
            rep_art = artifacts[rep_idx]
            if rep_art.id != eff_root_id:
                rep_art.provenance_chain_root_id = eff_root_id

    if session is not None:
        session.flush()
    return artifacts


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
        raw_iiif_service = next(
            (u for u in image_urls if "tile.loc.gov/image-services/iiif/" in u),
            None,
        )
        iiif_coords = extract_loc_iiif_page_coordinates(item)
        ocr_legibility = estimate_loc_ocr_legibility(item)

        meta: dict[str, Any] = {
            "adapter": self.adapter_name,
            "loc_locations": _flatten_strings(item.get("location")),
            "loc_subjects": _flatten_strings(item.get("subject")),
            "loc_partof": _flatten_strings(item.get("partof")),
            "iiif_service_uri": raw_iiif_service or iiif_coords.iiif_canvas_uri,
        }
        if iiif_coords.iiif_canvas_uri is not None:
            meta["iiif_canvas_uri"] = iiif_coords.iiif_canvas_uri
        if iiif_coords.iiif_xywh is not None:
            meta["iiif_xywh"] = iiif_coords.iiif_xywh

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
            ocr_legibility_score=ocr_legibility,
            metadata=meta,
        )

    def search(
        self,
        query: str = "",
        *,
        dates: str | None = None,
        collection: str | None = None,
        newspapers_only: bool = False,
        deduplicate_wire_reprints: bool = False,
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
        if deduplicate_wire_reprints and len(bundles) >= 2:
            return link_chronicling_america_wire_reprints(bundles)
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
        deduplicate_wire_reprints: bool = False,
        limit: int = 10,
    ) -> list[SourceArtifact]:
        """Fetch verified Public Domain LoC bundles and persist them into CAS + Kernel."""
        bundles = self.search(
            query,
            dates=dates,
            collection=collection,
            deduplicate_wire_reprints=deduplicate_wire_reprints,
            count=limit,
        )
        return [persist_source_artifact(session, cas, b) for b in bundles]
