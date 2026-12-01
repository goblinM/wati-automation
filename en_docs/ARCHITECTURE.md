# Architecture and contracts

The agent builds the customer-service flow. A deterministic engine executes it. A ready revision contains one Flow JSON graph. The English explanation traverses that graph, and each simulation freezes its nodes and edges. This lets an operator compare a sentence in the review with the step a customer actually reached.

```mermaid
flowchart LR
    UI[Vue workbench] --> API[FastAPI routes]
    API --> Builder[Bounded build loop]
    Builder <--> Model[Model gateway]
    Builder --> Tools[Check, clarify, finish]
    Tools --> Graph[Flow validation and explanation]
    Tools --> State[In-memory workspace]
    API --> Run[Deterministic simulator]
    State -->|Ready revision| Run
    Run -->|Messages and trace| API
```

## Components and ownership

| Responsibility | Implementation | When to change it |
| --- | --- | --- |
| Operator workspace and customer chat | [Workbench](../frontend/src/App.vue), [business details](../frontend/src/components/BusinessDetails.vue), [review](../frontend/src/components/FlowReview.vue), [simulator panel](../frontend/src/components/Simulator.vue), [client and replay](../frontend/src/flow.js) | Change form inputs, display of validation, accessible review controls, or replay behavior. Execution decisions come from returned snapshots. |
| Application and HTTP contracts | [Application factory](../backend/app/main.py), [routes](../backend/app/api.py), [request and build response models](../backend/app/schemas/api.py) | Validate public inputs, claim a build before awaiting the model, reject state conflicts, and return checkpoints. Tests can inject a gateway through `create_app(gateway=...)`. |
| Model-assisted authoring | [Prompt and checkpoint](../backend/app/prompts/builder.py), [tool definitions](../backend/app/schemas/tools.py), [model gateway](../backend/app/llm/gateway.py), [orchestrator](../backend/app/builder/orchestrator.py), [tool handlers](../backend/app/builder/tools.py) | Change how the model proposes, repairs, clarifies, or finishes a graph. The gateway adapts one provider response. The orchestrator owns the budget and feedback loop. |
| Flow semantics | [Flow schema](../backend/app/schemas/flow.py), [graph validation and explanation](../backend/app/flow.py) | Define trigger and node fields, edge rules, resource provenance, and the meaning of an existing graph. The model's candidate schema comes from the same Flow model. |
| Simulation | [Run interpreter](../backend/app/simulator.py) | Change trigger checks, reply matching, virtual time, handoff, or trace events. This module can run a fixed graph without a model or network. |
| State and examples | [Workspace](../backend/app/state.py), [sample library](../backend/app/samples.py) | The workspace indexes builds by `flow_id` and runs by `run_id`. Explicit sample loading creates a checked draft from bundled data. |

The composition root, injectable gateway, and testable orchestration reflect design patterns used in the sibling CI Assistant project. Here each HTTP request runs a short tool loop. A later clarification, revision, or resume request continues the same in-memory build. Keep one backend worker for this demo.

## Build lifecycle

The backend saves the operator's request and allocates a flow ID before the first model call. It gives the model the request, current business settings, saved answers and changes, simulation observations labeled by source, candidate, version counters, issues, and last tool result. Each request allows **three model calls**, one tool action per call. The SDK timeout is 30 seconds with zero automatic retries. The orchestrator also applies a 35-second limit to each gateway call.

| Tool | State change and feedback |
| --- | --- |
| `check_flow(candidate)` | Saves the submitted finite JSON graph as the next `revision`, including a candidate with validation errors. Sets `checked_input_version` to the current `input_version` and returns the revision and issues. Diagnostics include `code`, `severity`, `message`, and a nullable `node_id`. |
| `ask_user(question, fields)` | Creates a new `question_id` and returns `needs_input`. A question can cover several missing facts. When current errors all point to one node, the UI can highlight it. |
| `finish(revision)` | Requires an existing candidate, a check against the current input, the latest revision, and zero blocking errors. Generates its explanation and returns `ready`. A successfully revised sample now has `source: "model"`. |

Within a request the orchestrator pairs each tool result with its original call ID and sends it back for the model's next decision. Model, protocol, tool, and budget failures produce `blocked` with a reason, message, and `can_resume`. The build log records the actions actually taken. Starting another request for a recoverable checkpoint gives the model a fresh budget.

