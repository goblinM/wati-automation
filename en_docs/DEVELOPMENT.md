# Local development and verification

## Run locally

Use two terminals from the project root. The verified environment is Python 3.10 and Node.js 24. Run a single FastAPI worker so builds and simulations share the same in-memory workspace. Restarting the backend clears all build and run IDs.

**Terminal 1 — backend**

```sh
cd backend
python3.10 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — frontend**

```sh
cd frontend
npm ci
npm run dev
```

Open the local URL printed by Vite. **Sample library → Buyer or seller → Load sample** exercises the app without model credentials. Send `Hi` with **New contact** selected, choose `buyer`, then restart and try `seller`. The API schema and interactive routes are available at [local FastAPI docs](http://127.0.0.1:8000/docs).

Installation uses the backend [runtime dependencies](../backend/requirements.txt), [development dependencies](../backend/requirements-dev.txt), and frontend [lockfile](../frontend/package-lock.json).

## Model configuration

For **Generate flow**, clarification, resume, and revision, configure a model that supports one required function call per turn. Set the variables in the shell that launches the backend. The application reads its process environment. A `backend/.env` file on its own has no effect.

| Variable | Read by | Purpose |
| --- | --- | --- |
| `LLM_API_KEY` | Backend model gateway | Required credential for a live build or revision. |
| `LLM_MODEL` | Backend model gateway | Model identifier. The application default is `gpt-4o-mini`. |
| `LLM_API_URL` | Backend model gateway | Optional OpenAI-compatible API base URL, including any version path required by the provider. If unset, the SDK handles its base URL, including `OPENAI_BASE_URL` when present. |
| `WATI_BACKEND_URL` | Vite dev and preview servers | Backend origin. Defaults to `http://127.0.0.1:8000`. Vite removes the browser's `/api` prefix before forwarding. |

For a local `backend/.env` written as trusted shell assignments, run the following from `backend/` **before** starting Uvicorn. Alternatively, export the variables directly in that shell. Keep the key in the backend environment.

```sh
set -a
source ./.env
set +a
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a different backend port, run the following commands from `backend/` and `frontend/` respectively.

```sh
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8174
```

```sh
WATI_BACKEND_URL=http://127.0.0.1:8174 npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

## Diagnose a blocked build or unexpected run

| Symptom | What to inspect | How to continue |
| --- | --- | --- |
| **Build paused** with `MODEL_NOT_CONFIGURED` | Check that `LLM_API_KEY` was exported to the backend process. The frontend does not read it. | If you restart the backend with the credentials loaded, click **Generate flow** again. IDs from the previous process expire. To exercise the simulator immediately, load a sample. |
| Timeout, provider failure, or three model calls exhausted | Expand **Build log** and check `recovery.reason`, the last tool result, revision, and saved answers. | When the process is still running, use **Continue building** on the same build after the cause is resolved. The next request receives a fresh call budget. |
| Clarification or revision returns 409 | Check the active `question_id`, the latest ready `base_revision`, and the flow/revision of any cited run. | Submit the active question or the change against the current ready revision. A saved answer is already part of the checkpoint. |
| A returning customer cannot start a sample | Inspect the audience and keyword in **Steps** and the individual `trigger_check` results. | On **Timed welcome**, new and returning contacts can send `DEMO`. On **New contact guide**, both the new-contact flag and keyword must match. |
| A customer reaches the wrong branch | Compare the checked graph with the original request. Then inspect the run's revision, event, question reply, `branch_taken`, and action. | If the graph misstates the rule, revise it. If the fixed graph executes incorrectly, run the simulator test with the same inputs. |
| The UI cannot reach the API | Check the backend address and Vite proxy target. Compare the browser's `/api/samples` with FastAPI's `/samples`. | Start the backend on the configured port and restart Vite after changing its target. |

## Test commands

