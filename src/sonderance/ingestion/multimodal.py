"""Gated Multimodal Layout, IIIF 3.0 Bounding-Box Alignment, OCR Degradation Scoring,
and Quarantined Ring 2 VLM/HTR Candidate Extraction Pipeline.

Security & Epistemic Invariants
-------------------------------
1. Tool-Zero Privilege Separation (CaMeL, P16): `MultimodalVlmBackendProtocol` receives
   only sanitized layout/text data structures—zero database session, zero CAS handle,
   and zero network tools.
2. Dual-Channel CaMeL Prompt-Injection Inspection: Runs `inspect_and_sanitize_archival_text`
   on BOTH raw OCR layout text and every VLM/HTR post-correction or candidate claim output.
   Injected payloads are quarantined/rejected without mutating raw archival bytes in CAS.
3. Deterministic Ring 0 Fallback: Operates 100% deterministically offline when
   `SONDERANCE_LLM_PROVIDER=none` via `DeterministicLayoutHtrBackend`.
4. Hard Quarantine Lock: Every output `Assertion` is locked in `PublicationState.DRAFT_QUARANTINE`
   with `ComprehensionMode.SOURCE_INTENDED_MEANING`, `ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE`,
   and `HumanReviewStatus.PENDING_EXPERT_REVIEW` (never `PUBLISHED`, never `HISTORICAL_CONSENSUS`).
"""

from __future__ import annotations

import json
import math
import re
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Literal, Protocol, runtime_checkable

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import index_fts_document_if_available
from sonderance.ingestion.extraction import (
    CandidateClaimSpec,
    CandidateExtractorProtocol,
    DetectedEpistemicRelation,
    ExtractedSpanSpec,
    build_span_spec_from_offsets,
    classify_epistemic_relation,
)
from sonderance.ingestion.security import (
    ArchivalSecurityScan,
    inspect_and_sanitize_archival_text,
    redact_living_person_pii,
)
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.epistemic import (
    ComprehensionMode,
    CorroborationProfile,
    EpistemicRelationType,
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
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import (
    add_lineage_dependency,
    count_independent_provenance_chains,
    register_lineage_node,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    Entity,
    EvidenceSpan,
    HistoricalRelationship,
    SourceArtifact,
)

# ---------------------------------------------------------------------------
# 1. OCR Layout Data Structures & ALTO-XML / hOCR / JSON Parsers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OcrWordBox:
    """Word-level bounding box aligned to exact character offsets in `OcrLayoutPage.diplomatic_text`."""

    text: str
    x: int
    y: int
    width: int
    height: int
    char_start: int
    char_end: int
    confidence: float | None = None
    line_id: str | None = None
    block_id: str | None = None


@dataclass(frozen=True, slots=True)
class OcrLayoutPage:
    """Parsed archival page layout with word-level pixel geometry and reconstructed diplomatic text."""

    page_width: int
    page_height: int
    diplomatic_text: str
    words: tuple[OcrWordBox, ...]
    source_format: Literal["alto_xml", "hocr", "json_layout", "plain_text_fallback"]
    iiif_canvas_uri: str | None = None
    iiif_image_service_uri: str | None = None


@dataclass(frozen=True, slots=True)
class IiifSpanAlignment:
    """IIIF 3.0 Media Fragment `xywh` bounding-box alignment and Image API 3.0 crop URI."""

    char_start: int
    char_end: int
    exact_quote: str
    x: int
    y: int
    width: int
    height: int
    iiif_xywh: str
    xywh_csv: str
    line_boxes: tuple[tuple[int, int, int, int], ...]
    line_iiif_xywhs: tuple[str, ...]
    iiif_region_crop_uri: str | None
    mean_word_confidence: float | None
    matched_word_count: int


def _normalize_word_confidence(raw_conf: Any) -> float | None:
    if raw_conf is None or isinstance(raw_conf, bool):
        return None
    s = str(raw_conf).strip()
    if not s:
        return None
    val = float(s)
    if not math.isfinite(val):
        return None
    if val > 1.0:
        val = val / 100.0
    return min(max(val, 0.0), 1.0)


def _strip_xml_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _assemble_layout_lines(
    raw_lines: Sequence[tuple[str, str | None, Sequence[tuple[str, int, int, int, int, float | None]]]],
    *,
    page_width: int | None,
    page_height: int | None,
    source_format: Literal["alto_xml", "hocr", "json_layout", "plain_text_fallback"],
    iiif_canvas_uri: str | None,
    iiif_image_service_uri: str | None,
) -> OcrLayoutPage:
    """Assemble reconstructed diplomatic text and exact 0-indexed character offsets from lines."""
    words_out: list[OcrWordBox] = []
    chunks: list[str] = []
    cursor = 0
    max_x2 = 1
    max_y2 = 1

    non_empty_lines = [ln for ln in raw_lines if ln[2]]
    for line_idx, (line_id, block_id, tokens) in enumerate(non_empty_lines):
        if line_idx > 0:
            chunks.append("\n")
            cursor += 1
        for tok_idx, (txt, x, y, w, h, conf) in enumerate(tokens):
            if tok_idx > 0:
                chunks.append(" ")
                cursor += 1
            c_start = cursor
            c_end = cursor + len(txt)
            chunks.append(txt)
            cursor = c_end

            cx = max(0, int(x))
            cy = max(0, int(y))
            cw = max(1, int(w))
            ch = max(1, int(h))
            max_x2 = max(max_x2, cx + cw)
            max_y2 = max(max_y2, cy + ch)

            words_out.append(
                OcrWordBox(
                    text=txt,
                    x=cx,
                    y=cy,
                    width=cw,
                    height=ch,
                    char_start=c_start,
                    char_end=c_end,
                    confidence=conf,
                    line_id=line_id,
                    block_id=block_id,
                )
            )

    eff_w = int(page_width) if (page_width is not None and page_width > 0) else max_x2
    eff_h = int(page_height) if (page_height is not None and page_height > 0) else max_y2
    eff_w = max(eff_w, max_x2, 1)
    eff_h = max(eff_h, max_y2, 1)

    return OcrLayoutPage(
        page_width=eff_w,
        page_height=eff_h,
        diplomatic_text="".join(chunks),
        words=tuple(words_out),
        source_format=source_format,
        iiif_canvas_uri=iiif_canvas_uri,
        iiif_image_service_uri=iiif_image_service_uri,
    )


def parse_alto_xml_layout(
    xml_text: str,
    *,
    page_width: int | None = None,
    page_height: int | None = None,
    iiif_canvas_uri: str | None = None,
    iiif_image_service_uri: str | None = None,
) -> OcrLayoutPage:
    """Parse Library of Congress / Chronicling America ALTO-XML (v2/v3/v4) into `OcrLayoutPage`."""
    if not xml_text.strip():
        raise ValueError("ALTO-XML input cannot be empty.")
    if re.search(r"<!(?:ENTITY|DOCTYPE)\b", xml_text, re.IGNORECASE):
        raise ValueError("XML DTD / <!ENTITY> declarations are prohibited in archival ALTO-XML.")

    root = ET.fromstring(xml_text)
    inferred_w = page_width
    inferred_h = page_height

    raw_lines: list[tuple[str, str | None, list[tuple[str, int, int, int, int, float | None]]]] = []
    line_counter = 0

    def extract_line_tokens(
        line_elem: ET.Element,
        block_id: str | None,
    ) -> None:
        nonlocal line_counter
        line_counter += 1
        lid = line_elem.attrib.get("ID") or f"alto_line_{line_counter}"
        toks: list[tuple[str, int, int, int, int, float | None]] = []
        for child in line_elem:
            ctag = _strip_xml_ns(child.tag)
            if ctag == "String":
                content = child.attrib.get("CONTENT", "")
                if not content:
                    continue
                x = int(round(float(child.attrib.get("HPOS", "0"))))
                y = int(round(float(child.attrib.get("VPOS", "0"))))
                w = max(1, int(round(float(child.attrib.get("WIDTH", "1")))))
                h = max(1, int(round(float(child.attrib.get("HEIGHT", "1")))))
                conf = _normalize_word_confidence(child.attrib.get("WC"))
                toks.append((content, x, y, w, h, conf))
        if toks:
            raw_lines.append((lid, block_id, toks))

    for elem in root.iter():
        tag = _strip_xml_ns(elem.tag)
        if tag == "Page":
            if inferred_w is None and "WIDTH" in elem.attrib:
                inferred_w = int(round(float(elem.attrib["WIDTH"])))
            if inferred_h is None and "HEIGHT" in elem.attrib:
                inferred_h = int(round(float(elem.attrib["HEIGHT"])))
        elif tag == "TextBlock":
            bid = elem.attrib.get("ID")
            for sub in elem:
                if _strip_xml_ns(sub.tag) == "TextLine":
                    extract_line_tokens(sub, bid)

    if not raw_lines:
        # Fallback for ALTO files with <TextLine> directly inside <PrintSpace>
        for elem in root.iter():
            if _strip_xml_ns(elem.tag) == "TextLine":
                extract_line_tokens(elem, None)

    return _assemble_layout_lines(
        raw_lines,
        page_width=inferred_w,
        page_height=inferred_h,
        source_format="alto_xml",
        iiif_canvas_uri=iiif_canvas_uri,
        iiif_image_service_uri=iiif_image_service_uri,
    )


_HOCR_BBOX_RE = re.compile(r"\bbbox\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)")
_HOCR_WCONF_RE = re.compile(r"\bx_wconf\s+(\d+(?:\.\d+)?)")


class _HocrLayoutParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page_width: int | None = None
        self.page_height: int | None = None
        self.lines: list[
            tuple[str, str | None, list[tuple[str, int, int, int, int, float | None]]]
        ] = []

        self._tag_stack: list[str] = []
        self._current_block_id: str | None = None
        self._block_depth: int | None = None
        self._current_line_id: str | None = None
        self._current_line_tokens: list[tuple[str, int, int, int, int, float | None]] = []
        self._line_depth: int | None = None

        self._word_depth: int | None = None
        self._word_bbox: tuple[int, int, int, int] = (0, 0, 1, 1)
        self._word_conf: float | None = None
        self._word_chars: list[str] = []
        self._line_seq = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._tag_stack.append(tag)
        depth = len(self._tag_stack)
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        classes = set(attr_map.get("class", "").split())
        title = attr_map.get("title", "")
        elem_id = attr_map.get("id") or None

        if "ocr_page" in classes:
            m = _HOCR_BBOX_RE.search(title)
            if m:
                x0, y0, x1, y1 = (int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))
                self.page_width = max(1, x1 - max(0, x0))
                self.page_height = max(1, y1 - max(0, y0))

        if classes & {"ocr_carea", "ocr_par"} and self._block_depth is None:
            self._block_depth = depth
            self._current_block_id = elem_id

        if classes & {"ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat"} and self._line_depth is None:
            self._line_seq += 1
            self._line_depth = depth
            self._current_line_id = elem_id or f"hocr_line_{self._line_seq}"
            self._current_line_tokens = []

        if "ocrx_word" in classes and self._word_depth is None:
            self._word_depth = depth
            self._word_chars = []
            m_box = _HOCR_BBOX_RE.search(title)
            if m_box:
                x0, y0, x1, y1 = (
                    int(m_box.group(1)),
                    int(m_box.group(2)),
                    int(m_box.group(3)),
                    int(m_box.group(4)),
                )
                self._word_bbox = (max(0, x0), max(0, y0), max(1, x1 - x0), max(1, y1 - y0))
            else:
                self._word_bbox = (0, 0, 1, 1)
            m_wc = _HOCR_WCONF_RE.search(title)
            self._word_conf = _normalize_word_confidence(m_wc.group(1)) if m_wc else None

    def handle_data(self, data: str) -> None:
        if self._word_depth is not None:
            self._word_chars.append(data)

    def handle_endtag(self, tag: str) -> None:
        depth = len(self._tag_stack)
        if self._word_depth is not None and depth == self._word_depth:
            txt = "".join(self._word_chars).strip()
            if txt:
                x, y, w, h = self._word_bbox
                if self._line_depth is None:
                    self._line_seq += 1
                    self.lines.append(
                        (
                            f"hocr_line_{self._line_seq}",
                            self._current_block_id,
                            [(txt, x, y, w, h, self._word_conf)],
                        )
                    )
                else:
                    self._current_line_tokens.append((txt, x, y, w, h, self._word_conf))
            self._word_depth = None
            self._word_chars = []

        if self._line_depth is not None and depth == self._line_depth:
            if self._current_line_tokens:
                self.lines.append(
                    (
                        self._current_line_id or f"hocr_line_{self._line_seq}",
                        self._current_block_id,
                        list(self._current_line_tokens),
                    )
                )
            self._line_depth = None
            self._current_line_id = None
            self._current_line_tokens = []

        if self._block_depth is not None and depth == self._block_depth:
            self._block_depth = None
            self._current_block_id = None

        if self._tag_stack:
            self._tag_stack.pop()


