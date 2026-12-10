"""Dataset-first and run-first deterministic narrative & visual builders for quantitative modalities.

Eliminates chronological entity fallback (e.g. Rock Springs) when inquiries target
analytical runs or statistical datasets (`SPATIAL_MORAN`, `PELT_BREAKS` / dual-modality,
`CALLAWAY_SANTANNA_DID` + `HONEST_DID`, `MSE_CAPTURE_RECAPTURE`, `EB_SHRINKAGE`,
`MANSKI_BOUNDS`, or standalone `StatisticalDataset` panels).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.models import (
    AnalyticalRun,
    LineageEdge,
    LineageNode,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.understanding.compiler.guards import _is_source_usable
from sonderance.understanding.compiler.lexicons import _sanitize_template_prose
from sonderance.understanding.compiler.metrics import (
    _lookup_nested_key,
    compute_analytical_run_derived_metrics,
    compute_dataset_parquet_metrics,
)
from sonderance.understanding.compiler.resolver import _extract_analytical_run_rows
from sonderance.understanding.compiler.types import ModalityBuildContext
from sonderance.understanding.contracts import (
    AnchoredTextRun,
    ChannelEncoding,
    DataBindingRef,
    DisclosureDepth,
    EpistemicBadge,
    GrammarVisualBlock,
    MetricTokenPointer,
    QueryModality,
    UncertaintySemantics,
)

VisualBlockModality = Literal[
    QueryModality.CHRONOLOGICAL,
    QueryModality.SPATIAL,
    QueryModality.STATISTICAL_CAUSAL,
    QueryModality.FORECAST_OR_ABSTENTION,
]


def _run_has_scalar_metric(run: AnalyticalRun, metric_name: str) -> bool:
    """Return True iff `metric_name` resolves to a valid finite scalar on `run`."""
    derived = compute_analytical_run_derived_metrics(run)
    for candidate_map in (
        run.estimates_json or {},
        run.uncertainty_json or {},
        run.diagnostics_json or {},
        run.sensitivity_json or {},
        derived,
    ):
        found, val = _lookup_nested_key(candidate_map, metric_name)
        if not found or val is None:
            continue
        if isinstance(val, bool):
            return True
        if isinstance(val, int):
            return True
        if isinstance(val, float) and math.isfinite(val):
            return True
        if isinstance(val, str):
            return True
    return False


def _is_manski_run(run: AnalyticalRun) -> bool:
    return (
        "MANSKI" in run.method_family.upper()
        or "PARTIAL" in run.method_family.upper()
        or "manski_bounds" in (run.uncertainty_json or {})
        or str((run.uncertainty_json or {}).get("uncertainty_semantics", "")).upper()
        == "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS"
    )


def _method_family_bucket(run: AnalyticalRun) -> str:
    mf = run.method_family.upper()
    if "SPATIAL" in mf or "MORAN" in mf or "LISA" in mf:
        return "SPATIAL_MORAN"
    if "PELT" in mf or "BREAK" in mf:
        return "PELT_BREAKS"
    if "CALLAWAY" in mf or "SANTANNA" in mf or "HONEST" in mf or mf == "DID":
        return "CALLAWAY_SANTANNA_DID"
    if "MSE" in mf or "CAPTURE" in mf or "DARK_FIGURE" in mf:
        return "MSE_CAPTURE_RECAPTURE"
    if "EB_" in mf or "EMPIRICAL_BAYES" in mf or "SHRINKAGE" in mf:
        return "EB_SHRINKAGE"
    if _is_manski_run(run):
        return "MANSKI_BOUNDS"
    return "GENERIC_RUN"


def build_quantitative_narrative_runs(
    run: AnalyticalRun,
    ds: StatisticalDataset,
    *,
    cas: ContentAddressedStore | None,
    segment_prefix: str = "seg_stat",
) -> tuple[list[AnchoredTextRun], EpistemicBadge]:
    """Build deterministic L0/L1/L2 AnchoredTextRuns grounded in verified run + dataset metrics."""
    bucket = _method_family_bucket(run)
    is_manski = _is_manski_run(run)
    badge = (
        EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS
        if is_manski
        else EpistemicBadge.CORROBORATED
    )
    ds_title = _sanitize_template_prose(ds.title)
    ds_denom = _sanitize_template_prose(ds.denominator_methodology)
    ds_geo = _sanitize_template_prose(ds.geographic_scope)
    pq_metrics = compute_dataset_parquet_metrics(ds, cas)
    segments: list[AnchoredTextRun] = []

    if bucket == "SPATIAL_MORAN":
        tokens_l0: list[MetricTokenPointer] = []
        clauses_l0: list[str] = []
        if _run_has_scalar_metric(run, "morans_i"):
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="morans_i",
                    analytical_run_id=run.id,
                    metric_name="morans_i",
                )
            )
            clauses_l0.append("Cliff-Ord Global Moran's I = {{metric:morans_i}}")
        if _run_has_scalar_metric(run, "expected_i"):
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="expected_i",
                    analytical_run_id=run.id,
                    metric_name="expected_i",
                )
            )
            clauses_l0.append("expected null E[I] = {{metric:expected_i}}")
        if _run_has_scalar_metric(run, "p_value_permutation"):
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="perm_p_value",
                    analytical_run_id=run.id,
                    metric_name="p_value_permutation",
                )
            )
            clauses_l0.append("permutation p = {{metric:perm_p_value}}")
        tokens_l0.append(
            MetricTokenPointer(
                token_key="panel_rows",
                dataset_id=ds.id,
                metric_name="row_count",
            )
        )
        summary_lead = (
            f"Aggregate spatial autocorrelation diagnostics on {ds_title} ({ds_geo}) estimate "
            + (", ".join(clauses_l0) if clauses_l0 else "method {{metric:method_family}}")
            + " across {{metric:panel_rows}} aggregate geographic units."
        )
        if not clauses_l0:
            tokens_l0.insert(
                0,
                MetricTokenPointer(
                    token_key="method_family",
                    analytical_run_id=run.id,
                    metric_name="method_family",
                ),
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=summary_lead,
                metric_tokens=tuple(tokens_l0),
                epistemic_status=badge,
            )
        )

        # L1 Contextual: BH-FDR LISA clusters + 2021 vs 2024 NIBRS coverage drop
        tokens_l1: list[MetricTokenPointer] = []
        parts_l1: list[str] = []
        if _run_has_scalar_metric(run, "cluster_counts_significant"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="lisa_sig_clusters",
                    analytical_run_id=run.id,
                    metric_name="cluster_counts_significant",
                )
            )
            hh_clause = ""
            if _run_has_scalar_metric(run, "cluster_counts_high_high") and _run_has_scalar_metric(
                run, "cluster_counts_low_low"
            ):
                tokens_l1.extend(
                    [
                        MetricTokenPointer(
                            token_key="lisa_hh",
                            analytical_run_id=run.id,
                            metric_name="cluster_counts_high_high",
                        ),
                        MetricTokenPointer(
                            token_key="lisa_ll",
                            analytical_run_id=run.id,
                            metric_name="cluster_counts_low_low",
                        ),
                    ]
                )
                hh_clause = " ({{metric:lisa_hh}} High-High, {{metric:lisa_ll}} Low-Low)"
            parts_l1.append(
                "Benjamini-Hochberg FDR-controlled Anselin LISA identifies "
                "{{metric:lisa_sig_clusters}} statistically significant aggregate spatial cluster(s)"
                + hh_clause
                + "."
            )
        if "min_state_nibrs_2021_pct" in pq_metrics and "mean_state_nibrs_2024_pct" in pq_metrics:
            tokens_l1.extend(
                [
                    MetricTokenPointer(
                        token_key="min_nibrs_2021_pct",
                        dataset_id=ds.id,
                        metric_name="min_state_nibrs_2021_pct",
                    ),
                    MetricTokenPointer(
                        token_key="mean_nibrs_2021_pct",
                        dataset_id=ds.id,
                        metric_name="mean_state_nibrs_2021_pct",
                    ),
                    MetricTokenPointer(
                        token_key="mean_nibrs_2024_pct",
                        dataset_id=ds.id,
                        metric_name="mean_state_nibrs_2024_pct",
                    ),
                ]
            )
            parts_l1.append(
                "During the 2021 FBI SRS-to-NIBRS transition, state agency participation fell as low as "
                "{{metric:min_nibrs_2021_pct}}% (state mean {{metric:mean_nibrs_2021_pct}}%) before "
                "recovering to a {{metric:mean_nibrs_2024_pct}}% state mean in 2024, meaning low observed "
                "rates frequently reflect agency non-reporting rather than absence of incidents."
            )
        if tokens_l1:
            segments.append(
                AnchoredTextRun(
                    segment_id=f"{segment_prefix}_context",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=" ".join(parts_l1),
                    metric_tokens=tuple(tokens_l1),
                    epistemic_status=badge,
                )
            )

        # L2 Scholarly: weights, FDR alpha, ecological fallacy boundary & CT-2022 FIPS guard
        tokens_l2: list[MetricTokenPointer] = [
            MetricTokenPointer(
                token_key="rung_label",
                analytical_run_id=run.id,
                metric_name="epistemic_rung",
            ),
            MetricTokenPointer(
                token_key="missingness_regime",
                dataset_id=ds.id,
                metric_name="missingness_regime",
            ),
            MetricTokenPointer(
                token_key="measurement_breaks",
                dataset_id=ds.id,
                metric_name="measurement_break_count",
            ),
        ]
        extra_l2 = ""
        if _run_has_scalar_metric(run, "fdr_alpha") and _run_has_scalar_metric(run, "permutations"):
            tokens_l2.extend(
                [
                    MetricTokenPointer(
                        token_key="fdr_alpha",
                        analytical_run_id=run.id,
                        metric_name="fdr_alpha",
                    ),
                    MetricTokenPointer(
                        token_key="permutations",
                        analytical_run_id=run.id,
                        metric_name="permutations",
                    ),
                ]
            )
            extra_l2 = (
                " Evaluated with {{metric:permutations}} conditional permutations at BH-FDR "
                "alpha = {{metric:fdr_alpha}}."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    "Inference is strictly confined to aggregate ecological scope at epistemic rung "
                    "{{metric:rung_label}} under missingness regime {{metric:missingness_regime}} "
                    "with {{metric:measurement_breaks}} documented measurement/boundary break(s) "
                    f"(denominator: {ds_denom}); sub-municipal targeting or individual risk attribution "
                    f"is blocked by Ring-0 EcologicalFallacyError.{extra_l2}"
                ),
                metric_tokens=tuple(tokens_l2),
                epistemic_status=badge,
            )
        )
        return segments, badge

    if bucket == "PELT_BREAKS":
        tokens_l0 = []
        if "nibrs_2021_coverage_pct" in pq_metrics and "mean_ncvs_fbi_ratio" in pq_metrics:
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="nibrs_2021_coverage_pct",
                        dataset_id=ds.id,
                        metric_name="nibrs_2021_coverage_pct",
                    ),
                    MetricTokenPointer(
                        token_key="mean_ncvs_fbi_ratio",
                        dataset_id=ds.id,
                        metric_name="mean_ncvs_fbi_ratio",
                    ),
                    MetricTokenPointer(
                        token_key="panel_rows",
                        dataset_id=ds.id,
                        metric_name="row_count",
                    ),
                ]
            )
            if _run_has_scalar_metric(run, "attributed_break_count"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="attributed_break_count",
                        analytical_run_id=run.id,
                        metric_name="attributed_break_count",
                    )
                )
                brk_phrase = "across {{metric:attributed_break_count}} PELT-attributed structural break(s)"
            else:
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="method_family",
                        analytical_run_id=run.id,
                        metric_name="method_family",
                    )
                )
                brk_phrase = "under {{metric:method_family}}"
            text_l0 = (
                f"Dual-modality structural break analysis on {ds_title} finds that BJS NCVS household "
                "victimization estimates average {{metric:mean_ncvs_fbi_ratio}}x higher than FBI "
                "police-recorded counts across {{metric:panel_rows}} annual observations, while 2021 "
                "FBI SRS-to-NIBRS agency coverage fell to {{metric:nibrs_2021_coverage_pct}}% of the "
                f"U.S. population {brk_phrase}."
            )
        else:
            if _run_has_scalar_metric(run, "attributed_break_count"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="attributed_break_count",
                        analytical_run_id=run.id,
                        metric_name="attributed_break_count",
                    )
                )
                brk_desc = "{{metric:attributed_break_count}} PELT structural break(s)"
            elif _run_has_scalar_metric(run, "detected_break_count"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="detected_break_count",
                        analytical_run_id=run.id,
                        metric_name="detected_break_count",
                    )
                )
                brk_desc = "{{metric:detected_break_count}} PELT structural break(s)"
            else:
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="method_family",
                        analytical_run_id=run.id,
                        metric_name="method_family",
                    )
                )
                brk_desc = "{{metric:method_family}} changepoint diagnostics"
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="panel_rows",
                    dataset_id=ds.id,
                    metric_name="row_count",
                )
            )
            text_l0 = (
                f"PELT structural changepoint and 4-gate measurement attribution on {ds_title} "
                f"({ds_geo}) identifies {brk_desc} across {{{{metric:panel_rows}}}} panel observations."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=text_l0,
                metric_tokens=tuple(tokens_l0),
                epistemic_status=badge,
            )
        )

        # L1 Contextual: artifact breaks, non-reporting share, Census taxonomy breaks
        tokens_l1 = [
            MetricTokenPointer(
                token_key="measurement_breaks",
                dataset_id=ds.id,
                metric_name="measurement_break_count",
            )
        ]
        parts_l1 = []
        if _run_has_scalar_metric(run, "measurement_artifact_break_count"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="artifact_break_count",
                    analytical_run_id=run.id,
                    metric_name="measurement_artifact_break_count",
                )
            )
            parts_l1.append(
                "The 4-gate attribution test flags {{metric:artifact_break_count}} break(s) as "
                "reporting or coverage artifacts rather than verified shifts in underlying victimization."
            )
        if "mean_ncvs_nonreporting_pct" in pq_metrics:
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="mean_ncvs_nonreporting_pct",
                    dataset_id=ds.id,
                    metric_name="mean_ncvs_nonreporting_pct",
                )
            )
            parts_l1.append(
                "An average {{metric:mean_ncvs_nonreporting_pct}}% of NCVS-reported bias victimizations "
                "were never reported to police, compounding agency participation gaps."
            )
        parts_l1.append(
            "Dataset provenance registers {{metric:measurement_breaks}} documented administrative "
            "and U.S. Census racial-taxonomy discontinuities across the longitudinal frame."
        )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_context",
                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                template_text=" ".join(parts_l1),
                metric_tokens=tuple(tokens_l1),
                epistemic_status=badge,
            )
        )

        # L2 Scholarly
        tokens_l2 = [
            MetricTokenPointer(
                token_key="rung_label",
                analytical_run_id=run.id,
                metric_name="epistemic_rung",
            ),
            MetricTokenPointer(
                token_key="missingness_regime",
                dataset_id=ds.id,
                metric_name="missingness_regime",
            ),
        ]
        pen_clause = ""
        if _run_has_scalar_metric(run, "penalty_value"):
            tokens_l2.append(
                MetricTokenPointer(
                    token_key="penalty_value",
                    analytical_run_id=run.id,
                    metric_name="penalty_value",
                )
            )
            pen_clause = " (PELT penalty = {{metric:penalty_value}})"
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    f"Identification is scoped to epistemic rung {{{{metric:rung_label}}}}{pen_clause} "
                    "under missingness regime {{metric:missingness_regime}} "
                    f"(denominator: {ds_denom})."
                ),
                metric_tokens=tuple(tokens_l2),
                epistemic_status=badge,
            )
        )
        return segments, badge

    if bucket == "CALLAWAY_SANTANNA_DID":
        tokens_l0 = []
        if _run_has_scalar_metric(run, "overall_att"):
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="overall_att",
                    analytical_run_id=run.id,
                    metric_name="overall_att",
                )
            )
            ci_clause = ""
            if _run_has_scalar_metric(run, "overall_ci_lower") and _run_has_scalar_metric(
                run, "overall_ci_upper"
            ):
                tokens_l0.extend(
                    [
                        MetricTokenPointer(
                            token_key="overall_ci_lower",
                            analytical_run_id=run.id,
                            metric_name="overall_ci_lower",
                        ),
                        MetricTokenPointer(
                            token_key="overall_ci_upper",
                            analytical_run_id=run.id,
                            metric_name="overall_ci_upper",
                        ),
                    ]
                )
                ci_clause = " (95% CI [{{metric:overall_ci_lower}}, {{metric:overall_ci_upper}}])"
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="panel_rows",
                    dataset_id=ds.id,
                    metric_name="row_count",
                )
            )
            text_l0 = (
                f"Callaway-Sant'Anna staggered difference-in-differences on {ds_title} estimates "
                f"overall cohort-time ATT = {{{{metric:overall_att}}}}{ci_clause} across "
                "{{metric:panel_rows}} state-year observations."
            )
        else:
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="method_family",
                        analytical_run_id=run.id,
                        metric_name="method_family",
                    ),
                    MetricTokenPointer(
                        token_key="panel_rows",
                        dataset_id=ds.id,
                        metric_name="row_count",
                    ),
                ]
            )
            text_l0 = (
                f"Staggered policy evaluation ({{{{metric:method_family}}}}) on {ds_title} spans "
                "{{metric:panel_rows}} longitudinal observations."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=text_l0,
                metric_tokens=tuple(tokens_l0),
                epistemic_status=badge,
            )
        )

        # L1 Contextual: Rambachan-Roth HonestDiD breakdown M* + pretrend Wald + TWFE negative weights
        tokens_l1 = []
        parts_l1 = []
        if _run_has_scalar_metric(run, "honest_did_breakdown_m_star"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="breakdown_m_star",
                    analytical_run_id=run.id,
                    metric_name="honest_did_breakdown_m_star",
                )
            )
            parts_l1.append(
                "Rambachan-Roth HonestDiD partial-identification sensitivity yields breakdown "
                "parameter M* = {{metric:breakdown_m_star}} (rendered strictly without a central "
                "point line inside identified intervals)."
            )
        elif _run_has_scalar_metric(run, "honest_did_m_grid_max"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="honest_did_m_grid_max",
                    analytical_run_id=run.id,
                    metric_name="honest_did_m_grid_max",
                )
            )
            parts_l1.append(
                "Rambachan-Roth HonestDiD partial-identification bounds remain bounded away from zero "
                "across the entire evaluated smoothness/relative-magnitude grid up to M = "
                "{{metric:honest_did_m_grid_max}} (rendered strictly without a central point line)."
            )
        if _run_has_scalar_metric(run, "pretrend_wald_pvalue"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="pretrend_wald_pvalue",
                    analytical_run_id=run.id,
                    metric_name="pretrend_wald_pvalue",
                )
            )
            parts_l1.append(
                "Joint pre-treatment parallel-trends Wald test returns p = {{metric:pretrend_wald_pvalue}}."
            )
        if _run_has_scalar_metric(run, "twfe_negative_weight_share"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="twfe_neg_weight_share",
                    analytical_run_id=run.id,
                    metric_name="twfe_negative_weight_share",
                )
            )
            parts_l1.append(
                "Standard two-way fixed effects exhibits {{metric:twfe_neg_weight_share}} negative "
                "weight share, demonstrating why cohort-time ATT(g,t) aggregation is required."
            )
        if tokens_l1:
            segments.append(
                AnchoredTextRun(
                    segment_id=f"{segment_prefix}_context",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=" ".join(parts_l1),
                    metric_tokens=tuple(tokens_l1),
                    epistemic_status=badge,
                )
            )

        # L2 Scholarly: Cinelli-Hazlett OVB + rung/missingness
        tokens_l2 = [
            MetricTokenPointer(
                token_key="rung_label",
                analytical_run_id=run.id,
                metric_name="epistemic_rung",
            ),
            MetricTokenPointer(
                token_key="missingness_regime",
                dataset_id=ds.id,
                metric_name="missingness_regime",
            ),
        ]
        ovb_clause = ""
        if _run_has_scalar_metric(run, "cinelli_hazlett_rv_q"):
            tokens_l2.append(
                MetricTokenPointer(
                    token_key="cinelli_hazlett_rv_q",
                    analytical_run_id=run.id,
                    metric_name="cinelli_hazlett_rv_q",
                )
            )
            ovb_clause = (
                " Cinelli-Hazlett omitted-variable robustness value RV_q = "
                "{{metric:cinelli_hazlett_rv_q}}."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    "Causal identification is scoped to epistemic rung {{metric:rung_label}} under "
                    f"missingness regime {{{{metric:missingness_regime}}}} (denominator: {ds_denom})."
                    f"{ovb_clause}"
                ),
                metric_tokens=tuple(tokens_l2),
                epistemic_status=badge,
            )
        )
        return segments, badge

    if bucket == "MSE_CAPTURE_RECAPTURE":
        tokens_l0 = []
        if _run_has_scalar_metric(run, "total_prevalence_estimate"):
            tokens_l0.append(
                MetricTokenPointer(
                    token_key="total_prevalence",
                    analytical_run_id=run.id,
                    metric_name="total_prevalence_estimate",
                )
            )
            obs_clause = ""
            if _run_has_scalar_metric(run, "n_observed"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="n_observed",
                        analytical_run_id=run.id,
                        metric_name="n_observed",
                    )
                )
                obs_clause = " compared with {{metric:n_observed}} directly observed records"
            ci_clause = ""
            if _run_has_scalar_metric(run, "ci_lower") and _run_has_scalar_metric(run, "ci_upper"):
                tokens_l0.extend(
                    [
                        MetricTokenPointer(
                            token_key="ci_lower",
                            analytical_run_id=run.id,
                            metric_name="ci_lower",
                        ),
                        MetricTokenPointer(
                            token_key="ci_upper",
                            analytical_run_id=run.id,
                            metric_name="ci_upper",
                        ),
                    ]
                )
                ci_clause = " (95% CI [{{metric:ci_lower}}, {{metric:ci_upper}}])"
            df_clause = ""
            if _run_has_scalar_metric(run, "dark_figure_estimate"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="dark_figure",
                        analytical_run_id=run.id,
                        metric_name="dark_figure_estimate",
                    )
                )
                df_clause = ", implying an unobserved dark figure of {{metric:dark_figure}}"
            text_l0 = (
                f"HRDAG multi-list Poisson log-linear capture-recapture on {ds_title} estimates "
                f"total prevalence = {{{{metric:total_prevalence}}}}{ci_clause}{obs_clause}{df_clause}."
            )
        else:
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="method_family",
                        analytical_run_id=run.id,
                        metric_name="method_family",
                    ),
                    MetricTokenPointer(
                        token_key="panel_rows",
                        dataset_id=ds.id,
                        metric_name="row_count",
                    ),
                ]
            )
            text_l0 = (
                f"HRDAG multiple-systems capture-recapture ({{{{metric:method_family}}}}) on "
                f"{ds_title} evaluates {{{{metric:panel_rows}}}} linked archival list records."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=text_l0,
                metric_tokens=tuple(tokens_l0),
                epistemic_status=badge,
            )
        )

        # L1 Contextual: completeness & model selection
        tokens_l1 = [
            MetricTokenPointer(
                token_key="panel_rows",
                dataset_id=ds.id,
                metric_name="row_count",
            )
        ]
        parts_l1 = []
        if _run_has_scalar_metric(run, "completeness_pct"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="completeness_pct",
                    analytical_run_id=run.id,
                    metric_name="completeness_pct",
                )
            )
            parts_l1.append(
                "Observed archival lists capture an estimated {{metric:completeness_pct}}% of total "
                "events across {{metric:panel_rows}} linked records."
            )
        if _run_has_scalar_metric(run, "selected_model"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="selected_model",
                    analytical_run_id=run.id,
                    metric_name="selected_model",
                )
            )
            parts_l1.append(
                "AICc model selection chose log-linear interaction structure {{metric:selected_model}} "
                "to adjust for list-capture dependence rather than assuming naive list independence."
            )
        if len(parts_l1) > 0:
            segments.append(
                AnchoredTextRun(
                    segment_id=f"{segment_prefix}_context",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=" ".join(parts_l1),
                    metric_tokens=tuple(tokens_l1),
                    epistemic_status=badge,
                )
            )

        # L2 Scholarly
        tokens_l2 = [
            MetricTokenPointer(
                token_key="rung_label",
                analytical_run_id=run.id,
                metric_name="epistemic_rung",
            ),
            MetricTokenPointer(
                token_key="missingness_regime",
                dataset_id=ds.id,
                metric_name="missingness_regime",
            ),
        ]
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    "Dark-figure bounding operates at epistemic rung {{metric:rung_label}} under "
                    f"missingness regime {{{{metric:missingness_regime}}}} (denominator: {ds_denom}); "
                    "wire reprints are collapsed to single provenance chains before list linkage."
                ),
                metric_tokens=tuple(tokens_l2),
                epistemic_status=badge,
            )
        )
        return segments, badge

    if bucket == "EB_SHRINKAGE":
        tokens_l0 = []
        if _run_has_scalar_metric(run, "variance_reduction_pct"):
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="variance_reduction_pct",
                        analytical_run_id=run.id,
                        metric_name="variance_reduction_pct",
                    ),
                    MetricTokenPointer(
                        token_key="crude_rate_variance",
                        analytical_run_id=run.id,
                        metric_name="crude_rate_variance",
                    ),
                    MetricTokenPointer(
                        token_key="shrunk_rate_variance",
                        analytical_run_id=run.id,
                        metric_name="shrunk_rate_variance",
                    ),
                ]
            )
            unit_clause = ""
            if _run_has_scalar_metric(run, "unit_count"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="unit_count",
                        analytical_run_id=run.id,
                        metric_name="unit_count",
                    )
                )
                unit_clause = " across {{metric:unit_count}} small-area units"
            text_l0 = (
                f"Clayton-Kaldor Poisson-Gamma Empirical Bayes shrinkage on {ds_title} reduces "
                f"cross-unit rate variance by {{{{metric:variance_reduction_pct}}}}% (from crude "
                f"variance {{{{metric:crude_rate_variance}}}} to posterior variance "
                f"{{{{metric:shrunk_rate_variance}}}}){unit_clause}."
            )
        else:
            first_key = (
                "global_reference_rate"
                if _run_has_scalar_metric(run, "global_reference_rate")
                else "method_family"
            )
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="primary_est",
                        analytical_run_id=run.id,
                        metric_name=first_key,
                    ),
                    MetricTokenPointer(
                        token_key="panel_rows",
                        dataset_id=ds.id,
                        metric_name="row_count",
                    ),
                ]
            )
            text_l0 = (
                f"Clayton-Kaldor Empirical Bayes small-area shrinkage on {ds_title} ({ds_geo}) "
                f"reports {first_key} = {{{{metric:primary_est}}}} across {{{{metric:panel_rows}}}} "
                "panel rows."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=text_l0,
                metric_tokens=tuple(tokens_l0),
                epistemic_status=badge,
            )
        )

        tokens_l1 = [
            MetricTokenPointer(
                token_key="panel_rows",
                dataset_id=ds.id,
                metric_name="row_count",
            )
        ]
        prior_clause = ""
        if _run_has_scalar_metric(run, "prior_rate_alpha") and _run_has_scalar_metric(
            run, "prior_shape_beta"
        ):
            tokens_l1.extend(
                [
                    MetricTokenPointer(
                        token_key="prior_alpha",
                        analytical_run_id=run.id,
                        metric_name="prior_rate_alpha",
                    ),
                    MetricTokenPointer(
                        token_key="prior_beta",
                        analytical_run_id=run.id,
                        metric_name="prior_shape_beta",
                    ),
                ]
            )
            prior_clause = (
                " Empirical Gamma prior parameters (alpha = {{metric:prior_alpha}}, "
                "beta = {{metric:prior_beta}}) pull noisy small-denominator jurisdictions toward the "
                "pooled reference rate while preserving high-precision metropolitan estimates."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_context",
                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                template_text=(
                    "Small rural population denominators inflate crude per-capita variance across "
                    "{{metric:panel_rows}} panel rows; Bayesian shrinkage prevents spurious extreme "
                    f"rankings.{prior_clause}"
                ),
                metric_tokens=tuple(tokens_l1),
                epistemic_status=badge,
            )
        )

        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    "Identification is scoped to epistemic rung {{metric:rung_label}} under "
                    f"missingness regime {{{{metric:missingness_regime}}}} (denominator: {ds_denom})."
                ),
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="rung_label",
                        analytical_run_id=run.id,
                        metric_name="epistemic_rung",
                    ),
                    MetricTokenPointer(
                        token_key="missingness_regime",
                        dataset_id=ds.id,
                        metric_name="missingness_regime",
                    ),
                ),
                epistemic_status=badge,
            )
        )
        return segments, badge

    if bucket == "MANSKI_BOUNDS":
        tokens_l0 = []
        lo_key = (
            "lower_bound"
            if _run_has_scalar_metric(run, "lower_bound")
            else ("worst_case.lower_bound" if _run_has_scalar_metric(run, "worst_case.lower_bound") else None)
        )
        hi_key = (
            "upper_bound"
            if _run_has_scalar_metric(run, "upper_bound")
            else ("worst_case.upper_bound" if _run_has_scalar_metric(run, "worst_case.upper_bound") else None)
        )
        if lo_key and hi_key:
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="lower_bound",
                        analytical_run_id=run.id,
                        metric_name=lo_key,
                    ),
                    MetricTokenPointer(
                        token_key="upper_bound",
                        analytical_run_id=run.id,
                        metric_name=hi_key,
                    ),
                ]
            )
            width_clause = ""
            if _run_has_scalar_metric(run, "bound_width"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="bound_width",
                        analytical_run_id=run.id,
                        metric_name="bound_width",
                    )
                )
                width_clause = " (identification width {{metric:bound_width}})"
            p_obs_clause = ""
            if _run_has_scalar_metric(run, "p_observed_pct"):
                tokens_l0.append(
                    MetricTokenPointer(
                        token_key="p_observed_pct",
                        analytical_run_id=run.id,
                        metric_name="p_observed_pct",
                    )
                )
                p_obs_clause = " given {{metric:p_observed_pct}}% complete-coverage observation share"
            text_l0 = (
                f"Nonparametric Charles Manski partial-identification bounds on {ds_title} bracket "
                f"the target parameter inside [{{{{metric:lower_bound}}}}, {{{{metric:upper_bound}}}}]"
                f"{width_clause}{p_obs_clause}; no central point estimate is fabricated inside the "
                "identified set."
            )
        else:
            tokens_l0.extend(
                [
                    MetricTokenPointer(
                        token_key="method_family",
                        analytical_run_id=run.id,
                        metric_name="method_family",
                    ),
                    MetricTokenPointer(
                        token_key="panel_rows",
                        dataset_id=ds.id,
                        metric_name="row_count",
                    ),
                ]
            )
            text_l0 = (
                f"Manski partial-identification bounds ({{{{metric:method_family}}}}) on {ds_title} "
                "bracket the unidentified missing-data region across {{metric:panel_rows}} rows "
                "without drawing a central point line."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=text_l0,
                metric_tokens=tuple(tokens_l0),
                epistemic_status=EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS,
            )
        )

        tokens_l1 = [
            MetricTokenPointer(
                token_key="panel_rows",
                dataset_id=ds.id,
                metric_name="row_count",
            )
        ]
        grid_clause = ""
        if _run_has_scalar_metric(run, "gamma_grid_count"):
            tokens_l1.append(
                MetricTokenPointer(
                    token_key="gamma_grid_count",
                    analytical_run_id=run.id,
                    metric_name="gamma_grid_count",
                )
            )
            grid_clause = (
                " Evaluated across {{metric:gamma_grid_count}} underreporting sensitivity grid "
                "levels (gamma) so readers can inspect how missing-data bounds widen as reporting "
                "completeness falls."
            )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_context",
                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                template_text=(
                    "Ring-0 epistemic grammar enforces `forbid_central_point_line: true` across "
                    f"{{{{metric:panel_rows}}}} panel rows because MNAR underreporting makes point "
                    f"interpolation unidentified.{grid_clause}"
                ),
                metric_tokens=tuple(tokens_l1),
                epistemic_status=EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS,
            )
        )
        segments.append(
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    "Partial identification is scoped to epistemic rung {{metric:rung_label}} under "
                    f"missingness regime {{{{metric:missingness_regime}}}} (denominator: {ds_denom})."
                ),
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="rung_label",
                        analytical_run_id=run.id,
                        metric_name="epistemic_rung",
                    ),
                    MetricTokenPointer(
                        token_key="missingness_regime",
                        dataset_id=ds.id,
                        metric_name="missingness_regime",
                    ),
                ),
                epistemic_status=EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS,
            )
        )
        return segments, EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS

    # Generic fallback for other estimators (e.g. SYNTHETIC_DID, HAWKES_CONTAGION)
    first_est_key = next(
        (
            k
            for k, v in sorted((run.estimates_json or {}).items())
            if isinstance(v, (int, float, str))
            and not isinstance(v, bool)
            and (not isinstance(v, float) or math.isfinite(v))
        ),
        "method_family",
    )
    segments.extend(
        [
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_summary",
                min_disclosure_depth=DisclosureDepth.SUMMARY,
                template_text=(
                    f"Analytical run ({run.method_family}) on {ds_title} reports "
                    f"{first_est_key} = {{{{metric:primary_est}}}} across "
                    "{{metric:panel_rows}} observation row(s)."
                ),
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="primary_est",
                        analytical_run_id=run.id,
                        metric_name=first_est_key,
                    ),
                    MetricTokenPointer(
                        token_key="panel_rows",
                        dataset_id=ds.id,
                        metric_name="row_count",
                    ),
                ),
                epistemic_status=badge,
            ),
            AnchoredTextRun(
                segment_id=f"{segment_prefix}_scholarly",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=(
                    "Identification scoped to epistemic rung {{metric:rung_label}} "
                    "under missingness regime {{metric:missingness_regime}} "
                    f"(denominator: {ds_denom})."
                ),
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="rung_label",
                        analytical_run_id=run.id,
                        metric_name="epistemic_rung",
                    ),
                    MetricTokenPointer(
                        token_key="missingness_regime",
                        dataset_id=ds.id,
                        metric_name="missingness_regime",
                    ),
                ),
                epistemic_status=badge,
            ),
        ]
    )
    return segments, badge


def build_dataset_only_narrative_runs(
    ds: StatisticalDataset,
    *,
    cas: ContentAddressedStore | None,
    segment_prefix: str = "seg_dataset",
) -> tuple[list[AnchoredTextRun], EpistemicBadge]:
    """Build deterministic dataset-first narrative runs when no AnalyticalRun is bound."""
    ds_title = _sanitize_template_prose(ds.title)
    ds_denom = _sanitize_template_prose(ds.denominator_methodology)
    ds_geo = _sanitize_template_prose(ds.geographic_scope)
    pq_metrics = compute_dataset_parquet_metrics(ds, cas)
    badge = EpistemicBadge.CORROBORATED

    tokens_l0: list[MetricTokenPointer] = [
        MetricTokenPointer(token_key="row_count", dataset_id=ds.id, metric_name="row_count"),
        MetricTokenPointer(token_key="column_count", dataset_id=ds.id, metric_name="column_count"),
        MetricTokenPointer(
            token_key="temporal_coverage",
            dataset_id=ds.id,
            metric_name="temporal_coverage_edtf",
        ),
    ]
    extra_l0 = ""
    if "nibrs_2021_coverage_pct" in pq_metrics and "mean_ncvs_fbi_ratio" in pq_metrics:
        tokens_l0.extend(
            [
                MetricTokenPointer(
                    token_key="mean_ncvs_fbi_ratio",
                    dataset_id=ds.id,
                    metric_name="mean_ncvs_fbi_ratio",
                ),
                MetricTokenPointer(
                    token_key="nibrs_2021_coverage_pct",
                    dataset_id=ds.id,
                    metric_name="nibrs_2021_coverage_pct",
                ),
            ]
        )
        extra_l0 = (
            " BJS NCVS household victimization estimates average {{metric:mean_ncvs_fbi_ratio}}x "
            "FBI police-recorded counts, with 2021 NIBRS national coverage dropping to "
            "{{metric:nibrs_2021_coverage_pct}}%."
        )
    elif "mean_state_nibrs_2021_pct" in pq_metrics and "mean_state_nibrs_2024_pct" in pq_metrics:
        tokens_l0.extend(
            [
                MetricTokenPointer(
                    token_key="mean_state_nibrs_2021_pct",
                    dataset_id=ds.id,
                    metric_name="mean_state_nibrs_2021_pct",
                ),
                MetricTokenPointer(
                    token_key="mean_state_nibrs_2024_pct",
                    dataset_id=ds.id,
                    metric_name="mean_state_nibrs_2024_pct",
                ),
            ]
        )
        extra_l0 = (
            " State NIBRS participation averaged {{metric:mean_state_nibrs_2021_pct}}% in 2021 "
            "and {{metric:mean_state_nibrs_2024_pct}}% in 2024."
        )

    segments = [
        AnchoredTextRun(
            segment_id=f"{segment_prefix}_summary",
            min_disclosure_depth=DisclosureDepth.SUMMARY,
            template_text=(
                f"Statistical dataset {ds_title} ({ds_geo}) provides {{{{metric:row_count}}}} "
                "verified CAS Parquet observation rows across {{metric:column_count}} schema columns "
                f"covering EDTF {{{{metric:temporal_coverage}}}}.{extra_l0}"
            ),
            metric_tokens=tuple(tokens_l0),
            epistemic_status=badge,
        ),
        AnchoredTextRun(
            segment_id=f"{segment_prefix}_context",
            min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
            template_text=(
                "Panel missingness is classified as {{metric:missingness_regime}} across "
                "{{metric:measurement_breaks}} documented measurement or taxonomy break(s) "
                f"(denominator: {ds_denom})."
            ),
            metric_tokens=(
                MetricTokenPointer(
                    token_key="missingness_regime",
                    dataset_id=ds.id,
                    metric_name="missingness_regime",
                ),
                MetricTokenPointer(
                    token_key="measurement_breaks",
                    dataset_id=ds.id,
                    metric_name="measurement_break_count",
                ),
            ),
            epistemic_status=badge,
        ),
    ]
    return segments, badge


def populate_run_and_dataset_context(
    session: Session,
    *,
    ctx: ModalityBuildContext,
    ds: StatisticalDataset,
    run: AnalyticalRun | None,
    modality: VisualBlockModality,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
    run_binding_id: str = "analytical_run_estimates",
    primary_block_id: str = "blk_stat_primary",
    segment_prefix: str = "seg_stat",
) -> None:
    """Populate bindings, narrative runs, view blocks, and upstream lineage for a run/dataset plan."""
    if run is not None:
        is_manski = _is_manski_run(run)
        run_segments, badge = build_quantitative_narrative_runs(
            run,
            ds,
            cas=cas,
            segment_prefix=segment_prefix,
        )
        ctx.badge = badge
        ctx.layout_intent = (
            "coordinated_spatial_chronicle"
            if modality == QueryModality.SPATIAL
            else "econometric_identification_workbench"
        )
        ctx.narrative_runs.extend(run_segments)

        run_rows_preview = _extract_analytical_run_rows(run)
        run_cols = (
            tuple(run_rows_preview[0].keys())
            if run_rows_preview
            else ("metric", "estimate", "lower_bound", "upper_bound")
        )
        ctx.bindings.append(
            DataBindingRef(
                binding_id=run_binding_id,
                source_kind="analytical_run_table",
                target_artifact_id=run.id,
                expected_content_sha256=run.canonical_sha256,
                projected_fields=run_cols,
            )
        )

        x_field = run_cols[0]
        if is_manski:
            lo_f = (
                "lower_bound"
                if "lower_bound" in run_cols
                else run_cols[min(1, len(run_cols) - 1)]
            )
            hi_f = "upper_bound" if "upper_bound" in run_cols else run_cols[-1]
            ctx.view_blocks.append(
                GrammarVisualBlock(
                    block_id=primary_block_id,
                    min_disclosure_depth=DisclosureDepth.SUMMARY,
                    modality=modality,
                    title_semantic=f"Partial-Identification Bounds: {run.research_question}",
                    data_binding_id=run_binding_id,
                    mark_intent="manski_bounds_bracket",
                    encodings={
                        "x": ChannelEncoding(
                            field=x_field,
                            semantic_type="nominal_category",
                        ),
                        "y_lower": ChannelEncoding(
                            field=lo_f,
                            semantic_type="quantitative_measure",
                            denominator_note=ds.denominator_methodology,
                        ),
                        "y_upper": ChannelEncoding(
                            field=hi_f,
                            semantic_type="quantitative_measure",
                            denominator_note=ds.denominator_methodology,
                        ),
                    },
                    uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
                    forbid_central_point_line=True,
                )
            )
        else:
            y_field = (
                "estimate" if "estimate" in run_cols else run_cols[min(1, len(run_cols) - 1)]
            )
            mark_intent: Any = (
                "distribution_interval_strip"
                if modality == QueryModality.SPATIAL
                else "did_event_study_coefficients"
            )
            ctx.view_blocks.append(
                GrammarVisualBlock(
                    block_id=primary_block_id,
                    min_disclosure_depth=DisclosureDepth.SUMMARY,
                    modality=modality,
                    title_semantic=(
                        f"Spatial Analytical Estimates: {run.research_question}"
                        if modality == QueryModality.SPATIAL
                        else f"Specification-Conditional Estimates: {run.research_question}"
                    ),
                    data_binding_id=run_binding_id,
                    mark_intent=mark_intent,
                    encodings={
                        "x": ChannelEncoding(
                            field=x_field,
                            semantic_type="nominal_category",
                        ),
                        "y": ChannelEncoding(
                            field=y_field,
                            semantic_type="quantitative_measure",
                            denominator_note=ds.denominator_methodology,
                        ),
                    },
                    uncertainty_semantics=UncertaintySemantics.SAMPLING_CONFIDENCE_INTERVAL,
                )
            )

        ctx.upstream_specs.append(
            ("ANALYTICAL_RUN", run.id, run.ark_id, run.canonical_sha256, "ESTIMATION_RUN")
        )
    else:
        ds_segments, badge = build_dataset_only_narrative_runs(
            ds,
            cas=cas,
            segment_prefix=segment_prefix,
        )
        ctx.badge = badge
        ctx.layout_intent = (
            "coordinated_spatial_chronicle"
            if modality == QueryModality.SPATIAL
            else "econometric_identification_workbench"
        )
        ctx.narrative_runs.extend(ds_segments)

    ds_cols = tuple(list((ds.schema_json or {}).keys())[:6])
    if ds_cols and cas is not None:
        ctx.bindings.append(
            DataBindingRef(
                binding_id="underlying_dataset_panel",
                source_kind="statistical_dataset_version",
                target_artifact_id=ds.id,
                expected_content_sha256=ds.parquet_sha256,
                projected_fields=ds_cols,
            )
        )
        ctx.view_blocks.append(
            GrammarVisualBlock(
                block_id="blk_dataset_series",
                min_disclosure_depth=(
                    DisclosureDepth.SUMMARY if run is None else DisclosureDepth.SCHOLARLY
                ),
                modality=modality,
                title_semantic=f"Underlying Dataset Panel: {ds.title} (v{ds.version})",
                data_binding_id="underlying_dataset_panel",
                mark_intent="regime_annotated_series",
                encodings={
                    "x": ChannelEncoding(
                        field=ds_cols[0],
                        semantic_type="temporal_instant",
                    ),
                    "y": ChannelEncoding(
                        field=ds_cols[min(1, len(ds_cols) - 1)],
                        semantic_type="quantitative_measure",
                        denominator_note=ds.denominator_methodology,
                    ),
                },
                uncertainty_semantics=UncertaintySemantics.NONE,
            )
        )

    ctx.upstream_specs.append(
        ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
    )
    ds_node = session.scalar(
        select(LineageNode).where(
            LineageNode.node_kind == "DATASET",
            LineageNode.object_id == ds.id,
        )
    )
    if ds_node is not None:
        up_edges = session.scalars(
            select(LineageEdge).where(LineageEdge.downstream_node_id == ds_node.id)
        ).all()
        for edge in up_edges:
            up_node = session.get(LineageNode, edge.upstream_node_id)
            if up_node is None or up_node.node_kind != "SOURCE":
                continue
            src = session.get(SourceArtifact, up_node.object_id)
            if src is None:
                continue
            s_ok, _ = _is_source_usable(
                session,
                src,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            if s_ok:
                ctx.upstream_specs.append(
                    ("SOURCE", src.id, src.ark_id, src.content_sha256, "DATASET_SOURCE_PROVENANCE")
                )
