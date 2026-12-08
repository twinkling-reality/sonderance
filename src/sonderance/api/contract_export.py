"""Deterministic OpenAPI 3.1, UnderstandingPlan v1 JSON Schema, and TypeScript SDK Exporter.

Ensures `src/sonderance/api/` and `web/src/generated/contracts.ts` never drift out of sync.
Supports `--check` verification in CI.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from sonderance.api.app import create_app
from sonderance.api.schemas import (
    AdjudicateContributionRequest,
    CreateEntityRequest,
    CreateSnapshotRequest,
    CreateSourceRequest,
    CreateStewardshipPolicyRequest,
    EnqueueJobRequest,
    ExtractCandidatesRequest,
    PublishAssertionRequest,
    PublishConnectionRequest,
    RegisterDatasetRequest,
    RegisterForecastRequest,
    ResolveEntitiesRequest,
    ReviseAssertionRequest,
    ScoreForecastRequest,
    SubmitContributionRequest,
    SubmitReviewRequest,
    TombstoneRequest,
    UnderstandApiRequest,
    UpsertR3CaseRequest,
)
from sonderance.community.workflows import ContributionType, ReviewDecision
from sonderance.config import Settings
from sonderance.discovery.connections import ConnectionClass
from sonderance.kernel.citations import TombstoneReasonCode
from sonderance.kernel.epistemic import (
    AnalyticalEpistemicRung,
    BurdenOfProof,
    ComprehensionMode,
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionOriginMode,
    HumanReviewStatus,
    LegalOutcome,
    LegalProceedingType,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.understanding.contracts import (
    DisclosureDepth,
    EpistemicBadge,
    FreshnessStatus,
    QueryModality,
    ResolvedUnderstandingResponse,
    UncertaintySemantics,
)

_GENERATED_TS_HEADER = (
    "/* AUTO-GENERATED FROM sonderance.api.contract_export — DO NOT EDIT BY HAND. */\n"
    "/* Source of truth: sonderance.understanding.contracts & sonderance.api.schemas */\n\n"
)


def _json_schema_to_ts(
    schema: dict[str, Any],
    defs: dict[str, Any],
    *,
    indent: int = 0,
) -> str:
    """Compile a Pydantic JSON Schema Draft 2020-12 node into strict TypeScript syntax."""
    pad = "  " * indent

    if "$ref" in schema:
        ref_path = str(schema["$ref"])
        ref_name = ref_path.rsplit("/", 1)[-1]
        return ref_name

    if "const" in schema:
        return json.dumps(schema["const"])

    if "enum" in schema:
        return " | ".join(json.dumps(v) for v in schema["enum"])

    if "anyOf" in schema:
        variants = [_json_schema_to_ts(sub, defs, indent=indent) for sub in schema["anyOf"]]
        deduped = list(dict.fromkeys(variants))
        return " | ".join(deduped)

    if "oneOf" in schema:
        variants = [_json_schema_to_ts(sub, defs, indent=indent) for sub in schema["oneOf"]]
        deduped = list(dict.fromkeys(variants))
        return " | ".join(deduped)

    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        mapped = [
            _json_schema_to_ts({**schema, "type": t}, defs, indent=indent) for t in schema_type
        ]
        return " | ".join(dict.fromkeys(mapped))

    if schema_type == "null":
        return "null"
    if schema_type == "boolean":
        return "boolean"
    if schema_type in ("integer", "number"):
        return "number"
    if schema_type == "string":
        return "string"

    if schema_type == "array":
        if "prefixItems" in schema and isinstance(schema["prefixItems"], list):
            items_ts = [
                _json_schema_to_ts(sub, defs, indent=indent) for sub in schema["prefixItems"]
            ]
            return f"[{', '.join(items_ts)}]"
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            inner = _json_schema_to_ts(item_schema, defs, indent=indent)
            if "|" in inner and not (inner.startswith("(") and inner.endswith(")")):
                return f"Array<{inner}>"
            return f"{inner}[]"
        return "unknown[]"

    if schema_type == "object" or "properties" in schema or "additionalProperties" in schema:
        props = schema.get("properties")
        required_set = set(schema.get("required") or [])
        add_props = schema.get("additionalProperties")

        if not props:
            if isinstance(add_props, dict):
                val_ts = _json_schema_to_ts(add_props, defs, indent=indent)
                return f"Record<string, {val_ts}>"
            return "Record<string, unknown>"

        lines = ["{"]
        for prop_name in sorted(props.keys()):
            prop_schema = props[prop_name]
            opt = "" if prop_name in required_set else "?"
            prop_ts = _json_schema_to_ts(prop_schema, defs, indent=indent + 1)
            safe_key = (
                prop_name
                if prop_name.isidentifier()
                else json.dumps(prop_name)
            )
            lines.append(f"{pad}  {safe_key}{opt}: {prop_ts};")
        lines.append(f"{pad}}}")
        return "\n".join(lines)

    return "unknown"


def _emit_str_enum_union(name: str, values: list[str]) -> str:
    joined = " | ".join(json.dumps(v) for v in values)
    const_list = ", ".join(json.dumps(v) for v in values)
    return (
        f"export type {name} = {joined};\n"
        f"export const {name}_VALUES: readonly {name}[] = [{const_list}] as const;\n"
    )


def build_openapi_spec() -> dict[str, Any]:
    """Generate deterministic OpenAPI 3.1 specification without touching disk DBs."""
    app = create_app(
        settings=Settings(env="testing", database_url="sqlite:///:memory:"),
        auto_create_schema=False,
    )
    return app.openapi()


def build_understanding_plan_json_schema() -> dict[str, Any]:
    """Generate JSON Schema Draft 2020-12 for `ResolvedUnderstandingResponse` (`v1`)."""
    return ResolvedUnderstandingResponse.model_json_schema()


def build_typescript_contracts() -> str:
    """Compile Pydantic `UnderstandingPlan` v1, Epistemic Vector, and API DTOs into TypeScript."""
    chunks: list[str] = [_GENERATED_TS_HEADER]

    enum_exports: list[tuple[str, list[str]]] = [
        ("QueryModality", [e.value for e in QueryModality]),
        ("DisclosureDepth", [e.value for e in DisclosureDepth]),
        ("EpistemicBadge", [e.value for e in EpistemicBadge]),
        ("FreshnessStatus", [e.value for e in FreshnessStatus]),
        ("UncertaintySemantics", [e.value for e in UncertaintySemantics]),
        ("ComprehensionMode", [e.value for e in ComprehensionMode]),
        ("Polarity", [e.value for e in Polarity]),
        ("EvidentiaryStatus", [e.value for e in EvidentiaryStatus]),
        ("EvidenceStance", [e.value for e in EvidenceStance]),
        ("LegalProceedingType", [e.value for e in LegalProceedingType]),
        ("LegalOutcome", [e.value for e in LegalOutcome]),
        ("BurdenOfProof", [e.value for e in BurdenOfProof]),
        ("ExtractionOriginMode", [e.value for e in ExtractionOriginMode]),
        ("HumanReviewStatus", [e.value for e in HumanReviewStatus]),
        ("EpistemicRelationType", [e.value for e in EpistemicRelationType]),
        ("RelationshipSemantics", [e.value for e in RelationshipSemantics]),
        ("SpatialPrecision", [e.value for e in SpatialPrecision]),
        ("PublicationState", [e.value for e in PublicationState]),
        ("RiskTier", [e.value for e in RiskTier]),
        ("AnalyticalEpistemicRung", [e.value for e in AnalyticalEpistemicRung]),
        ("ContributionType", [e.value for e in ContributionType]),
        ("ReviewDecision", [e.value for e in ReviewDecision]),
        ("ConnectionClass", [e.value for e in ConnectionClass]),
        ("TombstoneReasonCode", [e.value for e in TombstoneReasonCode]),
    ]
    exported_names: set[str] = set()
    for name, vals in enum_exports:
        chunks.append(_emit_str_enum_union(name, vals))
        exported_names.add(name)

    root_models: list[tuple[str, Any]] = [
        ("EpistemicStateVector", EpistemicStateVector),
        ("ResolvedUnderstandingResponse", ResolvedUnderstandingResponse),
        ("CreateSourceRequest", CreateSourceRequest),
        ("ExtractCandidatesRequest", ExtractCandidatesRequest),
        ("CreateEntityRequest", CreateEntityRequest),
        ("ResolveEntitiesRequest", ResolveEntitiesRequest),
        ("PublishAssertionRequest", PublishAssertionRequest),
        ("ReviseAssertionRequest", ReviseAssertionRequest),
        ("TombstoneRequest", TombstoneRequest),
        ("CreateSnapshotRequest", CreateSnapshotRequest),
        ("PublishConnectionRequest", PublishConnectionRequest),
        ("RegisterDatasetRequest", RegisterDatasetRequest),
        ("RegisterForecastRequest", RegisterForecastRequest),
        ("ScoreForecastRequest", ScoreForecastRequest),
        ("SubmitContributionRequest", SubmitContributionRequest),
        ("SubmitReviewRequest", SubmitReviewRequest),
        ("AdjudicateContributionRequest", AdjudicateContributionRequest),
        ("CreateStewardshipPolicyRequest", CreateStewardshipPolicyRequest),
        ("UpsertR3CaseRequest", UpsertR3CaseRequest),
        ("UnderstandApiRequest", UnderstandApiRequest),
        ("EnqueueJobRequest", EnqueueJobRequest),
    ]

    combined_defs: dict[str, dict[str, Any]] = {}
    root_schemas: list[tuple[str, dict[str, Any]]] = []
    for root_name, model_cls in root_models:
        js = model_cls.model_json_schema()
        defs = js.pop("$defs", {})
        for def_name, def_schema in defs.items():
            if def_name not in combined_defs:
                combined_defs[def_name] = def_schema
        root_schemas.append((root_name, js))

    for def_name in sorted(combined_defs.keys()):
        if def_name in exported_names:
            continue
        def_schema = combined_defs[def_name]
        ts_body = _json_schema_to_ts(def_schema, combined_defs, indent=0)
        if ts_body.startswith("{"):
            chunks.append(f"export interface {def_name} {ts_body}\n")
        else:
            chunks.append(f"export type {def_name} = {ts_body};\n")
        exported_names.add(def_name)

    for root_name, root_schema in root_schemas:
        if root_name in exported_names:
            continue
        ts_body = _json_schema_to_ts(root_schema, combined_defs, indent=0)
        if ts_body.startswith("{"):
            chunks.append(f"export interface {root_name} {ts_body}\n")
        else:
            chunks.append(f"export type {root_name} = {ts_body};\n")
        exported_names.add(root_name)

    # Helpful typed response envelopes for frontend witness drawer & endpoints
    chunks.append(
        """export type ViewBlock =
  | GrammarVisualBlock
  | RelationalSubgraphBlock
  | EvidentiaryDisputeBlock
  | AbstentionDiagnosticBlock;

