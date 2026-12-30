"""View 4: Upload & Logs — Manual CSV/JSON ingestion, daily notes, and structured run logs."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy import Engine

from src.config.settings import Settings
from src.database.engine import session_scope
from src.database.models import DailyNote, IngestionRun
from src.database.repositories import HealthRepository
from src.ingestion.pipeline import IngestionService, list_inbox_files
from src.ingestion.schemas import DataSource


def render_upload_and_logs(
    reference_date: date,
    existing_note: DailyNote | None,
    ingestion_runs: list[IngestionRun],
    settings: Settings,
    engine: Engine,
) -> None:
    """Render inbox sync panel, file uploader, manual daily notes form, and ingestion audit history."""
    st.subheader("Upload de Arquivos, Pasta Monitorada, Notas Diárias & Logs")

    # 0) Monitored Inbox Folder (configured via .env INBOX_DIR / PROCESSED_DIR)
    inbox_exists = settings.inbox_dir.exists()
    pending_files = list_inbox_files(settings.inbox_dir, settings.processed_dir) if inbox_exists else []
    info_col, btn_col = st.columns([2.5, 1.2])
    with info_col:
        st.markdown(
            f"**Pasta Inbox (`INBOX_DIR`):** `{settings.inbox_dir}`  \n"
            f"**Destino Processados (`PROCESSED_DIR`):** `{settings.processed_dir}`"
        )
        if not inbox_exists:
            st.warning(
                "A pasta configurada em `INBOX_DIR` no `.env` ainda não existe ou a unidade não está montada."
            )
        else:
            st.caption(f"Arquivos CSV/JSON pendentes na pasta Inbox: **{len(pending_files)}**")
    with btn_col:
        if st.button(
            "Processar Inbox",
            use_container_width=True,
            disabled=not inbox_exists or len(pending_files) == 0,
        ):
            with session_scope(engine) as session:
                service = IngestionService(
                    repository=HealthRepository(session),
                    timezone=settings.timezone,
                )
                summaries = service.ingest_inbox_dir(
                    inbox_dir=settings.inbox_dir,
                    processed_dir=settings.processed_dir,
                )
            st.success(
                f"Processamento concluído: {len(summaries)} arquivo(s) analisado(s) e movidos para `PROCESSED_DIR`."
            )
            st.rerun()

    st.divider()

    col_upload, col_notes = st.columns(2)

    # 1) Manual CSV/JSON Upload
    with col_upload:
        st.markdown("#### Upload Manual (CSV / JSON)")
        source_option = st.selectbox(
            "Fonte do Arquivo",
            options=["auto", "chrome_scale", "haylou", "health_connect"],
            format_func=lambda x: {
                "auto": "Detectar automaticamente",
                "chrome_scale": "Balança Chrome Technology",
                "haylou": "Smartwatch Haylou",
                "health_connect": "Health Connect",
            }[x],
        )
        uploaded_files = st.file_uploader(
            "Selecione um ou mais arquivos exportados (.csv ou .json)",
            type=["csv", "json"],
            accept_multiple_files=True,
        )
        if uploaded_files and st.button("Processar Arquivos", type="primary"):
            override: DataSource | None = None if source_option == "auto" else source_option  # type: ignore[assignment]
            with session_scope(engine) as session:
                service = IngestionService(
                    repository=HealthRepository(session),
                    timezone=settings.timezone,
                )
                for file_obj in uploaded_files:
                    summary = service.ingest_bytes(
                        content=file_obj.getvalue(),
                        file_name=file_obj.name,
                        source_override=override,
                    )
                    if summary.status == "success":
                        st.success(
                            f"**{summary.file_name}** ({summary.detected_source}): "
                            f"{summary.rows_processed} registro(s) salvos com sucesso."
                        )
                    elif summary.status == "partial":
                        st.warning(
                            f"**{summary.file_name}** ({summary.detected_source}): "
                            f"{summary.rows_processed} salvos, {summary.rows_skipped} linha(s) ignoradas."
                        )
                    else:
                        st.error(
                            f"**{summary.file_name}**: falha na ingestão ({summary.rows_skipped} erro(s))."
                        )
            st.rerun()

    # 2) Daily Subjective Notes Form
    with col_notes:
        st.markdown(f"#### Nota Diária ({reference_date.strftime('%d/%m/%Y')})")
        with st.form("daily_note_form"):
            energy = st.slider(
                "Nível de Energia (1 = muito baixo, 5 = excelente)",
                min_value=1,
                max_value=5,
                value=existing_note.energy_score if existing_note else 4,
            )
            soreness = st.slider(
                "Dor / Fadiga Muscular (0 = nenhuma, 10 = intensa)",
                min_value=0,
                max_value=10,
                value=existing_note.soreness_score if existing_note else 2,
            )
            free_text = st.text_area(
                "Observações livres (humor, qualidade do treino, hidratação, dores)",
                value=existing_note.free_text if existing_note else "",
                height=120,
            )
            submitted = st.form_submit_button("Salvar Nota do Dia", use_container_width=True)
            if submitted:
                with session_scope(engine) as session:
                    HealthRepository(session).upsert_daily_note(
                        note_date=reference_date,
                        energy_score=energy,
                        soreness_score=soreness,
                        free_text=free_text.strip(),
                    )
                st.success("Nota diária salva (idempotente)!")
                st.rerun()

    st.divider()

    # 3) Structured Ingestion Audit Logs
    st.markdown("#### Histórico de Ingestões e Logs Estruturados")
    if not ingestion_runs:
        st.info("Nenhuma ingestão de arquivo registrada até o momento.")
    else:
        log_rows = [
            {
                "Data/Hora": run.processed_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Arquivo": run.file_name,
                "Fonte": run.detected_source,
                "Status": run.status,
                "Processados": run.rows_processed,
                "Ignorados": run.rows_skipped,
                "Erros": "; ".join(
                    f"L{e.get('row_index') or '-'}: {e.get('reason', '')}"
                    for e in (run.error_details_json or [])[:3]
                ),
            }
            for run in ingestion_runs
        ]
        st.dataframe(pd.DataFrame(log_rows), use_container_width=True, hide_index=True)
