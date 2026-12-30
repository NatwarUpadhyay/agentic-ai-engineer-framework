# Architecture

## High-level design

This is the architecture of the code in this repo today. Pure service functions
have no network calls. OpenRouter and Azure AI calls need the user's own keys.

```mermaid
flowchart TB
  subgraph UI[Gradio app.py]
    Home[Home tab]
    RepoTab[Repo analyzer tab]
    AgentTab[ReAct and multi-agent tab]
    NLPTab[NLP, translation, vision, search, safety tabs]
    Toolkit[Claude toolkit tab]
  end
  subgraph Pure[Pure local helpers: no network]
    Arch[architecture_service: Mermaid diagram]
    Security[security_service: masked secret scan]
    Privacy[privacy_service: PII detect and redact]
    Repo[repo_analyzer_service: ZIP parse and summary]
  end
  subgraph Cloud[Services that call external APIs]
    OpenRouter[openrouter_service: retry and shape guard]
    Agentic[agentic_service: memory, tools, ReAct, planner, roles]
    Safety[content_safety_service: Azure Content Safety]
    AzureSvc[openai, language, translator, vision, search]
  end
  subgraph External[External endpoints: user keys required]
    OR[OpenRouter API]
    AzureAI[Azure AI endpoints]
  end
  Home --> Toolkit
  RepoTab --> Repo
  Repo --> Arch
  Repo --> Security
  RepoTab --> Agentic
  Agentic --> OpenRouter --> OR
  NLPTab --> Privacy
  NLPTab --> Safety --> AzureAI
  NLPTab --> AzureSvc --> AzureAI
  Agentic -->|JSON memory file in data folder| Agentic
```

## Module notes

| Module | What it does | Network call |
| --- | --- | --- |
| `services/repo_analyzer_service.py` | Parses a ZIP, skips unsafe paths and binaries, builds a summary, and sends previews to the LLM for analysis. | Only in `analyze_repo` |
| `services/architecture_service.py` | Builds a deterministic Mermaid diagram from the parsed file tree. | No |
| `services/security_service.py` | Finds likely keys and tokens and masks them. Not a guarantee. | No |
| `services/privacy_service.py` | Detects and redacts emails, phones, and Luhn-valid card numbers. | No |
| `services/openrouter_service.py` | Calls OpenRouter, retries 429 and 5xx errors, and reports bad response shapes. | Yes |
| `services/agentic_service.py` | Local JSON memory (dedupe, cap, delete), ReAct loop, multi-agent roles, planner JSON parser. | Yes for LLM steps |
| `services/content_safety_service.py` | Calls Azure AI Content Safety when keys are set. | Yes, when configured |

## Limits

- The architecture diagram is a simple folder and language view, not a full
  dependency graph.
- The secret scan covers a small set of key patterns. It can miss secrets.
- Memory is one local JSON file, capped at 200 facts, with no locking across
  processes.
- No test calls OpenRouter or Azure. Tests mock those calls.
