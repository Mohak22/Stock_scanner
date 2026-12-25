# Stock Scanner — AI-Assisted NSE Equity Research Platform

**An interactive research workbench for testing rule-based hypotheses on historical Indian equity-market data.** It combines a configurable quantitative research engine with a human-governed AI research assistant, experiment tracking and a Dockerized web application.

Stock Scanner is designed to help answer a more useful question than “Which stocks match this indicator?”: **Does a rule show evidence of a repeatable relationship with subsequent returns when evaluated across time, costs and statistical baselines?**

The application supports NSE equity research using archived daily market data. Users can configure features and entry conditions, evaluate signals across separate development, validation and final-holdout periods, inspect costs and diagnostics, and use an LLM-assisted workflow to formulate and iterate on research experiments.

> **Research software, not an investment product.** No strategy is presented here as proven profitable. Historical estimates depend on data quality, evaluation conventions and modelling assumptions; they are not live-trading results or investment advice.

---

## Project snapshot

| Area | Implementation |
|---|---|
| Market | NSE-listed Indian equities |
| Research interface | React Research Cockpit |
| API | FastAPI |
| Research engine | Python, pandas and NumPy |
| Statistical controls | Chronological evaluation, date-stratified random baseline, Bonferroni and Benjamini–Hochberg adjustments |
| AI workflow | LangGraph, LLM provider abstraction, Pydantic validation and deterministic guardrails |
| Persistence | Private GitHub data repository and Supabase |
| Frontend delivery | Vite build, Nginx reverse proxy |
| Deployment | Docker and Docker Compose |
| Tests | pytest |

