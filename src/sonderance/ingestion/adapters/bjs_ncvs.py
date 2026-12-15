"""Verified BJS National Crime Victimization Survey (NCVS) SODA2 Public Domain Adapter."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
import pyarrow as pa
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import (
    ArchivalUpstreamError,
    IngestedSourceBundle,
    SlidingWindowRateLimiter,
    persist_source_artifact,
)
from sonderance.ingestion.adapters.fbi_cde import (
    build_dual_modality_fbi_ncvs_comparison_dataset,
)
from sonderance.ingestion.security import assert_domain_permitted
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import ArkObjectKind, canonical_json_bytes, mint_ark, new_uuid7
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import StatisticalDataset

__all__ = [
    "BjsNcvsAdapter",
    "KNOWN_NCVS_MEASUREMENT_BREAKS",
    "NCVS_PARQUET_SCHEMA",
    "NcvsValidationError",
    "build_dual_modality_fbi_ncvs_comparison_dataset",
    "compute_ncvs_complex_survey_estimates",
    "compute_weighted_nonreporting_summary",
    "parse_ncvs_notify",
    "validate_and_normalize_ncvs_row",
]


class NcvsValidationError(ValueError):
    """Raised when BJS NCVS SODA2 rows contain invalid reporting indicators or survey weights."""


NCVS_PARQUET_SCHEMA = pa.schema(
    [
        pa.field("idper", pa.string()),
        pa.field("year", pa.int32()),
        pa.field("yearq", pa.string()),
        pa.field("race_ethnicity", pa.string()),
        pa.field("sex", pa.string()),
        pa.field("ager", pa.string()),
        pa.field("region", pa.string()),
        pa.field("newoff", pa.string()),
        pa.field("seriousviolent", pa.string()),
        pa.field("notify_raw", pa.string()),
        pa.field("notify_status", pa.string()),
        pa.field("reported_to_police", pa.bool_()),
        pa.field("wgtviccy", pa.float64()),
        pa.field("newwgt", pa.float64()),
        pa.field("pseudostratum", pa.string()),
        pa.field("secucode", pa.string()),
    ]
)

KNOWN_NCVS_MEASUREMENT_BREAKS: list[dict[str, Any]] = [
    {
        "edtf": "1993",
        "code": "NCS_TO_NCVS_REDESIGN",
        "description": "Transition from National Crime Survey (NCS) to redesigned NCVS instrument.",
    },
    {
        "edtf": "2006",
        "code": "NCVS_2006_METHODOLOGICAL_ANOMALY",
        "description": "Rural/new-sample interviewer and computer-assisted interviewing transition break.",
    },
    {
        "edtf": "2016",
        "code": "NCVS_2016_DECENNIAL_SAMPLE_REDESIGN",
        "description": "2010 Census frame sample redesign and split-sample calibration.",
    },
    {
        "edtf": "2024",
        "code": "NCVS_2024_SPLIT_SAMPLE_INSTRUMENT_REDESIGN",
        "description": "BJS split-sample legacy vs redesigned survey instrument roll-out.",
    },
]


def parse_ncvs_notify(raw_notify: Any) -> tuple[str, str, bool | None]:
    """Validate and normalize the NCVS `notify` police-reporting indicator.

    Returns `(raw_str, canonical_status, reported_to_police_bool_or_none)`.
    """
    if raw_notify is None:
        raise NcvsValidationError("NCVS row missing mandatory `notify` police-reporting indicator.")
    text = str(raw_notify).strip()
    if not text:
        raise NcvsValidationError("NCVS row has empty `notify` police-reporting indicator.")

    lower = text.lower()
    if lower in {"1", "1.0", "yes", "true", "reported"} or lower.startswith(
        ("yes", "reported to police")
    ):
        return text, "REPORTED_TO_POLICE", True
    if lower in {"2", "2.0", "no", "false", "unreported", "not reported"} or lower.startswith(
        ("no", "did not report", "not reported")
    ):
        return text, "NOT_REPORTED_TO_POLICE", False
    if lower in {"3", "3.0", "8", "8.0", "9", "9.0", "residue", "unknown"} or (
        "don't know" in lower or "dont know" in lower or "not ascertained" in lower
    ):
        return text, "UNKNOWN_OR_RESIDUE", None

    raise NcvsValidationError(f"Unrecognized NCVS `notify` reporting code: {raw_notify!r}")


def _parse_positive_weight(raw_value: Any, field_name: str) -> float | None:
    if raw_value is None or str(raw_value).strip() == "":
        return None
    try:
        val = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise NcvsValidationError(
            f"Invalid non-numeric NCVS survey weight {field_name}={raw_value!r}"
        ) from exc
    if not math.isfinite(val) or val <= 0.0:
        raise NcvsValidationError(
            f"NCVS survey weight `{field_name}` must be finite and > 0, got {val!r}"
        )
    return val


def validate_and_normalize_ncvs_row(row: dict[str, Any], *, index: int = 0) -> dict[str, Any]:
    """Validate an NCVS SODA2 JSON row (`notify`, `year`, positive weights) into Parquet typing."""
    raw_year = row.get("year")
    if raw_year is None or str(raw_year).strip() == "":
        raise NcvsValidationError(f"NCVS row {index} missing `year`.")
    try:
        year = int(float(str(raw_year).strip()))
    except ValueError as exc:
        raise NcvsValidationError(f"NCVS row {index} has invalid `year`: {raw_year!r}") from exc
    if not (1970 <= year <= 2100):
        raise NcvsValidationError(f"NCVS row {index} `year` out of range: {year}")

    notify_raw, notify_status, reported_bool = parse_ncvs_notify(row.get("notify"))

    w_vic = _parse_positive_weight(row.get("wgtviccy"), "wgtviccy")
    w_new = _parse_positive_weight(row.get("newwgt"), "newwgt")
    if w_vic is None and w_new is None:
        raise NcvsValidationError(
            f"NCVS row {index} must carry at least one positive weight (`newwgt` or `wgtviccy`)."
        )
    effective_wgtviccy = w_vic if w_vic is not None else (w_new or 0.0)
    effective_newwgt = w_new if w_new is not None else effective_wgtviccy

    def _opt_str(key: str) -> str | None:
        v = row.get(key)
        if v is None:
            return None
        s = str(v).strip()
        return s if s else None

    return {
        "idper": _opt_str("idper") or f"ncvs_row_{index}",
        "year": year,
        "yearq": _opt_str("yearq"),
        "race_ethnicity": _opt_str("race_ethnicity") or _opt_str("race"),
        "sex": _opt_str("sex"),
        "ager": _opt_str("ager"),
        "region": _opt_str("region"),
        "newoff": _opt_str("newoff") or _opt_str("newcrime"),
        "seriousviolent": _opt_str("seriousviolent"),
        "notify_raw": notify_raw,
        "notify_status": notify_status,
        "reported_to_police": reported_bool,
        "wgtviccy": effective_wgtviccy,
        "newwgt": effective_newwgt,
        "pseudostratum": _opt_str("pseudostratum"),
        "secucode": _opt_str("secucode"),
    }


def compute_weighted_nonreporting_summary(normalized_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute weighted police reporting vs dark-figure non-reporting rates across NCVS rows."""
    total_w = 0.0
    known_notify_w = 0.0
    reported_w = 0.0
    unreported_w = 0.0

    for row in normalized_rows:
        w = float(row["newwgt"])
        total_w += w
        rep = row["reported_to_police"]
        if rep is True:
            known_notify_w += w
            reported_w += w
        elif rep is False:
            known_notify_w += w
            unreported_w += w

    return {
        "row_count": len(normalized_rows),
        "total_weighted_victimizations": round(total_w, 4),
        "reported_weighted_fraction": (
            round(reported_w / known_notify_w, 6) if known_notify_w > 0 else 0.0
        ),
        "unreported_weighted_fraction": (
            round(unreported_w / known_notify_w, 6) if known_notify_w > 0 else 0.0
        ),
    }


