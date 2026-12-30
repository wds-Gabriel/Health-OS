# Software Design Document (SDD): Personal Health OS

## 1. Visão Geral e Objetivo
Construir um sistema pessoal local-first baseado em IA para consolidar, classificar e analisar dados biométricos e de rotina, cruzando métricas de saúde com compromissos da agenda e lista de tarefas. O sistema deve oferecer um dashboard interativo em Streamlit e disparar diariamente um relatório otimizado de evolução.

### 1.1 Escopo do MVP
- **In-Scope:**
  - Ingestão automatizada (via pasta monitorada, upload manual ou webhook local) de dados exportados do smartphone (Health Connect), smartwatch Haylou e balança Chrome Technology.
  - Integração de leitura com Google Calendar e Google Tasks via API oficial (OAuth 2.0).
  - Pipeline ETL determinístico em Python para limpeza, padronização e cálculo de médias móveis.
  - Camada de IA (LLM) para classificação de contexto diário e geração de síntese analítica.
  - Dashboard web interativo em Streamlit.
  - Rotina agendada (Scheduler) para geração e envio do relatório diário otimizado.
- **Out-of-Scope (v1):**
  - Integração direta via Bluetooth Low Energy (BLE) do computador com a balança ou relógio.
  - Diagnóstico médico ou prescrição clínica automatizada.
  - Aplicativo mobile nativo próprio.

---

## 2. Arquitetura e Stack Tecnológica

### 2.1 Visão de Camadas
1. **Ingestão (Adapters):** Parsers modulares para CSV/JSON (Health Connect / Apps ponte) e conectores OAuth2 para Google Calendar e Google Tasks.
2. **Armazenamento:** PostgreSQL (via Docker) ou SQLite no estágio inicial, acessado via SQLAlchemy + Alembic.
3. **Processamento Determinístico (ETL):** Python (`pandas`, `pydantic`) para deduplicação, remoção de outliers e cálculo de indicadores (ex.: média móvel de 7 dias).
4. **Camada de IA (Análise e Classificação):** Google Gemini API com saída estruturada (JSON Schema / Pydantic) para classificar o estado do dia e redigir o relatório diário.
5. **Apresentação:** Streamlit (`plotly` para séries temporais e visualização de tendências).
6. **Automação e Entrega:** APScheduler ou Cron (Linux) executando o pipeline diário e enviando o resumo via E-mail (SMTP/Gmail API) ou Telegram Bot, acompanhado do link para o dashboard Streamlit.

### 2.2 Estrutura de Diretórios Esperada
health-os/
├── .agents/rules/          # Regras e invariantes para o Antigravity
├── specs/health-os-mvp/    # spec.md, plan.md, tasks.md
├── src/
│   ├── config/             # Variáveis de ambiente e settings (Pydantic)
│   ├── database/           # Models SQLAlchemy, engine e migrations
│   ├── ingestion/          # Parsers (haylou, scale, health_connect) e conectores Google
│   ├── etl/                # Limpeza, deduplicação e métricas determinísticas
│   ├── ai/                 # Prompts, schemas de saída e serviço de análise LLM
│   ├── reporting/          # Gerador de relatório diário e despachante (Email/Telegram)
│   └── app/                # Aplicação Streamlit (pages/, components/)
├── tests/                  # Testes unitários e de integração (pytest)
├── data/inbox/             # Pasta monitorada para novos arquivos CSV/JSON
├── docker-compose.yml
└── pyproject.toml

---

## 3. Requisitos Funcionais (RF)

- **RF01 — Ingestão de Biometria e Atividade:** O sistema deve processar arquivos CSV/JSON depositados em `data/inbox/` ou enviados via interface Streamlit, identificando automaticamente a fonte (`health_connect`, `haylou`, `chrome_scale`) e evitando duplicação por chave composta (`source`, `metric_type`, `recorded_at`).
- **RF02 — Integração com Agenda e Tarefas:** O sistema deve autenticar via OAuth 2.0 (Google Workspace APIs) e sincronizar diariamente:
  - Eventos do dia anterior, dia atual e próximos 3 dias (Google Calendar), calculando total de horas ocupadas e janelas livres para treino.
  - Tarefas pendentes e concluídas (Google Tasks), calculando taxa de conclusão diária.
- **RF03 — Pré-processamento Determinístico:** Antes de qualquer chamada à IA, o módulo ETL deve calcular:
  - Média móvel de 7 dias para peso, % de gordura, passos e horas de sono.
  - Flag de outlier para medições da balança que variem > 2,5% em menos de 24h (oscilação hídrica).
  - Índice simples de aderência semanal (treinos realizados vs. meta).
