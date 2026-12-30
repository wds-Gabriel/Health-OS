"""Markdown and HTML daily report renderers with direct Streamlit dashboard links (RF06)."""

from __future__ import annotations

import html
from datetime import date

from src.ai.schemas import DailyAIAnalysis, DayClassification
from src.etl.schemas import DailyMetricsSnapshot, MetricTrend

CLASSIFICATION_META: dict[DayClassification, tuple[str, str, str]] = {
    DayClassification.OTIMO: ("Ótimo", "#16a34a", "#dcfce7"),
    DayClassification.ESTAVEL: ("Estável", "#2563eb", "#dbeafe"),
    DayClassification.SOBRECARGA: ("Sobrecarga", "#d97706", "#fef3c7"),
    DayClassification.RECUPERACAO_BAIXA: ("Recuperação Baixa", "#dc2626", "#fee2e2"),
}


def build_dashboard_day_url(base_url: str, report_date: date) -> str:
    """Build direct link to the day's tab in the Streamlit dashboard."""
    return f"{base_url.rstrip('/')}/?date={report_date.isoformat()}"


def _fmt_trend(trend: MetricTrend, unit: str = "", decimals: int = 2) -> str:
    if trend.current is None:
        return "—"
    cur = f"{trend.current:.{decimals}f}{unit}"
    if trend.rolling_7d_avg is None:
        return cur
    avg = f"{trend.rolling_7d_avg:.{decimals}f}{unit}"
    delta_str = ""
    if trend.delta_vs_7d is not None:
        sign = "+" if trend.delta_vs_7d > 0 else ""
        delta_str = f" ({sign}{trend.delta_vs_7d:.{decimals}f}{unit})"
    return f"{cur} vs média 7d {avg}{delta_str}"


def render_report_markdown(
    snapshot: DailyMetricsSnapshot,
    analysis: DailyAIAnalysis,
    dashboard_base_url: str,
) -> str:
    """Render a condensed Markdown daily report for console, logs, and storage."""
    label, _, _ = CLASSIFICATION_META[analysis.day_classification]
    day_url = build_dashboard_day_url(dashboard_base_url, snapshot.reference_date)
    busy_h = snapshot.busy_minutes / 60.0
    slots_text = (
        ", ".join(f"{s.start}–{s.end} ({s.duration_minutes}min)" for s in snapshot.free_slots)
        if snapshot.free_slots
        else "Nenhuma janela >= 45 min"
    )
    tasks_rate = (
        f"{snapshot.task_completion_rate_pct:.1f}%"
        if snapshot.task_completion_rate_pct is not None
        else "—"
    )

    correlations_md = "\n".join(f"- {item}" for item in analysis.key_correlations)
    actions_md = "\n".join(f"{idx}. {item}" for idx, item in enumerate(analysis.priority_actions, start=1))

    return (
        f"# Personal Health OS — Relatório Diário ({snapshot.reference_date.isoformat()})\n\n"
        f"**Classificação do Dia:** `{analysis.day_classification.value}` ({label})\n\n"
        f"## Métricas Determinísticas (Hoje vs. Média Móvel 7d)\n"
        f"- **Peso:** {_fmt_trend(snapshot.weight_kg, ' kg', 2)}\n"
        f"- **Gordura Corporal:** {_fmt_trend(snapshot.body_fat_pct, '%', 2)}\n"
        f"- **Passos:** {_fmt_trend(snapshot.steps, '', 0)}\n"
        f"- **Sono:** {_fmt_trend(snapshot.sleep_hours, 'h', 2)}\n"
        f"- **Aderência Semanal:** {snapshot.weekly_workouts_completed}/{snapshot.weekly_workout_goal} "
        f"({snapshot.weekly_adherence_pct:.1f}%)\n"
        f"- **Agenda:** {snapshot.meetings_count} reuniões ({busy_h:.1f}h ocupadas) | Janelas livres: {slots_text}\n"
        f"- **Tarefas:** {snapshot.tasks_completed} concluídas / {snapshot.tasks_pending} pendentes ({tasks_rate})\n\n"
        f"## Síntese Analítica\n"
        f"{analysis.executive_summary_md}\n\n"
        f"## Correlações-Chave\n"
        f"{correlations_md}\n\n"
        f"## Ações Prioritárias para Hoje\n"
        f"{actions_md}\n\n"
        f"---\n"
        f"Abrir no Dashboard: {day_url}\n"
    )