**Two counters protect different things.** `input_version` starts at 1 and increments when the server accepts a clarification or change. `revision` starts as null and increases on each saved candidate check. Resuming consumes neither an answer nor an input version. A finish attempt against older facts returns `STALE_INPUT`. A finish attempt naming a different revision after a current check returns `STALE_REVISION`.

| Example checkpoint | What the operator receives | Next action |
| --- | --- | --- |
| Missing guide URL before any check | `needs_input`, `flow: null`, `revision: null`, question ID and fields, no related node | Submit a clarification using that flow and question ID. |
| Candidate checked with `link: null` at `guide` | `needs_input`, a reviewable graph and revision, `MISSING_RESOURCE`, and, for this single error, `question.node_id: "guide"` | Supply the link. The candidate must be checked against the new facts before it can run. |
| Two answers saved, latest check predates both, then a timeout | For example, `input_version: 3`, `checked_input_version: 1`, `revision: 1`, saved answers, and `recovery.reason: "MODEL_TIMEOUT"` | Resume the same build. The next successful check records input version 3. |

## Flow JSON

A graph has one `trigger`, an `entry` node ID, a nonempty `nodes` array, and an `edges` array. IDs must be unique and both ends of every edge must exist. The incoming event supplies a nonblank message and a boolean `is_new_contact`.

| Trigger | Entry rule |
| --- | --- |
| `new_contact_message` | Any nonblank first message from a new contact |
| `keyword` with `keyword` and optional `new_contact_only` | Whole opening message equals the keyword after trimming and case folding. A missing `new_contact_only` defaults to false, so the rule covers both audiences. If true, both checks must pass. |

| Node type | Parameters | Execution |
| --- | --- | --- |
| `send_message` | `text`, optional `link` and `resource_key` | Sends text and a configured link. Omit `link` for plain text. An explicit null marks a missing link. `resource_key` can identify `product_url` or `seller_guide_url`. |
| `ask_question` | `text`, `save_as` | Pauses for the customer, then stores their reply under the variable name. A question with no successor still waits for its answer. |
| `condition` | `variable`, optional `match_mode` of `choice` or `exact` | Reads a previously assigned value. Each explicit branch has `equals`. One optional default edge has `default: true`. |
| `assign_to_team` | `team`, optional `assignee` | Records the destination and advances. A team-only handoff omits the assignee. An explicit null marks a required name still to be supplied. On normal path completion the last assigned representative or team joins the chat. |
| `wait` | Positive integer `duration`, `unit` of `seconds`, `minutes`, or `hours` | Advances the run's virtual clock on the current path. The customer never has to wait in real time. |

A non-condition node may have at most one unlabeled outgoing edge. Conditions need at least one explicit branch. Errors include dangling edges, duplicate IDs or normalized branch labels, conflicting defaults, invalid durations, and reading a variable before assignment on any path that reaches the condition. Missing defaults, unreachable steps, and reachable loops are warnings. A run stops after 100 node visits if it would continue.

The operator's request, clarification answers, change instructions, and current business details provide the source for links and handoff targets. The validator checks absolute HTTP(S) links, checks labeled resources against their current setting when supplied, and checks names against settings or operator text. The build tool also checks that a proposed keyword occurs in operator text. A word can occur as a reply option even when the operator never intended it as a trigger. Verify intent by running a natural opening and both branches.

**Example graph — timed welcome.** Use `DEMO` as the opening message, inspect the clock at the question, then reply `Camera`.

```json
{
  "trigger": {"type": "keyword", "keyword": "DEMO"},
  "entry": "welcome",
  "nodes": [
    {"id": "welcome", "type": "send_message", "text": "Welcome!"},
    {"id": "delay", "type": "wait", "duration": 10, "unit": "minutes"},
    {"id": "product", "type": "ask_question", "text": "Which product would you like to see?", "save_as": "product"}
  ],
  "edges": [
    {"from": "welcome", "to": "delay"},
    {"from": "delay", "to": "product"}
  ]
}
```

