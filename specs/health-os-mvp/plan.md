# Plano de Implementação — Personal Health OS (MVP)

## Objetivo

Implementar o MVP do **Personal Health OS**, um sistema pessoal *local-first* para ingestão, padronização e análise de dados biométricos (Health Connect, smartwatch Haylou e balança Chrome Technology) cruzados com Google Calendar e Google Tasks, oferecendo:

1. **Ingestão automatizada e tolerante a falhas** (pasta monitorada `data/inbox/` + upload manual via Streamlit) com detecção automática de fonte e registro de logs estruturados.
2. **Armazenamento relacional idempotente** via SQLAlchemy 2.x + Alembic (SQLite por padrão para execução local imediata, pronto para PostgreSQL via Docker Compose).
3. **Pipeline ETL 100% determinístico** em Python (`pandas` + Pydantic v2) para remoção/flagging de outliers (> 2,5% em < 24h), médias móveis de 7 dias, aderência semanal de treinos, janelas livres da agenda e taxa de conclusão de tarefas.
4. **Camada de IA isolada** usando o SDK oficial `google-genai` (Interactions API + JSON Schema derivado de Pydantic v2), recebendo **exclusivamente** o snapshot determinístico validado e com `store=False` para privacidade.
5. **Dashboard interativo em Streamlit** com 4 visões (Resumo do Dia, Evolução Corporal e Atividade, Agenda & Produtividade, Upload & Logs + notas diárias) e modo de dados *seed* para desenvolvimento.
6. **Relatório diário automatizado** (`python -m src.reporting.daily_job --dry-run` e scheduler APScheduler às `07:00 America/Sao_Paulo`) com despacho configurável para E-mail (SMTP) e Telegram Bot.

---

## Arquitetura e Fluxo de Dados

```mermaid
flowchart TD
    subgraph Fontes["Fontes de Dados"]
        F1["CSV/JSON em data/inbox ou Upload"]
        F2["Google Calendar API (OAuth2)"]
        F3["Google Tasks API (OAuth2)"]
        F4["Notas Diárias (Streamlit)"]
    end

    subgraph Ingestao["1. Ingestão (Adapters Isolados)"]
        P1["SourceDetector + Parsers (health_connect, haylou, chrome_scale)"]
        P2["CalendarProvider / TasksProvider (Protocol + Mock)"]
    end

    subgraph Persistencia["2. Armazenamento (SQLAlchemy 2 + Alembic)"]
        DB[("SQLite local / PostgreSQL Docker<br/>Upserts Idempotentes")]
    end

    subgraph ETL["3. ETL Determinístico (Python/Pandas)"]
        E1["Outlier Balança (>2.5% em <24h)<br/>Média Móvel 7d<br/>Aderência Semanal<br/>Janelas Livres & Taxa de Tarefas"]
        SNAP["DailyMetricsSnapshot (Pydantic v2)"]
    end

    subgraph IA["4. Camada IA (Isolada)"]
        LLM["GeminiAnalyzer (google-genai Interactions API)<br/>store=False + JSON Schema"]
        OUT["DailyAIAnalysis (Pydantic v2)"]
    end

    subgraph Entrega["5. Apresentação & Automação"]
        UI["Dashboard Streamlit (4 Visões + Plotly)"]
        JOB["daily_job (--dry-run / APScheduler 07:00)"]
        DISP["ReportDispatcher (SMTP / Telegram)"]
    end

    F1 --> P1 --> DB
    F2 --> P2 --> DB
    F3 --> P2 --> DB
    F4 --> DB
    DB --> E1 --> SNAP
    SNAP --> LLM --> OUT --> DB
    DB --> UI
    JOB --> P1
    JOB --> P2
    JOB --> E1
    JOB --> LLM
    OUT --> DISP
```

---

## Revisão Necessária do Usuário

