"""View 2: Evolução Corporal e Atividade — Interactive Plotly charts."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def render_body_and_activity(dataframes: dict[str, pd.DataFrame]) -> None:
    """Render weight/outliers, bioimpedance, sleep, and steps/workouts charts."""
    st.subheader("Evolução Corporal e Atividade")

    body_df = dataframes["body"]
    steps_df = dataframes["steps_daily"]
    act_df = dataframes["activity"]
    sleep_df = dataframes["sleep"]

    col_left, col_right = st.columns(2)

    # 1) Weight + 7d Rolling Mean + Outliers
    with col_left:
        st.markdown("#### Peso Corporal & Média Móvel 7d")
        if body_df.empty:
            st.info("Sem medições de balança no período selecionado.")
        else:
            valid = body_df[~body_df["is_outlier"]]
            outliers = body_df[body_df["is_outlier"]]

            fig_w = go.Figure()
            fig_w.add_trace(
                go.Scatter(
                    x=valid["recorded_at"],
                    y=valid["weight_kg"],
                    mode="markers+lines",
                    name="Peso (kg)",
                    line={"color": "#2563eb", "width": 2},
                )
            )
            fig_w.add_trace(
                go.Scatter(
                    x=valid["recorded_at"],
                    y=valid["weight_7d_avg"],
                    mode="lines",
                    name="Média Móvel 7d",
                    line={"color": "#16a34a", "width": 3, "dash": "dash"},
                )
            )
            if not outliers.empty:
                fig_w.add_trace(
                    go.Scatter(
                        x=outliers["recorded_at"],
                        y=outliers["weight_kg"],
                        mode="markers",
                        name="Outlier (>2,5% em <24h)",
                        marker={"color": "#dc2626", "size": 11, "symbol": "x"},
                    )
                )
            fig_w.update_layout(
                height=340,
                margin={"l": 10, "r": 10, "t": 20, "b": 10},
                yaxis_title="Peso (kg)",
                legend={"orientation": "h", "y": -0.2},
            )
            st.plotly_chart(fig_w, use_container_width=True)

    # 2) Bioimpedance (% Body Fat & Muscle Mass)
    with col_right:
        st.markdown("#### Bioimpedância (% Gordura & Massa Muscular)")
        if body_df.empty or body_df["body_fat_pct"].dropna().empty:
            st.info("Sem dados de bioimpedância no período selecionado.")
        else:
            valid_bf = body_df[~body_df["is_outlier"]].dropna(subset=["body_fat_pct"])
            fig_bf = go.Figure()
            fig_bf.add_trace(
                go.Scatter(
                    x=valid_bf["recorded_at"],
                    y=valid_bf["body_fat_pct"],
                    mode="lines+markers",
                    name="% Gordura",
                    line={"color": "#d97706", "width": 2},
                )
            )
            if not valid_bf["muscle_mass_kg"].dropna().empty:
                fig_bf.add_trace(
                    go.Scatter(
                        x=valid_bf["recorded_at"],
                        y=valid_bf["muscle_mass_kg"],
                        mode="lines+markers",
                        name="Massa Muscular (kg)",
                        yaxis="y2",
                        line={"color": "#7c3aed", "width": 2},
                    )
                )
            fig_bf.update_layout(
                height=340,
                margin={"l": 10, "r": 10, "t": 20, "b": 10},
                yaxis={"title": "% Gordura"},
                yaxis2={"title": "Massa Muscular (kg)", "overlaying": "y", "side": "right"},
                legend={"orientation": "h", "y": -0.2},
            )
            st.plotly_chart(fig_bf, use_container_width=True)

    col_s1, col_s2 = st.columns(2)

    # 3) Sleep (Total vs Deep + 7d Avg)
    with col_s1:
        st.markdown("#### Sono (Total vs. Profundo)")
        if sleep_df.empty:
            st.info("Sem registros de sono no período selecionado.")
        else:
            fig_sl = go.Figure()
            fig_sl.add_trace(
                go.Bar(
                    x=sleep_df["date"],
                    y=sleep_df["total_hours"],
                    name="Sono Total (h)",
                    marker_color="#6366f1",
                    opacity=0.8,
                )
            )
            if "deep_hours" in sleep_df and not sleep_df["deep_hours"].dropna().empty:
                fig_sl.add_trace(
                    go.Bar(
                        x=sleep_df["date"],
                        y=sleep_df["deep_hours"],
                        name="Sono Profundo (h)",
                        marker_color="#312e81",
                    )
                )
            fig_sl.add_trace(
                go.Scatter(
                    x=sleep_df["date"],
                    y=sleep_df["sleep_7d_avg"],
                    mode="lines",
                    name="Média 7d (h)",
                    line={"color": "#10b981", "width": 3},
                )
            )
            fig_sl.update_layout(
                barmode="overlay",
                height=340,
                margin={"l": 10, "r": 10, "t": 20, "b": 10},
                yaxis_title="Horas",
                legend={"orientation": "h", "y": -0.2},
            )
            st.plotly_chart(fig_sl, use_container_width=True)

    # 4) Steps + 7d Avg
    with col_s2:
        st.markdown("#### Passos Diários & Tendência 7d")
        if steps_df.empty:
            st.info("Sem registros de passos no período selecionado.")
        else:
            fig_st = go.Figure()
            fig_st.add_trace(
                go.Bar(
                    x=steps_df["date"],
                    y=steps_df["steps"],
                    name="Passos",
                    marker_color="#0ea5e9",
                )
            )
            fig_st.add_trace(
                go.Scatter(
                    x=steps_df["date"],
                    y=steps_df["steps_7d_avg"],
                    mode="lines",
                    name="Média 7d",
                    line={"color": "#f59e0b", "width": 3},
                )
            )
            fig_st.update_layout(
                height=340,
                margin={"l": 10, "r": 10, "t": 20, "b": 10},
                yaxis_title="Passos",
                legend={"orientation": "h", "y": -0.2},
            )
            st.plotly_chart(fig_st, use_container_width=True)

    # Workouts table
    if not act_df.empty:
        workouts = act_df[act_df["workout_type"] != "daily_summary"]
        if not workouts.empty:
            st.markdown("#### Sessões de Treino Registradas")
            st.dataframe(
                workouts[["date", "workout_type", "duration_min", "active_kcal", "avg_hr", "source"]]
                .sort_values("date", ascending=False),
                use_container_width=True,
                hide_index=True,
            )