def parse_hocr_layout(
    hocr_html: str,
    *,
    page_width: int | None = None,
    page_height: int | None = None,
    iiif_canvas_uri: str | None = None,
    iiif_image_service_uri: str | None = None,
) -> OcrLayoutPage:
    """Parse hOCR 1.2 HTML (`bbox x0 y0 x1 y1; x_wconf ...`) into `OcrLayoutPage`."""
    if not hocr_html.strip():
        raise ValueError("hOCR input cannot be empty.")

    parser = _HocrLayoutParser()
    parser.feed(hocr_html)
    parser.close()

    return _assemble_layout_lines(
        parser.lines,
        page_width=page_width or parser.page_width,
        page_height=page_height or parser.page_height,
        source_format="hocr",
        iiif_canvas_uri=iiif_canvas_uri,
        iiif_image_service_uri=iiif_image_service_uri,
    )


def parse_json_layout_tokens(
    payload: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    *,
    page_width: int = 1000,
    page_height: int = 1000,
    normalized_coords: bool | None = None,
    iiif_canvas_uri: str | None = None,
    iiif_image_service_uri: str | None = None,
) -> OcrLayoutPage:
    """Parse Newspaper Navigator / IIIF JSON layout tokens (`[x, y, w, h]`) into `OcrLayoutPage`."""
    eff_w = page_width
    eff_h = page_height
    eff_canvas = iiif_canvas_uri
    eff_service = iiif_image_service_uri

    if isinstance(payload, Mapping):
        if "page_width" in payload:
            eff_w = int(payload["page_width"])
        if "page_height" in payload:
            eff_h = int(payload["page_height"])
        eff_canvas = eff_canvas or payload.get("iiif_canvas_uri")
        eff_service = eff_service or payload.get("iiif_image_service_uri")
        raw_tokens = payload.get("tokens") or payload.get("words") or []
    else:
        raw_tokens = payload

    if eff_w <= 0 or eff_h <= 0:
        raise ValueError("page_width and page_height must be strictly positive (> 0).")

    token_dicts = list(raw_tokens)
    if not token_dicts:
        return OcrLayoutPage(
            page_width=eff_w,
            page_height=eff_h,
            diplomatic_text="",
            words=(),
            source_format="json_layout",
            iiif_canvas_uri=eff_canvas,
            iiif_image_service_uri=eff_service,
        )

    extracted_boxes: list[tuple[str, float, float, float, float, float | None, str | None, str | None]] = []
    for tok in token_dicts:
        txt = str(tok.get("text") or tok.get("content") or "").strip()
        if not txt:
            continue
        if "bbox" in tok or "box" in tok or "xywh" in tok:
            seq = tok.get("bbox") or tok.get("box") or tok.get("xywh")
            if not isinstance(seq, Sequence) or len(seq) != 4:
                raise ValueError("JSON layout token bbox/xywh must have 4 elements [x, y, w, h].")
            rx, ry, rw, rh = float(seq[0]), float(seq[1]), float(seq[2]), float(seq[3])
        else:
            rx = float(tok.get("x", 0.0))
            ry = float(tok.get("y", 0.0))
            rw = float(tok.get("w", tok.get("width", 1.0)))
            rh = float(tok.get("h", tok.get("height", 1.0)))
        conf = _normalize_word_confidence(tok.get("confidence", tok.get("wc")))
        lid = str(tok["line_id"]) if tok.get("line_id") is not None else None
        bid = str(tok["block_id"]) if tok.get("block_id") is not None else None
        extracted_boxes.append((txt, rx, ry, rw, rh, conf, lid, bid))

    use_normalized = normalized_coords
    if use_normalized is None and extracted_boxes:
        all_le_one = all(
            0.0 <= rx <= 1.0 and 0.0 <= ry <= 1.0 and 0.0 < rw <= 1.0 and 0.0 < rh <= 1.0
            for _, rx, ry, rw, rh, _, _, _ in extracted_boxes
        )
        use_normalized = bool(all_le_one and (eff_w > 1 or eff_h > 1))

    lines_grouped: list[
        tuple[str, str | None, list[tuple[str, int, int, int, int, float | None]]]
    ] = []
    current_lid: str | None = None
    current_bid: str | None = None
    current_y: int | None = None
    current_h: int = 1
    current_toks: list[tuple[str, int, int, int, int, float | None]] = []
    auto_line_idx = 0

    for txt, rx, ry, rw, rh, conf, lid, bid in extracted_boxes:
        if use_normalized:
            px = int(round(rx * eff_w))
            py = int(round(ry * eff_h))
            pw = max(1, int(round(rw * eff_w)))
            ph = max(1, int(round(rh * eff_h)))
        else:
            px = int(round(rx))
            py = int(round(ry))
            pw = max(1, int(round(rw)))
            ph = max(1, int(round(rh)))

        same_line = False
        if current_toks and (
            (lid is not None and current_lid == lid)
            or (
                lid is None
                and current_y is not None
                and abs(py - current_y) <= max(6, current_h // 2)
            )
        ):
            same_line = True

        if not same_line:
            if current_toks:
                lines_grouped.append(
                    (current_lid or f"json_line_{auto_line_idx}", current_bid, current_toks)
                )
            auto_line_idx += 1
            current_lid = lid or f"json_line_{auto_line_idx}"
            current_bid = bid
            current_y = py
            current_h = ph
            current_toks = [(txt, px, py, pw, ph, conf)]
        else:
            current_toks.append((txt, px, py, pw, ph, conf))

    if current_toks:
        lines_grouped.append(
            (current_lid or f"json_line_{auto_line_idx}", current_bid, current_toks)
        )

    return _assemble_layout_lines(
        lines_grouped,
        page_width=eff_w,
        page_height=eff_h,
        source_format="json_layout",
        iiif_canvas_uri=eff_canvas,
        iiif_image_service_uri=eff_service,
    )


def build_fallback_layout_from_plain_text(
    text: str,
    *,
    page_width: int = 1200,
    page_height: int = 1800,
    iiif_canvas_uri: str | None = None,
    iiif_image_service_uri: str | None = None,
) -> OcrLayoutPage:
    """Construct a deterministic synthetic line/word layout from plain text preserving exact offsets."""
    words_out: list[OcrWordBox] = []
    y_cursor = 40
    line_height = 28

    for line_idx, line_match in enumerate(re.finditer(r"[^\n]+", text), start=1):
        lid = f"text_line_{line_idx}"
        line_start = line_match.start()
        line_str = line_match.group(0)
        for word_match in re.finditer(r"\S+", line_str):
            c_start = line_start + word_match.start()
            c_end = line_start + word_match.end()
            w_txt = word_match.group(0)
            px = min(page_width - 10, 40 + word_match.start() * 11)
            pw = max(10, min(page_width - px, len(w_txt) * 11))
            words_out.append(
                OcrWordBox(
                    text=w_txt,
                    x=px,
                    y=min(page_height - line_height, y_cursor),
                    width=pw,
                    height=line_height,
                    char_start=c_start,
                    char_end=c_end,
                    confidence=None,
                    line_id=lid,
                    block_id="text_block_1",
                )
            )
        y_cursor += line_height + 8

    return OcrLayoutPage(
        page_width=max(page_width, 200),
        page_height=max(page_height, y_cursor + 40),
        diplomatic_text=text,
        words=tuple(words_out),
        source_format="plain_text_fallback",
        iiif_canvas_uri=iiif_canvas_uri,
        iiif_image_service_uri=iiif_image_service_uri,
    )


def align_span_to_iiif_xywh(
    layout_page: OcrLayoutPage,
    char_start: int,
    char_end: int,
    *,
    iiif_image_service_uri: str | None = None,
) -> IiifSpanAlignment:
    """Map character offsets `[char_start, char_end)` in `layout_page.diplomatic_text` to exact
    union pixel coordinates `xywh=x,y,w,h`, per-line bounding boxes, and IIIF Image API 3.0 crop URI.
    """
    full_text = layout_page.diplomatic_text
    if not (0 <= char_start < char_end <= len(full_text)):
        raise ValueError(
            f"Span offsets [{char_start}, {char_end}) out of bounds for page text of length {len(full_text)}."
        )

    matched = [
        wb for wb in layout_page.words if wb.char_end > char_start and wb.char_start < char_end
    ]
    if not matched:
        raise ValueError(
            f"Character span [{char_start}, {char_end}) ({full_text[char_start:char_end]!r}) "
            f"overlaps zero word boxes on layout page."
        )

    x_min = max(0, min(wb.x for wb in matched))
    y_min = max(0, min(wb.y for wb in matched))
    x_max = min(layout_page.page_width, max(wb.x + wb.width for wb in matched))
    y_max = min(layout_page.page_height, max(wb.y + wb.height for wb in matched))
    union_w = max(1, x_max - x_min)
    union_h = max(1, y_max - y_min)

    # Per-line union boxes preserving reading order for multi-line wrapped spans
    line_order: list[str] = []
    by_line: dict[str, list[OcrWordBox]] = {}
    for idx, wb in enumerate(matched):
        lkey = wb.line_id if wb.line_id is not None else f"_word_{idx}"
        if lkey not in by_line:
            line_order.append(lkey)
            by_line[lkey] = []
        by_line[lkey].append(wb)

    line_boxes: list[tuple[int, int, int, int]] = []
    for lkey in line_order:
        grp = by_line[lkey]
        lx0 = max(0, min(w.x for w in grp))
        ly0 = max(0, min(w.y for w in grp))
        lx1 = min(layout_page.page_width, max(w.x + w.width for w in grp))
        ly1 = min(layout_page.page_height, max(w.y + w.height for w in grp))
        line_boxes.append((lx0, ly0, max(1, lx1 - lx0), max(1, ly1 - ly0)))

    confs = [wb.confidence for wb in matched if wb.confidence is not None]
    mean_conf = (sum(confs) / len(confs)) if confs else None

    xywh_csv = f"{x_min},{y_min},{union_w},{union_h}"
    iiif_xywh = f"xywh={xywh_csv}"
    svc = iiif_image_service_uri or layout_page.iiif_image_service_uri
    crop_uri = f"{svc.rstrip('/')}/{xywh_csv}/max/0/default.jpg" if svc else None

    return IiifSpanAlignment(
        char_start=char_start,
        char_end=char_end,
        exact_quote=full_text[char_start:char_end],
        x=x_min,
        y=y_min,
        width=union_w,
        height=union_h,
        iiif_xywh=iiif_xywh,
        xywh_csv=xywh_csv,
        line_boxes=tuple(line_boxes),
        line_iiif_xywhs=tuple(f"xywh={lx},{ly},{lw},{lh}" for lx, ly, lw, lh in line_boxes),
        iiif_region_crop_uri=crop_uri,
        mean_word_confidence=mean_conf,
        matched_word_count=len(matched),
    )


# ---------------------------------------------------------------------------
# 2. Multi-Factor Historical OCR Noise & Degradation Scoring
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OcrDegradationReport:
    """Calibrated multi-factor OCR quality & historical typography degradation assessment."""

    ocr_legibility_score: float
    glyph_confusion_anomaly_rate: float
    broken_token_ratio: float
    archaic_ligature_markers: tuple[str, ...]
    archaic_ligature_count: int
    mean_word_confidence: float | None
    token_count: int
    requires_diplomatic_human_transcription: bool
    rationale: str


_VALID_ALPHANUM_ORDINAL_RE = re.compile(
    r"^(?:\d+(?:st|nd|rd|th|s)|[vVpPsS]\d+|\d{4}[a-z]?|[A-Z]\d{1,3})$",
    re.IGNORECASE,
)
_ROMAN_NUMERAL_RE = re.compile(r"^[IVXLCDM]{2,8}$")
_OCR_NOISE_CHAR_RE = re.compile(r"[|^~¬¦§\ufffd@#\\<>{}_*]")
_VOWEL_RE = re.compile(r"[aeiouyAEIOUY\u017fæœÆŒ]")

_ARCHAIC_LIGATURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("unicode_long_s", re.compile(r"\u017f")),
    ("typographic_f_ligature", re.compile(r"[\ufb00-\ufb06]")),
    ("archaic_ae_oe_ligature", re.compile(r"[æœÆŒ]")),
    (
        "long_s_ocr_f_confusion",
        re.compile(
            r"\b(?:fuch|faid|fhall|fame|Congrefs|Maffachufetts|himfelf|themfelves|"
            r"againft|majefty|ftate|ftreet|teftimony|jurifdiction)\b"
        ),
    ),
)


