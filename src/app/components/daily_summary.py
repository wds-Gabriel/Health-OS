"""View 1: Resumo do Dia — KPIs vs. 7-day rolling mean, AI classification, and actions."""

from __future__ import annotations

from datetime import date

import streamlit as st
from sqlalchemy import Engine

from src.ai.schemas import DailyAIAnalysis, DayClassification
from src.config.settings import Settings
from src.database.models import DailyReport
from src.etl.schemas import DailyMetricsSnapshot, MetricTrend
from src.reporting.daily_job import run_daily_pipeline

BADGE_STYLES: dict[str, tuple[str, str, str]] = {
    DayClassification.OTIMO.value: ("Ótimo", "#166534", "#dcfce7"),
    DayClassification.ESTAVEL.value: ("Estável", "#1e40af", "#dbeafe"),
    DayClassification.SOBRECARGA.value: ("Sobrecarga", "#92400e", "#fef3c7"),
    DayClassification.RECUPERACAO_BAIXA.value: ("Recuperação Baixa", "#991b1b", "#fee2e2"),
}


def _metric_display(trend: MetricTrend, unit: str = "", decimals: int = 2) -> tuple[str, str | None]:
    if trend.current is None:
        return "—", None
    value = f"{trend.current:.{decimals}f}{unit}"
    if trend.delta_vs_7d is None or trend.rolling_7d_avg is None:
        return value, None
    sign = "+" if trend.delta_vs_7d > 0 else ""
    delta = f"{sign}{trend.delta_vs_7d:.{decimals}f}{unit} vs 7d"
    return value, delta


def render_daily_summary(
    snapshot: DailyMetricsSnapshot,
    report: DailyReport | None,
    reference_date: date,
    settings: Settings,
    engine: Engine,
) -> None:
    """Render KPI cards, AI classification badge, correlations, and top 3 actions."""
    header_col, action_col = st.columns([2.5, 1.2])
    with header_col:
        st.subheader(f"Resumo do Dia — {reference_date.strftime('%d/%m/%Y')}")
    with action_col:
        if st.button("Atualizar Análise", use_container_width=True, type="primary"):
            with st.spinner("Executando ETL determinístico e análise..."):
                run_daily_pipeline(
                    settings=settings,
                    engine=engine,
                    reference_date=reference_date,
                    dry_run=True,
                    skip_google=not settings.google_token_path.exists(),
                )
            st.success("Relatório atualizado com sucesso!")
            st.rerun()

    # KPI Rows (3 + 2 to prevent ellipsis truncation on narrower viewports)
    r1_c1, r1_c2, r1_c3 = st.columns(3)
    r2_c1, r2_c2, _ = st.columns(3)
    w_val, w_delta = _metric_display(snapshot.weight_kg, " kg", 2)
    bf_val, bf_delta = _metric_display(snapshot.body_fat_pct, "%", 2)
    st_val, st_delta = _metric_display(snapshot.steps, "", 0)
    sl_val, sl_delta = _metric_display(snapshot.sleep_hours, "h", 2)

    r1_c1.metric("Peso", w_val, w_delta, delta_color="inverse")
    r1_c2.metric("Gordura Corporal", bf_val, bf_delta, delta_color="inverse")
    r1_c3.metric("Passos", st_val, st_delta)
    r2_c1.metric("Sono", sl_val, sl_delta)
    r2_c2.metric(
        "Aderência Semanal",
        f"{snapshot.weekly_adherence_pct:.0f}%",
        f"{snapshot.weekly_workouts_completed}/{snapshot.weekly_workout_goal} treinos",
    )

    if snapshot.scale_outlier_detected or snapshot.scale_outliers_last_7d > 0:
        st.warning(
            f"Oscilação hídrica detectada na balança (> {settings.scale_outlier_threshold_pct:.1f}% em < 24h): "
            f"{snapshot.scale_outliers_last_7d} medição(ões) nos últimos 7 dias foram sinalizadas e excluídas da média móvel."
        )

    st.divider()

    # AI Classification & Recommendations
    if report is not None and report.ai_payload_json:
        try:
            analysis = DailyAIAnalysis.model_validate(report.ai_payload_json)
        except Exception:
            analysis = None
    else:
        analysis = None

    if analysis is None:
        st.info(
            "Ainda não há relatório gerado para esta data. Clique em **Gerar / Atualizar Análise** acima "
            "ou execute `python -m src.reporting.daily_job --dry-run`."
        )
        return

    label, fg, bg = BADGE_STYLES.get(
        analysis.day_classification.value,
        (analysis.day_classification.value, "#374151", "#f3f4f6"),
    )
    st.markdown(
        f"<div style='display:inline-block;padding:6px 14px;border-radius:999px;"
        f"font-weight:700;color:{fg};background:{bg};margin-bottom:12px;'>"
        f"Classificação IA: {label} ({analysis.day_classification.value})</div>",
        unsafe_allow_html=True,
    )

    st.markdown(analysis.executive_summary_md)

    left_col, right_col = st.columns(2)
    with left_col:
        st.markdown("#### Correlações-Chave")
        for corr in analysis.key_correlations:
            st.markdown(f"- {corr}")

    with right_col:
        st.markdown("#### Ações Prioritárias para Hoje")
        for idx, action in enumerate(analysis.priority_actions, start=1):
            st.success(f"**{idx}.** {action}")

    with st.expander("Inspecionar Snapshot Determinístico Enviado à IA (JSON)"):
        st.json(snapshot.model_dump(mode="json"))
