# Personal Health OS

Sistema pessoal *local-first* baseado em IA para consolidar, classificar e analisar dados biométricos e de rotina (Health Connect, smartwatch Haylou e balança Chrome Technology), cruzando métricas de saúde com Google Calendar e Google Tasks.

## Documentação do Projeto
- Especificação técnica (SDD): [specs/health-os-mvp/spec.md](specs/health-os-mvp/spec.md)
- Plano técnico: [specs/health-os-mvp/plan.md](specs/health-os-mvp/plan.md)
- Regras de engenharia: [.agents/rules/health-os.md](.agents/rules/health-os.md)

## Quick Start (Windows 10 — Python 3.14.7 + SQLite, sem Docker)

1. Crie e ative o ambiente virtual com Python 3.14.7:
   ```powershell
   py -V:3.14 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```
2. Copie `.env.example` para `.env` e configure seus caminhos (compatível com Google Drive no Windows):
   ```dotenv
   DATABASE_URL=sqlite:///./data/health_os.db
   INBOX_DIR=G:\Meu Drive\HealthOS\inbox
   PROCESSED_DIR=G:\Meu Drive\HealthOS\processed
   ```
   *(Para migrar ao PostgreSQL no futuro, basta alterar `DATABASE_URL` no `.env` e executar `alembic upgrade head`.)*
3. Aplique as migrações e (opcionalmente) popule dados sintéticos de desenvolvimento:
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\python.exe -m src.database.seed
   ```
4. Execute o pipeline diário em modo simulação (sem envio externo e sem mover arquivos):
   ```powershell
   .\.venv\Scripts\python.exe -m src.reporting.daily_job --dry-run
   ```
5. Inicie o dashboard interativo Streamlit:
   ```powershell
   .\.venv\Scripts\streamlit.exe run src/app/main.py
   ```
6. Execute os testes automatizados:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```
