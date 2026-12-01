# Wati Automation Builder Copilot

A business operator describes a customer conversation in English, reviews the generated steps, and tries the flow as a customer. The builder can ask the operator for missing business details. During a trial, the simulator follows the reviewed graph and records which steps the customer reached.

## First five minutes

1. Start the FastAPI backend and Vite frontend using the [development guide](DEVELOPMENT.md#run-locally).
2. In the expanded **Sample library**, select **Buyer or seller** and click **Load sample**. In **Flow review**, expand **Review details** to see the English explanation and the warning about uncovered replies.
3. Under **Test as a customer**, keep **New contact** checked and send `Hi`. Answer `I am a buyer`. The customer receives the vehicle catalog before Alex Chen from Sales joins. Use **Send as** to continue the conversation from either side.
4. Click **Restart**, send `Hi` again, and answer `seller`. Open the selling guide and send two follow-up messages. The conversation keeps both messages and sends the guide once. Expand **Execution trace** to see how the same revision produced each outcome in its respective run.
5. To build your own rule, configure the backend model connection, choose **Contact routing**, enter your company's **Business details**, and click **Generate flow**. The prompt buttons fill the editor. **Load sample** opens a prebuilt graph and works without credentials. [Model configuration](DEVELOPMENT.md#model-configuration)

## Documentation map

| If you want to… | Start here |
| --- | --- |
| Understand who configures the rule, who receives it, and what each person sees | [Product requirements](PRD.md) |
| Review the assignment, run acceptance scenarios, or find the recording and write-up | [MVP and acceptance](MVP.md) |
| Change a node, an endpoint, the tool loop, or the simulator | [Architecture and contracts](ARCHITECTURE.md) |
| Improve how English requests become triggers, conditions, actions, and waits | [Intent extraction and evaluation](INTENT_PROMPT.md) |
| Start the app, diagnose a paused build, run tests, or check what has been verified | [Development and verification](DEVELOPMENT.md) |
| Plan live inbox routing, contact migration, policy updates, or rollback | [Production backlog](TODO.md) |

## Trace a change through the code

| Starting symptom | Where to look | First regression to run |
| --- | --- | --- |
| A generated graph waits on the wrong branch | Compare the original words, model checkpoint, checked graph, and build log. [Prompt](../backend/app/prompts/builder.py) · [Orchestrator](../backend/app/builder/orchestrator.py) | Move the delay from the tour branch to the callback branch and inspect both traces. [Semantic evaluations](INTENT_PROMPT.md#behavioral-evaluations) |
| The builder drops a clarification or finishes an old candidate | Inspect the pending question, saved answers, input version, checked revision, and tool result. [HTTP routes](../backend/app/api.py) · [Tool execution](../backend/app/builder/tools.py) | Exercise clarification before and after the first candidate. Resume after a timeout and retry a consumed question ID. [API tests](../backend/tests/test_api.py) · [Builder tests](../backend/tests/test_builder.py) |
| An invalid graph passes review | Check the schema, graph validator, and sources of URLs and handoff details. [Flow schema](../backend/app/schemas/flow.py) · [Graph checks](../backend/app/flow.py) | Try a dangling edge and a branch reading an unassigned value. [Flow tests](../backend/tests/test_flow.py) |
| A customer reaches the wrong team or receives the wrong resource | Fix the event, reply sequence, and revision. Inspect `trigger_check`, `branch_taken`, and the action at the reported node. [Simulator](../backend/app/simulator.py) | Try explicit, ambiguous, and uncovered answers on the same graph. [Simulator tests](../backend/tests/test_simulator.py) |
| Settings change in the wrong draft, or Retest answers a changed question | Follow the settings from the form into the change request. Compare the old run with the new question ID and wording. [Business details](../frontend/src/components/BusinessDetails.vue) · [Workbench](../frontend/src/App.vue) · [Replay](../frontend/src/flow.js) | Revise the product URL and assignee, then exercise replay with a changed question. [API tests](../backend/tests/test_api.py) · [Replay tests](../frontend/tests/replay.test.js) |

## Engineering and adoption records

The [repository collaboration guide](../AGENTS.md) describes how to maintain code and contracts. The three Chinese ADOS records below document the **November 30, 2026 pre-implementation assessment** and its initial documentation work. Statements about empty application directories or missing tests describe the workspace at that date. Current behavior and test results are recorded in [Development and verification](DEVELOPMENT.md#verification-record).

1. [Initial assessment](../docs/ADOS_ADOPTION_ASSESSMENT.md) records the evidence and gaps observed at intake.
2. [Adoption plan](../docs/ADOS_ADOPTION_PLAN.md) sets out the proposed P0, P1, and P2 engineering work.
3. [P0 adoption result](../docs/ADOS_ADOPTION_RESULT.md) records the four documentation entry points delivered and the checks available at the time.
