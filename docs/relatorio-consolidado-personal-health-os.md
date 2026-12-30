# Consolidado Técnico e Arquitetural — Personal Health OS (MVP)

**Data de Consolidação:** 30/12/2026  
**Ambiente Alvo:** Windows 10 (Local-First) • Python 3.14.7 • SQLite (pronto para PostgreSQL)  
**Status:** MVP implementado, integrado ao vivo e validado (`23/23` testes `pytest`, `0` erros `mypy`, `0` erros `ruff`)

---

## 1. Resumo Executivo

O **Personal Health OS** é um sistema pessoal *local-first* baseado em IA projetado para consolidar, limpar e analisar dados biométricos e de rotina — provenientes de exportações via **Health Sync / Health Connect / Google Fit** (smartwatch, balança e smartphone) — cruzando-os diariamente com compromissos do **Google Calendar** e listas do **Google Tasks**.

Todo o sistema foi construído seguindo cinco invariantes rígidas de engenharia (definidas em `.agents/rules/health-os.md`):
1. **Python 3.14.7**, tipagem estrita (`type hints`) e validação de contratos com **Pydantic v2**.
2. **Separação absoluta entre Matemática e IA (RNF01):** nenhum cálculo aritmético, média móvel, detecção de outlier ou agregação de agenda é delegado ao LLM; tudo é calculado deterministicamente em Python/`pandas`/SQL e apenas o snapshot JSON validado (`DailyMetricsSnapshot`) é enviado à IA.
3. **Escritas 100% idempotentes no banco de dados (RNF03):** toda persistência usa `UPSERT` (`ON CONFLICT DO UPDATE`) com chaves únicas compostas, permitindo reprocessar arquivos ou rodar o job diário múltiplas vezes sem duplicação.
4. **Isolamento de conectores externos:** Google Calendar, Google Tasks, Gemini API e Email SMTP residem atrás de interfaces (`typing.Protocol`), com mocks determinísticos para testes automatizados offline.
5. **Privacidade e segurança local-first (RNF02):** `.env`, `credentials.json`, `token.json` e bancos locais permanecem fora do versionamento (`.gitignore`), segredos usam `SecretStr` com redação automática em logs JSON e chamadas à Gemini API utilizam `store=False`.

---

## 2. Arquitetura em Camadas e Fluxo de Dados

```mermaid
flowchart TD
    subgraph Fontes["Fontes de Dados Reais"]
        F1["Google Drive (Health Sync)<br/>INBOX_DIR via .env (pathlib.Path)<br/>Peso, Passos, Energia, Dormir, Atividades"]
        F2["Google Calendar API (OAuth 2.0 RO)"]
        F3["Google Tasks API (OAuth 2.0 RO)"]
        F4["Notas Subjetivas (Streamlit UI)"]
    end

    subgraph Ingestao["1. Camada de Ingestão (src/ingestion/)"]
        DET["Detector Automático de Fonte<br/>(health_connect / haylou / chrome_scale)"]
        PAR["Parsers Resilientes (CSV/JSON)<br/>Datas flexíveis, vírgula decimal, bioimpedância 0→None"]
        GCL["CalendarProvider / TasksProvider<br/>(Protocol + Clientes OAuth + Mocks)"]
    end

    subgraph Persistencia["2. Persistência Idempotente (src/database/)"]
        REPO["HealthRepository<br/>UPSERT + COALESCE + MAX"]
        DB[("SQLite Local (data/health_os.db)<br/>SQLAlchemy 2.0 + Alembic<br/>(Pronto para PostgreSQL)")]
    end

    subgraph ETL["3. ETL Determinístico (src/etl/)"]
        OUT["Outliers Balança (>2,5% em <24h)"]
        MET["Médias Móveis 7d (pandas)<br/>Aderência Semanal<br/>Janelas Livres & Taxa de Tarefas"]
        SNAP["DailyMetricsSnapshot (Pydantic v2)"]
    end

    subgraph IA["4. Camada de IA Isolada (src/ai/)"]
        GEM["GeminiAnalyzer (google-genai)<br/>Interactions API • gemini-helium<br/>store=False + JSON Schema"]
        RES["DailyAIAnalysis (Pydantic v2)"]
    end

    subgraph Entrega["5. Apresentação & Automação"]
        UI["Dashboard Streamlit + Plotly (4 Abas)<br/>http://localhost:8501"]
        JOB["CLI daily_job (--dry-run / produção)<br/>Windows Task Scheduler (07:00)"]
        SMTP["EmailDispatcher (SMTP STARTTLS)<br/>HTML + Markdown + Link Direto"]
    end

    F1 --> DET --> PAR --> REPO --> DB
    F2 --> GCL --> REPO
    F3 --> GCL --> REPO
    F4 --> REPO
    DB --> OUT --> MET --> SNAP
    SNAP --> GEM --> RES --> REPO
    DB --> UI
    JOB --> DET
    JOB --> GCL
    JOB --> OUT
    JOB --> GEM
    RES --> SMTP
```

