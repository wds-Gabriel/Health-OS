"""View 3: Agenda & Produtividade — Daily load, free workout slots, and tasks."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from src.database.models import CalendarTasksDaily
from src.etl.schemas import DailyMetricsSnapshot


def render_calendar_and_productivity(
    snapshot: DailyMetricsSnapshot,
    calendar_history: list[CalendarTasksDaily],
) -> None:
    """Render schedule metrics, free slots for workouts, and task completion."""
    st.subheader("Agenda & Produtividade")

    busy_hours = snapshot.busy_minutes / 60.0
    total_tasks = snapshot.tasks_completed + snapshot.tasks_pending
    rate_str = (
        f"{snapshot.task_completion_rate_pct:.1f}%"
        if snapshot.task_completion_rate_pct is not None
        else "—"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Reuniões Hoje", snapshot.meetings_count)
    k2.metric("Horas Ocupadas", f"{busy_hours:.1f}h")
    k3.metric("Tarefas Concluídas", f"{snapshot.tasks_completed}/{total_tasks}")
    k4.metric("Taxa de Conclusão", rate_str)

    st.divider()

    col_slots, col_chart = st.columns([1, 1.3])

    with col_slots:
        st.markdown("#### Janelas Livres Sugeridas para Treino")
        if not snapshot.free_slots:
            st.info("Nenhuma janela livre cadastrada ou disponível para esta data.")
        else:
            for slot in snapshot.free_slots:
                st.success(
                    f"**{slot.start} – {slot.end}**  •  {slot.duration_minutes} minutos disponíveis"
                )

        if snapshot.upcoming_3d_busy_minutes:
            st.markdown("#### Próximos 3 Dias (Carga Horária)")
            for day_str, mins in sorted(snapshot.upcoming_3d_busy_minutes.items()):
                st.write(f"- **{day_str}**: {mins / 60.0:.1f}h ocupadas ({mins} min)")

    with col_chart:
        st.markdown("#### Histórico de Carga Horária & Tarefas")
        if not calendar_history:
            st.info("Sem histórico sincronizado de agenda/tarefas.")
        else:
            dates = [row.date for row in calendar_history]
            busy_h = [round(row.busy_minutes / 60.0, 2) for row in calendar_history]
            done = [row.tasks_completed for row in calendar_history]
            pending = [row.tasks_pending for row in calendar_history]

            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=dates,
                    y=busy_h,
                    name="Horas Ocupadas",
                    marker_color="#3b82f6",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=dates,
                    y=done,
                    mode="lines+markers",
                    name="Tarefas Concluídas",
                    yaxis="y2",
                    line={"color": "#16a34a", "width": 2},
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=dates,
                    y=pending,
                    mode="lines+markers",
                    name="Tarefas Pendentes",
                    yaxis="y2",
                    line={"color": "#ef4444", "width": 2, "dash": "dot"},
                )
            )
            fig.update_layout(
                height=340,
                margin={"l": 10, "r": 10, "t": 20, "b": 10},
                yaxis={"title": "Horas Ocupadas"},
                yaxis2={
                    "title": "Tarefas",
                    "overlaying": "y",
                    "side": "right",
                    "dtick": 1,
                    "rangemode": "tozero",
                },
                legend={"orientation": "h", "y": -0.2},
            )
            st.plotly_chart(fig, use_container_width=True)
