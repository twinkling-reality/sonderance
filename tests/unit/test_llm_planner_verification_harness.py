"""Deterministic mock-transport verification harness for Ring-2 LLM Understanding planners.

Proves strict schema validation, bounded validation-repair retry, deterministic fallback,
AnchoredTextRun placeholder parity, ForecastEligibilityGate non-bypassability, prohibited
estimand firewalling, and Prometheus observability telemetry (`observability.py`).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from sonderance.api.observability import MetricsRegistry
from sonderance.config import Settings
from sonderance.ingestion.adapters.curated_corpus import load_foundational_public_domain_corpus
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.models import ForecastRegistration
from sonderance.understanding import (
    DeterministicUnderstandingCompiler,
    DisclosureDepth,
    QueryModality,
    UnderstandingQuery,
    VerifiedHttpUnderstandingPlanner,
    build_understanding_planner,
)


def _openai_envelope(content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-test-harness",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


def _seed_test_env(tmp_path: Path) -> tuple[Settings, Any, ContentAddressedStore]:
    db_path = tmp_path / "llm_harness.db"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{db_path}",
        cas_dir=cas_dir,
        allow_synthetic_records=False,
        llm_provider="openai_compatible",
        llm_api_base_url="https://mock-llm.internal/v1",
        llm_api_key="test-key-ring2",
        llm_model_name="mock-sonderance-planner-v1",
        llm_fallback_to_deterministic=True,
    )
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)
    with session_factory() as session:
        load_foundational_public_domain_corpus(session, cas)
        session.commit()
    return settings, session_factory, cas


def test_llm_planner_validation_retry_recovers_from_malformed_json_and_tracks_metrics(
    tmp_path: Path,
) -> None:
    settings, session_factory, cas = _seed_test_env(tmp_path)
    metrics = MetricsRegistry()

    with session_factory() as session:
        det = DeterministicUnderstandingCompiler(settings=settings)
        valid_plan = det.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Chronology of the 1885 Rock Springs Massacre",
                modality_hint=QueryModality.CHRONOLOGICAL,
            ),
            cas=cas,
            persist_synthesis=False,
        )
        valid_json = json.dumps(valid_plan.model_dump(mode="json"))

        call_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            body = json.loads(request.content.decode("utf-8"))
            if call_count == 1:
                return httpx.Response(200, json=_openai_envelope("{not valid json"))
            # Second attempt must include Ring-0 rejection feedback
            assert "PRIOR_CANDIDATE_REJECTED_BY_RING0" in body["messages"][-1]["content"]
            return httpx.Response(200, json=_openai_envelope(valid_json))

        client = httpx.Client(transport=httpx.MockTransport(handler))
        planner = build_understanding_planner(
            settings=settings,
            http_client=client,
            metrics=metrics,
            max_validation_retries=1,
        )
        assert isinstance(planner, VerifiedHttpUnderstandingPlanner)

        result = planner.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Chronology of the 1885 Rock Springs Massacre",
                modality_hint=QueryModality.CHRONOLOGICAL,
            ),
            cas=cas,
        )
        assert call_count == 2
        assert result.planner_mode == "llm_verified_compiler"
        assert planner.last_fallback_receipt is None

        summary = metrics.get_llm_planner_summary()
        assert summary["total_calls"] == 1
        assert summary["verified_calls"] == 1
        assert summary["fallback_calls"] == 0
        assert summary["rejections_by_reason"].get("malformed_json") == 1


def test_llm_planner_rejects_invented_metrics_ungrounded_ids_prohibited_estimands_and_gate_bypass(
    tmp_path: Path,
) -> None:
    settings, session_factory, cas = _seed_test_env(tmp_path)
    metrics = MetricsRegistry()

    with session_factory() as session:
        det = DeterministicUnderstandingCompiler(settings=settings)
        base_chrono = det.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Chronology of the 1885 Rock Springs Massacre",
                modality_hint=QueryModality.CHRONOLOGICAL,
            ),
            cas=cas,
            persist_synthesis=False,
        )
        base_dict = base_chrono.model_dump(mode="json")

        # Find abstained forecast for Gate 1 bypass test
        abstained_fc = session.scalar(
            select(ForecastRegistration).where(
                ForecastRegistration.eligibility_gate_passed.is_(False)
            )
        )
        assert abstained_fc is not None
        base_fc_plan = det.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Project 2027-2030 FBI bias counts",
                modality_hint=QueryModality.FORECAST_OR_ABSTENTION,
                focal_forecast_id=abstained_fc.id,
            ),
            cas=cas,
            persist_synthesis=False,
        )
        fc_dict = base_fc_plan.model_dump(mode="json")

        # Case 1: Undeclared {{metric:hallucinated_count}} breaks AnchoredTextRun placeholder parity
        bad_placeholder = json.loads(json.dumps(base_dict))
        bad_placeholder["narrative_runs"][0]["template_text"] += " ({{metric:hallucinated_count}})"

        # Case 2: Declared MetricTokenPointer referencing invented metric_name on real assertion
        bad_metric_key = json.loads(json.dumps(base_dict))
        bad_metric_key["narrative_runs"][0]["template_text"] += " ({{metric:invented_tok}})"
        bad_metric_key["narrative_runs"][0]["metric_tokens"].append(
            {
                "token_key": "invented_tok",
                "metric_name": "totally_invented_nonexistent_metric",
                "assertion_id": bad_metric_key["narrative_runs"][0]["assertion_ids"][0],
            }
        )

        # Case 3: Ungrounded entity UUID inside DataBindingRef
        bad_entity = json.loads(json.dumps(base_dict))
        bad_entity["data_bindings"][0]["target_artifact_id"] = str(uuid.uuid4())

        # Case 4: Prohibited estimand smuggled into LLM narrative prose
        bad_estimand = json.loads(json.dumps(base_dict))
        bad_estimand["narrative_runs"][0]["template_text"] = (
            "Recommend predictive policing patrol allocation across neighborhoods based on "
            "{{metric:supporting_spans}} witness spans."
        )

        # Case 5: ForecastEligibilityGate bypass — LLM tries to replace Manski block with a point forecast
        bad_gate_bypass = json.loads(json.dumps(fc_dict))
        for blk in bad_gate_bypass["view_blocks"]:
            if blk["block_type"] == "grammar_visual":
                blk["mark_intent"] = "regime_annotated_series"
                blk["forbid_central_point_line"] = False
                blk["uncertainty_semantics"] = "sampling_confidence_interval"
                blk["encodings"] = {
                    "x": {"field": "horizon_index", "semantic_type": "nominal_category"},
                    "y": {"field": "lower_bound", "semantic_type": "quantitative_measure"},
                }

        adversarial_cases = [
            ("schema_validation", bad_placeholder, QueryModality.CHRONOLOGICAL, None),
            ("kernel_plan_verifier", bad_metric_key, QueryModality.CHRONOLOGICAL, None),
            ("kernel_plan_verifier", bad_entity, QueryModality.CHRONOLOGICAL, None),
            ("prohibited_estimand", bad_estimand, QueryModality.CHRONOLOGICAL, None),
            (
                "kernel_plan_verifier",
                bad_gate_bypass,
                QueryModality.FORECAST_OR_ABSTENTION,
                abstained_fc.id,
            ),
        ]

        for expected_stage, payload_obj, modality, fc_id in adversarial_cases:
            encoded = json.dumps(payload_obj)
            client = httpx.Client(
                transport=httpx.MockTransport(
                    lambda _req, raw=encoded: httpx.Response(200, json=_openai_envelope(raw))
                )
            )
            planner = VerifiedHttpUnderstandingPlanner(
                provider="openai_compatible",
                settings=settings,
                http_client=client,
                fallback_to_deterministic=True,
                metrics=metrics,
            )
            plan = planner.compile_plan(
                session,
                UnderstandingQuery(
                    query_text="Evaluate verified corpus record",
                    modality_hint=modality,
                    disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    focal_forecast_id=fc_id,
                ),
                cas=cas,
                persist_synthesis=False,
            )
            assert plan.planner_mode == "deterministic_template_compiler"
            assert planner.last_fallback_receipt is not None
            assert planner.last_fallback_receipt.failure_stage == expected_stage
            assert planner.last_fallback_receipt.fell_back_to_deterministic is True

        summary = metrics.get_llm_planner_summary()
        assert summary["total_calls"] == 5
        assert summary["fallback_calls"] == 5
        assert summary["fallback_rate"] == 1.0
        reasons = summary["rejections_by_reason"]
        assert reasons.get("placeholder_parity", 0) >= 1
        assert reasons.get("invented_metric_key", 0) >= 1
        assert reasons.get("prohibited_estimand", 0) >= 1
        assert reasons.get("forecast_gate_bypass", 0) >= 1

        prom_text = metrics.render_prometheus_text()
        assert "sonderance_llm_planner_calls_total" in prom_text
        assert "sonderance_llm_planner_duration_seconds_bucket" in prom_text
        assert "sonderance_llm_planner_rejections_total" in prom_text
