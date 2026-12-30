# Tasks — Personal Health OS (MVP)

- [x] Instalar Python 3.14.7 e configurar ambiente virtual `.venv`
- [x] Organizar regras em `.agents/rules/health-os.md` e especificação em `specs/health-os-mvp/`
- [x] Configurar `pyproject.toml`, `.gitignore`, `.env.example`, `Dockerfile` e `docker-compose.yml`
- [x] Implementar `src/config/` (Pydantic Settings v2 com SQLite padrão, `INBOX_DIR`/`PROCESSED_DIR` via `pathlib.Path` e JSON logging com redação de segredos)
- [x] Implementar `src/database/` (SQLAlchemy 2.0, upserts idempotentes com `COALESCE`/`MAX` para SQLite/PostgreSQL, Alembic e seed)
- [x] Implementar `src/ingestion/` (scanner recursivo, detector automático, parsers Chrome Scale, Haylou e Health Connect / Health Sync real — Peso, Passos, Energia queimada, Dormir, Atividades + conectores Google isolados e CLI OAuth `src.ingestion.google.auth`)
- [x] Implementar `src/etl/` (outliers > 2,5% em < 24h, médias móveis 7d, aderência semanal, janelas livres da agenda e taxa de tarefas)
- [x] Implementar `src/ai/` (`google-genai` Interactions API com `gemini-helium`, `store=False`, schema Pydantic v2 e fallback offline)
- [x] Implementar `src/reporting/` (renderização Markdown/HTML, SMTP EmailDispatcher, CLI `daily_job --dry-run`, diagnóstico `check_setup`, `APScheduler` e `scripts/install_windows_task.ps1`)
- [x] Implementar `src/app/` (Dashboard Streamlit com 4 visões interativas + Plotly + painel `INBOX_DIR`/`PROCESSED_DIR`)
- [x] Implementar datasets sintéticos (`data/samples/`) e 23 testes automatizados (`tests/`, incluindo Streamlit `AppTest`)
- [x] Validar ao vivo todas as integrações (Health Sync Google Drive, Gemini API, Google Calendar/Tasks, Email SMTP e tarefa diária das 07:00 no Windows 10)
- [x] Gerar consolidado técnico exportável (`docs/relatorio-consolidado-personal-health-os.md` e `.html`) e publicar no GitHub (`wds-Gabriel/Health-OS`)
