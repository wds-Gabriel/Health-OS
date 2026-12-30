---
trigger: always_on
---

# Regras de Engenharia — Personal Health OS

- Use Python 3.14.7, tipagem estrita (`type hints`) e validação com Pydantic v2.
- Nunca delegue cálculos aritméticos, médias móveis ou agregações ao LLM; implemente-os em Python/SQL e passe apenas o snapshot calculado para a IA.
- Toda escrita no banco de dados deve ser idempotente (upsert ou verificação de chave única).
- Mantenha conectores externos (Google Calendar, Google Tasks, Gemini API, Email/Telegram) isolados atrás de interfaces/serviços testáveis com mocks.
- Nunca versione arquivos `.env`, `token.json` ou `credentials.json`.