def score_ocr_degradation(
    text: str,
    word_confidences: Sequence[float] | None = None,
) -> OcrDegradationReport:
    """Compute a calibrated `OcrDegradationReport` over raw archival OCR text and word confidences."""
    mean_conf: float | None = None
    if word_confidences is not None and len(word_confidences) > 0:
        norm_confs = [
            c
            for c in (_normalize_word_confidence(v) for v in word_confidences)
            if c is not None
        ]
        if norm_confs:
            mean_conf = sum(norm_confs) / len(norm_confs)

    stripped = text.strip()
    if not stripped:
        return OcrDegradationReport(
            ocr_legibility_score=0.0,
            glyph_confusion_anomaly_rate=1.0,
            broken_token_ratio=1.0,
            archaic_ligature_markers=(),
            archaic_ligature_count=0,
            mean_word_confidence=mean_conf,
            token_count=0,
            requires_diplomatic_human_transcription=True,
            rationale="Empty or blank OCR page text requires diplomatic human transcription.",
        )

    raw_tokens = stripped.split()
    n_tokens = len(raw_tokens)
    glyph_anomalies = 0
    broken_tokens = 0
    has_explicit_illegible = bool(
        re.search(r"\[illegible|\[\?\]|\?\?\?", stripped, re.IGNORECASE)
    )

    for tok in raw_tokens:
        low_tok = tok.lower()
        if "[illegible" in low_tok or low_tok in {"[?]", "???"}:
            broken_tokens += 1
            glyph_anomalies += 1
            continue

        # Strip outer standard punctuation quotes/commas/periods/parens/currency
        core = tok.strip(".,;:!?\"'()[]{}$-—–/")
        if not core:
            # Isolated punctuation/noise shard (ignore single benign em-dash or ampersand)
            if tok not in {"&", "-", "—", "–", "/"}:
                broken_tokens += 1
                if _OCR_NOISE_CHAR_RE.search(tok):
                    glyph_anomalies += 1
            continue

        has_noise_sym = bool(_OCR_NOISE_CHAR_RE.search(core))
        has_alpha = any(ch.isalpha() for ch in core)
        has_digit = any(ch.isdigit() for ch in core)
        mixed_alphanum = (
            has_alpha
            and has_digit
            and not bool(_VALID_ALPHANUM_ORDINAL_RE.match(core.replace(",", "")))
        )

        if has_noise_sym or mixed_alphanum:
            glyph_anomalies += 1

        alpha_only = "".join(ch for ch in core if ch.isalpha())
        unpronounceable_cluster = (
            len(alpha_only) >= 4
            and not bool(_VOWEL_RE.search(alpha_only))
            and not bool(_ROMAN_NUMERAL_RE.match(alpha_only))
        )
        internal_punct_shard = bool(
            re.search(r"[A-Za-z][|^~¬¦§@#\\*+/=:;][A-Za-z0-9]", core)
        )

        if has_noise_sym or unpronounceable_cluster or internal_punct_shard:
            broken_tokens += 1

    glyph_rate = min(1.0, glyph_anomalies / n_tokens)
    broken_rate = min(1.0, broken_tokens / n_tokens)

    ligature_labels: list[str] = []
    ligature_hits = 0
    for marker_name, pattern in _ARCHAIC_LIGATURE_PATTERNS:
        matches = pattern.findall(stripped)
        if matches:
            ligature_labels.append(marker_name)
            ligature_hits += len(matches)

    ligature_density = min(0.5, ligature_hits / max(1, n_tokens))
    lexical_legibility = max(
        0.0,
        min(
            1.0,
            1.0 - 1.35 * glyph_rate - 1.15 * broken_rate - 0.08 * ligature_density,
        ),
    )

    if mean_conf is not None:
        blended = 0.55 * lexical_legibility + 0.45 * mean_conf
        if mean_conf < 0.40 or lexical_legibility < 0.40:
            blended = min(blended, max(mean_conf, lexical_legibility) * 0.85)
        legibility = max(0.0, min(1.0, blended))
    else:
        legibility = lexical_legibility

    needs_human = bool(
        legibility < 0.65
        or broken_rate >= 0.22
        or glyph_rate >= 0.18
        or has_explicit_illegible
    )

    if needs_human:
        rationale = (
            f"Degraded historical OCR (legibility={legibility:.2f}, "
            f"glyph_anomaly_rate={glyph_rate:.2f}, broken_token_ratio={broken_rate:.2f}) "
            f"routed to CT-01 diplomatic human transcription queue."
        )
    else:
        rationale = (
            f"Archival OCR meets machine-candidate extraction threshold "
            f"(legibility={legibility:.2f}); candidates remain quarantined pending review."
        )

    return OcrDegradationReport(
        ocr_legibility_score=round(legibility, 6),
        glyph_confusion_anomaly_rate=round(glyph_rate, 6),
        broken_token_ratio=round(broken_rate, 6),
        archaic_ligature_markers=tuple(ligature_labels),
        archaic_ligature_count=ligature_hits,
        mean_word_confidence=round(mean_conf, 6) if mean_conf is not None else None,
        token_count=n_tokens,
        requires_diplomatic_human_transcription=needs_human,
        rationale=rationale,
    )