export interface SourceWitnessSummary {
  id: string;
  ark_id: string;
  uri: string;
  title: string;
  source_type: string;
  holding_institution: string | null;
  reported_edtf: string | null;
  copyright_status_uri: string;
  tk_bc_labels: string[];
  stewardship_communities: string[];
  risk_tier: RiskTier;
  content_sha256: string;
  language_code: string;
  ocr_legibility_score: number | null;
  provenance_chain_root_id: string | null;
  provenance_root_ark: string;
  provenance_root_title: string;
  metadata: Record<string, unknown>;
}

export interface EvidenceSpanWitness {
  span_id: string;
  span_ark: string;
  stance: string;
  exact_quote: string;
  prefix_context: string | null;
  suffix_context: string | null;
  char_start: number | null;
  char_end: number | null;
  iiif_canvas_uri: string | null;
  iiif_xywh: string | null;
  is_uncertain_transcription: boolean;
  contains_harmful_historical_language: boolean;
  translation_en: string | null;
  span_sha256: string;
  source: SourceWitnessSummary;
}

export interface CitationBundle {
  ark_id: string;
  status: "ACTIVE" | "TOMBSTONED_REDACTED";
  csl_json?: Record<string, unknown>;
  bibtex?: string;
  apa_7th?: string;
  json_ld?: Record<string, unknown>;
  tombstone?: Record<string, unknown>;
}