---

## 3. Stack Tecnológica e Detalhamento de Uso

| Camada | Tecnologia / Biblioteca | Como foi utilizada no projeto |
| :--- | :--- | :--- |
| **Runtime & Empacotamento** | **Python 3.14.7**, `.venv`, `pyproject.toml` (`setuptools`) | Instalado via Python Install Manager (`py install 3.14.7`). Dependências principais e de desenvolvimento declaradas em `pyproject.toml` com `requires-python = ">=3.14,<3.15"`. Pacote `tzdata` incluído para suporte completo a `ZoneInfo("America/Sao_Paulo")` no Windows 10. |
| **Configuração & Validação** | **Pydantic v2** (`2.14.4`), **pydantic-settings** (`2.16.4`) | `Settings(BaseSettings)` carrega `.env` com `SecretStr` para chaves/senhas, validação de timezone IANA, normalização automática de URLs PostgreSQL (`postgresql://` → `postgresql+psycopg://`) e normalização de caminhos Windows/Google Drive com espaços e acentos (`pathlib.Path`). Todos os DTOs de ingestão, ETL e IA são validados estritamente por modelos Pydantic v2. |
| **Banco de Dados & Migrações** | **SQLAlchemy 2.0** (`2.1.10`), **Alembic** (`1.20.1`), **SQLite**, **psycopg v3** (`3.3.11`) | ORM tipado (`DeclarativeBase`, `Mapped`, `mapped_column`) com 7 tabelas (`body_metrics`, `activity_logs`, `sleep_logs`, `calendar_tasks_daily`, `daily_notes`, `daily_reports`, `ingestion_runs`). SQLite (`data/health_os.db`) opera como padrão local sem Docker; `HealthRepository` detecta o dialeto em tempo de execução (`sqlite` vs `postgresql`) e executa `ON CONFLICT DO UPDATE` nativo com `COALESCE` (evita sobrescrever campos existentes com `NULL` quando arquivos separados de `Passos` e `Energia queimada` chegam para o mesmo dia) e `CASE` de valor máximo (impede que resumos semanais parciais rebaixem o total diário de passos). |
| **Ingestão de Arquivos** | `pathlib`, `csv`, `json`, `hashlib`, `shutil` | `IngestionService` varre `INBOX_DIR` **recursivamente** (suportando a árvore de subpastas do Health Sync no Google Drive), ignora arquivos binários (`.fit`, `.tcx`) e exclui `PROCESSED_DIR` mesmo quando aninhado dentro de `INBOX_DIR`. Calcula SHA-256 de cada arquivo, detecta automaticamente a fonte (`health_connect`, `haylou`, `chrome_scale`), trata linhas malformadas isoladamente sem quebrar o lote, registra auditoria em `ingestion_runs` e move arquivos processados para `PROCESSED_DIR` preservando subpastas e evitando colisões de nome via sufixo timestamp. |
| **ETL Determinístico** | **pandas** (`3.1.2`) | Executa 100% da matemática fora do LLM: detecção de outliers na balança (`> 2,5%` em `< 24h` em relação à última medição válida, excluindo outliers das médias), médias móveis de 7 dias (`rolling(window=7, min_periods=1).mean()`) e deltas para peso, % gordura, passos e sono, cálculo de aderência semanal de treinos (`sessões_7d / meta`), merge de intervalos sobrepostos de reuniões no calendário, extração de janelas livres (`free_slots` >= 45 min entre `07:00` e `22:00`) e taxa de conclusão de tarefas. |
| **Camada de IA** | **Google GenAI SDK** (`google-genai 3.12.0` — **Interactions API**) | `GeminiAnalyzer` utiliza o SDK oficial moderno (`client.interactions.create`) com o modelo **`gemini-helium`**, `store=False` (opt-out de retenção em nuvem por privacidade de saúde) e saída estruturada via `response_format={"type": "text", "mime_type": "application/json", "schema": DailyAIAnalysis.model_json_schema()}`. A resposta é validada por `DailyAIAnalysis.model_validate_json(...)` restringindo `day_classification` a `{otimo, estavel, sobrecarga, recuperacao_baixa}` e `priority_actions` a no máximo 3 itens. Inclui `RuleBasedFallbackAnalyzer` para testes e modo offline sem chave. |
| **Google Workspace** | `google-api-python-client`, `google-auth-oauthlib` | Autenticação OAuth 2.0 Desktop com escopos exclusivamente **read-only** (`calendar.readonly` e `tasks.readonly`), fluxo interativo via `python -m src.ingestion.google.auth` salvando `token.json` localmente (gitignored). Sincroniza eventos de `D-1` até `D+3` (Calendar) e tarefas pendentes/concluídas (Tasks) atrás de `CalendarProvider` e `TasksProvider`. |
| **Dashboard Interativo** | **Streamlit** (`1.69.0`), **Plotly** (`7.3.0`) | Interface web local (`http://localhost:8501`) com suporte ao query param `?date=YYYY-MM-DD` (vindo do link do relatório por e-mail) e 4 visões completas: **Resumo do Dia**, **Evolução Corporal e Atividade** (gráficos interativos Plotly com linha de média móvel 7d e marcadores em `X` vermelho para outliers), **Agenda & Produtividade** e **Upload & Logs** (monitoramento de `INBOX_DIR`/`PROCESSED_DIR`, upload manual, notas diárias e histórico estruturado de ingestões). |
| **Relatórios & E-mail** | `smtplib`, `email.message.EmailMessage`, `httpx` | Renderização de relatório condensado em **Markdown** e **HTML inline** (compatível com clientes de e-mail como ProtonMail/Gmail) com badge colorido de classificação, tabela de KPIs vs. média 7d, correlações, até 3 ações e botão direto para o dashboard do dia. Envio via `EmailDispatcher` (SMTP + STARTTLS, multipart `plain` + `html`), mantendo `TelegramDispatcher` opcional atrás de `ReportDispatcherProtocol`. |
| **Automação & Deploy** | **Windows Task Scheduler (PowerShell)**, **APScheduler** (`3.11.4`), **Docker / Compose** | Para Windows 10 local sem Docker, o script `scripts/install_windows_task.ps1` registrou a tarefa nativa `PersonalHealthOS_DailyReport` todos os dias às **`07:00`** (com `StartWhenAvailable`). O projeto também inclui `src/reporting/scheduler.py` (APScheduler em `America/Sao_Paulo`), `Dockerfile` e `docker-compose.yml` (PostgreSQL 16 + Streamlit + Scheduler) para futura migração a servidor Linux. |
| **Observabilidade & Qualidade** | `logging` (JSON), **pytest** (`9.2.0`), `AppTest`, **mypy** (`2.5.0`), **ruff** (`0.17.8`) | Logging JSON estruturado com filtro automático de redação de chaves/senhas (`SENSITIVE_KEYS`). Suíte com **23 testes automatizados** (parsers, resiliência a erros, idempotência, ETL, schema IA com mock, `daily_job --dry-run`, `EmailDispatcher`, `check_setup` e boot real do Streamlit via `streamlit.testing.v1.AppTest`), `mypy` sem erros em 46 arquivos e `ruff` zerado. |

