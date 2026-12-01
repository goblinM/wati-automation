# MVP, acceptance, and submission

## Scope of the take-home

The assignment asks for a lightweight demo within a 4–8 hour effort budget. The operator can describe a rule in English, review a Wati-style graph and its explanation, supply missing facts, and test the result in a simulated conversation. The implementation supports two trigger forms and five node types. A bounded model tool loop builds and revises drafts. The simulator executes a fixed revision locally.

The workbench supports model generation, explicit sample loading, node-level validation, multi-turn clarification, recovery, business-detail changes, branch repair, replay, virtual waits, and simulated handoff. It uses single-process memory. Live WhatsApp delivery, API-call nodes, deployment, durable sessions, and a drag-and-drop editor are outside this release. [Architecture](ARCHITECTURE.md) · [Production backlog](TODO.md)

## Three rules to demonstrate

| Rule to give the operator | What to supply | What to observe |
| --- | --- | --- |
| **Contact routing.** “When a new contact messages us, ask if they are a buyer or a seller. Send buyers our product page, then connect them with our sales representative. Send sellers our selling guide.” | Distinct product and guide URLs, sales team, and representative in **Business details** or clarification. | A new customer receives the role question. Buyer gets a link followed by a handoff. Seller gets only the guide and can keep messaging. |
| **Keyword follow-up.** “When a contact sends the keyword DEMO, send a welcome message, wait 10 minutes, then ask which product they want to see.” | The keyword and duration are already explicit. | A returning customer can start it too. A matching run reaches the product question at 600 virtual seconds. |
| **Guide delivery.** “Only when a new contact texts DEMO, send our guide later.” | Supply a duration and guide URL when asked. | A ready revision preserves both trigger conditions and sends the guide after the agreed delay. |

**Generate flow** exercises the configured model. **Sample library** runs the bundled graphs through the local validator and interpreter. Use samples for a repeatable customer walkthrough, the live model for prompt quality, and a scripted gateway for controlled failure and retry tests.

## Acceptance scenarios

| Scenario | How to exercise it | Observable pass condition |
| --- | --- | --- |
| Opening vs. answer | On **Buyer or seller**, try a returning contact, then new openings of `Hi` and `buyer`. Answer `seller` only after the question. | The returning contact misses. Both new openings reach the question before routing. The later reply selects the seller branch. |
| Clear and ambiguous choices | In separate runs tap `buyer`, type `I am a buyer`, then try `buyer or seller` followed by `seller`. | Clear answers hand off to Sales. Ambiguity prompts another choice. The transcript and saved replies retain both attempts. |
| Product link and named handoff | Follow the buyer route, open the catalog, and exchange a customer message and representative reply in **Send as**. | The correct link precedes the join notice and greeting. Both participants remain in one chat. Sales cannot speak before handoff. |
| Customer follow-ups | Follow the seller route. Send two more questions after the guide. | Both appear in order on the same run. The guide is sent once, status remains `completed`, and the original identity answer stays recorded. |
| Review controls | Open the default sample library and load a draft. Use Enter or Space on **Review details**, then inspect **Steps**, **JSON**, and **Build log**. | The collapsed summary shows validation status. Expanding it reveals the explanation, issues, and revision action when available. |
| Change business details | Revise the buyer URL and representative. Start a new buyer trial, and use the original run ID for a further reply in the API test. | The new run uses the new link and representative. The existing run still uses its original handoff. |
| Uncovered reply and repair | Answer `not sure`. Choose **Add fallback**, assign other answers to Support, then **Retest**. Also run buyer and seller again. | The old trace shows the uncovered condition and reply. The new run hands off to Support and preserves the original paths. A changed question pauses automatic replay. |
| Trigger and virtual time | On **Timed welcome**, send `hello` and then `DEMO`. Answer the product question with `Camera`. Restart and try a returning contact. | The miss records its reason. The matching run welcomes, waits ten virtual minutes, saves the answer, and completes. Runs have independent clocks and variables. |
| Missing information and invalid graphs | Remove the required guide URL from all inputs. Separately use a scripted tool call with a dangling edge, duplicate normalized branch, invalid wait, or unreadable variable. | Missing business facts can be supplied in the same build. Structural errors identify the relevant step and prevent finishing. A missing default alone yields a warning and allows a trial. |

## Clarification and recovery

Use **Guide delivery** for a continuous acceptance test. A scripted gateway makes the timeout reproducible. The live model may phrase or order its clarifying questions differently.

1. Start without a delay or URL. Accept “20 minutes,” then “https://example.com/guide” on the new question ID. The same `flow_id` retains both answers. Its `input_version` advances from 1 to 3. Submitting a consumed question ID returns 409.
2. Inject a model timeout after the second answer has been saved. Expect `blocked` and **Continue building**. Resume with the same build and input version. Each answer remains present once.
3. Try finishing a candidate checked before the new facts. Expect `STALE_INPUT`. Recheck and finish the updated graph. Its explanation and JSON must agree on audience, keyword, wait, and URL.
4. Try returning contact + `DEMO`, new contact + `hello`, and new contact + `DEMO`. The first two record which criterion failed and dispatch no bot action. Only the third delivers the guide at 1,200 virtual seconds.

Use this graph as an independent interpreter fixture. A model-generated graph may use different node IDs.

```json
{
  "trigger": {"type": "keyword", "keyword": "DEMO", "new_contact_only": true},
  "entry": "delay",
  "nodes": [
    {"id": "delay", "type": "wait", "duration": 20, "unit": "minutes"},
    {"id": "guide", "type": "send_message", "text": "Here is your guide.", "link": "https://example.com/guide"}
  ],
  "edges": [{"from": "delay", "to": "guide"}]
}
```

## Evidence of model involvement

- **Live generation.** Change the keyword and delay on the spot, then add a branch to a different team. Try the old and new openings and the new branch. Inspect the actual graph, build events, and run traces. The two opt-in provider tests also exercise a fresh keyword and buyer/seller generation. [Live tests](../backend/tests/test_live_model.py)
- **Feedback and repair.** Inject a dangling edge. Assert that the next model turn receives its real diagnostic and node ID, then try both correction and exhausting the budget. A fresh valid revision can finish. Repeated failures leave a recoverable checkpoint. [Builder tests](../backend/tests/test_builder.py)
- **Meaning and provenance.** Compare the request with the generated customer experience. Check an invented URL, a skipped send action, and a wait moved to the other branch. Graph validation catches unsupported facts and structure. Behavioral tests expose intent errors such as omitting an entire action. [Intent evaluations](INTENT_PROMPT.md#behavioral-evaluations)