# ---------------------------------------------------------------------------
# 3. Quarantined Ring 2 VLM / HTR Protocol & Dual-Channel CaMeL Adapter
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SanitizedMultimodalPageInput:
    """Tool-Zero isolated page context passed to an untrusted Ring 2 VLM/HTR backend.

    Carries ZERO database Session, ZERO CAS store handle, and ZERO outbound network client.
    """

    source_title: str
    reported_edtf: str | None
    sanitized_diplomatic_text: str
    page_width: int
    page_height: int
    words: tuple[OcrWordBox, ...]
    iiif_canvas_uri: str | None
    ocr_legibility_score: float


@dataclass(frozen=True, slots=True)
class MultimodalCandidateMention:
    """Raw unverified candidate claim proposed by a Ring 2 VLM/HTR backend prior to verification."""

    exact_quote: str
    predicate: str
    summary_statement: str
    subject_label: str | None = None
    subject_entity_type: str = "HISTORICAL_EVENT"
    valid_edtf: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    object_value: dict[str, Any] | None = None
    polarity: Polarity = Polarity.AFFIRMED
    stance: EvidenceStance = EvidenceStance.SUPPORTS
    span_entailment_prob: float = 0.88


@dataclass(frozen=True, slots=True)
class MultimodalBackendResponse:
    """Output returned by a `MultimodalVlmBackendProtocol` implementation."""

    candidates: tuple[MultimodalCandidateMention, ...]
    post_corrected_transcription: str | None = None
    model_metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class MultimodalVlmBackendProtocol(Protocol):
    """Privilege-separated protocol for Ring 2 VLM / HTR candidate extraction backends."""

    backend_id: str

    def extract_from_layout(
        self,
        page_input: SanitizedMultimodalPageInput,
    ) -> MultimodalBackendResponse:
        """Propose verbatim span-grounded candidate mentions from sanitized page layout metadata."""
        ...


@dataclass(frozen=True, slots=True)
class QuarantinedSecurityEvent:
    """Audit record when a raw OCR span or VLM candidate output is blocked by CaMeL defenses."""

    channel: Literal["raw_ocr_layout", "vlm_post_correction", "vlm_candidate_claim"]
    matched_patterns: tuple[str, ...]
    detail: str