def render_report_html(
    snapshot: DailyMetricsSnapshot,
    analysis: DailyAIAnalysis,
    dashboard_base_url: str,
) -> str:
    """Render a clean, email-client-safe HTML report with inline CSS."""
    label, fg_color, bg_color = CLASSIFICATION_META[analysis.day_classification]
    day_url = build_dashboard_day_url(dashboard_base_url, snapshot.reference_date)
    busy_h = snapshot.busy_minutes / 60.0
    slots_html = (
        ", ".join(
            html.escape(f"{s.start}–{s.end} ({s.duration_minutes} min)")
            for s in snapshot.free_slots
        )
        if snapshot.free_slots
        else "Nenhuma janela livre configurada"
    )
    tasks_rate = (
        f"{snapshot.task_completion_rate_pct:.1f}%"
        if snapshot.task_completion_rate_pct is not None
        else "—"
    )

    correlations_items = "".join(
        f"<li style='margin-bottom:6px;'>{html.escape(c)}</li>" for c in analysis.key_correlations
    )
    actions_items = "".join(
        f"<li style='margin-bottom:8px;'><strong>{html.escape(a)}</strong></li>"
        for a in analysis.priority_actions
    )

    summary_html = html.escape(analysis.executive_summary_md).replace("\n", "<br/>")

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="utf-8" /></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #1f2937; background-color: #f9fafb; padding: 24px;">
  <div style="max-width: 640px; margin: 0 auto; background: #ffffff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 24px;">
    <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #e5e7eb; padding-bottom:16px; margin-bottom:20px;">
      <div>
        <h1 style="margin:0; font-size:20px; color:#111827;">Personal Health OS</h1>
        <p style="margin:4px 0 0; font-size:13px; color:#6b7280;">Relatório Diário • {html.escape(snapshot.reference_date.isoformat())}</p>
      </div>
      <span style="display:inline-block; padding:6px 12px; border-radius:999px; font-size:13px; font-weight:600; color:{fg_color}; background:{bg_color};">
        {html.escape(label)}
      </span>
    </div>

    <h2 style="font-size:15px; color:#111827; margin-top:0;">Indicadores Determinísticos (vs. Média 7d)</h2>
    <table style="width:100%; border-collapse:collapse; font-size:14px; margin-bottom:20px;">
      <tr><td style="padding:6px 0; color:#6b7280;">Peso</td><td style="padding:6px 0; text-align:right; font-weight:600;">{html.escape(_fmt_trend(snapshot.weight_kg, ' kg', 2))}</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Gordura Corporal</td><td style="padding:6px 0; text-align:right; font-weight:600;">{html.escape(_fmt_trend(snapshot.body_fat_pct, '%', 2))}</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Passos</td><td style="padding:6px 0; text-align:right; font-weight:600;">{html.escape(_fmt_trend(snapshot.steps, '', 0))}</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Sono</td><td style="padding:6px 0; text-align:right; font-weight:600;">{html.escape(_fmt_trend(snapshot.sleep_hours, 'h', 2))}</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Aderência Semanal</td><td style="padding:6px 0; text-align:right; font-weight:600;">{snapshot.weekly_workouts_completed}/{snapshot.weekly_workout_goal} ({snapshot.weekly_adherence_pct:.1f}%)</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Agenda</td><td style="padding:6px 0; text-align:right;">{snapshot.meetings_count} reuniões ({busy_h:.1f}h)</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Janelas Livres</td><td style="padding:6px 0; text-align:right;">{slots_html}</td></tr>
      <tr><td style="padding:6px 0; color:#6b7280;">Tarefas</td><td style="padding:6px 0; text-align:right;">{snapshot.tasks_completed} concluídas / {snapshot.tasks_pending} pendentes ({tasks_rate})</td></tr>
    </table>

    <h2 style="font-size:15px; color:#111827;">Síntese Analítica</h2>
    <p style="font-size:14px; line-height:1.6; color:#374151; background:#f8fafc; padding:12px; border-radius:8px;">{summary_html}</p>

    <h2 style="font-size:15px; color:#111827;">Correlações-Chave</h2>
    <ul style="font-size:14px; line-height:1.5; padding-left:20px; color:#374151;">{correlations_items}</ul>

    <h2 style="font-size:15px; color:#111827;">Ações Prioritárias para Hoje</h2>
    <ol style="font-size:14px; line-height:1.5; padding-left:20px; color:#111827;">{actions_items}</ol>

    <div style="margin-top:24px; text-align:center;">
      <a href="{html.escape(day_url)}" style="display:inline-block; background:#111827; color:#ffffff; text-decoration:none; padding:10px 20px; border-radius:8px; font-size:14px; font-weight:600;">
        Abrir Dashboard do Dia
      </a>
    </div>
  </div>
</body>
</html>"""
