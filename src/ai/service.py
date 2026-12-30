"""Isolated AI analyzer services using google-genai Interactions API + offline fallback."""

from __future__ import annotations

from typing import Any, Protocol

from google import genai

from src.ai.prompts import SYSTEM_INSTRUCTION, build_analysis_prompt
from src.ai.schemas import DailyAIAnalysis, DayClassification
from src.config.logging import get_logger
from src.config.settings import Settings
from src.etl.schemas import DailyMetricsSnapshot

logger = get_logger(__name__)


class AIAnalyzerProtocol(Protocol):
    """Testable interface isolating LLM providers from ETL and reporting."""

    def analyze(self, snapshot: DailyMetricsSnapshot) -> DailyAIAnalysis:
        """Classify the day and generate actionable insights from a validated snapshot."""
        ...


class GeminiAnalyzer:
    """Google Gemini analyzer backed by the official `google-genai` Interactions API."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-helium",
        client: Any | None = None,
    ) -> None:
        self._model = model
        self._client = client if client is not None else genai.Client(api_key=api_key)

    def analyze(self, snapshot: DailyMetricsSnapshot) -> DailyAIAnalysis:
        prompt = build_analysis_prompt(snapshot)
        interaction = self._client.interactions.create(
            model=self._model,
            system_instruction=SYSTEM_INSTRUCTION,
            input=prompt,
            store=False,  # Opt-out of server-side storage for health privacy (RNF02)
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": DailyAIAnalysis.model_json_schema(),
            },
        )
        raw_text: str | None = getattr(interaction, "output_text", None)
        if not raw_text:
            raise ValueError("Gemini API retornou output_text vazio.")

        analysis = DailyAIAnalysis.model_validate_json(raw_text)
        logger.info(
            "Gemini daily analysis completed",
            extra={
                "context": {
                    "model": self._model,
                    "reference_date": snapshot.reference_date.isoformat(),
                    "classification": analysis.day_classification.value,
                }
            },
        )
        return analysis


class RuleBasedFallbackAnalyzer:
    """Deterministic offline analyzer for dry-run / testing when GEMINI_API_KEY is absent."""

    def analyze(self, snapshot: DailyMetricsSnapshot) -> DailyAIAnalysis:
        sleep_cur = snapshot.sleep_hours.current
        sleep_delta = snapshot.sleep_hours.delta_vs_7d or 0.0
        busy_hours = round(snapshot.busy_minutes / 60.0, 1)

        if (sleep_cur is not None and sleep_cur < 6.0) or (
            snapshot.energy_score is not None and snapshot.energy_score <= 2
        ) or (snapshot.soreness_score is not None and snapshot.soreness_score >= 7):
            classification = DayClassification.RECUPERACAO_BAIXA
        elif snapshot.busy_minutes >= 300 and (sleep_delta < -0.3 or snapshot.tasks_pending >= 4):
            classification = DayClassification.SOBRECARGA
        elif (
            (sleep_cur is None or sleep_cur >= 7.0)
            and snapshot.weekly_adherence_pct >= 75.0
            and snapshot.busy_minutes <= 240
        ):
            classification = DayClassification.OTIMO
        else:
            classification = DayClassification.ESTAVEL

        correlations: list[str] = []
        if sleep_cur is not None and snapshot.sleep_hours.rolling_7d_avg is not None:
            correlations.append(
                f"Sono de {sleep_cur:.2f}h frente à média móvel de 7 dias ({snapshot.sleep_hours.rolling_7d_avg:.2f}h) "
                f"com {snapshot.meetings_count} reunião(ões) ({busy_hours:.1f}h ocupadas) na agenda."
            )
        else:
            correlations.append(
                f"Agenda registra {snapshot.meetings_count} reunião(ões) ({busy_hours:.1f}h ocupadas) "
                f"e {snapshot.tasks_completed} tarefa(s) concluída(s) vs. {snapshot.tasks_pending} pendente(s)."
            )

        if snapshot.weight_kg.current is not None and snapshot.weight_kg.rolling_7d_avg is not None:
            outlier_note = " (oscilação hídrica/outlier sinalizada e filtrada da média)" if snapshot.scale_outlier_detected else ""
            correlations.append(
                f"Peso atual em {snapshot.weight_kg.current:.2f} kg (média 7d: {snapshot.weight_kg.rolling_7d_avg:.2f} kg){outlier_note}."
            )

        correlations.append(
            f"Aderência semanal de treinos em {snapshot.weekly_adherence_pct:.1f}% "
            f"({snapshot.weekly_workouts_completed}/{snapshot.weekly_workout_goal} sessões)."
        )

        actions: list[str] = []
        if snapshot.free_slots:
            best_slot = max(snapshot.free_slots, key=lambda s: s.duration_minutes)
            actions.append(
                f"Aproveitar a janela livre de {best_slot.start}–{best_slot.end} ({best_slot.duration_minutes} min) "
                "para encaixar treino ou caminhada ativa."
            )
        else:
            actions.append("Inserir pausas de mobilidade de 10 minutos entre blocos de trabalho.")

        if classification == DayClassification.RECUPERACAO_BAIXA:
            actions.append("Priorizar intensidade leve/moderada e antecipar o horário de dormir hoje.")
        elif snapshot.tasks_pending == 1:
            actions.append(
                "Fechar a tarefa pendente mais crítica antes do último bloco de reuniões."
            )
        elif snapshot.tasks_pending > 1:
            actions.append(
                f"Fechar as {min(2, snapshot.tasks_pending)} tarefas mais críticas antes do último bloco de reuniões."
            )
        else:
            actions.append("Manter consistência de hidratação e ritmo atual de treinos.")

        if len(actions) < 3:
            actions.append("Registrar nota rápida de energia e recuperação ao final do dia no dashboard.")

        summary_md = (
            f"### Síntese do Dia ({snapshot.reference_date.isoformat()})\n"
            f"- **Classificação:** `{classification.value}` *(modo analítico offline — configure `GEMINI_API_KEY` para síntese via Gemini)*\n"
            f"- **Aderência semanal:** {snapshot.weekly_workouts_completed}/{snapshot.weekly_workout_goal} treinos "
            f"({snapshot.weekly_adherence_pct:.1f}%)\n"
            f"- **Agenda:** {snapshot.meetings_count} reuniões ({busy_hours:.1f}h ocupadas) e "
            f"{len(snapshot.free_slots)} janela(s) livre(s) disponíveis."
        )

        return DailyAIAnalysis(
            day_classification=classification,
            key_correlations=correlations[:5],
            priority_actions=actions[:3],
            executive_summary_md=summary_md,
        )


def create_analyzer(settings: Settings, use_mock: bool = False) -> AIAnalyzerProtocol:
    """Factory selecting GeminiAnalyzer when configured or safe offline fallback."""
    api_key = settings.gemini_api_key_value
    if use_mock or not api_key:
        return RuleBasedFallbackAnalyzer()
    return GeminiAnalyzer(api_key=api_key, model=settings.gemini_model)