---

## 4. Modelo de Dados e Garantias de Idempotência

| Tabela | Colunas Principais | Chave Única / Conflito | Estratégia de Merge no UPSERT |
| :--- | :--- | :--- | :--- |
| `body_metrics` | `recorded_at`, `weight_kg`, `body_fat_pct`, `muscle_mass_kg`, `bmi`, `is_outlier`, `source` | `(source, recorded_at)` | Atualiza peso/outlier; `COALESCE` preserva bioimpedância existente se nova entrada vier nula. |
| `activity_logs` | `date`, `steps`, `active_kcal`, `avg_hr`, `workout_type`, `duration_min`, `source` | `(source, date, workout_type)` | `MAX` em `steps` e `active_kcal` (impede rebaixamento por arquivos parciais); `COALESCE` em `avg_hr` e `duration_min`. |
| `sleep_logs` | `date`, `sleep_start`, `sleep_end`, `total_minutes`, `deep_minutes`, `source` | `(source, sleep_start)` | Deduplica automaticamente sessões idênticas exportadas pelo Google Fit e Health Connect; `COALESCE` em `deep_minutes`. |
| `calendar_tasks_daily` | `date` (PK), `meetings_count`, `busy_minutes`, `free_slots_json`, `tasks_completed`, `tasks_pending` | `date` | Substitui o agregado diário de agenda e tarefas (D-1 até D+3) de forma idempotente. |
| `daily_notes` | `date` (PK), `energy_score` (1–5), `soreness_score` (0–10), `free_text` | `date` | Atualiza a nota subjetiva do dia preenchida no Streamlit. |
| `daily_reports` | `report_date`, `classification`, `metrics_snapshot_json`, `ai_summary_md`, `ai_payload_json`, `sent_at` | `report_date` | Atualiza análise e snapshot do dia preservando `sent_at` caso o relatório já tenha sido despachado. |
| `ingestion_runs` | `file_name`, `file_hash`, `detected_source`, `status`, `rows_processed`, `rows_skipped`, `error_details_json` | Histórico auditável (índice em `file_hash`) | Registra cada execução e eventuais erros de parsing para exibição na aba **Upload & Logs**. |

