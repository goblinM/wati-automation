# Intent extraction and evaluation

The builder reads an English business request and proposes a complete Flow JSON graph through `check_flow`. It makes the trigger, conditions, actions, and timing inspectable in the same artifact the operator will test. The runtime system prompt lives in Python. The evaluation cases below describe what a customer should experience and can be run against the backend without Vue. [Runtime instructions and checkpoint](../backend/app/prompts/builder.py) · [Tool schemas](../backend/app/schemas/tools.py)

## Reading a request

> When someone texts VISIT, ask whether they want a tour or a callback. For a tour, wait 15 minutes and send “Your tour is ready.” For a callback, assign them to Reception immediately.

| Intent | Words that establish it | Representation and observable effect |
| --- | --- | --- |
| Trigger | “When someone texts VISIT” | `keyword` with value `VISIT`. A different opening produces no bot question. |
| Conditions | “whether they want a tour or a callback” | `ask_question` saves the customer's next reply. A `condition` reads it, with distinct `equals` edges for the two options. |
| Actions | “send ‘Your tour is ready’” and “assign them to Reception” | The tour path contains the quoted message. The callback path contains the team assignment. |
| Timing | “For a tour, wait 15 minutes” and “For a callback … immediately” | Only the tour path advances the clock by 900 seconds. Callback reaches Reception at zero. |

A graph that waits before asking the question can still be structurally valid. Running both branches reveals the error. Changing “for a tour” to “for a callback” should move the wait and change the two traces.

## Instructions and sources of truth

The system prompt asks for **one tool action per model turn**. The backend holds the full instruction text, including the rules for sales handoffs and business resources. [Runtime prompt](../backend/app/prompts/builder.py)

- **Separate opening conditions from replies.** A new-contact greeting is sufficient when the operator says “when a new contact messages us.” Use a keyword only when the request specifies opening text. For an offered choice, connect the question directly to a condition on its saved answer, use `match_mode: "choice"`, and give each label an `equals` edge. Use `exact` for whole-answer matching and leave free-text questions open.
- **Preserve order and scope.** Keep quoted copy, recipients, teams, branch values, and resource purposes. The word “then” establishes sequence. Add a wait only when the operator requests timing. Determine the amount, unit, starting event, and affected path for each wait.
- **Ask the right person.** `ask_question` is a customer-facing step in the graph. `ask_user` pauses the build to ask the operator for a business decision. The builder can draft delegated message wording. A missing URL, required person's name, ambiguous delay, or unsupported event needs operator input. Ask for known missing items together and retain partial answers.
- **Use current business settings.** `product_url` and `seller_guide_url` belong to distinct send actions. `sales_team` and `sales_rep` identify the requested handoff. A configured URL alone does not authorize sending it. A request for “a representative” supplies a role. Derive their name from settings or explicit operator input, or ask.
- **Use actual tool results.** Submit the whole graph, read the diagnostics, repair structural errors from known facts, and check again. Finish the latest revision only after a successful check against current input. Warnings can remain visible. Unsupported timing, such as a reminder only after silence, requires the operator's agreement to any supported alternative.
- **Keep the provenance of each input.** The checkpoint separates operator text, current settings, answers, and revision instructions from simulation observations, candidates, and tool results. A customer's trial reply can illustrate an uncovered path. The operator supplies the policy for handling it. On resume, reuse the saved facts and last result.

## Behavioral evaluations

Run these during prompt review. Capture the exact operator request, settings and answers, model identifier, prompt revision or content hash, candidate graph, diagnostics, and customer traces. Compare behavior, allowing node IDs and delegated wording to vary. The two opt-in provider tests cover a subset of these cases. [Provider tests](../backend/tests/test_live_model.py) · [Verification record](DEVELOPMENT.md#verification-record)

| Input or variation | Pass condition |
| --- | --- |
| Generate the buyer/seller rule. Start as a new customer with `Hi`, then in a new run with `buyer`. Answer `seller` after the question each time. | Both openings reach the role question. Each subsequent answer sends only the seller guide. If the requested URL is absent, the build asks the operator. |
| Select `buyer`, type `I am a buyer`, and in a separate run type `buyer or seller` followed by `seller`. | The first two reach Sales. The ambiguous reply keeps the question open until the customer chooses. The raw attempts remain available for replay. |
| Request a product page before a named buyer handoff and a separate seller guide. Supply two URLs, a team, and a person. | The buyer receives the specified product page before the named handoff. The seller receives the seller URL. A generated greeting appears on handoff. |
| Keep the saved URL but request only a team assignment. Then ask for a named handoff and remove the name from all operator inputs. | The team-only flow needs no send action. The named handoff prompts for the missing person. |
| Use the VISIT request above. Move the wait from tour to callback for a second build. | Run tour and callback on both graphs. The first clock pair is 900 and 0 seconds. The second pair is 0 and 900 seconds. |
| “When someone texts VISIT, send a welcome message, then ask for their name.” | The graph sends and asks in order, without adding a delay, a branch, or a question about timing. |
| “When someone texts VISIT, send a welcome message and follow up later with ‘Still interested?’” | The builder asks how long to wait. After “20 minutes,” preserve the trigger, welcome, quoted follow-up, and order. |
| “Only when a new contact texts DEMO, send our guide later.” Supply “20 minutes,” then the guide URL. | The second question asks only for outstanding information. Both entry checks survive. A matching customer receives the supplied link at 1,200 virtual seconds. |
| After `not sure` stops a trial, request “Route all other answers to Support.” | The affected condition gains a default path. Retest routes the original reply to Support. Buyer and seller retain their original outcomes. |
| “When someone texts VISIT, ask if they need help. Send a reminder only if they have not replied within 10 minutes after the question.” | Explain the missing reply-timeout capability and ask whether an alternative is acceptable. An unconditional wait followed by a reminder would change the rule. |

A graph can pass validation while omitting a requested action or misreading an opening keyword. Save the failing request and trace as a regression case. Use the scripted gateway to reproduce tool errors and recovery, and use the configured model to evaluate interpretation of unfamiliar language.
