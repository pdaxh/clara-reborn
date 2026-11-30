# Clara — Independent AI Tutor

Clara is a personal, locally hosted AI tutor built with Python, a custom agent engine, the OpenAI API and a private Model Context Protocol (MCP) server. It is also a hands-on learning project for understanding agents and MCP without high-level orchestration frameworks.

This repository is a clean successor to the original Google ADK-based Clara. The original repository should remain unchanged. All features below are planned unless explicitly marked as implemented.

## Goals

- Help students master academic subjects through structured, personalized learning.
- Understand agent loops, model requests, function calling, MCP clients and servers, and persistent memory under the hood.
- Keep the implementation small, readable, modular and locally runnable.
- Support Swedish and English.

## Educational workflow

1. **Onboarding:** Collect grade level, subject, learning goals, existing knowledge and optional exam date.
2. **Subject research:** Identify curriculum concepts, prerequisites and learning objectives. Distinguish verified source material from model-generated suggestions; do not claim to have researched external sources without actually accessing them.
3. **Study planning:** Organize topics into sequential sections with explicit learning objectives and mastery criteria.
4. **Teaching:** Explain one section at a time using grade-appropriate examples.
5. **Quizzing:** Test understanding through active recall and application.
6. **Assessment:** Evaluate answers, provide feedback and identify knowledge gaps.
7. **Re-teaching:** Explain weak areas differently and reassess before progressing.
8. **Progress tracking:** Save results and resume learning in later sessions.

Clara is designed around mastery learning, scaffolded learning, formative assessment, active recall, personalized pacing and metacognitive support. Educational effectiveness must be evaluated rather than assumed. Subjects may include mathematics, sciences, languages and social studies.

## Architecture

```text
Student / CLI (later: local web UI)
          |
          v
Custom Clara agent engine
          |--- OpenAI API (runtime language model)
          |--- Conversation/session manager
          |--- Learning workflow and state validation
          |
          v
Local MCP client
          | STDIO
          v
Private Clara MCP server
          |--- Tools
          |--- Resources
          |--- Prompts
          v
SQLite / local data
```

Claude is the development partner, not a runtime dependency. OpenAI supplies the runtime model. The MCP server exposes capabilities and does not replace the agent engine. It should remain model-provider independent wherever possible. Compatible clients such as Claude Desktop and MCP Inspector can test the server separately; with STDIO each client normally launches its own server process.

### Agent engine

Implement direct model communication, instructions, conversation context, MCP tool discovery, schema translation, tool argument validation, tool execution and result handling. The agent loop should send input to the model, execute requested tools through MCP, return results with matching call IDs, and repeat until a final answer or an explicit limit is reached. Handle multiple tool calls, errors, timeouts and cancellation. Do not silently retry indefinitely.

### MCP server

Use the official MCP Python SDK (v2, where the former `FastMCP` class is named `MCPServer`) with STDIO transport. No public endpoint is required. Start with a trivial tool before implementing educational capabilities.

Planned tools:

| Tool | Purpose |
|---|---|
| `quick_subject_research` | Analyze available subject material |
| `divide_into_study_sections` | Structure learning sections |
| `save_student_profile` / `get_student_profile` | Persist and retrieve profile |
| `save_study_plan` / `get_study_plan` | Persist and retrieve plans |
| `save_quiz_result` | Record assessment evidence |
| `get_learning_progress` | Retrieve progress |
| `get_knowledge_gaps` | Retrieve weak areas |
| `complete_study_section` | Advance only after validated mastery criteria |

Review the original tool implementations before reusing them; their compatibility is not yet established. Keep pure business logic separate from MCP wrappers.

Potential resources: `clara://student/profile`, `clara://student/progress`, `clara://study/current-plan`, `clara://study/current-section`, `clara://study/knowledge-gaps`.

Potential reusable prompts: `teach_concept`, `generate_quiz`, `assess_understanding`, `reteach_concept`, `summarize_progress`. Prompts and resources are not automatically enforced by every MCP client.

### Learning state

```text
ONBOARDING -> SUBJECT_RESEARCH -> STUDY_PLANNING -> TEACHING
                                                    |
                                                    v
                                              QUIZZING -> ASSESSMENT
                                                    ^          |
                                                    |          | insufficient
                                                    +--- RETEACHING
                                                               
ASSESSMENT -- mastery demonstrated --> NEXT_SECTION / COMPLETED
```

The model may recommend progression, but application logic must validate transitions and recorded assessment evidence. Define mastery criteria per section; do not equate model confidence with demonstrated mastery.

### Memory

Use SQLite for persistent student profiles, study plans, sections, objectives, quiz questions and answers, assessments, knowledge gaps, sessions and progress. Distinguish short-term conversation context, long-term stored information and explicit learning state. No vector database is needed initially.

## Technology stack

