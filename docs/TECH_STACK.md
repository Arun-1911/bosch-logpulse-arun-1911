# Technology Stack

**Status:** The stack was selected in Phase 1 and installed in Phase 2. Versions shown are the ones actually installed and locked (`backend/requirements.lock`, `frontend/package-lock.json`).

## Selection criteria
Each option was scored on these criteria:
1. Fit with the problem
2. Performance
3. Reliability
4. Development speed
5. Ease of integration
6. Documentation
7. Community
8. Compute needs
9. Deployment complexity
10. Licence and cost
11. Maintainability
12. Ability to deliver every feature

The guiding constraint: one developer, a hackathon timeline, local demonstration on Windows, and no Docker on the development machine.

## Selected stack

| Layer | Choice (version) | Why | Alternatives rejected |
|---|---|---|---|
| Analytics language | **Python 3.13** | Strongest ecosystem for statistics, machine learning and log mining. Fast to iterate. | Go or Rust: faster, but weak ML ecosystems. JVM: heavier toolchain. |
| DataFrames | **Polars 2.2.0** | Vectorised regex parsing and columnar group-bys. 4.7 M BGL lines parse in seconds; Arrow-native handoff to DuckDB. | pandas: slower, heavier on memory. Spark/Dask: cluster tools that are overkill for under 1 GB. |
| Storage / query | **DuckDB 2.0.1** (embedded file) | An analytical SQL engine with no server to run. Fast aggregations for dashboards and the advisor's read-only queries. One file is easy to reproduce. | PostgreSQL/Timescale: needs a server. SQLite: row store, slow analytics. Elasticsearch: heavy, built for search rather than analysis. |
| Log template mining | **Drain3 0.9.11** | Online Drain algorithm, which fits our causal, time-ordered evaluation. A standard reference method. | Spell, IPLoM (older); LogPPT/LLM parsers (GPU or API cost, not deterministic). An in-house Drain fallback is planned if Drain3 misbehaves. |
| Machine learning / statistics | **scikit-learn 1.9.1, SciPy 1.18.1, NumPy 2.5.5** | Robust statistics (median/MAD), Isolation Forest, PCA, Fisher's exact test, Poisson confidence intervals. Explainable and fast on CPU. | PyTorch DeepLog/LogAnomaly: deep sequence models are not justified with only 4 OpenStack positives, are harder to explain, and need tuning. |
| Graph | **NetworkX 3.7** | Declared for graph analysis but **not used**: Phase 3d incident grouping is a plain union-find, and the Phase 4a root-cause analysis tests each hypothesis directly against earlier data without graph search. It can be removed from the dependencies if nothing in Phase 4b needs it. | Neo4j: an extra server for no real gain at this scale. |
| API | **FastAPI 0.165.2 + Pydantic 2.14.4 + Uvicorn 0.55.0** | Typed, validated contracts; automatic OpenAPI docs at `/docs`; easy to test. | Flask (no built-in validation), Django (too heavy), gRPC (needs a browser proxy). |
| CLI | **Typer 0.29.3** | Readable commands for fetch, ingest, analyse and serve. | argparse (more boilerplate). |
| AI advisor | **Anthropic SDK 2.17.0**, `claude-opus-5-5`, a single tool-using agent on the Messages API (hand-written loop, strict tool schemas, server-side refusal fallback, prompt caching), plus an offline deterministic mode | The answer is grounded in typed tools over stored results. Offline mode means the demo never depends on an API key. The loop is written out instead of the SDK's beta tool runner so every tool result passes through the citation recorder and tests can drive it over a mocked transport. Managed Agents was not used: the tools read a local DuckDB file and the loop is short. | LangGraph, CrewAI or AutoGen multi-agent setups: more moving parts and less predictable, while the analysis pipeline is already deterministic. Vector-database RAG: the corpus is small and structured, so tools beat embeddings. |
| Frontend | **React 19.3 + TypeScript 5.9 + Vite 8.4** | Fast development loop; strong typing that mirrors the backend contracts. | Streamlit/Dash: quick, but limited for a polished, interactive multi-view product. Next.js: server rendering isn't needed. |
| Data fetching | **TanStack Query 5.108** | Caching plus loading and error states by default. | Hand-rolled fetch state. |
| Routing | **React Router 8.5** | Standard client-side routing. | – |
| Charts | **Apache ECharts 6.1** | Time series, heatmaps and large datasets with canvas rendering. | Recharts (SVG, slow on large series), Plotly (heavy bundle). |
| Graph view | **Cytoscape.js 3.35** | Interactive evidence graphs with layouts. | vis-network, D3 hand-built. |
| Styling | **Tailwind CSS 4.3** | Consistent design tokens, fast to build with. | Component kits that are heavier to theme. |
| Testing | **pytest 9.2 + pytest-cov 7.1, Vitest 5.1 + Testing Library, ruff 0.17.6, Playwright 1.65 (Chromium)** | Fast, standard tooling. Coverage is reported. Playwright runs the real backend and dashboard; it found a bug the jsdom unit tests could not. | – |
| CI | **GitHub Actions** | Lint, test and build on every push and pull request. | – |
| Deployment | **Local scripts** (`scripts/setup.*`, `dev.*`, `test.*`) | Docker is not installed on the development machine, so a Docker path can't be verified. Native scripts are reproducible on Windows and Linux. | Docker Compose (may be added later, clearly marked as unverified locally). Kubernetes (unnecessary). |

## Architecture choice: modular monolith
- **One Python package** with strict module boundaries, plus a separate SPA.
- **Why not microservices:** they add network failure modes, deployment work and contract versioning, with no benefit at this data size (under 1 GB).
- See [ARCHITECTURE.md](ARCHITECTURE.md).

## Official documentation
- Python: https://docs.python.org/3.13/
- Polars: https://docs.pola.rs/
- DuckDB: https://duckdb.org/docs/
- Drain3: https://github.com/logpai/Drain3
- scikit-learn: https://scikit-learn.org/stable/
- SciPy: https://docs.scipy.org/doc/scipy/
- NetworkX: https://networkx.org/documentation/stable/
- FastAPI: https://fastapi.tiangolo.com/
- Pydantic: https://docs.pydantic.dev/
- Anthropic API: https://docs.anthropic.com/
- React: https://react.dev/
- Vite: https://vite.dev/
- TanStack Query: https://tanstack.com/query/latest
- React Router: https://reactrouter.com/
- Apache ECharts: https://echarts.apache.org/
- Cytoscape.js: https://js.cytoscape.org/
- Tailwind CSS: https://tailwindcss.com/docs
- Vitest: https://vitest.dev/
- pytest: https://docs.pytest.org/