def _taylor_stratified_psu_variance(
    psu_totals_by_stratum: Mapping[str, Mapping[str, float]],
) -> tuple[float, int, int, int]:
    """Compute ultimate-cluster (Woodruff 1971) stratified-PSU variance with centered lonely-PSU adjustment.

    Returns `(variance, strata_count, total_psu_count, single_psu_strata_count)`.
    """
    strata_count = len(psu_totals_by_stratum)
    if strata_count == 0:
        return 0.0, 0, 0, 0

    all_psu_vals: list[float] = []
    for psu_map in psu_totals_by_stratum.values():
        all_psu_vals.extend(psu_map.values())
    total_psus = len(all_psu_vals)
    grand_psu_mean = sum(all_psu_vals) / max(1, total_psus)

    variance = 0.0
    single_psu_strata = 0
    for psu_map in psu_totals_by_stratum.values():
        vals = list(psu_map.values())
        n_h = len(vals)
        if n_h >= 2:
            mean_h = sum(vals) / n_h
            sq_sum = sum((v - mean_h) ** 2 for v in vals)
            variance += (n_h / (n_h - 1)) * sq_sum
        elif n_h == 1:
            # Standard Stata `singleunit(centered)` / R `survey.lonely.psu="adjust"`
            single_psu_strata += 1
            variance += (vals[0] - grand_psu_mean) ** 2
    return max(0.0, variance), strata_count, total_psus, single_psu_strata


