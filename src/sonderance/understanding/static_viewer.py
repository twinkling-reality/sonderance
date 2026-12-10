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

from sonderance.dynamics.measurement import (
    MSEUnidentifiableSparsityError,
    estimate_mse_dark_figure,
)
from sonderance.ingestion.adapters import HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS
from sonderance.kernel.case_taxonomy import (
    CaptureChannel,
    CaseFeatureVector,
    FieldObservabilityStatus,
    HarmAndMechanismCategory,
    InstitutionalActorCategory,
    LegalTrackPosture,
    MediaSalienceTier,
    MissingnessAndRedactionRegime,
    ScaleAndScopeStratum,
    SettingDomain,
    extract_mse_capture_matrix,
    summarize_case_feature_vectors,
)
from sonderance.kernel.ids import canonical_json_bytes, sha256_bytes
from sonderance.understanding.albers_geometry import (
    ALBERS_VIEWBOX,
    HISTORICAL_TREATY_PATHS,
    US_ALBERS_STATE_PATHS,
)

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

    # HonestDiD breakdown sensitivity fan (strict forbid_central_point_line=True)
    hd_obj = sens_obj.get("honest_did") if isinstance(sens_obj.get("honest_did"), dict) else None
    if hd_obj is None and "HONEST_DID" in method_upper:
        hd_obj = estimates if isinstance(estimates.get("grid"), list) else None
    if isinstance(hd_obj, dict) and isinstance(hd_obj.get("grid"), list) and hd_obj["grid"]:
        hd_grid: list[dict[str, Any]] = []
        for pt in hd_obj["grid"]:
            if not isinstance(pt, dict):
                continue
            m_bar = pt.get("m_bar")
            ci_lo = pt.get("ci_lower", pt.get("identified_set_lower"))
            ci_hi = pt.get("ci_upper", pt.get("identified_set_upper"))
            id_lo = pt.get("identified_set_lower", ci_lo)
            id_hi = pt.get("identified_set_upper", ci_hi)
            if (
                isinstance(m_bar, (int, float))
                and isinstance(ci_lo, (int, float))
                and isinstance(ci_hi, (int, float))
            ):
                hd_grid.append(
                    {
                        "ci_lower": round(float(ci_lo), 6),
                        "ci_upper": round(float(ci_hi), 6),
                        "excludes_zero": bool(pt.get("excludes_zero", float(ci_lo) > 0 or float(ci_hi) < 0)),
                        "identified_set_lower": round(float(id_lo), 6)
                        if isinstance(id_lo, (int, float))
                        else round(float(ci_lo), 6),
                        "identified_set_upper": round(float(id_hi), 6)
                        if isinstance(id_hi, (int, float))
                        else round(float(ci_hi), 6),
                        "label": f"M={float(m_bar):g}",
                        "lower_bound": round(float(ci_lo), 6),
                        "m_bar": round(float(m_bar), 6),
                        "upper_bound": round(float(ci_hi), 6),
                    }
                )
        if hd_grid:
            m_star = hd_obj.get("breakdown_m_star", hd_obj.get("breakdown_m_bar"))
            return True, {
                "breakdown_m_star": round(float(m_star), 6)
                if isinstance(m_star, (int, float))
                else None,
                "forbid_central_point_line": True,
                "grid": hd_grid,
                "intervals": hd_grid,
                "kind": "honest_did",
                "restriction": str(hd_obj.get("restriction", "relative_magnitudes")),
            }

    # Spatial Moran's I & BH-FDR LISA state clusters
    if "MORAN" in method_upper or isinstance(estimates.get("lisa_units"), list):
        lisa_units_out: list[dict[str, Any]] = []
        for lu in estimates.get("lisa_units") or []:
            if not isinstance(lu, dict):
                continue
            uid = str(lu.get("unit_id") or lu.get("state_abbr") or "").upper()
            if not uid:
                continue
            lisa_units_out.append(
                {
                    "cluster": str(lu.get("cluster", "NOT_SIGNIFICANT")),
                    "local_i": round(float(lu["local_i"]), 6)
                    if isinstance(lu.get("local_i"), (int, float))
                    else 0.0,
                    "p_value_fdr_bh": round(float(lu["p_value_fdr_bh"]), 6)
                    if isinstance(lu.get("p_value_fdr_bh"), (int, float))
                    else 1.0,
                    "unit_id": uid,
                    "value": round(float(lu["value"]), 6)
                    if isinstance(lu.get("value"), (int, float))
                    else 0.0,
                }
            )
        return False, {
            "expected_i": estimates.get("expected_i"),
            "forbid_central_point_line": False,
            "intervals": [],
            "kind": "spatial_moran",
            "lisa_units": lisa_units_out,
            "morans_i": estimates.get("morans_i"),
            "p_value": estimates.get("p_value", estimates.get("p_value_two_sided")),
            "z_score": estimates.get("z_score"),
        }

    # HRDAG Multiple Systems Estimation (MSE) capture-recapture dark-figure intervals
    if "MSE" in method_upper or "CAPTURE_RECAPTURE" in method_upper:
        n_obs = estimates.get("n_observed", estimates.get("observed_count"))
        n_tot = estimates.get("n_total_estimate", estimates.get("estimated_total", estimates.get("n_hat")))
        ci_lo = estimates.get("ci_lower", uncertainty.get("ci_lower"))
        ci_hi = estimates.get("ci_upper", uncertainty.get("ci_upper"))
        if (
            (ci_lo is None or ci_hi is None)
            and isinstance(uncertainty.get("ci_95"), list)
            and len(uncertainty["ci_95"]) == 2
        ):
            ci_lo, ci_hi = uncertainty["ci_95"]
        mse_rows: list[dict[str, Any]] = []
        if isinstance(estimates.get("episodes"), list):
            for ep in estimates["episodes"]:
                if not isinstance(ep, dict):
                    continue
                if isinstance(ep.get("ci_lower"), (int, float)) and isinstance(
                    ep.get("ci_upper"), (int, float)
                ):
                    raw_est = ep.get("n_total_estimate")
                    if not isinstance(raw_est, (int, float)):
                        raw_est = ep.get("estimated_total")
                    if not isinstance(raw_est, (int, float)):
                        raw_est = ep["ci_lower"]
                    raw_obs = ep.get("n_observed")
                    mse_rows.append(
                        {
                            "ci_lower": round(float(ep["ci_lower"]), 2),
                            "ci_upper": round(float(ep["ci_upper"]), 2),
                            "estimate": round(float(raw_est), 2),
                            "label": str(ep.get("episode_label", ep.get("episode_slug", "Episode"))),
                            "lower_bound": round(float(ep["ci_lower"]), 2),
                            "n_observed": round(float(raw_obs), 2)
                            if isinstance(raw_obs, (int, float))
                            else 0.0,
                            "upper_bound": round(float(ep["ci_upper"]), 2),
                        }
                    )
        elif isinstance(ci_lo, (int, float)) and isinstance(ci_hi, (int, float)):
            mse_rows.append(
                {
                    "ci_lower": round(float(ci_lo), 2),
                    "ci_upper": round(float(ci_hi), 2),
                    "estimate": round(float(n_tot), 2)
                    if isinstance(n_tot, (int, float))
                    else round((float(ci_lo) + float(ci_hi)) / 2.0, 2),
                    "label": str(estimates.get("episode_label", "Documented Episode (MSE)")),
                    "lower_bound": round(float(ci_lo), 2),
                    "n_observed": round(float(n_obs), 2) if isinstance(n_obs, (int, float)) else 0.0,
                    "upper_bound": round(float(ci_hi), 2),
                }
            )
        if mse_rows:
            return False, {
                "forbid_central_point_line": False,
                "intervals": mse_rows,
                "kind": "mse_capture_recapture",
                "selected_model": estimates.get("selected_model_name", estimates.get("selected_model")),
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
        dual_modality_series: list[dict[str, Any]] = []
        dual_modality_dataset_ark: str | None = None
        state_spatial_panel: list[dict[str, Any]] = []
        state_spatial_dataset_ark: str | None = None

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
                col_set = set(arrow_tbl.column_names)
                if (
                    not dual_modality_series
                    and "year" in col_set
                    and "ncvs_estimated_hate_victimizations" in col_set
                    and (
                        "fbi_initial_release_incidents" in col_set
                        or "fbi_hate_crime_incidents" in col_set
                    )
                ):
                    dual_modality_dataset_ark = str(ds_r["ark_id"])
                    for row in all_rows:
                        yr = row.get("year")
                        ncvs = row.get("ncvs_estimated_hate_victimizations")
                        fbi = row.get(
                            "fbi_initial_release_incidents",
                            row.get("fbi_hate_crime_incidents"),
                        )
                        cov = row.get("fbi_initial_coverage_share")
                        nonrep = row.get("ncvs_police_nonreporting_share")
                        if (
                            isinstance(yr, (int, float))
                            and isinstance(ncvs, (int, float))
                            and isinstance(fbi, (int, float))
                        ):
                            gap_ratio = round(float(ncvs) / float(fbi), 2) if float(fbi) > 0 else None
                            dual_modality_series.append(
                                {
                                    "coverage_share": round(float(cov), 4)
                                    if isinstance(cov, (int, float))
                                    else None,
                                    "fbi_incidents": round(float(fbi), 2),
                                    "gap_ratio": gap_ratio,
                                    "ncvs_victimizations": round(float(ncvs), 2),
                                    "nonreporting_share": round(float(nonrep), 4)
                                    if isinstance(nonrep, (int, float))
                                    else None,
                                    "year": int(yr),
                                }
                            )
                    dual_modality_series.sort(key=lambda item: int(item["year"]))

                if (
                    "state_abbr" in col_set
                    and (
                        "nibrs_2021_coverage_share" in col_set
                        or "reported_rate_per_100k" in col_set
                    )
                    and (
                        not state_spatial_panel
                        or "nibrs_2021_coverage_share" in col_set
                    )
                ):
                    state_spatial_panel = []
                    state_spatial_dataset_ark = str(ds_r["ark_id"])
                    seen_abbrs: set[str] = set()
                    for row in all_rows:
                        abbr = str(row.get("state_abbr") or "").strip().upper()
                        if not abbr or abbr in seen_abbrs:
                            continue
                        seen_abbrs.add(abbr)
                        state_spatial_panel.append(
                            {
                                "ct_2022_fips_guard": bool(row.get("ct_2022_fips_guard", False)),
                                "nibrs_2021_coverage_share": round(
                                    float(row["nibrs_2021_coverage_share"]), 4
                                )
                                if isinstance(row.get("nibrs_2021_coverage_share"), (int, float))
                                else None,
                                "nibrs_2024_coverage_share": round(
                                    float(row["nibrs_2024_coverage_share"]), 4
                                )
                                if isinstance(row.get("nibrs_2024_coverage_share"), (int, float))
                                else None,
                                "reported_rate_per_100k": round(
                                    float(row["reported_rate_per_100k"]), 4
                                )
                                if isinstance(row.get("reported_rate_per_100k"), (int, float))
                                else None,
                                "state_abbr": abbr,
                            }
                        )
                    state_spatial_panel.sort(key=lambda item: str(item["state_abbr"]))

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
        # 14. Public P06-Redacted R3 Contemporary Case Envelopes (Quadripartite Legal/Event Firewall)
        r3_cases_out: list[dict[str, Any]] = []
        r3_table_exists = (
            cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'r3_contemporary_case_envelopes'"
            ).fetchone()
            is not None
        )
        if r3_table_exists:
            for r3_r in cur.execute(
                "SELECT * FROM r3_contemporary_case_envelopes "
                "WHERE private_living_persons_redacted != 0 ORDER BY id ASC"
            ).fetchall():
                ev_id = str(r3_r["event_entity_id"])
                ent_meta = entities_by_id.get(ev_id, {})
                r3_cases_out.append(
                    {
                        "adjudicated_findings": _parse_json_col(
                            r3_r["adjudicated_findings_json"], []
                        ),
                        "alleged_motives": _parse_json_col(r3_r["alleged_motives_json"], []),
                        "bias_motive_established_in_law": bool(
                            r3_r["bias_motive_established_in_law"]
                        ),
                        "disposition_last_verified_at": str(r3_r["disposition_last_verified_at"]),
                        "documented_event_summary": str(r3_r["documented_event_summary"]),
                        "event_ark_id": ent_meta.get("ark_id"),
                        "event_entity_id": ev_id,
                        "event_label": str(ent_meta.get("canonical_label") or "Contemporary Case"),
                        "id": str(r3_r["id"]),
                        "official_charges": _parse_json_col(r3_r["official_charges_json"], []),
                        "private_living_persons_redacted": bool(
                            r3_r["private_living_persons_redacted"]
                        ),
                    }
                )

        # 15. Provenance Lineage Chains (wire-reprint collapse to independent root sources)
        span_count_by_src: dict[str, int] = {}
        for sp_item in spans_out:
            sid_key = str(sp_item["source_id"])
            span_count_by_src[sid_key] = span_count_by_src.get(sid_key, 0) + 1

        reprints_by_root: dict[str, list[dict[str, Any]]] = {}
        root_sources_map: dict[str, dict[str, Any]] = {}
        for s_item in sources_out:
            root_id = s_item.get("provenance_chain_root_id") or s_item["id"]
            if root_id not in sources_by_id:
                root_id = s_item["id"]
            root_sources_map[root_id] = sources_by_id[root_id]
            if s_item["id"] != root_id:
                reprints_by_root.setdefault(root_id, []).append(
                    {
                        "ark_id": s_item["ark_id"],
                        "id": s_item["id"],
                        "reported_edtf": s_item["reported_edtf"],
                        "source_type": s_item["source_type"],
                        "span_count": span_count_by_src.get(s_item["id"], 0),
                        "title": s_item["title"],
                    }
                )

        provenance_chains_out: list[dict[str, Any]] = []
        for root_id, root_src in sorted(
            root_sources_map.items(),
            key=lambda kv: (-len(reprints_by_root.get(kv[0], [])), str(kv[1]["ark_id"])),
        ):
            derivs = reprints_by_root.get(root_id, [])
            provenance_chains_out.append(
                {
                    "derivative_count": len(derivs),
                    "derivatives": derivs,
                    "holding_institution": root_src.get("holding_institution"),
                    "reported_edtf": root_src.get("reported_edtf"),
                    "root_ark_id": root_src["ark_id"],
                    "root_source_id": root_id,
                    "root_source_type": root_src["source_type"],
                    "root_title": root_src["title"],
                    "span_count": span_count_by_src.get(root_id, 0),
                }
            )
        # 16. Corpus Stratification & Anti-Headline-Bias Audit (offline zero-CDN summary + 3-channel MSE)
        case_profiles_count = 0
        corpus_stratification_out: dict[str, Any] | None = None
        cp_table_exists = (
            cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'case_classification_profiles'"
            ).fetchone()
            is not None
        )
        if cp_table_exists:
            cp_rows = cur.execute(
                "SELECT * FROM case_classification_profiles "
                "WHERE is_synthetic = 0 ORDER BY ark_id ASC"
            ).fetchall()
            case_vectors: list[CaseFeatureVector] = []
            for cp_r in cp_rows:
                try:
                    case_vectors.append(
                        CaseFeatureVector(
                            scale_stratum=ScaleAndScopeStratum(str(cp_r["scale_stratum"])),
                            harm_mechanisms=tuple(
                                HarmAndMechanismCategory(str(v))
                                for v in _parse_json_col(cp_r["harm_mechanisms_json"], [])
                            ),
                            primary_setting_domain=SettingDomain(
                                str(cp_r["primary_setting_domain"])
                            ),
                            actor_categories=tuple(
                                InstitutionalActorCategory(str(v))
                                for v in _parse_json_col(cp_r["actor_categories_json"], [])
                            ),
                            legal_track_posture=LegalTrackPosture(
                                str(cp_r["legal_track_posture"])
                            ),
                            media_salience_tier=MediaSalienceTier(
                                str(cp_r["media_salience_tier"])
                            ),
                            missingness_regime=MissingnessAndRedactionRegime(
                                str(cp_r["missingness_regime"])
                            ),
                            capture_channels=tuple(
                                CaptureChannel(str(v))
                                for v in _parse_json_col(cp_r["capture_channels_json"], [])
                            ),
                            field_observability={
                                str(k): FieldObservabilityStatus(str(v))
                                for k, v in _parse_json_col(
                                    cp_r["field_observability_json"], {}
                                ).items()
                            },
                            affected_persons_lower=cp_r["affected_persons_lower"],
                            affected_persons_upper=cp_r["affected_persons_upper"],
                            scope_and_completeness_note=str(
                                cp_r["scope_and_completeness_note"]
                            ),
                        )
                    )
                except ValueError:
                    continue

            case_profiles_count = len(case_vectors)
            if case_vectors:
                strat_summary = summarize_case_feature_vectors(case_vectors)
                default_mse_channels = (
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                )
                channel_names = [c.value for c in default_mse_channels]
                capture_matrix = extract_mse_capture_matrix(case_vectors, default_mse_channels)
                if not capture_matrix:
                    mse_proj: dict[str, Any] = {
                        "channels": channel_names,
                        "identifiable": False,
                        "reason": "Empty capture matrix across default 3 archival channels.",
                    }
                else:
                    try:
                        mse_res = estimate_mse_dark_figure(incident_matrix=capture_matrix)
                        mse_proj = {
                            "channels": channel_names,
                            "identifiable": True,
                            "result": mse_res.model_dump(mode="json"),
                        }
                    except (MSEUnidentifiableSparsityError, ValueError) as exc:
                        mse_proj = {
                            "channels": channel_names,
                            "identifiable": False,
                            "reason": str(exc),
                        }
                corpus_stratification_out = {
                    **strat_summary.model_dump(mode="json"),
                    "mse_dark_figure_projection": mse_proj,
                }
    finally:
        conn.close()

    payload = {
        "albers_cartography": {
            "states": list(US_ALBERS_STATE_PATHS),
            "treaties": list(HISTORICAL_TREATY_PATHS),
            "viewbox": ALBERS_VIEWBOX,
        },
        "analytical_runs": runs_out,
        "assertions": assertions_out,
        "census_taxonomy_breaks": [dict(b) for b in HISTORICAL_CENSUS_RACIAL_TAXONOMY_BREAKS],
        "corpus_stratification": corpus_stratification_out,
        "datasets": datasets_out,
        "dual_modality_panel": {
            "dataset_ark": dual_modality_dataset_ark,
            "rows": dual_modality_series,
        },
        "edition_metadata": {
            "counts": {
                "analytical_runs": len(runs_out),
                "assertions": len(assertions_out),
                "case_profiles": case_profiles_count,
                "datasets": len(datasets_out),
                "entities": len(entities_out),
                "evidence_spans": len(spans_out),
                "forecasts": len(forecasts_out),
                "places": len(places_out),
                "provenance_roots": len(provenance_chains_out),
                "r3_cases": len(r3_cases_out),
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
        "provenance_chains": provenance_chains_out,
        "r3_cases": r3_cases_out,
        "relationships": relationships_out,
        "schema_version": "sonderance.static_edition.v1",
        "skos_vocabulary": skos_out,
        "snapshots": snapshots_out,
        "sources": sources_out,
        "state_spatial_panel": {
            "dataset_ark": state_spatial_dataset_ark,
            "rows": state_spatial_panel,
        },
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
<html lang="en" data-theme="light">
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
        <span class="monograph-brand">Sonderance <span class="tone-grey">30-Year Self-Contained Archival Edition</span></span>
        <div class="header-controls">
          <span class="offline-pill" title="Zero external CDN, font, or cloud API dependencies">100% OFFLINE LONGEVITY</span>
          <button type="button" id="theme-toggle-btn" class="theme-toggle-btn" data-testid="offline-theme-toggle" aria-pressed="false" title="Toggle Daylight Porcelain / Deep Obsidian theme (Shortcut: T)">
            <span id="theme-toggle-label">Deep Obsidian</span> <kbd>T</kbd>
          </button>
        </div>
      </div>
      <h1 id="edition-title">{safe_title}</h1>
      <p class="edition-subtitle" id="edition-subtitle">
        Edition <code id="edition-tag-badge">{safe_tag}</code> — Library of Congress Recommended Formats
        (<code>archive.sqlite</code> fdd000461, Apache Parquet, W3C Web Annotation / PROV-O JSON-LD 1.1, RO-Crate 1.2)
      </p>
      <div class="summary-counters" id="edition-counters" aria-label="Exported edition record counts"></div>
    </div>
  </header>

  <nav class="workspace-tabs" aria-label="Archival Reader Sections">
    <div class="tabs-inner" role="tablist">
      <button type="button" role="tab" id="tab-btn-knowledge" aria-selected="true" aria-controls="panel-knowledge" class="tab-btn active" data-tab="knowledge">
        1. Assertions, R3 Firewall &amp; Search
      </button>
      <button type="button" role="tab" id="tab-btn-witnesses" aria-selected="false" aria-controls="panel-witnesses" class="tab-btn" data-tab="witnesses">
        2. Primary Witness &amp; Provenance DAG
      </button>
      <button type="button" role="tab" id="tab-btn-quantitative" aria-selected="false" aria-controls="panel-quantitative" class="tab-btn" data-tab="quantitative">
        3. Quantitative, Albers Map &amp; Bounds
      </button>
      <button type="button" role="tab" id="tab-btn-integrity" aria-selected="false" aria-controls="panel-integrity" class="tab-btn" data-tab="integrity">
        4. Cryptographic Integrity Audit
      </button>
    </div>
  </nav>

  <main id="main-workspace" class="workspace-container" role="main">
    <!-- TAB 1: ASSERTIONS, R3 FIREWALL, ENTITIES & INSTANT SEARCH -->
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

      <div id="r3-firewall-container" class="cards-stack"></div>
      <div id="search-status-line" class="status-line" aria-live="polite"></div>
      <div id="knowledge-results" class="cards-stack"></div>
    </section>

    <!-- TAB 2: SPLIT-SCREEN PRIMARY WITNESS INSPECTOR & PROVENANCE LINEAGE DAG -->
    <section id="panel-witnesses" role="tabpanel" aria-labelledby="tab-btn-witnesses" class="tab-panel" hidden>
      <div id="provenance-dag-container" class="cards-stack"></div>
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

    <!-- TAB 3: QUANTITATIVE, DUAL-MODALITY, ALBERS MAP, HONESTDID, MSE & MANSKI BOUNDS -->
    <section id="panel-quantitative" role="tabpanel" aria-labelledby="tab-btn-quantitative" class="tab-panel" hidden>
      <div class="quant-intro">
        <h2>Observation-Aware Econometrics, Pre-Registered Forecasts &amp; Partial-ID Bounds</h2>
        <p>
          In accordance with partial-identification econometrics (Manski 1990, 2003, 2013; Rambachan &amp; Roth 2023),
          structural ignorance intervals render <strong>exclusively</strong> as <code>[lower_bound, upper_bound]</code>
          identification brackets with <code>forbid_central_point_line = true</code>—never fabricating a central point
          trend across missing-not-at-random archival or reporting regimes.
        </p>
      </div>
      <div id="stratification-audit-container" class="cards-stack"></div>
      <div id="dual-modality-container" class="cards-stack"></div>
      <div id="albers-map-container" class="cards-stack"></div>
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
        <strong>Project Sonderance Archival Edition</strong> — Preserved under UVic Endings Principles &amp; POSI v2.0 Open Scholarly Infrastructure commitments.
        All sensitive living-person records, unapproved machine candidates, and restricted cultural materials are excluded prior to export.
      </p>
    </div>
  </footer>

  <script defer src="viewer/edition_data.js"></script>
  <script defer src="viewer/app.js"></script>
</body>
</html>
"""


_STYLES_CSS = """/* Sonderance 30-Year Offline Archival Edition Reader Stylesheet (v19 Dual-Theme Parity)
 * Zero external fonts, zero CDN imports, WCAG 2.1 AA+ contrast across Daylight Porcelain & Deep Obsidian.
 */
:root,
:root[data-theme="light"] {
  --bg-paper: #F3F1EC;
  --bg-card: #FAF9F6;
  --bg-subtle: #EAE6DF;
  --bg-quote: #EEEAE2;
  --bg-chart: #FBF9F5;
  --ink-primary: #14181F;
  --ink-secondary: #3E4552;
  --ink-muted: #58606E;
  --border-hairline: rgba(20, 24, 31, 0.14);
  --border-strong: rgba(20, 24, 31, 0.34);
  --accent-navy: #1B365D;
  --accent-terracotta: #8C3116;
  --accent-forest: #1B5434;
  --accent-amber: #7C3D12;
  --badge-corroborated-bg: #E3EFE7;
  --badge-corroborated-fg: #134628;
  --badge-corroborated-border: #9CC5AA;
  --badge-contested-bg: #F9EAE2;
  --badge-contested-fg: #7F2A10;
  --badge-contested-border: #DFB094;
  --badge-neutral-bg: #E6ECF4;
  --badge-neutral-fg: #1B365D;
  --badge-neutral-border: #B3C3DC;
  --mark-bg: #F5DF98;
  --mark-fg: #14181F;
  --code-bg: #18202B;
  --code-fg: #F3F1EC;
  --map-base-fill: #E6E2D9;
  --map-stroke: #8A867C;
  --grid-stroke: #DCD6CA;
  --font-serif: "Iowan Old Style", "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif;
  --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}

:root[data-theme="dark"] {
  --bg-paper: #0A0E12;
  --bg-card: #11161E;
  --bg-subtle: #171E28;
  --bg-quote: #151C26;
  --bg-chart: #0F141B;
  --ink-primary: #ECEEF2;
  --ink-secondary: #C1C8D3;
  --ink-muted: #98A3B3;
  --border-hairline: rgba(236, 238, 242, 0.14);
  --border-strong: rgba(236, 238, 242, 0.32);
  --accent-navy: #84B3EC;
  --accent-terracotta: #E89678;
  --accent-forest: #74CE95;
  --accent-amber: #E5B267;
  --badge-corroborated-bg: #142B1E;
  --badge-corroborated-fg: #9BE0B3;
  --badge-corroborated-border: #2C6141;
  --badge-contested-bg: #321A14;
  --badge-contested-fg: #F6B89E;
  --badge-contested-border: #7C3C2A;
  --badge-neutral-bg: #182538;
  --badge-neutral-fg: #B5D2F6;
  --badge-neutral-border: #33507A;
  --mark-bg: #5C4612;
  --mark-fg: #FFF5D6;
  --code-bg: #080B0F;
  --code-fg: #ECEEF2;
  --map-base-fill: #1C2430;
  --map-stroke: #465366;
  --grid-stroke: #263141;
}

*, *::before, *::after {
  box-sizing: border-box;
}

body {
  margin: 0;
  padding: 0;
  background-color: var(--bg-paper);
  color: var(--ink-primary);
  font-family: var(--font-sans);
  font-weight: 400;
  font-size: 15.5px;
  line-height: 1.62;
  transition: background-color 140ms ease, color 140ms ease;
}

.skip-link {
  position: absolute;
  left: -9999px;
  top: 0;
  background: var(--accent-navy);
  color: var(--bg-paper);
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

.tone-grey {
  color: var(--ink-muted);
}

.edition-header {
  background: var(--bg-card);
  color: var(--ink-primary);
  border-bottom: 1px solid var(--border-hairline);
  padding: 1.65rem 1.5rem 1.35rem;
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
  margin-bottom: 0.65rem;
}

.monograph-brand {
  font-family: var(--font-sans);
  font-size: 0.92rem;
  font-weight: 400;
  letter-spacing: 0.01em;
  color: var(--ink-primary);
}

.header-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.55rem;
}

.offline-pill {
  font-family: var(--font-mono);
  font-size: 0.74rem;
  background: var(--badge-corroborated-bg);
  color: var(--badge-corroborated-fg);
  border: 1px solid var(--badge-corroborated-border);
  padding: 0.2rem 0.6rem;
  border-radius: 3px;
}

.theme-toggle-btn {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  background: var(--bg-subtle);
  color: var(--ink-primary);
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  padding: 0.24rem 0.62rem;
  font-family: var(--font-sans);
  font-size: 0.8rem;
  font-weight: 500;
  cursor: pointer;
}
.theme-toggle-btn:hover {
  background: var(--badge-neutral-bg);
}
.theme-toggle-btn kbd {
  font-family: var(--font-mono);
  font-size: 0.72rem;
  padding: 0.05rem 0.3rem;
  border: 1px solid var(--border-strong);
  border-radius: 3px;
  background: var(--bg-card);
  color: var(--ink-primary);
}

.edition-header h1 {
  margin: 0.2rem 0 0.45rem;
  font-family: var(--font-sans);
  font-size: 1.95rem;
  font-weight: 300;
  letter-spacing: -0.02em;
  line-height: 1.22;
  color: var(--ink-primary);
}

.edition-subtitle {
  margin: 0 0 1rem;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  color: var(--ink-secondary);
}

.edition-subtitle code {
  background: var(--bg-subtle);
  padding: 0.1rem 0.38rem;
  border-radius: 3px;
  color: var(--ink-primary);
}

.summary-counters {
  display: flex;
  flex-wrap: wrap;
  gap: 0.55rem;
  font-family: var(--font-sans);
}

.counter-chip {
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: 4px;
  padding: 0.26rem 0.62rem;
  font-size: 0.82rem;
  color: var(--ink-secondary);
}
.counter-chip strong {
  font-family: var(--font-mono);
  font-weight: 600;
  color: var(--ink-primary);
  margin-right: 0.28rem;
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
  border-bottom: 2px solid transparent;
  padding: 0.85rem 1.05rem;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--ink-secondary);
  cursor: pointer;
}

.tab-btn:hover {
  color: var(--ink-primary);
  background: var(--bg-card);
}

.tab-btn:focus-visible, input:focus-visible, select:focus-visible, .btn:focus-visible, .drop-zone:focus-visible, .theme-toggle-btn:focus-visible {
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
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--ink-secondary);
}

.filter-field input, .filter-field select, .pane-header input {
  font-family: var(--font-sans);
  font-size: 0.92rem;
  padding: 0.5rem 0.65rem;
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  background: var(--bg-paper);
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
  margin-bottom: 1.4rem;
}

.card {
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-radius: 5px;
  padding: 1.25rem 1.35rem;
}

.card h2 {
  margin-top: 0;
  margin-bottom: 0.45rem;
  font-weight: 300;
  font-size: 1.35rem;
  line-height: 1.3;
  letter-spacing: -0.015em;
  color: var(--ink-primary);
}

.card h3 {
  margin-top: 0;
  margin-bottom: 0.4rem;
  font-weight: 400;
  font-size: 1.12rem;
  line-height: 1.35;
  color: var(--ink-primary);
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
  font-family: var(--font-mono);
  font-size: 0.74rem;
  font-weight: 500;
  padding: 0.18rem 0.52rem;
  border-radius: 3px;
  border: 1px solid transparent;
}

.badge-corroborated {
  background: var(--badge-corroborated-bg);
  color: var(--badge-corroborated-fg);
  border-color: var(--badge-corroborated-border);
}

.badge-contested {
  background: var(--badge-contested-bg);
  color: var(--badge-contested-fg);
  border-color: var(--badge-contested-border);
}

.badge-neutral {
  background: var(--badge-neutral-bg);
  color: var(--badge-neutral-fg);
  border-color: var(--badge-neutral-border);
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
  font-size: 0.76rem;
  font-weight: 500;
}

.diplomatic-quote {
  margin: 0.8rem 0;
  padding: 0.9rem 1.1rem;
  background: var(--bg-quote);
  border-left: 3px solid var(--accent-navy);
  font-family: var(--font-serif);
  font-size: 1.03rem;
}

.diplomatic-quote mark {
  background: var(--mark-bg);
  color: var(--mark-fg);
  padding: 0.08rem 0.2rem;
  border-radius: 2px;
}

.btn {
  appearance: none;
  font-family: var(--font-sans);
  font-size: 0.82rem;
  font-weight: 500;
  padding: 0.4rem 0.75rem;
  border-radius: 4px;
  border: 1px solid var(--accent-navy);
  background: var(--accent-navy);
  color: var(--bg-paper);
  cursor: pointer;
}

.btn-secondary {
  background: var(--bg-card);
  color: var(--accent-navy);
}

.btn-secondary:hover {
  background: var(--badge-neutral-bg);
}

.btn-active {
  background: var(--accent-navy);
  color: var(--bg-paper);
}

.btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0.7rem;
}

