"""Main Streamlit entry point (`streamlit run src/app/main.py`)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import streamlit as st
from sqlalchemy import Engine

from src.app.components.body_activity import render_body_and_activity
from src.app.components.calendar_productivity import render_calendar_and_productivity
from src.app.components.daily_summary import render_daily_summary
from src.app.components.upload_logs import render_upload_and_logs
from src.config.logging import configure_logging
from src.config.settings import Settings, get_settings
from src.database.engine import create_db_engine, init_db, session_scope
from src.database.repositories import HealthRepository
from src.database.seed import seed_development_data
from src.etl.metrics import build_daily_snapshot, build_timeseries_dataframes
from src.reporting.daily_job import run_daily_pipeline

st.set_page_config(
    page_title="Personal Health OS",
    page_icon="🧬",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def _get_cached_engine(database_url: str) -> Engine:
    engine = create_db_engine(database_url)
    init_db(engine)
    return engine


def _resolve_initial_date(settings: Settings) -> date:
    raw = st.query_params.get("date")
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return datetime.now(settings.tzinfo).date()


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    try:
        engine = _get_cached_engine(settings.database_url)
    except Exception as exc:
        st.error(
            "Não foi possível conectar ao banco de dados configurado em `DATABASE_URL`. "
            "Verifique o caminho do SQLite ou as credenciais do banco no arquivo `.env`."
        )
        st.exception(exc)
        return

    st.title("Personal Health OS")
    st.caption("Sistema pessoal local-first de inteligência biométrica, rotina e agenda.")

    with st.sidebar:
        st.header("Controles")
        initial_date = _resolve_initial_date(settings)
        selected_date = st.date_input("Data de Referência", value=initial_date)
        lookback_days = st.selectbox("Janela dos Gráficos (dias)", options=[7, 14, 21, 30, 60], index=3)

        st.divider()
        dialect_label = engine.dialect.name.upper()
        st.caption(f"Banco ativo: **{dialect_label}**")
        st.caption(f"Modelo IA: **{settings.gemini_model}**")
        st.caption(
            "Gemini API: **Configurada**"
            if settings.gemini_api_key_value
            else "Gemini API: **Modo Offline (sem chave)**"
        )

        st.divider()
        if st.button("Carregar Dados Sintéticos (Seed)", use_container_width=True):
            with st.spinner("Populando 21 dias de dados sintéticos..."):
                seed_development_data(engine=engine, days=21, end_date=selected_date)
                run_daily_pipeline(
                    settings=settings,
                    engine=engine,
                    reference_date=selected_date,
                    dry_run=True,
                    skip_google=True,
                )
            st.success("Dados sintéticos carregados!")
            st.rerun()

    with session_scope(engine) as session:
        repo = HealthRepository(session)
        snapshot = build_daily_snapshot(
            repository=repo,
            reference_date=selected_date,
            settings=settings,
        )
        dataframes = build_timeseries_dataframes(
            repository=repo,
            settings=settings,
            days=lookback_days,
            end_date=selected_date,
        )
        report = repo.get_daily_report(selected_date)
        calendar_history = repo.list_calendar_tasks_daily(
            start_date=selected_date - timedelta(days=lookback_days - 1),
            end_date=selected_date + timedelta(days=3),
        )
        existing_note = repo.get_daily_note(selected_date)
        ingestion_runs = repo.list_ingestion_runs(limit=50)

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Resumo do Dia",
            "Evolução Corporal e Atividade",
            "Agenda & Produtividade",
            "Upload & Logs",
        ]
    )

    with tab1:
        render_daily_summary(
            snapshot=snapshot,
            report=report,
            reference_date=selected_date,
            settings=settings,
            engine=engine,
        )

    with tab2:
        render_body_and_activity(dataframes=dataframes)

    with tab3:
        render_calendar_and_productivity(
            snapshot=snapshot,
            calendar_history=calendar_history,
        )

    with tab4:
        render_upload_and_logs(
            reference_date=selected_date,
            existing_note=existing_note,
            ingestion_runs=ingestion_runs,
            settings=settings,
            engine=engine,
        )


if __name__ == "__main__":
    main()