export interface EvidenceDossierResponse {
  kind: "EVIDENCE_SPAN" | "ASSERTION" | "SOURCE" | "CITABLE_ARTIFACT" | "TOMBSTONED_ASSERTION" | "TOMBSTONED_SOURCE";
  ark_id: string;
  witness?: EvidenceSpanWitness;
  witnesses?: EvidenceSpanWitness[];
  assertion?: {
    id: string;
    ark_id: string;
    revision_ark_id: string;
    version_number: number;
    latest_version_number: number;
    publication_state: PublicationState;
    risk_tier: RiskTier;
    subject_entity_id: string;
    subject_label: string | null;
    predicate: string;
    object_entity_id: string | null;
    object_label: string | null;
    object_value: Record<string, unknown> | null;
    place_name: string | null;
    summary_statement: string;
    valid_edtf: string;
    valid_bounds: {
      min_start: number;
      max_start: number;
      min_end: number;
      max_end: number;
      precision: string;
      set_semantics: string;
    };
    epistemic_effective_edtf: string | null;
    epistemic_state: EpistemicStateVector;
    independent_provenance_chain_count: number;
    canonical_sha256: string;
    stewardship_attribution_notices: string[];
  };
  linked_assertions?: Array<{
    assertion_id: string;
    ark_id: string;
    revision_ark_id: string;
    predicate: string;
    summary_statement: string;
    valid_edtf: string;
    epistemic_state: EpistemicStateVector;
  }>;
  stewardship?: {
    effective_access_level: string;
    requires_trauma_content_gate: boolean;
    public_accountability_floor_applied: boolean;
    attribution_notices: string[];
    active_tk_bc_labels: string[];
  };
  citation_bundle: CitationBundle;
}
"""
    )

    return "\n".join(chunks)


def export_all_contracts(
    *,
    repo_root: Path | None = None,
    check_only: bool = False,
) -> dict[str, str]:
    """Export or check OpenAPI 3.1, UnderstandingPlan v1 JSON Schema, and TypeScript types."""
    root = repo_root or Path(__file__).resolve().parents[3]
    targets: dict[Path, str] = {
        root / "contracts" / "openapi.v1.json": (
            json.dumps(build_openapi_spec(), indent=2, sort_keys=True) + "\n"
        ),
        root / "contracts" / "understanding_plan.v1.schema.json": (
            json.dumps(build_understanding_plan_json_schema(), indent=2, sort_keys=True) + "\n"
        ),
        root / "web" / "src" / "generated" / "contracts.ts": build_typescript_contracts(),
    }

    drifted: list[str] = []
    written: dict[str, str] = {}
    for path, expected_content in targets.items():
        rel = str(path.relative_to(root))
        if check_only:
            if not path.exists() or path.read_text(encoding="utf-8") != expected_content:
                drifted.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(expected_content, encoding="utf-8")
            written[rel] = f"{len(expected_content)} bytes"

    if check_only and drifted:
        raise RuntimeError(
            "Contract drift detected! Re-run `uv run sonderance-contracts` to synchronize: "
            + ", ".join(drifted)
        )
    return written


def run_contract_cli() -> None:
    parser = argparse.ArgumentParser(
        description="Export or verify OpenAPI 3.1, JSON Schema, and TypeScript contracts"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail with non-zero exit code if generated contract files are out of sync",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Repository root directory (defaults to auto-detected project root)",
    )
    args = parser.parse_args()
    try:
        res = export_all_contracts(repo_root=args.repo_root, check_only=args.check)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    if args.check:
        print("Contracts verified in sync.")
    else:
        print(json.dumps({"exported": res}, indent=2))


if __name__ == "__main__":
    run_contract_cli()
