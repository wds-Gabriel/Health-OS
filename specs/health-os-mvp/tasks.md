# Tasks — Personal Health OS (MVP)

- [x] Instalar Python 3.14.7 e configurar ambiente virtual `.venv`
- [x] Organizar regras em `.agents/rules/health-os.md` e especificação em `specs/health-os-mvp/`
- [x] Configurar `pyproject.toml`, `.gitignore`, `.env.example`, `Dockerfile` e `docker-compose.yml`
- [x] Implementar `src/config/` (Pydantic Settings v2 + JSON logging com redação de segredos)
- [x] Implementar `src/database/` (SQLAlchemy 2.0, upserts idempotentes PostgreSQL/SQLite, Alembic e seed)
- [x] Implementar `src/ingestion/` (detector automático, parsers Chrome Scale, Haylou e Health Connect + conectores Google isolados)
- [x] Implementar `src/etl/` (outliers > 2,5% em < 24h, médias móveis 7d, aderência semanal, janelas livres da agenda e taxa de tarefas)
- [x] Implementar `src/ai/` (`google-genai` Interactions API com `store=False`, schema Pydantic v2 e fallback offline)
- [x] Implementar `src/reporting/` (renderização Markdown/HTML, SMTP EmailDispatcher, CLI `daily_job --dry-run` e APScheduler)
- [x] Implementar `src/app/` (Dashboard Streamlit com 4 visões interativas + Plotly)
- [x] Implementar datasets sintéticos (`data/samples/`) e testes (`tests/`)
- [x] Executar `pytest`, `ruff`, `mypy`, `--dry-run` e smoke test do Streamlit
