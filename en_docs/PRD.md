# Product requirements

## Users and outcome

A customer-service manager at a car dealership knows how to handle a first inquiry. Buyers should receive the inventory page and meet a salesperson. Sellers should receive the selling guide. The manager needs to see what each person will actually experience before the business relies on the rule.

The demo gives the manager an English-language workbench to describe that policy, supply missing facts, inspect the proposed flow, and try it from both sides of the conversation. A successful review ends with a concrete answer to “What will a customer who says this see next?”

| Role | Responsibility in the demo |
| --- | --- |
| Platform provider | Provides the Wati-style automation builder. The demo runs locally with its own graph format and simulator. |
| Business operator | A marketing or support manager at the business writes the rule, supplies links and routing decisions, reviews the draft, and authorizes changes. |
| Customer | A person contacting that business. The operator plays the customer in **Test as a customer**. |
| Sales representative | The named person or team that receives a handoff. After the simulated greeting, the operator can play the representative in the same chat. |

## From request to customer conversation

1. **Describe the rule.** Choose **Contact routing** or write a new request. **Business details** accepts a product page, seller guide, sales team, and representative. The operator can ask for a team-only handoff or for a product link followed by a named handoff. Filling a field alone does not add an action.
2. **Resolve missing information.** A request to “send our guide later” may lack both a delay and a URL. The builder can ask before it has a draft or after it identifies a missing resource on a particular step. The operator can answer one part at a time. Saved answers remain attached to that build if the model times out.
3. **Review the candidate.** **Steps** shows the trigger, actions, and labeled branches. **JSON** exposes the graph. **Build log** shows tool calls and diagnostics. The collapsed **Review details** section summarizes validation and expands to show details, the ready flow's English explanation, and the revision controls. Only a ready revision can start a trial.
4. **Try the buyer path.** In the bundled **Buyer or seller** flow, a new customer's `Hi` opens the identity question. Tapping `buyer` or typing `I am a buyer` sends the product page. Alex Chen from Sales then joins and greets the customer. The operator can ask about a vehicle as the customer and reply as Alex using **Send as**.
5. **Try the seller path.** Click **Restart** on the same revision. Even an opening message of `buyer` first leads to the question. The subsequent answer `I'm a seller.` selects the seller guide. The customer can keep typing after receiving it. Follow-ups stay in the same chat and the guide appears once.
6. **Revise and compare.** Change a link or representative through **Request a change**. A new trial uses the revised details. A previously started run retains the graph and handoff details it began with. A revision requested from an uncovered answer also offers **Retest**, which replays that run's original inputs.

## What starts a flow

The operator sets **New contact** on the simulated incoming event. The trigger is evaluated on the first message. Replies to the bot's questions are separate inputs.

| Bundled flow | Who can start it | What a matching customer experiences |
| --- | --- | --- |
| Buyer or seller | A new contact sending any nonblank first message | The identity question, then the branch selected by the reply |
| Timed welcome | A new or returning contact whose first message equals `DEMO` | A welcome message, a ten-minute virtual wait, then a product question |
| New contact guide | A new contact whose first message equals `DEMO` | A twenty-minute virtual wait, then the guide |

Keyword matching trims surrounding whitespace and ignores case. On a miss the chat shows the result of each applicable check, and the operator can adjust the message or contact status and send again. Identifying a real returning contact, resuming an existing inbox conversation, and choosing among several deployed flows are release requirements. [Audience coverage and rollout](TODO.md)

## Who decides what happens

| Decision | Owner | Evidence available to the operator |
| --- | --- | --- |
| Translate an unfamiliar request into steps, order, and branch-specific timing | The builder agent chooses tools and proposes the graph. | Review the checked graph, then change one detail in the request and test its effect. |
| Supply the guide URL, select a team, authorize a fallback | The business operator provides facts through the request, business settings, clarification, or revision. | The builder surfaces missing facts. Validation checks links and handoff details against operator inputs. |
| Decide whether the candidate can run | The backend validates the current revision against the current input version. | Errors block completion. A warning can describe an uncovered answer that the operator may choose to handle. |
| Select the customer's next step | The deterministic simulator follows the graph for the run's revision. | The transcript, selected branch, node IDs, and virtual clock show what happened. |

## Recovering from an unexpected reply

If a customer answers `buyer or seller`, the direct choice question asks them to pick one. A reply such as `not sure` contains neither label. With no default branch, the sample stops and shows the condition and the customer's words. From **Add fallback**, the operator can decide to ask again or route other replies to a team such as Support. After the agent checks the change, **Retest** starts a fresh run. The operator can compare the old result and test both original branches for regressions.

The single-page workbench supports this authoring and testing journey on desktop and narrow screens. Messages, waits, links, and handoffs are observable in a local simulation. A real inbox, delivery provider, live scheduler, production publishing, and knowledge lifecycle belong to the [production backlog](TODO.md). The five implemented node types use Wati's chatbot vocabulary. [Wati chatbot node reference](https://support.wati.io/en/articles/11463029-guide-to-chatbot-nodes-in-wati) · [MVP acceptance scenarios](MVP.md)