| Technology | Purpose |
|---|---|
| Python 3.11+ | Application logic |
| uv | Dependency management |
| OpenAI Python SDK / Responses API | Direct model requests and function calling |
| MCP Python SDK 2.x (`MCPServer`, `Client`) | Local MCP client and server |
| SQLite | Persistence |
| Pydantic | Structured validation when needed |
| python-dotenv | Local configuration |
| pytest / logging | Tests and diagnostics |
| FastAPI | Optional later web backend |

## Proposed project structure

```text
clara-core/
├── main.py
├── core/
│   ├── agent.py
│   ├── llm.py
│   ├── agent_loop.py
│   ├── session.py
│   ├── learning_state.py
│   └── config.py
├── mcp_server/
│   ├── server.py
│   ├── resources.py
│   ├── prompts.py
│   └── tools/
├── mcp_client/
│   └── client.py
├── storage/
│   ├── database.py
│   ├── models.py
│   └── repositories.py
├── prompts/
│   ├── clara_sv.md
│   └── clara_en.md
├── interfaces/
│   └── cli.py
├── data/
├── tests/
├── .env.example
├── .gitignore
├── pyproject.toml
├── README.md
└── CLAUDE.md
```

This is a target structure, not a requirement to create empty modules in advance.

## Current status

Phases 1–4 are implemented (LLM fundamentals, function calling, a standalone MCP server and MCP integration), and Phase 5 is implemented for a fractions pilot (grades 6–9).

- `core/config.py` — validated settings from environment variables and `.env`
- `core/instructions.py` + `prompts/clara_{sv,en}.md` — Clara's tutoring instructions
- `core/llm.py` — async OpenAI Responses API request with timeout and retry limits (`store=False`)
- `core/agent_loop.py` — bounded async agent loop: sends tool definitions, executes requested `function_call`s through a tool executor, returns `function_call_output`s with matching `call_id`, and repeats until a text reply or `CLARA_MAX_TOOL_ITERATIONS` model requests; it does not know that tools come from MCP
- `mcp_client/client.py` — MCP client: starts the server over STDIO (`stdio_client` + `ClientSession`), runs `initialize` and `tools/list`, translates MCP tool schemas to OpenAI function tools (`strict` only when the schema allows it), and executes `tools/call` for discovered tools only; errors, timeouts and invalid arguments become `{"error": ...}` instead of crashing the turn
- `mcp_server/server.py` — standalone MCP server (`MCPServer`, STDIO, built by `create_server()`); it has no knowledge of OpenAI or the agent. It exposes:
  - tools: `fraction_calculator` and the learning flow `save_student_profile`, `get_study_plan`, `start_studying`, `start_quiz`, `submit_answer`, `finish_quiz`, `continue_after_assessment`, `get_learning_progress`
  - resources: `clara://guides/fractions`, `clara://study/current-plan`, `clara://study/current-section`
  - prompt: `teach_concept(concept, grade)`
- `mcp_server/tools/fractions.py` — pure fraction logic used by the MCP server
- `mcp_server/learning/` — pure learning domain logic for the pilot (fractions, grades 6–9): learning states with allowed transitions, a fixed five-section curriculum with mastery criteria (4 of 5 correct), quiz generation and grading in code, and a `LearningSession` that requires recorded quiz evidence before moving on. Each server process holds one in-memory session; nothing is stored
- `core/quiz_flow.py` — the quiz runs in application code: while the state is `QUIZZING`, the student's input goes straight to the server's `submit_answer` (no model call), fixed texts show the verdict and next question, and after the last answer `finish_quiz` and `continue_after_assessment` are called. The result is then given to the model as a developer message so Clara can go through the mistakes. `submit_answer`, `finish_quiz` and `continue_after_assessment` are hidden from the model
- `interfaces/cli.py` + `main.py` — async terminal chat; starts the MCP server once per session and stops it on exit; shows a status line such as `[TEACHING · 2/5 ...]` from `clara://study/current-section`; in-memory history (most recent 20 messages sent per request), input length limit, a visible `[tool: ...]` line per tool call and exit commands (`exit`, `quit`, `avsluta`, Ctrl+C, Ctrl+D)

How a session works:

```text
main.py ──► cli: start MCP server subprocess (STDIO) ──► initialize, tools/list
            per turn: agent loop ──► OpenAI ──► function_call ──► MCP tools/call ──► server
                                 ◄── function_call_output (same call_id) ◄────────────┘
```

Notes and limitations:

- The MCP server's stderr (its logs) is written to `logs/mcp_server.log`, not the chat.
- The server subprocess only inherits a minimal environment (`HOME`, `PATH`, ...), so `OPENAI_API_KEY` is not passed to it.
- Why the quiz is not run by the model: in a live test `gpt-4o-mini` skipped `submit_answer`, invented questions and judged answers itself. The server never allowed invalid progression, but the experience was broken. Grading and progression are therefore driven by code; the model teaches and gives feedback.
- During a quiz the student cannot ask Clara questions; every input is treated as an answer (unreadable input is not counted).
- The `teach_concept` prompt and the fractions guide resource are not used by Clara yet.
- If the server crashes during a session, tool calls return errors; it is not restarted automatically.
- Tool call items are kept only within a turn; the history between turns contains user and assistant text only.
- Reasoning models would additionally require encrypted reasoning items to be passed back with `store=False`; this is not implemented, so use a non-reasoning model such as `gpt-4o-mini`.
- Clara has no persistence yet; the conversation is lost when the program exits.