/* Quadripartite R3 Firewall Grid */
.r3-tracks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  gap: 0.85rem;
  margin-top: 0.85rem;
}

.r3-track {
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-top: 3px solid var(--accent-navy);
  border-radius: 4px;
  padding: 0.85rem 0.95rem;
  font-size: 0.88rem;
}

.r3-track-charges {
  border-top-color: var(--accent-amber);
}

.r3-track-motives {
  border-top-color: var(--accent-terracotta);
}

.r3-track-findings {
  border-top-color: var(--accent-forest);
}

.r3-track h4 {
  margin: 0 0 0.4rem;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--ink-primary);
}

.r3-track ul {
  margin: 0.35rem 0 0;
  padding-left: 1.15rem;
}

.r3-track li {
  margin-bottom: 0.35rem;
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
  font-weight: 400;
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
  border-left: 3px solid var(--accent-navy);
}

.witness-item-title {
  font-family: var(--font-sans);
  font-size: 0.82rem;
  font-weight: 500;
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
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: 4px;
}

.citation-box {
  background: var(--code-bg);
  color: var(--code-fg);
  padding: 0.85rem 1rem;
  border-radius: 4px;
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.45;
  margin-top: 0.55rem;
}

.trauma-gate-warning {
  background: var(--badge-contested-bg);
  color: var(--badge-contested-fg);
  border: 1px solid var(--badge-contested-border);
  border-left: 4px solid var(--accent-terracotta);
  padding: 1rem;
  border-radius: 4px;
  font-family: var(--font-sans);
}

