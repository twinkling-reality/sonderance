"""Historical County, Planning-Region, and Indigenous Treaty Spatial Crosswalk Engine.

Implements strict Pydantic v2 validation, anti-stigma sub-municipal geography blocks,
partition-of-unity & treaty-overlap invariants, content-addressed StatisticalDataset
harmonization with mass-conservation verification, Universal Lineage DAG dependency
wiring, and row-level slice projection for UnderstandingPlan DataBindingRef resolution.
"""

from __future__ import annotations

import math
import re
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.dynamics.specs import (
    MissingnessRegime,
    ProhibitedEstimandError,
    SourceModality,
    register_statistical_dataset,
)
from sonderance.ingestion.security import assert_domain_permitted
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    canonical_sha256,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import (
    SpatialCrosswalk,
    SpatialCrosswalkWeight,
    StatisticalDataset,
)

PARTITION_OF_UNITY_TOLERANCE: float = 1e-5

WeightingMethod = Literal[
    "POPULATION_WEIGHTED",
    "AREAL_INTERPOLATION",
    "TREATY_OVERLAP_FRACTION",
    "RACIAL_TAXONOMY_BRIDGE",
]

_PARTITION_OF_UNITY_METHODS: frozenset[str] = frozenset(
    {
        "POPULATION_WEIGHTED",
        "AREAL_INTERPOLATION",
        "RACIAL_TAXONOMY_BRIDGE",
    }
)

# Sub-municipal spatial tokens strictly blocked to prevent neighborhood stigmatization,
# parcel-level profiling, or tactical enforcement targeting (Lum & Isaac 2016).
_PROHIBITED_SUBMUNICIPAL_TOKENS: frozenset[str] = frozenset(
    {
        "block",
        "blocks",
        "parcel",
        "parcels",
        "address",
        "addresses",
        "tract",
        "tracts",
        "neighborhood",
        "neighborhoods",
        "neighbourhood",
        "neighbourhoods",
        "street",
        "streets",
        "rooftop",
        "rooftops",
    }
)

_TOKEN_SPLIT_RE = re.compile(r"[a-z]+")


class SpatialCrosswalkValidationError(ValueError):
    """Raised when a spatial crosswalk violates partition-of-unity, GeoJSON geometry,
    EDTF validity, immutability, or mass-conservation invariants.
    """


def unwrap_crosswalk_domain_error(exc: ValidationError) -> None:
    """Re-raise underlying domain exceptions (`ProhibitedEstimandError` or
    `SpatialCrosswalkValidationError`) when wrapped by Pydantic v2 validation.
    """
    for err in exc.errors():
        ctx = err.get("ctx")
        if isinstance(ctx, dict):
            orig = ctx.get("error")
            if isinstance(
                orig,
                (ProhibitedEstimandError, SpatialCrosswalkValidationError),
            ):
                raise orig from exc


