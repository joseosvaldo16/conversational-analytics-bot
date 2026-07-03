# Conversational Analytics Bot

A domain-agnostic analytics bot that uses the Microsoft Bot Framework and Azure OpenAI to translate natural language questions into SQL, run them against a database, and return results as Adaptive Cards. This version is sanitized for public portfolios and uses a neutral retail analytics domain (orders, products, customers, stores).

## Highlights

- OAuth login flow with Bot Framework `OAuthPrompt`.
- LLM-based intent routing (`handle_query`, `chat_with_gpt`, `build_graph`).
- SQL generation + validation in a single pass.
- Adaptive Card formatting with optional chart generation.
- Lightweight filter context mapping (no FAISS/vector stores).

## Flow (Simplified)

```mermaid
flowchart TD
    A[User Activity] --> B["POST /api/messages"]
    B --> C[TeamsBot.on_turn]
    C --> D[AnalyticsDialog.AuthDialog]
    D --> E[OAuthPrompt]
    E --> F{Token?}
    F -->|No| E
    F -->|Yes| G[MainDialog.handle_message_step]
    G --> H{Intent}
    H -->|handle_query| I[handle_query -> run_query]
    H -->|chat_with_gpt| J[chat_with_gpt -> respond]
    H -->|build_graph| K[build_chart_attachment]
    I --> L[SQL exec + validate]
    L --> M[Adaptive Cards + Explanation]
```

## Repo Structure

- `app.py`  
  Aiohttp entry point, adapter wiring, Cosmos state config, routes.
- `config.py`  
  Environment-based config only (no secrets).
- `src/bots/AnalyticsBot.py`  
  Core bot activity handler.
- `src/bots/AuthBot.py`  
  OAuth token response handling.
- `src/bots/TeamsBot.py`  
  Teams-specific behaviors.
- `src/dialogs/AnalyticsDialog.py`  
  Main dialog orchestration and SQL flow.
- `src/utilities/BotUtilities.py`  
  SQL helpers, formatting, charts, blob storage.
- `src/utilities/gpt_prompts.py`  
  Sanitized prompts for retail analytics.
- `src/utilities/AdaptiveCard*.json`  
  Adaptive Card templates.
- `webfiles/`  
  Web Chat client UI.

## Configuration (Environment Variables)

Required:
- `MicrosoftAppId`
- `MicrosoftAppPassword`
- `MicrosoftAppType`
- `MicrosoftAppTenantId`
- `ConnectionName`
- `AZURE_OPENAI_ENDPOINT`
- `AZURE_OPENAI_API_KEY`
- `AZURE_STORAGE_CONNECTION_STRING`
- `COSMOS_DB_ENDPOINT`
- `COSMOS_DB_KEY`
- `COSMOS_DB_CONTAINER`
- `COSMOS_DB_DATABASE`

Optional:
- `COSMOS_DB_KEY_SUFFIX`
- `HOST` (default `0.0.0.0`)
- `PORT` (default `3978`)

## Notes

- This repo is intentionally sanitized. It contains no proprietary data, credentials, or internal endpoints.
- The filter disambiguation flow uses a single LLM pass (no vector store dependency).
- The domain schema is generic and can be swapped for any analytics dataset.