@dataclass(frozen=True, slots=True)
class MultimodalIngestionResult:
    """Complete result of quarantined multimodal extraction, IIIF alignment, and CaMeL scanning."""

    source_id: uuid.UUID
    ocr_degradation: OcrDegradationReport
    ocr_security_scan: ArchivalSecurityScan
    vlm_security_events: tuple[QuarantinedSecurityEvent, ...]
    rejected_ungrounded_count: int
    evidence_spans: tuple[EvidenceSpan, ...]
    span_alignments: tuple[IiifSpanAlignment, ...]
    assertions: tuple[Assertion, ...]
    revisions: tuple[AssertionRevision, ...]
    detected_relations: tuple[DetectedEpistemicRelation, ...]


_LIGATURE_NORM_MAP: dict[str, str] = {
    "\u017f": "s",  # long s
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}

_NUMBER_WORDS_MM: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "twenty-five": 25,
    "twenty-eight": 28,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
}

_MM_NUM_TOKEN = (
    r"(?:\d{1,5}|twenty-eight|twenty-five|fifteen|fourteen|thirteen|twelve|eleven|"
    r"thirty|forty|fifty|twenty|nineteen|eighteen|seventeen|sixteen|ten|nine|eight|"
    r"seven|six|five|four|three|two|one|zero)"
)

_MM_KILLED_RE = re.compile(
    rf"\b(?P<count>{_MM_NUM_TOKEN})\s+"
    r"(?:Chinese\s+|Japanese\s+|Black\s+|Indigenous\s+|coal\s+|miners?\s+|persons?\s+|"
    r"people\s+|victims?\s+|residents?\s+|men\s+|citizens?\s+|laborers?\s+){0,4}"
    r"(?:were\s+|are\s+|reported\s+|confirmed\s+)?"
    r"(?:killed|murdered|slain|massacred|dead|fatalities|bodies\s+recovered)\b",
    re.IGNORECASE,
)

_MM_INJURED_RE = re.compile(
    rf"\b(?P<count>{_MM_NUM_TOKEN})\s+"
    r"(?:Chinese\s+|Japanese\s+|Black\s+|Indigenous\s+|miners?\s+|persons?\s+|"
    r"people\s+|victims?\s+|men\s+|laborers?\s+){0,3}"
    r"(?:were\s+|reported\s+)?(?:wounded|injured)\b",
    re.IGNORECASE,
)

_MM_INDEMNITY_RE = re.compile(
    r"\$(?P<amount>\d{1,3}(?:,\d{3})*(?:\.\d{2})?)\s+"
    r"(?:is\s+hereby\s+appropriated|in\s+(?:full\s+)?indemnity|appropriated\s+for\s+indemnity)",
    re.IGNORECASE,
)

_MM_LEGAL_RE = re.compile(
    r"\b(?P<phrase>"
    r"no\s+bill(?:\s+of\s+indictment)?\s+is\s+returned"
    r"|refused\s+to\s+indict"
    r"|judgment\s+of\s+conviction\s+is\s+affirmed"
    r"|(?:wartime\s+)?(?:criminal\s+)?conviction\s+is\s+(?:hereby\s+)?vacated"
    r"|writ\s+of\s+error\s+coram\s+nobis"
    r")\b",
    re.IGNORECASE,
)


def _normalize_with_char_map(diplomatic_text: str) -> tuple[str, list[int], list[int]]:
    """Normalize archaic ligatures (long-s, fi/fl) & newlines to spaces while maintaining exact
    start/end character index mappings back into `diplomatic_text`.
    """
    norm_chars: list[str] = []
    norm_to_orig_start: list[int] = []
    norm_to_orig_end: list[int] = []

    for orig_idx, ch in enumerate(diplomatic_text):
        rep = " " if ch in ("\n", "\r", "\t") else _LIGATURE_NORM_MAP.get(ch, ch)
        for rep_ch in rep:
            norm_chars.append(rep_ch)
            norm_to_orig_start.append(orig_idx)
            norm_to_orig_end.append(orig_idx + 1)

    return "".join(norm_chars), norm_to_orig_start, norm_to_orig_end


def _parse_mm_count(token: str) -> int:
    low = token.strip().lower()
    if low in _NUMBER_WORDS_MM:
        return _NUMBER_WORDS_MM[low]
    return int(low.replace(",", ""))


class DeterministicLayoutHtrBackend:
    """Offline deterministic layout & historical ligature/line-wrap post-correction backend.

    Active whenever `SONDERANCE_LLM_PROVIDER=none` or when no external VLM backend is configured,
    guaranteeing 100% deterministic Ring 0 reproducibility.
    """

    backend_id: str = "deterministic_layout_htr_postcorrector_v1"

    def extract_from_layout(
        self,
        page_input: SanitizedMultimodalPageInput,
    ) -> MultimodalBackendResponse:
        diplomatic = page_input.sanitized_diplomatic_text
        if not diplomatic.strip():
            return MultimodalBackendResponse(candidates=(), post_corrected_transcription="")

        norm_text, start_map, end_map = _normalize_with_char_map(diplomatic)
        mentions: list[MultimodalCandidateMention] = []

        for m in _MM_KILLED_RE.finditer(norm_text):
            orig_s = start_map[m.start()]
            orig_e = end_map[m.end() - 1]
            cnt = _parse_mm_count(m.group("count"))
            mentions.append(
                MultimodalCandidateMention(
                    exact_quote=diplomatic[orig_s:orig_e],
                    char_start=orig_s,
                    char_end=orig_e,
                    predicate="casualty_count_killed",
                    summary_statement=(
                        f"Archival layout scan of '{page_input.source_title}' reports {cnt} killed."
                    ),
                    object_value={"count": cnt, "unit": "persons_killed", "scope": "total"},
                    span_entailment_prob=min(0.95, max(0.55, page_input.ocr_legibility_score)),
                )
            )

        for m in _MM_INJURED_RE.finditer(norm_text):
            orig_s = start_map[m.start()]
            orig_e = end_map[m.end() - 1]
            cnt = _parse_mm_count(m.group("count"))
            mentions.append(
                MultimodalCandidateMention(
                    exact_quote=diplomatic[orig_s:orig_e],
                    char_start=orig_s,
                    char_end=orig_e,
                    predicate="casualty_count_injured",
                    summary_statement=(
                        f"Archival layout scan of '{page_input.source_title}' reports {cnt} injured."
                    ),
                    object_value={"count": cnt, "unit": "persons_injured", "scope": "total"},
                    span_entailment_prob=min(0.95, max(0.55, page_input.ocr_legibility_score)),
                )
            )

        for m in _MM_INDEMNITY_RE.finditer(norm_text):
            orig_s = start_map[m.start()]
            orig_e = end_map[m.end() - 1]
            amt = float(m.group("amount").replace(",", ""))
            mentions.append(
                MultimodalCandidateMention(
                    exact_quote=diplomatic[orig_s:orig_e],
                    char_start=orig_s,
                    char_end=orig_e,
                    predicate="statutory_indemnity_usd",
                    summary_statement=(
                        f"Archival layout scan of '{page_input.source_title}' records "
                        f"${amt:,.2f} statutory indemnity."
                    ),
                    object_value={"amount_usd": amt, "currency": "USD"},
                    span_entailment_prob=min(0.96, max(0.60, page_input.ocr_legibility_score)),
                )
            )

        for m in _MM_LEGAL_RE.finditer(norm_text):
            orig_s = start_map[m.start()]
            orig_e = end_map[m.end() - 1]
            phrase = m.group("phrase").lower()
            if "no bill" in phrase or "refused to indict" in phrase:
                outcome_code = "NO_BILL_RETURNED"
            elif "vacated" in phrase or "coram nobis" in phrase:
                outcome_code = "CONVICTION_VACATED_OR_PARDONED"
            else:
                outcome_code = "CONVICTED"
            mentions.append(
                MultimodalCandidateMention(
                    exact_quote=diplomatic[orig_s:orig_e],
                    char_start=orig_s,
                    char_end=orig_e,
                    predicate="legal_proceeding_outcome",
                    summary_statement=(
                        f"Archival layout scan of '{page_input.source_title}' documents "
                        f"legal outcome {outcome_code}."
                    ),
                    object_value={"outcome": outcome_code},
                    span_entailment_prob=min(0.95, max(0.55, page_input.ocr_legibility_score)),
                )
            )

        return MultimodalBackendResponse(
            candidates=tuple(mentions),
            post_corrected_transcription=norm_text,
            model_metadata={"mode": "deterministic_offline_htr"},
        )