---

## 5. Adaptações Reais Realizadas Sobre os Dados do Health Sync

Durante a integração real com a pasta sincronizada `G:\Meu Drive\Health Sync`, os parsers foram calibrados diretamente sobre os formatos reais exportados pelo app **Health Sync** (Android → Google Drive):

- **Subpastas por categoria:** suporte recursivo a `Health Sync Peso`, `Health Sync Passos`, `Health Sync Energia queimada`, `Health Sync Dormir` e `Health Sync Atividades`, ignorando automaticamente arquivos `.fit` e `.tcx`.
- **Datas com separador de ponto:** suporte nativo a `YYYY.MM.DD HH:MM:SS` (além de ISO-8601 e `dd/MM/yyyy`).
- **Bioimpedância zerada (`"0.0"`):** valores `<= 0` em `% de gordura corporal`, `massa muscular` e `IMC` são normalizados para `None` para evitar rejeição de registros válidos de peso.
- **Sono (`Health Sync Dormir`):** leitura de `Duração em segundos` (convertida para minutos/horas) e `Fase do sono` (suportando tanto sessões consolidadas quanto quebras por estágios `deep`/`profundo`), com deduplicação entre arquivos duplicados do Google Fit e Health Connect.
- **Treinos (`Health Sync Atividades`):** leitura de `Tipo de atividade` (`CYCLING`, `WALKING`, etc.), `Tempo ativo` em segundos → minutos, `Calorias (kcal)` e normalização de `Frequência cardíaca média = 0` para `None`, contabilizando automaticamente na **Aderência Semanal**.

---

## 6. Estrutura Consolidada do Repositório

