"""30-Year Offline Static "Pet Rock" Archival Edition Reader Builder.

Generates a zero-server, zero-CDN, self-contained HTML5/CSS/ES2022 archival reader
(`index.html`, `viewer/styles.css`, `viewer/edition_data.js`, `viewer/app.js`) compiled
deterministically from an exported `archive.sqlite` ledger and Zstandard Apache Parquet
dataset frames so every Sonderance edition remains interactively browsable, searchable,
and cryptographically auditable offline in 2056 via `file:///.../index.html` or any
static file server.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from sonderance.kernel.ids import canonical_json_bytes, sha256_bytes

STATIC_VIEWER_REQUIRED_FILES: tuple[str, ...] = (
    "index.html",
    "viewer/styles.css",
    "viewer/edition_data.js",
    "viewer/app.js",
)

_XYWH_RE = re.compile(
    r"^(?:xywh=)?(?:pixel:|percent:)?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class StaticViewerAssetMeta:
    """Metadata and cryptographic digest for a generated static reader file."""

    relpath: str
    name: str
    encoding_format: str
    byte_size: int
    sha256: str


def _sanitize_for_jcs(value: Any) -> Any:
    """Normalize arbitrary SQLite/Parquet values into RFC 8785 JCS-safe primitives."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return 0 if value == 0.0 else round(value, 10)
    if isinstance(value, Decimal):
        f_val = float(value)
        if f_val != f_val or f_val in (float("inf"), float("-inf")):
            return None
        return round(f_val, 10)
    if isinstance(value, (datetime, date)):
        if isinstance(value, datetime):
            dt_utc = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
            return dt_utc.isoformat().replace("+00:00", "Z")
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, (list, tuple)):
        return [_sanitize_for_jcs(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _sanitize_for_jcs(v) for k, v in value.items()}
    return str(value)


def _parse_json_col(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return default
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return default
    return default


def _parse_iiif_xywh(raw_xywh: str | None) -> dict[str, float] | None:
    if not raw_xywh:
        return None
    match = _XYWH_RE.match(raw_xywh.strip())
    if not match:
        return None
    x_val, y_val, w_val, h_val = (float(match.group(i)) for i in (1, 2, 3, 4))
    if w_val <= 0 or h_val <= 0:
        return None
    return {
        "x": x_val,
        "y": y_val,
        "w": w_val,
        "h": h_val,
    }


def _extract_year(iso_or_edtf: str | None, fallback_year: int = 2026) -> int:
    if iso_or_edtf:
        m = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", str(iso_or_edtf))
        if m:
            return int(m.group(1))
    return fallback_year


def _build_offline_citation_receipt(
    *,
    ark_id: str,
    item_type: str,
    title: str,
    authors: list[str],
    year: int,
    version: str,
    sha256_digest: str,
    methodology: str,
) -> dict[str, Any]:
    persistent_url = f"https://sonderance.org/{ark_id}"
    cite_key = "sonderance_" + hashlib.sha256(ark_id.encode("utf-8")).hexdigest()[:10]
    clean_authors = [a for a in authors if a] or ["Sonderance Public Historical Archive"]
    clean_title = title.replace("{", "(").replace("}", ")")

    csl_json = {
        "URL": persistent_url,
        "author": [{"literal": a} for a in clean_authors],
        "id": ark_id,
        "issued": {"date-parts": [[year]]},
        "note": f"{methodology}; Content-SHA256={sha256_digest[:16]}...",
        "publisher": "Sonderance Public Historical Intelligence Infrastructure",
        "title": title,
        "type": item_type,
        "version": version,
    }
    bibtex = (
        f"@misc{{{cite_key},\n"
        f"  author = {{{' and '.join(clean_authors)}}},\n"
        f"  title = {{{clean_title}}},\n"
        f"  year = {{{year}}},\n"
        f"  version = {{{version}}},\n"
        f"  publisher = {{Sonderance}},\n"
        f"  howpublished = {{\\url{{{persistent_url}}}}},\n"
        f"  note = {{ARK: {ark_id}; SHA256: {sha256_digest}}}\n"
        f"}}"
    )
    apa = (
        f"{', '.join(clean_authors)} ({year}). {title} (Version {version}). "
        f"Sonderance. {persistent_url} (SHA-256: {sha256_digest[:12]})"
    )
    return {
        "apa": apa,
        "ark_id": ark_id,
        "bibtex": bibtex,
        "content_sha256": sha256_digest,
        "csl_json": csl_json,
        "persistent_url": persistent_url,
    }


def _extract_manski_brackets_from_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    brackets: list[dict[str, Any]] = []
    lower_keys = (
        "bound_lower_per_100k",
        "bound_lower",
        "lower_bound",
        "lower_incidence",
        "manski_lower",
        "ci_lower",
        "y_lower",
        "min_bound",
    )
    upper_keys = (
        "bound_upper_per_100k",
        "bound_upper",
        "upper_bound",
        "upper_incidence",
        "manski_upper",
        "ci_upper",
        "y_upper",
        "max_bound",
    )
    label_keys = (
        "year",
        "period",
        "horizon_or_period",
        "unit_id",
        "term",
        "cohort",
        "group",
        "label",
        "gamma",
        "gamma_lower",
    )
    param_keys = (
        "gamma_min_reporting_prob",
        "sensitivity_gamma",
        "gamma_lower",
        "gamma",
        "reporting_prob",
    )

    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        lo_val: float | None = None
        hi_val: float | None = None
        for lk in lower_keys:
            if isinstance(row.get(lk), (int, float)):
                lo_val = float(row[lk])
                break
        for uk in upper_keys:
            if isinstance(row.get(uk), (int, float)):
                hi_val = float(row[uk])
                break
        if lo_val is None or hi_val is None:
            continue

        lbl = f"Interval {idx + 1}"
        for lbk in label_keys:
            if row.get(lbk) is not None:
                lbl = f"γ={row[lbk]}" if lbk in {"gamma", "gamma_lower"} else str(row[lbk])
                break

        sens_param: float | str | None = None
        for pk in param_keys:
            if row.get(pk) is not None:
                raw_p = row[pk]
                sens_param = float(raw_p) if isinstance(raw_p, (int, float)) else str(raw_p)
                break

        brackets.append(
            {
                "label": lbl,
                "lower_bound": round(min(lo_val, hi_val), 6),
                "sensitivity_param": sens_param,
                "upper_bound": round(max(lo_val, hi_val), 6),
            }
        )
    return brackets


def _extract_run_chart_spec(
    method_family: str,
    estimates: dict[str, Any],
    uncertainty: dict[str, Any],
    sensitivity: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Classify an exported `AnalyticalRun` into an honest chart specification."""
    method_upper = method_family.upper()
    unc_sem = str(uncertainty.get("uncertainty_semantics", "")).upper()
    is_manski = "MANSKI" in method_upper or "PARTIAL_IDENTIFICATION" in unc_sem
    sens_obj = sensitivity or {}

    if is_manski:
        candidate_rows: list[dict[str, Any]] = []
        for list_key in (
            "bounds",
            "rows",
            "intervals",
            "sensitivity_grid",
            "reporting_sensitivity_grid",
            "units",
        ):
            val = estimates.get(list_key) if list_key in estimates else sens_obj.get(list_key)
            if isinstance(val, list):
                candidate_rows.extend(x for x in val if isinstance(x, dict))
        if (
            not candidate_rows
            and isinstance(estimates.get("lower_bound"), (int, float))
            and isinstance(estimates.get("upper_bound"), (int, float))
        ):
            candidate_rows.append(
                {
                    "label": method_family,
                    "lower_bound": estimates["lower_bound"],
                    "upper_bound": estimates["upper_bound"],
                }
            )
        brackets = _extract_manski_brackets_from_rows(candidate_rows)
        return True, {
            "forbid_central_point_line": True,
            "intervals": brackets,
            "kind": "manski_bounds",
        }

    # Empirical Bayes shrinkage unit intervals
    if isinstance(estimates.get("units"), list):
        eb_items: list[dict[str, Any]] = []
        for u in estimates["units"]:
            if not isinstance(u, dict):
                continue
            shrunk = u.get("shrunk_posterior_mean_rate", u.get("shrunk_rate"))
            crude = u.get("crude_rate")
            lo = u.get("credible_lower", u.get("lower_bound"))
            hi = u.get("credible_upper", u.get("upper_bound"))
            if isinstance(shrunk, (int, float)) and isinstance(lo, (int, float)) and isinstance(
                hi, (int, float)
            ):
                eb_items.append(
                    {
                        "crude_rate": round(float(crude), 6) if isinstance(crude, (int, float)) else None,
                        "estimate": round(float(shrunk), 6),
                        "label": str(u.get("unit_id", "unit")),
                        "lower_bound": round(float(lo), 6),
                        "upper_bound": round(float(hi), 6),
                    }
                )
        if eb_items:
            return False, {
                "forbid_central_point_line": False,
                "global_reference_rate": estimates.get("global_reference_rate"),
                "intervals": eb_items,
                "kind": "eb_shrinkage",
            }

    # Event-study / DiD / regression interval rows
    row_candidates: list[dict[str, Any]] = []
    for k in ("rows", "event_study", "cohort_time_atts"):
        if isinstance(estimates.get(k), list):
            row_candidates = [x for x in estimates[k] if isinstance(x, dict)]
            if row_candidates:
                break
    interval_items: list[dict[str, Any]] = []
    for idx, r in enumerate(row_candidates):
        est = r.get("estimate", r.get("att"))
        lo = r.get("lower_bound", r.get("ci_lower"))
        hi = r.get("upper_bound", r.get("ci_upper"))
        if isinstance(est, (int, float)) and isinstance(lo, (int, float)) and isinstance(
            hi, (int, float)
        ):
            lbl = str(r.get("term", r.get("relative_time", r.get("year", f"Term {idx + 1}"))))
            interval_items.append(
                {
                    "estimate": round(float(est), 6),
                    "label": lbl,
                    "lower_bound": round(float(lo), 6),
                    "upper_bound": round(float(hi), 6),
                }
            )
    if not interval_items and isinstance(uncertainty.get("ci_95"), list) and len(
        uncertainty["ci_95"]
    ) == 2:
        ci_lo, ci_hi = uncertainty["ci_95"]
        scalar_est = next(
            (v for v in estimates.values() if isinstance(v, (int, float))),
            None,
        )
        if isinstance(scalar_est, (int, float)) and isinstance(ci_lo, (int, float)) and isinstance(
            ci_hi, (int, float)
        ):
            interval_items.append(
                {
                    "estimate": round(float(scalar_est), 6),
                    "label": "Primary Estimate",
                    "lower_bound": round(float(ci_lo), 6),
                    "upper_bound": round(float(ci_hi), 6),
                }
            )

    return False, {
        "forbid_central_point_line": False,
        "intervals": interval_items,
        "kind": "interval_estimates",
    }


def compile_edition_viewer_payload(
    *,
    edition_dir: Path,
    edition_tag: str,
    title: str,
    exported_at_iso: str,
    license_uri: str,
    loc_sqlite_fdd_uri: str,
    ro_crate_context: str,
    core_file_digests: dict[str, str],
) -> dict[str, Any]:
    """Compile deterministic `window.__SONDERANCE_ARCHIVAL_EDITION__` payload directly from
    the exported public `archive.sqlite` and `datasets/*.parquet` files.
    """
    sqlite_path = edition_dir / "archive.sqlite"
    uri = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row

    try:
        cur = conn.cursor()
        export_year = _extract_year(exported_at_iso)

        # 1. Sources
        src_rows = cur.execute(
            "SELECT * FROM source_artifacts ORDER BY ark_id ASC"
        ).fetchall()
        sources_by_id: dict[str, dict[str, Any]] = {}
        raw_text_by_src_id: dict[str, str] = {}
        sources_out: list[dict[str, Any]] = []

        for r in src_rows:
            sid = str(r["id"])
            raw_txt = r["raw_text"] if isinstance(r["raw_text"], str) else ""
            raw_text_by_src_id[sid] = raw_txt
            tk_labels = _parse_json_col(r["tk_bc_labels_json"], [])
            comms = _parse_json_col(r["stewardship_communities_json"], [])
            cite = _build_offline_citation_receipt(
                ark_id=str(r["ark_id"]),
                item_type="webpage",
                title=str(r["title"]),
                authors=[str(r["holding_institution"] or "Archival Custodian")],
                year=_extract_year(r["reported_edtf"] or str(r["ingested_at"]), export_year),
                version="1",
                sha256_digest=str(r["content_sha256"]),
                methodology=(
                    f"SourceType={r['source_type']}; ReportedEDTF={r['reported_edtf'] or 'unspecified'}; "
                    f"Rights={r['copyright_status_uri']}"
                ),
            )
            src_item = {
                "ark_id": str(r["ark_id"]),
                "citations": cite,
                "content_sha256": str(r["content_sha256"]),
                "copyright_status_uri": str(r["copyright_status_uri"]),
                "holding_institution": r["holding_institution"],
                "id": sid,
                "ingested_at": str(r["ingested_at"]),
                "language_code": str(r["language_code"]),
                "ocr_legibility_score": r["ocr_legibility_score"],
                "provenance_chain_root_id": (
                    str(r["provenance_chain_root_id"]) if r["provenance_chain_root_id"] else None
                ),
                "reported_edtf": r["reported_edtf"],
                "risk_tier": str(r["risk_tier"]),
                "source_type": str(r["source_type"]),
                "stewardship_communities": comms,
                "title": str(r["title"]),
                "tk_bc_labels": tk_labels,
                "uri": str(r["uri"]),
            }
            sources_by_id[sid] = src_item
            sources_out.append(src_item)

        # 2. Places, PlaceLocations, PlaceRelations
        place_locs_by_pid: dict[str, list[dict[str, Any]]] = {}
        for lr in cur.execute("SELECT * FROM place_locations ORDER BY id ASC").fetchall():
            pid = str(lr["place_id"])
            place_locs_by_pid.setdefault(pid, []).append(
                {
                    "latitude": lr["latitude"],
                    "longitude": lr["longitude"],
                    "spatial_precision": str(lr["spatial_precision"]),
                    "uncertainty_radius_meters": lr["uncertainty_radius_meters"],
                    "valid_edtf": lr["valid_edtf"],
                }
            )

        place_rels_by_pid: dict[str, list[dict[str, Any]]] = {}
        for pr in cur.execute("SELECT * FROM place_relations ORDER BY id ASC").fetchall():
            cpid = str(pr["child_place_id"])
            place_rels_by_pid.setdefault(cpid, []).append(
                {
                    "parent_place_id": str(pr["parent_place_id"]),
                    "relation_type": str(pr["relation_type"]),
                    "valid_edtf": pr["valid_edtf"],
                }
            )

        places_by_id: dict[str, dict[str, Any]] = {}
        places_out: list[dict[str, Any]] = []
        for pr_row in cur.execute("SELECT * FROM places ORDER BY ark_id ASC").fetchall():
            pid = str(pr_row["id"])
            p_obj = {
                "ark_id": str(pr_row["ark_id"]),
                "attested_names": _parse_json_col(pr_row["attested_names_json"], []),
                "canonical_name": str(pr_row["canonical_name"]),
                "feature_class": str(pr_row["feature_class"]),
                "id": pid,
                "locations": place_locs_by_pid.get(pid, []),
                "relations": place_rels_by_pid.get(pid, []),
            }
            places_by_id[pid] = p_obj
            places_out.append(p_obj)

        # 3. Entities, Aliases, Community Narrative Layers
        aliases_by_eid: dict[str, list[dict[str, Any]]] = {}
        for ar in cur.execute("SELECT * FROM entity_aliases ORDER BY name_variant ASC").fetchall():
            eid = str(ar["entity_id"])
            aliases_by_eid.setdefault(eid, []).append(
                {
                    "alias_kind": str(ar["alias_kind"]),
                    "language_code": str(ar["language_code"]),
                    "name_variant": str(ar["name_variant"]),
                    "valid_edtf": ar["valid_edtf"],
                }
            )

        narratives_by_eid: dict[str, list[dict[str, Any]]] = {}
        for nr in cur.execute("SELECT * FROM community_narrative_layers ORDER BY id ASC").fetchall():
            eid = str(nr["target_entity_id"])
            narratives_by_eid.setdefault(eid, []).append(
                {
                    "citing_assertion_ids": _parse_json_col(nr["citing_assertion_ids_json"], []),
                    "community_slug": str(nr["community_slug"]),
                    "contextual_narrative": str(nr["contextual_narrative"]),
                    "perspective_title": str(nr["perspective_title"]),
                    "steward_contributor_id": str(nr["steward_contributor_id"]),
                }
            )

        entities_by_id: dict[str, dict[str, Any]] = {}
        entities_out: list[dict[str, Any]] = []
        for er in cur.execute("SELECT * FROM entities ORDER BY ark_id ASC").fetchall():
            eid = str(er["id"])
            ent_ark = str(er["ark_id"])
            ent_sha = hashlib.sha256(ent_ark.encode("utf-8")).hexdigest()
            cite = _build_offline_citation_receipt(
                ark_id=ent_ark,
                item_type="entry-encyclopedia",
                title=f"{er['canonical_label']} ({er['entity_type']})",
                authors=["Sonderance Historical Entity Registry"],
                year=_extract_year(str(er["created_at"]), export_year),
                version="1",
                sha256_digest=ent_sha,
                methodology=f"EntityType={er['entity_type']}; Wikidata={er['wikidata_qid'] or 'unlinked'}",
            )
            e_obj = {
                "aliases": aliases_by_eid.get(eid, []),
                "ark_id": ent_ark,
                "canonical_label": str(er["canonical_label"]),
                "citations": cite,
                "community_narratives": narratives_by_eid.get(eid, []),
                "description": er["description"],
                "entity_type": str(er["entity_type"]),
                "id": eid,
                "persona_cluster_id": (
                    str(er["persona_cluster_id"]) if er["persona_cluster_id"] else None
                ),
                "risk_tier": str(er["risk_tier"]),
                "stewardship_communities": _parse_json_col(er["stewardship_communities_json"], []),
                "wikidata_qid": er["wikidata_qid"],
            }
            entities_by_id[eid] = e_obj
            entities_out.append(e_obj)

        # 4. Revisions & Evidence Links
        revisions_by_id: dict[str, sqlite3.Row] = {
            str(rr["id"]): rr
            for rr in cur.execute("SELECT * FROM assertion_revisions ORDER BY version_number ASC").fetchall()
        }
        links_by_rev_id: dict[str, list[sqlite3.Row]] = {}
        for lnk in cur.execute("SELECT * FROM assertion_evidence_links ORDER BY id ASC").fetchall():
            links_by_rev_id.setdefault(str(lnk["assertion_revision_id"]), []).append(lnk)

        span_rows_by_id: dict[str, sqlite3.Row] = {
            str(sr["id"]): sr
            for sr in cur.execute("SELECT * FROM evidence_spans ORDER BY ark_id ASC").fetchall()
        }

        # 5. Assertions (linking to spans, entities, places, 5D epistemic vectors & EDTF bounds)
        assertions_out: list[dict[str, Any]] = []
        linked_assertions_by_span_id: dict[str, list[dict[str, Any]]] = {}

        for asrt_r in cur.execute("SELECT * FROM assertions ORDER BY ark_id ASC").fetchall():
            cur_rev_id = str(asrt_r["current_revision_id"]) if asrt_r["current_revision_id"] else None
            if not cur_rev_id or cur_rev_id not in revisions_by_id:
                continue
            rev_r = revisions_by_id[cur_rev_id]
            aid = str(asrt_r["id"])
            subj_id = str(asrt_r["subject_entity_id"])
            obj_id = str(asrt_r["object_entity_id"]) if asrt_r["object_entity_id"] else None
            pl_id = str(asrt_r["place_id"]) if asrt_r["place_id"] else None

            subj_label = entities_by_id.get(subj_id, {}).get("canonical_label", subj_id)
            obj_label = entities_by_id.get(obj_id, {}).get("canonical_label") if obj_id else None
            place_name = places_by_id.get(pl_id, {}).get("canonical_name") if pl_id else None

            ev_links_out: list[dict[str, Any]] = []
            for lnk_r in links_by_rev_id.get(cur_rev_id, []):
                sp_id = str(lnk_r["evidence_span_id"])
                sp_row = span_rows_by_id.get(sp_id)
                if sp_row is None:
                    continue
                ev_links_out.append(
                    {
                        "note": lnk_r["note"],
                        "span_ark": str(sp_row["ark_id"]),
                        "span_id": sp_id,
                        "stance": str(lnk_r["stance"]),
                    }
                )
                linked_assertions_by_span_id.setdefault(sp_id, []).append(
                    {
                        "assertion_ark": str(asrt_r["ark_id"]),
                        "assertion_id": aid,
                        "comprehension_mode": str(rev_r["comprehension_mode"]),
                        "evidentiary_status": str(rev_r["evidentiary_status"]),
                        "polarity": str(rev_r["polarity"]),
                        "predicate": str(asrt_r["predicate"]),
                        "stance": str(lnk_r["stance"]),
                        "subject_label": subj_label,
                        "summary_statement": str(rev_r["summary_statement"]),
                        "valid_edtf": str(rev_r["valid_edtf"]),
                    }
                )

            authors = [str(rev_r["created_by"])]
            if rev_r["reviewed_by"]:
                authors.append(str(rev_r["reviewed_by"]))
            cite = _build_offline_citation_receipt(
                ark_id=str(asrt_r["ark_id"]),
                item_type="entry-encyclopedia",
                title=f"Historical Assertion v{rev_r['version_number']}: {str(rev_r['summary_statement'])[:96]}",
                authors=authors,
                year=_extract_year(str(rev_r["ingested_at"]), export_year),
                version=str(rev_r["version_number"]),
                sha256_digest=str(rev_r["canonical_sha256"]),
                methodology=(
                    f"ComprehensionMode={rev_r['comprehension_mode']}; "
                    f"EvidentiaryStatus={rev_r['evidentiary_status']}; "
                    f"Polarity={rev_r['polarity']}; ValidEDTF={rev_r['valid_edtf']}"
                ),
            )

            assertions_out.append(
                {
                    "ark_id": str(asrt_r["ark_id"]),
                    "canonical_sha256": str(rev_r["canonical_sha256"]),
                    "change_rationale": str(rev_r["change_rationale"]),
                    "citations": cite,
                    "comprehension_mode": str(rev_r["comprehension_mode"]),
                    "created_by": str(rev_r["created_by"]),
                    "epistemic_effective_edtf": rev_r["epistemic_effective_edtf"],
                    "epistemic_vector": _parse_json_col(rev_r["epistemic_vector_json"], {}),
                    "evidence_links": ev_links_out,
                    "evidentiary_status": str(rev_r["evidentiary_status"]),
                    "id": aid,
                    "ingested_at": str(rev_r["ingested_at"]),
                    "object_entity_id": obj_id,
                    "object_label": obj_label,
                    "object_value": _parse_json_col(asrt_r["object_value_json"], None),
                    "place_id": pl_id,
                    "place_name": place_name,
                    "polarity": str(rev_r["polarity"]),
                    "predicate": str(asrt_r["predicate"]),
                    "publication_state": str(asrt_r["publication_state"]),
                    "reviewed_by": rev_r["reviewed_by"],
                    "revision_ark_id": str(rev_r["ark_id"]),
                    "risk_tier": str(asrt_r["risk_tier"]),
                    "salted_commitment_hex": str(rev_r["salted_commitment_hex"]),
                    "stewardship_communities": _parse_json_col(
                        asrt_r["stewardship_communities_json"], []
                    ),
                    "subject_entity_id": subj_id,
                    "subject_label": subj_label,
                    "summary_statement": str(rev_r["summary_statement"]),
                    "valid_bounds": {
                        "max_end": int(rev_r["valid_max_end"]),
                        "max_start": int(rev_r["valid_max_start"]),
                        "min_end": int(rev_r["valid_min_end"]),
                        "min_start": int(rev_r["valid_min_start"]),
                        "precision": str(rev_r["valid_precision"]),
                        "set_semantics": str(rev_r["valid_set_semantics"]),
                    },
                    "valid_edtf": str(rev_r["valid_edtf"]),
                    "version_number": int(rev_r["version_number"]),
                }
            )

        # 6. EvidenceSpans (with derived diplomatic prefix/suffix context, IIIF xywh, and citation receipt)
        spans_out: list[dict[str, Any]] = []
        for sp_id, sp_r in span_rows_by_id.items():
            src_id = str(sp_r["source_id"])
            src_meta = sources_by_id.get(src_id, {})
            src_raw = raw_text_by_src_id.get(src_id, "")
            exact_q = str(sp_r["exact_quote"])
            c_start = int(sp_r["char_start"]) if sp_r["char_start"] is not None else None
            c_end = int(sp_r["char_end"]) if sp_r["char_end"] is not None else None

            prefix_ctx = sp_r["prefix_context"]
            suffix_ctx = sp_r["suffix_context"]
            if src_raw:
                if prefix_ctx is None and c_start is not None and 0 <= c_start <= len(src_raw):
                    prefix_ctx = src_raw[max(0, c_start - 140) : c_start]
                if suffix_ctx is None and c_end is not None and 0 <= c_end <= len(src_raw):
                    suffix_ctx = src_raw[c_end : min(len(src_raw), c_end + 140)]

            iiif_xywh = sp_r["iiif_xywh"]
            cite = _build_offline_citation_receipt(
                ark_id=str(sp_r["ark_id"]),
                item_type="manuscript",
                title=f"Primary Witness Span from {src_meta.get('title', 'Archival Witness')}",
                authors=[str(src_meta.get("holding_institution") or "Archival Custodian")],
                year=_extract_year(
                    src_meta.get("reported_edtf") or str(sp_r["created_at"]), export_year
                ),
                version="1",
                sha256_digest=str(sp_r["span_sha256"]),
                methodology=(
                    f"SourceARK={src_meta.get('ark_id', '')}; "
                    f"SourceSHA256={str(src_meta.get('content_sha256', ''))[:16]}; "
                    f"CharOffsets={c_start}..{c_end}; IIIF_XYWH={iiif_xywh or 'none'}"
                ),
            )
            spans_out.append(
                {
                    "ark_id": str(sp_r["ark_id"]),
                    "char_end": c_end,
                    "char_start": c_start,
                    "citations": cite,
                    "contains_harmful_historical_language": bool(
                        sp_r["contains_harmful_historical_language"]
                    ),
                    "copyright_status_uri": str(src_meta.get("copyright_status_uri", "")),
                    "exact_quote": exact_q,
                    "holding_institution": src_meta.get("holding_institution"),
                    "id": sp_id,
                    "iiif_canvas_uri": sp_r["iiif_canvas_uri"],
                    "iiif_region": _parse_iiif_xywh(iiif_xywh),
                    "iiif_xywh": iiif_xywh,
                    "is_uncertain_transcription": bool(sp_r["is_uncertain_transcription"]),
                    "linked_assertions": linked_assertions_by_span_id.get(sp_id, []),
                    "prefix_context": prefix_ctx,
                    "risk_tier": str(src_meta.get("risk_tier", "R0_PUBLIC_ARCHIVAL")),
                    "source_ark_id": str(src_meta.get("ark_id", "")),
                    "source_content_sha256": str(src_meta.get("content_sha256", "")),
                    "source_id": src_id,
                    "source_reported_edtf": src_meta.get("reported_edtf"),
                    "source_title": str(src_meta.get("title", "")),
                    "source_type": str(src_meta.get("source_type", "")),
                    "source_uri": str(src_meta.get("uri", "")),
                    "span_sha256": str(sp_r["span_sha256"]),
                    "stewardship_communities": src_meta.get("stewardship_communities", []),
                    "suffix_context": suffix_ctx,
                    "tk_bc_labels": src_meta.get("tk_bc_labels", []),
                    "translation_en": sp_r["translation_en"],
                }
            )

        # 7. Historical Relationships
        relationships_out: list[dict[str, Any]] = []
        for rel_r in cur.execute("SELECT * FROM historical_relationships ORDER BY ark_id ASC").fetchall():
            fid = str(rel_r["from_entity_id"])
            tid = str(rel_r["to_entity_id"])
            relationships_out.append(
                {
                    "ark_id": str(rel_r["ark_id"]),
                    "backing_assertion_id": (
                        str(rel_r["backing_assertion_id"]) if rel_r["backing_assertion_id"] else None
                    ),
                    "competing_assertion_id": (
                        str(rel_r["competing_assertion_id"])
                        if rel_r["competing_assertion_id"]
                        else None
                    ),
                    "epistemic_relation_type": rel_r["epistemic_relation_type"],
                    "from_entity_id": fid,
                    "from_label": entities_by_id.get(fid, {}).get("canonical_label", fid),
                    "id": str(rel_r["id"]),
                    "rationale": str(rel_r["rationale"]),
                    "relation_type": str(rel_r["relation_type"]),
                    "relationship_semantics": str(rel_r["relationship_semantics"]),
                    "to_entity_id": tid,
                    "to_label": entities_by_id.get(tid, {}).get("canonical_label", tid),
                    "valid_edtf": rel_r["valid_edtf"],
                }
            )

        # 8. SKOS-XL Vocabulary (reparative display: hide derogatory slurs from public UI facets)
        skos_out: list[dict[str, Any]] = []
        for sc_r in cur.execute("SELECT * FROM skos_concepts ORDER BY ark_id ASC").fetchall():
            raw_labels = _parse_json_col(sc_r["labels_xl_json"], [])
            alt_labels: list[dict[str, str]] = []
            redacted_slur_count = 0
            for lbl in raw_labels:
                if not isinstance(lbl, dict):
                    continue
                lit = lbl.get("literal_form") or lbl.get("literal")
                role = str(lbl.get("lexical_role") or lbl.get("role") or "VARIANT")
                if not isinstance(lit, str):
                    continue
                if role == "DEROGATORY_HISTORICAL_SLUR":
                    redacted_slur_count += 1
                else:
                    alt_labels.append({"lexical_role": role, "literal_form": lit})
            skos_out.append(
                {
                    "alt_labels": alt_labels,
                    "ark_id": str(sc_r["ark_id"]),
                    "concept_slug": str(sc_r["concept_slug"]),
                    "id": str(sc_r["id"]),
                    "pref_label_en": str(sc_r["pref_label_en"]),
                    "redacted_derogatory_count": redacted_slur_count,
                    "scheme_code": str(sc_r["scheme_code"]),
                    "scope_note": sc_r["scope_note"],
                }
            )

        # 9. Datasets (compiled from archive.sqlite + exported datasets/*.parquet frames)
        datasets_by_id: dict[str, dict[str, Any]] = {}
        datasets_out: list[dict[str, Any]] = []
        for ds_r in cur.execute("SELECT * FROM statistical_datasets ORDER BY ark_id ASC").fetchall():
            did = str(ds_r["id"])
            rel_pq = str(ds_r["parquet_cas_relpath"])
            pq_file = edition_dir / rel_pq
            sample_rows: list[dict[str, Any]] = []
            numeric_summaries: dict[str, dict[str, float]] = {}

            if pq_file.is_file():
                arrow_tbl = pq.read_table(pq_file)
                all_rows = arrow_tbl.to_pylist()
                sample_rows = [_sanitize_for_jcs(row) for row in all_rows[:50]]
                for col_name in arrow_tbl.column_names:
                    vals = [
                        float(r[col_name])
                        for r in all_rows
                        if isinstance(r.get(col_name), (int, float))
                        and not isinstance(r.get(col_name), bool)
                    ]
                    if vals:
                        numeric_summaries[col_name] = {
                            "count": float(len(vals)),
                            "max": round(max(vals), 6),
                            "mean": round(sum(vals) / len(vals), 6),
                            "min": round(min(vals), 6),
                        }

            schema_dict = _parse_json_col(ds_r["schema_json"], {})
            cite = _build_offline_citation_receipt(
                ark_id=str(ds_r["ark_id"]),
                item_type="dataset",
                title=str(ds_r["title"]),
                authors=["Sonderance Societal Dynamics Infrastructure"],
                year=_extract_year(str(ds_r["created_at"]), export_year),
                version=str(ds_r["version"]),
                sha256_digest=str(ds_r["parquet_sha256"]),
                methodology=(
                    f"Unit={ds_r['unit_of_analysis']}; Denominator={ds_r['denominator_methodology']}; "
                    f"Missingness={ds_r['missingness_regime']}"
                ),
            )
            ds_item = {
                "archive_relpath": rel_pq,
                "ark_id": str(ds_r["ark_id"]),
                "citations": cite,
                "column_count": len(schema_dict),
                "denominator_methodology": str(ds_r["denominator_methodology"]),
                "geographic_scope": str(ds_r["geographic_scope"]),
                "id": did,
                "known_measurement_breaks": _parse_json_col(
                    ds_r["known_measurement_breaks_json"], []
                ),
                "license_uri": str(ds_r["license_uri"]),
                "missingness_regime": str(ds_r["missingness_regime"]),
                "numeric_summaries": numeric_summaries,
                "parquet_sha256": str(ds_r["parquet_sha256"]),
                "row_count": int(ds_r["row_count"]),
                "sample_rows": sample_rows,
                "schema": schema_dict,
                "slug": str(ds_r["slug"]),
                "source_modality": str(ds_r["source_modality"]),
                "temporal_coverage_edtf": str(ds_r["temporal_coverage_edtf"]),
                "title": str(ds_r["title"]),
                "unit_of_analysis": str(ds_r["unit_of_analysis"]),
                "universe_definition": str(ds_r["universe_definition"]),
                "version": str(ds_r["version"]),
            }
            datasets_by_id[did] = ds_item
            datasets_out.append(ds_item)

        # 10. Analytical Runs (including Manski partial-identification runs with forbid_central_point_line=True)
        runs_out: list[dict[str, Any]] = []
        for run_r in cur.execute("SELECT * FROM analytical_runs ORDER BY ark_id ASC").fetchall():
            did = str(run_r["dataset_id"])
            estimates_obj = _parse_json_col(run_r["estimates_json"], {})
            uncertainty_obj = _parse_json_col(run_r["uncertainty_json"], {})
            sensitivity_obj = _parse_json_col(run_r["sensitivity_json"], {})
            forbid_central, chart_spec = _extract_run_chart_spec(
                str(run_r["method_family"]), estimates_obj, uncertainty_obj, sensitivity_obj
            )
            cite = _build_offline_citation_receipt(
                ark_id=str(run_r["ark_id"]),
                item_type="report",
                title=f"Analytical Run ({run_r['method_family']}): {str(run_r['research_question'])[:80]}",
                authors=["Sonderance Societal Dynamics Engine"],
                year=_extract_year(str(run_r["created_at"]), export_year),
                version=str(run_r["code_version"]),
                sha256_digest=str(run_r["canonical_sha256"]),
                methodology=(
                    f"Method={run_r['method_family']}; EpistemicRung={run_r['epistemic_rung']}; "
                    f"SpecSHA256={run_r['spec_sha256']}"
                ),
            )
            runs_out.append(
                {
                    "ark_id": str(run_r["ark_id"]),
                    "canonical_sha256": str(run_r["canonical_sha256"]),
                    "chart_spec": chart_spec,
                    "citations": cite,
                    "code_version": str(run_r["code_version"]),
                    "dataset_id": did,
                    "dataset_title": datasets_by_id.get(did, {}).get("title", did),
                    "diagnostics": _parse_json_col(run_r["diagnostics_json"], {}),
                    "epistemic_rung": str(run_r["epistemic_rung"]),
                    "estimates": estimates_obj,
                    "forbid_central_point_line": forbid_central,
                    "freshness_status": str(run_r["freshness_status"]),
                    "id": str(run_r["id"]),
                    "limitations": _parse_json_col(run_r["limitations_json"], []),
                    "method_family": str(run_r["method_family"]),
                    "research_question": str(run_r["research_question"]),
                    "sensitivity": _parse_json_col(run_r["sensitivity_json"], {}),
                    "spec_ast": _parse_json_col(run_r["spec_ast_json"], {}),
                    "spec_sha256": str(run_r["spec_sha256"]),
                    "uncertainty": uncertainty_obj,
                }
            )

        # 11. Pre-registered Forecasts & 5-Gate Methodological Abstentions (Manski fallback bounds)
        forecasts_out: list[dict[str, Any]] = []
        for fc_r in cur.execute("SELECT * FROM forecast_registrations ORDER BY ark_id ASC").fetchall():
            did = str(fc_r["dataset_id"])
            manski_fallback = _parse_json_col(fc_r["manski_bounds_fallback_json"], [])
            normalized_brackets = _extract_manski_brackets_from_rows(
                manski_fallback if isinstance(manski_fallback, list) else []
            )
            gate_passed = bool(fc_r["eligibility_gate_passed"])
            label = (
                "Pre-Registered Probabilistic Forecast"
                if gate_passed
                else "Methodological Forecast Abstention & Manski Bounds"
            )
            cite = _build_offline_citation_receipt(
                ark_id=str(fc_r["ark_id"]),
                item_type="report",
                title=f"{label}: {fc_r['target_quantity']} ({fc_r['geographic_scope']})",
                authors=["Sonderance Forecasting & Partial-ID Registry"],
                year=_extract_year(str(fc_r["preregistered_at"]), export_year),
                version="1",
                sha256_digest=str(fc_r["preregistration_sha256"]),
                methodology=(
                    f"Training={fc_r['training_period']}; Horizon={fc_r['horizon_periods']}; "
                    f"GatePassed={gate_passed}"
                ),
            )
            forecasts_out.append(
                {
                    "abstention_rationale": fc_r["abstention_rationale"],
                    "ark_id": str(fc_r["ark_id"]),
                    "backtest_metrics": _parse_json_col(fc_r["backtest_metrics_json"], {}),
                    "citations": cite,
                    "dataset_id": did,
                    "dataset_title": datasets_by_id.get(did, {}).get("title", did),
                    "eligibility_gate_passed": gate_passed,
                    "failed_gate_code": fc_r["failed_gate_code"],
                    "forbid_central_point_line": True,
                    "forecast_intervals": _parse_json_col(fc_r["forecast_intervals_json"], []),
                    "freshness_status": str(fc_r["freshness_status"]),
                    "geographic_scope": str(fc_r["geographic_scope"]),
                    "horizon_periods": int(fc_r["horizon_periods"]),
                    "id": str(fc_r["id"]),
                    "invalidation_conditions": _parse_json_col(
                        fc_r["invalidation_conditions_json"], []
                    ),
                    "limitations": _parse_json_col(fc_r["limitations_json"], []),
                    "manski_bounds_fallback": manski_fallback,
                    "normalized_manski_brackets": normalized_brackets,
                    "preregistered_at": str(fc_r["preregistered_at"]),
                    "preregistration_sha256": str(fc_r["preregistration_sha256"]),
                    "target_quantity": str(fc_r["target_quantity"]),
                    "training_period": str(fc_r["training_period"]),
                }
            )

        # 12. Syntheses (UnderstandingPlan v1 artifacts)
        syntheses_out: list[dict[str, Any]] = []
        for syn_r in cur.execute("SELECT * FROM synthesis_artifacts ORDER BY ark_id ASC").fetchall():
            syntheses_out.append(
                {
                    "ark_id": str(syn_r["ark_id"]),
                    "canonical_sha256": str(syn_r["canonical_sha256"]),
                    "freshness_status": str(syn_r["freshness_status"]),
                    "id": str(syn_r["id"]),
                    "modality": str(syn_r["modality"]),
                    "plan_payload": _parse_json_col(syn_r["plan_payload_json"], {}),
                    "title": str(syn_r["title"]),
                }
            )

        # 13. Salted Envelope Merkle Publication Snapshots
        snapshots_out: list[dict[str, Any]] = []
        for snap_r in cur.execute(
            "SELECT * FROM publication_snapshots ORDER BY ark_id ASC"
        ).fetchall():
            leaves = _parse_json_col(snap_r["leaf_commitments_json"], [])
            snapshots_out.append(
                {
                    "ark_id": str(snap_r["ark_id"]),
                    "edition_tag": str(snap_r["edition_tag"]),
                    "id": str(snap_r["id"]),
                    "leaf_commitments": leaves,
                    "leaf_count": len(leaves) if isinstance(leaves, list) else 0,
                    "license_uri": str(snap_r["license_uri"]),
                    "merkle_root_sha256": str(snap_r["merkle_root_sha256"]),
                    "published_at": str(snap_r["published_at"]),
                    "responsible_contributors": _parse_json_col(
                        snap_r["responsible_contributors_json"], []
                    ),
                    "title": str(snap_r["title"]),
                }
            )
    finally:
        conn.close()

    payload = {
        "analytical_runs": runs_out,
        "assertions": assertions_out,
        "datasets": datasets_out,
        "edition_metadata": {
            "counts": {
                "analytical_runs": len(runs_out),
                "assertions": len(assertions_out),
                "datasets": len(datasets_out),
                "entities": len(entities_out),
                "evidence_spans": len(spans_out),
                "forecasts": len(forecasts_out),
                "places": len(places_out),
                "relationships": len(relationships_out),
                "skos_concepts": len(skos_out),
                "snapshots": len(snapshots_out),
                "sources": len(sources_out),
                "syntheses": len(syntheses_out),
            },
            "edition_tag": edition_tag,
            "exported_at": exported_at_iso,
            "license_uri": license_uri,
            "loc_sqlite_fdd_uri": loc_sqlite_fdd_uri,
            "ro_crate_context": ro_crate_context,
            "title": title,
        },
        "entities": entities_out,
        "evidence_spans": spans_out,
        "forecasts": forecasts_out,
        "integrity_audit": {
            "core_file_digests": dict(sorted(core_file_digests.items())),
            "hash_algorithm": "SHA-256",
            "merkle_domain_separation": "RFC-6962 (0x00 leaf / 0x01 internal, HMAC-SHA256 salted envelope)",
        },
        "places": places_out,
        "relationships": relationships_out,
        "schema_version": "sonderance.static_edition.v1",
        "skos_vocabulary": skos_out,
        "snapshots": snapshots_out,
        "sources": sources_out,
        "syntheses": syntheses_out,
    }
    return _sanitize_for_jcs(payload)


def _render_index_html(*, title: str, edition_tag: str) -> str:
    safe_title = (
        title.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    safe_tag = (
        edition_tag.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self';">
  <title>{safe_title} — Offline Archival Reader ({safe_tag})</title>
  <link rel="stylesheet" href="viewer/styles.css">
</head>
<body>
  <a class="skip-link" href="#main-workspace">Skip to archival reader workspace</a>

  <header class="edition-header" role="banner">
    <div class="header-inner">
      <div class="brand-line">
        <span class="monograph-kicker">PROJECT SONDERANCE · 30-YEAR SELF-CONTAINED ARCHIVAL EDITION</span>
        <span class="offline-pill" title="Zero external CDN, font, or cloud API dependencies">100% OFFLINE LONGEVITY</span>
      </div>
      <h1 id="edition-title">{safe_title}</h1>
      <p class="edition-subtitle" id="edition-subtitle">
        Edition <code id="edition-tag-badge">{safe_tag}</code> · Library of Congress Recommended Formats
        (<code>archive.sqlite</code> fdd000461 · Apache Parquet · W3C Web Annotation / PROV-O JSON-LD 1.1 · RO-Crate 1.2)
      </p>
      <div class="summary-counters" id="edition-counters" aria-label="Exported edition record counts"></div>
    </div>
  </header>

  <nav class="workspace-tabs" aria-label="Archival Reader Sections">
    <div class="tabs-inner" role="tablist">
      <button type="button" role="tab" id="tab-btn-knowledge" aria-selected="true" aria-controls="panel-knowledge" class="tab-btn active" data-tab="knowledge">
        1. Assertions, Entities &amp; Search
      </button>
      <button type="button" role="tab" id="tab-btn-witnesses" aria-selected="false" aria-controls="panel-witnesses" class="tab-btn" data-tab="witnesses">
        2. Primary Witness Inspector
      </button>
      <button type="button" role="tab" id="tab-btn-quantitative" aria-selected="false" aria-controls="panel-quantitative" class="tab-btn" data-tab="quantitative">
        3. Quantitative &amp; Manski Bounds
      </button>
      <button type="button" role="tab" id="tab-btn-integrity" aria-selected="false" aria-controls="panel-integrity" class="tab-btn" data-tab="integrity">
        4. Cryptographic Integrity Audit
      </button>
    </div>
  </nav>

  <main id="main-workspace" class="workspace-container" role="main">
    <!-- TAB 1: ASSERTIONS, ENTITIES & INSTANT SEARCH -->
    <section id="panel-knowledge" role="tabpanel" aria-labelledby="tab-btn-knowledge" class="tab-panel active">
      <div class="filter-bar" role="search" aria-label="Filter exported historical records">
        <div class="filter-field filter-grow">
          <label for="search-input">Full-Text Search (Assertions, Entities, Aliases &amp; Verbatim Witness Quotes)</label>
          <input type="search" id="search-input" placeholder="Search historical claims, statutes, places, witnesses, or ARK identifiers..." autocomplete="off">
        </div>
        <div class="filter-field">
          <label for="kind-filter">Record Kind</label>
          <select id="kind-filter">
            <option value="ALL">All Exported Records</option>
            <option value="ASSERTION">Historical Assertions</option>
            <option value="EVIDENCE_SPAN">Primary Witness Spans</option>
            <option value="ENTITY">Entities &amp; Narratives</option>
            <option value="VOCAB">SKOS-XL Controlled Terms</option>
          </select>
        </div>
        <div class="filter-field">
          <label for="epistemic-filter">Epistemic / Modality Filter</label>
          <select id="epistemic-filter">
            <option value="ALL">All Epistemic States</option>
            <option value="CORROBORATED_MULTI_SOURCE">Corroborated Multi-Source</option>
            <option value="PRIMARY_CONTEMPORANEOUS">Primary Contemporaneous</option>
            <option value="SINGLE_SOURCE_UNCORROBORATED">Single-Source Uncorroborated</option>
            <option value="CONTESTED_MULTI_PERSPECTIVE">Contested Multi-Perspective</option>
            <option value="SOURCE_INTENDED_MEANING">Source-Intended Claim (CRMinf I13)</option>
            <option value="DOCUMENTED_ABSENCE_OF_EVIDENCE">Documented Absence (NA != 0)</option>
          </select>
        </div>
        <div class="filter-field">
          <label for="entity-filter">Focal Entity</label>
          <select id="entity-filter">
            <option value="ALL">All Historical Entities</option>
          </select>
        </div>
      </div>

      <div id="search-status-line" class="status-line" aria-live="polite"></div>
      <div id="knowledge-results" class="cards-stack"></div>
    </section>

    <!-- TAB 2: SPLIT-SCREEN PRIMARY WITNESS INSPECTOR -->
    <section id="panel-witnesses" role="tabpanel" aria-labelledby="tab-btn-witnesses" class="tab-panel" hidden>
      <div class="split-inspector">
        <aside class="witness-list-pane" aria-label="Exported primary witness passages">
          <div class="pane-header">
            <h2>Primary Witness Spans</h2>
            <input type="search" id="witness-filter-input" placeholder="Filter witness quotes or sources..." aria-label="Filter witness passages">
          </div>
          <div id="witness-list" class="witness-list" role="listbox" aria-label="Select a primary witness span"></div>
        </aside>
        <article class="witness-detail-pane" id="witness-detail-pane" aria-live="polite">
          <p class="empty-note">Select a primary witness span on the left to inspect diplomatic quotes, character offsets, IIIF scan regions, and scholarly citations.</p>
        </article>
      </div>
    </section>

    <!-- TAB 3: QUANTITATIVE & MANSKI PARTIAL-IDENTIFICATION BOUNDS -->
    <section id="panel-quantitative" role="tabpanel" aria-labelledby="tab-btn-quantitative" class="tab-panel" hidden>
      <div class="quant-intro">
        <h2>Observation-Aware Econometrics, Pre-Registered Forecasts &amp; Manski Partial-ID Bounds</h2>
        <p>
          In accordance with partial-identification econometrics (Manski 1990, 2003, 2013), structural ignorance intervals
          render <strong>exclusively</strong> as <code>[lower_bound, upper_bound]</code> identification brackets with
          <code>forbid_central_point_line = true</code>—never fabricating a central point trend across missing-not-at-random archival regimes.
        </p>
      </div>
      <div id="forecasts-container" class="cards-stack"></div>
      <div id="runs-container" class="cards-stack"></div>
      <div id="datasets-container" class="cards-stack"></div>
    </section>

    <!-- TAB 4: CRYPTOGRAPHIC INTEGRITY AUDIT -->
    <section id="panel-integrity" role="tabpanel" aria-labelledby="tab-btn-integrity" class="tab-panel" hidden>
      <div class="integrity-grid">
        <div class="card">
          <h2>Browser SHA-256 Bit-Level File Verifier (<code>SubtleCrypto</code>)</h2>
          <p>
            Verify any file inside this archival edition (<code>archive.sqlite</code>, <code>knowledge_graph.jsonld</code>,
            <code>datasets/*.parquet</code>, <code>MANIFEST.sha256</code>) directly in your browser with zero server calls.
          </p>
          <div id="file-drop-zone" class="drop-zone" tabindex="0" role="button" aria-label="Drop archival edition files here or choose files to verify SHA-256 digests">
            <p class="drop-zone-title">Drag &amp; drop edition files here (including <code>MANIFEST.sha256</code>)</p>
            <p class="drop-zone-sub">or select local files from this edition directory:</p>
            <input type="file" id="integrity-file-input" multiple aria-label="Choose edition files for SHA-256 verification">
          </div>
          <div id="verification-results" class="verification-results" aria-live="polite"></div>
        </div>

        <div class="card">
          <h2>Salted Envelope RFC 6962 Merkle Publication Snapshots</h2>
          <div id="merkle-snapshots-list"></div>
        </div>
      </div>

      <div class="card">
        <h2>Recorded Edition File Digests (<code>SHA-256</code>)</h2>
        <div id="manifest-digests-table-wrap"></div>
      </div>
    </section>
  </main>

  <footer class="edition-footer" role="contentinfo">
    <div class="footer-inner">
      <p>
        <strong>Project Sonderance Archival Edition</strong> · Preserved under UVic Endings Principles &amp; POSI v2.0 Open Scholarly Infrastructure commitments.
        All sensitive living-person records, unapproved machine candidates, and restricted cultural materials are excluded prior to export.
      </p>
    </div>
  </footer>

  <script defer src="viewer/edition_data.js"></script>
  <script defer src="viewer/app.js"></script>
</body>
</html>
"""


_STYLES_CSS = """/* Sonderance 30-Year Offline Archival Edition Reader Stylesheet
 * Zero external fonts, zero CDN imports, WCAG AA+ contrast, museum monograph typography.
 */
:root {
  --bg-paper: #faf8f3;
  --bg-card: #ffffff;
  --bg-subtle: #f2eee4;
  --bg-quote: #f7f3e8;
  --ink-primary: #181715;
  --ink-secondary: #45423b;
  --ink-muted: #666157;
  --border-hairline: #d6cfc0;
  --border-strong: #9c9382;
  --accent-navy: #1b365d;
  --accent-terracotta: #7c2d12;
  --accent-forest: #1e5631;
  --accent-amber: #78350f;
  --badge-corroborated-bg: #e6f2ea;
  --badge-corroborated-fg: #144524;
  --badge-contested-bg: #fdf0e6;
  --badge-contested-fg: #7c2d12;
  --badge-neutral-bg: #eaeef5;
  --badge-neutral-fg: #1b365d;
  --font-serif: "Iowan Old Style", "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif;
  --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}

*, *::before, *::after {
  box-sizing: border-box;
}

body {
  margin: 0;
  padding: 0;
  background-color: var(--bg-paper);
  color: var(--ink-primary);
  font-family: var(--font-serif);
  font-size: 16px;
  line-height: 1.6;
}

.skip-link {
  position: absolute;
  left: -9999px;
  top: 0;
  background: var(--accent-navy);
  color: #ffffff;
  padding: 0.5rem 1rem;
  font-family: var(--font-sans);
  z-index: 1000;
}
.skip-link:focus {
  left: 0.75rem;
  top: 0.75rem;
}

code, pre, .mono {
  font-family: var(--font-mono);
  font-size: 0.86em;
}

.edition-header {
  background: #192333;
  color: #f8f6f0;
  border-bottom: 3px solid #8c6d46;
  padding: 1.75rem 1.5rem 1.4rem;
}

.header-inner, .tabs-inner, .workspace-container, .footer-inner {
  max-width: 1320px;
  margin: 0 auto;
}

.brand-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.5rem;
}

.monograph-kicker {
  font-family: var(--font-sans);
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: #dfd5c2;
}

.offline-pill {
  font-family: var(--font-mono);
  font-size: 0.74rem;
  background: #254432;
  color: #e3f7eb;
  border: 1px solid #498261;
  padding: 0.2rem 0.6rem;
  border-radius: 3px;
}

.edition-header h1 {
  margin: 0.2rem 0 0.45rem;
  font-size: 1.85rem;
  font-weight: 600;
  line-height: 1.25;
  color: #ffffff;
}

.edition-subtitle {
  margin: 0 0 1rem;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  color: #d7d2c8;
}

.edition-subtitle code {
  background: rgba(255, 255, 255, 0.12);
  padding: 0.1rem 0.38rem;
  border-radius: 3px;
  color: #fff8e7;
}

.summary-counters {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem;
  font-family: var(--font-sans);
}

.counter-chip {
  background: rgba(255, 255, 255, 0.09);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 4px;
  padding: 0.28rem 0.65rem;
  font-size: 0.82rem;
  color: #f4f1ea;
}
.counter-chip strong {
  font-family: var(--font-mono);
  color: #ffffff;
  margin-right: 0.25rem;
}

.workspace-tabs {
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border-hairline);
  padding: 0 1.5rem;
}

.tabs-inner {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
}

.tab-btn {
  appearance: none;
  background: transparent;
  border: none;
  border-bottom: 3px solid transparent;
  padding: 0.85rem 1.05rem;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ink-secondary);
  cursor: pointer;
}

.tab-btn:hover {
  color: var(--ink-primary);
  background: rgba(0, 0, 0, 0.03);
}

.tab-btn:focus-visible, input:focus-visible, select:focus-visible, .btn:focus-visible, .drop-zone:focus-visible {
  outline: 2px solid var(--accent-navy);
  outline-offset: 2px;
}

.tab-btn.active {
  color: var(--accent-navy);
  border-bottom-color: var(--accent-navy);
  background: var(--bg-paper);
}

.workspace-container {
  padding: 1.5rem;
  min-height: 68vh;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 0.85rem;
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-radius: 5px;
  padding: 1rem;
  margin-bottom: 1rem;
  font-family: var(--font-sans);
}

.filter-field {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  min-width: 190px;
}

.filter-grow {
  flex: 1 1 320px;
}

.filter-field label {
  font-size: 0.78rem;
  font-weight: 700;
  color: var(--ink-secondary);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.filter-field input, .filter-field select, .pane-header input {
  font-family: var(--font-sans);
  font-size: 0.92rem;
  padding: 0.5rem 0.65rem;
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  background: #ffffff;
  color: var(--ink-primary);
}

.status-line {
  font-family: var(--font-sans);
  font-size: 0.86rem;
  color: var(--ink-secondary);
  margin-bottom: 0.85rem;
}

.cards-stack {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  margin-bottom: 1.5rem;
}

.card {
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-radius: 5px;
  padding: 1.2rem 1.35rem;
  box-shadow: 0 1px 2px rgba(24, 23, 21, 0.04);
}

.card h2, .card h3 {
  margin-top: 0;
  line-height: 1.3;
}

.card-header-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 0.6rem;
  margin-bottom: 0.55rem;
}

.badge-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  font-family: var(--font-sans);
}

.badge {
  display: inline-block;
  font-family: var(--font-sans);
  font-size: 0.74rem;
  font-weight: 700;
  padding: 0.18rem 0.52rem;
  border-radius: 3px;
  letter-spacing: 0.03em;
  border: 1px solid transparent;
}

.badge-corroborated {
  background: var(--badge-corroborated-bg);
  color: var(--badge-corroborated-fg);
  border-color: #9ec8ab;
}

.badge-contested {
  background: var(--badge-contested-bg);
  color: var(--badge-contested-fg);
  border-color: #e4b596;
}

.badge-neutral {
  background: var(--badge-neutral-bg);
  color: var(--badge-neutral-fg);
  border-color: #b7c6de;
}

.meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 0.55rem 1rem;
  background: var(--bg-subtle);
  border-radius: 4px;
  padding: 0.7rem 0.9rem;
  margin: 0.75rem 0;
  font-family: var(--font-sans);
  font-size: 0.83rem;
}

.meta-item strong {
  color: var(--ink-secondary);
  display: block;
  font-size: 0.73rem;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.diplomatic-quote {
  margin: 0.8rem 0;
  padding: 0.9rem 1.1rem;
  background: var(--bg-quote);
  border-left: 4px solid var(--accent-navy);
  font-size: 1.03rem;
}

.diplomatic-quote mark {
  background: #fde68a;
  color: var(--ink-primary);
  padding: 0.08rem 0.2rem;
  border-radius: 2px;
}

.btn {
  appearance: none;
  font-family: var(--font-sans);
  font-size: 0.82rem;
  font-weight: 600;
  padding: 0.4rem 0.75rem;
  border-radius: 4px;
  border: 1px solid var(--accent-navy);
  background: var(--accent-navy);
  color: #ffffff;
  cursor: pointer;
}

.btn-secondary {
  background: #ffffff;
  color: var(--accent-navy);
}

.btn-secondary:hover {
  background: var(--badge-neutral-bg);
}

.btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0.7rem;
}

/* Split-Screen Primary Witness Inspector */
.split-inspector {
  display: grid;
  grid-template-columns: 370px 1fr;
  gap: 1.2rem;
  align-items: start;
}

.witness-list-pane {
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-radius: 5px;
  overflow: hidden;
}

.pane-header {
  padding: 0.9rem 1rem;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-subtle);
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.pane-header h2 {
  margin: 0;
  font-size: 1.05rem;
  font-family: var(--font-sans);
}

.witness-list {
  max-height: 70vh;
  overflow-y: auto;
}

.witness-item {
  display: block;
  width: 100%;
  text-align: left;
  background: transparent;
  border: none;
  border-bottom: 1px solid var(--border-hairline);
  padding: 0.8rem 1rem;
  cursor: pointer;
  font-family: var(--font-serif);
  color: var(--ink-primary);
}

.witness-item:hover {
  background: var(--bg-subtle);
}

.witness-item.selected {
  background: var(--badge-neutral-bg);
  border-left: 4px solid var(--accent-navy);
}

.witness-item-title {
  font-family: var(--font-sans);
  font-size: 0.79rem;
  font-weight: 700;
  color: var(--accent-navy);
  margin-bottom: 0.22rem;
}

.witness-item-quote {
  font-size: 0.9rem;
  color: var(--ink-primary);
}

.witness-detail-pane {
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-radius: 5px;
  padding: 1.35rem;
}

.iiif-preview-box {
  margin: 1rem 0;
  padding: 0.9rem;
  background: #f5f3ee;
  border: 1px solid var(--border-hairline);
  border-radius: 4px;
}

.citation-box {
  background: #1c222d;
  color: #f3f1ec;
  padding: 0.85rem 1rem;
  border-radius: 4px;
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.45;
  margin-top: 0.55rem;
}

.trauma-gate-warning {
  background: #fff8eb;
  border: 1px solid #d97706;
  border-left: 4px solid #b45309;
  padding: 1rem;
  border-radius: 4px;
  font-family: var(--font-sans);
}

/* Quantitative & SVG Charts */
.quant-intro {
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-left: 4px solid var(--accent-terracotta);
  border-radius: 5px;
  padding: 1rem 1.25rem;
  margin-bottom: 1.2rem;
}
.quant-intro h2 {
  margin: 0 0 0.35rem;
  font-size: 1.2rem;
}
.quant-intro p {
  margin: 0;
  font-size: 0.95rem;
}

.svg-chart-wrap {
  margin: 0.9rem 0;
  padding: 0.75rem;
  background: #fcfbf8;
  border: 1px solid var(--border-hairline);
  border-radius: 4px;
  overflow-x: auto;
}

.svg-chart-wrap svg {
  width: 100%;
  max-width: 740px;
  height: auto;
  display: block;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-family: var(--font-sans);
  font-size: 0.83rem;
  margin-top: 0.65rem;
}

.data-table th, .data-table td {
  border: 1px solid var(--border-hairline);
  padding: 0.45rem 0.65rem;
  text-align: left;
  vertical-align: top;
}

.data-table th {
  background: var(--bg-subtle);
  font-weight: 700;
  color: var(--ink-secondary);
}

/* Integrity Audit */
.integrity-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
  gap: 1.2rem;
  margin-bottom: 1.2rem;
}

.drop-zone {
  border: 2px dashed var(--accent-navy);
  background: var(--bg-subtle);
  border-radius: 6px;
  padding: 1.4rem 1rem;
  text-align: center;
  font-family: var(--font-sans);
  cursor: pointer;
}

.drop-zone.drag-over {
  background: var(--badge-neutral-bg);
  border-color: var(--accent-forest);
}

.drop-zone-title {
  margin: 0 0 0.3rem;
  font-weight: 700;
  color: var(--accent-navy);
}

.drop-zone-sub {
  margin: 0 0 0.7rem;
  font-size: 0.85rem;
  color: var(--ink-secondary);
}

.verify-row {
  padding: 0.55rem 0.75rem;
  border-radius: 4px;
  margin-top: 0.5rem;
  font-family: var(--font-sans);
  font-size: 0.84rem;
}
.verify-pass {
  background: var(--badge-corroborated-bg);
  color: var(--badge-corroborated-fg);
  border: 1px solid #9ec8ab;
}
.verify-fail {
  background: #fde8e8;
  color: #7f1d1d;
  border: 1px solid #f5b5b5;
}

.edition-footer {
  border-top: 1px solid var(--border-hairline);
  background: var(--bg-subtle);
  padding: 1.2rem 1.5rem;
  font-family: var(--font-sans);
  font-size: 0.83rem;
  color: var(--ink-secondary);
}

@media (max-width: 960px) {
  .split-inspector {
    grid-template-columns: 1fr;
  }
  .witness-list {
    max-height: 320px;
  }
}

@media print {
  .workspace-tabs, .filter-bar, .drop-zone, .btn-row {
    display: none !important;
  }
  .tab-panel {
    display: block !important;
  }
}
"""


_APP_JS = """/* Sonderance 30-Year Offline Static Archival Reader (Vanilla ES2022, Zero Dependencies) */
(function () {
  "use strict";

  const EDITION = window.__SONDERANCE_ARCHIVAL_EDITION__;
  if (!EDITION) {
    return;
  }

  const state = {
    activeTab: "knowledge",
    searchQuery: "",
    kindFilter: "ALL",
    epistemicFilter: "ALL",
    entityFilter: "ALL",
    witnessFilter: "",
    selectedSpanId: EDITION.evidence_spans.length > 0 ? EDITION.evidence_spans[0].id : null,
    acknowledgedTraumaSpans: new Set(),
    knownDigests: Object.assign({}, (EDITION.integrity_audit && EDITION.integrity_audit.core_file_digests) || {}),
    selectedGammaByForecast: {},
  };

  function escapeHtml(raw) {
    if (raw === null || raw === undefined) return "";
    return String(raw)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function badgeClassForStatus(status) {
    const s = String(status || "");
    if (s.includes("CORROBORATED") || s.includes("PRIMARY_CONTEMPORANEOUS") || s.includes("CONSENSUS")) {
      return "badge badge-corroborated";
    }
    if (s.includes("CONTESTED") || s.includes("DISPUTE") || s.includes("NEGATED") || s.includes("ABSTENTION")) {
      return "badge badge-contested";
    }
    return "badge badge-neutral";
  }

  // Pure-JS FIPS 180-4 SHA-256 fallback for strict offline file:// contexts lacking SecureContext SubtleCrypto
  function sha256FallbackBytes(uint8) {
    const K = new Uint32Array([
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
      0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
      0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
      0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
      0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
      0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
      0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
    ]);
    const H = new Uint32Array([
      0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19
    ]);
    const bitLen = uint8.length * 8;
    const padLen = ((uint8.length + 9 + 63) & ~63);
    const padded = new Uint8Array(padLen);
    padded.set(uint8);
    padded[uint8.length] = 0x80;
    const view = new DataView(padded.buffer);
    view.setUint32(padLen - 8, Math.floor(bitLen / 0x100000000), false);
    view.setUint32(padLen - 4, bitLen >>> 0, false);
    const W = new Uint32Array(64);
    const rotr = (x, n) => (x >>> n) | (x << (32 - n));

    for (let offset = 0; offset < padLen; offset += 64) {
      for (let i = 0; i < 16; i++) {
        W[i] = view.getUint32(offset + i * 4, false);
      }
      for (let i = 16; i < 64; i++) {
        const s0 = rotr(W[i - 15], 7) ^ rotr(W[i - 15], 18) ^ (W[i - 15] >>> 3);
        const s1 = rotr(W[i - 2], 17) ^ rotr(W[i - 2], 19) ^ (W[i - 2] >>> 10);
        W[i] = (W[i - 16] + s0 + W[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i++) {
        const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        const ch = (e & f) ^ (~e & g);
        const temp1 = (h + S1 + ch + K[i] + W[i]) >>> 0;
        const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        const maj = (a & b) ^ (a & c) ^ (b & c);
        const temp2 = (S0 + maj) >>> 0;
        h = g; g = f; f = e; e = (d + temp1) >>> 0;
        d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
      }
      H[0] = (H[0] + a) >>> 0; H[1] = (H[1] + b) >>> 0;
      H[2] = (H[2] + c) >>> 0; H[3] = (H[3] + d) >>> 0;
      H[4] = (H[4] + e) >>> 0; H[5] = (H[5] + f) >>> 0;
      H[6] = (H[6] + g) >>> 0; H[7] = (H[7] + h) >>> 0;
    }
    return Array.from(H).map((v) => v.toString(16).padStart(8, "0")).join("");
  }

  async function computeSha256Hex(arrayBuffer) {
    if (window.crypto && window.crypto.subtle && typeof window.crypto.subtle.digest === "function") {
      const digestBuf = await window.crypto.subtle.digest("SHA-256", arrayBuffer);
      return Array.from(new Uint8Array(digestBuf))
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
    }
    return sha256FallbackBytes(new Uint8Array(arrayBuffer));
  }

  function hexToBytes(hex) {
    const out = new Uint8Array(hex.length / 2);
    for (let i = 0; i < out.length; i++) {
      out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
    }
    return out;
  }

  async function rfc6962LeafHash(commitmentHex) {
    const leafBytes = hexToBytes(commitmentHex);
    const buf = new Uint8Array(1 + leafBytes.length);
    buf[0] = 0x00;
    buf.set(leafBytes, 1);
    return computeSha256Hex(buf.buffer);
  }

  async function rfc6962NodeHash(leftHex, rightHex) {
    const leftB = hexToBytes(leftHex);
    const rightB = hexToBytes(rightHex);
    const buf = new Uint8Array(1 + leftB.length + rightB.length);
    buf[0] = 0x01;
    buf.set(leftB, 1);
    buf.set(rightB, 1 + leftB.length);
    return computeSha256Hex(buf.buffer);
  }

  function copyTextToClipboard(text, buttonEl) {
    const originalLabel = buttonEl.textContent;
    const indicateCopied = () => {
      buttonEl.textContent = "Copied!";
      setTimeout(() => {
        buttonEl.textContent = originalLabel;
      }, 1400);
    };
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(text).then(indicateCopied).catch(() => {
        fallbackTextareaCopy(text);
        indicateCopied();
      });
    } else {
      fallbackTextareaCopy(text);
      indicateCopied();
    }
  }

  function fallbackTextareaCopy(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "readonly");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
    } catch (_e) {
      // ignore
    }
    document.body.removeChild(ta);
  }

  function switchTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const active = btn.getAttribute("data-tab") === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      const active = panel.id === "panel-" + tabName;
      panel.classList.toggle("active", active);
      if (active) {
        panel.removeAttribute("hidden");
      } else {
        panel.setAttribute("hidden", "hidden");
      }
    });
  }

  function renderHeaderCounters() {
    const meta = EDITION.edition_metadata || {};
    const counts = meta.counts || {};
    const titleEl = document.getElementById("edition-title");
    const tagEl = document.getElementById("edition-tag-badge");
    if (titleEl && meta.title) titleEl.textContent = meta.title;
    if (tagEl && meta.edition_tag) tagEl.textContent = meta.edition_tag;

    const chips = [
      ["Assertions", counts.assertions || 0],
      ["Witness Spans", counts.evidence_spans || 0],
      ["Primary Sources", counts.sources || 0],
      ["Entities", counts.entities || 0],
      ["Places", counts.places || 0],
      ["Datasets", counts.datasets || 0],
      ["Analytical Runs", counts.analytical_runs || 0],
      ["Forecasts / Bounds", counts.forecasts || 0],
      ["Merkle Snapshots", counts.snapshots || 0]
    ];
    const wrap = document.getElementById("edition-counters");
    if (wrap) {
      wrap.innerHTML = chips
        .map(([lbl, n]) => `<span class="counter-chip"><strong>${escapeHtml(n)}</strong>${escapeHtml(lbl)}</span>`)
        .join("");
    }

    const entSelect = document.getElementById("entity-filter");
    if (entSelect) {
      const options = ['<option value="ALL">All Historical Entities</option>'];
      (EDITION.entities || []).forEach((ent) => {
        options.push(
          `<option value="${escapeHtml(ent.id)}">${escapeHtml(ent.canonical_label)} (${escapeHtml(ent.entity_type)})</option>`
        );
      });
      entSelect.innerHTML = options.join("");
    }
  }

  // -------------------------------------------------------------------------
  // 1. FULL-TEXT INSTANT SEARCH & KNOWLEDGE WORKSPACE
  // -------------------------------------------------------------------------
  function matchesQuery(haystack, query) {
    if (!query) return true;
    const normH = haystack.toLowerCase();
    const tokens = query.toLowerCase().split(/\\s+/).filter(Boolean);
    return tokens.every((t) => normH.includes(t));
  }

  function renderKnowledgeWorkspace() {
    const q = state.searchQuery.trim();
    const kind = state.kindFilter;
    const epi = state.epistemicFilter;
    const entId = state.entityFilter;

    const cards = [];

    if (kind === "ALL" || kind === "ASSERTION") {
      (EDITION.assertions || []).forEach((a) => {
        if (entId !== "ALL" && a.subject_entity_id !== entId && a.object_entity_id !== entId) {
          return;
        }
        if (epi !== "ALL") {
          const matchesEpi =
            a.evidentiary_status === epi ||
            a.comprehension_mode === epi ||
            a.polarity === epi;
          if (!matchesEpi) return;
        }
        const hay = [
          a.ark_id,
          a.revision_ark_id,
          a.subject_label,
          a.predicate,
          a.object_label || "",
          a.place_name || "",
          a.summary_statement,
          a.valid_edtf,
          a.evidentiary_status,
          a.comprehension_mode,
          a.polarity
        ].join(" ");
        if (!matchesQuery(hay, q)) return;

        const witnessBtns = (a.evidence_links || [])
          .map(
            (lnk) =>
              `<button type="button" class="btn btn-secondary inspect-span-btn" data-span-id="${escapeHtml(lnk.span_id)}">Inspect Witness (${escapeHtml(lnk.stance)}: ${escapeHtml(lnk.span_ark)})</button>`
          )
          .join("");

        cards.push(`
          <article class="card" data-record-kind="ASSERTION" data-ark="${escapeHtml(a.ark_id)}">
            <div class="card-header-row">
              <div>
                <span class="mono">${escapeHtml(a.ark_id)}</span> · <span>v${escapeHtml(a.version_number)}</span>
                <h3>${escapeHtml(a.subject_label)} — <code>${escapeHtml(a.predicate)}</code>${a.object_label ? " → " + escapeHtml(a.object_label) : ""}</h3>
              </div>
              <div class="badge-row">
                <span class="${badgeClassForStatus(a.evidentiary_status)}">${escapeHtml(a.evidentiary_status)}</span>
                <span class="badge badge-neutral">${escapeHtml(a.comprehension_mode)}</span>
                <span class="${badgeClassForStatus(a.polarity)}">${escapeHtml(a.polarity)}</span>
              </div>
            </div>
            <p>${escapeHtml(a.summary_statement)}</p>
            <div class="meta-grid">
              <div class="meta-item"><strong>Valid Historical Time (EDTF)</strong><code>${escapeHtml(a.valid_edtf)}</code> (${escapeHtml(a.valid_bounds.precision)}, ${escapeHtml(a.valid_bounds.set_semantics)})</div>
              <div class="meta-item"><strong>4-Bound Proleptic Ordinals</strong><code>[${escapeHtml(a.valid_bounds.min_start)}..${escapeHtml(a.valid_bounds.max_start)}, ${escapeHtml(a.valid_bounds.min_end)}..${escapeHtml(a.valid_bounds.max_end)}]</code></div>
              <div class="meta-item"><strong>Place Gazetteer</strong>${escapeHtml(a.place_name || "Unspecified")}</div>
              <div class="meta-item"><strong>Canonical JCS SHA-256</strong><code>${escapeHtml(a.canonical_sha256.slice(0, 20))}…</code></div>
            </div>
            <div class="btn-row">${witnessBtns}</div>
          </article>
        `);
      });
    }

    if (kind === "ALL" || kind === "ENTITY") {
      (EDITION.entities || []).forEach((e) => {
        if (epi !== "ALL") return;
        if (entId !== "ALL" && e.id !== entId) return;
        const aliasList = (e.aliases || []).map((al) => al.name_variant).join(", ");
        const narrativesText = (e.community_narratives || [])
          .map((n) => `${n.perspective_title} ${n.contextual_narrative}`)
          .join(" ");
        const hay = [e.ark_id, e.canonical_label, e.entity_type, e.description || "", e.wikidata_qid || "", aliasList, narrativesText].join(" ");
        if (!matchesQuery(hay, q)) return;

        const narrativeHtml = (e.community_narratives || [])
          .map(
            (nl) => `
              <div class="diplomatic-quote">
                <strong>Community Narrative (${escapeHtml(nl.community_slug)} — ${escapeHtml(nl.perspective_title)}):</strong>
                <p>${escapeHtml(nl.contextual_narrative)}</p>
              </div>
            `
          )
          .join("");

        cards.push(`
          <article class="card" data-record-kind="ENTITY" data-ark="${escapeHtml(e.ark_id)}">
            <div class="card-header-row">
              <div>
                <span class="mono">${escapeHtml(e.ark_id)}</span>
                <h3>${escapeHtml(e.canonical_label)}</h3>
              </div>
              <div class="badge-row">
                <span class="badge badge-neutral">ENTITY · ${escapeHtml(e.entity_type)}</span>
                ${e.wikidata_qid ? `<span class="badge badge-corroborated">Wikidata ${escapeHtml(e.wikidata_qid)}</span>` : ""}
              </div>
            </div>
            ${e.description ? `<p>${escapeHtml(e.description)}</p>` : ""}
            ${aliasList ? `<p class="mono"><strong>Attested Aliases:</strong> ${escapeHtml(aliasList)}</p>` : ""}
            ${narrativeHtml}
          </article>
        `);
      });
    }

    if (kind === "ALL" || kind === "EVIDENCE_SPAN") {
      (EDITION.evidence_spans || []).forEach((sp) => {
        if (entId !== "ALL") {
          const matchesEnt = (EDITION.assertions || []).some(
            (a) =>
              (a.subject_entity_id === entId || a.object_entity_id === entId) &&
              (a.evidence_links || []).some((l) => l.span_id === sp.id)
          );
          if (!matchesEnt) return;
        }
        if (epi !== "ALL") {
          const matchesSpanEpi = (sp.linked_assertions || []).some(
            (la) =>
              la.evidentiary_status === epi ||
              la.comprehension_mode === epi ||
              la.polarity === epi
          );
          if (!matchesSpanEpi) return;
        }
        const hay = [sp.ark_id, sp.source_title, sp.source_type, sp.holding_institution || "", sp.exact_quote, sp.translation_en || ""].join(" ");
        if (!matchesQuery(hay, q)) return;

        cards.push(`
          <article class="card" data-record-kind="EVIDENCE_SPAN" data-ark="${escapeHtml(sp.ark_id)}">
            <div class="card-header-row">
              <div>
                <span class="mono">${escapeHtml(sp.ark_id)}</span> · <span>${escapeHtml(sp.source_title)}</span>
                <h3>Primary Witness Passage (${escapeHtml(sp.source_type)})</h3>
              </div>
              <span class="badge badge-corroborated">PRIMARY WITNESS</span>
            </div>
            <blockquote class="diplomatic-quote">“${escapeHtml(sp.exact_quote)}”</blockquote>
            <div class="btn-row">
              <button type="button" class="btn inspect-span-btn" data-span-id="${escapeHtml(sp.id)}">Open in Split-Screen Witness Inspector</button>
            </div>
          </article>
        `);
      });
    }

    if (kind === "ALL" || kind === "VOCAB") {
      (EDITION.skos_vocabulary || []).forEach((sc) => {
        if (epi !== "ALL" || entId !== "ALL") return;
        const altStr = (sc.alt_labels || []).map((l) => `${l.literal_form} (${l.lexical_role})`).join(", ");
        const hay = [sc.ark_id, sc.pref_label_en, sc.scheme_code, sc.scope_note || "", altStr].join(" ");
        if (!matchesQuery(hay, q)) return;
        cards.push(`
          <article class="card" data-record-kind="VOCAB" data-ark="${escapeHtml(sc.ark_id)}">
            <div class="card-header-row">
              <div>
                <span class="mono">${escapeHtml(sc.ark_id)}</span>
                <h3>${escapeHtml(sc.pref_label_en)}</h3>
              </div>
              <span class="badge badge-neutral">SKOS-XL · ${escapeHtml(sc.scheme_code)}</span>
            </div>
            ${sc.scope_note ? `<p>${escapeHtml(sc.scope_note)}</p>` : ""}
            ${altStr ? `<p class="mono"><strong>Documented Historical/Administrative Terms:</strong> ${escapeHtml(altStr)}</p>` : ""}
          </article>
        `);
      });
    }

    const statusEl = document.getElementById("search-status-line");
    if (statusEl) {
      statusEl.textContent = `Showing ${cards.length} verified archival record(s)${q ? ' matching "' + q + '"' : ""}.`;
    }
    const resultsEl = document.getElementById("knowledge-results");
    if (resultsEl) {
      resultsEl.innerHTML =
        cards.length > 0
          ? cards.join("")
          : '<div class="card"><p>No exported archival records matched the current search and filter criteria.</p></div>';

      resultsEl.querySelectorAll(".inspect-span-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const spanId = btn.getAttribute("data-span-id");
          if (spanId) {
            state.selectedSpanId = spanId;
            switchTab("witnesses");
            renderWitnessWorkspace();
          }
        });
      });
    }
  }

  // -------------------------------------------------------------------------
  // 2. SPLIT-SCREEN PRIMARY WITNESS INSPECTOR (IIIF XYWH + CITATION RECEIPTS)
  // -------------------------------------------------------------------------
  function renderIiifRegionSvg(span) {
    const reg = span.iiif_region;
    if (!reg) {
      return `<p class="mono">Textual witness selector only (no IIIF raster canvas region attached; char offsets <code>${escapeHtml(span.char_start ?? "0")}..${escapeHtml(span.char_end ?? "end")}</code>).</p>`;
    }
    const pageW = Math.max(1000, reg.x + reg.w + 120);
    const pageH = Math.max(1400, reg.y + reg.h + 160);
    return `
      <div class="iiif-preview-box">
        <div class="mono">
          <strong>IIIF 3.0 FragmentSelector Preview:</strong>
          <code>${escapeHtml(span.iiif_canvas_uri || "archival-canvas")}#xywh=${escapeHtml(span.iiif_xywh)}</code>
        </div>
        <svg viewBox="0 0 ${pageW} ${pageH}" role="img" aria-label="IIIF archival scan region x=${reg.x}, y=${reg.y}, width=${reg.w}, height=${reg.h}" style="max-height:240px; width:auto; margin-top:0.55rem; border:1px solid #bfb8a8; background:#efeae0;">
          <rect x="20" y="20" width="${pageW - 40}" height="${pageH - 40}" fill="#faf6ec" stroke="#8c8270" stroke-width="4"/>
          <line x1="80" y1="120" x2="${pageW - 80}" y2="120" stroke="#d5cdbd" stroke-width="6"/>
          <line x1="80" y1="200" x2="${pageW - 140}" y2="200" stroke="#dfd8ca" stroke-width="5"/>
          <line x1="80" y1="${Math.min(pageH - 120, reg.y + reg.h + 90)}" x2="${pageW - 100}" y2="${Math.min(pageH - 120, reg.y + reg.h + 90)}" stroke="#dfd8ca" stroke-width="5"/>
          <rect x="${reg.x}" y="${reg.y}" width="${reg.w}" height="${reg.h}" fill="rgba(180, 83, 9, 0.18)" stroke="#9a3412" stroke-width="8"/>
          <text x="${Math.max(36, reg.x)}" y="${Math.max(55, reg.y - 16)}" fill="#7c2d12" font-family="monospace" font-size="38" font-weight="bold">
            xywh=${reg.x},${reg.y},${reg.w},${reg.h}
          </text>
        </svg>
      </div>
    `;
  }

  function renderWitnessWorkspace() {
    const listEl = document.getElementById("witness-list");
    const detailEl = document.getElementById("witness-detail-pane");
    if (!listEl || !detailEl) return;

    const wf = state.witnessFilter.trim();
    const filtered = (EDITION.evidence_spans || []).filter((sp) =>
      matchesQuery([sp.ark_id, sp.source_title, sp.exact_quote, sp.holding_institution || ""].join(" "), wf)
    );

    if (filtered.length > 0 && !filtered.some((s) => s.id === state.selectedSpanId)) {
      state.selectedSpanId = filtered[0].id;
    }

    listEl.innerHTML = filtered
      .map((sp) => {
        const isSel = sp.id === state.selectedSpanId;
        const snippet = sp.exact_quote.length > 110 ? sp.exact_quote.slice(0, 110) + "…" : sp.exact_quote;
        return `
          <button type="button" role="option" aria-selected="${isSel ? "true" : "false"}" class="witness-item${isSel ? " selected" : ""}" data-span-id="${escapeHtml(sp.id)}">
            <div class="witness-item-title">${escapeHtml(sp.source_title)}</div>
            <div class="witness-item-quote">“${escapeHtml(snippet)}”</div>
            <div class="mono" style="color:#666157; margin-top:0.2rem;">${escapeHtml(sp.ark_id)}</div>
          </button>
        `;
      })
      .join("");

    listEl.querySelectorAll(".witness-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedSpanId = btn.getAttribute("data-span-id");
        renderWitnessWorkspace();
      });
    });

    const selected = (EDITION.evidence_spans || []).find((s) => s.id === state.selectedSpanId);
    if (!selected) {
      detailEl.innerHTML = "<p>No primary witness spans matched the filter.</p>";
      return;
    }

    const requiresGate =
      (selected.contains_harmful_historical_language || String(selected.risk_tier).startsWith("R2")) &&
      !state.acknowledgedTraumaSpans.has(selected.id);

    if (requiresGate) {
      detailEl.innerHTML = `
        <div class="trauma-gate-warning">
          <h3>Archival Harm &amp; Diplomatic Language Advisory</h3>
          <p>
            This primary witness record carries risk tier <code>${escapeHtml(selected.risk_tier)}</code>
            or contains unbowdlerized historical violence/exonym terminology preserved strictly for evidentiary accountability.
          </p>
          <button type="button" class="btn" id="ack-trauma-span-btn">Acknowledge &amp; Inspect Diplomatic Primary Witness</button>
        </div>
      `;
      const ackBtn = document.getElementById("ack-trauma-span-btn");
      if (ackBtn) {
        ackBtn.addEventListener("click", () => {
          state.acknowledgedTraumaSpans.add(selected.id);
          renderWitnessWorkspace();
        });
      }
      return;
    }

    const linkedBadges = (selected.linked_assertions || [])
      .map(
        (la) => `
          <div style="margin-bottom:0.45rem;">
            <span class="${badgeClassForStatus(la.evidentiary_status)}">${escapeHtml(la.evidentiary_status)}</span>
            <span class="badge badge-neutral">${escapeHtml(la.comprehension_mode)}</span>
            <span class="${badgeClassForStatus(la.polarity)}">${escapeHtml(la.polarity)}</span>
            <span class="mono"> ${escapeHtml(la.assertion_ark)} (${escapeHtml(la.stance)}) — ${escapeHtml(la.valid_edtf)}</span>
          </div>
        `
      )
      .join("");

    const cslFormatted = JSON.stringify(selected.citations.csl_json, null, 2);

    detailEl.innerHTML = `
      <div class="card-header-row">
        <div>
          <span class="mono">${escapeHtml(selected.ark_id)}</span>
          <h2>${escapeHtml(selected.source_title)}</h2>
        </div>
        <span class="badge badge-corroborated">${escapeHtml(selected.source_type)}</span>
      </div>

      <h3>Diplomatic Verbatim Quote in Context (W3C TextQuoteSelector + TextPositionSelector)</h3>
      <blockquote class="diplomatic-quote">
        <span style="color:#666157;">${escapeHtml(selected.prefix_context || "")}</span><mark>${escapeHtml(selected.exact_quote)}</mark><span style="color:#666157;">${escapeHtml(selected.suffix_context || "")}</span>
      </blockquote>
      ${selected.translation_en ? `<p><strong>English Translation:</strong> ${escapeHtml(selected.translation_en)}</p>` : ""}

      <div class="meta-grid">
        <div class="meta-item"><strong>Character Offsets</strong><code>char_start=${escapeHtml(selected.char_start ?? "N/A")}, char_end=${escapeHtml(selected.char_end ?? "N/A")}</code></div>
        <div class="meta-item"><strong>Span SHA-256 Digest</strong><code>${escapeHtml(selected.span_sha256)}</code></div>
        <div class="meta-item"><strong>Source Custody SHA-256</strong><code>${escapeHtml(selected.source_content_sha256)}</code></div>
        <div class="meta-item"><strong>Holding Institution &amp; Rights</strong>${escapeHtml(selected.holding_institution || "Public Archive")} · <code>${escapeHtml(selected.copyright_status_uri)}</code></div>
      </div>

      ${renderIiifRegionSvg(selected)}

      <h3>5D Epistemic Grounding Across Linked Assertions</h3>
      <div>${linkedBadges || "<p>Anchored archival witness span.</p>"}</div>

      <h3>Copyable Scholarly Citation Receipt (ARK · BibTeX · CSL-JSON)</h3>
      <div class="btn-row">
        <button type="button" class="btn" id="copy-ark-btn">Copy ARK URI</button>
        <button type="button" class="btn btn-secondary" id="copy-bibtex-btn">Copy BibTeX</button>
        <button type="button" class="btn btn-secondary" id="copy-csl-btn">Copy CSL-JSON</button>
      </div>
      <pre class="citation-box" id="witness-citation-preview">${escapeHtml(selected.citations.bibtex)}</pre>
    `;

    const previewEl = document.getElementById("witness-citation-preview");
    document.getElementById("copy-ark-btn")?.addEventListener("click", (ev) => {
      if (previewEl) previewEl.textContent = selected.citations.persistent_url;
      copyTextToClipboard(selected.citations.persistent_url, ev.currentTarget);
    });
    document.getElementById("copy-bibtex-btn")?.addEventListener("click", (ev) => {
      if (previewEl) previewEl.textContent = selected.citations.bibtex;
      copyTextToClipboard(selected.citations.bibtex, ev.currentTarget);
    });
    document.getElementById("copy-csl-btn")?.addEventListener("click", (ev) => {
      if (previewEl) previewEl.textContent = cslFormatted;
      copyTextToClipboard(cslFormatted, ev.currentTarget);
    });
  }

  // -------------------------------------------------------------------------
  // 3. HONEST QUANTITATIVE & MANSKI PARTIAL-IDENTIFICATION BOUNDS SVG RENDERER
  // -------------------------------------------------------------------------
  function renderManskiBoundsSvg(brackets, titleText) {
    // STRICT ARCHITECTURAL INVARIANT: Partial-identification Manski bounds render ONLY
    // [lower_bound, upper_bound] identification brackets with ZERO central/midpoint line!
    if (!brackets || brackets.length === 0) {
      return "<p>No partial-identification bracket rows available for the selected sensitivity regime.</p>";
    }
    const width = 680;
    const height = 280;
    const padL = 72;
    const padR = 32;
    const padT = 28;
    const padB = 54;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    let minY = Math.min(0, ...brackets.map((b) => b.lower_bound));
    let maxY = Math.max(...brackets.map((b) => b.upper_bound));
    if (maxY <= minY) {
      maxY = minY + 1;
    }
    const spanY = (maxY - minY) * 1.1;
    const scaleY = (val) => padT + plotH - ((val - minY) / spanY) * plotH;

    const stepX = plotW / Math.max(1, brackets.length);
    const barHalf = Math.min(24, Math.max(8, stepX * 0.22));

    const ticks = [0, 0.25, 0.5, 0.75, 1.0].map((frac) => {
      const val = minY + frac * spanY;
      const y = scaleY(val);
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${width - padR}" y2="${y.toFixed(1)}" stroke="#e5dfd2" stroke-dasharray="3,3" stroke-width="1"/>
        <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-family="monospace" font-size="11" fill="#45423b">${val.toFixed(1)}</text>
      `;
    }).join("");

    const bracketMarks = brackets.map((b, idx) => {
      const cx = padL + stepX * (idx + 0.5);
      const yTop = scaleY(b.upper_bound);
      const yBot = scaleY(b.lower_bound);
      const bandH = Math.max(2, yBot - yTop);
      return `
        <g class="manski-bracket" data-lower="${b.lower_bound}" data-upper="${b.upper_bound}">
          <rect class="manski-identification-region" x="${(cx - barHalf).toFixed(1)}" y="${yTop.toFixed(1)}" width="${(barHalf * 2).toFixed(1)}" height="${bandH.toFixed(1)}" fill="rgba(27, 54, 93, 0.17)" stroke="#1b365d" stroke-width="1.5"/>
          <line class="manski-upper-cap" x1="${(cx - barHalf - 4).toFixed(1)}" y1="${yTop.toFixed(1)}" x2="${(cx + barHalf + 4).toFixed(1)}" y2="${yTop.toFixed(1)}" stroke="#7c2d12" stroke-width="3"/>
          <line class="manski-lower-cap" x1="${(cx - barHalf - 4).toFixed(1)}" y1="${yBot.toFixed(1)}" x2="${(cx + barHalf + 4).toFixed(1)}" y2="${yBot.toFixed(1)}" stroke="#1b365d" stroke-width="3"/>
          <text x="${cx.toFixed(1)}" y="${Math.max(14, yTop - 6).toFixed(1)}" text-anchor="middle" font-family="monospace" font-size="10.5" fill="#7c2d12">${b.upper_bound}</text>
          <text x="${cx.toFixed(1)}" y="${Math.min(height - 26, yBot + 13).toFixed(1)}" text-anchor="middle" font-family="monospace" font-size="10.5" fill="#1b365d">${b.lower_bound}</text>
          <text x="${cx.toFixed(1)}" y="${height - 12}" text-anchor="middle" font-family="sans-serif" font-size="11.5" fill="#181715">${escapeHtml(b.label)}</text>
        </g>
      `;
    }).join("");

    return `
      <div class="svg-chart-wrap">
        <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="manski-bounds" data-forbid-central-line="true" aria-label="${escapeHtml(titleText)} — Manski partial-identification bounds without central midpoint line">
          <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#45423b" stroke-width="1.5"/>
          <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#45423b" stroke-width="1.5"/>
          ${ticks}
          ${bracketMarks}
        </svg>
        <div class="mono" style="color:#45423b; margin-top:0.35rem;">
          Partial-Identification Invariant Active: <code>forbid_central_point_line = true</code> (no midpoint estimate or central trend line is drawn inside unidentified bounds).
        </div>
      </div>
    `;
  }

  function renderIntervalEstimatesSvg(intervals, kindLabel) {
    if (!intervals || intervals.length === 0) {
      return "";
    }
    const width = 680;
    const height = Math.max(180, 70 + intervals.length * 42);
    const padL = 150;
    const padR = 40;
    const padT = 24;
    const padB = 34;
    const plotW = width - padL - padR;

    let minX = Math.min(...intervals.map((d) => d.lower_bound));
    let maxX = Math.max(...intervals.map((d) => d.upper_bound));
    if (minX > 0) minX = 0;
    if (maxX <= minX) maxX = minX + 1;
    const padSpan = (maxX - minX) * 0.12;
    const loDom = minX - padSpan;
    const hiDom = maxX + padSpan;
    const scaleX = (v) => padL + ((v - loDom) / (hiDom - loDom)) * plotW;

    const zeroLine = (loDom <= 0 && hiDom >= 0)
      ? `<line x1="${scaleX(0).toFixed(1)}" y1="${padT}" x2="${scaleX(0).toFixed(1)}" y2="${height - padB}" stroke="#9c9382" stroke-dasharray="4,3" stroke-width="1.2"/>`
      : "";

    const rowsSvg = intervals.map((item, idx) => {
      const y = padT + 22 + idx * 38;
      const x1 = scaleX(item.lower_bound);
      const x2 = scaleX(item.upper_bound);
      const xm = scaleX(item.estimate);
      const crudeMark = (typeof item.crude_rate === "number")
        ? `<circle cx="${scaleX(item.crude_rate).toFixed(1)}" cy="${y}" r="4" fill="none" stroke="#7c2d12" stroke-width="1.6"/>`
        : "";
      return `
        <g class="interval-row">
          <text x="${padL - 10}" y="${y + 4}" text-anchor="end" font-family="monospace" font-size="11.5" fill="#181715">${escapeHtml(item.label)}</text>
          <line x1="${x1.toFixed(1)}" y1="${y}" x2="${x2.toFixed(1)}" y2="${y}" stroke="#1b365d" stroke-width="2.5"/>
          <line x1="${x1.toFixed(1)}" y1="${y - 6}" x2="${x1.toFixed(1)}" y2="${y + 6}" stroke="#1b365d" stroke-width="2"/>
          <line x1="${x2.toFixed(1)}" y1="${y - 6}" x2="${x2.toFixed(1)}" y2="${y + 6}" stroke="#1b365d" stroke-width="2"/>
          ${crudeMark}
          <circle cx="${xm.toFixed(1)}" cy="${y}" r="4.5" fill="#1e5631"/>
        </g>
      `;
    }).join("");

    return `
      <div class="svg-chart-wrap">
        <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="${escapeHtml(kindLabel)}" aria-label="Uncertainty intervals for ${escapeHtml(kindLabel)}">
          ${zeroLine}
          ${rowsSvg}
        </svg>
      </div>
    `;
  }

  function renderQuantitativeWorkspace() {
    const fcWrap = document.getElementById("forecasts-container");
    const runsWrap = document.getElementById("runs-container");
    const dsWrap = document.getElementById("datasets-container");

    if (fcWrap) {
      fcWrap.innerHTML = (EDITION.forecasts || [])
        .map((fc) => {
          const allBrackets = fc.normalized_manski_brackets || [];
          const distinctGammas = Array.from(
            new Set(allBrackets.map((b) => b.sensitivity_param).filter((v) => v !== null && v !== undefined))
          );
          if (distinctGammas.length > 0 && state.selectedGammaByForecast[fc.id] === undefined) {
            state.selectedGammaByForecast[fc.id] =
              distinctGammas.length > 1 ? "ALL" : String(distinctGammas[0]);
          }
          const activeGamma = state.selectedGammaByForecast[fc.id];
          const shownBrackets =
            distinctGammas.length > 0 && activeGamma !== "ALL"
              ? allBrackets.filter((b) => String(b.sensitivity_param) === String(activeGamma))
              : allBrackets;

          const gammaSelector =
            distinctGammas.length > 1
              ? `<div style="margin:0.5rem 0; font-family:var(--font-sans); font-size:0.86rem;">
                   <label><strong>Sensitivity Parameter (Min Reporting Probability γ):</strong>
                     <select class="gamma-select" data-fc-id="${escapeHtml(fc.id)}">
                       ${distinctGammas
                         .map(
                           (g) =>
                             `<option value="${escapeHtml(g)}"${String(g) === String(activeGamma) ? " selected" : ""}>γ = ${escapeHtml(g)}</option>`
                         )
                         .join("")}
                       <option value="ALL"${activeGamma === "ALL" ? " selected" : ""}>Show All γ Regimes</option>
                     </select>
                   </label>
                 </div>`
              : "";

          return `
            <article class="card" data-ark="${escapeHtml(fc.ark_id)}">
              <div class="card-header-row">
                <div>
                  <span class="mono">${escapeHtml(fc.ark_id)}</span>
                  <h3>${escapeHtml(fc.target_quantity)} (${escapeHtml(fc.geographic_scope)})</h3>
                </div>
                <span class="${fc.eligibility_gate_passed ? "badge badge-corroborated" : "badge badge-contested"}">
                  ${fc.eligibility_gate_passed ? "ELIGIBILITY GATE PASSED" : "5-GATE METHODOLOGICAL ABSTENTION · " + escapeHtml(fc.failed_gate_code || "ABSTAINED")}
                </span>
              </div>
              ${fc.abstention_rationale ? `<p><strong>Formal Obstruction Rationale:</strong> ${escapeHtml(fc.abstention_rationale)}</p>` : ""}
              ${gammaSelector}
              ${renderManskiBoundsSvg(shownBrackets, fc.target_quantity)}
              <div class="meta-grid">
                <div class="meta-item"><strong>Training Coverage</strong><code>${escapeHtml(fc.training_period)}</code> (Horizon: ${escapeHtml(fc.horizon_periods)} periods)</div>
                <div class="meta-item"><strong>Pre-Registration SHA-256</strong><code>${escapeHtml(fc.preregistration_sha256.slice(0, 24))}…</code></div>
              </div>
            </article>
          `;
        })
        .join("");

      fcWrap.querySelectorAll(".gamma-select").forEach((sel) => {
        sel.addEventListener("change", () => {
          const fcId = sel.getAttribute("data-fc-id");
          if (fcId) {
            state.selectedGammaByForecast[fcId] = sel.value;
            renderQuantitativeWorkspace();
          }
        });
      });
    }

    if (runsWrap) {
      runsWrap.innerHTML = (EDITION.analytical_runs || [])
        .map((run) => {
          const cs = run.chart_spec || {};
          const chartHtml =
            cs.kind === "manski_bounds" || run.forbid_central_point_line
              ? renderManskiBoundsSvg(cs.intervals || [], run.research_question)
              : renderIntervalEstimatesSvg(cs.intervals || [], cs.kind || run.method_family);

          return `
            <article class="card" data-ark="${escapeHtml(run.ark_id)}">
              <div class="card-header-row">
                <div>
                  <span class="mono">${escapeHtml(run.ark_id)}</span>
                  <h3>${escapeHtml(run.research_question)}</h3>
                </div>
                <div class="badge-row">
                  <span class="badge badge-neutral">${escapeHtml(run.method_family)}</span>
                  <span class="badge badge-corroborated">${escapeHtml(run.epistemic_rung)}</span>
                </div>
              </div>
              ${chartHtml}
              <div class="meta-grid">
                <div class="meta-item"><strong>Input Dataset</strong>${escapeHtml(run.dataset_title)}</div>
                <div class="meta-item"><strong>Declarative AST SHA-256</strong><code>${escapeHtml(run.spec_sha256.slice(0, 20))}…</code></div>
                <div class="meta-item"><strong>Canonical Run SHA-256</strong><code>${escapeHtml(run.canonical_sha256.slice(0, 20))}…</code></div>
                <div class="meta-item"><strong>Lineage Freshness</strong><code>${escapeHtml(run.freshness_status)}</code></div>
              </div>
            </article>
          `;
        })
        .join("");
    }

    if (dsWrap) {
      dsWrap.innerHTML = (EDITION.datasets || [])
        .map((ds) => {
          const cols = Object.entries(ds.schema || {});
          const schemaRows = cols
            .map(([cName, cType]) => {
              const st = (ds.numeric_summaries || {})[cName];
              const summaryText = st ? `min=${st.min}, mean=${st.mean}, max=${st.max}` : "categorical / identifier";
              return `<tr><td><code>${escapeHtml(cName)}</code></td><td><code>${escapeHtml(cType)}</code></td><td class="mono">${escapeHtml(summaryText)}</td></tr>`;
            })
            .join("");

          const sampleCols = cols.map(([cName]) => cName);
          const sampleHeader = sampleCols.map((c) => `<th>${escapeHtml(c)}</th>`).join("");
          const sampleBody = (ds.sample_rows || [])
            .slice(0, 10)
            .map(
              (row) =>
                `<tr>${sampleCols.map((c) => `<td class="mono">${escapeHtml(row[c] ?? "NULL")}</td>`).join("")}</tr>`
            )
            .join("");

          return `
            <article class="card" data-ark="${escapeHtml(ds.ark_id)}">
              <div class="card-header-row">
                <div>
                  <span class="mono">${escapeHtml(ds.ark_id)}</span> · <code>${escapeHtml(ds.archive_relpath)}</code>
                  <h3>${escapeHtml(ds.title)} (v${escapeHtml(ds.version)})</h3>
                </div>
                <span class="badge badge-contested">Missingness: ${escapeHtml(ds.missingness_regime)}</span>
              </div>
              <div class="meta-grid">
                <div class="meta-item"><strong>Unit of Analysis &amp; Rows</strong>${escapeHtml(ds.unit_of_analysis)} (${escapeHtml(ds.row_count)} rows)</div>
                <div class="meta-item"><strong>Denominator Methodology</strong>${escapeHtml(ds.denominator_methodology)}</div>
                <div class="meta-item"><strong>Temporal &amp; Spatial Scope</strong><code>${escapeHtml(ds.temporal_coverage_edtf)}</code> · ${escapeHtml(ds.geographic_scope)}</div>
                <div class="meta-item"><strong>Zstd Parquet SHA-256</strong><code>${escapeHtml(ds.parquet_sha256)}</code></div>
              </div>
              <h4>Parquet Column Schema Manifest</h4>
              <table class="data-table">
                <thead><tr><th>Column</th><th>Arrow / Parquet Type</th><th>Summary</th></tr></thead>
                <tbody>${schemaRows}</tbody>
              </table>
              ${
                sampleBody
                  ? `<h4>Verified Parquet Sample Rows</h4>
                     <div style="overflow-x:auto;"><table class="data-table"><thead><tr>${sampleHeader}</tr></thead><tbody>${sampleBody}</tbody></table></div>`
                  : ""
              }
            </article>
          `;
        })
        .join("");
    }
  }

  // -------------------------------------------------------------------------
  // 4. CRYPTOGRAPHIC INTEGRITY AUDIT (MANIFEST.sha256 + MERKLE + SUBTLECRYPTO)
  // -------------------------------------------------------------------------
  function parseManifestText(rawText) {
    const parsed = {};
    rawText.split(/\\r?\\n/).forEach((line) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      const parts = trimmed.split("  ");
      if (parts.length === 2 && parts[0].length === 64) {
        parsed[parts[1].trim()] = parts[0].trim().toLowerCase();
      }
    });
    return parsed;
  }

  function renderManifestDigestsTable() {
    const wrap = document.getElementById("manifest-digests-table-wrap");
    if (!wrap) return;
    const entries = Object.entries(state.knownDigests).sort(([a], [b]) => a.localeCompare(b));
    const rows = entries
      .map(
        ([relPath, sha]) =>
          `<tr><td><code>${escapeHtml(relPath)}</code></td><td><code>${escapeHtml(sha)}</code></td></tr>`
      )
      .join("");
    wrap.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Edition File Path</th><th>Expected SHA-256 Digest</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    `;
  }

  function renderMerkleSnapshots() {
    const wrap = document.getElementById("merkle-snapshots-list");
    if (!wrap) return;
    const snaps = EDITION.snapshots || [];
    if (snaps.length === 0) {
      wrap.innerHTML = "<p>No publication snapshots recorded in this edition.</p>";
      return;
    }
    wrap.innerHTML = snaps
      .map(
        (sn, idx) => `
          <div style="margin-bottom:1rem; padding-bottom:0.8rem; border-bottom:1px solid var(--border-hairline);">
            <div class="mono"><strong>${escapeHtml(sn.ark_id)}</strong> · Edition <code>${escapeHtml(sn.edition_tag)}</code></div>
            <div><strong>Salted Merkle Root (RFC 6962):</strong> <code>${escapeHtml(sn.merkle_root_sha256)}</code></div>
            <div>Committed Leaves: <strong>${escapeHtml(sn.leaf_count)}</strong></div>
            <div class="btn-row">
              <button type="button" class="btn btn-secondary verify-merkle-btn" data-snap-idx="${idx}">Verify All ${escapeHtml(sn.leaf_count)} RFC 6962 Merkle Proofs</button>
            </div>
            <div id="merkle-verify-out-${idx}" aria-live="polite"></div>
          </div>
        `
      )
      .join("");

    wrap.querySelectorAll(".verify-merkle-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = Number(btn.getAttribute("data-snap-idx"));
        const snap = snaps[idx];
        const outEl = document.getElementById(`merkle-verify-out-${idx}`);
        if (!snap || !outEl) return;

        let verifiedCount = 0;
        for (const leaf of snap.leaf_commitments || []) {
          let curr = await rfc6962LeafHash(leaf.salted_commitment_hex);
          for (const step of leaf.merkle_proof || []) {
            curr =
              step.position === "right"
                ? await rfc6962NodeHash(curr, step.sibling_hash)
                : await rfc6962NodeHash(step.sibling_hash, curr);
          }
          if (curr === snap.merkle_root_sha256) {
            verifiedCount += 1;
          }
        }
        const allOk = verifiedCount === (snap.leaf_commitments || []).length;
        outEl.innerHTML = `<div class="verify-row ${allOk ? "verify-pass" : "verify-fail"}">
          ${allOk ? "VERIFIED" : "MISMATCH"}: ${verifiedCount}/${(snap.leaf_commitments || []).length} leaf inclusion proof(s) matched root <code>${escapeHtml(snap.merkle_root_sha256.slice(0, 20))}…</code>
        </div>`;
      });
    });
  }

  async function verifyDroppedFiles(fileList) {
    const outEl = document.getElementById("verification-results");
    if (!outEl || !fileList || fileList.length === 0) return;

    const files = Array.from(fileList);
    // First pass: if MANIFEST.sha256 itself is included, ingest all file digests from it!
    for (const f of files) {
      if (f.name === "MANIFEST.sha256") {
        const txt = await f.text();
        Object.assign(state.knownDigests, parseManifestText(txt));
        renderManifestDigestsTable();
      }
    }

    const lines = [];
    for (const f of files) {
      const buf = await f.arrayBuffer();
      const computedSha = await computeSha256Hex(buf);
      if (f.name === "MANIFEST.sha256") {
        lines.push(
          `<div class="verify-row verify-pass"><strong>MANIFEST.sha256</strong> loaded (${Object.keys(state.knownDigests).length} file digests indexed) · SHA-256: <code>${computedSha}</code></div>`
        );
        continue;
      }

      // Match by exact relative path or unambiguous basename
      let matchedKey = state.knownDigests[f.name] ? f.name : null;
      if (!matchedKey) {
        const suffixMatches = Object.keys(state.knownDigests).filter(
          (k) => k === f.name || k.endsWith("/" + f.name)
        );
        if (suffixMatches.length === 1) {
          matchedKey = suffixMatches[0];
        }
      }

      if (!matchedKey) {
        lines.push(
          `<div class="verify-row verify-fail"><strong>${escapeHtml(f.name)}</strong>: Unlisted in known manifest digests · Computed SHA-256: <code>${computedSha}</code></div>`
        );
      } else if (state.knownDigests[matchedKey] === computedSha) {
        lines.push(
          `<div class="verify-row verify-pass"><strong>VERIFIED MATCH</strong> — <code>${escapeHtml(matchedKey)}</code> matches SHA-256 <code>${computedSha}</code></div>`
        );
      } else {
        lines.push(
          `<div class="verify-row verify-fail"><strong>TAMPER / BIT-ROT MISMATCH</strong> — <code>${escapeHtml(matchedKey)}</code> expected <code>${state.knownDigests[matchedKey]}</code>, computed <code>${computedSha}</code></div>`
        );
      }
    }
    outEl.innerHTML = lines.join("");
  }

  function initIntegrityWorkspace() {
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      fetch("./MANIFEST.sha256")
        .then((r) => (r.ok ? r.text() : ""))
        .then((txt) => {
          if (txt) {
            Object.assign(state.knownDigests, parseManifestText(txt));
            renderManifestDigestsTable();
          }
        })
        .catch(() => {
          // Offline or restricted fetch; preloaded core_file_digests remain active
        });
    }
    renderManifestDigestsTable();
    renderMerkleSnapshots();

    const dropZone = document.getElementById("file-drop-zone");
    const fileInput = document.getElementById("integrity-file-input");

    if (fileInput) {
      fileInput.addEventListener("change", () => {
        if (fileInput.files) {
          verifyDroppedFiles(fileInput.files);
        }
      });
    }
    if (dropZone) {
      dropZone.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        dropZone.classList.add("drag-over");
      });
      dropZone.addEventListener("dragleave", () => {
        dropZone.classList.remove("drag-over");
      });
      dropZone.addEventListener("drop", (ev) => {
        ev.preventDefault();
        dropZone.classList.remove("drag-over");
        if (ev.dataTransfer && ev.dataTransfer.files) {
          verifyDroppedFiles(ev.dataTransfer.files);
        }
      });
    }
  }

  // -------------------------------------------------------------------------
  // BOOTSTRAP
  // -------------------------------------------------------------------------
  function bootstrap() {
    renderHeaderCounters();

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-tab");
        if (target) switchTab(target);
      });
    });

    document.getElementById("search-input")?.addEventListener("input", (ev) => {
      state.searchQuery = ev.target.value || "";
      renderKnowledgeWorkspace();
    });
    document.getElementById("kind-filter")?.addEventListener("change", (ev) => {
      state.kindFilter = ev.target.value || "ALL";
      renderKnowledgeWorkspace();
    });
    document.getElementById("epistemic-filter")?.addEventListener("change", (ev) => {
      state.epistemicFilter = ev.target.value || "ALL";
      renderKnowledgeWorkspace();
    });
    document.getElementById("entity-filter")?.addEventListener("change", (ev) => {
      state.entityFilter = ev.target.value || "ALL";
      renderKnowledgeWorkspace();
    });
    document.getElementById("witness-filter-input")?.addEventListener("input", (ev) => {
      state.witnessFilter = ev.target.value || "";
      renderWitnessWorkspace();
    });

    renderKnowledgeWorkspace();
    renderWitnessWorkspace();
    renderQuantitativeWorkspace();
    initIntegrityWorkspace();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrap);
  } else {
    bootstrap();
  }
})();
"""


def build_static_edition_viewer(
    *,
    edition_dir: Path,
    edition_tag: str,
    title: str,
    exported_at_iso: str,
    license_uri: str,
    loc_sqlite_fdd_uri: str,
    ro_crate_context: str,
    precomputed_digests: dict[str, str],
) -> list[StaticViewerAssetMeta]:
    """Write `index.html`, `viewer/styles.css`, `viewer/edition_data.js`, and `viewer/app.js`
    into `edition_dir` and return their deterministic RO-Crate file descriptors.
    """
    viewer_dir = edition_dir / "viewer"
    viewer_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write deterministic static shell, stylesheet, and vanilla ES2022 application first
    index_bytes = _render_index_html(title=title, edition_tag=edition_tag).encode("utf-8")
    index_path = edition_dir / "index.html"
    index_path.write_bytes(index_bytes)
    index_sha = sha256_bytes(index_bytes)

    styles_bytes = _STYLES_CSS.encode("utf-8")
    styles_path = viewer_dir / "styles.css"
    styles_path.write_bytes(styles_bytes)
    styles_sha = sha256_bytes(styles_bytes)

    app_bytes = _APP_JS.encode("utf-8")
    app_path = viewer_dir / "app.js"
    app_path.write_bytes(app_bytes)
    app_sha = sha256_bytes(app_bytes)

    # 2. Include static shell/CSS/JS + SQLite + JSON-LD + Parquet digests inside edition_data.js
    known_digests = dict(precomputed_digests)
    known_digests["index.html"] = index_sha
    known_digests["viewer/styles.css"] = styles_sha
    known_digests["viewer/app.js"] = app_sha

    payload = compile_edition_viewer_payload(
        edition_dir=edition_dir,
        edition_tag=edition_tag,
        title=title,
        exported_at_iso=exported_at_iso,
        license_uri=license_uri,
        loc_sqlite_fdd_uri=loc_sqlite_fdd_uri,
        ro_crate_context=ro_crate_context,
        core_file_digests=known_digests,
    )

    # RFC 8785 JCS canonical JSON assignment into window.__SONDERANCE_ARCHIVAL_EDITION__
    jcs_text = canonical_json_bytes(payload).decode("utf-8")
    jcs_safe = jcs_text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    edition_data_bytes = f"window.__SONDERANCE_ARCHIVAL_EDITION__ = {jcs_safe};\n".encode()
    edition_data_path = viewer_dir / "edition_data.js"
    edition_data_path.write_bytes(edition_data_bytes)
    edition_data_sha = sha256_bytes(edition_data_bytes)

    return [
        StaticViewerAssetMeta(
            relpath="index.html",
            name="Sonderance 30-Year Offline Static Edition Reader (HTML5)",
            encoding_format="text/html",
            byte_size=len(index_bytes),
            sha256=index_sha,
        ),
        StaticViewerAssetMeta(
            relpath="viewer/styles.css",
            name="Sonderance Archival Monograph Typography & Layout Stylesheet",
            encoding_format="text/css",
            byte_size=len(styles_bytes),
            sha256=styles_sha,
        ),
        StaticViewerAssetMeta(
            relpath="viewer/edition_data.js",
            name="RFC 8785 JCS-Canonicalized Offline Edition Data Bundle",
            encoding_format="text/javascript",
            byte_size=len(edition_data_bytes),
            sha256=edition_data_sha,
        ),
        StaticViewerAssetMeta(
            relpath="viewer/app.js",
            name="Sonderance Zero-Dependency ES2022 Archival Reader & Integrity Verifier",
            encoding_format="text/javascript",
            byte_size=len(app_bytes),
            sha256=app_sha,
        ),
    ]
