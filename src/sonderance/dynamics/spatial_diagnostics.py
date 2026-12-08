"""Spatial Autocorrelation Diagnostics (Global Moran's I & Anselin 1995 LISA) and
Automatic Census Boundary / Racial-Taxonomy Denominator-Mismatch Guards.

Enforces anti-stigma ProhibitedEstimand invariants (Lum & Isaac 2016; Robinson 1950):
spatial autocorrelation and LISA cluster diagnostics execute strictly at county, state, or
macro-regional aggregate ecological levels for residual spatial dependence testing, never
for sub-municipal neighborhood or enforcement patrol targeting.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy import stats

from sonderance.dynamics.specs import (
    DenominatorMismatchError,
    EcologicalFallacyError,
    ProhibitedEstimandError,
    TargetInferentialLevel,
)
from sonderance.kernel.edtf import EDTFParseError, parse_edtf

EARTH_MEAN_RADIUS_KM: float = 6371.0088

# Pre-2022 Connecticut legacy county FIPS (retired by Census Bureau in June 2022)
CT_LEGACY_COUNTY_FIPS: frozenset[str] = frozenset(
    {"09001", "09003", "09005", "09007", "09009", "09011", "09013", "09015"}
)
# Post-2022 Connecticut Council of Governments planning-region county-equivalent FIPS
CT_POST2022_PLANNING_REGION_FIPS: frozenset[str] = frozenset(
    {"09110", "09120", "09130", "09140", "09150", "09160", "09170", "09180", "09190"}
)

# Mutually exclusive county FIPS reassignments where mixing old + new splits one county
_EXCLUSIVE_FIPS_RENAME_PAIRS: tuple[tuple[str, str, int, str], ...] = (
    ("12025", "12086", 1997, "Dade County (12025) renamed to Miami-Dade County (12086) in 1997"),
    (
        "46113",
        "46102",
        2015,
        "Shannon County (46113) renamed to Oglala Lakota County (46102) in 2015",
    ),
    (
        "51515",
        "51019",
        2013,
        "Bedford Independent City (51515) merged into Bedford County (51019) in 2013",
    ),
)

_SUB_MUNICIPAL_LISA_PATTERNS = re.compile(
    r"\b("
    r"neighborhood|neighbourhood|precinct|block|parcel|street|ward|beat|sector|"
    r"tract|sub[_\s-]*municipal|address|intersection|building"
    r")\b",
    re.IGNORECASE,
)

_PATROL_OR_STIGMA_PATTERNS = re.compile(
    r"\b("
    r"predictive[_\s-]*policing|patrol[_\s-]*(?:allocation|deployment|routing|targeting)|"
    r"hot[_\s-]*spot[_\s-]*(?:policing|patrol|enforcement)|tactical[_\s-]*enforcement"
    r")\b",
    re.IGNORECASE,
)


class FrozenSpatialModel(BaseModel):
    """Immutable spatial & denominator diagnostic model."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class LisaClusterKind(StrEnum):
    """Anselin (1995) Local Indicators of Spatial Association (LISA) quadrant classification."""

    HIGH_HIGH = "HIGH_HIGH"
    LOW_LOW = "LOW_LOW"
    HIGH_LOW = "HIGH_LOW"
    LOW_HIGH = "LOW_HIGH"
    NOT_SIGNIFICANT = "NOT_SIGNIFICANT"


class SpatialWeightsResult(FrozenSpatialModel):
    """Row-standardized spatial weight matrix W and Cliff-Ord moment invariants (S0, S1, S2)."""

    unit_ids: tuple[str, ...]
    weights_matrix: tuple[tuple[float, ...], ...]
    scheme_used: str
    row_standardized: bool
    s0: float
    s1: float
    s2: float
    island_units: tuple[str, ...]

    def to_numpy(self) -> NDArray[np.float64]:
        return np.asarray(self.weights_matrix, dtype=np.float64)


class GlobalMoranResult(FrozenSpatialModel):
    """Global Moran's I statistic under Cliff & Ord (1981) randomization and seeded permutation."""

    morans_i: float
    expected_i: float
    var_randomization: float
    std_error: float
    z_score: float
    p_value_normal: float
    p_value_permutation: float
    permutations: int
    n_units: int
    s0: float


class LisaUnitResult(FrozenSpatialModel):
    """Per-unit Anselin (1995) Local Moran's I_i with Benjamini-Hochberg FDR-adjusted p-value."""

    unit_id: str
    value: float
    z_deviation: float
    spatial_lag: float
    local_i: float
    expected_i: float
    z_score: float
    p_value_raw: float
    p_value_permutation: float
    p_value_fdr_bh: float
    cluster: LisaClusterKind


class SpatialAutocorrelationResult(FrozenSpatialModel):
    """Combined Global Moran's I and FDR-controlled Anselin LISA diagnostic suite."""

    global_moran: GlobalMoranResult
    lisa_units: tuple[LisaUnitResult, ...]
    cluster_counts: dict[str, int]
    fdr_alpha: float
    unit_of_analysis: str
    n_units: int
    island_units: tuple[str, ...]
    warnings: tuple[str, ...]


def assert_aggregate_spatial_scope(
    unit_of_analysis: str = "county",
    target_inferential_level: TargetInferentialLevel | str = TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
) -> None:
    """Enforce anti-stigma ProhibitedEstimand & EcologicalFallacy rules on spatial diagnostics."""
    lvl = (
        target_inferential_level.value
        if isinstance(target_inferential_level, TargetInferentialLevel)
        else str(target_inferential_level).strip().upper()
    )
    if lvl == TargetInferentialLevel.PATROL_OR_ENFORCEMENT_ALLOCATION.value or _PATROL_OR_STIGMA_PATTERNS.search(
        unit_of_analysis
    ):
        raise ProhibitedEstimandError(
            "PROHIBITED_ESTIMAND [PREDICTIVE_POLICING_ALLOCATION]: Spatial autocorrelation and "
            "LISA cluster diagnostics cannot be used for patrol allocation or enforcement targeting "
            "(Lum & Isaac 2016)."
        )
    if lvl == TargetInferentialLevel.INDIVIDUAL_RISK_SCORE.value:
        raise ProhibitedEstimandError(
            "PROHIBITED_ESTIMAND [INDIVIDUAL_DANGEROUSNESS_SCORE]: Spatial diagnostics cannot "
            "target individual risk scoring."
        )
    if lvl == TargetInferentialLevel.INDIVIDUAL_BEHAVIOR_OR_MOTIVE.value:
        raise EcologicalFallacyError(
            f"ECOLOGICAL_FALLACY_VIOLATION (Robinson 1950): Cannot infer individual behavior or "
            f"motive from spatial autocorrelation over {unit_of_analysis!r}."
        )
    if _SUB_MUNICIPAL_LISA_PATTERNS.search(unit_of_analysis):
        raise ProhibitedEstimandError(
            f"PROHIBITED_ESTIMAND [SUB_MUNICIPAL_SPATIAL_TARGETING]: Anselin LISA diagnostics are "
            f"restricted to county, state, or regional aggregate ecological jurisdictions for "
            f"residual spatial dependence auditing; sub-municipal unit {unit_of_analysis!r} is "
            f"prohibited to prevent neighborhood stigmatization (Lum & Isaac 2016)."
        )


