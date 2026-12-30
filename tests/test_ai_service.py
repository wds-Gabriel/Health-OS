"""Tests for AI layer Pydantic validation, prompt boundary, and mocked Gemini API calls."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from src.ai.schemas import DailyAIAnalysis, DayClassification
from src.ai.service import GeminiAnalyzer, RuleBasedFallbackAnalyzer
from src.etl.schemas import DailyMetricsSnapshot, FreeSlot, MetricTrend


def _sample_snapshot() -> DailyMetricsSnapshot:
    return DailyMetricsSnapshot(
        reference_date=date(2026, 12, 24),
        weight_kg=MetricTrend(current=79.8, rolling_7d_avg=80.1, delta_vs_7d=-0.3),
        body_fat_pct=MetricTrend(current=18.9, rolling_7d_avg=19.1, delta_vs_7d=-0.2),
        steps=MetricTrend(current=10500, rolling_7d_avg=9200, delta_vs_7d=1300),
        sleep_hours=MetricTrend(current=7.5, rolling_7d_avg=7.2, delta_vs_7d=0.3),
        weekly_workouts_completed=4,
        weekly_workout_goal=4,
        weekly_adherence_pct=100.0,
        meetings_count=3,
        busy_minutes=180,
        free_slots=[FreeSlot(start="07:00", end="08:30", duration_minutes=90)],
        tasks_completed=4,
        tasks_pending=1,
        task_completion_rate_pct=80.0,
        energy_score=4,
        soreness_score=2,
    )


def test_daily_ai_analysis_schema_rejects_invalid_classification_and_too_many_actions() -> None:
    with pytest.raises(ValidationError):
        DailyAIAnalysis(
            day_classification="invalido",  # type: ignore[arg-type]
            key_correlations=["Sono bom."],
            priority_actions=["Treinar."],
            executive_summary_md="Resumo executivo válido.",
        )

    with pytest.raises(ValidationError):
        DailyAIAnalysis(
            day_classification=DayClassification.OTIMO,
            key_correlations=["Sono bom."],
            priority_actions=["A1", "A2", "A3", "A4"],  # max 3 per RF04
            executive_summary_md="Resumo executivo válido.",
        )


def test_gemini_analyzer_uses_interactions_api_with_store_false_and_json_schema() -> None:
    captured_kwargs: dict[str, Any] = {}

    class FakeInteractions:
        def create(self, **kwargs: Any) -> Any:
            captured_kwargs.update(kwargs)
            return SimpleNamespace(
                output_text=(
                    '{"day_classification": "otimo", '
                    '"key_correlations": ["Sono de 7.5h acima da média 7d com carga moderada de reuniões."], '
                    '"priority_actions": ["Aproveitar janela 07:00-08:30 para treino de força."], '
                    '"executive_summary_md": "Dia excelente para manter a consistência."}'
                )
            )

    fake_client = SimpleNamespace(interactions=FakeInteractions())
    analyzer = GeminiAnalyzer(api_key="fake-key", model="gemini-helium", client=fake_client)
    result = analyzer.analyze(_sample_snapshot())

    assert result.day_classification == DayClassification.OTIMO
    assert len(result.priority_actions) == 1
    assert captured_kwargs["model"] == "gemini-helium"
    assert captured_kwargs["store"] is False
    assert captured_kwargs["response_format"]["type"] == "text"
    assert captured_kwargs["response_format"]["mime_type"] == "application/json"
    assert "properties" in captured_kwargs["response_format"]["schema"]
    assert '"rolling_7d_avg": 80.1' in captured_kwargs["input"]


def test_rule_based_fallback_analyzer_produces_valid_schema() -> None:
    analyzer = RuleBasedFallbackAnalyzer()
    result = analyzer.analyze(_sample_snapshot())

    assert result.day_classification == DayClassification.OTIMO
    assert 1 <= len(result.key_correlations) <= 5
    assert 1 <= len(result.priority_actions) <= 3
    assert "07:00–08:30" in result.priority_actions[0]