## Setup

Prerequisites: Python 3.11+, uv and an OpenAI API key with model access and billing configured.

```bash
uv sync
cp .env.example .env   # then add your key to .env
uv run python main.py
uv run pytest          # automated tests; model calls are mocked
```

Run and inspect the MCP server on its own:

```bash
uv run python -m mcp_server.server     # waits for JSON-RPC on stdin; Ctrl+C to stop
npx @modelcontextprotocol/inspector uv run python -m mcp_server.server
```

The second command downloads and starts MCP Inspector (requires Node.js) and opens it in the browser. Open the printed URL including its `MCP_PROXY_AUTH_TOKEN`, check that the transport is STDIO with command `uv` and arguments `run python -m mcp_server.server`, and click **Connect**.

MCP Inspector also has a CLI mode that runs one request and exits (each command starts a fresh server process):

```bash
INSPECT="npx @modelcontextprotocol/inspector --cli uv run python -m mcp_server.server"

$INSPECT --method tools/list
$INSPECT --method tools/call --tool-name fraction_calculator \
  --tool-arg left=1/2 --tool-arg operator=+ --tool-arg right=1/4
$INSPECT --method resources/read --uri clara://guides/fractions
$INSPECT --method prompts/get --prompt-name teach_concept --prompt-args concept=fractions grade=8
```

In zsh, `$INSPECT` is not split into words; run the full command instead, or use `eval "$INSPECT --method tools/list"`. Start the server as a module (`-m`): `mcp dev mcp_server/server.py` loads the file outside the package and fails to import `mcp_server`. With STDIO, stdout is reserved for protocol messages; the server logs to stderr.

Configuration:

```dotenv
OPENAI_API_KEY=your-api-key-here
OPENAI_MODEL=gpt-4o-mini
CLARA_LANGUAGE=sv            # sv or en
OPENAI_TIMEOUT_SECONDS=30
OPENAI_MAX_RETRIES=2
CLARA_MAX_TOOL_ITERATIONS=5  # max model requests per turn
CLARA_MCP_TIMEOUT_SECONDS=10 # MCP handshake and tool call timeout
CLARA_MAX_SESSION_TURNS=60   # max model replies per session (quiz answers do not count)
```

Later phases are expected to add settings such as `CLARA_DATABASE_PATH` and `LOG_LEVEL`.

The model is configurable; verify availability before use. No Google Cloud credentials or Anthropic API key are required for Clara itself.

## Development roadmap

| Phase | Deliverable and learning objective |
|---|---|
| 1 — LLM fundamentals | Minimal terminal chat using direct OpenAI requests and system instructions |
| 2 — Function calling | Conversation history, one local Python tool, argument validation and bounded agent loop |
| 3 — MCP fundamentals | Standalone server with simple tools, a resource and a prompt; test using MCP Inspector and optionally Claude Desktop |
| 4 — MCP integration | Custom STDIO client, tool discovery, schema translation and execution through the agent loop |
| 5 — Educational engine | Onboarding, study plans, teaching, quizzes, assessment and validated state transitions |
| 6 — Persistence | SQLite profiles, plans, assessments, progress and session restoration |
| 7 — Interface | Optional local web UI with chat, study plan and progress |
| 8 — Evaluation | Tests, educational quality, reliability, logging and API cost review |

Each phase must be independently runnable and testable before proceeding. See `CLAUDE.md` for collaboration instructions.

## Security and privacy

- Bind web services to localhost by default; keep MCP local via STDIO.
- Never commit API keys, `.env`, private databases or student records.
- Validate tool inputs and restrict filesystem access to approved paths.
- Do not expose arbitrary shell execution as an AI tool.
- Apply bounded tool loops, timeouts and API usage limits.
- Avoid sensitive information in logs; treat tool output as untrusted data, not instructions.
- Local storage is not fully local processing: information sent in OpenAI requests leaves the laptop. Minimize personal data, especially student information.

## Initial non-goals

Google ADK, LiteLLM, LangChain, CrewAI, multi-agent orchestration, Docker, Kubernetes, public MCP endpoints, cloud deployment, vector databases and autonomous background agents. Add complexity only when justified by a concrete learning objective.

## Definition of success

A student can start a local session, provide learning goals, receive a study plan, study one section at a time, complete quizzes, receive feedback, demonstrate mastery and resume saved progress later. The developer can explain how the agent loop, OpenAI API, MCP client, MCP server and storage interact.

## References

- https://modelcontextprotocol.io/
- https://github.com/modelcontextprotocol/python-sdk
- https://platform.openai.com/docs/

## License

Intended for personal experimentation and educational use. No formal software license has been selected yet.