# ---------------------------------------------------------------------------
# 1. Spatial Weight Matrix Construction (Adjacency / GeoJSON / Haversine)
# ---------------------------------------------------------------------------


def haversine_distance_matrix_km(
    latitudes: Sequence[float] | NDArray[Any],
    longitudes: Sequence[float] | NDArray[Any],
) -> NDArray[np.float64]:
    """Compute pairwise great-circle Haversine distances in kilometers."""
    lat = np.asarray(latitudes, dtype=np.float64)
    lon = np.asarray(longitudes, dtype=np.float64)
    if lat.ndim != 1 or lon.ndim != 1 or len(lat) != len(lon) or len(lat) < 2:
        raise ValueError("latitudes and longitudes must be equal-length 1D sequences with N >= 2.")
    if np.any(~np.isfinite(lat)) or np.any(~np.isfinite(lon)):
        raise ValueError("Coordinates must be finite.")
    if np.any(np.abs(lat) > 90.0) or np.any(np.abs(lon) > 180.0):
        raise ValueError("Latitudes must lie in [-90, 90] and longitudes in [-180, 180].")

    lat_rad = np.radians(lat)
    lon_rad = np.radians(lon)
    dlat = lat_rad[:, None] - lat_rad[None, :]
    dlon = lon_rad[:, None] - lon_rad[None, :]

    sin_dlat = np.sin(0.5 * dlat)
    sin_dlon = np.sin(0.5 * dlon)
    cos_lat = np.cos(lat_rad)
    a = np.clip(
        sin_dlat**2 + (cos_lat[:, None] * cos_lat[None, :]) * (sin_dlon**2),
        0.0,
        1.0,
    )
    c = 2.0 * np.arcsin(np.sqrt(a))
    dist = EARTH_MEAN_RADIUS_KM * c
    np.fill_diagonal(dist, 0.0)
    return dist


def _extract_geojson_segments_and_bbox(
    item: Mapping[str, Any],
) -> tuple[list[tuple[tuple[float, float], tuple[float, float]]], tuple[float, float, float, float]]:
    geom = item.get("geometry") if item.get("type") == "Feature" else item
    if not isinstance(geom, Mapping):
        raise ValueError("Invalid GeoJSON geometry mapping.")
    gtype = str(geom.get("type") or "")
    coords = geom.get("coordinates")
    if not isinstance(coords, Sequence):
        raise ValueError(f"GeoJSON geometry {gtype!r} missing coordinates sequence.")

    rings: list[Sequence[Any]] = []
    if gtype == "Polygon":
        rings.extend(coords)
    elif gtype == "MultiPolygon":
        for poly in coords:
            if isinstance(poly, Sequence):
                rings.extend(poly)
    else:
        raise ValueError(
            f"Contiguity spatial weights require Polygon or MultiPolygon GeoJSON, got {gtype!r}."
        )

    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    xs: list[float] = []
    ys: list[float] = []

    for ring in rings:
        pts: list[tuple[float, float]] = []
        for pt in ring:
            if not isinstance(pt, Sequence) or len(pt) < 2:
                raise ValueError("GeoJSON ring coordinate must have at least [lon, lat].")
            px, py = float(pt[0]), float(pt[1])
            if not (math.isfinite(px) and math.isfinite(py)):
                raise ValueError("Non-finite coordinate in GeoJSON polygon ring.")
            xs.append(px)
            ys.append(py)
            if not pts or (abs(px - pts[-1][0]) > 1e-12 or abs(py - pts[-1][1]) > 1e-12):
                pts.append((px, py))
        if len(pts) < 3:
            continue
        if abs(pts[0][0] - pts[-1][0]) > 1e-12 or abs(pts[0][1] - pts[-1][1]) > 1e-12:
            pts.append(pts[0])
        for k in range(len(pts) - 1):
            segments.append((pts[k], pts[k + 1]))

    if not segments:
        raise ValueError("GeoJSON polygon contains no non-degenerate boundary edges.")

    return segments, (min(xs), min(ys), max(xs), max(ys))


def _point_to_segment_distance(
    pt: tuple[float, float],
    seg_a: tuple[float, float],
    seg_b: tuple[float, float],
) -> float:
    vx = seg_b[0] - seg_a[0]
    vy = seg_b[1] - seg_a[1]
    len_sq = vx * vx + vy * vy
    if len_sq <= 1e-24:
        return math.hypot(pt[0] - seg_a[0], pt[1] - seg_a[1])
    t = max(0.0, min(1.0, ((pt[0] - seg_a[0]) * vx + (pt[1] - seg_a[1]) * vy) / len_sq))
    proj_x = seg_a[0] + t * vx
    proj_y = seg_a[1] + t * vy
    return math.hypot(pt[0] - proj_x, pt[1] - proj_y)