The runnable [sample definitions](../backend/app/samples.py) also include the full buyer/seller graph with separate business URLs and a named handoff. A compact graph combining both entry restrictions appears in [MVP acceptance](MVP.md#clarification-and-recovery).

## Customer replies and run state

The first message always belongs to the opening event. It is evaluated once and gets its own `trigger_check` trace, including each applicable criterion. The simulator then advances to a question or terminal outcome. A reply belongs to the pending question. It never re-evaluates the trigger.

A direct question followed by a condition on its `save_as` variable exposes its `equals` labels in `current_question.options` unless `match_mode` is `exact`. Existing direct question graphs that omit the mode keep this behavior. Other conditions with no mode compare whole values. A choice accepts the exact label or one clear option in an English sentence. Multiple options, common negation, or uncertainty around a mentioned choice can prompt another selection. A reply containing no label takes the configured default or stops. Matching is lexical. For example, “My friend is a buyer” can match `buyer`. Use `exact` when the business rule requires a whole-answer comparison.

| Run status | Meaning and allowed input |
| --- | --- |
| `not_triggered` | The opening event failed at least one check. The run records the customer message and checks. Sending again from the UI starts a new run. |
| `waiting_reply` | The bot has asked a question. Customers can type or use offered choices. The snapshot preserves ambiguous attempts for replay. |
| `completed` | The path ended. Customers can continue leaving messages on this run. Each adds a `post_completion_message` trace without repeating the automation. |
| `handed_off` | The path ended with an assignment. A system event and greeting appear once. The customer and representative can now exchange messages. The backend derives the representative's display name from this run. |
| `stopped` | An uncovered answer or the execution limit stopped progress. `unmatched_answer` identifies the node and original reply when a condition has no matching path. |

Each run has independent messages, trace, trigger event, question replies, variables, and `virtual_seconds`. **Restart** clears the local conversation and the next opening creates a new run. **Retest** starts a run on the revised graph and replays the original event and saved question answers. It checks both node ID and whitespace-normalized question wording before submitting each reply. A changed question, missed trigger, or an early end is visible to the operator. Post-completion and sales chat remain part of the original transcript.

## HTTP API

The following paths are relative to FastAPI. The browser prefixes them with `/api`. The Vite development and preview proxies strip that prefix. [HTTP request and response models](../backend/app/schemas/api.py) · [Route handlers](../backend/app/api.py)

| Method and path | Body or result |
| --- | --- |
| `GET /samples` | Lists sample IDs, names, and prompts. |
| `POST /samples/{sample_id}/load` | Creates a `ready` revision 1 with `source: "sample"` and a `load_sample` event. Uses the normal validator, explanation generator, and simulator. |
| `POST /flows` | `{"prompt":"When a contact texts DEMO, send a welcome message."}` creates a build and runs the first model loop. The optional `resources` object accepts `product_url`, `seller_guide_url`, `sales_team`, and `sales_rep`. |
| `POST /flows/{flow_id}/clarifications` | `{"question_id":"...","answer":"20 minutes"}` consumes the active question once and saves the answer before awaiting the model. |
| `POST /flows/{flow_id}/resume` | The UI sends `{}`. Claim a recoverable blocked build and continue using its existing facts and latest result. |
| `POST /flows/{flow_id}/changes` | Requires `base_revision` and `instruction`. Optional `source_run_id` must belong to this flow and revision. Omitted or null `resources` retains settings. An object replaces the full settings, and `{}` clears them. |
| `POST /flows/{flow_id}/runs` | `{"revision":1,"event":{"message":"Hi","is_new_contact":true}}` starts a run on the current ready revision. |
| `POST /runs/{run_id}/replies` | `{"message":"seller"}` defaults to customer. A handoff also accepts `{"message":"How can I help?","speaker":"sales"}`. |

Build endpoints return the public checkpoint with the original prompt, current settings, source, status, version counters, candidate, diagnostics, question, answers, changes, events, explanation, recovery, and last tool result. Both run endpoints return the full public snapshot. Unknown IDs produce HTTP 404. A consumed question, conflicting resume, stale revision, or invalid speaker for the current state produces HTTP 409. Malformed request fields produce HTTP 422.

The process retains the latest build checkpoint and each run's frozen execution state. A server restart clears both indexes. A real channel adapter, durable version history, publishing, and knowledge-revocation checks require additional components. Their owners and acceptance criteria are in the [production backlog](TODO.md).