- **RF04 — Classificação e Síntese por IA:** A camada de IA deve receber exclusivamente os agregados validados (nunca dados brutos sem limpeza) e retornar um JSON estruturado contendo:
  - `day_classification`: (`otimo`, `estavel`, `sobrecarga`, `recuperacao_baixa`).
  - `key_correlations`: cruzamento objetivo entre sono/atividade e carga da agenda/tarefas.
  - `priority_actions`: até 3 recomendações práticas para o dia (ex.: ajuste de horário de treino conforme janelas livres da agenda).
- **RF05 — Dashboard Streamlit:** A interface deve conter no mínimo 4 visões:
  1. **Resumo do Dia:** KPIs atuais vs. média móvel de 7 dias, classificação da IA e recomendações.
  2. **Evolução Corporal e Atividade:** Gráficos interativos (Plotly) de peso, bioimpedância, sono e passos.
  3. **Agenda & Produtividade:** Carga horária do dia, janelas livres sugeridas e status das tarefas.
  4. **Upload & Logs:** Área para upload manual de CSV/JSON e registro de notas livres diárias (humor, energia, dores).
- **RF06 — Relatório Diário Automatizado:** Um job agendado (horário configurável, padrão `07:00` America/Sao_Paulo) deve rodar o ETL, sincronizar Agenda/Tasks, gerar o resumo com IA, persistir o relatório no banco e enviar uma versão condensada (HTML/Markdown) por E-mail ou Telegram com link direto para a aba do dia no Streamlit.

---

## 4. Requisitos Não Funcionais (RNF)

- **RNF01 — Separação Matemática vs. IA:** Todos os cálculos numéricos, médias, deltas e porcentagens devem ser executados em Python (`pandas`/SQL). O LLM é restrito à interpretação, classificação semântica e redação.
- **RNF02 — Privacidade e Segurança:** Credenciais (`credentials.json`, tokens OAuth, API keys) devem residir exclusivamente em `.env` ou diretório gitignored. Nenhum dado pessoal de saúde deve ser exposto em logs públicos.
- **RNF03 — Idempotência:** Reprocessar o mesmo arquivo CSV/JSON ou rodar o job diário duas vezes no mesmo dia não pode duplicar registros no banco nem gerar relatórios inconsistentes.
- **RNF04 — Eficiência de Recursos:** A aplicação completa (banco + Streamlit + scheduler) deve rodar confortavelmente em ambiente Linux local com baixo consumo de RAM (< 1 GB em idle) via Docker Compose ou ambiente virtual Python (`uv`/`venv`).

---

## 5. Modelo de Dados (Esquema Base)

| Tabela | Colunas Principais | Observações |
| :--- | :--- | :--- |
| `body_metrics` | `id`, `recorded_at`, `weight_kg`, `body_fat_pct`, `muscle_mass_kg`, `bmi`, `is_outlier`, `source` | Origem: Balança Chrome Technology / Health Connect |
| `activity_logs` | `id`, `date`, `steps`, `active_kcal`, `avg_hr`, `workout_type`, `duration_min`, `source` | Origem: Smartwatch Haylou / Smartphone |
| `sleep_logs` | `id`, `date`, `sleep_start`, `sleep_end`, `total_minutes`, `deep_minutes`, `source` | Origem: Smartwatch Haylou |
| `calendar_tasks_daily` | `date`, `meetings_count`, `busy_minutes`, `free_slots_json`, `tasks_completed`, `tasks_pending` | Origem: Google Calendar & Google Tasks API |
| `daily_notes` | `date`, `energy_score` (1-5), `soreness_score` (0-10), `free_text` | Input manual no Streamlit |
| `daily_reports` | `id`, `report_date`, `classification`, `metrics_snapshot_json`, `ai_summary_md`, `sent_at` | Histórico de relatórios gerados e enviados |

---

## 6. Critérios de Aceite (Definition of Done do MVP)

1. `pytest` executa com 100% de sucesso para parsers de ingestão (com arquivos de amostra sintéticos), cálculos de média móvel e validação de schema Pydantic da IA.
2. O fluxo de ingestão trata colunas ausentes ou formatos de data divergentes sem quebrar o pipeline, registrando o erro em log estruturado.
3. O dashboard Streamlit inicia sem erros via `streamlit run src/app/main.py`, exibindo dados reais ou seed de desenvolvimento.
4. O script `python -m src.reporting.daily_job --dry-run` executa o pipeline completo ponta a ponta e imprime o relatório otimizado sem disparar o envio externo.