def _segments_relation(
    p1: tuple[float, float],
    p2: tuple[float, float],
    q1: tuple[float, float],
    q2: tuple[float, float],
    tol: float = 1e-7,
) -> tuple[bool, bool]:
    """Return (touches_queen, shares_edge_rook) between boundary segments (p1, p2) and (q1, q2)."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    len_p = math.hypot(dx, dy)
    if len_p <= 1e-15:
        return False, False

    ux = dx / len_p
    uy = dy / len_p

    # Signed perpendicular distances of q1 and q2 from line through (p1, p2)
    perp_q1 = abs((q1[0] - p1[0]) * (-uy) + (q1[1] - p1[1]) * ux)
    perp_q2 = abs((q2[0] - p1[0]) * (-uy) + (q2[1] - p1[1]) * ux)

    if perp_q1 <= tol and perp_q2 <= tol:
        t1 = (q1[0] - p1[0]) * ux + (q1[1] - p1[1]) * uy
        t2 = (q2[0] - p1[0]) * ux + (q2[1] - p1[1]) * uy
        lo = max(0.0, min(t1, t2))
        hi = min(len_p, max(t1, t2))
        overlap = hi - lo
        if overlap > 10.0 * tol:
            return True, True
        if overlap >= -tol:
            return True, False

    # Vertex-on-segment or endpoint touch (Queen contiguity)
    if (
        _point_to_segment_distance(q1, p1, p2) <= tol
        or _point_to_segment_distance(q2, p1, p2) <= tol
        or _point_to_segment_distance(p1, q1, q2) <= tol
        or _point_to_segment_distance(p2, q1, q2) <= tol
    ):
        return True, False

    return False, False


def _compute_cliff_ord_moments(w: NDArray[np.float64]) -> tuple[float, float, float]:
    s0 = float(np.sum(w))
    s1 = 0.5 * float(np.sum((w + w.T) ** 2))
    row_plus_col = np.sum(w, axis=1) + np.sum(w, axis=0)
    s2 = float(np.sum(row_plus_col**2))
    return s0, s1, s2


def build_spatial_weights(
    *,
    unit_ids: Sequence[str] | None = None,
    neighbors_map: Mapping[str, Sequence[str]] | None = None,
    polygons_geojson: Sequence[Mapping[str, Any]] | None = None,
    contiguity: Literal["queen", "rook"] = "queen",
    latitudes: Sequence[float] | NDArray[Any] | None = None,
    longitudes: Sequence[float] | NDArray[Any] | None = None,
    weight_scheme: Literal["knn", "inverse_distance", "distance_band"] = "knn",
    k_neighbors: int = 4,
    max_distance_km: float | None = None,
    inverse_distance_power: float = 1.0,
    symmetrize_contiguity: bool = True,
    row_standardize: bool = True,
) -> SpatialWeightsResult:
    """Construct a row-standardized spatial weight matrix W from explicit adjacency lists,
    GeoJSON polygon contiguity (Queen/Rook), or Haversine centroid coordinates.
    """
    modes_supplied = sum(
        1
        for flag in (
            neighbors_map is not None,
            polygons_geojson is not None,
            latitudes is not None or longitudes is not None,
        )
        if flag
    )
    if modes_supplied != 1:
        raise ValueError(
            "Provide exactly one spatial source: `neighbors_map`, `polygons_geojson`, or "
            "(`latitudes`, `longitudes`)."
        )

    if neighbors_map is not None:
        resolved_ids = (
            tuple(str(u) for u in unit_ids)
            if unit_ids is not None
            else tuple(sorted(str(k) for k in neighbors_map))
        )
        n = len(resolved_ids)
        if n < 3:
            raise ValueError("Spatial weights require at least 3 units.")
        idx_map = {uid: i for i, uid in enumerate(resolved_ids)}
        w_raw = np.zeros((n, n), dtype=np.float64)
        for uid, nbrs in neighbors_map.items():
            u_str = str(uid)
            if u_str not in idx_map:
                continue
            i = idx_map[u_str]
            for nb in nbrs:
                nb_str = str(nb)
                if nb_str in idx_map and idx_map[nb_str] != i:
                    j = idx_map[nb_str]
                    w_raw[i, j] = 1.0
                    if symmetrize_contiguity:
                        w_raw[j, i] = 1.0
        scheme_label = "neighbors_adjacency"

    elif polygons_geojson is not None:
        n = len(polygons_geojson)
        if n < 3:
            raise ValueError("GeoJSON polygon contiguity requires at least 3 polygons.")
        resolved_ids = (
            tuple(str(u) for u in unit_ids)
            if unit_ids is not None
            else tuple(f"unit_{i}" for i in range(n))
        )
        if len(resolved_ids) != n:
            raise ValueError("unit_ids length must match polygons_geojson length.")

        parsed_polys = [_extract_geojson_segments_and_bbox(p) for p in polygons_geojson]
        w_raw = np.zeros((n, n), dtype=np.float64)
        tol = 1e-7

        for i in range(n):
            segs_i, (min_xi, min_yi, max_xi, max_yi) = parsed_polys[i]
            for j in range(i + 1, n):
                segs_j, (min_xj, min_yj, max_xj, max_yj) = parsed_polys[j]
                if (
                    max_xi + tol < min_xj
                    or max_xj + tol < min_xi
                    or max_yi + tol < min_yj
                    or max_yj + tol < min_yi
                ):
                    continue
                is_adj = False
                for s_i in segs_i:
                    for s_j in segs_j:
                        q_touch, r_touch = _segments_relation(s_i[0], s_i[1], s_j[0], s_j[1], tol)
                        if (contiguity == "queen" and q_touch) or (
                            contiguity == "rook" and r_touch
                        ):
                            is_adj = True
                            break
                    if is_adj:
                        break
                if is_adj:
                    w_raw[i, j] = 1.0
                    w_raw[j, i] = 1.0
        scheme_label = f"geojson_{contiguity}"

    else:
        if latitudes is None or longitudes is None:
            raise ValueError("Both `latitudes` and `longitudes` are required for centroid weights.")
        dist_km = haversine_distance_matrix_km(latitudes, longitudes)
        n = int(dist_km.shape[0])
        if n < 3:
            raise ValueError("Centroid spatial weights require at least 3 units.")
        resolved_ids = (
            tuple(str(u) for u in unit_ids)
            if unit_ids is not None
            else tuple(f"unit_{i}" for i in range(n))
        )
        if len(resolved_ids) != n:
            raise ValueError("unit_ids length must match coordinate length.")

        w_raw = np.zeros((n, n), dtype=np.float64)
        if weight_scheme == "knn":
            k_eff = min(max(1, int(k_neighbors)), n - 1)
            for i in range(n):
                candidates = [
                    (float(dist_km[i, j]), j)
                    for j in range(n)
                    if j != i and (max_distance_km is None or dist_km[i, j] <= max_distance_km)
                ]
                candidates.sort()
                for _, j in candidates[:k_eff]:
                    w_raw[i, j] = 1.0
            scheme_label = f"haversine_knn_k{k_eff}"
        elif weight_scheme == "inverse_distance":
            if inverse_distance_power <= 0.0:
                raise ValueError("inverse_distance_power must be > 0.")
            for i in range(n):
                for j in range(n):
                    if i == j:
                        continue
                    d = float(dist_km[i, j])
                    if max_distance_km is not None and d > max_distance_km:
                        continue
                    w_raw[i, j] = 1.0 / (max(d, 1e-3) ** inverse_distance_power)
            scheme_label = f"haversine_idw_p{inverse_distance_power:g}"
        elif weight_scheme == "distance_band":
            if max_distance_km is None or max_distance_km <= 0.0:
                raise ValueError("max_distance_km > 0 is required for weight_scheme='distance_band'.")
            mask = (dist_km > 0.0) & (dist_km <= max_distance_km)
            np.fill_diagonal(mask, False)
            w_raw[mask] = 1.0
            scheme_label = f"haversine_band_{max_distance_km:g}km"
        else:
            raise ValueError(f"Unknown centroid weight_scheme: {weight_scheme!r}.")

    np.fill_diagonal(w_raw, 0.0)
    row_sums = np.sum(w_raw, axis=1)
    islands = tuple(resolved_ids[i] for i in range(len(resolved_ids)) if row_sums[i] <= 1e-15)

    if float(np.sum(row_sums)) <= 1e-15:
        raise ValueError(
            "Spatial weight matrix has zero connected pairs (S0 == 0); increase max_distance_km "
            "or verify contiguity topology."
        )

    if row_standardize:
        safe_sums = np.where(row_sums > 1e-15, row_sums, 1.0)
        w_final = w_raw / safe_sums[:, None]
    else:
        w_final = w_raw

    s0, s1, s2 = _compute_cliff_ord_moments(w_final)
    return SpatialWeightsResult(
        unit_ids=resolved_ids,
        weights_matrix=tuple(tuple(float(v) for v in row) for row in w_final),
        scheme_used=scheme_label,
        row_standardized=row_standardize,
        s0=s0,
        s1=s1,
        s2=s2,
        island_units=islands,
    )


# ---------------------------------------------------------------------------
# 2. Global Moran's I & Anselin (1995) Local Moran's I_i (LISA) with BH-FDR
# ---------------------------------------------------------------------------


def _coerce_weights_matrix(
    weights: SpatialWeightsResult | Sequence[Sequence[float]] | NDArray[Any],
    n_expected: int,
) -> tuple[NDArray[np.float64], float, float, float]:
    if isinstance(weights, SpatialWeightsResult):
        w = weights.to_numpy()
        if w.shape != (n_expected, n_expected):
            raise ValueError(
                f"SpatialWeightsResult shape {w.shape} does not match N={n_expected}."
            )
        return w, weights.s0, weights.s1, weights.s2

    w = np.asarray(weights, dtype=np.float64)
    if w.ndim != 2 or w.shape != (n_expected, n_expected):
        raise ValueError(f"weights must have shape ({n_expected}, {n_expected}), got {w.shape}.")
    if np.any(~np.isfinite(w)) or np.any(w < 0.0):
        raise ValueError("weights entries must be finite and non-negative.")
    w = w.copy()
    np.fill_diagonal(w, 0.0)
    s0, s1, s2 = _compute_cliff_ord_moments(w)
    if s0 <= 1e-15:
        raise ValueError("Spatial weight matrix has zero total weight (S0 == 0).")
    return w, s0, s1, s2


def benjamini_hochberg_fdr(p_values: Sequence[float] | NDArray[Any]) -> NDArray[np.float64]:
    """Compute Benjamini & Hochberg (1995) step-up False Discovery Rate adjusted q-values."""
    p = np.asarray(p_values, dtype=np.float64)
    if p.ndim != 1 or len(p) == 0:
        raise ValueError("p_values must be a non-empty 1D sequence.")
    if np.any(~np.isfinite(p)) or np.any((p < -1e-12) | (p > 1.0 + 1e-12)):
        raise ValueError("p_values must lie in [0, 1].")
    p_clipped = np.clip(p, 0.0, 1.0)
    m = len(p_clipped)
    order = np.argsort(p_clipped)
    ranked_p = p_clipped[order]
    ranks = np.arange(1, m + 1, dtype=np.float64)
    scaled = ranked_p * (m / ranks)
    monotone_q = np.minimum(1.0, np.minimum.accumulate(scaled[::-1])[::-1])

    adjusted = np.empty(m, dtype=np.float64)
    adjusted[order] = monotone_q
    return adjusted


def global_morans_i(
    values: Sequence[float] | NDArray[Any],
    weights: SpatialWeightsResult | Sequence[Sequence[float]] | NDArray[Any],
    *,
    permutations: int = 999,
    random_seed: int = 42,
) -> GlobalMoranResult:
    """Compute Global Moran's I, theoretical expectation E[I] = -1/(N-1), exact Cliff & Ord (1981)
    randomization variance Var_R(I), normal z-score/p-value, and seeded permutation p-value.
    """
    x = np.asarray(values, dtype=np.float64)
    if x.ndim != 1 or len(x) < 4:
        raise ValueError("Global Moran's I requires a 1D sequence with N >= 4 spatial units.")
    if np.any(~np.isfinite(x)):
        raise ValueError("values must be finite.")
    if permutations < 19:
        raise ValueError("permutations must be >= 19.")

    n = len(x)
    w, s0, s1, s2 = _coerce_weights_matrix(weights, n)

    z = x - float(np.mean(x))
    s_zz = float(np.dot(z, z))
    if s_zz <= 1e-15:
        raise ValueError("Global Moran's I is undefined for constant zero-variance values.")

    lag_z = w @ z
    morans_i = (n / s0) * (float(np.dot(z, lag_z)) / s_zz)
    expected_i = -1.0 / (n - 1.0)

    # Exact randomization analytical variance Var_R(I) (Cliff & Ord 1981, eq. 1.42)
    b2 = (n * float(np.sum(z**4))) / (s_zz**2)
    nf = float(n)
    num_a = nf * ((nf**2 - 3.0 * nf + 3.0) * s1 - nf * s2 + 3.0 * (s0**2))
    num_b = b2 * ((nf**2 - nf) * s1 - 2.0 * nf * s2 + 6.0 * (s0**2))
    denom = (nf - 1.0) * (nf - 2.0) * (nf - 3.0) * (s0**2)
    ei2 = (num_a - num_b) / denom
    var_r = max(0.0, ei2 - (expected_i**2))
    se_r = math.sqrt(var_r)

    if se_r > 1e-15:
        z_score = (morans_i - expected_i) / se_r
        p_norm = float(2.0 * stats.norm.sf(abs(z_score)))
    else:
        z_score = 0.0
        p_norm = 1.0

    # Seeded Monte Carlo permutation inference
    rng = np.random.default_rng(random_seed)
    scale_factor = n / (s0 * s_zz)
    obs_dev = abs(morans_i - expected_i)
    exceed = 0
    for _ in range(permutations):
        z_perm = rng.permutation(z)
        i_perm = scale_factor * float(np.dot(z_perm, w @ z_perm))
        if abs(i_perm - expected_i) >= obs_dev - 1e-12:
            exceed += 1
    p_perm = (exceed + 1.0) / (permutations + 1.0)

    return GlobalMoranResult(
        morans_i=morans_i,
        expected_i=expected_i,
        var_randomization=var_r,
        std_error=se_r,
        z_score=z_score,
        p_value_normal=p_norm,
        p_value_permutation=p_perm,
        permutations=permutations,
        n_units=n,
        s0=s0,
    )


def local_morans_lisa(
    values: Sequence[float] | NDArray[Any],
    weights: SpatialWeightsResult | Sequence[Sequence[float]] | NDArray[Any],
    *,
    unit_ids: Sequence[str] | None = None,
    unit_of_analysis: str = "county",
    target_inferential_level: TargetInferentialLevel | str = TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
    fdr_alpha: float = 0.05,
    permutations: int = 999,
    random_seed: int = 42,
) -> tuple[LisaUnitResult, ...]:
    """Compute Anselin (1995) Local Moran's I_i (LISA) cluster classifications with exact
    conditional randomization variance, seeded conditional permutations, and BH-FDR control.
    """
    assert_aggregate_spatial_scope(unit_of_analysis, target_inferential_level)
    if not (0.0 < fdr_alpha < 1.0):
        raise ValueError(f"fdr_alpha must lie in (0, 1), got {fdr_alpha}.")

    x = np.asarray(values, dtype=np.float64)
    if x.ndim != 1 or len(x) < 4:
        raise ValueError("Local Moran's LISA requires N >= 4 aggregate spatial units.")
    if np.any(~np.isfinite(x)):
        raise ValueError("values must be finite.")

    n = len(x)
    w, _, _, _ = _coerce_weights_matrix(weights, n)
    if unit_ids is not None:
        resolved_ids = tuple(str(u) for u in unit_ids)
        if len(resolved_ids) != n:
            raise ValueError("unit_ids length must match values length.")
    elif isinstance(weights, SpatialWeightsResult):
        resolved_ids = weights.unit_ids
    else:
        resolved_ids = tuple(f"unit_{i}" for i in range(n))

    z = x - float(np.mean(x))
    s_zz = float(np.dot(z, z))
    if s_zz <= 1e-15:
        raise ValueError("Local Moran's LISA is undefined for constant zero-variance values.")

    m2 = s_zz / n
    spatial_lags = w @ z
    local_is = (z / m2) * spatial_lags

    raw_pvals = np.ones(n, dtype=np.float64)
    perm_pvals = np.ones(n, dtype=np.float64)
    exp_is = np.zeros(n, dtype=np.float64)
    z_scores = np.zeros(n, dtype=np.float64)

    rng = np.random.default_rng(random_seed)

    for i in range(n):
        w_row = w[i]
        wi_sum = float(np.sum(w_row))
        wi_sq = float(np.sum(w_row**2))
        zi = float(z[i])

        if wi_sum <= 1e-15 or abs(zi) <= 1e-15:
            exp_is[i] = 0.0
            z_scores[i] = 0.0
            raw_pvals[i] = 1.0
            perm_pvals[i] = 1.0
            continue

        # Exact conditional randomization expectation & variance holding z_i fixed
        # (Anselin 1995; Sokal, Oden, & Thomson 1998)
        exp_c = -(wi_sum * (zi**2)) / ((n - 1.0) * m2)
        exp_is[i] = exp_c

        mean_other = -zi / (n - 1.0)
        var_other = ((s_zz - zi**2) / (n - 1.0)) - (mean_other**2)
        var_lag = max(0.0, (var_other / (n - 2.0)) * ((n - 1.0) * wi_sq - (wi_sum**2)))
        var_c = ((zi / m2) ** 2) * var_lag
        se_c = math.sqrt(max(0.0, var_c))

        if se_c > 1e-15:
            z_i = (float(local_is[i]) - exp_c) / se_c
            z_scores[i] = z_i
            raw_pvals[i] = float(2.0 * stats.norm.sf(abs(z_i)))
        else:
            z_scores[i] = 0.0
            raw_pvals[i] = 1.0

        # Seeded conditional permutation distribution over nonzero neighbors of unit i
        nbr_indices = np.flatnonzero(w_row > 1e-15)
        nbr_weights = w_row[nbr_indices]
        k_nbr = len(nbr_indices)
        pool = np.delete(z, i)
        obs_dev = abs(float(local_is[i]) - exp_c)
        exceed_i = 0
        scale_i = zi / m2
        for _ in range(permutations):
            sampled = rng.choice(pool, size=k_nbr, replace=False)
            i_perm = scale_i * float(np.dot(nbr_weights, sampled))
            if abs(i_perm - exp_c) >= obs_dev - 1e-12:
                exceed_i += 1
        perm_pvals[i] = (exceed_i + 1.0) / (permutations + 1.0)

    fdr_qvals = benjamini_hochberg_fdr(raw_pvals)

    results: list[LisaUnitResult] = []
    for i in range(n):
        wi_sum = float(np.sum(w[i]))
        zi = float(z[i])
        lag_i = float(spatial_lags[i])
        q_val = float(fdr_qvals[i])

        if wi_sum <= 1e-15 or q_val >= fdr_alpha or abs(zi) <= 1e-15 or abs(lag_i) <= 1e-15:
            cluster = LisaClusterKind.NOT_SIGNIFICANT
        elif zi > 0.0 and lag_i > 0.0:
            cluster = LisaClusterKind.HIGH_HIGH
        elif zi < 0.0 and lag_i < 0.0:
            cluster = LisaClusterKind.LOW_LOW
        elif zi > 0.0 and lag_i < 0.0:
            cluster = LisaClusterKind.HIGH_LOW
        else:
            cluster = LisaClusterKind.LOW_HIGH

        results.append(
            LisaUnitResult(
                unit_id=resolved_ids[i],
                value=float(x[i]),
                z_deviation=zi,
                spatial_lag=lag_i,
                local_i=float(local_is[i]),
                expected_i=float(exp_is[i]),
                z_score=float(z_scores[i]),
                p_value_raw=float(raw_pvals[i]),
                p_value_permutation=float(perm_pvals[i]),
                p_value_fdr_bh=q_val,
                cluster=cluster,
            )
        )

    return tuple(results)


def spatial_autocorrelation_diagnostics(
    values: Sequence[float] | NDArray[Any],
    weights: SpatialWeightsResult | Sequence[Sequence[float]] | NDArray[Any],
    *,
    unit_ids: Sequence[str] | None = None,
    unit_of_analysis: str = "county",
    target_inferential_level: TargetInferentialLevel | str = TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
    fdr_alpha: float = 0.05,
    permutations: int = 999,
    random_seed: int = 42,
) -> SpatialAutocorrelationResult:
    """Execute Global Moran's I and BH-FDR-controlled Anselin LISA spatial diagnostics."""
    assert_aggregate_spatial_scope(unit_of_analysis, target_inferential_level)
    gm = global_morans_i(
        values,
        weights,
        permutations=permutations,
        random_seed=random_seed,
    )
    lisa = local_morans_lisa(
        values,
        weights,
        unit_ids=unit_ids,
        unit_of_analysis=unit_of_analysis,
        target_inferential_level=target_inferential_level,
        fdr_alpha=fdr_alpha,
        permutations=permutations,
        random_seed=random_seed,
    )

    counts: dict[str, int] = {k.value: 0 for k in LisaClusterKind}
    for u in lisa:
        counts[u.cluster.value] += 1

    islands = weights.island_units if isinstance(weights, SpatialWeightsResult) else ()
    warnings_list: list[str] = [
        "ECOLOGICAL_RESIDUAL_DIAGNOSTIC_ONLY: Moran's I and LISA clusters diagnose aggregate "
        "spatial dependence or omitted regional covariates; they do not identify individual-level "
        "behavior (Robinson 1950) and must never guide enforcement allocation."
    ]
    if islands:
        warnings_list.append(
            f"SPATIAL_ISLAND_UNITS: {len(islands)} isolated units have zero neighbors and are "
            f"assigned NOT_SIGNIFICANT in LISA ({', '.join(islands[:5])})."
        )

    return SpatialAutocorrelationResult(
        global_moran=gm,
        lisa_units=lisa,
        cluster_counts=counts,
        fdr_alpha=fdr_alpha,
        unit_of_analysis=unit_of_analysis,
        n_units=gm.n_units,
        island_units=islands,
        warnings=tuple(warnings_list),
    )