/* Quantitative & SVG Charts */
.quant-intro {
  background: var(--bg-card);
  border: 1px solid var(--border-hairline);
  border-left: 3px solid var(--accent-terracotta);
  border-radius: 5px;
  padding: 1rem 1.25rem;
  margin-bottom: 1.2rem;
}
.quant-intro h2 {
  margin: 0 0 0.35rem;
  font-size: 1.3rem;
  font-weight: 300;
}
.quant-intro p {
  margin: 0;
  font-size: 0.93rem;
  color: var(--ink-secondary);
}

.svg-chart-wrap {
  margin: 0.9rem 0;
  padding: 0.85rem;
  background: var(--bg-chart);
  border: 1px solid var(--border-hairline);
  border-radius: 4px;
  overflow-x: auto;
}

.svg-chart-wrap svg {
  width: 100%;
  max-width: 820px;
  height: auto;
  display: block;
}

.albers-state-path {
  cursor: pointer;
  transition: opacity 120ms ease;
}

.albers-state-path:hover {
  opacity: 0.84;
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
  font-weight: 500;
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
  font-weight: 500;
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
  border: 1px solid var(--badge-corroborated-border);
}
.verify-fail {
  background: var(--badge-contested-bg);
  color: var(--badge-contested-fg);
  border: 1px solid var(--badge-contested-border);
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
  .workspace-tabs, .filter-bar, .drop-zone, .btn-row, .theme-toggle-btn {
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
    theme: "light",
    albersMode: "lisa",
    showTreaties: true,
    selectedStateAbbr: "NY",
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

  function applyTheme(nextTheme) {
    const resolved = nextTheme === "dark" ? "dark" : "light";
    state.theme = resolved;
    if (document.documentElement && typeof document.documentElement.setAttribute === "function") {
      document.documentElement.setAttribute("data-theme", resolved);
    }
    const toggleBtn = document.getElementById("theme-toggle-btn");
    const toggleLbl = document.getElementById("theme-toggle-label");
    if (toggleBtn) {
      toggleBtn.setAttribute("aria-pressed", resolved === "dark" ? "true" : "false");
    }
    if (toggleLbl) {
      toggleLbl.textContent = resolved === "dark" ? "Daylight Porcelain" : "Deep Obsidian";
    }
    try {
      if (window.localStorage) {
        window.localStorage.setItem("sonderance_offline_theme", resolved);
      }
    } catch (_e) {
      // Ignore storage restriction on file:// origins
    }
  }

  function initThemeToggle() {
    let initial = "light";
    try {
      const saved = window.localStorage && window.localStorage.getItem("sonderance_offline_theme");
      if (saved === "dark" || saved === "light") initial = saved;
    } catch (_e) {
      // ignore
    }
    applyTheme(initial);
    const btn = document.getElementById("theme-toggle-btn");
    if (btn) {
      btn.addEventListener("click", () => {
        applyTheme(state.theme === "dark" ? "light" : "dark");
      });
    }
    document.addEventListener("keydown", (ev) => {
      if (!ev || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      const tag = ev.target && ev.target.tagName ? String(ev.target.tagName).toUpperCase() : "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (ev.target && ev.target.isContentEditable)) {
        return;
      }
      if (ev.key === "t" || ev.key === "T") {
        ev.preventDefault();
        applyTheme(state.theme === "dark" ? "light" : "dark");
      }
    });
  }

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
      ["Case Profiles", counts.case_profiles || 0],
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
  // 1B. QUADRIPARTITE R3 LEGAL-VS-EVENT FIREWALL (P06 REDACTED)
  // -------------------------------------------------------------------------
  function renderR3FirewallSection() {
    const wrap = document.getElementById("r3-firewall-container");
    if (!wrap) return;
    const cases = EDITION.r3_cases || [];
    if (cases.length === 0) {
      wrap.innerHTML = "";
      return;
    }

    const diagramSvg = `
      <div class="svg-chart-wrap">
        <svg viewBox="0 0 820 116" role="img" data-chart-kind="r3-quadripartite-firewall" aria-label="Quadripartite R3 Epistemic Firewall separating Documented Event, Official Charges, Attributed Alleged Motives, and Adjudicated Legal Findings">
          <rect x="8" y="14" width="186" height="86" rx="4" fill="var(--bg-subtle)" stroke="var(--accent-navy)" stroke-width="1.5"/>
          <text x="101" y="42" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="500" fill="var(--ink-primary)">1. Documented Event</text>
          <text x="101" y="62" text-anchor="middle" font-family="monospace" font-size="10" fill="var(--ink-muted)">Coroner / Time / Place</text>
          <text x="101" y="80" text-anchor="middle" font-family="monospace" font-size="9.5" fill="var(--accent-navy)">Lived Harm Record</text>
          <line x1="204" y1="10" x2="204" y2="104" stroke="var(--border-strong)" stroke-dasharray="4,3" stroke-width="1.5"/>

          <rect x="214" y="14" width="186" height="86" rx="4" fill="var(--bg-subtle)" stroke="var(--accent-amber)" stroke-width="1.5"/>
          <text x="307" y="42" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="500" fill="var(--ink-primary)">2. Official Charges</text>
          <text x="307" y="62" text-anchor="middle" font-family="monospace" font-size="10" fill="var(--ink-muted)">Statutes &amp; Dockets</text>
          <text x="307" y="80" text-anchor="middle" font-family="monospace" font-size="9.5" fill="var(--accent-amber)">Presumed Innocent</text>
          <line x1="410" y1="10" x2="410" y2="104" stroke="var(--border-strong)" stroke-dasharray="4,3" stroke-width="1.5"/>

          <rect x="420" y="14" width="186" height="86" rx="4" fill="var(--bg-subtle)" stroke="var(--accent-terracotta)" stroke-width="1.5"/>
          <text x="513" y="42" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="500" fill="var(--ink-primary)">3. Alleged Motives</text>
          <text x="513" y="62" text-anchor="middle" font-family="monospace" font-size="10" fill="var(--ink-muted)">Attributed Claims Only</text>
          <text x="513" y="80" text-anchor="middle" font-family="monospace" font-size="9.5" fill="var(--accent-terracotta)">CRMinf I13 Framed</text>
          <line x1="616" y1="10" x2="616" y2="104" stroke="var(--border-strong)" stroke-dasharray="4,3" stroke-width="1.5"/>

          <rect x="626" y="14" width="186" height="86" rx="4" fill="var(--bg-subtle)" stroke="var(--accent-forest)" stroke-width="1.5"/>
          <text x="719" y="42" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="500" fill="var(--ink-primary)">4. Adjudicated Findings</text>
          <text x="719" y="62" text-anchor="middle" font-family="monospace" font-size="10" fill="var(--ink-muted)">Court Verdict / Status</text>
          <text x="719" y="80" text-anchor="middle" font-family="monospace" font-size="9.5" fill="var(--accent-forest)">Law vs. Lived Firewall</text>
        </svg>
      </div>
    `;

    const caseCards = cases.map((c) => {
      const chargesHtml = (c.official_charges || []).map((ch) => {
        const offenses = Array.isArray(ch.charged_offenses) ? ch.charged_offenses.join("; ") : (ch.charged_offenses || ch.docket_category || "");
        const stage = ch.filing_stage ? ` [${ch.filing_stage}]` : "";
        const minorTag = ch.p06_minor_redacted ? " (P06 Minor Redacted; Presumed Innocent)" : "";
        return `<li><strong>${escapeHtml(ch.track || ch.forum || "Filing Track")}:</strong> ${escapeHtml(offenses)}${escapeHtml(stage)}${escapeHtml(minorTag)}</li>`;
      }).join("");

      const motivesHtml = (c.alleged_motives || []).map((m) =>
        `<li><strong>${escapeHtml(m.asserted_by || "Attributed Source")}:</strong> ${escapeHtml(m.summary || m.alleged_bias_category || "")}</li>`
      ).join("");

      const findingsHtml = (c.adjudicated_findings || []).map((f) =>
        `<li><strong>${escapeHtml(f.forum || "Adjudicating Forum")}</strong> — <code>${escapeHtml(f.outcome || "RECORDED")}</code>${f.divergence_note ? ": " + escapeHtml(f.divergence_note) : (f.counts ? ": " + escapeHtml(f.counts) : "")}</li>`
      ).join("");

      return `
        <article class="card" data-record-kind="R3_FIREWALL" data-ark="${escapeHtml(c.event_ark_id || c.id)}">
          <div class="card-header-row">
            <div>
              <span class="mono">${escapeHtml(c.event_ark_id || "")}</span>
              <h3>${escapeHtml(c.event_label)}</h3>
            </div>
            <div class="badge-row">
              <span class="badge badge-corroborated" data-testid="offline-p06-badge">P06 Living/Minor Redacted: ${c.private_living_persons_redacted ? "True" : "False"}</span>
              <span class="${c.bias_motive_established_in_law ? "badge badge-corroborated" : "badge badge-contested"}">
                Bias Motive in Law: ${c.bias_motive_established_in_law ? "Established" : "Not Established"}
              </span>
            </div>
          </div>
          <div class="r3-tracks-grid">
            <div class="r3-track">
              <h4>1. Documented Event Summary</h4>
              <p>${escapeHtml(c.documented_event_summary)}</p>
            </div>
            <div class="r3-track r3-track-charges">
              <h4>2. Official Charging Instruments</h4>
              <ul>${chargesHtml || "<li>No formal charging instrument recorded.</li>"}</ul>
            </div>
            <div class="r3-track r3-track-motives">
              <h4>3. Attributed Alleged Motives</h4>
              <ul>${motivesHtml || "<li>No attributed motive statements recorded.</li>"}</ul>
            </div>
            <div class="r3-track r3-track-findings">
              <h4>4. Adjudicated Legal Findings</h4>
              <ul>${findingsHtml || "<li>Proceedings pending under presumption of innocence.</li>"}</ul>
            </div>
          </div>
        </article>
      `;
    }).join("");

    wrap.innerHTML = `
      <div class="card" data-testid="offline-r3-firewall">
        <div class="card-header-row">
          <div>
            <h2>Quadripartite R3 Legal-vs-Lived-Event Firewall</h2>
            <p class="tone-grey" style="margin:0;">Every contemporary or active legal case strictly separates documented harm, official charges (with P06 minor/living-person redaction &amp; presumption of innocence), attributed claims, and adjudicated court dispositions.</p>
          </div>
          <span class="badge badge-neutral">${escapeHtml(cases.length)} R3 Firewall Case(s)</span>
        </div>
        ${diagramSvg}
        <div class="cards-stack" style="margin-top:0.8rem; margin-bottom:0;">${caseCards}</div>
      </div>
    `;
  }

  // -------------------------------------------------------------------------
  // 2B. PROVENANCE LINEAGE DAG (WIRE-REPRINT COLLAPSE TO ROOT SOURCES)
  // -------------------------------------------------------------------------
  function renderProvenanceDagSection() {
    const wrap = document.getElementById("provenance-dag-container");
    if (!wrap) return;
    const chains = EDITION.provenance_chains || [];
    if (chains.length === 0) {
      wrap.innerHTML = "";
      return;
    }

    const totalSources = (EDITION.sources || []).length;
    const independentRoots = chains.length;
    const reprintTotal = Math.max(0, totalSources - independentRoots);
    const shownChains = chains.slice(0, 8);
    const rowH = 54;
    const height = Math.max(160, 48 + shownChains.length * rowH);
    const width = 800;

    const nodesSvg = shownChains.map((ch, idx) => {
      const y = 32 + idx * rowH;
      const rootLabel = ch.root_title.length > 42 ? ch.root_title.slice(0, 40) + "…" : ch.root_title;
      const derivText = ch.derivative_count > 0
        ? `${ch.derivative_count} reprint(s) collapsed -> 1 independent chain`
        : `${ch.span_count} verbatim witness span(s) · independent root`;
      const edgeStroke = ch.derivative_count > 0 ? "var(--accent-terracotta)" : "var(--accent-forest)";
      return `
        <g class="provenance-chain-row">
          <rect x="16" y="${y}" width="330" height="38" rx="4" fill="var(--bg-subtle)" stroke="var(--accent-navy)" stroke-width="1.3"/>
          <text x="26" y="${y + 16}" font-family="sans-serif" font-size="11" font-weight="500" fill="var(--ink-primary)">${escapeHtml(rootLabel)}</text>
          <text x="26" y="${y + 30}" font-family="monospace" font-size="9.5" fill="var(--ink-muted)">${escapeHtml(ch.root_source_type)} · ${escapeHtml(ch.reported_edtf || "undated")}</text>
          <line x1="346" y1="${y + 19}" x2="438" y2="${y + 19}" stroke="${edgeStroke}" stroke-width="1.6" stroke-dasharray="${ch.derivative_count > 0 ? "4,2" : "none"}"/>
          <rect x="438" y="${y + 4}" width="346" height="30" rx="4" fill="var(--bg-card)" stroke="${edgeStroke}" stroke-width="1.2"/>
          <text x="450" y="${y + 23}" font-family="monospace" font-size="10" fill="var(--ink-primary)">${escapeHtml(derivText)}</text>
        </g>
      `;
    }).join("");

    wrap.innerHTML = `
      <div class="card" data-testid="offline-provenance-dag">
        <div class="card-header-row">
          <div>
            <h2>Provenance Lineage DAG &amp; Wire-Reprint Deduplication</h2>
            <p class="tone-grey" style="margin:0;">Corroboration counts independent root provenance chains rather than syndicated wire reprints.</p>
          </div>
          <div class="badge-row">
            <span class="badge badge-corroborated">${escapeHtml(independentRoots)} Independent Root(s)</span>
            <span class="badge badge-neutral">${escapeHtml(totalSources)} Total Source(s) · ${escapeHtml(reprintTotal)} Collapsed Reprint(s)</span>
          </div>
        </div>
        <div class="svg-chart-wrap">
          <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="provenance-lineage-dag" aria-label="Provenance Lineage DAG showing ${independentRoots} independent primary source roots across ${totalSources} archived sources">
            <text x="16" y="18" font-family="monospace" font-size="10.5" fill="var(--ink-muted)">INDEPENDENT ROOT PROVENANCE SOURCE</text>
            <text x="438" y="18" font-family="monospace" font-size="10.5" fill="var(--ink-muted)">CORROBORATION &amp; REPRINT COLLAPSE</text>
            ${nodesSvg}
          </svg>
        </div>
      </div>
    `;
  }

  // -------------------------------------------------------------------------
  // 3. HONEST QUANTITATIVE, HONESTDID, DUAL-MODALITY, ALBERS, MSE & MANSKI RENDERERS
  // -------------------------------------------------------------------------
  function renderManskiBoundsSvg(brackets, titleText) {
    // STRICT ARCHITECTURAL INVARIANT: Partial-identification Manski bounds render ONLY
    // [lower_bound, upper_bound] identification brackets with ZERO central/midpoint line,
    // ZERO <path>, ZERO <polyline>, ZERO <circle>, ZERO <linearGradient>!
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
        <rect x="${padL}" y="${(y - 0.5).toFixed(1)}" width="${plotW}" height="1" fill="var(--grid-stroke)" fill-opacity="0.72"/>
        <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-family="monospace" font-size="11" fill="var(--ink-secondary)">${val.toFixed(1)}</text>
      `;
    }).join("");

    const bracketMarks = brackets.map((b, idx) => {
      const cx = padL + stepX * (idx + 0.5);
      const yTop = scaleY(b.upper_bound);
      const yBot = scaleY(b.lower_bound);
      const bandH = Math.max(2, yBot - yTop);
      return `
        <g class="manski-bracket" data-lower="${b.lower_bound}" data-upper="${b.upper_bound}">
          <rect class="manski-identification-region" x="${(cx - barHalf).toFixed(1)}" y="${yTop.toFixed(1)}" width="${(barHalf * 2).toFixed(1)}" height="${bandH.toFixed(1)}" fill="var(--badge-neutral-bg)" fill-opacity="0.72" stroke="var(--accent-navy)" stroke-width="1.5"/>
          <rect class="manski-upper-cap" x="${(cx - barHalf - 4).toFixed(1)}" y="${(yTop - 1.5).toFixed(1)}" width="${((barHalf + 4) * 2).toFixed(1)}" height="3" fill="var(--accent-terracotta)"/>
          <rect class="manski-lower-cap" x="${(cx - barHalf - 4).toFixed(1)}" y="${(yBot - 1.5).toFixed(1)}" width="${((barHalf + 4) * 2).toFixed(1)}" height="3" fill="var(--accent-navy)"/>
          <text x="${cx.toFixed(1)}" y="${Math.max(14, yTop - 6).toFixed(1)}" text-anchor="middle" font-family="monospace" font-size="10.5" fill="var(--accent-terracotta)">${b.upper_bound}</text>
          <text x="${cx.toFixed(1)}" y="${Math.min(height - 26, yBot + 13).toFixed(1)}" text-anchor="middle" font-family="monospace" font-size="10.5" fill="var(--accent-navy)">${b.lower_bound}</text>
          <text x="${cx.toFixed(1)}" y="${height - 12}" text-anchor="middle" font-family="sans-serif" font-size="11.5" fill="var(--ink-primary)">${escapeHtml(b.label)}</text>
        </g>
      `;
    }).join("");

    return `
      <div class="svg-chart-wrap">
        <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="manski-bounds" data-forbid-central-line="true" aria-label="${escapeHtml(titleText)} — Manski partial-identification bounds without central midpoint line">
          <rect x="${padL}" y="${padT}" width="1.5" height="${plotH}" fill="var(--ink-secondary)"/>
          <rect x="${padL}" y="${padT + plotH}" width="${plotW}" height="1.5" fill="var(--ink-secondary)"/>
          ${ticks}
          ${bracketMarks}
        </svg>
        <div class="mono" style="color:var(--ink-secondary); margin-top:0.35rem;">
          Partial-Identification Invariant Active: <code>forbid_central_point_line = true</code> (no midpoint estimate or central trend line is drawn inside unidentified bounds).
        </div>
      </div>
    `;
  }

  function renderHonestDidSvg(cs, titleText) {
    // STRICT RING-0 INVARIANT: HonestDiD breakdown fan renders ONLY shaded identified-set
    // and robust CI brackets with ZERO <path>, ZERO <polyline>, ZERO <line>, ZERO <circle>, ZERO <linearGradient>!
    const grid = (cs && cs.grid) || [];
    if (grid.length === 0) {
      return "<p>No HonestDiD sensitivity grid points available.</p>";
    }
    const width = 720;
    const height = 290;
    const padL = 74;
    const padR = 32;
    const padT = 30;
    const padB = 56;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    let minY = Math.min(0, ...grid.map((g) => g.ci_lower));
    let maxY = Math.max(0, ...grid.map((g) => g.ci_upper));
    if (maxY <= minY) maxY = minY + 1;
    const padSpan = (maxY - minY) * 0.14;
    const loDom = minY - padSpan;
    const hiDom = maxY + padSpan;
    const scaleY = (v) => padT + plotH - ((v - loDom) / (hiDom - loDom)) * plotH;

    const stepX = plotW / Math.max(1, grid.length);
    const halfOuter = Math.min(24, Math.max(9, stepX * 0.24));
    const halfInner = Math.max(5, halfOuter * 0.56);

    const yZero = scaleY(0);
    const ticks = [0, 0.25, 0.5, 0.75, 1.0].map((frac) => {
      const val = loDom + frac * (hiDom - loDom);
      const y = scaleY(val);
      return `
        <rect x="${padL}" y="${(y - 0.5).toFixed(1)}" width="${plotW}" height="1" fill="var(--grid-stroke)" fill-opacity="0.72"/>
        <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-family="monospace" font-size="10.5" fill="var(--ink-secondary)">${val.toFixed(2)}</text>
      `;
    }).join("");

    const brackets = grid.map((pt, idx) => {
      const cx = padL + stepX * (idx + 0.5);
      const yCiTop = scaleY(pt.ci_upper);
      const yCiBot = scaleY(pt.ci_lower);
      const yIdTop = scaleY(pt.identified_set_upper);
      const yIdBot = scaleY(pt.identified_set_lower);
      const tone = pt.excludes_zero ? "var(--accent-forest)" : "var(--accent-terracotta)";
      const fillBg = pt.excludes_zero ? "var(--badge-corroborated-bg)" : "var(--badge-contested-bg)";
      return `
        <g class="honest-did-bracket" data-m-bar="${pt.m_bar}" data-excludes-zero="${pt.excludes_zero ? "true" : "false"}">
          <rect x="${(cx - halfOuter).toFixed(1)}" y="${yCiTop.toFixed(1)}" width="${(halfOuter * 2).toFixed(1)}" height="${Math.max(2, yCiBot - yCiTop).toFixed(1)}" fill="${fillBg}" fill-opacity="0.72" stroke="${tone}" stroke-width="1.4"/>
          <rect x="${(cx - halfInner).toFixed(1)}" y="${yIdTop.toFixed(1)}" width="${(halfInner * 2).toFixed(1)}" height="${Math.max(2, yIdBot - yIdTop).toFixed(1)}" fill="${tone}" fill-opacity="0.28"/>
          <rect x="${(cx - halfOuter - 3).toFixed(1)}" y="${(yCiTop - 1.3).toFixed(1)}" width="${((halfOuter + 3) * 2).toFixed(1)}" height="2.6" fill="${tone}"/>
          <rect x="${(cx - halfOuter - 3).toFixed(1)}" y="${(yCiBot - 1.3).toFixed(1)}" width="${((halfOuter + 3) * 2).toFixed(1)}" height="2.6" fill="${tone}"/>
          <text x="${cx.toFixed(1)}" y="${height - 14}" text-anchor="middle" font-family="monospace" font-size="10.5" fill="var(--ink-primary)">M̄=${pt.m_bar}</text>
        </g>
      `;
    }).join("");

    const mStarLabel = cs.breakdown_m_star !== null && cs.breakdown_m_star !== undefined
      ? `Breakdown M* = ${cs.breakdown_m_star}`
      : "Breakdown M* > max grid";

    return `
      <div class="svg-chart-wrap">
        <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="honest-did" data-forbid-central-line="true" aria-label="${escapeHtml(titleText)} — HonestDiD partial-identification sensitivity fan (${escapeHtml(mStarLabel)}) with zero central line">
          <rect x="${padL}" y="${padT}" width="1.5" height="${plotH}" fill="var(--ink-secondary)"/>
          <rect x="${padL}" y="${padT + plotH}" width="${plotW}" height="1.5" fill="var(--ink-secondary)"/>
          ${ticks}
          <rect x="${padL}" y="${(yZero - 0.7).toFixed(1)}" width="${plotW}" height="1.4" fill="var(--ink-primary)" fill-opacity="0.72"/>
          ${brackets}
          <text x="${width - padR}" y="18" text-anchor="end" font-family="monospace" font-size="11" fill="var(--accent-navy)">${escapeHtml(mStarLabel)} (${escapeHtml(cs.restriction || "relative_magnitudes")})</text>
        </svg>
        <div class="mono" style="color:var(--ink-secondary); margin-top:0.35rem;">
          HonestDiD Partial-Identification Invariant Active: <code>forbid_central_point_line = true</code>, ${escapeHtml(mStarLabel)} (zero central trend curve drawn).
        </div>
      </div>
    `;
  }

  function renderMseCaptureRecaptureSvg(cs, titleText) {
    const items = (cs && cs.intervals) || [];
    if (items.length === 0) return "";
    const width = 720;
    const height = Math.max(170, 74 + items.length * 48);
    const padL = 195;
    const padR = 54;
    const padT = 26;
    const padB = 34;
    const plotW = width - padL - padR;

    const maxX = Math.max(10, ...items.map((it) => Math.max(it.ci_upper || 0, it.n_observed || 0))) * 1.14;
    const scaleX = (v) => padL + (Math.max(0, v) / maxX) * plotW;

    const rows = items.map((it, idx) => {
      const y = padT + 22 + idx * 44;
      const xObs = scaleX(it.n_observed || 0);
      const xLo = scaleX(it.ci_lower);
      const xHi = scaleX(it.ci_upper);
      const lbl = it.label.length > 26 ? it.label.slice(0, 24) + "…" : it.label;
      return `
        <g class="mse-interval-row">
          <text x="${padL - 10}" y="${y + 4}" text-anchor="end" font-family="sans-serif" font-size="11" fill="var(--ink-primary)">${escapeHtml(lbl)}</text>
          <rect x="${padL}" y="${y - 9}" width="${Math.max(2, xObs - padL).toFixed(1)}" height="18" fill="var(--badge-neutral-bg)" stroke="var(--accent-navy)" stroke-width="1"/>
          <rect x="${xLo.toFixed(1)}" y="${y - 6}" width="${Math.max(3, xHi - xLo).toFixed(1)}" height="12" fill="var(--accent-terracotta)" fill-opacity="0.32" stroke="var(--accent-terracotta)" stroke-width="1.4"/>
          <line x1="${xLo.toFixed(1)}" y1="${y - 10}" x2="${xLo.toFixed(1)}" y2="${y + 10}" stroke="var(--accent-terracotta)" stroke-width="2"/>
          <line x1="${xHi.toFixed(1)}" y1="${y - 10}" x2="${xHi.toFixed(1)}" y2="${y + 10}" stroke="var(--accent-terracotta)" stroke-width="2"/>
          <text x="${(xHi + 6).toFixed(1)}" y="${y + 4}" font-family="monospace" font-size="10" fill="var(--ink-secondary)">obs=${it.n_observed}, 95% [${it.ci_lower}, ${it.ci_upper}]</text>
        </g>
      `;
    }).join("");

    return `
      <div class="svg-chart-wrap">
        <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="mse-capture-recapture" aria-label="${escapeHtml(titleText)} — HRDAG MSE Capture-Recapture Observed vs. Dark-Figure Prevalence Intervals">
          <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${height - padB}" stroke="var(--ink-secondary)" stroke-width="1.3"/>
          ${rows}
        </svg>
        <div class="mono" style="color:var(--ink-secondary); margin-top:0.35rem;">
          HRDAG Multiple Systems Estimation (MSE): Observed list-union counts vs. bounded 95% dark-figure prevalence brackets <code>[ci_lower, ci_upper]</code>${cs.selected_model ? ", AICc Model: <code>" + escapeHtml(cs.selected_model) + "</code>" : ""}.
        </div>
      </div>
    `;
  }

  function renderDualModalityAndCensusSection() {
    const wrap = document.getElementById("dual-modality-container");
    if (!wrap) return;
    const dmRows = (EDITION.dual_modality_panel && EDITION.dual_modality_panel.rows) || [];
    const censusBreaks = EDITION.census_taxonomy_breaks || [];
    const cards = [];

    if (dmRows.length > 0) {
      const width = 760;
      const height = 285;
      const padL = 78;
      const padR = 30;
      const padT = 30;
      const padB = 52;
      const plotW = width - padL - padR;
      const plotH = height - padT - padB;

      const minYear = Math.min(...dmRows.map((r) => r.year));
      const maxYear = Math.max(...dmRows.map((r) => r.year));
      const maxVal = Math.max(1000, ...dmRows.map((r) => Math.max(r.ncvs_victimizations, r.fbi_incidents))) * 1.1;
      const scaleX = (yr) => padL + ((yr - minYear) / Math.max(1, maxYear - minYear)) * plotW;
      const scaleY = (v) => padT + plotH - (v / maxVal) * plotH;

      const ncvsPts = dmRows.map((r) => `${scaleX(r.year).toFixed(1)},${scaleY(r.ncvs_victimizations).toFixed(1)}`).join(" ");
      const fbiPts = dmRows.map((r) => `${scaleX(r.year).toFixed(1)},${scaleY(r.fbi_incidents).toFixed(1)}`).join(" ");

      const ratios = dmRows.map((r) => r.gap_ratio).filter((x) => typeof x === "number");
      const meanGap = ratios.length > 0 ? (ratios.reduce((a, b) => a + b, 0) / ratios.length).toFixed(1) : "30.0";
      const row2021 = dmRows.find((r) => r.year === 2021);
      const cov2021Pct = row2021 && typeof row2021.coverage_share === "number" ? (row2021.coverage_share * 100).toFixed(1) : "64.8";
      const x2021 = row2021 ? scaleX(2021) : null;

      const yTicks = [0, 0.25, 0.5, 0.75, 1.0].map((f) => {
        const val = maxVal * f;
        const y = scaleY(val);
        return `
          <line x1="${padL}" y1="${y.toFixed(1)}" x2="${width - padR}" y2="${y.toFixed(1)}" stroke="var(--grid-stroke)" stroke-dasharray="3,3" stroke-width="1"/>
          <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-family="monospace" font-size="10.5" fill="var(--ink-secondary)">${Math.round(val / 1000)}k</text>
        `;
      }).join("");

      const xTicks = dmRows.filter((_, idx) => idx === 0 || idx === dmRows.length - 1 || idx % 5 === 0).map((r) =>
        `<text x="${scaleX(r.year).toFixed(1)}" y="${height - 18}" text-anchor="middle" font-family="monospace" font-size="10.5" fill="var(--ink-secondary)">${r.year}</text>`
      ).join("");

      cards.push(`
        <article class="card" data-testid="offline-dual-modality-card">
          <div class="card-header-row">
            <div>
              <span class="mono">${escapeHtml(EDITION.dual_modality_panel.dataset_ark || "")}</span>
              <h3>Dual-Modality BJS NCVS Survey vs. FBI Police Hate-Crime Reporting Gap</h3>
            </div>
            <div class="badge-row">
              <span class="badge badge-contested">Mean NCVS/FBI Gap ~${escapeHtml(meanGap)}×</span>
              <span class="badge badge-neutral">2021 NIBRS Drop: ${escapeHtml(cov2021Pct)}% Coverage</span>
            </div>
          </div>
          <div class="svg-chart-wrap">
            <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="dual-modality-gap" aria-label="Dual-modality comparison of BJS NCVS estimated hate victimizations versus FBI reported incidents showing ~${escapeHtml(meanGap)}x reporting gap and 2021 NIBRS ${escapeHtml(cov2021Pct)}% coverage break">
              ${yTicks}
              <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="var(--ink-secondary)" stroke-width="1.3"/>
              <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="var(--ink-secondary)" stroke-width="1.3"/>
              ${x2021 !== null ? `<line x1="${x2021.toFixed(1)}" y1="${padT}" x2="${x2021.toFixed(1)}" y2="${padT + plotH}" stroke="var(--accent-terracotta)" stroke-dasharray="5,3" stroke-width="1.6"/><text x="${Math.min(width - padR - 4, x2021 - 6).toFixed(1)}" y="${padT + 14}" text-anchor="end" font-family="monospace" font-size="10" fill="var(--accent-terracotta)">2021 NIBRS Break (${escapeHtml(cov2021Pct)}%)</text>` : ""}
              <polyline fill="none" stroke="var(--accent-navy)" stroke-width="2.4" points="${ncvsPts}"/>
              <polyline fill="none" stroke="var(--accent-terracotta)" stroke-width="2.4" points="${fbiPts}"/>
              ${xTicks}
              <text x="${padL + 10}" y="${padT + 14}" font-family="sans-serif" font-size="11" fill="var(--accent-navy)">BJS NCVS Survey Victimizations</text>
              <text x="${padL + 10}" y="${padT + plotH - 8}" font-family="sans-serif" font-size="11" fill="var(--accent-terracotta)">FBI Administrative Police Reports</text>
            </svg>
          </div>
        </article>
      `);
    }

    if (censusBreaks.length > 0) {
      const width = 760;
      const height = 160;
      const padL = 44;
      const padR = 44;
      const lineY = 74;
      const years = censusBreaks.map((b) => Number(b.year));
      const minY = Math.min(...years);
      const maxY = Math.max(...years);
      const scaleX = (yr) => padL + ((yr - minY) / Math.max(1, maxY - minY)) * (width - padL - padR);

      const markers = censusBreaks.map((b, idx) => {
        const x = scaleX(Number(b.year));
        const above = idx % 2 === 0;
        const labelY = above ? lineY - 26 : lineY + 34;
        const stemEnd = above ? lineY - 16 : lineY + 18;
        const shortCode = String(b.code || "").split("_").slice(1, 3).join(" ");
        return `
          <g class="census-break-mark">
            <line x1="${x.toFixed(1)}" y1="${lineY}" x2="${x.toFixed(1)}" y2="${stemEnd}" stroke="var(--accent-amber)" stroke-width="1.5"/>
            <rect x="${(x - 4).toFixed(1)}" y="${lineY - 4}" width="8" height="8" fill="var(--accent-navy)" stroke="var(--bg-chart)" stroke-width="1"/>
            <text x="${x.toFixed(1)}" y="${labelY}" text-anchor="middle" font-family="monospace" font-size="10" fill="var(--ink-primary)">${escapeHtml(b.year)}</text>
            <text x="${x.toFixed(1)}" y="${above ? labelY - 12 : labelY + 13}" text-anchor="middle" font-family="sans-serif" font-size="9" fill="var(--ink-muted)">${escapeHtml(shortCode.slice(0, 18))}</text>
          </g>
        `;
      }).join("");

      cards.push(`
        <article class="card" data-testid="offline-census-breaks-card">
          <div class="card-header-row">
            <div>
              <h3>1870–2024 U.S. Census Racial Taxonomy &amp; Boundary Regime Breaks</h3>
              <p class="tone-grey" style="margin:0;">Denominator continuity shifts prohibiting naive multi-century pooled comparisons without boundary/taxonomy crosswalks.</p>
            </div>
            <span class="badge badge-neutral">${escapeHtml(censusBreaks.length)} Documented Regime Breaks</span>
          </div>
          <div class="svg-chart-wrap">
            <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="census-taxonomy-breaks" aria-label="Timeline of U.S. Census racial taxonomy and boundary breaks from ${minY} to ${maxY}">
              <line x1="${padL}" y1="${lineY}" x2="${width - padR}" y2="${lineY}" stroke="var(--border-strong)" stroke-width="2"/>
              ${markers}
            </svg>
          </div>
        </article>
      `);
    }

    wrap.innerHTML = cards.join("");
  }

  function renderAlbersSpatialMapSection() {
    const wrap = document.getElementById("albers-map-container");
    if (!wrap) return;
    const carto = EDITION.albers_cartography;
    if (!carto || !carto.states || carto.states.length === 0) {
      wrap.innerHTML = "";
      return;
    }

    const moranRun = (EDITION.analytical_runs || []).find(
      (r) => r.chart_spec && r.chart_spec.kind === "spatial_moran"
    );
    const lisaMap = {};
    if (moranRun && moranRun.chart_spec && Array.isArray(moranRun.chart_spec.lisa_units)) {
      moranRun.chart_spec.lisa_units.forEach((u) => {
        lisaMap[String(u.unit_id).toUpperCase()] = u;
      });
    }
    const panelMap = {};
    ((EDITION.state_spatial_panel && EDITION.state_spatial_panel.rows) || []).forEach((r) => {
      panelMap[String(r.state_abbr).toUpperCase()] = r;
    });

    const hasLisa = Object.keys(lisaMap).length > 0;
    const hasPanel = Object.keys(panelMap).length > 0;
    if (state.albersMode === "lisa" && !hasLisa && hasPanel) {
      state.albersMode = "nibrs_2021";
    }

    const fillForState = (abbr) => {
      if (state.albersMode === "lisa" && lisaMap[abbr]) {
        const cl = String(lisaMap[abbr].cluster || "NOT_SIGNIFICANT");
        if (cl === "HIGH_HIGH") return "#B84A2E";
        if (cl === "LOW_LOW") return "#2C5E8A";
        if (cl === "HIGH_LOW") return "#C7832B";
        if (cl === "LOW_HIGH") return "#4E8A6E";
        return "var(--map-base-fill)";
      }
      const pRow = panelMap[abbr];
      if (pRow) {
        const cov = state.albersMode === "nibrs_2024" ? pRow.nibrs_2024_coverage_share : pRow.nibrs_2021_coverage_share;
        if (typeof cov === "number") {
          if (cov < 0.5) return "#B84A2E";
          if (cov < 0.75) return "#C7832B";
          if (cov < 0.9) return "#4A7CA6";
          return "#2F7A52";
        }
      }
      return "var(--map-base-fill)";
    };

    const statesSvg = carto.states.map((st) => {
      const isSel = st.abbr === state.selectedStateAbbr;
      const fill = fillForState(st.abbr);
      return `
        <path class="albers-state-path" data-state-abbr="${escapeHtml(st.abbr)}" d="${escapeHtml(st.d)}" fill="${fill}" fill-opacity="${isSel ? "1" : "0.86"}" stroke="${isSel ? "var(--ink-primary)" : "var(--map-stroke)"}" stroke-width="${isSel ? "2.4" : "1"}">
          <title>${escapeHtml(st.name)} (${escapeHtml(st.abbr)})</title>
        </path>
      `;
    }).join("");

    const treatiesSvg = state.showTreaties
      ? (carto.treaties || []).map((t) => `
          <g class="albers-treaty-layer" data-treaty-id="${escapeHtml(t.id)}">
            <path d="${escapeHtml(t.d)}" fill="var(--accent-amber)" fill-opacity="0.16" stroke="var(--accent-amber)" stroke-width="1.6" stroke-dasharray="5,3">
              <title>${escapeHtml(t.label)} (${escapeHtml(t.statute_ref)})</title>
            </path>
          </g>
        `).join("")
      : "";

    const selState = carto.states.find((s) => s.abbr === state.selectedStateAbbr) || carto.states[0];
    const selLisa = selState ? lisaMap[selState.abbr] : null;
    const selPanel = selState ? panelMap[selState.abbr] : null;
    const readoutParts = [selState ? `${selState.name} (${selState.abbr})` : "Select a state"];
    if (selLisa) {
      readoutParts.push(`LISA: ${selLisa.cluster} (Local I=${selLisa.local_i}, BH-FDR p=${selLisa.p_value_fdr_bh})`);
    }
    if (selPanel) {
      if (typeof selPanel.nibrs_2021_coverage_share === "number") {
        readoutParts.push(`2021 NIBRS: ${Math.round(selPanel.nibrs_2021_coverage_share * 100)}%`);
      }
      if (typeof selPanel.nibrs_2024_coverage_share === "number") {
        readoutParts.push(`2024 NIBRS: ${Math.round(selPanel.nibrs_2024_coverage_share * 100)}%`);
      }
      if (typeof selPanel.reported_rate_per_100k === "number") {
        readoutParts.push(`Rate: ${selPanel.reported_rate_per_100k}/100k`);
      }
    }

    const moranSummary = moranRun && moranRun.chart_spec && typeof moranRun.chart_spec.morans_i === "number"
      ? `Global Moran's I = ${Number(moranRun.chart_spec.morans_i).toFixed(3)} (E[I] = ${Number(moranRun.chart_spec.expected_i || -0.02).toFixed(3)})`
      : "50-State + D.C. USGS Albers Equal-Area Projection";

    wrap.innerHTML = `
      <article class="card" data-testid="offline-albers-map-card">
        <div class="card-header-row">
          <div>
            <h3>50-State + D.C. Albers Equal-Area Map (LISA Clusters, NIBRS Coverage &amp; Indigenous Treaties)</h3>
            <p class="tone-grey" style="margin:0;">${escapeHtml(moranSummary)} · Zero-CDN USGS Albers Conic geometry with Alaska &amp; Hawaii insets.</p>
          </div>
          <div class="btn-row" style="margin-top:0;">
            ${hasLisa ? `<button type="button" class="btn ${state.albersMode === "lisa" ? "btn-active" : "btn-secondary"} albers-mode-btn" data-mode="lisa">LISA / Moran's I</button>` : ""}
            ${hasPanel ? `<button type="button" class="btn ${state.albersMode === "nibrs_2021" ? "btn-active" : "btn-secondary"} albers-mode-btn" data-mode="nibrs_2021">2021 NIBRS Coverage</button>` : ""}
            ${hasPanel ? `<button type="button" class="btn ${state.albersMode === "nibrs_2024" ? "btn-active" : "btn-secondary"} albers-mode-btn" data-mode="nibrs_2024">2024 NIBRS Coverage</button>` : ""}
            <button type="button" class="btn ${state.showTreaties ? "btn-active" : "btn-secondary"}" id="offline-treaties-toggle" data-testid="offline-treaties-toggle" aria-pressed="${state.showTreaties ? "true" : "false"}">Indigenous Treaties (${(carto.treaties || []).length})</button>
          </div>
        </div>
        <div class="svg-chart-wrap">
          <svg viewBox="${escapeHtml(carto.viewbox || "0 0 960 600")}" role="img" data-chart-kind="albers-spatial-map" aria-label="50-State plus District of Columbia Albers Equal-Area map showing spatial clustering, NIBRS coverage, and diachronic Indigenous treaty polygons">
            <rect x="20" y="420" width="225" height="162" rx="4" fill="none" stroke="var(--border-hairline)" stroke-dasharray="4,3"/>
            <text x="30" y="438" font-family="monospace" font-size="11" fill="var(--ink-muted)">AK INSET</text>
            <rect x="255" y="472" width="142" height="110" rx="4" fill="none" stroke="var(--border-hairline)" stroke-dasharray="4,3"/>
            <text x="265" y="490" font-family="monospace" font-size="11" fill="var(--ink-muted)">HI INSET</text>
            ${statesSvg}
            ${treatiesSvg}
          </svg>
        </div>
        <div id="albers-state-readout" class="mono" style="color:var(--ink-secondary); margin-top:0.35rem;">${escapeHtml(readoutParts.join(" — "))}</div>
      </article>
    `;

    wrap.querySelectorAll(".albers-mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.getAttribute("data-mode");
        if (mode) {
          state.albersMode = mode;
          renderAlbersSpatialMapSection();
        }
      });
    });
    const treatyBtn = document.getElementById("offline-treaties-toggle");
    if (treatyBtn) {
      treatyBtn.addEventListener("click", () => {
        state.showTreaties = !state.showTreaties;
        renderAlbersSpatialMapSection();
      });
    }
    wrap.querySelectorAll(".albers-state-path").forEach((pEl) => {
      pEl.addEventListener("click", () => {
        const ab = pEl.getAttribute("data-state-abbr");
        if (ab) {
          state.selectedStateAbbr = ab;
          renderAlbersSpatialMapSection();
        }
      });
    });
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
      ? `<line x1="${scaleX(0).toFixed(1)}" y1="${padT}" x2="${scaleX(0).toFixed(1)}" y2="${height - padB}" stroke="var(--border-strong)" stroke-dasharray="4,3" stroke-width="1.2"/>`
      : "";

    const rowsSvg = intervals.map((item, idx) => {
      const y = padT + 22 + idx * 38;
      const x1 = scaleX(item.lower_bound);
      const x2 = scaleX(item.upper_bound);
      const xm = scaleX(item.estimate);
      const crudeMark = (typeof item.crude_rate === "number")
        ? `<circle cx="${scaleX(item.crude_rate).toFixed(1)}" cy="${y}" r="4" fill="none" stroke="var(--accent-terracotta)" stroke-width="1.6"/>`
        : "";
      return `
        <g class="interval-row">
          <text x="${padL - 10}" y="${y + 4}" text-anchor="end" font-family="monospace" font-size="11.5" fill="var(--ink-primary)">${escapeHtml(item.label)}</text>
          <line x1="${x1.toFixed(1)}" y1="${y}" x2="${x2.toFixed(1)}" y2="${y}" stroke="var(--accent-navy)" stroke-width="2.5"/>
          <line x1="${x1.toFixed(1)}" y1="${y - 6}" x2="${x1.toFixed(1)}" y2="${y + 6}" stroke="var(--accent-navy)" stroke-width="2"/>
          <line x1="${x2.toFixed(1)}" y1="${y - 6}" x2="${x2.toFixed(1)}" y2="${y + 6}" stroke="var(--accent-navy)" stroke-width="2"/>
          ${crudeMark}
          <circle cx="${xm.toFixed(1)}" cy="${y}" r="4.5" fill="var(--accent-forest)"/>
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

  function formatTaxonomyLabel(raw) {
    return String(raw || "")
      .replace(/^S[0-3]_/, (m) => m.slice(0, 2) + " ")
      .toLowerCase()
      .replace(/_/g, " ")
      .replace(/\\b\\w/g, (ch) => ch.toUpperCase());
  }

  function renderStratificationAuditSection() {
    const wrap = document.getElementById("stratification-audit-container");
    if (!wrap) return;
    const strat = EDITION.corpus_stratification;
    if (!strat || !strat.total_cases) {
      wrap.innerHTML = "";
      return;
    }

    const total = Number(strat.total_cases) || 0;
    const nonLethalPct = Math.round((Number(strat.non_lethal_case_share) || 0) * 1000) / 10;
    const lethalPct = Math.round((100 - nonLethalPct) * 10) / 10;
    const s3Pct = Math.round((Number(strat.s3_landmark_share) || 0) * 1000) / 10;
    const scaleJ = Number(strat.scale_stratum_shannon_evenness || 0).toFixed(3);
    const scaleHhi = Number(strat.scale_stratum_hhi || 0).toFixed(3);
    const salienceJ = Number(strat.media_salience_shannon_evenness || 0).toFixed(3);
    const meanObsPct = Math.round((Number(strat.mean_observed_dimension_ratio) || 0) * 1000) / 10;
    const meanEnt = Number(strat.mean_uncertainty_entropy_bits || 0).toFixed(2);

    const scaleEntries = Object.entries(strat.scale_stratum_counts || {}).sort((a, b) => Number(b[1]) - Number(a[1]));
    const missEntries = Object.entries(strat.missingness_regime_counts || {})
      .filter(([, count]) => Number(count) > 0)
      .sort((a, b) => Number(b[1]) - Number(a[1]));

    const maxScale = Math.max(1, ...scaleEntries.map(([, c]) => Number(c) || 0));
    const maxMiss = Math.max(1, ...missEntries.map(([, c]) => Number(c) || 0));

    const width = 760;
    const leftPad = 246;
    const barMaxW = 430;
    const rowH = 26;
    const scaleSectionY = 30;
    const missSectionY = scaleSectionY + scaleEntries.length * rowH + 40;
    const height = missSectionY + Math.max(1, missEntries.length) * rowH + 22;

    const scaleRowsSvg = scaleEntries.map(([key, count], idx) => {
      const y = scaleSectionY + idx * rowH;
      const n = Number(count) || 0;
      const w = Math.max(2, (n / maxScale) * barMaxW);
      const lbl = formatTaxonomyLabel(key);
      const shortLbl = lbl.length > 34 ? lbl.slice(0, 32) + "…" : lbl;
      const pct = total > 0 ? Math.round((n / total) * 100) : 0;
      return `
        <g class="strat-bar-row">
          <text x="${leftPad - 10}" y="${y + 14}" text-anchor="end" font-family="sans-serif" font-size="11" fill="var(--ink-primary)">${escapeHtml(shortLbl)}</text>
          <rect x="${leftPad}" y="${y + 3}" width="${w.toFixed(1)}" height="14" rx="2" fill="var(--accent-navy)" fill-opacity="0.82"/>
          <text x="${(leftPad + w + 8).toFixed(1)}" y="${y + 14}" font-family="monospace" font-size="10.5" fill="var(--ink-secondary)">${n} (${pct}%)</text>
        </g>
      `;
    }).join("");

    const missRowsSvg = missEntries.map(([key, count], idx) => {
      const y = missSectionY + idx * rowH;
      const n = Number(count) || 0;
      const w = Math.max(2, (n / maxMiss) * barMaxW);
      const lbl = formatTaxonomyLabel(key);
      const shortLbl = lbl.length > 34 ? lbl.slice(0, 32) + "…" : lbl;
      const pct = total > 0 ? Math.round((n / total) * 100) : 0;
      return `
        <g class="strat-bar-row">
          <text x="${leftPad - 10}" y="${y + 14}" text-anchor="end" font-family="sans-serif" font-size="11" fill="var(--ink-primary)">${escapeHtml(shortLbl)}</text>
          <rect x="${leftPad}" y="${y + 3}" width="${w.toFixed(1)}" height="14" rx="2" fill="var(--accent-amber)" fill-opacity="0.82"/>
          <text x="${(leftPad + w + 8).toFixed(1)}" y="${y + 14}" font-family="monospace" font-size="10.5" fill="var(--ink-secondary)">${n} (${pct}%)</text>
        </g>
      `;
    }).join("");

    const mseProj = strat.mse_dark_figure_projection || null;
    let mseBlockHtml = "";
    if (mseProj) {
      const chNames = (mseProj.channels || []).map(formatTaxonomyLabel).join(", ");
      if (mseProj.identifiable && mseProj.result) {
        const res = mseProj.result;
        const obsN = res.n_observed ?? res.observed_count ?? "N/A";
        const ciLo = res.ci_lower ?? "N/A";
        const ciHi = res.ci_upper ?? "N/A";
        const estN = res.n_total_estimate ?? res.estimated_total ?? "N/A";
        const modelName = res.selected_model_name || res.selected_model || "AICc log-linear";
        mseBlockHtml = `
          <div class="meta-grid" style="margin-top:0.75rem;">
            <div class="meta-item"><strong>HRDAG MSE Channels (3-List)</strong>${escapeHtml(chNames)}</div>
            <div class="meta-item"><strong>Observed Union vs. Dark-Figure 95% Interval</strong><code>n_obs = ${escapeHtml(obsN)}</code> | <code>95% CI [${escapeHtml(ciLo)}, ${escapeHtml(ciHi)}]</code> (N̂ = ${escapeHtml(estN)})</div>
            <div class="meta-item"><strong>Selected Log-Linear Model</strong><code>${escapeHtml(modelName)}</code></div>
          </div>
        `;
      } else {
        mseBlockHtml = `
          <div class="meta-grid" style="margin-top:0.75rem;">
            <div class="meta-item"><strong>HRDAG MSE Channels (3-List)</strong>${escapeHtml(chNames)}</div>
            <div class="meta-item"><strong>Fienberg-Rinaldo Sparsity Abstention</strong>${escapeHtml(mseProj.reason || "Sparse capture matrix abstained from point estimation.")}</div>
          </div>
        `;
      }
    }

    const biasBadgeClass = strat.headline_bias_warning ? "badge badge-contested" : "badge badge-corroborated";
    const biasBadgeText = strat.headline_bias_warning
      ? `Headline-Bias Warning (S3 ${s3Pct}%)`
      : `Anti-Headline-Bias Guard Passed (S3 ${s3Pct}%)`;

    wrap.innerHTML = `
      <article class="card" data-testid="offline-stratification-audit-card">
        <div class="card-header-row">
          <div>
            <h3>Corpus Stratification &amp; Anti-Headline-Bias Selection Audit</h3>
            <p class="tone-grey" style="margin:0;">Multi-factor case coverage across scale strata, lethal versus non-lethal mechanisms, archival missingness regimes, and 3-channel HRDAG MSE dark-figure diagnostics.</p>
          </div>
          <span class="${biasBadgeClass}">${escapeHtml(biasBadgeText)}</span>
        </div>
        <div class="meta-grid">
          <div class="meta-item"><strong>Stratified Case Profiles</strong>${escapeHtml(total)} active public records</div>
          <div class="meta-item"><strong>Scale Shannon Evenness (J) &amp; HHI</strong><code>J = ${escapeHtml(scaleJ)}</code> (HHI ${escapeHtml(scaleHhi)})</div>
          <div class="meta-item"><strong>Salience Shannon Evenness (J)</strong><code>J = ${escapeHtml(salienceJ)}</code> (S3 landmark share ${escapeHtml(s3Pct)}%)</div>
          <div class="meta-item"><strong>Non-Lethal vs. Lethal Balance</strong>${escapeHtml(nonLethalPct)}% non-lethal / ${escapeHtml(lethalPct)}% lethal</div>
          <div class="meta-item"><strong>12-Slot Completeness &amp; Entropy</strong>${escapeHtml(meanObsPct)}% observed (${escapeHtml(meanEnt)} uncertainty bits)</div>
        </div>
        <div class="svg-chart-wrap">
          <svg viewBox="0 0 ${width} ${height}" role="img" data-chart-kind="corpus-stratification" aria-label="Corpus stratification distribution across ${total} cases by scale stratum and missingness regime">
            <text x="${leftPad}" y="18" font-family="sans-serif" font-size="11.5" font-weight="500" fill="var(--ink-secondary)">Scale &amp; Scope Stratum Distribution</text>
            ${scaleRowsSvg}
            <text x="${leftPad}" y="${missSectionY - 12}" font-family="sans-serif" font-size="11.5" font-weight="500" fill="var(--ink-secondary)">Archival Missingness &amp; Redaction Regimes</text>
            ${missRowsSvg}
          </svg>
        </div>
        ${mseBlockHtml}
      </article>
    `;
  }

  function renderQuantitativeWorkspace() {
    renderStratificationAuditSection();
    renderDualModalityAndCensusSection();
    renderAlbersSpatialMapSection();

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
          let chartHtml = "";
          if (cs.kind === "honest_did") {
            chartHtml = renderHonestDidSvg(cs, run.research_question);
          } else if (cs.kind === "mse_capture_recapture") {
            chartHtml = renderMseCaptureRecaptureSvg(cs, run.research_question);
          } else if (cs.kind === "manski_bounds" || run.forbid_central_point_line) {
            chartHtml = renderManskiBoundsSvg(cs.intervals || [], run.research_question);
          } else if (cs.kind === "spatial_moran") {
            chartHtml = `<div class="mono" style="color:var(--ink-secondary); margin:0.4rem 0;">Mapped interactively in the 50-State + D.C. Albers Equal-Area Map above (Global Moran's I = ${escapeHtml(cs.morans_i ?? "N/A")}, E[I] = ${escapeHtml(cs.expected_i ?? "N/A")}).</div>`;
          } else {
            chartHtml = renderIntervalEstimatesSvg(cs.intervals || [], cs.kind || run.method_family);
          }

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
                  <span class="mono">${escapeHtml(ds.ark_id)}</span> — <code>${escapeHtml(ds.archive_relpath)}</code>
                  <h3>${escapeHtml(ds.title)} (v${escapeHtml(ds.version)})</h3>
                </div>
                <span class="badge badge-contested">Missingness: ${escapeHtml(ds.missingness_regime)}</span>
              </div>
              <div class="meta-grid">
                <div class="meta-item"><strong>Unit of Analysis &amp; Rows</strong>${escapeHtml(ds.unit_of_analysis)} (${escapeHtml(ds.row_count)} rows)</div>
                <div class="meta-item"><strong>Denominator Methodology</strong>${escapeHtml(ds.denominator_methodology)}</div>
                <div class="meta-item"><strong>Temporal &amp; Spatial Scope</strong><code>${escapeHtml(ds.temporal_coverage_edtf)}</code> — ${escapeHtml(ds.geographic_scope)}</div>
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
    initThemeToggle();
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

    renderR3FirewallSection();
    renderKnowledgeWorkspace();
    renderProvenanceDagSection();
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
