"""Pydantic v2 structured output schemas for the AI analysis layer (RF04)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class DayClassification(StrEnum):
    """Allowed daily context classifications per RF04."""

    OTIMO = "otimo"
    ESTAVEL = "estavel"
    SOBRECARGA = "sobrecarga"
    RECUPERACAO_BAIXA = "recuperacao_baixa"


class DailyAIAnalysis(BaseModel):
    """Strict structured response returned by the LLM layer."""

    day_classification: DayClassification = Field(
        description="Classificação geral do estado do dia: otimo, estavel, sobrecarga ou recuperacao_baixa."
    )
    key_correlations: list[str] = Field(
        min_length=1,
        max_length=5,
        description="Correlações objetivas entre sono/atividade/biometria e carga de agenda/tarefas.",
    )
    priority_actions: list[str] = Field(
        min_length=1,
        max_length=3,
        description="Até 3 recomendações práticas e acionáveis para o dia, usando as janelas livres da agenda.",
    )
    executive_summary_md: str = Field(
        min_length=10,
        description="Síntese analítica concisa em Markdown em português do Brasil.",
    )