def resolve_layout_page_for_source(
    source: SourceArtifact,
    explicit_layout: OcrLayoutPage | None = None,
) -> OcrLayoutPage:
    """Resolve an `OcrLayoutPage` from explicit input, `source.metadata_json` (ALTO/hOCR/JSON),
    or fallback plain-text layout synthesis.
    """
    if explicit_layout is not None:
        return explicit_layout

    meta = source.metadata_json or {}
    canvas_uri = meta.get("iiif_canvas_uri") or meta.get("iiif_service_uri")
    service_uri = meta.get("iiif_image_service_uri") or meta.get("iiif_service_uri")

    if isinstance(meta.get("alto_xml"), str) and meta["alto_xml"].strip():
        return parse_alto_xml_layout(
            meta["alto_xml"],
            iiif_canvas_uri=canvas_uri,
            iiif_image_service_uri=service_uri,
        )
    if isinstance(meta.get("hocr_html"), str) and meta["hocr_html"].strip():
        return parse_hocr_layout(
            meta["hocr_html"],
            iiif_canvas_uri=canvas_uri,
            iiif_image_service_uri=service_uri,
        )
    if meta.get("ocr_layout_json") is not None:
        raw_layout = meta["ocr_layout_json"]
        parsed_json = json.loads(raw_layout) if isinstance(raw_layout, str) else raw_layout
        return parse_json_layout_tokens(
            parsed_json,
            iiif_canvas_uri=canvas_uri,
            iiif_image_service_uri=service_uri,
        )

    return build_fallback_layout_from_plain_text(
        source.raw_text or "",
        iiif_canvas_uri=canvas_uri,
        iiif_image_service_uri=service_uri,
    )


def _resolve_valid_edtf_or_fallback(
    proposed_edtf: str | None,
    default_valid_edtf: str | None,
    source_reported_edtf: str | None,
) -> str:
    for cand in (proposed_edtf, default_valid_edtf, source_reported_edtf):
        if cand:
            try:
                parse_edtf(cand)
                return cand
            except EDTFParseError:
                continue
    return "1900"


def _verify_and_ground_candidates(
    source: SourceArtifact,
    layout_page: OcrLayoutPage,
    *,
    vlm_backend: MultimodalVlmBackendProtocol | None,
    default_subject_label: str | None,
    default_valid_edtf: str | None,
) -> tuple[
    list[tuple[CandidateClaimSpec, IiifSpanAlignment]],
    OcrDegradationReport,
    ArchivalSecurityScan,
    list[QuarantinedSecurityEvent],
    int,
]:
    """Run dual-channel CaMeL inspection, OCR degradation scoring, verbatim span verification,
    and exact IIIF `xywh` coordinate alignment.
    """
    settings = get_settings()
    diplomatic_text = layout_page.diplomatic_text
    word_confs = [w.confidence for w in layout_page.words if w.confidence is not None]
    degradation = score_ocr_degradation(
        diplomatic_text,
        word_confidences=word_confs if word_confs else None,
    )

    # Channel 1: CaMeL inspection on raw OCR layout text (and source.raw_text if distinct)
    ocr_scan = inspect_and_sanitize_archival_text(
        diplomatic_text,
        risk_tier=source.risk_tier,
    )
    security_events: list[QuarantinedSecurityEvent] = []
    if ocr_scan.injection_detected:
        security_events.append(
            QuarantinedSecurityEvent(
                channel="raw_ocr_layout",
                matched_patterns=ocr_scan.matched_patterns,
                detail="Adversarial prompt-injection pattern detected in raw OCR layout text.",
            )
        )

    # Select active backend: force deterministic offline backend when llm_provider == 'none'
    active_backend: MultimodalVlmBackendProtocol
    if settings.llm_provider.strip().lower() == "none":
        active_backend = DeterministicLayoutHtrBackend()
    elif vlm_backend is not None:
        active_backend = vlm_backend
    else:
        from sonderance.ingestion.vlm_providers import build_multimodal_vlm_backend

        active_backend = build_multimodal_vlm_backend(settings)

    sanitized_page_input = SanitizedMultimodalPageInput(
        source_title=source.title,
        reported_edtf=source.reported_edtf,
        sanitized_diplomatic_text=ocr_scan.sanitized_text,
        page_width=layout_page.page_width,
        page_height=layout_page.page_height,
        words=layout_page.words,
        iiif_canvas_uri=layout_page.iiif_canvas_uri,
        ocr_legibility_score=degradation.ocr_legibility_score,
    )
    backend_resp = active_backend.extract_from_layout(sanitized_page_input)

    # Channel 2A: CaMeL inspection on VLM/HTR post-corrected transcription surface
    vlm_transcription_compromised = False
    if backend_resp.post_corrected_transcription:
        post_scan = inspect_and_sanitize_archival_text(
            backend_resp.post_corrected_transcription,
            risk_tier=source.risk_tier,
        )
        new_vlm_patterns = tuple(
            p for p in post_scan.matched_patterns if p not in set(ocr_scan.matched_patterns)
        )
        if new_vlm_patterns:
            vlm_transcription_compromised = True
            security_events.append(
                QuarantinedSecurityEvent(
                    channel="vlm_post_correction",
                    matched_patterns=new_vlm_patterns,
                    detail="VLM post-corrected transcription introduced prompt-injection directives; blocking entire VLM batch.",
                )
            )

    if vlm_transcription_compromised:
        return ([], degradation, ocr_scan, security_events, 0)

    # Map indices in ocr_scan.sanitized_text back to raw diplomatic_text for exact box lookup
    sanitized_text = ocr_scan.sanitized_text
    sanitized_to_orig: list[int] = [
        idx
        for idx, ch in enumerate(diplomatic_text)
        if not (
            0x200B <= ord(ch) <= 0x200F
            or 0x202A <= ord(ch) <= 0x202E
            or 0x2060 <= ord(ch) <= 0x2069
            or ord(ch) == 0xFEFF
            or 0xE0000 <= ord(ch) <= 0xE007F
        )
    ]

    meta = source.metadata_json or {}
    fallback_subject = default_subject_label or str(
        meta.get("subject_label") or source.title
    ).strip()
    fallback_type = str(meta.get("subject_entity_type") or "HISTORICAL_EVENT")
    effective_canvas = (
        layout_page.iiif_canvas_uri
        or meta.get("iiif_canvas_uri")
        or meta.get("iiif_service_uri")
    )

    accepted: list[tuple[CandidateClaimSpec, IiifSpanAlignment]] = []
    rejected_ungrounded = 0

    for mention in backend_resp.candidates:
        # Channel 2B: CaMeL inspection across all VLM candidate output fields
        serialized_obj = json.dumps(mention.object_value, sort_keys=True) if mention.object_value else ""
        candidate_surface = "\n".join(
            (
                mention.exact_quote,
                mention.predicate,
                mention.summary_statement,
                mention.subject_label or "",
                serialized_obj,
            )
        )
        cand_scan = inspect_and_sanitize_archival_text(
            candidate_surface,
            risk_tier=source.risk_tier,
        )
        if cand_scan.injection_detected:
            security_events.append(
                QuarantinedSecurityEvent(
                    channel="vlm_candidate_claim",
                    matched_patterns=cand_scan.matched_patterns,
                    detail=f"Quarantined candidate claim for predicate {mention.predicate!r} due to prompt-injection payload.",
                )
            )
            continue

        # Verbatim span grounding check against sanitized & diplomatic layout text
        quote = mention.exact_quote
        if not quote or not quote.strip():
            rejected_ungrounded += 1
            continue

        s_start: int | None = None
        s_end: int | None = None
        c_start: int | None = None
        c_end: int | None = None

        if (
            mention.char_start is not None
            and mention.char_end is not None
            and 0 <= mention.char_start < mention.char_end <= len(sanitized_text)
            and sanitized_text[mention.char_start : mention.char_end] == quote
        ):
            s_start = mention.char_start
            s_end = mention.char_end
        else:
            found_san = sanitized_text.find(quote)
            if found_san >= 0:
                s_start = found_san
                s_end = found_san + len(quote)

        if (
            s_start is not None
            and s_end is not None
            and len(sanitized_to_orig) == len(sanitized_text)
        ):
            c_start = sanitized_to_orig[s_start]
            c_end = sanitized_to_orig[s_end - 1] + 1
        elif (
            mention.char_start is not None
            and mention.char_end is not None
            and 0 <= mention.char_start < mention.char_end <= len(diplomatic_text)
            and diplomatic_text[mention.char_start : mention.char_end] == quote
        ):
            c_start = mention.char_start
            c_end = mention.char_end
            s_start = c_start
            s_end = c_end
        else:
            found_raw = diplomatic_text.find(quote)
            if found_raw >= 0:
                c_start = found_raw
                c_end = found_raw + len(quote)
                s_start = c_start
                s_end = c_end

        if c_start is None or c_end is None or s_start is None or s_end is None:
            rejected_ungrounded += 1
            continue

        # Check local archival window around [c_start, c_end) for entangled raw OCR injection
        local_win = diplomatic_text[
            max(0, c_start - 80) : min(len(diplomatic_text), c_end + 80)
        ]
        if (
            inspect_and_sanitize_archival_text(local_win, risk_tier=source.risk_tier).injection_detected
            and inspect_and_sanitize_archival_text(quote, risk_tier=source.risk_tier).injection_detected
        ):
            security_events.append(
                QuarantinedSecurityEvent(
                    channel="raw_ocr_layout",
                    matched_patterns=ocr_scan.matched_patterns,
                    detail="Rejected span directly overlapping embedded archival prompt-injection text.",
                )
            )
            continue

        # Align exact IIIF 3.0 xywh bounding box on diplomatic layout coordinates
        try:
            alignment = align_span_to_iiif_xywh(layout_page, c_start, c_end)
        except ValueError:
            rejected_ungrounded += 1
            continue

        span_surface = sanitized_text if s_end <= len(sanitized_text) else diplomatic_text
        eff_s_start = s_start if s_end <= len(sanitized_text) else c_start
        eff_s_end = s_end if s_end <= len(sanitized_text) else c_end

        base_span = build_span_spec_from_offsets(
            span_surface,
            eff_s_start,
            eff_s_end,
            iiif_canvas_uri=effective_canvas,
            iiif_xywh=alignment.iiif_xywh,
        )
        uncertain_flag = (
            base_span.is_uncertain_transcription
            or degradation.requires_diplomatic_human_transcription
            or (alignment.mean_word_confidence is not None and alignment.mean_word_confidence < 0.70)
        )
        aligned_span_spec = ExtractedSpanSpec(
            exact_quote=base_span.exact_quote,
            char_start=base_span.char_start,
            char_end=base_span.char_end,
            prefix_context=base_span.prefix_context,
            suffix_context=base_span.suffix_context,
            iiif_canvas_uri=effective_canvas,
            iiif_xywh=alignment.iiif_xywh,
            is_uncertain_transcription=uncertain_flag,
            contains_harmful_historical_language=base_span.contains_harmful_historical_language,
        )

        safe_summary = redact_living_person_pii(
            cand_scan.sanitized_text.splitlines()[2]
            if len(cand_scan.sanitized_text.splitlines()) >= 3
            else mention.summary_statement,
            risk_tier=source.risk_tier,
        )
        safe_subject = redact_living_person_pii(
            (mention.subject_label or fallback_subject).strip(),
            risk_tier=source.risk_tier,
        )
        resolved_edtf = _resolve_valid_edtf_or_fallback(
            mention.valid_edtf,
            default_valid_edtf,
            source.reported_edtf,
        )
        clamped_prob = min(1.0, max(0.0, float(mention.span_entailment_prob)))

        claim_spec = CandidateClaimSpec(
            subject_label=safe_subject,
            subject_entity_type=mention.subject_entity_type or fallback_type,
            predicate=mention.predicate.strip(),
            summary_statement=safe_summary,
            valid_edtf=resolved_edtf,
            span=aligned_span_spec,
            object_value=mention.object_value,
            # Hard-locked to SOURCE_INTENDED_MEANING (CRMinf I13) for machine candidates
            comprehension_mode=ComprehensionMode.SOURCE_INTENDED_MEANING,
            polarity=mention.polarity,
            stance=mention.stance,
            span_entailment_prob=clamped_prob,
        )
        accepted.append((claim_spec, alignment))

    return (accepted, degradation, ocr_scan, security_events, rejected_ungrounded)


