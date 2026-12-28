# Stock Scanner — AI-Assisted NSE Equity Research Platform

**Stock Scanner is an interactive research workbench for formulating, testing and reviewing rule-based hypotheses on historical Indian equity-market data.** It combines a configurable Python research engine, a React/FastAPI Research Cockpit, an AI-assisted research workflow, experiment and strategy records, and optional broker connectivity.

The central question is not simply “Which stocks match these indicators?” It is:

> Does a defined rule show evidence of a repeatable relationship with subsequent returns when examined across time, estimated costs, benchmark-relative outcomes and statistical baselines?

The platform is research software. It does not establish that a strategy is profitable, provide investment advice, or guarantee future results.

---

## Project status and scope

| Item | Current state |
|---|---|
| Application repository | [Mohak22/Stock_scanner](https://github.com/Mohak22/Stock_scanner) |
| Historical data and research artefacts | Separate private repository: <code>Mohak22/STOCK_SCANNER_DATA</code> |
| Existing application release tag | <code>v1.1.1</code> |
| Backend | FastAPI and Python |
| Frontend | React and Vite |
| Quantitative engine | pandas, NumPy and SciPy |
| AI workflow | LangGraph, Gemini-based research design and interpretation, plus a separate multi-provider research-agent module |
| Persistence | Private GitHub repository and Supabase |
| Container delivery | Docker Compose, Nginx and a Vite production build |
| Automated tests | pytest |

**Release note:** <code>v1.1.1</code> is the existing repository release tag. This README describes that existing codebase; this documentation update does not create a new product version or release.

### The main product

The primary focus of this repository is the **Research Cockpit and its AI-assisted research lifecycle**:

1. Configure a universe, research periods, features, entry conditions and evaluation horizons.
2. Generate signals using historical information available at the signal date.
3. Evaluate each signal within chronological development, validation and optional final-holdout periods.
4. Compare gross and estimated net outcomes with NIFTY 50 and a date-stratified random baseline.
5. Review sample quality, feature buckets, market context, costs and statistical adjustments.
6. Save and compare experiments, preserve their provenance, and create versioned strategy records.
7. Use an AI-assisted workflow to interpret supplied evidence and propose a controlled next investigation.

The intended separation is **AI-assisted research design and interpretation, deterministic Python evaluation and explicit workflow governance**.

### Other components in this repository

The repository also retains supporting and earlier stock-selection workflows, historical data acquisition and processing modules, backtesting utilities, reporting jobs and a separate silver-price monitoring script. These are described later in [Supporting pipelines](#supporting-pipelines-in-this-repository). They should not be confused with the core Research Cockpit.

---

## Why this project exists

A stock scanner can find securities that satisfy a set of technical conditions. That match alone is not evidence of an edge. A historical result may look attractive because of repeated parameter tuning, future-data leakage, ignored transaction costs, survivorship effects, a weak baseline or an insufficient number of observations.

The Research Cockpit is designed to make those investigations more explicit and reviewable. It provides configurable research requests, chronological evaluation stages, benchmark alignment, estimated costs, random comparisons, multiple-testing adjustments and evidence-linked experiment records.

The project deliberately does not present historical performance as proof of future profitability.

---

## Quantitative research engine

### 1. Configurable research requests and features

The frontend and backend use a shared feature registry. A research request can specify:

- A supported stock universe.
- Development dates and optional validation and final-holdout dates.
- One or more registered features and their parameters.
- Logical entry conditions.
- One or more forward evaluation horizons.

The condition builder supports comparisons between a feature and a numeric value, or between two features. Supported operators are <code>&lt;</code>, <code>&lt;=</code>, <code>&gt;</code>, <code>&gt;=</code>, <code>==</code> and <code>!=</code>. Multiple entry conditions are combined with **AND** semantics. Parameters are normalized and validated against the feature registry before execution.

The registered feature families include:

| Family | Examples |
|---|---|
| Price | Open, High, Low and Close |
| Volume | Traded quantity, average volume and relative volume |
| Delivery | Delivery percentage, average delivery percentage and delivery percentage relative to a prior-session average |
| Technical indicators | RSI, EMA and SMA with configurable lookbacks |
| Returns | Historical percentage return over a configurable lookback |
| Price action | Candle range, candle body, upper/lower wick, wick percentages and close position |

Calculations are grouped by symbol and ordered by date. Rolling features require their lookback observations; unavailable warm-up values are not converted into valid signals. Delivery-derived features are lagged so that the delivery observation used for a signal is not taken from the same session whose completed delivery file may not yet have been available at decision time. Relative volume uses current-session traded quantity divided by a baseline calculated from prior sessions.

The executor also calculates selected diagnostic context features independently of the user's entry conditions. These include stock RSI(9), relative volume(20), delivery percentage relative to the previous five-session average, stock EMA(10)/EMA(30) trend, market EMA(10)/EMA(30) trend and market RSI(9). Diagnostic features help describe the signals; they do not automatically become additional entry filters.

### 2. Research universes and membership assumptions

The research API supports:

- **All stocks:** the current liquidity-screened master universe from `STOCK_SCANNER_DATA/master_universe.csv`.
- Explicit symbol lists.
- Macro-sector, sector, industry and basic-industry classifications.
- Current Nifty 500 constituents (the `major_stocks` universe).
- Current Nifty 50 constituents.

For `all_stocks`, the Research Cockpit loads `master_universe.csv` at the same Git data revision as the historical Bhavcopy files. It then filters the historical rows to those current master-universe symbols. It does **not** use the unrestricted set of every symbol found in historical EQ-series Bhavcopy records.

The master universe is rebuilt from the latest 20 processed Bhavcopy trading sessions. The current builder calculates each symbol's average daily traded-value proxy as `CLOSE × TOTTRDQTY`, retains symbols with an average of at least ₹1 crore, and requires the latest available close to be at least ₹30. The resulting file contains the current eligible symbols only; it is not a historical membership master. The list must be refreshed by running the data-preparation pipeline.

This current-snapshot method is intentionally broader than Nifty 500 but narrower than unrestricted EQ-bhavcopy history. Applying today's eligible list to older dates can introduce survivorship and universe-selection bias. Historical results should therefore be interpreted as performance among today's eligible stocks, not as a point-in-time historical investable universe.

- `major_stocks` uses the current Nifty 500 constituent snapshot.
- `nifty_50` uses the current Nifty 50 constituent snapshot.
- Sector and industry classifications are current snapshots, not historical classifications.

### 3. Chronological development, validation and final holdout

A research request has a required development period and may also define validation and final-holdout periods. Supplied stages must be non-overlapping and chronologically ordered.

| Stage | Intended role |
|---|---|
| Development | Initial exploration and refinement of the research hypothesis |
| Validation | Check whether the selected hypothesis behaves consistently on a separate later period |
| Final holdout | A later evaluation reserved for less frequently consulted confirmation |

The temporal evaluator applies a strict boundary rule: **both the signal date and the outcome date must fall inside the same stage**. A signal close to a stage boundary cannot use an outcome from the next stage. Each requested horizon is evaluated independently, so one horizon can be ineligible while another remains eligible.

This separation reduces some common forms of temporal leakage; it does not eliminate overfitting. Repeatedly changing a hypothesis after inspecting validation results weakens the independence of that validation period. A final holdout that is repeatedly consulted is no longer an untouched final test.

### 4. Signal timing and forward outcomes

The current research convention is explicit:

- Features and entry conditions are evaluated using information associated with signal date **T**.
- The entry-price proxy is the **closing price on T**.
- T+1 is the close of the next available trading observation for that symbol.
- T+N is the close of the N-th subsequent available observation for that symbol.
- Weekends, exchange holidays and dates without an observation for that symbol do not count as additional symbol sessions.
- The NIFTY 50 benchmark is aligned to the stock's signal date and actual outcome date.

The stock return convention is:

\[
\text{Return}_{T+N} =
\left(\frac{\text{Outcome close}_{T+N}}
{\text{Signal-date close}_{T}} - 1\right) \times 100
\]

The same-day close is a **research price proxy**, not a claim that an order can be filled at that price after the completed session has been observed. The engine does not simulate next-session opening fills, order-book liquidity, partial fills, queue position or market impact. The resulting returns are signal-level historical outcomes, not a complete portfolio execution simulation.

### 5. Benchmark-relative analysis and market context

The research engine aligns stock and NIFTY 50 returns to the same signal and outcome dates, then reports benchmark-relative outcomes. The research output also includes analysis by stock, feature bucket and market regime where the required observations are available.

The market-regime engine classifies the NIFTY 50 environment using its trailing 20-session return at the signal date:

| Trailing NIFTY 50 return | Regime |
|---|---|
| Below -5% | BEAR |
| -5% through +5% | NEUTRAL |
| Above +5% | BULL |

The regime calculation uses data through the signal date, rather than future observations. The research analysis additionally describes market RSI(9) and EMA(10)/EMA(30) trend context. Regime and feature breakdowns are descriptive research dimensions; they do not prove that a regime-specific strategy will generalise.

The separate market overview displayed in the application fetches recent index quotes through <code>yfinance</code>. That live overview is distinct from the historical NIFTY 50 data used by the reproducible research executor.

### 6. Transaction-cost estimates

The cost model preserves gross returns and calculates estimated net returns using explicit assumptions for:

- Brokerage.
- Securities Transaction Tax (STT).
- Exchange transaction charges.
- SEBI charges.
- Stamp duty.
- GST on the modelled service-charge base.
- Assumed adverse slippage on each side of a trade.

The default model uses zero brokerage and an assumed five basis points of slippage per side. The model reports its assumptions and estimated cost impact with the research result.

These are configurable **scenario estimates**, not charges reconstructed from actual broker fills or historical order-book data. The implementation excludes items such as per-scrip depository charges, some minimum or rounded rupee charges, and broker-specific deviations from the assumed schedule. Actual costs can differ.

### 7. Date-stratified random baseline

The random baseline compares selected signals with random eligible candidates from the same dates:

- It uses the dates on which the selected rule generated eligible signals.
- For each date, it preserves the number of selected signals with valid outcomes.
- It samples candidate outcomes without replacement within that date.
- It compares mean **net excess return** with the sampled null distribution.
- The permutation count and random seed are configurable (the current function defaults to 999 permutations).

The reported one-sided p-value measures how often a random sample mean is at least as large as the observed mean, with the finite-permutation adjustment used by the implementation.

These p-values are **nominal**. The procedure does not fully account for serial dependence, overlapping forward-return windows, dependence across securities or the researcher's selection process across many separate experiments.

### 8. Multiple-testing adjustments

The engine calculates:

- **Bonferroni-adjusted p-values**, for family-wise error control under the supplied test family.
- **Benjamini–Hochberg-adjusted p-values**, for false-discovery-rate control under the supplied test family.

The current correction family is the set of valid horizon p-values **within one research run and one evaluation stage**. It is not a global adjustment over every strategy, parameter, feature, universe or experiment tried over time. The adjustments do not repair invalid assumptions in the original p-values or remove temporal and cross-sectional dependence.

### 9. Diagnostics, feature buckets and sample quality

Research results include signal counts, stock coverage, valid outcome counts, performance summaries, warnings, cost analysis, random-baseline results and analysis by stock, feature bucket and market regime.

Some dimensions use fixed buckets, including stock RSI(9), market RSI(9), relative volume(20), delivery ratio(5) and trend classifications. Other numeric features use quartile-based buckets where applicable. Individual feature buckets with fewer than 30 observations are labelled <code>LOW_SAMPLE</code>; this is a descriptive sample-quality flag, not a statistical guarantee.

The repository also contains a separate read-only historical data-quality audit utility. It can inspect available fields and flag issues such as invalid values, duplicate symbol/date observations and unusual returns. The existence of that utility does not independently certify that the private historical archive is complete or correct.

### 10. Survivorship/concentration sensitivity

The research diagnostics include a sensitivity calculation that, for each horizon, ranks symbols by their **realised average forward return**, excludes the top 10% of symbols and recomputes descriptive metrics on the remainder.

This is a **descriptive concentration stress test only**. Because the excluded symbols are selected using realised outcomes from the same sample, it is not an unbiased estimate, a formal correction for survivorship bias or a tradable stock-selection rule. The README and result interpretation should not present it as one.

---

## AI research assistant and agentic workflow

The AI component is a research copilot, **not an autonomous trading agent**. It helps translate research questions into structured proposals, interpret supplied research outputs and support controlled follow-up investigations. The Python research engine remains responsible for numerical calculations.

### 1. Natural-language research design

The conversational research assistant can resolve different research intents:

- **New research:** Create an independent research proposal.
- **Revision:** Modify a proposal's configuration without treating the previous execution evidence as new research evidence.
- **Follow-up:** Design a new investigation informed by a completed, approved experiment.
- **Clarification:** Ask for clarification when an experiment or previous research reference is ambiguous or incomplete.

The research-design workflow is implemented with LangGraph. It invokes the designer and then validates the proposed configuration against the Pydantic <code>ResearchRequest</code> model and the supported feature registry. A proposal that fails deterministic validation is not treated as an executable research request.

The conversational router and the research designer currently use Gemini. Their model settings can be configured through the environment variables documented below.

### 2. Separate research-agent provider abstraction

The repository also contains a separate research-agent module (Agent 2) with provider configurations for:

- Ollama.
- OpenAI.
- Gemini.

The agent returns a structured semantic proposal. Python constructs the corresponding research request and applies deterministic validation. The provider configured by <code>RESEARCH_AGENT_PROVIDER</code> and <code>RESEARCH_AGENT_MODEL</code> applies to that separate module; it should not be confused with the Gemini-backed conversational designer and interpretation workflow.

Input-size and conversation-history limits are applied before provider calls. These controls constrain context sent to a model; they do not guarantee that a model's interpretation is correct.

### 3. Deterministic guardrails and approval boundaries

The research-agent guardrails validate matters including:

- Supported features and parameters.
- Permitted experiment types.
- Duplicate configurations.
- Parent-experiment lineage.
- Controlled changes for the selected experiment type.
- Preservation of research periods, universe and signal timing.
- Final-holdout governance.

The execution lifecycle separates proposal generation from experiment execution:

1. The AI prepares a proposal.
2. The backend validates its structure and research configuration.
3. The proposal is persisted with its workflow records.
4. A user approves or rejects it.
5. Approved research is executed by the deterministic Python engine.
6. Results and workflow evidence are persisted for later review.

An AI-generated proposal is not itself an approved experiment. The model does not calculate historical returns or independently execute the research engine.

### 4. Evidence-based interpretation and deterministic next-step recommendations

After a research run completes, the assistant receives a compact representation of the result and produces a structured interpretation. The interpretation schema includes an overall assessment, findings, validation assessment, limitations and evidence references.

Evidence references are checked against the supplied result paths. A reference must resolve to an available scalar value; fabricated or unsupported evidence paths are rejected. The interpretation process also applies stage restrictions, including restrictions on using final-holdout evidence to justify iterative follow-ups.

The next-step recommendation is governed by deterministic Python logic rather than accepting an unconstrained model instruction. The current recommendation engine uses development and validation evidence, selected fixed feature buckets, net-return and net-excess-return metrics, sample thresholds and stage comparisons. It can recommend collecting more evidence or stopping when the evidence does not meet the implemented conditions. It does not promise that a recommended follow-up will improve performance.

### 5. Bounded research campaigns

Research campaigns support two progression modes:

- **Semi-automatic:** A proposed follow-up is persisted and waits for human approval.
- **Automatic:** A follow-up may be queued after the initial campaign authorisation and after the recommendation, evidence, proposal-validation and campaign checks pass.

Campaigns are limited to a maximum of three experiments. Follow-up design receives development and validation evidence; final-holdout evidence is excluded from the iterative evidence context. The follow-up must be linked to the previous completed and approved experiment and preserve protected evaluation-protocol fields.

The campaign lifecycle uses conditional database state updates, run/ledger claims, compensating rollback in a failed queue transition, idempotent proposal persistence and recovery logic for eligible interrupted runs. These are guarded workflow transitions; they are not one distributed transaction across all Supabase, GitHub and in-memory operations.

Campaign records, chat sessions, ledger entries and agent-run state are persisted through Supabase. Research result and strategy artefacts are stored separately in the private GitHub data repository.

### 6. AI boundaries

The AI workflow is limited to the supplied conversation and research evidence. It is not a financial analyst, does not establish statistical significance by itself, and does not independently change research calculations. It is not connected to live web search as part of the research-design and interpretation flow. The separate market-overview widget may display recent index data from Yahoo Finance, but that is not evidence supplied to an AI research run.

---

## Experiment, strategy and execution lifecycle

### Experiment records

Experiments are saved with their research configuration, results, timestamps, lineage and reproducibility metadata. The experiment API stores detailed records and metadata in the private <code>STOCK_SCANNER_DATA</code> repository.

Experiments can be listed, inspected, compared and deleted where permitted. An experiment can be locked only when final-holdout results are present. Locked experiments are treated as immutable by the API.

### Strategy versioning

A strategy version can be created from a locked experiment. The stored strategy snapshot includes the source experiment, research configuration, evaluation evidence, lineage and a stable fingerprint. Strategy versions can be locked; locked versions are immutable through the provided API.

This is a research-record and versioning lifecycle. A locked strategy record is not a certification of profitability, nor does locking itself deploy or activate a strategy.

### Optional Zerodha integration

The application includes an optional Zerodha Kite integration and a Live Trading interface.

- The configured default is <code>paper</code> mode.
- In paper mode, the application creates an internal paper-order identifier and stores an execution audit record. It does **not** submit a paper order to Zerodha or simulate an exchange fill.
- Live order submission is a separate path. It requires <code>TRADING_EXECUTION_MODE=live</code>, <code>ENABLE_LIVE_TRADING=true</code> and an explicit <code>confirm_live=true</code> in the order request.
- The execution route requires a locked strategy version and records the associated strategy fingerprint and execution audit information.

This is an optional integration, not an autonomous AI trading system. Live execution is disabled by default and should not be enabled for a public demonstration or before appropriate authentication, authorisation, security and operational controls are in place.

---

## System architecture

The Research Cockpit separates the frontend, API, AI-assisted design and interpretation, deterministic research execution, and persistence.

~~~mermaid
flowchart TD
    USER[User] --> UI[React Research Cockpit]
    UI --> API[FastAPI]
    UI --> CHAT[AI Research Assistant API]

    API --> EXEC[Deterministic Research Executor]
    CHAT --> INTENT[Intent and experiment-reference resolution]
    INTENT --> GRAPH[LangGraph research designer]
    GRAPH --> VALIDATE[Pydantic validation and deterministic checks]
    VALIDATE --> APPROVAL[Human approval or rejection]
    APPROVAL --> EXEC

    EXEC --> DATA[Private GitHub historical data]
    EXEC --> ENGINE[Python research engine]
    ENGINE --> FEATURES[Feature and signal calculation]
    ENGINE --> TEMPORAL[Chronological stage evaluation]
    ENGINE --> COST[Estimated transaction costs]
    ENGINE --> BASELINE[Random baseline and p-value adjustments]
    ENGINE --> DIAG[Diagnostics and market context]

    DIAG --> RESULTS[Research evidence]
    RESULTS --> UI
    RESULTS --> GITHUB[Experiment and strategy records]
    CHAT --> SUPABASE[Sessions, messages, ledger and campaigns]
    EXEC --> SUPABASE

    EXEC --> JOBS[In-memory job/progress store]
    JOBS --> SSE[Server-Sent Events]
    SSE --> UI
~~~

### Main components

| Component | Responsibility |
|---|---|
| React frontend | Research configuration, assistant chat, progress, result visualisation, experiment history and strategy views |
| FastAPI | API routes, request validation, data access, research execution entry points and conditional integration routes |
| LangGraph workflow | Initial research design, proposal revision and follow-up design |
| Research-agent module | Structured semantic experiment proposals with provider configuration and deterministic guardrails |
| Python research engine | Features, signal conditions, temporal outcomes, benchmark alignment, costs, baselines and diagnostics |
| GitHub data adapter | Reads archived research data at a recorded repository revision |
| GitHub experiment store | Persists experiment, strategy and execution artefacts in the private data repository |
| Supabase | Assistant sessions, chat messages, research ledger, agent runs and campaign state |
| In-memory job store | Current process-local progress and result state for research jobs |
| Nginx and Docker Compose | Serves the built frontend and proxies API and SSE traffic to FastAPI |

### Persistence and reproducibility

The research executor records a data-repository commit revision, the applicable universe-file revision, the research-engine version and run timestamp in the research configuration. Historical data loaders use the recorded data revision when loading the files for that research run.

This improves traceability of the data and code configuration associated with an experiment. It does not make the research result fully reproducible independently of the private data repository, external service availability, model-provider behaviour or the recorded modelling assumptions.

The general research job/progress store is in memory and process-local. Supabase persists the assistant and campaign workflow state, but it does not turn the general job store into a durable distributed task queue.

---

## Technology stack

**Backend and research:** Python 3.11, FastAPI, Pydantic, pandas, NumPy, SciPy and pytest.

**Frontend:** React, JavaScript, Vite, CSS and React Markdown.

**Agentic AI:** LangGraph, Gemini-powered conversational design and interpretation, plus a separate provider-configurable research-agent module for Ollama, OpenAI and Gemini.

**Historical data and persistence:** Archived NSE bhavcopy and MTO/delivery data, NIFTY 50 benchmark history, GitHub REST API and Supabase.

**Market overview and context collection:** <code>yfinance</code> is used by selected market-context collection and recent index-quote functions.

**Deployment:** Docker, Docker Compose, multi-stage frontend build and Nginx reverse proxy.

**Optional integration:** Zerodha Kite Connect, with internal paper-order recording as the default execution mode.

---

## Repository structure

The following is a representative map of the core application and supporting modules, not an exhaustive file listing.

~~~text
Stock_scanner/
├── api/
│   ├── data/                    # GitHub-backed historical data access
│   ├── execution/               # Optional Zerodha integration and audit
│   ├── integrations/            # Supabase client
│   ├── research/                # Request models, executor, jobs and universes
│   ├── research_agent/          # Provider-configurable Agent 2 and guardrails
│   ├── research_assistant/      # Chat, interpretation and recommendation flow
│   ├── research_campaigns/      # Evidence, policy and campaign lifecycle
│   ├── research_workflow/       # LangGraph design workflow
│   └── main.py                  # FastAPI application and mode controls
├── research/
│   ├── engine/                  # Features, temporal evaluation, costs,
│   │                            # random baseline, diagnostics and regimes
│   ├── market_data/             # Historical index-context collection
│   └── reference_data/          # NSE equity reference-data utilities
├── indicators/                  # RSI and EMA calculations
├── fetch/                       # NSE and market-data acquisition
├── processing/                  # Bhavcopy, MTO and historical-data processing
├── backtesting/                 # Supporting backtesting utilities
├── strategies/
│   ├── strategy1/               # Market, sector and stock filter workflow
│   └── strategy2/               # Accumulation-oriented workflow
├── selector/                    # Existing recommendation-output selection
├── analysis/                    # Post-recommendation analysis and reporting
├── reports/                     # Excel and email reporting
├── commodities/silver/          # Separate silver-price monitoring workflow
├── frontend/
│   ├── src/components/          # Cockpit, assistant, experiments and strategies
│   ├── Dockerfile               # Multi-stage Vite + Nginx image
│   └── nginx.conf               # API and SSE reverse proxy
├── tests/                       # Research, AI workflow and campaign tests
├── .github/workflows/           # Data, analysis and silver workflows
├── Dockerfile                   # FastAPI image
├── docker-compose.yml           # Backend and frontend services
├── requirements.txt
└── README.md
~~~

---

## Run with Docker Compose

Docker Compose provides a containerised, read-only demonstration of the application. It intentionally runs the backend in Demo Mode; it does not enable the complete write-capable AI research and campaign workflow.

### Prerequisites

- Docker Desktop or Docker Engine with the Compose plugin.
- Access to the private <code>Mohak22/STOCK_SCANNER_DATA</code> repository.
- A GitHub token with read access to that private data repository.

### 1. Clone the application

~~~bash
git clone https://github.com/Mohak22/Stock_scanner.git
cd Stock_scanner
~~~

### 2. Configure the environment

**Windows PowerShell**

~~~powershell
Copy-Item .env.example .env
~~~

**macOS / Linux**

~~~bash
cp .env.example .env
~~~

Set <code>STOCK_SCANNER_DATA_TOKEN</code> in <code>.env</code> to a token that can read the private data repository. Do not commit the real <code>.env</code> file or expose its credentials.

### 3. Build and start the services

~~~bash
docker compose up --build -d
~~~

Open the frontend at <code>http://localhost</code>.

The Compose file maps host port <code>8001</code> to backend container port <code>8000</code>. The frontend's Nginx service proxies API requests internally to <code>backend:8000</code>.

| Service | Local address |
|---|---|
| Frontend | <code>http://localhost</code> |
| FastAPI | <code>http://localhost:8001</code> |
| API documentation | <code>http://localhost:8001/docs</code> |
| Health check | <code>http://localhost:8001/health</code> |

### 4. Inspect and stop the services

~~~bash
docker compose ps
docker compose logs -f
docker compose down
~~~

### Docker Demo Mode

The Compose configuration explicitly sets <code>DEMO_MODE=true</code>, overriding the value in <code>.env</code>. This is intentional. Demo Mode rejects non-GET/HEAD/OPTIONS requests and does not register the write-capable research execution, experiment, AI assistant, campaign or broker routers.

The containerised quickstart demonstrates the frontend and read-only data/API surface. It does **not** demonstrate the complete AI-assisted research workflow. For that workflow, use a trusted local development environment with the required credentials and database setup.

---

## Run locally for development

### Prerequisites

- Python 3.11.
- Node.js and npm.
- Git.
- Access to the private data repository.
- Gemini and Supabase credentials for the conversational AI and campaign workflow.
- Optional provider credentials for the separate research-agent module.
- Optional Zerodha credentials for broker integration.

### 1. Create and activate a Python environment

~~~powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
~~~

On macOS/Linux, activate with:

~~~bash
source .venv/bin/activate
~~~

Install backend dependencies from the repository root:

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

Start from <code>.env.example</code>. The principal settings are:

| Variable | Purpose |
|---|---|
| <code>DEMO_MODE</code> | Set to <code>false</code> only in a trusted local development environment to register write-capable routes |
| <code>FRONTEND_ORIGINS</code> | Allowed browser origins; the default local Vite origin is <code>http://localhost:5173</code> |
| <code>STOCK_SCANNER_DATA_TOKEN</code> | GitHub token for the private data repository; read access is needed for data loading, and write access is needed for experiment/strategy artefact persistence |
| <code>GEMINI_API_KEY</code> | Required by the Gemini-powered conversational router, designer and interpretation workflow |
| <code>RESEARCH_ROUTER_MODEL</code> | Optional model setting for the conversational router/designer |
| <code>RESEARCH_AGENT_PROVIDER</code> | Provider for the separate Agent 2 module: <code>ollama</code>, <code>openai</code> or <code>gemini</code> |
| <code>RESEARCH_AGENT_MODEL</code> | Optional model override for the configured Agent 2 provider |
| <code>OPENAI_API_KEY</code> | Required when Agent 2 is configured to use OpenAI |
| <code>OLLAMA_API_URL</code> | Optional Ollama chat endpoint override when using Ollama |
| <code>SUPABASE_URL</code> | Supabase project URL for assistant and campaign persistence |
| <code>SUPABASE_SERVICE_ROLE_KEY</code> | Server-side Supabase credential; keep it out of frontend code and version control |
| <code>TRADING_EXECUTION_MODE</code> | Defaults to <code>paper</code> for the optional Zerodha execution integration |
| <code>ENABLE_LIVE_TRADING</code> | Must be explicitly enabled for the live execution path; disabled by default |
| <code>ZERODHA_API_KEY</code>, <code>ZERODHA_API_SECRET</code>, <code>ZERODHA_ACCESS_TOKEN</code> | Credentials for the optional Zerodha integration |
| <code>LANGSMITH_TRACING</code>, <code>LANGSMITH_API_KEY</code> | Optional observability configuration; tracing is disabled in the example environment |

The conversational assistant and designer currently use Gemini and require <code>GEMINI_API_KEY</code>. Changing <code>RESEARCH_AGENT_PROVIDER</code> configures the separate Agent 2 module; it does not change the conversational designer's provider.

### Supabase database prerequisite

The application expects Supabase tables including <code>chat_sessions</code>, <code>chat_messages</code>, <code>research_ledger</code>, <code>agent_runs</code> and <code>research_campaigns</code>. Campaign proposal persistence also calls the <code>persist_langgraph_proposal_idempotent</code> database RPC.

**This repository does not currently provide a complete SQL migration/bootstrap directory for those tables and RPC.** A Supabase project with the expected schema and function must be provisioned separately. Supplying only the URL and service-role key is not sufficient to create that schema automatically.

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

Open <code>http://localhost:5173</code>. The Vite development proxy forwards <code>/api</code> requests to the local FastAPI backend on port <code>8000</code>.

Use <code>DEMO_MODE=false</code> only in a trusted development environment with the required credentials and Supabase schema configured. Restart the backend after changing environment variables. Do not expose an unauthenticated Development Mode server to the public internet.

---

## API and application modes

The FastAPI application exposes a read-only surface for system health, market overview, available dates, historical bhavcopy access, the feature registry, universe metadata and dataset information.

The following capabilities are registered only outside Demo Mode:

- Research execution and workflow endpoints.
- Experiment save, compare, lock and strategy-version endpoints.
- AI assistant, research-agent and campaign endpoints.
- Optional Zerodha execution endpoints.

The API documentation is available at <code>/docs</code> for the backend instance being used. In Docker Compose, use <code>http://localhost:8001/docs</code>; in local development, use <code>http://localhost:8000/docs</code>.

---

## Testing

Run the automated test suite from the repository root:

~~~bash
pytest -q
~~~

The tests cover areas including:

- Temporal evaluation, strict stage boundaries, missing symbol sessions, benchmark alignment and future-data invariance.
- Feature calculation, parameter normalization, universe selection and classification resolution.
- Transaction-cost calculations and date-stratified random-baseline behaviour.
- Bonferroni and Benjamini–Hochberg adjustments.
- Evidence-driven recommendation rules, evidence-reference validation and final-holdout restrictions.
- LangGraph design and research-intent handling.
- Assistant conversation persistence scenarios and idempotency behaviour.
- Campaign lifecycle, semi-automatic and automatic progression, cancellation and interrupted-run recovery.
- GitHub data-revision handling and repository interactions using controlled test doubles.

The maintainer reported **210 passing tests** in the latest local full-suite run. This is a maintainer-reported local result, not a claim that a hosted CI workflow independently verified the same commit. The repository also contains standalone Gemini and Supabase connection-check scripts; these are manual smoke checks, not pytest test cases that automatically verify live external services.

A passing test suite demonstrates the behaviours covered by the tests. It does not establish historical data completeness, model correctness for every possible input, strategy profitability or production security.

---

## Supporting pipelines in this repository

The Research Cockpit is the primary interview-facing product, but the repository also contains earlier and operational components.

### Historical data preparation

<code>processing/daily_data_processing.py</code> coordinates historical data preparation. It uses the fetch and processing modules to synchronise NSE bhavcopy and MTO/delivery files, process historical records, update stock data, maintain market/index context and refresh universe files. The pipeline accepts a data-as-of cutoff to keep its processing stages aligned to a specified date.

Relevant modules include:

- <code>fetch/history_synchronizer.py</code> and <code>fetch/nse_report_downloader.py</code>.
- <code>processing/bhavcopy_cleaner.py</code>, <code>history_processor.py</code> and <code>mto_processor.py</code>.
- <code>processing/master_universe_builder.py</code>.
- <code>research/market_data/market_context_collector.py</code>.
- <code>research/reference_data/nse_equity_security_master.py</code>.

### Existing stock-selection workflows

`orchestrator_main.py` runs Strategy 1, Strategy 2 and PIC_5, then passes their results to the recommendation selector and reporting flow.

- **Strategy 1** uses market, sector and stock analysis/filtering with RSI and EMA indicators.
- **Strategy 2** is an accumulation-oriented workflow that uses historical processed Bhavcopy data and NSE MTO/delivery information, calculates technical/volume/delivery features and ranks recommendations.
- **PIC_5 — Return >5% + RSI(9) 30–40** is the Research Cockpit-aligned forward-testing strategy. It applies `RETURN_1 > 5` and an inclusive `30 <= RSI_9 <= 40` filter to the current Nifty 500 constituent snapshot. It uses the shared Research Engine for feature calculation and condition evaluation. Its signal close comes from NSE daily Bhavcopy; a same-recommendation-date Yahoo Finance one-minute close is fetched separately as an optional entry-price snapshot. [See the PIC_5 strategy README](strategies/pic_5_rsi_30_40/README.md) for its data conventions, outputs, integration and limitations.

Strategy 1 and Strategy 2 continue to run and retain their individual outputs. The current `selector/select_best_strategy.py` explicitly selects the result named `PIC_5 - RSI_30_40` for the final recommendation file. This is a configured workflow choice, not a statistical optimiser or evidence that PIC_5 is more profitable than the other strategies.

PIC_5 is a daily forward-testing signal workflow, not the Research Cockpit's chronological experiment evaluator. Its use of a current Nifty 500 snapshot does not reconstruct historical index membership and can introduce survivorship or membership bias when older data is examined. The signal rule itself does not prove a trading edge.

### Recommendation analysis and reporting

The <code>analysis/</code> and <code>reports/</code> packages load saved recommendation outputs, calculate subsequent returns, save analysis results, generate Excel reports and send email summaries.

### Backtesting utilities

The <code>backtesting/</code> package contains supporting market-data repositories, strategy/experiment runners, metrics calculation and historical-data utilities. These are separate supporting modules; the Research Cockpit's principal chronological evaluation path is implemented under <code>api/research/</code> and <code>research/engine/</code>.

### Silver-price monitoring

<code>commodities/silver/</code> is a separate workflow. It downloads a configured MMTC silver-price PDF, extracts the displayed price, saves price history and sends an email alert when the configured price band changes.

### GitHub Actions workflows

The repository includes several operational workflows with different trigger states:

| Workflow | Current trigger/configuration |
|---|---|
| <code>Analysis.yml</code> | Weekday schedule and manual dispatch; runs recommendation analysis/reporting and pushes generated outputs to the private data repository |
| <code>daily_data_preparation.yml</code> | Manual dispatch; the schedule trigger is currently commented out |
| <code>schedule.yml</code> | Manual dispatch; runs the existing stock-scanner orchestrator and publishes generated outputs |
| <code>silver_tracker.yml</code> | Scheduled execution and manual dispatch |

Do not assume the daily data-preparation or main stock-scanner scheduler workflow runs on a timer: their schedule triggers are not currently active in the workflow files.

---

## Important assumptions and limitations

These limitations are material to interpreting research outputs and operating the application.

1. **Close-price entry is a proxy.** A signal-date close may not be executable after the completed session is observed. Next-session opening execution is not simulated.
2. **Slippage is assumed.** It is not estimated from historical bid/ask spreads, order-book depth, market impact or broker fills.
3. **Transaction charges are estimates.** Actual broker-specific charges, rounding, minimum fees and applicable schedules may differ.
4. **Random-baseline p-values are nominal.** Serial dependence, overlapping outcomes and cross-security dependence are not fully corrected.
5. **Multiple-testing scope is limited.** Adjustments cover valid horizons within one run and stage, not all research experiments or parameter choices over time.
6. **Universe history is imperfect.** The all-stocks Research Cockpit uses today's liquidity-screened master universe for historical periods, so historical results can contain survivorship and universe-selection bias. Sector classifications and Nifty constituent snapshots are also current rather than historical.
7. **Data completeness is not certified.** Session-coverage checks can identify missing whole sessions relative to the benchmark, but cannot independently prove that every security record is present, accurate or complete.
8. **Survivorship sensitivity is descriptive.** The top-10%-symbol exclusion uses realised outcomes from the same sample and is not a formal survivorship-bias correction.
9. **Historical relationships may not persist.** Market structure, liquidity, transaction costs, regulation and participant behaviour change.
10. **Portfolio constraints are not fully simulated.** Signal-level returns are not a complete portfolio backtest with capital allocation, position sizing, concurrent positions, liquidity constraints, partial fills or portfolio drawdown.
11. **General research job state is process-local.** The in-memory job store is not a durable distributed queue. Supabase campaign persistence does not remove every multi-service recovery edge case.
12. **Private services are required for full reproduction.** The historical data repository is private, and the expected Supabase schema/RPC must be provisioned separately.
13. **No strategy-performance claim is made.** A documented, reproducible and independently reviewed end-to-end research case study has not yet been published as part of this release.

---

## Security and safe operation

- Never commit <code>.env</code>, access tokens, API keys, service-role keys or broker credentials.
- Use GitHub tokens with only the permissions needed for the selected workflow. Read-only Docker Demo Mode needs data-repository read access; experiment and strategy persistence requires repository write access.
- Keep <code>SUPABASE_SERVICE_ROLE_KEY</code> on the backend. Never put it in frontend configuration or browser code.
- Demo Mode is the safe default and rejects non-read operations.
- **The current API does not implement end-user authentication/authorisation.** Supabase service-role access is a server-side database credential; it is not a login or user-permission system. CORS origin restrictions and Demo Mode are not substitutes for authentication.
- Run Development Mode only in a trusted, access-controlled environment. Do not expose it directly to the public internet.
- The optional broker integration defaults to paper mode. Live execution requires explicit configuration and request-level confirmation, but this does not replace the need for robust authentication, authorisation, secrets management, operational monitoring and independent security review.
- Do not use the project for live order execution until the product-wide security and operational controls have been implemented and reviewed.

---

## What this project demonstrates

Stock Scanner brings together several engineering areas in one working codebase:

- **Quantitative research engineering:** Configurable hypotheses, causal feature calculations, strict chronological evaluation, benchmark alignment and explicit execution assumptions.
- **Applied statistics:** Random-sampling baselines, nominal p-values, multiple-testing adjustments, sample-quality checks and careful interpretation of uncertainty.
- **Applied AI engineering:** LangGraph orchestration, structured model outputs, provider integration, evidence-grounded interpretation and deterministic validation.
- **Agent/workflow engineering:** Human approval boundaries, bounded campaign progression, evidence-reference checks, idempotent persistence patterns and restart recovery.
- **Backend engineering:** FastAPI, Pydantic contracts, background research execution, progress reporting, SSE and integration boundaries.
- **Full-stack development:** React Research Cockpit, configurable forms, result visualisation, chat interface, experiment history and strategy views.
- **Data engineering:** Historical NSE data ingestion and processing, GitHub-backed data access, universe maintenance and data-revision provenance.
- **Delivery and operations:** Docker, Docker Compose, Nginx reverse proxy, environment-based configuration and GitHub Actions workflows.

### Resume-ready project description

**Stock Scanner — AI-Assisted NSE Equity Research Platform**

- Built a configurable NSE equity research platform using FastAPI, React and Python, supporting feature-based signal construction and chronological development, validation and optional final-holdout evaluation.
- Implemented research controls including benchmark-aligned close-to-close outcomes, configurable transaction-cost estimates, date-stratified random baselines, Bonferroni and Benjamini–Hochberg adjustments, feature diagnostics and market-regime analysis.
- Integrated a LangGraph-based AI research workflow with structured experiment proposals, deterministic Pydantic validation, evidence-grounded interpretation, approval controls and bounded research campaigns.
- Implemented experiment persistence and strategy versioning with GitHub-backed records, Supabase workflow state, reproducibility metadata and recovery handling.
- Containerised the web application using Docker Compose, a multi-stage React build, Nginx reverse proxy and FastAPI backend.

---

**Disclaimer:** Stock Scanner is an independent software and quantitative-research project for educational, analytical and experimental use. Historical backtests are sensitive to data quality, evaluation conventions, modelling assumptions, selection effects and repeated experimentation. They do not guarantee future results and are not investment advice or a recommendation to buy or sell securities.