def compute_ncvs_complex_survey_estimates(
    normalized_rows: Sequence[Mapping[str, Any]],
    *,
    weight_col: str = "wgtviccy",
    z_critical: float = 1.959963984540054,
) -> dict[str, Any]:
    """Compute design-consistent Taylor-linearized stratified-PSU estimates and 95% CIs
    for BJS NCVS victimization totals and police non-reporting proportions using
    `pseudostratum` (stratum) and `secucode` (PSU / SECU).

    Follows BJS NCVS direct variance estimation methodology (`svyset secucode [pweight=wgtviccy],
    strata(pseudostratum) singleunit(centered)`).
    """
    if not normalized_rows:
        return {
            "row_count": 0,
            "weight_column": weight_col,
            "total_weighted_victimizations": 0.0,
            "total_weighted_se": 0.0,
            "total_weighted_ci95_lower": 0.0,
            "total_weighted_ci95_upper": 0.0,
            "total_weighted_rse_pct": 0.0,
            "unreported_weighted_fraction": 0.0,
            "unreported_se": 0.0,
            "unreported_ci95_lower": 0.0,
            "unreported_ci95_upper": 0.0,
            "reported_weighted_fraction": 0.0,
            "strata_count": 0,
            "psu_count": 0,
            "single_psu_strata_count": 0,
            "degrees_of_freedom": 0,
            "design_variables_present": False,
        }

    total_w = 0.0
    known_notify_w = 0.0
    unreported_w = 0.0
    reported_w = 0.0

    # Aggregate total weights by (stratum, psu)
    total_by_stratum_psu: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    has_design_vars = False

    parsed_records: list[tuple[str, str, float, bool | None]] = []
    for idx, row in enumerate(normalized_rows):
        raw_w = row.get(weight_col)
        if raw_w is None:
            raw_w = row.get("newwgt", row.get("wgtviccy", 0.0))
        w = float(raw_w)
        if not math.isfinite(w) or w <= 0.0:
            continue

        stratum_raw = row.get("pseudostratum")
        psu_raw = row.get("secucode")
        if stratum_raw is not None and str(stratum_raw).strip() and psu_raw is not None and str(psu_raw).strip():
            has_design_vars = True
            stratum_key = str(stratum_raw).strip()
            psu_key = str(psu_raw).strip()
        else:
            # Graceful fallback when test fixtures omit design columns: treat each row as a PSU in 1 stratum
            stratum_key = "__SINGLE_STRATUM_FALLBACK__"
            psu_key = f"row_{idx}"

        rep = row.get("reported_to_police")
        rep_bool: bool | None = rep if isinstance(rep, bool) else None
        total_w += w
        if rep_bool is True:
            known_notify_w += w
            reported_w += w
        elif rep_bool is False:
            known_notify_w += w
            unreported_w += w

        total_by_stratum_psu[stratum_key][psu_key] += w
        parsed_records.append((stratum_key, psu_key, w, rep_bool))

    var_total, strata_count, psu_count, single_psu_strata = _taylor_stratified_psu_variance(
        total_by_stratum_psu
    )
    se_total = math.sqrt(var_total)
    ci_total_lo = max(0.0, total_w - z_critical * se_total)
    ci_total_hi = total_w + z_critical * se_total
    rse_pct = (se_total / total_w * 100.0) if total_w > 0.0 else 0.0

    # Taylor-linearized ratio variance for p_hat = U_hat / D_hat (unreported fraction)
    p_unrep = (unreported_w / known_notify_w) if known_notify_w > 0.0 else 0.0
    p_rep = (reported_w / known_notify_w) if known_notify_w > 0.0 else 0.0
    if known_notify_w > 0.0:
        z_by_stratum_psu: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for stratum_key, psu_key, w, rep_bool in parsed_records:
            if rep_bool is None:
                continue
            u_i = w if rep_bool is False else 0.0
            d_i = w
            z_i = (u_i - p_unrep * d_i) / known_notify_w
            z_by_stratum_psu[stratum_key][psu_key] += z_i
        var_p, _, _, _ = _taylor_stratified_psu_variance(z_by_stratum_psu)
        se_p = math.sqrt(var_p)
    else:
        se_p = 0.0

    ci_p_lo = max(0.0, p_unrep - z_critical * se_p)
    ci_p_hi = min(1.0, p_unrep + z_critical * se_p)
    df = max(1, psu_count - strata_count)

    return {
        "row_count": len(parsed_records),
        "weight_column": weight_col,
        "total_weighted_victimizations": round(total_w, 2),
        "total_weighted_se": round(se_total, 2),
        "total_weighted_ci95_lower": round(ci_total_lo, 2),
        "total_weighted_ci95_upper": round(ci_total_hi, 2),
        "total_weighted_rse_pct": round(rse_pct, 4),
        "unreported_weighted_fraction": round(p_unrep, 6),
        "unreported_se": round(se_p, 6),
        "unreported_ci95_lower": round(ci_p_lo, 6),
        "unreported_ci95_upper": round(ci_p_hi, 6),
        "reported_weighted_fraction": round(p_rep, 6),
        "strata_count": strata_count,
        "psu_count": psu_count,
        "single_psu_strata_count": single_psu_strata,
        "degrees_of_freedom": df,
        "design_variables_present": has_design_vars,
    }


