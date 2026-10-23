# CCNA Study Coach — Chapter 6: Testing the First Agent

Run retained positive/adverse cases and distinguish a local learning gate from production qualification.

This is a complete, independently runnable local repository, not a runtime link
to a neighboring chapter. The common three-policy comparison remains available
as a baseline; **Chapter lab** is the distinct learning capability for this chapter.
No commit, remote repository, independent content approval or production
qualification is implied.

## Start with Docker Compose

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD to a fresh local value. Do not commit .env.
docker compose up --build -d
docker compose ps
```

Open <http://127.0.0.1:8285> and select **Chapter lab**.
Swagger: <http://127.0.0.1:8285/api/docs>.
The **APIs** screen displays the actual OpenAPI inventory.

Each service has its own container: React/nginx, FastAPI, study agent,
course MCP server and PostgreSQL, plus a one-shot ingest job.
The seed job owns the shared Python image build. Its successful exit is expected.
Database, agent and MCP ports are private to the Compose network.
If the default subnet overlaps an existing network, set `PILOT_SUBNET` explicitly.
Use `UI_PORT` for an alternate host port. Do not prune other projects.

## Learn by changing one thing

1. Read **Knowledge Base → About this Project**, then **Concept Preview**.
2. Run the chapter lab's normal path and inspect the returned evidence.
3. Try an adverse input: one read, an invalid prefix, a stale revision,
   an insufficient architecture allowance, or a failed evaluation dependency.
4. Explain why the boundary rejects that work before taking the seven-question
   **Check My Understanding** self-check.
5. Inspect **Code Explained** and the typed schemas in Swagger.

See [chapter lab](docs/chapter-lab.md), [architecture](docs/architecture.md),
[API notes](docs/api.md), and [workshop](docs/workshop.md).

## Data and versions

Six **original starter lessons**, one per current CCNA v1.1 domain, and twelve
original practice questions are ingested with source hashes and provenance.
They do not cover every exam objective and are not independently reviewed.
Inspect the actual source text in **Ingested corpus**.
The announced v2.0 blueprint is a separate track, not a relabeling of this corpus.
No Cisco courseware, labs or exam dumps are bundled.

## Verification

Use Python 3.12 for the service lock and Node 22.12+ (the container pins 22.21.0)
for the UI build. The new chapter template updates Vite to 8.3.5 and its React
plugin to 6.1.2; this does not modify Chapter 1's frozen source or dependency lock.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
.venv/bin/python -m pytest -q -p no:cacheprovider
cd frontend
npm ci
npm run build
cd ..
python3 scripts/verify_runtime.py
python3 scripts/verify_chapter.py
```

Browser checks use `frontend/tests/browser.mjs`; set `BASE_URL` to the running
chapter URL and `CHROME_PATH` to an installed Chrome executable.
Generated evidence belongs under `docs/evidence/`; screenshots under
`screenshots/`. Test reports must match this source revision.

## Provider and operational boundaries

`PROPOSAL_MODE=deterministic` is the default: no model credentials are needed.
To opt into Azure proposals, use `PROPOSAL_MODE=azure` and configure the
`AZURE_OPENAI_*` placeholders in the ignored environment file. No provider
failure silently falls back. This batch's measured acceptance uses deterministic
mode, not live-Azure qualification. Pure IPv4 arithmetic never needs a model.

Practice sessions in Chapter 4 are single-user durable state, **not**
authentication. ADRs and evaluation reports are ephemeral unless downloaded.
There is no migration framework, production identity boundary, load qualification
or multi-region guarantee here. LangChain, LangGraph and Temporal remain deferred
to the chapters that introduce them; they are not falsely shown as deployed.

Stop only this stack with `docker compose stop`. `docker compose down` preserves
its named data volume; deleting that volume destroys retained practice/comparison
state and is not part of the normal workflow.

## Repository names and existing Docker data

Repository folders use `chNN-...` names. Run Docker Compose from this repository.
The explicit `name:` in `compose.yaml` intentionally stays unchanged when the
folder is renamed, preserving existing containers, networks and PostgreSQL
volumes. Keep the same private environment file and project name when reusing
data; a different `-p` selects a separate project and its resources.