> [!WARNING]
> **Divergência de ambiente local (`Python 3.15.3` vs `Python 3.14.7`)**
> O arquivo [RULES.md](file:///c:/Users/gwill/Health-OS/RULES.md) especifica **Python 3.14.7**, porém no ambiente Windows atual apenas **Python 3.15.3** (`pip 26.3`) está instalado no `PATH`. Além disso, `uv`, `docker` e `git` não estão disponíveis no `PATH` desta máquina.
>
> **Impacto:** Pacotes com binários compilados (`pydantic-core`, `pandas`, `pyarrow`/Streamlit) podem não ter *wheels* pré-compilados para Python 3.15 no Windows, o que pode impedir a instalação limpa via `pip`. O ideal é confirmar se devemos trabalhar com Python 3.15.3 (definindo `requires-python = ">=3.14"`) ou se você prefere instalar Python 3.14.7 / `uv` antes da fase de execução.

> [!IMPORTANT]
> **Decisões de Arquitetura Adotadas no Plano**
> 1. **Banco padrão local = SQLite, produção/Linux = PostgreSQL:** Como Docker não está instalado localmente, o `DATABASE_URL` padrão será `sqlite:///./data/health_os.db`, com `docker-compose.yml` completo pronto para PostgreSQL 16 + Streamlit + Scheduler. Os upserts usarão camada de repositório compatível com ambos os dialetos (`sqlite.insert().on_conflict_do_update` e `postgresql.insert().on_conflict_do_update`).
> 2. **Modelo Gemini e Privacidade:** Usaremos o SDK atual `google-genai` (>= 3.8.0) com a `Interactions API` (`client.interactions.create`), modelo padrão configurável `gemini-helium` (rápido e econômico; modelos legados 1.5/2.0/2.5 não serão usados), saída estruturada via `response_format={"type": "text", "mime_type": "application/json", "schema": ...}` e `store=False` para evitar retenção dos dados de saúde nos servidores da API.
> 3. **Tabela adicional de auditoria de ingestão (`ingestion_runs`):** Para atender ao RF05 (aba "Upload & Logs") e ao Critério de Aceite #2 (log estruturado de erros de colunas ausentes/datas divergentes sem quebrar o pipeline), adicionaremos uma tabela `ingestion_runs` ao esquema base.
> 4. **Reorganização dos arquivos `.md` existentes:** O `spec.md` define `.agents/rules/` e `specs/health-os-mvp/`. No plano abaixo, propomos copiar/mover [RULES.md](file:///c:/Users/gwill/Health-OS/RULES.md) para `.agents/rules/health-os.md` (ou manter ambos sincronizados) e [spec.md](file:///c:/Users/gwill/Health-OS/spec.md) para `specs/health-os-mvp/spec.md`.

---

## Perguntas em Aberto

> [!IMPORTANT]
> Antes de iniciarmos a implementação, confirme suas preferências sobre os 4 pontos abaixo:
>
> 1. **Ambiente Python:** Devemos testar a instalação das dependências no **Python 3.15.3** já instalado nesta máquina, ou você prefere instalar o **Python 3.14.7** (conforme `RULES.md`) antes de executarmos o plano?
> 2. **Arquivos de amostra reais:** Você já possui algum arquivo CSV/JSON real exportado do Health Connect, Haylou ou balança Chrome Technology para calibrarmos os nomes exatos de colunas nos parsers, ou devemos construir os parsers com detecção flexível + datasets sintéticos realistas (e fácil extensão via mapeamento de aliases)?
> 3. **Canal principal de relatório diário:** Deseja priorizar **E-mail (SMTP/Gmail)**, **Telegram Bot**, ou já deixarmos **ambos** implementados e selecionáveis via `.env`?
> 4. **Arquivos na raiz (`RULES.md` e `spec.md`):** Prefere **mover** os dois arquivos para `.agents/rules/` e `specs/health-os-mvp/` (seguindo a árvore do `spec.md`) ou **mantê-los** também na raiz?

---

## Mudanças Propostas

Os arquivos estão agrupados por camada lógica, na ordem em que serão construídos e testados.

---

### 1. Fundação, Configuração e Segurança

#### [NEW] `.gitignore`
Ignora explicitamente `.env`, `token.json`, `credentials.json`, `*.db`, `*.sqlite3`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `data/inbox/*` (exceto `.gitkeep`) e logs locais, atendendo a `RULES.md` e RNF02.

#### [NEW] `pyproject.toml`
Configuração de projeto moderno (`hatchling` ou `setuptools`), `requires-python = ">=3.14"`, dependências principais (`pydantic>=2.10`, `pydantic-settings>=2.7`, `sqlalchemy>=2.0`, `alembic>=1.14`, `pandas>=2.2`, `google-genai>=3.8.0`, `streamlit>=1.42`, `plotly>=6.0`, `apscheduler>=3.10`, `google-api-python-client`, `google-auth-oauthlib`, `httpx`), e dependências de dev (`pytest`, `pytest-cov`, `ruff`, `mypy`).

#### [NEW] `.env.example`
Template documentado sem segredos:
- `DATABASE_URL` (padrão `sqlite:///./data/health_os.db`)
- `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-helium`
- `GOOGLE_CREDENTIALS_PATH=credentials.json`, `GOOGLE_TOKEN_PATH=token.json`
- `TIMEZONE=America/Sao_Paulo`, `DAILY_JOB_HOUR=7`, `DAILY_JOB_MINUTE=0`
- `WEEKLY_WORKOUT_GOAL=4`, `WORKDAY_START_HOUR=7`, `WORKDAY_END_HOUR=22`, `MIN_FREE_SLOT_MINUTES=45`
- `DASHBOARD_BASE_URL=http://localhost:8501`
- `REPORT_CHANNEL=none|email|telegram|both`, configs SMTP e Telegram Bot (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`)

#### [NEW] `src/config/settings.py` e `src/config/logging.py`
- `Settings(BaseSettings)` validado via Pydantic v2 com carregamento de `.env`, caminhos tipados (`Path`) e `SecretStr` para chaves/tokens (evitando vazamento acidental em logs ou repr).
- Logger estruturado JSON com filtro de redação de chaves sensíveis e sem logar valores biométricos pessoais em nível `INFO` (RNF02).

#### [NEW] `docker-compose.yml` e `Dockerfile`
Stack leve (< 1 GB RAM em idle conforme RNF04) com 3 serviços: `db` (`postgres:16-alpine`), `dashboard` (Streamlit) e `scheduler` (processo contínuo do APScheduler), compartilhando volume `./data`.

---

### 2. Camada de Banco de Dados e Idempotência (`src/database/`)

#### [NEW] `src/database/models.py`
Models SQLAlchemy 2.0 (`DeclarativeBase`, `Mapped[...]`, `mapped_column`) com chaves únicas explícitas para idempotência (RNF03 / `RULES.md`):

| Tabela | Colunas | Chave Única (Idempotência) |
| :--- | :--- | :--- |
| `body_metrics` | `id`, `recorded_at`, `weight_kg`, `body_fat_pct`, `muscle_mass_kg`, `bmi`, `is_outlier`, `source`, `created_at` | `UniqueConstraint("source", "recorded_at")` |
| `activity_logs` | `id`, `date`, `recorded_at`, `steps`, `active_kcal`, `avg_hr`, `workout_type`, `duration_min`, `source`, `created_at` | `UniqueConstraint("source", "date", "workout_type")` |
| `sleep_logs` | `id`, `date`, `sleep_start`, `sleep_end`, `total_minutes`, `deep_minutes`, `source`, `created_at` | `UniqueConstraint("source", "date", "sleep_start")` |
| `calendar_tasks_daily` | `date` (PK), `meetings_count`, `busy_minutes`, `free_slots_json`, `tasks_completed`, `tasks_pending`, `updated_at` | `date` (PK) |
| `daily_notes` | `date` (PK), `energy_score` (1–5), `soreness_score` (0–10), `free_text`, `updated_at` | `date` (PK) |
| `daily_reports` | `id`, `report_date`, `classification`, `metrics_snapshot_json`, `ai_summary_md`, `ai_payload_json`, `sent_at`, `created_at` | `UniqueConstraint("report_date")` |
| `ingestion_runs` | `id`, `file_name`, `file_hash`, `detected_source`, `status`, `rows_processed`, `rows_skipped`, `error_details_json`, `processed_at` | Índice em `file_hash` + auditoria de execuções |

> **Nota sobre RF01:** A chave composta lógica `(source, metric_type, recorded_at)` é preservada por domínio em cada tabela (`body_metrics` = biometria corporal, `activity_logs` = atividade/treino, `sleep_logs` = sono), garantindo que reprocessar o mesmo arquivo CSV/JSON execute `UPSERT` sem nunca duplicar linhas.

#### [NEW] `src/database/engine.py`, `src/database/repositories.py` e `alembic/`
- `get_engine()` e `get_session()` configuráveis (incluindo SQLite in-memory para testes unitários rápidos).
- `HealthRepository` com métodos idempotentes (`upsert_body_metrics`, `upsert_activity_logs`, `upsert_sleep_logs`, `upsert_calendar_tasks_daily`, `upsert_daily_note`, `upsert_daily_report`, `record_ingestion_run`) que detectam o dialeto (`sqlite` vs `postgresql`) e usam `on_conflict_do_update` nativo.
- Migração inicial Alembic (`alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial_schema.py`).

#### [NEW] `src/database/seed.py`
Gerador determinístico de 21 dias de dados realistas (peso com 1 outlier proposital > 2,5%, bioimpedância, passos, treinos, sono, agenda/tarefas e notas) executável via CLI ou botão na UI para validar imediatamente o dashboard e o `--dry-run`.

---

### 3. Camada de Ingestão e Conectores Externos (`src/ingestion/`)

#### [NEW] `src/ingestion/schemas.py`
Modelos Pydantic v2 normalizados de entrada (`BodyMetricRecord`, `ActivityLogRecord`, `SleepLogRecord`, `CalendarEventRecord`, `TaskRecord`, `IngestionResult` com contadores de sucesso/falha e lista estruturada de erros).

#### [NEW] `src/ingestion/detector.py` e parsers modulares
- `src/ingestion/parsers/base.py`: `BaseParser` (ABC/Protocol) + utilitários compartilhados de normalização de cabeçalhos, parsing resiliente de timestamps (ISO-8601, `dd/MM/yyyy HH:mm`, epoch ms/s) e floats (`78,4` → `78.4`).
- `src/ingestion/parsers/chrome_scale.py`: Parser CSV/JSON para balança Chrome Technology (aliases: `weight`/`peso`, `body_fat`/`gordura`, `muscle`/`musculo`, `bmi`/`imc`, `time`/`date`/`recorded_at`).
- `src/ingestion/parsers/haylou.py`: Parser CSV/JSON para smartwatch Haylou (passos, calorias ativas, FC média, treinos, sono total e sono profundo).
- `src/ingestion/parsers/health_connect.py`: Parser JSON/CSV para exportações do Health Connect (suportando registros heterogêneos por `recordType` / `metric_type`, mapeando para `body_metrics`, `activity_logs` e `sleep_logs`).
- `src/ingestion/detector.py`: Identifica automaticamente a fonte (`health_connect`, `haylou`, `chrome_scale`) pelo conteúdo (chaves JSON ou cabeçalhos CSV) com fallback configurável.
- `src/ingestion/pipeline.py`: `IngestionService` que lê arquivos de `data/inbox/` ou bytes enviados pelo Streamlit, trata colunas ausentes e linhas malformadas sem interromper o lote, persiste via `HealthRepository` e registra o resultado em `ingestion_runs`.

#### [NEW] Conectores Google Isolados (`src/ingestion/google/`)
Seguindo `RULES.md` ("isolados atrás de interfaces/serviços testáveis com mocks"):
- `src/ingestion/google/interfaces.py`: `CalendarProvider(Protocol)` e `TasksProvider(Protocol)`.
- `src/ingestion/google/auth.py`: Gerenciador OAuth 2.0 (`credentials.json` → `token.json`, somente escopos read-only: `calendar.readonly` e `tasks.readonly`).
- `src/ingestion/google/calendar_client.py`: Busca eventos de D-1 até D+3 (`timeMin`/`timeMax` com timezone `America/Sao_Paulo`).
- `src/ingestion/google/tasks_client.py`: Busca tarefas pendentes e concluídas das listas do usuário.
- `src/ingestion/google/mock_clients.py`: Implementações mock determinísticas para testes e desenvolvimento sem credenciais OAuth.

---

### 4. Pipeline ETL Determinístico (`src/etl/`)

Regra absoluta (`RULES.md` + RNF01): **nenhum cálculo aritmético vai para o LLM**.

#### [NEW] `src/etl/schemas.py`
```python
class FreeSlot(BaseModel):
    start: str  # "HH:MM"
    end: str    # "HH:MM"
    duration_minutes: int

class MetricTrend(BaseModel):
    current: float | None
    rolling_7d_avg: float | None
    delta_vs_7d: float | None

class DailyMetricsSnapshot(BaseModel):
    reference_date: date
    weight_kg: MetricTrend
    body_fat_pct: MetricTrend
    steps: MetricTrend
    sleep_hours: MetricTrend
    scale_outlier_detected: bool
    weekly_workouts_completed: int
    weekly_workout_goal: int
    weekly_adherence_pct: float
    meetings_count: int
    busy_minutes: int
    free_slots: list[FreeSlot]
    tasks_completed: int
    tasks_pending: int
    task_completion_rate_pct: float | None
    energy_score: int | None
    soreness_score: int | None
    daily_note_excerpt: str | None
```

#### [NEW] `src/etl/outliers.py`
Detecta medições da balança que variem `> 2,5%` em menos de `24h` em relação à última medição válida (`is_outlier = True`), atualizando a flag no banco e excluindo outliers do cálculo da média móvel de peso/bioimpedância.

#### [NEW] `src/etl/calendar_metrics.py`
Recebe os eventos do dia (e próximos 3 dias), mescla intervalos sobrepostos, calcula `meetings_count`, `busy_minutes` e extrai `free_slots` dentro da janela configurada (padrão `07:00–22:00`, mínimo `45 min`) para sugestão de treino. Calcula taxa de conclusão de tarefas (`tasks_completed / (tasks_completed + tasks_pending)`).

#### [NEW] `src/etl/metrics.py`
Usa `pandas` para:
- Média móvel de 7 dias (`rolling(window=7, min_periods=1)`) para peso (sem outliers), % de gordura, passos e horas de sono.
- Delta absoluto entre valor do dia e média móvel de 7 dias.
- Índice simples de aderência semanal (`treinos_7d / meta_semanal * 100`, com teto configurável ou valor bruto documentado).
- Montagem e validação estrita do `DailyMetricsSnapshot`.

---

### 5. Camada de IA (`src/ai/`)

#### [NEW] `src/ai/schemas.py`
Schema estrito Pydantic v2 exigido pelo RF04:
```python
class DayClassification(str, Enum):
    OTIMO = "otimo"
    ESTAVEL = "estavel"
    SOBRECARGA = "sobrecarga"
    RECUPERACAO_BAIXA = "recuperacao_baixa"

class DailyAIAnalysis(BaseModel):
    day_classification: DayClassification
    key_correlations: list[str] = Field(min_length=1, max_length=5)
    priority_actions: list[str] = Field(min_length=1, max_length=3)
    executive_summary_md: str = Field(min_length=10)
```

#### [NEW] `src/ai/prompts.py`
Prompt de sistema em português deixando explícito que:
- Todos os números fornecidos no JSON já foram calculados deterministicamente e **não devem ser recalculados nem inventados**.
- Não fornecer diagnóstico médico ou prescrição clínica (Out-of-Scope).
- Recomendar no máximo 3 ações práticas, aproveitando as `free_slots` reais da agenda quando pertinente.

#### [NEW] `src/ai/service.py`
- `AIAnalyzerProtocol(Protocol)`: método `analyze(snapshot: DailyMetricsSnapshot) -> DailyAIAnalysis`.
- `GeminiAnalyzer`: utiliza `google-genai` (`client.interactions.create`) com `model=settings.gemini_model` (padrão `gemini-helium`), `store=False`, `system_instruction=...`, `input=snapshot.model_dump_json(indent=2)` e:
  ```python
  response_format={
      "type": "text",
      "mime_type": "application/json",
      "schema": DailyAIAnalysis.model_json_schema(),
  }
  ```
  Valida a saída via `DailyAIAnalysis.model_validate_json(interaction.output_text)`.
- `RuleBasedFallbackAnalyzer`: implementação offline/mock para testes automatizados e execução `--dry-run` quando `GEMINI_API_KEY` não estiver configurada (explicitamente sinalizada no relatório).

---

### 6. Relatórios, Despacho e Scheduler (`src/reporting/`)

#### [NEW] `src/reporting/renderer.py`
Gera versões condensadas em **Markdown** (para CLI/Telegram/armazenamento) e **HTML** (para E-mail), incluindo KPIs vs. média 7d, badge da classificação do dia, correlações, até 3 ações prioritárias e link direto para o dashboard (`{DASHBOARD_BASE_URL}/?date=YYYY-MM-DD`).

#### [NEW] `src/reporting/dispatchers.py`
- `ReportDispatcherProtocol(Protocol)`: método `send(report_date: date, subject: str, markdown_body: str, html_body: str) -> None`.
- `EmailDispatcher` (SMTP com STARTTLS via `smtplib` + `email.message.EmailMessage`).
- `TelegramDispatcher` (chamada `httpx` para `https://api.telegram.org/bot<token>/sendMessage`).
- `ConsoleDispatcher` (usado no modo `--dry-run`).

#### [NEW] `src/reporting/daily_job.py`
Ponto de entrada CLI executável via:
```bash
python -m src.reporting.daily_job --dry-run
```
Opções: `--dry-run`, `--date YYYY-MM-DD`, `--skip-google`, `--use-mock-ai`.
Fluxo idempotente ponta a ponta:
1. Varre `data/inbox/` e ingere novos arquivos.
2. Sincroniza Google Calendar e Tasks (ou ignora/usa mock se configurado).
3. Executa ETL determinístico (`outliers` + `metrics`) e gera `DailyMetricsSnapshot`.
4. Chama `AIAnalyzerProtocol` e obtém `DailyAIAnalysis`.
5. Persiste o relatório via upsert em `daily_reports` (idempotente para a mesma `report_date`).
6. No `--dry-run`, imprime o relatório formatado no terminal sem disparar envio externo e sem marcar `sent_at`; em modo normal, despacha via canal configurado e atualiza `sent_at`.

#### [NEW] `src/reporting/scheduler.py`
Wrapper `APScheduler` (`BlockingScheduler` + `CronTrigger` em `America/Sao_Paulo`, padrão `07:00`) executando `run_daily_pipeline()`.

---

### 7. Dashboard Interativo em Streamlit (`src/app/`)

#### [NEW] `src/app/main.py` e `src/app/components/`
Aplicação limpa e responsiva com seletor de data (lendo query param `?date=YYYY-MM-DD` para suportar o link direto do relatório diário — RF06), botão de carregamento de dados *seed* quando o banco estiver vazio e navegação pelas **4 visões obrigatórias (RF05)**:

1. `src/app/components/daily_summary.py` — **Resumo do Dia**: cards KPI (peso, % gordura, passos, sono, aderência semanal) com delta vs. média móvel de 7 dias, badge colorido da classificação da IA, correlações-chave, lista das 3 ações prioritárias e botão para gerar/atualizar relatório do dia.
2. `src/app/components/body_activity.py` — **Evolução Corporal e Atividade**: gráficos interativos Plotly de peso (destacando outliers em marcador distinto + linha da média móvel 7d), composição corporal (% gordura e massa muscular), horas de sono (total vs. profundo) e passos/treinos.
3. `src/app/components/calendar_productivity.py` — **Agenda & Produtividade**: resumo de reuniões e horas ocupadas, visualização dos `free_slots` sugeridos para treino e indicador/barra de taxa de conclusão de tarefas.
4. `src/app/components/upload_logs.py` — **Upload & Logs**: uploader de arquivos CSV/JSON (passando pelo mesmo `IngestionService`), formulário para registro/edição de notas diárias (`energy_score` 1–5, `soreness_score` 0–10, texto livre) e tabela de histórico de ingestões (`ingestion_runs`) com status e alertas de parsing.

---

### 8. Datasets Sintéticos e Suíte de Testes (`data/samples/` e `tests/`)

#### [NEW] `data/samples/`
Arquivos sintéticos realistas (sem PII) para desenvolvimento e testes:
- `chrome_scale_sample.csv` (incluindo 1 oscilação > 2,5% em < 24h)
- `haylou_activity_sleep_sample.csv`
- `health_connect_export_sample.json`
- `malformed_missing_cols.csv` (para testar resiliência a colunas ausentes e datas inválidas)

#### [NEW] `tests/`
- `tests/test_parsers.py`: detecção automática de fonte, parsing válido das 3 fontes, resiliência a colunas ausentes e datas divergentes (log estruturado sem quebrar pipeline).
- `tests/test_repository_idempotency.py`: reprocessamento do mesmo arquivo e reexecução do job no mesmo dia sem duplicar registros nas tabelas.
- `tests/test_etl.py`: cálculo exato da média móvel de 7 dias, detecção de outlier > 2,5% em < 24h (e exclusão da média), aderência semanal, cálculo de janelas livres da agenda (com reuniões sobrepostas) e taxa de conclusão de tarefas.
- `tests/test_ai_service.py`: validação estrita do schema Pydantic `DailyAIAnalysis`, garantia de que apenas `DailyMetricsSnapshot` é serializado para a chamada mockada da Gemini API, tratamento de `day_classification` inválido.
- `tests/test_daily_job.py`: execução ponta a ponta de `run_daily_pipeline(dry_run=True)` com mocks de Google/Gemini e verificação de saída formatada e ausência de disparo externo.

---

## Plano de Verificação

### Testes Automatizados
Após a implementação, executaremos e validaremos todos os critérios de aceite do `spec.md`:

1. **Suíte completa de testes unitários e de integração (Critérios #1 e #2):**
   ```powershell
   pytest -v
   ```
2. **Checagem estática de tipos e lint (conforme `RULES.md`):**
   ```powershell
   ruff check src tests
   mypy src
   ```
3. **Execução ponta a ponta do job diário em modo dry-run (Critério #4):**
   ```powershell
   python -m src.database.seed
   python -m src.reporting.daily_job --dry-run
   ```
   Verificar que o pipeline executa sem erros, persiste o relatório de forma idempotente (rodar 2x e conferir que continua havendo 1 registro para a data) e imprime o relatório otimizado no console sem envio externo.
4. **Inicialização do Dashboard Streamlit (Critério #3):**
   ```powershell
   streamlit run src/app/main.py --server.headless true
   ```
   Verificar boot limpo sem exceções e renderização das 4 abas (incluindo via subagente de navegador se desejado).

### Verificação Manual (Usuário)
- Navegar pelas 4 abas do dashboard Streamlit no navegador (`http://localhost:8501`).
- Fazer upload de um arquivo CSV/JSON real (ou de `data/samples/`) na aba **Upload & Logs**, conferir o log estruturado e validar que reenviar o mesmo arquivo não duplica registros.
- (Opcional) Preencher `.env` com `GEMINI_API_KEY`, `credentials.json` do Google Cloud e credenciais SMTP/Telegram para testar o fluxo real fora do `--dry-run`.