**Repositories:** [Application code](https://github.com/Mohak22/Stock_scanner) · Market data and research artefacts are maintained separately in a private repository, <code>Mohak22/STOCK_SCANNER_DATA</code>.

## Why I built it

A scanner can identify stocks that satisfy technical conditions, but a matching rule is not evidence of an edge. A historical result can look attractive because the rule was tuned repeatedly, future information leaked into the signal, costs were ignored, or the comparison baseline was weak.

I built the Research Cockpit to make that investigation more systematic:

1. Define a stock universe, time periods, features and entry conditions.
2. Generate signals from information available at the signal date.
3. Evaluate subsequent outcomes separately across chronological research stages.
4. Compare gross and estimated net returns against a date-matched random baseline.
5. Inspect statistical adjustments, market context and data-quality diagnostics.
6. Save experiments, compare results and create versioned strategy records.
7. Use an AI assistant to help formulate research questions and propose controlled next experiments without handing the calculations or research controls to the LLM.

The central design principle is **LLM-assisted research, deterministic evaluation**.

## What the application does

### 1. Configurable quantitative research

The Research Cockpit uses a feature registry shared by the frontend and backend. Users can configure a research universe, date ranges, evaluation horizons and logical entry conditions without hard-coding each hypothesis.

Conditions can compare a feature with a numeric threshold or another feature, using operators such as <code>&lt;</code>, <code>&lt;=</code>, <code>&gt;</code>, <code>&gt;=</code>, <code>==</code> and <code>!=</code>. Feature parameters are validated against the registry.

The feature set includes:

- **Price:** Open, High, Low and Close.
- **Volume and delivery:** Traded volume, average volume, delivery percentage and average delivery percentage.
- **Technical indicators:** RSI, EMA and SMA with configurable lookback periods.
- **Returns:** Percentage returns over configurable lookbacks.
- **Price action:** Candle range, body, upper and lower wicks, wick/body percentages and close position.

Rolling calculations are performed by symbol. Warm-up observations remain unavailable until the required lookback exists; they are not treated as valid signals.

### 2. Chronological research stages

A research request can define up to three non-overlapping, chronologically ordered stages:

| Stage | Intended use |
|---|---|
| Development | Explore and refine the initial hypothesis |
| Validation | Check whether the chosen hypothesis behaves similarly on a separate period |
| Final holdout | Reserve a later period for a less frequently consulted evaluation |

The evaluator requires both the signal date and its outcome date to fall within the same stage. A signal near a stage boundary cannot borrow a future outcome from the next stage. Each requested horizon is assessed independently.

This is a chronological evaluation design, not a guarantee against all forms of overfitting. Repeatedly tuning against validation or holdout results can still undermine the value of those periods.

### 3. Temporal evaluation and benchmark alignment

The current research convention is explicit:

- A signal is generated using feature information associated with date **T**.
- The entry-price proxy is the **close on T**.
- T+1 is the close of the next available trading session for that symbol.
- T+N is the close of the N-th subsequent available session for that symbol.
- Weekends, exchange holidays and absent symbol observations do not count as additional sessions.
- The NIFTY 50 benchmark is aligned to the stock's actual signal and outcome dates.

Returns use the close-to-close convention:

**(Outcome close / signal-date close − 1) × 100**

The same-day close is a research proxy, not a claim that an order could have been filled at that price after observing the completed session. The evaluator does not simulate next-session opening fills, order-book liquidity, partial fills or market impact.

### 4. Transaction-cost estimates

The cost model preserves gross returns and calculates estimated net returns using explicit assumptions. It accounts for configured brokerage, STT, exchange transaction charges, SEBI charges, stamp duty, GST and slippage.

The assumptions are visible and configurable; they are not estimates derived from actual broker fills or order-book data. Results should be interpreted as scenario estimates, not realised trading performance.

### 5. Random baseline and multiple-testing controls

The date-stratified random baseline compares selected signals with randomly sampled eligible candidates on the **same dates**, preserving the number of eligible selected signals per date. Sampling is without replacement within each date. The permutation count and random seed are configurable.

The resulting p-values are **nominal**. The baseline does not fully correct for serial dependence, overlapping outcome windows, dependence across securities or experimentation across many separate runs.

The research pipeline also calculates:

- **Bonferroni-adjusted p-values**, to control family-wise error under the defined testing family.
- **Benjamini–Hochberg-adjusted p-values**, to control the false discovery rate under the defined testing family.

The current correction scope is limited to valid horizons within a research run and stage. It is not a global correction across every strategy, parameter and experiment tried over time.

### 6. Diagnostics and market context

Research results include signal-level outcomes, performance summaries, warnings, data diagnostics, cost analysis, random-baseline output and breakdowns by stock, feature bucket and market regime.

The regime engine uses trailing NIFTY 50 returns to classify market conditions. These breakdowns help investigate whether observed behaviour differs across market environments; they do not establish that a regime-specific rule will generalise.

### 7. Experiment and strategy lifecycle

The application includes experiment history and detail views, experiment comparison, a strategy library and strategy detail views. Research records are stored separately from the application source code in the private data repository.

Experiments can be saved and compared. A selected experiment can be used to create a versioned strategy record, with locking/versioning functionality available in the research API. Strategy execution is a separate, optional integration; it is not part of the statistical backtest.

## AI research assistant and agentic workflow

The AI component is designed as a research copilot, **not an autonomous trading agent**. It helps translate a research question into a structured experiment and supports controlled iteration using saved evidence.

### Natural-language research design

The assistant can handle research questions and experiment requests, and distinguish between:

- **New research:** Start an independent hypothesis.
- **Revision:** Change an existing proposal's configuration.
- **Follow-up:** Design a new investigation informed by a completed experiment's evidence.
- **Clarification:** Ask for missing information when the research intent or target is ambiguous.

The LangGraph research-design workflow carries conversation and experiment context through a state graph. The designer can return a clarification or a proposed experiment containing the research question, hypothesis, rationale, expected learning, experiment type and confidence.

The proposed configuration is then validated against the Pydantic <code>ResearchRequest</code> model and the supported feature registry. A proposal that fails validation is rejected; it is not passed to the research executor.

### LLM proposals, deterministic construction and guardrails

A separate research-agent module supports Ollama, OpenAI and Gemini provider configurations. The LLM produces a **semantic experiment proposal**; Python deterministically constructs the structured research request.

Deterministic guardrails check proposal structure and supported features, experiment type, duplicate configurations, parent lineage, controlled changes and holdout governance. The LLM is not trusted to enforce these rules by itself.

The execution path remains separated:

1. The assistant interprets the user's request and prepares a proposal.
2. The backend validates the proposed research configuration.
3. The user can approve or reject the proposal.
4. The deterministic Python research executor performs the calculations after approval.
5. Evidence and experiment state are persisted for later review.

### Bounded research campaigns

Research campaigns support semi-automatic and automatic progression modes. Follow-up design uses development and validation evidence; final-holdout evidence is deliberately excluded from iterative follow-up context. Campaign checks preserve the original evaluation protocol and enforce a maximum of **three experiments per campaign**.

Campaign state, proposal history and run status are persisted through Supabase. The assistant includes recovery logic for eligible interrupted runs after an application restart. These controls make the workflow more structured than a chatbot that simply generates a new strategy prompt after every result.

### AI boundaries

The LLM does not calculate returns, determine statistical significance, change the evaluation engine's results or independently approve an experiment. Numerical outputs come from the Python research pipeline. The assistant is not connected to live web search or current market data, and the existence of a broker integration does not make the AI a live trading system.

## System architecture

The platform separates the conversational design layer from deterministic research execution and from storage.

~~~mermaid
flowchart TD
    USER[User] --> UI[React Research Cockpit]
    UI --> API[FastAPI]
    UI --> CHAT[AI Research Assistant API]

    CHAT --> INTENT[Intent and experiment-reference resolution]
    INTENT --> GRAPH[LangGraph research designer]
    GRAPH --> VALIDATE[Pydantic schema and deterministic validation]
    VALIDATE --> APPROVAL[User approval or rejection]
    APPROVAL --> EXEC[Deterministic research executor]

    API --> EXEC
    EXEC --> DATA[Private GitHub market-data repository]
    EXEC --> ENGINE[Python research engine]

    ENGINE --> FEATURES[Feature and signal calculation]
    ENGINE --> TEMPORAL[Temporal stage evaluation]
    ENGINE --> COST[Transaction-cost model]
    ENGINE --> BASELINE[Random baseline and p-value adjustments]
    ENGINE --> DIAG[Diagnostics and market-regime analysis]

    DIAG --> RESULTS[Research results]
    RESULTS --> UI
    RESULTS --> EXPERIMENTS[Experiment and strategy records]
    EXPERIMENTS --> DATA

    CHAT --> SUPABASE[Supabase sessions, ledger and campaigns]
    EXEC --> SUPABASE
~~~

### Main components

| Component | Responsibility |
|---|---|
| React frontend | Research configuration, assistant chat, progress, results, experiment history and strategy views |
| FastAPI | Data/API layer, request validation, background research jobs and conditional integration routes |
| LangGraph workflow | Initial experiment design, proposal revision, follow-up design and validation flow |
| Research agent | LLM-assisted semantic proposals with deterministic request construction and guardrails |
| Python research engine | Feature calculation, signal generation, temporal evaluation, costs, baselines and diagnostics |
| GitHub data repository | Archived market data and persisted experiment/strategy artefacts |
| Supabase | Assistant sessions, conversation/ledger records, agent runs and research campaigns |
| Nginx and Docker Compose | Serves the built frontend and proxies API/SSE traffic to FastAPI |

The research job manager currently uses an in-memory, process-local store for job status and progress. It is suitable for the current application workflow, but it is not a durable distributed task queue.

## Technology stack

**Backend and quantitative research:** Python 3.11, FastAPI, Pydantic, pandas, NumPy, SciPy and pytest.

**Frontend:** React, JavaScript, Vite, CSS and React Markdown.

**Agentic AI:** LangGraph, provider integrations for Ollama/OpenAI/Gemini, structured proposal models and deterministic Python guardrails.

**Data and persistence:** NSE bhavcopy archives, NIFTY 50 benchmark data, GitHub REST API and Supabase.

**Deployment:** Docker, Docker Compose, multi-stage frontend image build and Nginx reverse proxy.

Optional integration modules include Zerodha connectivity, with paper execution as the configured default. Live execution is disabled unless explicitly enabled through configuration.

## Repository structure

~~~text
Stock_scanner/
├── api/
│   ├── data/                    # GitHub-backed market-data access
│   ├── execution/               # Optional broker integration
│   ├── integrations/            # Supabase client
│   ├── research/                # Request models, executor, jobs, universes
│   ├── research_agent/          # LLM proposal generation and guardrails
│   ├── research_assistant/      # Chat, approval and campaign APIs
│   ├── research_campaigns/      # Evidence, policy and campaign controls
│   ├── research_workflow/       # LangGraph research-design workflow
│   └── main.py                  # FastAPI application
├── research/
│   └── engine/                  # Features, returns, temporal evaluation,
│                                # costs, baselines, testing and diagnostics
├── indicators/                  # RSI and EMA calculations
├── fetch/                       # Market-data acquisition
├── processing/                  # Bhavcopy and historical-data processing
├── backtesting/                 # Backtesting and experiment utilities
├── strategies/                  # Strategy implementations
├── frontend/
│   ├── src/components/          # Cockpit, assistant, experiments, strategies
│   ├── Dockerfile               # Multi-stage Vite + Nginx image
│   └── nginx.conf               # API and SSE reverse proxy
├── tests/                       # Research, statistics, workflow and API tests
├── Dockerfile                   # FastAPI image
├── docker-compose.yml           # Backend and frontend services
├── requirements.txt
└── README.md
~~~

## Run with Docker Compose

Docker Compose is the quickest way to run the containerized application.

### Prerequisites

- Docker Desktop or Docker Engine with the Compose plugin.
- Access to the private <code>Mohak22/STOCK_SCANNER_DATA</code> repository.
- A GitHub token with read access to the private data repository.

### 1. Clone the application

~~~bash
git clone https://github.com/Mohak22/Stock_scanner.git
cd Stock_scanner
~~~

### 2. Create the environment file

Copy the example file and add your own GitHub token:

**Windows PowerShell**

~~~powershell
Copy-Item .env.example .env
~~~

**macOS / Linux**

~~~bash
cp .env.example .env
~~~

At minimum, configure <code>STOCK_SCANNER_DATA_TOKEN</code> in <code>.env</code>. Do not commit the real <code>.env</code> file or share its credentials.

### 3. Build and start both services

~~~bash
docker compose up --build -d
~~~

Open the frontend at **http://localhost**.

Useful endpoints:

- Frontend: http://localhost
- FastAPI: http://localhost:8000
- API documentation: http://localhost:8000/docs
- Health check: http://localhost:8000/health

The frontend container serves the production Vite build through Nginx. Nginx forwards <code>/api/</code> requests to the backend service and is configured to support Server-Sent Events (SSE).

### 4. Inspect or stop the services

~~~bash
docker compose ps
docker compose logs -f
docker compose down
~~~

### Docker Demo Mode

The Compose configuration explicitly sets <code>DEMO_MODE=true</code>. This is intentional: the containerized quickstart exposes the read-only application surface. Non-GET requests are rejected, and write-capable research, AI assistant, campaign and broker routes are not registered in this mode.

The Docker quickstart therefore demonstrates the containerized frontend/backend application; it does **not** enable the complete AI-assisted research workflow. To use write-capable research and AI features, configure the required service credentials and run the application in a trusted local development environment as described below. Do not expose an unprotected Development Mode server to the public internet.

## Run locally for development

### Prerequisites

- Python 3.11
- Node.js and npm
- Git
- Access to the private data repository
- Appropriate credentials for the integrations being used

### 1. Install backend dependencies

~~~bash
python -m venv .venv
~~~

Activate the environment:

**Windows PowerShell**

~~~powershell
.venv\Scripts\Activate.ps1
~~~

**macOS / Linux**

~~~bash
source .venv/bin/activate
~~~

Install the pinned Python dependencies:

~~~bash
python -m pip install --upgrade pip
pip install -r requirements.txt
~~~

### 2. Install frontend dependencies

~~~bash
cd frontend
npm ci
cd ..
~~~

### 3. Configure environment variables

Start from <code>.env.example</code>. For full local research and AI-assisted workflows, review the relevant settings:

| Variable | Purpose |
|---|---|
| <code>DEMO_MODE</code> | Keep <code>true</code> for read-only mode; set <code>false</code> to register write-capable development routes |
| <code>STOCK_SCANNER_DATA_TOKEN</code> | GitHub token for the private data repository; required for data access |
| <code>FRONTEND_ORIGINS</code> | Comma-separated allowed frontend origins; local Vite default is <code>http://localhost:5173</code> |
| <code>GEMINI_API_KEY</code> | Required for the Gemini-backed conversational research router |
| <code>RESEARCH_AGENT_PROVIDER</code> | Provider for the research agent: <code>ollama</code>, <code>openai</code> or <code>gemini</code> |
| <code>RESEARCH_AGENT_MODEL</code> | Optional model override for the configured research-agent provider |
| <code>OPENAI_API_KEY</code> | Required when the research-agent provider is configured to use OpenAI |
| <code>SUPABASE_URL</code> | Supabase project URL for persistent assistant and campaign workflows |
| <code>SUPABASE_SERVICE_ROLE_KEY</code> | Server-side Supabase credential; never expose it in frontend code |
| <code>TRADING_EXECUTION_MODE</code> | Defaults to <code>paper</code> for the optional broker integration |
| <code>ENABLE_LIVE_TRADING</code> | Must be explicitly enabled for live broker execution; disabled by default |
| <code>LANGSMITH_TRACING</code> | Optional observability setting; disabled by default in the example configuration |

The assistant's conversational router currently uses Gemini and therefore requires <code>GEMINI_API_KEY</code>. The separate research-agent proposal module supports Ollama, OpenAI and Gemini. External integrations require their own credentials and configuration.

### 4. Start the backend

From the repository root:

~~~bash
uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
~~~

### 5. Start the frontend

In a second terminal:

~~~bash
cd frontend
npm run dev
~~~

Open **http://localhost:5173**. The Vite development proxy forwards API requests to the local FastAPI backend.

For the complete research and AI workflow, use <code>DEMO_MODE=false</code> only in a trusted local environment with the required credentials configured. Restart the backend after changing environment variables.

## Testing

The project uses pytest. From the repository root:

~~~bash
pytest -q
~~~

The test suite includes coverage for areas such as:

- Temporal evaluation, strict stage boundaries, missing symbol sessions and future-data invariance.
- Transaction-cost calculations.
- Date-stratified random baselines and multiple-testing corrections.
- Feature and research-request validation.
- Research-universe selection and resolution.
- LangGraph design flow, intent routing and assistant conversation behaviour.
- Recovery behaviour for eligible interrupted research runs.
- External-service integration checks.

A passing test suite verifies the behaviours exercised by those tests; it does not establish data completeness or strategy profitability.

## Release status

**Current release: v1.1.0**

This release strengthens the research campaign lifecycle and its scientific safeguards.

Key improvements:
- Research cancellation and interrupted-run recovery.
- Campaign lifecycle and progression safeguards.
- Evidence-reference validation.
- Deterministic research recommendations.
- Development and validation evidence isolation from final holdout data.
- Semi-automatic and automatic campaign progression.
- Atomic follow-up queueing and recovery safeguards.
- Expanded automated lifecycle and integration test coverage.

**Validation:** The project maintainer reports 210 passing automated tests.

**Scope:** The reproducible end-to-end research case study is deferred to the next release. No profitability or strategy-performance claim is made by this release.

## API and application entry points

When the backend is running, use the FastAPI interactive documentation at **http://localhost:8000/docs** to inspect the routes registered for the selected application mode.

The read-only surface includes system health, market overview, available data, feature registry, research-universe metadata and dataset information. Research execution, experiment/strategy writes, AI assistant, campaign and broker routes are conditionally registered outside Demo Mode.

## Important assumptions and limitations

These limitations are material to interpreting the output and are intentionally documented.

1. **Close-price entry is a proxy.** The signal-date close may not be executable after the completed close is observed. The current model does not simulate next-session opening execution.
2. **Slippage is assumed.** The cost model does not estimate slippage from historical bid-ask spreads, order-book depth, market impact or broker fills.
3. **Transaction charges are estimates.** Broker-specific charges, rounding, minimum fees and applicable fee schedules may differ.
4. **Random-baseline p-values are nominal.** Serial dependence, overlapping outcomes and cross-security dependence are not fully corrected.
5. **Multiple-testing scope is limited.** Adjustments are applied to the defined family of valid horizons within a run and stage, not every experiment attempted over time.
6. **Universe history is imperfect.** Point-in-time all-stocks membership is derived from archived EQ-series observations and is a historical-tradability proxy, not an official listing/delisting master. Historical sector classifications and historical index membership are not available through this mechanism.
7. **Data completeness matters.** Session-coverage checks can identify missing whole trading sessions but cannot independently prove that every security record is present and correct.
8. **Historical relationships may not persist.** Market structure, liquidity, costs, regulations and participant behaviour change.
9. **Portfolio constraints are not fully simulated.** Signal-level returns do not constitute a complete portfolio backtest with capital allocation, position sizing, concurrent positions, liquidity limits, partial fills and portfolio drawdown.
10. **Research job state is process-local.** The current background job store is in memory and is not a durable distributed queue.
11. **No performance claim is made.** A documented, reproducible case study with independently reviewed development, validation and holdout findings is not currently published in this repository.

## Security and safe operation

- Keep <code>.env</code>, API keys and tokens out of version control.
- Use a token with only the permissions required for the task.
- Keep the Supabase service-role key on the backend; never put it in frontend configuration.
- Demo Mode is enabled by default and rejects write requests.
- Run Development Mode only in a trusted environment with appropriate access and network controls.
- The optional broker integration defaults to paper mode. Live trading is disabled unless explicitly enabled.
- Do not enable live broker execution for a demonstration or expose an unprotected execution endpoint.

## What this project demonstrates

This project brings together several areas that are often shown separately:

- Quantitative reasoning: hypothesis formulation, chronological evaluation, benchmark-relative returns and statistical safeguards.
- Applied statistics: sampling baselines, p-values, multiple-testing adjustments and interpretation of uncertainty.
- AI engineering: LLM provider abstraction, LangGraph workflow orchestration, structured outputs and deterministic guardrails.
- Backend engineering: API design, request validation, background execution, progress streaming and persistence.
- Full-stack delivery: React interface, API integration, experiment views and Dockerized deployment.
- Research governance: approval boundaries, evidence-aware follow-ups, holdout protection and bounded experiment campaigns.

### Resume-ready project description

**Stock Scanner — AI-Assisted NSE Equity Research Platform**

- Built a configurable NSE equity research platform using FastAPI, React and Python, with feature-based signal construction and chronological development, validation and final-holdout evaluation.
- Implemented research-quality controls including estimated transaction costs, date-stratified random baselines, Bonferroni and Benjamini–Hochberg p-value adjustments, benchmark alignment and market-regime diagnostics.
- Integrated a LangGraph-based AI research workflow with structured experiment proposals, deterministic Pydantic validation, guardrails, approval controls and evidence-based follow-up campaigns.
- Containerized the application using Docker Compose, with a multi-stage React build, Nginx reverse proxy and FastAPI backend.

---

**Disclaimer:** Stock Scanner is an independent software and research project for educational, analytical and experimental use. Historical backtests are sensitive to data quality, assumptions, selection effects and repeated experimentation. They do not guarantee future results and are not investment advice or a recommendation to buy or sell securities.