# ---------------------------------------------------------------------------
# 3. Census Decennial Boundary & Racial-Taxonomy Denominator-Mismatch Guards
# ---------------------------------------------------------------------------


class DenominatorIssueKind(StrEnum):
    """Taxonomy of historical & contemporary Census denominator discontinuities."""

    CT_2022_FIPS_REGIME_MIX = "CT_2022_FIPS_REGIME_MIX"
    HISTORICAL_FIPS_CODE_DISCONTINUITY = "HISTORICAL_FIPS_CODE_DISCONTINUITY"
    UNBRIDGED_POPULATION_DENOMINATOR_JUMP = "UNBRIDGED_POPULATION_DENOMINATOR_JUMP"
    OMB_2000_MULTIRACE_DENOMINATOR_BREAK = "OMB_2000_MULTIRACE_DENOMINATOR_BREAK"
    CENSUS_1930_1940_MEXICAN_TAXONOMY_BREAK = "CENSUS_1930_1940_MEXICAN_TAXONOMY_BREAK"
    RACIAL_TAXONOMY_REGIME_MIX = "RACIAL_TAXONOMY_REGIME_MIX"


class DenominatorMismatchIssue(FrozenSpatialModel):
    """Structured diagnostic for an unbridged geographic or demographic denominator break."""

    code: DenominatorIssueKind
    severity: Literal["CRITICAL_FIPS_CORRUPTION", "UNBRIDGED_DENOMINATOR_BREAK"]
    affected_units: tuple[str, ...]
    affected_years: tuple[int, ...]
    max_relative_jump: float | None = None
    message: str