class FrozenCrosswalkModel(BaseModel):
    """Immutable declarative Pydantic v2 base model preserving domain exception types."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    def __init__(self, **data: Any) -> None:
        try:
            super().__init__(**data)
        except ValidationError as exc:
            unwrap_crosswalk_domain_error(exc)
            raise

    @classmethod
    def model_validate(
        cls,
        obj: Any,
        *,
        strict: bool | None = None,
        extra: Literal["allow", "ignore", "forbid"] | None = None,
        from_attributes: bool | None = None,
        context: Any | None = None,
        by_alias: bool | None = None,
        by_name: bool | None = None,
    ) -> Self:
        try:
            return super().model_validate(
                obj,
                strict=strict,
                extra=extra,
                from_attributes=from_attributes,
                context=context,
                by_alias=by_alias,
                by_name=by_name,
            )
        except ValidationError as exc:
            unwrap_crosswalk_domain_error(exc)
            raise


def assert_non_submunicipal_geography_regime(regime: str, *, field_label: str) -> None:
    """Reject sub-municipal geographic regimes (`block`, `parcel`, `address`, `tract`,
    `neighborhood`, `street`, `rooftop`) with `ProhibitedEstimandError`.
    """
    tokens = set(_TOKEN_SPLIT_RE.findall(regime.lower()))
    offending = sorted(tokens & _PROHIBITED_SUBMUNICIPAL_TOKENS)
    if offending:
        raise ProhibitedEstimandError(
            f"PROHIBITED_ESTIMAND [SUB_MUNICIPAL_GEOGRAPHY_REGIME]: {field_label} "
            f"{regime!r} contains prohibited sub-municipal token(s) {offending}. "
            f"Sonderance restricts spatial crosswalks to municipal, county, planning-region, "
            f"state, or Indigenous treaty jurisdictions to prevent neighborhood stigmatization."
        )


def _validate_linear_ring(ring: Any, *, feature_code: str, ring_index: int) -> list[list[float]]:
    """Validate GeoJSON linear ring closure (`ring[0] == ring[-1]`, `len >= 4`) and lon/lat bounds."""
    if not isinstance(ring, Sequence) or isinstance(ring, (str, bytes)):
        raise SpatialCrosswalkValidationError(
            f"GeoJSON feature {feature_code!r} ring {ring_index} must be a coordinate sequence."
        )
    if len(ring) < 4:
        raise SpatialCrosswalkValidationError(
            f"GeoJSON feature {feature_code!r} ring {ring_index} must have at least 4 positions "
            f"(3 distinct vertices + closing vertex), got {len(ring)}."
        )

    normalized_ring: list[list[float]] = []
    distinct_vertices: set[tuple[float, float]] = set()
    for pos_idx, pos in enumerate(ring):
        if (
            not isinstance(pos, Sequence)
            or isinstance(pos, (str, bytes))
            or len(pos) != 2
        ):
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {feature_code!r} ring {ring_index} position {pos_idx} "
                f"must be a 2-element [lon, lat] pair."
            )
        raw_lon, raw_lat = pos[0], pos[1]
        if isinstance(raw_lon, bool) or isinstance(raw_lat, bool):
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {feature_code!r} coordinates cannot be boolean."
            )
        try:
            lon = float(raw_lon)
            lat = float(raw_lat)
        except (TypeError, ValueError) as exc:
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {feature_code!r} has non-numeric coordinates: {pos!r}"
            ) from exc

        if not (math.isfinite(lon) and math.isfinite(lat)):
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {feature_code!r} coordinates must be finite, got {pos!r}."
            )
        if not (-180.0 <= lon <= 180.0):
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {feature_code!r} longitude {lon} outside valid [-180, 180] bounds."
            )
        if not (-90.0 <= lat <= 90.0):
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {feature_code!r} latitude {lat} outside valid [-90, 90] bounds."
            )
        normalized_ring.append([lon, lat])
        distinct_vertices.add((lon, lat))

    if normalized_ring[0] != normalized_ring[-1]:
        raise SpatialCrosswalkValidationError(
            f"GeoJSON feature {feature_code!r} ring {ring_index} is not closed: "
            f"first vertex {normalized_ring[0]} != last vertex {normalized_ring[-1]}."
        )
    if len(distinct_vertices) < 3:
        raise SpatialCrosswalkValidationError(
            f"GeoJSON feature {feature_code!r} ring {ring_index} is degenerate (< 3 distinct vertices)."
        )
    return normalized_ring


class CrosswalkWeightSpec(FrozenCrosswalkModel):
    """Single source-to-target allocation weight inside a declarative spatial crosswalk."""

    source_unit_code: str
    source_unit_label: str
    target_unit_code: str
    target_unit_label: str
    allocation_weight: float
    overlap_area_sq_km: float | None = None

    @model_validator(mode="after")
    def validate_weight_fields(self) -> Self:
        for attr in (
            "source_unit_code",
            "source_unit_label",
            "target_unit_code",
            "target_unit_label",
        ):
            val = getattr(self, attr).strip()
            if not val:
                raise SpatialCrosswalkValidationError(f"CrosswalkWeightSpec.{attr} cannot be empty.")

        if isinstance(self.allocation_weight, bool) or not math.isfinite(self.allocation_weight):
            raise SpatialCrosswalkValidationError("allocation_weight must be a finite float.")
        if not (0.0 < self.allocation_weight <= 1.0):
            raise SpatialCrosswalkValidationError(
                f"allocation_weight must satisfy 0.0 < weight <= 1.0, got {self.allocation_weight} "
                f"for {self.source_unit_code!r} -> {self.target_unit_code!r}."
            )

        if self.overlap_area_sq_km is not None:
            if isinstance(self.overlap_area_sq_km, bool) or not math.isfinite(
                self.overlap_area_sq_km
            ):
                raise SpatialCrosswalkValidationError("overlap_area_sq_km must be finite.")
            if self.overlap_area_sq_km < 0.0:
                raise SpatialCrosswalkValidationError(
                    f"overlap_area_sq_km must be >= 0.0, got {self.overlap_area_sq_km}."
                )
        return self


class GeoJsonPolygonGeometrySpec(FrozenCrosswalkModel):
    """Validated GeoJSON `Polygon` or `MultiPolygon` geometry."""

    type: Literal["Polygon", "MultiPolygon"]
    coordinates: Any


class GeoJsonFeatureSpec(FrozenCrosswalkModel):
    """Validated GeoJSON `Feature` carrying closed `Polygon` or `MultiPolygon` rings."""

    type: Literal["Feature"] = "Feature"
    properties: dict[str, Any] = Field(default_factory=dict)
    geometry: GeoJsonPolygonGeometrySpec

    @model_validator(mode="after")
    def validate_geojson_feature(self) -> Self:
        unit_code = str(self.properties.get("unit_code") or "").strip()
        if not unit_code:
            raise SpatialCrosswalkValidationError(
                "GeoJSON Feature properties must include a non-empty 'unit_code'."
            )
        regime_prop = str(self.properties.get("regime") or "").strip()
        if regime_prop:
            assert_non_submunicipal_geography_regime(
                regime_prop,
                field_label="GeoJsonFeatureSpec.properties.regime",
            )

        coords = self.geometry.coordinates
        if (
            not isinstance(coords, Sequence)
            or isinstance(coords, (str, bytes))
            or len(coords) == 0
        ):
            raise SpatialCrosswalkValidationError(
                f"GeoJSON feature {unit_code!r} geometry coordinates cannot be empty."
            )

        if self.geometry.type == "Polygon":
            for ring_idx, ring in enumerate(coords):
                _validate_linear_ring(ring, feature_code=unit_code, ring_index=ring_idx)
        else:
            for poly_idx, poly in enumerate(coords):
                if (
                    not isinstance(poly, Sequence)
                    or isinstance(poly, (str, bytes))
                    or len(poly) == 0
                ):
                    raise SpatialCrosswalkValidationError(
                        f"GeoJSON MultiPolygon feature {unit_code!r} polygon {poly_idx} cannot be empty."
                    )
                for ring_idx, ring in enumerate(poly):
                    _validate_linear_ring(
                        ring,
                        feature_code=f"{unit_code}[poly={poly_idx}]",
                        ring_index=ring_idx,
                    )
        return self

    def to_geojson_dict(self) -> dict[str, Any]:
        """Serialize into a canonical RFC 7946 GeoJSON Feature dictionary."""
        coords = self.geometry.coordinates
        unit_code = str(self.properties["unit_code"]).strip()
        if self.geometry.type == "Polygon":
            norm_coords: Any = [
                _validate_linear_ring(r, feature_code=unit_code, ring_index=i)
                for i, r in enumerate(coords)
            ]
        else:
            norm_coords = [
                [
                    _validate_linear_ring(r, feature_code=unit_code, ring_index=ri)
                    for ri, r in enumerate(poly)
                ]
                for poly in coords
            ]
        return {
            "type": "Feature",
            "properties": dict(self.properties),
            "geometry": {
                "type": self.geometry.type,
                "coordinates": norm_coords,
            },
        }


class SpatialCrosswalkSpec(FrozenCrosswalkModel):
    """Declarative specification for a historical boundary, planning-region, or treaty crosswalk."""

    slug: str
    version: str
    title: str
    source_geography_regime: str
    target_geography_regime: str
    valid_edtf: str
    weighting_method: WeightingMethod
    methodology_note: str
    source_uri: str
    license_uri: str
    weights: tuple[CrosswalkWeightSpec, ...]
    geojson_features: tuple[GeoJsonFeatureSpec, ...] = ()
    is_synthetic: bool = False

    @model_validator(mode="after")
    def validate_crosswalk_invariants(self) -> Self:
        for attr in (
            "slug",
            "version",
            "title",
            "source_geography_regime",
            "target_geography_regime",
            "methodology_note",
            "source_uri",
            "license_uri",
        ):
            if not getattr(self, attr).strip():
                raise SpatialCrosswalkValidationError(
                    f"SpatialCrosswalkSpec.{attr} must be non-empty."
                )

        # 1. Anti-Stigma Sub-Municipal Geography Guard
        assert_non_submunicipal_geography_regime(
            self.source_geography_regime,
            field_label="source_geography_regime",
        )
        assert_non_submunicipal_geography_regime(
            self.target_geography_regime,
            field_label="target_geography_regime",
        )

        # 2. EDTF Temporal Bounds Validation
        try:
            parse_edtf(self.valid_edtf)
        except EDTFParseError as exc:
            raise SpatialCrosswalkValidationError(
                f"Invalid valid_edtf {self.valid_edtf!r} on crosswalk {self.slug!r}: {exc}"
            ) from exc

        # 3. Non-empty & unique (source_unit_code, target_unit_code) weights
        if not self.weights:
            raise SpatialCrosswalkValidationError(
                f"SpatialCrosswalkSpec {self.slug!r} must contain at least one CrosswalkWeightSpec."
            )

        seen_pairs: set[tuple[str, str]] = set()
        sums_by_source: dict[str, float] = defaultdict(float)
        for w in self.weights:
            pair = (w.source_unit_code.strip(), w.target_unit_code.strip())
            if pair in seen_pairs:
                raise SpatialCrosswalkValidationError(
                    f"Duplicate crosswalk weight pair {pair!r} in crosswalk {self.slug!r}."
                )
            seen_pairs.add(pair)
            sums_by_source[pair[0]] += float(w.allocation_weight)

        # 4. Partition-of-Unity vs. Treaty-Overlap-Fraction Validator
        if self.weighting_method in _PARTITION_OF_UNITY_METHODS:
            for src_code, total_w in sorted(sums_by_source.items()):
                if abs(total_w - 1.0) > PARTITION_OF_UNITY_TOLERANCE:
                    raise SpatialCrosswalkValidationError(
                        f"Partition-of-unity violation in crosswalk {self.slug!r} "
                        f"(method={self.weighting_method}): weights for source_unit_code="
                        f"{src_code!r} sum to {total_w:.8f}, expected 1.0 +/- {PARTITION_OF_UNITY_TOLERANCE}."
                    )
        elif self.weighting_method == "TREATY_OVERLAP_FRACTION":
            for src_code, total_w in sorted(sums_by_source.items()):
                if not (0.0 < total_w <= 1.0 + PARTITION_OF_UNITY_TOLERANCE):
                    raise SpatialCrosswalkValidationError(
                        f"Treaty-overlap weight sum violation in crosswalk {self.slug!r}: "
                        f"weights for source_unit_code={src_code!r} sum to {total_w:.8f}, "
                        f"expected in (0.0, 1.0]."
                    )

        return self

    def canonical_payload(self) -> dict[str, Any]:
        """Build deterministic canonical dictionary for RFC 8785 SHA-256 hashing."""
        sorted_weights = sorted(
            (
                {
                    "source_unit_code": w.source_unit_code.strip(),
                    "source_unit_label": w.source_unit_label.strip(),
                    "target_unit_code": w.target_unit_code.strip(),
                    "target_unit_label": w.target_unit_label.strip(),
                    "allocation_weight": round(float(w.allocation_weight), 10),
                    "overlap_area_sq_km": (
                        round(float(w.overlap_area_sq_km), 6)
                        if w.overlap_area_sq_km is not None
                        else None
                    ),
                }
                for w in self.weights
            ),
            key=lambda item: (str(item["source_unit_code"]), str(item["target_unit_code"])),
        )
        sorted_features = sorted(
            (f.to_geojson_dict() for f in self.geojson_features),
            key=lambda feat: str(feat["properties"].get("unit_code", "")),
        )
        return {
            "slug": self.slug.strip(),
            "version": self.version.strip(),
            "title": self.title.strip(),
            "source_geography_regime": self.source_geography_regime.strip(),
            "target_geography_regime": self.target_geography_regime.strip(),
            "valid_edtf": self.valid_edtf.strip(),
            "weighting_method": self.weighting_method,
            "methodology_note": self.methodology_note.strip(),
            "source_uri": self.source_uri.strip(),
            "license_uri": self.license_uri.strip(),
            "is_synthetic": self.is_synthetic,
            "weights": sorted_weights,
            "geojson_features": sorted_features,
        }


@dataclass(frozen=True, slots=True)
class CrosswalkHarmonizationResult:
    """Result of content-addressed StatisticalDataset harmonization via a SpatialCrosswalk."""

    dataset: StatisticalDataset
    upstream_dataset_id: uuid.UUID
    crosswalk_id: uuid.UUID
    crosswalk_ark_id: str
    source_units_matched: int
    target_row_count: int
    upstream_extensive_totals: dict[str, float]
    harmonized_extensive_totals: dict[str, float]
    mass_conservation_deltas: dict[str, float]


def register_spatial_crosswalk(
    session: Session,
    spec: SpatialCrosswalkSpec,
    *,
    allow_synthetic: bool | None = None,
) -> SpatialCrosswalk:
    """Persist a validated `SpatialCrosswalk` and its `SpatialCrosswalkWeight` rows idempotently,
    and register its `"CROSSWALK"` node in the Universal Lineage DAG.
    """
    settings = get_settings()
    effective_allow_syn = (
        settings.allow_synthetic_records if allow_synthetic is None else allow_synthetic
    )

    clean_slug = spec.slug.strip()
    clean_version = spec.version.strip()
    target_id = (
        synthetic_uuid(f"xwalk:{clean_slug}:{clean_version}")
        if spec.is_synthetic
        else new_uuid7()
    )

    assert_synthetic_allowed(
        is_synthetic=spec.is_synthetic,
        uri=spec.source_uri.strip(),
        record_id=target_id,
        allow_synthetic=effective_allow_syn,
    )
    if not spec.is_synthetic:
        assert_domain_permitted(spec.source_uri.strip())

    payload = spec.canonical_payload()
    spec_sha256 = canonical_sha256(payload)

    existing = session.scalar(
        select(SpatialCrosswalk).where(
            SpatialCrosswalk.slug == clean_slug,
            SpatialCrosswalk.version == clean_version,
        )
    )
    if existing is not None:
        if existing.canonical_sha256 != spec_sha256:
            raise SpatialCrosswalkValidationError(
                f"Immutable SpatialCrosswalk ({clean_slug!r}, {clean_version!r}) already exists "
                f"with canonical_sha256={existing.canonical_sha256}, cannot overwrite with "
                f"mutated digest {spec_sha256}."
            )
        register_lineage_node(
            session,
            node_kind="CROSSWALK",
            object_id=existing.id,
            ark_id=existing.ark_id,
            content_sha256=existing.canonical_sha256,
        )
        return existing

    ark_id = mint_ark(
        ArkObjectKind.DATASET,
        f"xwalk-{clean_slug}-{clean_version}",
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    crosswalk = SpatialCrosswalk(
        id=target_id,
        ark_id=ark_id,
        slug=clean_slug,
        version=clean_version,
        title=spec.title.strip(),
        source_geography_regime=spec.source_geography_regime.strip(),
        target_geography_regime=spec.target_geography_regime.strip(),
        valid_edtf=spec.valid_edtf.strip(),
        weighting_method=spec.weighting_method,
        methodology_note=spec.methodology_note.strip(),
        source_uri=spec.source_uri.strip(),
        license_uri=spec.license_uri.strip(),
        geojson_features_json=payload["geojson_features"],
        canonical_sha256=spec_sha256,
        is_synthetic=spec.is_synthetic,
    )
    session.add(crosswalk)
    session.flush()

    sorted_weight_specs = sorted(
        spec.weights,
        key=lambda w: (w.source_unit_code.strip(), w.target_unit_code.strip()),
    )
    for w in sorted_weight_specs:
        session.add(
            SpatialCrosswalkWeight(
                crosswalk_id=crosswalk.id,
                source_unit_code=w.source_unit_code.strip(),
                source_unit_label=w.source_unit_label.strip(),
                target_unit_code=w.target_unit_code.strip(),
                target_unit_label=w.target_unit_label.strip(),
                allocation_weight=float(w.allocation_weight),
                overlap_area_sq_km=(
                    float(w.overlap_area_sq_km) if w.overlap_area_sq_km is not None else None
                ),
            )
        )
    session.flush()

    register_lineage_node(
        session,
        node_kind="CROSSWALK",
        object_id=crosswalk.id,
        ark_id=crosswalk.ark_id,
        content_sha256=crosswalk.canonical_sha256,
    )
    return crosswalk


def _coerce_finite_float(value: Any, *, col_name: str, row_index: int) -> float:
    if value is None or isinstance(value, bool):
        raise SpatialCrosswalkValidationError(
            f"Row {row_index} column {col_name!r} has missing or boolean numeric value {value!r}."
        )
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise SpatialCrosswalkValidationError(
            f"Row {row_index} column {col_name!r} has non-numeric value {value!r}."
        ) from exc
    if not math.isfinite(num):
        raise SpatialCrosswalkValidationError(
            f"Row {row_index} column {col_name!r} must be finite, got {num!r}."
        )
    return num


def harmonize_dataset_via_crosswalk(
    session: Session,
    cas: ContentAddressedStore,
    *,
    dataset_id: uuid.UUID,
    crosswalk_id: uuid.UUID,
    unit_col: str,
    time_col: str | None = None,
    extensive_count_cols: Sequence[str] = (),
    intensive_rate_cols: Sequence[str] = (),
    population_col: str | None = None,
    output_slug: str | None = None,
    output_version: str = "harmonized.1",
) -> CrosswalkHarmonizationResult:
    """Harmonize an upstream CAS Parquet `StatisticalDataset` across a `SpatialCrosswalk`.

    - Allocates extensive count columns via $Y_t = \\sum_s w_{s \\to t} Y_s$ (including
      `population_col` when specified),
    - Computes population-weighted intensive rates via
      $R_t = \\frac{\\sum_s (w_{s \\to t} P_s) R_s}{\\sum_s w_{s \\to t} P_s}$,
    - Preserves `time_col` strata when provided,
    - Verifies mass conservation across extensive columns,
    - Registers a new content-addressed Zstd Parquet `StatisticalDataset`, and
    - Links BOTH upstream `DATASET` and `CROSSWALK` `LineageNode`s to the harmonized
      `DATASET` node (`derivation_role="SPATIAL_CROSSWALK_HARMONIZATION"`).
    """
    upstream_ds = session.get(StatisticalDataset, dataset_id)
    if upstream_ds is None:
        raise SpatialCrosswalkValidationError(f"Upstream StatisticalDataset {dataset_id} not found.")

    crosswalk = session.get(SpatialCrosswalk, crosswalk_id)
    if crosswalk is None:
        raise SpatialCrosswalkValidationError(f"SpatialCrosswalk {crosswalk_id} not found.")

    weight_rows = session.scalars(
        select(SpatialCrosswalkWeight)
        .where(SpatialCrosswalkWeight.crosswalk_id == crosswalk.id)
        .order_by(
            SpatialCrosswalkWeight.source_unit_code.asc(),
            SpatialCrosswalkWeight.target_unit_code.asc(),
        )
    ).all()
    if not weight_rows:
        raise SpatialCrosswalkValidationError(
            f"SpatialCrosswalk {crosswalk.slug!r} has zero persisted weight rows."
        )

    weights_by_source: dict[str, list[SpatialCrosswalkWeight]] = defaultdict(list)
    source_weight_sums: dict[str, float] = defaultdict(float)
    for w in weight_rows:
        weights_by_source[w.source_unit_code].append(w)
        source_weight_sums[w.source_unit_code] += float(w.allocation_weight)

    table = cas.read_parquet_table(upstream_ds.parquet_sha256)
    upstream_rows: list[dict[str, Any]] = table.to_pylist()
    if not upstream_rows:
        raise SpatialCrosswalkValidationError(
            f"Upstream StatisticalDataset {upstream_ds.slug!r} has zero rows."
        )

    sample_keys = set().union(*(r.keys() for r in upstream_rows))
    if unit_col not in sample_keys:
        raise SpatialCrosswalkValidationError(
            f"unit_col {unit_col!r} not found in upstream dataset columns {sorted(sample_keys)}."
        )
    if time_col is not None and time_col not in sample_keys:
        raise SpatialCrosswalkValidationError(
            f"time_col {time_col!r} not found in upstream dataset columns {sorted(sample_keys)}."
        )
    if population_col is not None and population_col not in sample_keys:
        raise SpatialCrosswalkValidationError(
            f"population_col {population_col!r} not found in upstream dataset columns {sorted(sample_keys)}."
        )
    if intensive_rate_cols and population_col is None:
        raise SpatialCrosswalkValidationError(
            "population_col is required when harmonizing intensive_rate_cols so rates are "
            "properly population-weighted across target boundaries."
        )

    for col in (*extensive_count_cols, *intensive_rate_cols):
        if col not in sample_keys:
            raise SpatialCrosswalkValidationError(
                f"Column {col!r} not found in upstream dataset columns {sorted(sample_keys)}."
            )

    all_extensive_cols: tuple[str, ...] = tuple(
        dict.fromkeys(
            [
                *([population_col] if population_col is not None else []),
                *extensive_count_cols,
            ]
        )
    )
    if not all_extensive_cols and not intensive_rate_cols:
        raise SpatialCrosswalkValidationError(
            "At least one of extensive_count_cols, intensive_rate_cols, or population_col must be specified."
        )

    # Accumulators keyed by (time_val, target_unit_code)
    ext_accum: dict[tuple[Any, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    rate_num_accum: dict[tuple[Any, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    rate_den_accum: dict[tuple[Any, str], float] = defaultdict(float)
    target_labels: dict[str, str] = {}
    contributing_sources: dict[tuple[Any, str], set[str]] = defaultdict(set)

    upstream_ext_totals: dict[str, float] = {c: 0.0 for c in all_extensive_cols}
    expected_allocated_totals: dict[str, float] = {c: 0.0 for c in all_extensive_cols}
    matched_source_codes: set[str] = set()
    unmatched_source_codes: set[str] = set()

    for idx, row in enumerate(upstream_rows):
        raw_src = row.get(unit_col)
        src_code = str(raw_src).strip() if raw_src is not None else ""
        if not src_code or src_code not in weights_by_source:
            unmatched_source_codes.add(src_code or f"<missing_row_{idx}>")
            continue

        matched_source_codes.add(src_code)
        t_val = row[time_col] if time_col is not None else None
        src_w_sum = source_weight_sums[src_code]

        src_ext_vals: dict[str, float] = {}
        for ecol in all_extensive_cols:
            val = _coerce_finite_float(row.get(ecol), col_name=ecol, row_index=idx)
            src_ext_vals[ecol] = val
            upstream_ext_totals[ecol] += val
            expected_allocated_totals[ecol] += val * src_w_sum

        src_pop = src_ext_vals[population_col] if population_col is not None else 0.0
        src_rate_vals: dict[str, float] = {
            rcol: _coerce_finite_float(row.get(rcol), col_name=rcol, row_index=idx)
            for rcol in intensive_rate_cols
        }

        for w in weights_by_source[src_code]:
            key = (t_val, w.target_unit_code)
            target_labels[w.target_unit_code] = w.target_unit_label
            contributing_sources[key].add(src_code)
            weight_val = float(w.allocation_weight)

            for ecol, sval in src_ext_vals.items():
                ext_accum[key][ecol] += weight_val * sval

            if intensive_rate_cols and population_col is not None:
                alloc_pop = weight_val * src_pop
                rate_den_accum[key] += alloc_pop
                for rcol, rval in src_rate_vals.items():
                    rate_num_accum[key][rcol] += alloc_pop * rval

    if unmatched_source_codes:
        raise SpatialCrosswalkValidationError(
            f"Upstream dataset {upstream_ds.slug!r} contains source unit(s) "
            f"{sorted(unmatched_source_codes)} absent from crosswalk {crosswalk.slug!r}."
        )

    # Materialize deterministic sorted output rows
    def _sort_key(item_key: tuple[Any, str]) -> tuple[str, str]:
        t_part, tgt_code = item_key
        return ("" if t_part is None else str(t_part), tgt_code)

    harmonized_rows: list[dict[str, Any]] = []
    harmonized_ext_totals: dict[str, float] = {c: 0.0 for c in all_extensive_cols}

    for key in sorted(ext_accum.keys() | rate_num_accum.keys(), key=_sort_key):
        t_val, tgt_code = key
        out_row: dict[str, Any] = {
            unit_col: tgt_code,
            "target_unit_code": tgt_code,
            "geography_name": target_labels[tgt_code],
            "target_geography_regime": crosswalk.target_geography_regime,
            "crosswalk_ark_id": crosswalk.ark_id,
            "contributing_source_count": len(contributing_sources[key]),
        }
        if unit_col != "unit_id":
            out_row["unit_id"] = (
                f"{tgt_code}_{t_val}" if t_val is not None else tgt_code
            )
        if time_col is not None:
            out_row[time_col] = t_val

        for ecol in all_extensive_cols:
            eval_num = float(ext_accum[key][ecol])
            out_row[ecol] = eval_num
            harmonized_ext_totals[ecol] += eval_num

        if intensive_rate_cols:
            denom_pop = rate_den_accum[key]
            if denom_pop <= 0.0:
                raise SpatialCrosswalkValidationError(
                    f"Target unit {tgt_code!r} received non-positive allocated population "
                    f"denominator ({denom_pop}); cannot compute intensive rates."
                )
            for rcol in intensive_rate_cols:
                out_row[rcol] = float(rate_num_accum[key][rcol] / denom_pop)

        harmonized_rows.append(out_row)

    # Mass-Conservation Verification
    mass_deltas: dict[str, float] = {}
    for ecol in all_extensive_cols:
        reference_total = (
            upstream_ext_totals[ecol]
            if crosswalk.weighting_method in _PARTITION_OF_UNITY_METHODS
            else expected_allocated_totals[ecol]
        )
        delta = abs(harmonized_ext_totals[ecol] - reference_total)
        mass_deltas[ecol] = delta
        allowed_tol = 1e-4 * max(1.0, abs(upstream_ext_totals[ecol]))
        if delta > allowed_tol:
            raise SpatialCrosswalkValidationError(
                f"Mass conservation failed on extensive column {ecol!r}: "
                f"harmonized_total={harmonized_ext_totals[ecol]:.8f} vs "
                f"expected_total={reference_total:.8f} (delta={delta:.8f} > tol={allowed_tol:.8f})."
            )

    resolved_slug = output_slug or f"{upstream_ds.slug}-xwalk-{crosswalk.slug}"
    is_syn = bool(upstream_ds.is_synthetic or crosswalk.is_synthetic)
    syn_source_uri = (
        f"SYNTHETIC://sonderance-fixture/crosswalk-harmonized/{resolved_slug}/{output_version}"
        if is_syn
        else None
    )

    existing_ds = session.scalar(
        select(StatisticalDataset).where(
            StatisticalDataset.slug == resolved_slug,
            StatisticalDataset.version == output_version,
        )
    )
    if existing_ds is not None:
        harmonized_ds = existing_ds
    else:
        breaks = list(upstream_ds.known_measurement_breaks_json or [])
        breaks.append(
            {
                "year": parse_edtf(crosswalk.valid_edtf).min_start,
                "edtf": crosswalk.valid_edtf,
                "code": f"CROSSWALK_HARMONIZED_{crosswalk.slug.upper().replace('-', '_')}",
                "bridged": True,
                "crosswalk_ark_id": crosswalk.ark_id,
                "weighting_method": crosswalk.weighting_method,
                "description": (
                    f"Harmonized from {crosswalk.source_geography_regime} to "
                    f"{crosswalk.target_geography_regime} via {crosswalk.ark_id}."
                ),
            }
        )
        non_pop_counts = [c for c in extensive_count_cols if c != population_col]
        harmonized_ds = register_statistical_dataset(
            session,
            cas,
            slug=resolved_slug,
            version=output_version,
            title=f"{upstream_ds.title} [Harmonized via {crosswalk.title}]",
            unit_of_analysis=f"{crosswalk.target_geography_regime.lower()}"
            + (f"-{time_col}" if time_col else ""),
            universe_definition=upstream_ds.universe_definition,
            denominator_methodology=(
                f"{upstream_ds.denominator_methodology} | Boundary/taxonomy harmonized via "
                f"SpatialCrosswalk {crosswalk.ark_id} ({crosswalk.weighting_method})."
            ),
            temporal_coverage_edtf=upstream_ds.temporal_coverage_edtf,
            geographic_scope=f"{upstream_ds.geographic_scope} -> {crosswalk.target_geography_regime}",
            source_modality=SourceModality.CENSUS_HARMONIZED_PANEL,
            license_uri=upstream_ds.license_uri,
            rows=harmonized_rows,
            missingness_regime=MissingnessRegime(upstream_ds.missingness_regime),
            known_measurement_breaks=breaks,
            population_cols=(population_col,) if population_col is not None else (),
            count_cols=non_pop_counts,
            boundary_harmonized=True,
            denominator_harmonized=True,
            is_synthetic=is_syn,
            source_uri=syn_source_uri,
        )

    upstream_ds_node = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=upstream_ds.id,
        ark_id=upstream_ds.ark_id,
        content_sha256=upstream_ds.parquet_sha256,
    )
    crosswalk_node = register_lineage_node(
        session,
        node_kind="CROSSWALK",
        object_id=crosswalk.id,
        ark_id=crosswalk.ark_id,
        content_sha256=crosswalk.canonical_sha256,
    )
    harmonized_ds_node = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=harmonized_ds.id,
        ark_id=harmonized_ds.ark_id,
        content_sha256=harmonized_ds.parquet_sha256,
    )
    add_lineage_dependency(
        session,
        upstream_node_id=upstream_ds_node.id,
        downstream_node_id=harmonized_ds_node.id,
        derivation_role="SPATIAL_CROSSWALK_HARMONIZATION",
    )
    add_lineage_dependency(
        session,
        upstream_node_id=crosswalk_node.id,
        downstream_node_id=harmonized_ds_node.id,
        derivation_role="SPATIAL_CROSSWALK_HARMONIZATION",
    )
    session.flush()

    return CrosswalkHarmonizationResult(
        dataset=harmonized_ds,
        upstream_dataset_id=upstream_ds.id,
        crosswalk_id=crosswalk.id,
        crosswalk_ark_id=crosswalk.ark_id,
        source_units_matched=len(matched_source_codes),
        target_row_count=len(harmonized_rows),
        upstream_extensive_totals=upstream_ext_totals,
        harmonized_extensive_totals=harmonized_ext_totals,
        mass_conservation_deltas=mass_deltas,
    )


_DEFAULT_EXTENSIVE_SLICE_COLS: frozenset[str] = frozenset(
    {
        "population",
        "pop_denominator",
        "count",
        "incident_count",
        "incidents",
    }
)


def apply_crosswalk_to_rows(
    session: Session,
    *,
    crosswalk_id: uuid.UUID,
    rows: Sequence[Mapping[str, Any]],
    unit_col: str = "unit_id",
) -> list[dict[str, Any]]:
    """Project and harmonize slice row dictionaries across `SpatialCrosswalkWeight` rows.

    Annotates every projected row with `target_unit_code`, `target_unit_label`,
    `allocation_weight`, and `crosswalk_ark_id` (scaling standard extensive count and
    population columns by `allocation_weight`) so `UnderstandingPlan`
    `DataBindingRef.spatial_crosswalk_id` slices resolve deterministically.
    """
    crosswalk = session.get(SpatialCrosswalk, crosswalk_id)
    if crosswalk is None:
        raise SpatialCrosswalkValidationError(f"SpatialCrosswalk {crosswalk_id} not found.")

    weight_rows = session.scalars(
        select(SpatialCrosswalkWeight)
        .where(SpatialCrosswalkWeight.crosswalk_id == crosswalk.id)
        .order_by(
            SpatialCrosswalkWeight.source_unit_code.asc(),
            SpatialCrosswalkWeight.target_unit_code.asc(),
        )
    ).all()
    if not weight_rows:
        raise SpatialCrosswalkValidationError(
            f"SpatialCrosswalk {crosswalk.slug!r} has zero persisted weight rows."
        )

    weights_by_source: dict[str, list[SpatialCrosswalkWeight]] = defaultdict(list)
    for w in weight_rows:
        weights_by_source[w.source_unit_code].append(w)

    projected: list[dict[str, Any]] = []
    for row in rows:
        raw_val = row.get(unit_col)
        cand_code = str(raw_val).strip() if raw_val is not None else ""
        matched_code: str | None = None

        if cand_code in weights_by_source:
            matched_code = cand_code
        else:
            for fallback_col in ("fips", "geoid", "county_fips", "source_unit_code"):
                fb_val = row.get(fallback_col)
                if fb_val is not None and str(fb_val).strip() in weights_by_source:
                    matched_code = str(fb_val).strip()
                    break
            if matched_code is None and "_" in cand_code:
                prefix = cand_code.split("_", 1)[0]
                if prefix in weights_by_source:
                    matched_code = prefix

        if matched_code is not None:
            for w in weights_by_source[matched_code]:
                out_row = dict(row)
                weight_val = float(w.allocation_weight)
                for k, v in row.items():
                    if (
                        k in _DEFAULT_EXTENSIVE_SLICE_COLS
                        and isinstance(v, (int, float))
                        and not isinstance(v, bool)
                        and math.isfinite(float(v))
                    ):
                        out_row[k] = float(v) * weight_val
                out_row["source_unit_code"] = w.source_unit_code
                out_row["source_unit_label"] = w.source_unit_label
                out_row["target_unit_code"] = w.target_unit_code
                out_row["target_unit_label"] = w.target_unit_label
                out_row["allocation_weight"] = weight_val
                out_row["crosswalk_ark_id"] = crosswalk.ark_id
                projected.append(out_row)
        else:
            out_row = dict(row)
            out_row["target_unit_code"] = cand_code
            out_row["target_unit_label"] = str(
                row.get("geography_name") or row.get("place_name") or cand_code
            )
            out_row["allocation_weight"] = 1.0
            out_row["crosswalk_ark_id"] = crosswalk.ark_id
            projected.append(out_row)

    return projected