| Directory | Command | What it verifies |
| --- | --- | --- |
| `backend/` | `WATI_LIVE_TEST=0 .venv/bin/python -m pytest -q -rs` | Flow validation, explanations, deterministic execution, tool protocol, scripted repair, clarification, recovery, version conflicts, and HTTP behavior |
| `frontend/` | `npm test` | Request selection, customer and representative chat, choices, clickable links, trigger feedback, and replay boundaries |
| `frontend/` | `npm run build` | Vue component compilation and production bundling |
| `backend/` | `WATI_LIVE_TEST=1 .venv/bin/python -m pytest -q tests/test_live_model.py` | Two opt-in calls-through-the-builder scenarios using the configured provider. These exercise generation for a fresh keyword with a seven-minute delay and a buyer/seller rule with distinct links and a named handoff. |

For manual acceptance, use the [customer scenarios](MVP.md#acceptance-scenarios) and [clarification and recovery sequence](MVP.md#clarification-and-recovery). To assess model interpretation, use the [prompt evaluation cases](INTENT_PROMPT.md#behavioral-evaluations). A passing sample run verifies execution of the supplied graph. A scripted gateway exercises the tool protocol and error handling with controlled inputs.

## Verification record

**Documentation refresh, December 1, 2026.** These checks ran against the project files used for this guide, with Python 3.10.6 and Node.js 24.14.0.

| Check in this refresh | Result |
| --- | --- |
| `WATI_LIVE_TEST=0 .venv/bin/python -B -m pytest -q -rs -p no:cacheprovider` | 52 tests and 17 subtests passed. The two opt-in live provider tests were skipped. |
| `npm test` and `npm run build -- --outDir <temporary-directory>` | All 12 frontend tests passed. Vite compiled the production bundle successfully. |
| Execute the JSON fixtures printed in Architecture and MVP with `validate_flow`, `start_run`, and the applicable `reply_run` | Both graphs passed validation. The product question appeared at 600 virtual seconds and saved `Camera`. The guide arrived at 1,200 seconds. |
| Load all three samples through FastAPI and run each with both contact types and each of `DEMO` and `hello` | All 12 outcomes matched the [audience matrix](TODO.md#current-audience-coverage). |

**Earlier project checks.** These results were recorded during implementation. Browser observations and provider behavior below refer to those sessions.

| Date and change | Recorded evidence |
| --- | --- |
| Nov 30 · initial build | 28 backend tests and 11 subtests, three frontend tests, dependency check, and production build passed. Chrome exercised prebuilt graphs and, with a scripted gateway, multi-turn recovery and replay after a fallback change. Live evaluation was skipped. |
| Dec 1 · backend split | 30 backend tests and 11 subtests passed. The OpenAPI contract, model tool definitions, and system prompt matched across the split. The SDK checks covered the `LLM_*` settings and base-URL fallback. |
| Dec 1 · entry and customer chat | 39 backend tests and 11 subtests, seven frontend tests, and production build passed. A clean install passed dependency checks. Desktop and 390-pixel Chrome checks covered natural openings, trigger misses, and restart. Two provider scenarios passed in a separately enabled run. |
| Dec 1 · choice handling | 44 backend tests and 17 subtests, eight frontend tests, and production build passed. Desktop and narrow-screen Chrome trials covered buttons, typed choices, and ambiguous replies. The two provider tests also passed in that session. |
| Dec 1 · product page and named handoff | 51 backend tests and 17 subtests, 11 frontend tests, and production build passed. Live generation used separate synthetic URLs, Retail Sales, and Jordan Park. Browser checks used a scripted gateway for deterministic settings changes. |
| Dec 1 · review controls and seller follow-ups | 52 backend tests and 17 subtests, 12 frontend tests, and production build passed. At desktop and 390-pixel widths, Chrome checks covered the sample library, keyboard-accessible review details, two seller follow-ups with one guide delivery, and a buyer handoff after restart. |

Two reproduced limits affect future rollout. The keyword check establishes that the word occurs in operator input. A candidate can still misuse the reply option `buyer` as an opening trigger. Also, two identical reply requests can answer two consecutive questions if they arrive in sequence. Channel delivery needs message deduplication or a reply token tied to the pending turn. [Production backlog](TODO.md)