class DenominatorConsistencyReport(FrozenSpatialModel):
    """Complete result of auditing a statistical panel for denominator regime mismatches."""

    is_consistent: bool
    has_corrupted_fips_mix: bool
    boundary_harmonized: bool
    denominator_harmonized: bool
    checked_row_count: int
    checked_unit_count: int
    observed_year_span: tuple[int, int] | None
    issues: tuple[DenominatorMismatchIssue, ...]
    warnings: tuple[str, ...]


_FIPS_TOKEN_RE = re.compile(
    r"^(?:fips[_-]?|geoid[_-]?|county[_-]?|ct[_-]?|us[_-]?)?(\d{5})$",
    re.IGNORECASE,
)

_SINGLE_RACE_TOKENS = frozenset(
    {
        "single_race",
        "single-race",
        "single race",
        "pre_2000_single_race",
        "pre-2000 single-race",
        "1977_omb_single_race",
        "omb_1977_single",
    }
)
_MULTIRACE_AOIC_TOKENS = frozenset(
    {
        "alone_or_in_combination",
        "alone or in combination",
        "alone-or-in-combination",
        "two_or_more_races",
        "two or more races",
        "multiracial",
        "post_2000_aoic",
        "1997_omb_aoic",
        "omb_1997_multirace",
    }
)