class BjsNcvsAdapter:
    """Verified Tier-1 Public Domain adapter for BJS NCVS SODA2 (`api.ojp.gov/bjsdataset/v1`)."""

    adapter_name: str = "bjs_ncvs_soda2"
    PERSONAL_VICTIMIZATION_URL: str = "https://api.ojp.gov/bjsdataset/v1/gcuy-rt5g.json"
    NO_COPYRIGHT_US_URI: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"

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
            max_requests=30,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def fetch_rows(
        self,
        *,
        where_clause: str | None = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Query BJS NCVS SODA2 endpoint and validate every row's `notify` and survey weights."""
        assert_domain_permitted(self.PERSONAL_VICTIMIZATION_URL)
        self.rate_limiter.acquire()

        params: dict[str, str] = {
            "$limit": str(max(1, min(limit, 500_000))),
            "$offset": str(max(0, offset)),
        }
        if where_clause:
            params["$where"] = where_clause

        response = self._client.get(
            self.PERSONAL_VICTIMIZATION_URL,
            params=params,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        if response.status_code == 429:
            raise ArchivalUpstreamError("BJS NCVS SODA2 API returned HTTP 429 rate-limit status.")
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError("BJS NCVS SODA2 API returned unexpected HTML payload.")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ArchivalUpstreamError("Expected JSON array of SODA2 records from BJS NCVS API.")

        normalized = [
            validate_and_normalize_ncvs_row(raw, index=idx)
            for idx, raw in enumerate(payload)
            if isinstance(raw, dict)
        ]
        if not normalized:
            raise NcvsValidationError("BJS NCVS query returned zero valid victimization rows.")
        return normalized

    def fetch_bundles(self, query: str = "", *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol by returning a validated SODA2 batch bundle."""
        where_clause = query.strip() or None
        rows = self.fetch_rows(where_clause=where_clause, limit=limit)
        years = sorted({int(r["year"]) for r in rows})
        edtf_cov = f"{years[0]:04d}" if len(years) == 1 else f"{years[0]:04d}/{years[-1]:04d}"
        parse_edtf(edtf_cov)
        summary = compute_weighted_nonreporting_summary(rows)
        uri_suffix = f"?$limit={limit}" + (f"&$where={where_clause}" if where_clause else "")
        return [
            IngestedSourceBundle(
                uri=f"{self.PERSONAL_VICTIMIZATION_URL}{uri_suffix}",
                title="BJS National Crime Victimization Survey (NCVS) Personal Victimization SODA2 Extract",
                source_type="SURVEY_DATASET",
                raw_bytes=canonical_json_bytes(rows),
                raw_text=(
                    f"BJS NCVS Personal Victimization ({edtf_cov}): {summary['row_count']} rows; "
                    f"unreported weighted fraction = {summary['unreported_weighted_fraction']:.3f}"
                ),
                holding_institution="Bureau of Justice Statistics (US Department of Justice)",
                reported_edtf=edtf_cov,
                copyright_status_uri=self.NO_COPYRIGHT_US_URI,
                risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
                metadata={"adapter": self.adapter_name, "summary": summary},
            )
        ]

    def materialize_statistical_dataset(
        self,
        session: Session,
        cas: ContentAddressedStore,
        *,
        slug: str = "bjs-ncvs-personal-victimization",
        version: str = "2026.10",
        where_clause: str | None = None,
        limit: int = 1000,
    ) -> StatisticalDataset:
        """Fetch NCVS rows, validate `notify` & weights, and materialize CAS Parquet + Kernel Dataset."""
        settings = get_settings()
        existing = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == slug,
                StatisticalDataset.version == version,
            )
        )
        if existing is not None:
            return existing

        normalized_rows = self.fetch_rows(where_clause=where_clause, limit=limit)
        years = sorted({int(r["year"]) for r in normalized_rows})
        temporal_edtf = (
            f"{years[0]:04d}" if len(years) == 1 else f"{years[0]:04d}/{years[-1]:04d}"
        )
        parse_edtf(temporal_edtf)

        summary = compute_weighted_nonreporting_summary(normalized_rows)
        source_uri = f"{self.PERSONAL_VICTIMIZATION_URL}?dataset={slug}&version={version}"
        backing_source = persist_source_artifact(
            session,
            cas,
            uri=source_uri,
            title=f"BJS NCVS Personal Victimization SODA2 Snapshot ({version})",
            source_type="SURVEY_DATASET",
            raw_bytes=canonical_json_bytes(normalized_rows),
            raw_text=(
                f"BJS NCVS ({temporal_edtf}) validated microdata: {len(normalized_rows)} rows; "
                f"weighted police non-reporting fraction={summary['unreported_weighted_fraction']:.4f}."
            ),
            holding_institution="Bureau of Justice Statistics (US DOJ)",
            reported_edtf=temporal_edtf,
            copyright_status_uri=self.NO_COPYRIGHT_US_URI,
            metadata={"adapter": self.adapter_name, "nonreporting_summary": summary},
        )
        src_lnode = register_lineage_node(
            session,
            node_kind="SOURCE",
            object_id=backing_source.id,
            ark_id=backing_source.ark_id,
            content_sha256=backing_source.content_sha256,
        )

        parquet_sha256, parquet_relpath, schema_dict = cas.put_parquet_rows(
            normalized_rows,
            schema=NCVS_PARQUET_SCHEMA,
        )

        ds_id = new_uuid7()
        dataset = StatisticalDataset(
            id=ds_id,
            ark_id=mint_ark(
                ArkObjectKind.DATASET,
                f"{slug}-{version}",
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            ),
            slug=slug,
            version=version,
            title=f"BJS National Crime Victimization Survey (NCVS) Personal Victimization ({version})",
            unit_of_analysis="person-incident-weighted",
            universe_definition=(
                "Nationally representative sample of non-institutionalized US household "
                "residents age 12 and older (excludes homicides)."
            ),
            denominator_methodology=(
                "BJS complex multistage cluster probability weights (`newwgt`, `wgtviccy`) "
                "with `pseudostratum` and `secucode` Taylor-series variance units."
            ),
            temporal_coverage_edtf=temporal_edtf,
            geographic_scope=(
                "United States (National & Census Regions; sub-state geography suppressed per 34 U.S.C. § 10134)"
            ),
            source_modality="HOUSEHOLD_PROBABILITY_SURVEY",
            missingness_regime="MNAR",
            known_measurement_breaks_json=KNOWN_NCVS_MEASUREMENT_BREAKS,
            license_uri=self.NO_COPYRIGHT_US_URI,
            parquet_sha256=parquet_sha256,
            parquet_cas_relpath=parquet_relpath,
            row_count=len(normalized_rows),
            schema_json=schema_dict,
            is_synthetic=False,
        )
        session.add(dataset)
        session.flush()

        ds_lnode = register_lineage_node(
            session,
            node_kind="DATASET",
            object_id=dataset.id,
            ark_id=dataset.ark_id,
            content_sha256=parquet_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=src_lnode.id,
            downstream_node_id=ds_lnode.id,
            derivation_role="PARQUET_MATERIALIZATION",
        )
        session.flush()
        return dataset