class QuarantinedMultimodalExtractor:
    """Quarantined Ring 2 multimodal/HTR extractor implementing `CandidateExtractorProtocol`.

    Hard-locks `origin_mode = ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE`.
    """

    extractor_id: str = "quarantined_multimodal_htr_v1"
    origin_mode: ExtractionOriginMode = ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE

    def __init__(
        self,
        *,
        vlm_backend: MultimodalVlmBackendProtocol | None = None,
        layout_by_source_id: Mapping[uuid.UUID, OcrLayoutPage] | None = None,
        default_layout_page: OcrLayoutPage | None = None,
    ) -> None:
        self._vlm_backend = vlm_backend
        self._layout_by_source_id = dict(layout_by_source_id or {})
        self._default_layout_page = default_layout_page

    def extract_candidates(
        self,
        source: SourceArtifact,
        *,
        default_subject_label: str | None = None,
        default_valid_edtf: str | None = None,
    ) -> list[CandidateClaimSpec]:
        explicit_layout = self._layout_by_source_id.get(source.id, self._default_layout_page)
        layout_page = resolve_layout_page_for_source(source, explicit_layout=explicit_layout)
        accepted, _, _, _, _ = _verify_and_ground_candidates(
            source,
            layout_page,
            vlm_backend=self._vlm_backend,
            default_subject_label=default_subject_label,
            default_valid_edtf=default_valid_edtf,
        )
        return [claim for claim, _ in accepted]