_RACE_DENOM_COL_RE = re.compile(
    r"(?:^|_)(?:black|african_american|asian|aapi|chinese|japanese|indigenous|native|"
    r"indian|mexican|hispanic|latino|white|nonwhite|minority|race|racial)_(?:pop|population|denom|denominator)$",
    re.IGNORECASE,
)


def _extract_five_digit_fips(raw_val: Any, *, is_dedicated_fips_col: bool) -> str | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, int):
        if is_dedicated_fips_col and 1001 <= raw_val <= 78999:
            return f"{raw_val:05d}"
        return None
    if isinstance(raw_val, str):
        m = _FIPS_TOKEN_RE.match(raw_val.strip())
        if m:
            return m.group(1)
    return None


def _extract_row_year(raw_val: Any) -> int | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, int):
        return raw_val if 1750 <= raw_val <= 2100 else None
    if isinstance(raw_val, float) and raw_val.is_integer():
        yr = int(raw_val)
        return yr if 1750 <= yr <= 2100 else None
    if isinstance(raw_val, str):
        m = re.match(r"^(\d{4})\b", raw_val.strip())
        if m:
            yr = int(m.group(1))
            return yr if 1750 <= yr <= 2100 else None
    return None


def _extract_edtf_year_span(edtf_str: str | None) -> tuple[int, int] | None:
    if not edtf_str:
        return None
    years = [int(y) for y in re.findall(r"\b(1[7-9]\d{2}|20\d{2})\b", edtf_str)]
    if years:
        return (min(years), max(years))
    try:
        b = parse_edtf(edtf_str)
        # Approximate proleptic ordinal back to Gregorian year
        y_min = max(1750, int(b.min_start // 365.2425) + 1)
        y_max = min(2100, int(b.max_end // 365.2425) + 1)
        return (y_min, y_max)
    except EDTFParseError:
        return None


def _has_user_documented_break(
    known_breaks: Sequence[Mapping[str, Any]] | None,
    *,
    years: Sequence[int] = (),
    keywords: Sequence[str] = (),
    require_explicit_bridge: bool = False,
) -> bool:
    if not known_breaks:
        return False
    for entry in known_breaks:
        if entry.get("auto_audit_warning") is True:
            continue
        if require_explicit_bridge and not bool(
            entry.get("bridged")
            or entry.get("harmonized")
            or entry.get("crosswalk_applied")
            or "crosswalk" in str(entry.get("description", "")).lower()
            or "harmoniz" in str(entry.get("description", "")).lower()
            or "bridg" in str(entry.get("description", "")).lower()
        ):
            continue
        yr = entry.get("year")
        if isinstance(yr, int) and any(abs(yr - target_y) <= 1 for target_y in years):
            return True
        blob = " ".join(
            str(entry.get(k, "")).lower() for k in ("code", "description", "note", "regime")
        )
        if any(kw.lower() in blob for kw in keywords):
            return True
    return False


def audit_denominator_consistency(
    rows: Sequence[Mapping[str, Any]],
    *,
    denominator_methodology: str = "",
    temporal_coverage_edtf: str | None = None,
    known_measurement_breaks: Sequence[Mapping[str, Any]] | None = None,
    population_cols: Sequence[str] | None = None,
    unit_col: str | None = None,
    time_col: str | None = None,
    boundary_harmonized: bool = False,
    denominator_harmonized: bool = False,
    max_relative_jump_threshold: float = 0.45,
    strict: bool = False,
) -> DenominatorConsistencyReport:
    """Audit longitudinal and spatial panels for unbridged Census boundary/FIPS regime shifts
    and historical racial-category denominator discontinuities.
    """
    if not rows:
        return DenominatorConsistencyReport(
            is_consistent=True,
            has_corrupted_fips_mix=False,
            boundary_harmonized=boundary_harmonized,
            denominator_harmonized=denominator_harmonized,
            checked_row_count=0,
            checked_unit_count=0,
            observed_year_span=None,
            issues=(),
            warnings=(),
        )

    sample_keys: set[str] = set().union(*(r.keys() for r in rows))
    resolved_unit_col = unit_col or next(
        (c for c in ("fips", "county_fips", "geoid", "unit_id", "county_id") if c in sample_keys),
        None,
    )
    resolved_time_col = time_col or next(
        (c for c in ("year", "census_year", "decade", "period") if c in sample_keys),
        None,
    )
    resolved_pop_cols = (
        list(population_cols)
        if population_cols is not None
        else [
            c
            for c in sample_keys
            if c in ("population", "pop_denominator") or bool(_RACE_DENOM_COL_RE.search(c))
        ]
    )

    denom_lower = denominator_methodology.lower()
    effective_boundary_harm = boundary_harmonized or any(
        tok in denom_lower
        for tok in (
            "boundary_harmonized",
            "boundary-harmonized",
            "pycnophylactic",
            "nhgis harmonized",
            "eckert",
            "ferrara",
            "constant-boundary",
            "constant 2010 boundary",
            "constant 2020 boundary",
            "crosswalked",
        )
    )
    effective_denom_harm = denominator_harmonized or any(
        tok in denom_lower
        for tok in (
            "denominator_harmonized",
            "bridged-race",
            "bridged race",
            "nchs bridged",
            "omb-bridged",
            "taxonomy-harmonized",
        )
    )

    # Collect FIPS codes, unit IDs, and observed years
    fips_Cols = [c for c in ("fips", "county_fips", "geoid", "unit_id", "county_id") if c in sample_keys]
    dedicated_fips_cols = {"fips", "county_fips", "geoid"}
    observed_fips: set[str] = set()
    fips_years: dict[str, set[int]] = {}
    all_units: set[str] = set()
    observed_years: list[int] = []

    for r in rows:
        yr = _extract_row_year(r.get(resolved_time_col)) if resolved_time_col else None
        if yr is not None:
            observed_years.append(yr)
        if resolved_unit_col and r.get(resolved_unit_col) is not None:
            all_units.add(str(r[resolved_unit_col]))
        for fcol in fips_Cols:
            code = _extract_five_digit_fips(
                r.get(fcol), is_dedicated_fips_col=(fcol in dedicated_fips_cols)
            )
            if code is not None:
                observed_fips.add(code)
                if yr is not None:
                    fips_years.setdefault(code, set()).add(yr)

    year_span: tuple[int, int] | None = (
        (min(observed_years), max(observed_years))
        if observed_years
        else _extract_edtf_year_span(temporal_coverage_edtf)
    )

    issues: list[DenominatorMismatchIssue] = []

    # 1. Connecticut 2022 County (09001..09015) vs Planning Region (09110..09190) FIPS Regime Check
    ct_legacy_hit = sorted(observed_fips & CT_LEGACY_COUNTY_FIPS)
    ct_modern_hit = sorted(observed_fips & CT_POST2022_PLANNING_REGION_FIPS)
    ct_bridged = effective_boundary_harm or _has_user_documented_break(
        known_measurement_breaks,
        years=(2022,),
        keywords=("connecticut", "planning_region", "09110", "ct_2022"),
        require_explicit_bridge=True,
    )
    if ct_legacy_hit and ct_modern_hit and not ct_bridged:
        ct_yrs = sorted(
            set().union(*(fips_years.get(c, set()) for c in (*ct_legacy_hit, *ct_modern_hit)))
        )
        issues.append(
            DenominatorMismatchIssue(
                code=DenominatorIssueKind.CT_2022_FIPS_REGIME_MIX,
                severity="CRITICAL_FIPS_CORRUPTION",
                affected_units=tuple([*ct_legacy_hit, *ct_modern_hit]),
                affected_years=tuple(ct_yrs) if ct_yrs else (2022,),
                message=(
                    f"Unbridged Connecticut 2022 FIPS regime mix: panel combines pre-2022 legacy "
                    f"counties {ct_legacy_hit} with post-2022 planning regions {ct_modern_hit} "
                    f"without an area/population crosswalk or boundary_harmonized=True."
                ),
            )
        )

    # 2. Mutually exclusive county FIPS rename/merger discontinuities & mid-panel county creations
    for old_fips, new_fips, change_yr, desc in _EXCLUSIVE_FIPS_RENAME_PAIRS:
        if old_fips in observed_fips and new_fips in observed_fips and not effective_boundary_harm:
            pair_bridged = _has_user_documented_break(
                known_measurement_breaks,
                years=(change_yr,),
                keywords=(old_fips, new_fips),
                require_explicit_bridge=True,
            )
            if not pair_bridged:
                issues.append(
                    DenominatorMismatchIssue(
                        code=DenominatorIssueKind.HISTORICAL_FIPS_CODE_DISCONTINUITY,
                        severity="CRITICAL_FIPS_CORRUPTION",
                        affected_units=(old_fips, new_fips),
                        affected_years=(change_yr,),
                        message=(
                            f"Unbridged county FIPS discontinuity: panel mixes {desc} as separate "
                            f"unlinked longitudinal units without harmonization."
                        ),
                    )
                )

    if (
        "08014" in observed_fips
        and year_span is not None
        and year_span[0] < 2001 <= year_span[1]
        and not effective_boundary_harm
        and not _has_user_documented_break(
            known_measurement_breaks, years=(2001,), keywords=("08014", "broomfield")
        )
    ):
        issues.append(
            DenominatorMismatchIssue(
                code=DenominatorIssueKind.HISTORICAL_FIPS_CODE_DISCONTINUITY,
                severity="UNBRIDGED_DENOMINATOR_BREAK",
                affected_units=("08014",),
                affected_years=(2001,),
                message=(
                    "Broomfield County, CO (08014) created in 2001 from parts of Adams, Boulder, "
                    "Jefferson, and Weld counties; pre/post-2001 panel requires boundary harmonization."
                ),
            )
        )

    # 3. Within-unit longitudinal population denominator jumps > threshold (e.g., >45% across decennial years)
    if (
        not effective_boundary_harm
        and resolved_unit_col is not None
        and resolved_time_col is not None
        and resolved_pop_cols
    ):
        stratum_cols = [
            c
            for c in ("race_category", "race", "group", "stratum", "demographic_group", "sex")
            if c in sample_keys and c != resolved_unit_col
        ]
        jump_units: list[str] = []
        jump_years: set[int] = set()
        max_jump_seen = 0.0

        for pcol in resolved_pop_cols:
            series_by_key: dict[tuple[str, ...], dict[int, list[float]]] = {}
            for r in rows:
                uid_val = r.get(resolved_unit_col)
                yr_val = _extract_row_year(r.get(resolved_time_col))
                pval = r.get(pcol)
                if uid_val is None or yr_val is None or pval is None or isinstance(pval, bool):
                    continue
                pfloat = float(pval)
                if not math.isfinite(pfloat) or pfloat <= 0.0:
                    continue
                key = (str(uid_val), *(str(r.get(sc, "")) for sc in stratum_cols))
                series_by_key.setdefault(key, {}).setdefault(yr_val, []).append(pfloat)

            for key, yr_map in series_by_key.items():
                # Only evaluate clean longitudinal unit series (single observation per unit-stratum-year)
                if len(yr_map) < 2 or any(len(vals) > 1 for vals in yr_map.values()):
                    continue
                sorted_pts = sorted((y, vals[0]) for y, vals in yr_map.items())
                for idx in range(1, len(sorted_pts)):
                    y_prev, p_prev = sorted_pts[idx - 1]
                    y_curr, p_curr = sorted_pts[idx]
                    gap = y_curr - y_prev
                    if gap <= 0 or gap > 20:
                        continue
                    rel_jump = abs(p_curr - p_prev) / p_prev
                    if rel_jump > max_relative_jump_threshold and not _has_user_documented_break(
                        known_measurement_breaks,
                        years=(y_prev, y_curr),
                        keywords=(key[0], "boundary", "annexation", "split", "redistricting"),
                    ):
                        if key[0] not in jump_units:
                            jump_units.append(key[0])
                        jump_years.update((y_prev, y_curr))
                        max_jump_seen = max(max_jump_seen, rel_jump)

        if jump_units:
            issues.append(
                DenominatorMismatchIssue(
                    code=DenominatorIssueKind.UNBRIDGED_POPULATION_DENOMINATOR_JUMP,
                    severity="UNBRIDGED_DENOMINATOR_BREAK",
                    affected_units=tuple(jump_units[:25]),
                    affected_years=tuple(sorted(jump_years)),
                    max_relative_jump=max_jump_seen,
                    message=(
                        f"Detected sudden population denominator jump of {max_jump_seen:.1%} "
                        f"(>{max_relative_jump_threshold:.0%} threshold) across longitudinal census "
                        f"periods {sorted(jump_years)} in {len(jump_units)} unit(s) "
                        f"({', '.join(jump_units[:5])}) without pycnophylactic/crosswalk boundary "
                        f"harmonization (`boundary_harmonized=True`)."
                    ),
                )
            )

    # 4. Historical racial-category denominator discontinuities (2000 OMB Multi-Race & 1930/1940 Mexican)
    if not effective_denom_harm:
        race_basis_cols = [
            c
            for c in (
                "race_basis",
                "race_concept",
                "denominator_taxonomy",
                "race_taxonomy",
                "racial_denominator_type",
                "race_definition",
            )
            if c in sample_keys
        ]
        saw_single_race = False
        saw_aoic_multirace = False
        for r in rows:
            for rb_col in race_basis_cols:
                raw_rb = str(r.get(rb_col) or "").strip().lower()
                if not raw_rb:
                    continue
                if raw_rb in _SINGLE_RACE_TOKENS or "single-race" in raw_rb or "single race" in raw_rb:
                    saw_single_race = True
                if (
                    raw_rb in _MULTIRACE_AOIC_TOKENS
                    or "alone or in combination" in raw_rb
                    or "alone_or_in_combination" in raw_rb
                    or "two or more" in raw_rb
                ):
                    saw_aoic_multirace = True

        spans_2000 = year_span is not None and year_span[0] < 2000 <= year_span[1]
        has_racial_denom_signal = (
            any(bool(_RACE_DENOM_COL_RE.search(c)) for c in sample_keys)
            or "race_category" in sample_keys
            or any(
                kw in denom_lower
                for kw in (
                    "single-race",
                    "single race",
                    "alone or in combination",
                    "racial subgroup",
                    "race-specific",
                    "black population",
                    "asian population",
                    "indigenous population",
                )
            )
        )
        omb_2000_bridged = _has_user_documented_break(
            known_measurement_breaks,
            years=(2000,),
            keywords=("2000", "1997", "omb", "multirace", "multi-race", "alone_or_in_combination"),
        )
        if (
            (saw_single_race and saw_aoic_multirace)
            or (spans_2000 and has_racial_denom_signal)
        ) and not omb_2000_bridged:
            issues.append(
                DenominatorMismatchIssue(
                    code=DenominatorIssueKind.OMB_2000_MULTIRACE_DENOMINATOR_BREAK,
                    severity="UNBRIDGED_DENOMINATOR_BREAK",
                    affected_units=tuple(sorted(all_units)[:10]),
                    affected_years=(2000,),
                    message=(
                        "Unbridged 2000 Census OMB racial-taxonomy discontinuity: pooling pre-2000 "
                        "single-race denominators with post-2000 'race alone or in combination' "
                        "multi-race denominators distorts subgroup per-capita rates unless bridged "
                        "(`denominator_harmonized=True` or NCHS/OMB bridged-race series)."
                    ),
                )
            )

        # 1930 vs 1940 Census "Mexican" racial schedule reclassification discontinuity
        spans_1930_1940 = year_span is not None and year_span[0] <= 1930 and year_span[1] >= 1940
        mentions_mexican_schedule = (
            "mexican" in denom_lower
            or any("mexican" in c.lower() for c in sample_keys)
            or any(
                "mexican" in str(r.get(c, "")).lower()
                for r in rows
                for c in ("race_category", "race", "group", "demographic_group")
                if c in sample_keys
            )
        )
        mex_1940_bridged = _has_user_documented_break(
            known_measurement_breaks,
            years=(1930, 1940),
            keywords=("1930", "1940", "mexican"),
        )
        if spans_1930_1940 and mentions_mexican_schedule and not mex_1940_bridged:
            issues.append(
                DenominatorMismatchIssue(
                    code=DenominatorIssueKind.CENSUS_1930_1940_MEXICAN_TAXONOMY_BREAK,
                    severity="UNBRIDGED_DENOMINATOR_BREAK",
                    affected_units=tuple(sorted(all_units)[:10]),
                    affected_years=(1930, 1940),
                    message=(
                        "Unbridged 1930-to-1940 Census 'Mexican' enumeration discontinuity: the "
                        "1930 Decennial Census enumerated 'Mexican' as a separate non-White race "
                        "category, whereas the 1940 Census reclassified Mexican-origin residents "
                        "into 'White', invalidating unbridged 1930-1940 subgroup rate comparisons."
                    ),
                )
            )

        # Explicit row-level taxonomy_vintage / denominator_regime shifts
        regime_cols = [
            c for c in ("denominator_regime", "taxonomy_vintage", "enumeration_regime") if c in sample_keys
        ]
        for rcol in regime_cols:
            regimes = sorted({str(r.get(rcol)).strip() for r in rows if r.get(rcol) is not None and str(r.get(rcol)).strip()})
            if len(regimes) >= 2 and not _has_user_documented_break(
                known_measurement_breaks, keywords=tuple(regimes)
            ):
                issues.append(
                    DenominatorMismatchIssue(
                        code=DenominatorIssueKind.RACIAL_TAXONOMY_REGIME_MIX,
                        severity="UNBRIDGED_DENOMINATOR_BREAK",
                        affected_units=tuple(sorted(all_units)[:10]),
                        affected_years=year_span if year_span is not None else (),
                        message=(
                            f"Panel mixes multiple unharmonized denominator regimes in {rcol!r}: "
                            f"{regimes} without `denominator_harmonized=True`."
                        ),
                    )
                )

    has_fips_corruption = any(iss.severity == "CRITICAL_FIPS_CORRUPTION" for iss in issues)
    warnings_tuple = tuple(f"DENOMINATOR_AUDIT [{iss.code.value}]: {iss.message}" for iss in issues)

    report = DenominatorConsistencyReport(
        is_consistent=(len(issues) == 0),
        has_corrupted_fips_mix=has_fips_corruption,
        boundary_harmonized=effective_boundary_harm,
        denominator_harmonized=effective_denom_harm,
        checked_row_count=len(rows),
        checked_unit_count=len(all_units) if all_units else len(observed_fips),
        observed_year_span=year_span,
        issues=tuple(issues),
        warnings=warnings_tuple,
    )

    if strict and not report.is_consistent:
        raise DenominatorMismatchError("; ".join(warnings_tuple))

    return report
