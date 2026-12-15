"""Zero-Hallucination UnderstandingPlan Compiler, Ring 0 Verifier, and Slice Resolver.

Public facade re-exporting all compiler symbols from modular subpackages under
`sonderance.understanding.compiler`.
"""

from __future__ import annotations

from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_assertion_usable,
    _is_entity_usable,
    _is_source_usable,
    _published_assertions_for_entity_or_corpus,
)
from sonderance.understanding.compiler.hashing import _compute_binding_target_sha256
from sonderance.understanding.compiler.lineage import (
    _ensure_existing_or_new_lineage_node,
    finalize_and_persist_plan,
)
from sonderance.understanding.compiler.metrics import (
    _coerce_scalar_metric,
    _format_metric_value,
    _interpolate_text_run,
    _lookup_nested_key,
    _resolve_metric_pointer,
)
from sonderance.understanding.compiler.planner import (
    DeterministicUnderstandingCompiler,
    compile_understanding_plan,
)
from sonderance.understanding.compiler.resolver import (
    _extract_analytical_run_rows,
    resolve_understanding_plan,
)
from sonderance.understanding.compiler.types import (
    PlanVerificationError,
    UnderstandingPlannerProtocol,
    UnderstandingQuery,
    _ensure_query,
)
from sonderance.understanding.compiler.verifier import (
    KernelPlanVerifier,
    verify_understanding_plan,
)

__all__ = [
    "DeterministicUnderstandingCompiler",
    "KernelPlanVerifier",
    "PlanVerificationError",
    "UnderstandingPlannerProtocol",
    "UnderstandingQuery",
    "_check_synthetic_guard",
    "_coerce_scalar_metric",
    "_compute_binding_target_sha256",
    "_ensure_existing_or_new_lineage_node",
    "_ensure_query",
    "_extract_analytical_run_rows",
    "_format_metric_value",
    "_interpolate_text_run",
    "_is_assertion_usable",
    "_is_entity_usable",
    "_is_source_usable",
    "_lookup_nested_key",
    "_published_assertions_for_entity_or_corpus",
    "_resolve_metric_pointer",
    "compile_understanding_plan",
    "finalize_and_persist_plan",
    "resolve_understanding_plan",
    "verify_understanding_plan",
]