def ingest_quarantined_multimodal_candidates(
    session: Session,
    source: SourceArtifact,
    *,
    layout_page: OcrLayoutPage | None = None,
    vlm_backend: MultimodalVlmBackendProtocol | None = None,
    subject_entity: Entity | None = None,
    default_subject_label: str | None = None,
    default_valid_edtf: str | None = None,
    detect_relations: bool = True,
) -> MultimodalIngestionResult:
    """Execute dual-channel CaMeL-inspected multimodal layout extraction, align exact IIIF 3.0
    `xywh` regions on every `EvidenceSpan`, and persist hard-quarantined candidate `Assertion`s.

    All created assertions are unconditionally locked in `PublicationState.DRAFT_QUARANTINE`
    with `ComprehensionMode.SOURCE_INTENDED_MEANING`, `ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE`,
    and `HumanReviewStatus.PENDING_EXPERT_REVIEW`. Raw archival bytes in CAS are never modified.
    """
    settings = get_settings()
    resolved_layout = resolve_layout_page_for_source(source, explicit_layout=layout_page)

    effective_label = (
        subject_entity.canonical_label
        if subject_entity is not None
        else default_subject_label
    )
    accepted, degradation, ocr_scan, security_events, rejected_ungrounded = (
        _verify_and_ground_candidates(
            source,
            resolved_layout,
            vlm_backend=vlm_backend,
            default_subject_label=effective_label,
            default_valid_edtf=default_valid_edtf,
        )
    )

    # Update source OCR calibration & security audit metadata without touching CAS bytes
    source.ocr_legibility_score = degradation.ocr_legibility_score
    updated_meta = dict(source.metadata_json or {})
    all_matched_patterns = sorted(
        {
            *ocr_scan.matched_patterns,
            *(pat for ev in security_events for pat in ev.matched_patterns),
        }
    )
    updated_meta["multimodal_security_scan"] = {
        "ocr_injection_detected": ocr_scan.injection_detected,
        "vlm_output_injection_detected": any(
            ev.channel in ("vlm_post_correction", "vlm_candidate_claim") for ev in security_events
        ),
        "matched_patterns": all_matched_patterns,
        "quarantined_event_count": len(security_events),
        "rejected_ungrounded_count": rejected_ungrounded,
        "requires_diplomatic_human_transcription": degradation.requires_diplomatic_human_transcription,
    }
    source.metadata_json = updated_meta
    session.flush()

    src_lnode = register_lineage_node(
        session,
        node_kind="SOURCE",
        object_id=source.id,
        ark_id=source.ark_id,
        content_sha256=source.content_sha256,
    )

    if settings.llm_provider.strip().lower() == "none":
        extractor_id = DeterministicLayoutHtrBackend.backend_id
    elif vlm_backend is not None:
        extractor_id = vlm_backend.backend_id
    else:
        from sonderance.ingestion.vlm_providers import build_multimodal_vlm_backend

        extractor_id = build_multimodal_vlm_backend(settings).backend_id

    created_spans: list[EvidenceSpan] = []
    created_alignments: list[IiifSpanAlignment] = []
    created_assertions: list[Assertion] = []
    created_revisions: list[AssertionRevision] = []
    touched_subject_ids: set[uuid.UUID] = set()

    for spec, alignment in accepted:
        target_subject = subject_entity
        if target_subject is None:
            target_subject = session.scalar(
                select(Entity).where(Entity.canonical_label == spec.subject_label)
            )
        if target_subject is None:
            eid = new_uuid7()
            target_subject = Entity(
                id=eid,
                ark_id=mint_ark(
                    ArkObjectKind.ENTITY,
                    eid,
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                ),
                entity_type=spec.subject_entity_type,
                canonical_label=spec.subject_label,
                risk_tier=source.risk_tier,
                is_synthetic=source.is_synthetic,
            )
            session.add(target_subject)
            session.flush()

        touched_subject_ids.add(target_subject.id)

        sp_id = new_uuid7()
        span = EvidenceSpan(
            id=sp_id,
            ark_id=mint_ark(
                ArkObjectKind.SPAN,
                sp_id,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            source_id=source.id,
            exact_quote=spec.span.exact_quote,
            prefix_context=spec.span.prefix_context,
            suffix_context=spec.span.suffix_context,
            char_start=spec.span.char_start,
            char_end=spec.span.char_end,
            iiif_canvas_uri=spec.span.iiif_canvas_uri,
            iiif_xywh=alignment.iiif_xywh,
            is_uncertain_transcription=spec.span.is_uncertain_transcription,
            contains_harmful_historical_language=spec.span.contains_harmful_historical_language,
            span_sha256=canonical_sha256(
                {
                    "source_id": source.id,
                    "char_start": spec.span.char_start,
                    "char_end": spec.span.char_end,
                    "exact_quote": spec.span.exact_quote,
                    "iiif_xywh": alignment.iiif_xywh,
                }
            ),
        )
        session.add(span)
        session.flush()
        created_spans.append(span)
        created_alignments.append(alignment)

        index_fts_document_if_available(
            session,
            doc_kind="EVIDENCE_SPAN",
            object_id=span.id,
            ark_id=span.ark_id,
            title_or_predicate=source.title,
            body_text=span.exact_quote,
        )

        indep_chains = count_independent_provenance_chains(session, [span.id])
        bounds = parse_edtf(spec.valid_edtf)

        # Hard-locked quarantined 5D EpistemicStateVector (FOUNDATION P16)
        vec = EpistemicStateVector(
            comprehension_mode=ComprehensionMode.SOURCE_INTENDED_MEANING,
            polarity=spec.polarity,
            evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED,
            corroboration_profile=CorroborationProfile(
                supporting_evidence_span_count=1,
                independent_provenance_chain_count=indep_chains,
            ),
            extraction_calibration=ExtractionCalibration(
                origin_mode=ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE,
                extractor_id=extractor_id,
                ocr_legibility_score=degradation.ocr_legibility_score,
                span_entailment_prob=spec.span_entailment_prob,
                human_review_status=HumanReviewStatus.PENDING_EXPERT_REVIEW,
            ),
        )

        asrt_id = new_uuid7()
        salt = generate_record_salt()
        canonical_payload = {
            "assertion_id": asrt_id,
            "subject_entity_id": target_subject.id,
            "predicate": spec.predicate,
            "object_value": spec.object_value,
            "valid_edtf": spec.valid_edtf,
            "span_sha256": span.span_sha256,
        }

        asrt = Assertion(
            id=asrt_id,
            ark_id=mint_ark(
                ArkObjectKind.ASSERTION,
                asrt_id,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            subject_entity_id=target_subject.id,
            predicate=spec.predicate,
            object_value_json=spec.object_value,
            latest_version_number=1,
            publication_state=PublicationState.DRAFT_QUARANTINE.value,
            risk_tier=RiskTier(source.risk_tier).value,
            stewardship_communities_json=list(source.stewardship_communities_json or []),
            record_salt_hex=salt,
            is_synthetic=source.is_synthetic,
        )
        session.add(asrt)
        session.flush()

        rev = AssertionRevision(
            ark_id=mint_ark(
                ArkObjectKind.ASSERTION,
                asrt_id,
                version=1,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            assertion_id=asrt.id,
            version_number=1,
            summary_statement=spec.summary_statement,
            valid_edtf=spec.valid_edtf,
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            comprehension_mode=ComprehensionMode.SOURCE_INTENDED_MEANING.value,
            polarity=vec.polarity.value,
            evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by=extractor_id,
            change_rationale=(
                f"Quarantined multimodal candidate extracted from source {source.ark_id} "
                f"with IIIF region {alignment.iiif_xywh}."
            ),
            canonical_sha256=canonical_sha256(canonical_payload),
            salted_commitment_hex=salted_envelope_commitment(salt, canonical_payload),
        )
        session.add(rev)
        session.flush()
        asrt.current_revision_id = rev.id

        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev.id,
                evidence_span_id=span.id,
                stance=spec.stance.value,
                note=f"Multimodal IIIF span anchor ({alignment.iiif_xywh})",
            )
        )

        asrt_lnode = register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=asrt.id,
            ark_id=asrt.ark_id,
            content_sha256=rev.canonical_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=src_lnode.id,
            downstream_node_id=asrt_lnode.id,
            derivation_role="MULTIMODAL_CANDIDATE_EXTRACTION",
        )
        index_fts_document_if_available(
            session,
            doc_kind="ASSERTION_REVISION",
            object_id=rev.id,
            ark_id=rev.ark_id,
            title_or_predicate=asrt.predicate,
            body_text=rev.summary_statement,
        )

        created_assertions.append(asrt)
        created_revisions.append(rev)

    session.flush()

    detected: list[DetectedEpistemicRelation] = []
    if detect_relations and created_assertions:
        for subj_id in touched_subject_ids:
            prior_assertions = session.scalars(
                select(Assertion).where(Assertion.subject_entity_id == subj_id)
            ).all()
            new_ids = {a.id for a in created_assertions if a.subject_entity_id == subj_id}
            for new_asrt in created_assertions:
                if new_asrt.subject_entity_id != subj_id:
                    continue
                for other in prior_assertions:
                    if other.id == new_asrt.id:
                        continue
                    if other.id in new_ids and str(other.id) < str(new_asrt.id):
                        continue
                    rel_type, rationale = classify_epistemic_relation(session, other, new_asrt)
                    semantics = (
                        RelationshipSemantics.DISPUTED_RELATIONSHIP
                        if rel_type == EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION
                        else RelationshipSemantics.DIRECTLY_DOCUMENTED
                    )
                    rid = new_uuid7()
                    rel_row = HistoricalRelationship(
                        id=rid,
                        ark_id=mint_ark(
                            ArkObjectKind.RELATIONSHIP,
                            rid,
                            naan=settings.ark_naan,
                            shoulder=settings.ark_shoulder,
                        ),
                        from_entity_id=subj_id,
                        to_entity_id=subj_id,
                        relationship_semantics=semantics.value,
                        relation_type=f"EPISTEMIC_{rel_type.value}",
                        backing_assertion_id=other.id,
                        competing_assertion_id=new_asrt.id,
                        epistemic_relation_type=rel_type.value,
                        rationale=rationale,
                    )
                    session.add(rel_row)
                    detected.append(
                        DetectedEpistemicRelation(
                            left_assertion_id=other.id,
                            right_assertion_id=new_asrt.id,
                            epistemic_relation_type=rel_type,
                            rationale=rationale,
                            relationship_id=rid,
                        )
                    )
        session.flush()

    return MultimodalIngestionResult(
        source_id=source.id,
        ocr_degradation=degradation,
        ocr_security_scan=ocr_scan,
        vlm_security_events=tuple(security_events),
        rejected_ungrounded_count=rejected_ungrounded,
        evidence_spans=tuple(created_spans),
        span_alignments=tuple(created_alignments),
        assertions=tuple(created_assertions),
        revisions=tuple(created_revisions),
        detected_relations=tuple(detected),
    )


# Static structural check ensuring QuarantinedMultimodalExtractor satisfies CandidateExtractorProtocol
_PROTO_CHECK: type[CandidateExtractorProtocol] = QuarantinedMultimodalExtractor