```text
Health-OS/
├── .agents/rules/health-os.md           # Invariantes de engenharia do projeto
├── specs/health-os-mvp/                 # spec.md, plan.md e tasks.md
├── docs/                                # Documentação consolidada exportável (.md e .html)
├── alembic/                             # Migrações versionadas do banco (0001_initial_schema.py)
├── scripts/install_windows_task.ps1     # Registro da tarefa diária das 07:00 no Windows 10
├── data/
│   ├── samples/                         # Datasets sintéticos (incluindo CSV malformado)
│   └── health_os.db                     # Banco SQLite local (gitignored)
├── src/
│   ├── config/                          # settings.py (Pydantic v2) e logging.py (JSON + redação)
│   ├── database/                        # models.py, engine.py, repositories.py, seed.py
│   ├── ingestion/                       # detector.py, pipeline.py, parsers/ e google/ (OAuth)
│   ├── etl/                             # outliers.py, calendar_metrics.py, metrics.py, schemas.py
│   ├── ai/                              # prompts.py, schemas.py, service.py (Gemini Interactions)
│   ├── reporting/                       # renderer.py, dispatchers.py, daily_job.py, check_setup.py, scheduler.py
│   └── app/                             # main.py e components/ (4 abas Streamlit + Plotly)
├── tests/                               # 23 testes automatizados (pytest + Streamlit AppTest)
├── Dockerfile & docker-compose.yml      # Prontos para deploy futuro com PostgreSQL 16
├── pyproject.toml & alembic.ini
├── .env.example & .gitignore            # Proteção de .env, credentials.json e token.json
└── README.md
```

---

## 7. Validação e Critérios de Aceite (Definition of Done)

| Critério / Verificação | Comando Executado | Resultado |
| :--- | :--- | :--- |
| Lint estático | `.\.venv\Scripts\ruff.exe check src tests` | **0 erros** |
| Checagem estática de tipos | `.\.venv\Scripts\mypy.exe src` | **0 erros** (46 arquivos) |
| Testes unitários, integração e boot do Streamlit | `.\.venv\Scripts\pytest.exe -v` | **23/23 aprovados** |
| Diagnóstico ao vivo das integrações | `.\.venv\Scripts\python.exe -m src.reporting.check_setup --live` | **4/4 `[OK]`** (Inbox, Gemini `gemini-helium`, Google Calendar/Tasks, SMTP) |
| Envio real de e-mail SMTP | `.\.venv\Scripts\python.exe -m src.reporting.check_setup --send-test-email` | **Entregue** via `smtp.gmail.com:587` |
| Pipeline ponta a ponta real (`--dry-run`) | `.\.venv\Scripts\python.exe -m src.reporting.daily_job --dry-run` | **24 CSVs reais** ingeridos, Calendar/Tasks sincronizados, relatório real gerado pelo Gemini |
| Agendamento Windows 10 | `scripts\install_windows_task.ps1` | Tarefa `PersonalHealthOS_DailyReport` ativa diariamente às **`07:00`** |

---

## 8. Guia Rápido de Operação

```powershell
# 1. Iniciar o dashboard interativo (http://localhost:8501)
.\.venv\Scripts\streamlit.exe run src/app/main.py

# 2. Verificar todas as integrações ao vivo
.\.venv\Scripts\python.exe -m src.reporting.check_setup --live

# 3. Rodar o pipeline em modo simulação (não envia e-mail nem move arquivos)
.\.venv\Scripts\python.exe -m src.reporting.daily_job --dry-run

# 4. Rodar o pipeline completo (ingere, move para PROCESSED_DIR, gera análise e envia e-mail)
.\.venv\Scripts\python.exe -m src.reporting.daily_job

# 5. Rodar a suíte completa de testes
.\.venv\Scripts\pytest.exe -v
```

### Migração Futura para PostgreSQL (sem alterar código)
1. Crie o banco `health_os` no PostgreSQL.
2. Atualize `DATABASE_URL=postgresql+psycopg://postgres:SENHA@localhost:5432/health_os` no `.env`.
3. Execute `.\.venv\Scripts\alembic.exe upgrade head`.
