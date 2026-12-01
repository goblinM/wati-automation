# Production backlog

The workbench builds, revises, and simulates one flow at a time. The following backlog describes what it takes to use those rules with real customers. **P0** items are prerequisites for a first live pilot where that capability is used. **P1** items improve operation after the initial pilot. Local simulation and acceptance tests provide the baseline for both.

## Current audience coverage

| Loaded sample | New + DEMO | Returning + DEMO | New + hello | Returning + hello |
| --- | --- | --- | --- | --- |
| Timed welcome | Starts | Starts | Keyword miss | Keyword miss |
| New contact guide | Starts | Audience miss | Keyword miss | Audience and keyword miss |
| Buyer or seller | Starts | Audience miss | Starts | Audience miss |

The **New contact** checkbox supplies the test event's identity flag. The current keyword trigger covers both audiences unless restricted. An unrestricted incoming-message trigger and a returning-only trigger require a schema extension. Real contact history and order status also require an external source. [Trigger definitions](../backend/app/schemas/flow.py) · [Simulator](../backend/app/simulator.py)

## Keep fallback rules effective

| Stage | Owner and action | Acceptance |
| --- | --- | --- |
| Implemented · repair an uncovered trial reply | The operator inspects the node and customer's words, chooses **Ask again** or a team through **Add fallback**, and submits a versioned change referencing that run. | Retest `not sure` on the new revision and retest buyer and seller. Check that the original trial still shows the original result. A changed question pauses replay. [API tests](../backend/tests/test_api.py) · [Replay tests](../frontend/tests/replay.test.js) |
| P0 · route every incoming message to an owner | Channel operations configure a default staffed inbox. An event matching no flow stays with that inbox. A flow that has started uses its operator-approved default branch. A retry limit or unavailable target team sends the conversation to the channel's default queue. | Exercise a trigger miss, an uncovered answer, and an unavailable destination. Each must have one accountable owner and a recorded reason. |
| P1 · turn recurring failures into reviewed changes | Aggregate redacted failures by tenant, flow revision, node, and reason. Let the operator select an example, draft a change, replay the failure and known good branches, approve, and publish. | Similar failures can be grouped. Compare match rates and human handoffs by version. Roll back a harmful release and retain the original evidence. |

## Keep guides, wording, and policies current

**Available in the demo.** The operator can use **Request a change** to replace text, settings, or links. For example, “Replace the seller guide with https://example.com/selling-guide-v2. Keep buyer routing to Sales.” If the rule uses the structured seller-guide setting, update that field in the same request. Test seller, buyer, and an uncovered reply. Existing runs retain their graph snapshot. A URL alone cannot reveal a policy update at the same address.

| Stage | Owner and action | Acceptance |
| --- | --- | --- |
| P0 · track content revisions and their consumers | A content owner maintains a stable item ID, version, source, effective date, and status for each managed guide, policy, or script. Index references by tenant, flow, revision, and node. Inventory old bare URLs and inline copy for owner review. | Change one guide, including a same-URL revision. List both flows and exact nodes that use it. Leave unrelated flows out of the review. |
| P0 · review ordinary replacements | Generate reviewable changes showing old value, replacement, and affected branches. The operator tests the new content and original routes before publishing. | The new release uses the approved replacement. Historical delivery records still identify what the customer received. |
| P0 · handle urgent withdrawal, expiration, and temporary unavailability | Check content validity immediately before sending, including pending sends in older sessions. Use a still-valid, preapproved substitute when available. Otherwise hand off to the designated team with the reason. A temporary lookup failure may use a verifiable, previously approved version only while it remains valid. | Rehearse a link replacement, a same-URL policy change, and a withdrawal with no substitute. The last case routes to a human and records the blocked send. Rolling back a flow also checks current content validity. |

## Serve new and returning customers at rollout

| Stage | Owner and action | Acceptance |
| --- | --- | --- |
| P0 · determine contact identity and deduplicate delivery | The channel adapter links a stable contact ID to the tenant, reads previous contact history before recording this inbound message, and deduplicates channel event IDs. Import or reconcile existing contacts before cutover. If identity is unknown, allow eligible unrestricted rules, defer audience-specific rules for lookup, or route to the staffed inbox. | An existing customer sending `DEMO` for the first time after launch can enter a general keyword rule. Only a genuinely new customer enters the new-only rule. Re-delivery of one event starts at most one run. |
| P0 · extend the audience contract compatibly | Product and backend owners define a general incoming-message event with `all`, `new`, or `returning` audience and an optional keyword. Read old `new_contact_message` as new-only, old `keyword` as both audiences by default, and `new_contact_only: true` as new-only. Update schema, prompt, explanation, simulator, and review UI together. | All 12 existing matrix cells retain their results. Add returning-only after-sales support and an unrestricted any-message rule. Require an explicit audience for newly authored policies. |
| P0 · resume ongoing sessions, publish, and roll back | Persist drafts, approved releases, active sessions, and each session's pinned revision. Deliver a reply to a waiting conversation first. For a fresh conversation, use the selected published version. Resolve overlapping triggers using operator-defined priorities and report equal-priority conflicts before release. | A returning customer's `DEMO` reply continues their pending session. Following publish, restart, or rollback, historical versions remain inspectable, ongoing sessions resume, and new conversations start on the selected release. |

Two product follow-ups from the [project write-up](../output/pdf/Wati-Automation-Builder-Writeup.en.pdf) build on these foundations. An operator could distinguish a returning purchaser from a previous inquirer using approved order or contact history. The editor could also flag a missing guide URL or handoff name while the operator is typing, before calling the model. These are proposed enhancements.

For the first pilot, verify the entire path from inbound message to exactly one flow or staffed inbox. Before activating a flow that sends managed policy content, also verify withdrawal and the approved substitute or human handoff. [Architecture and component ownership](ARCHITECTURE.md#components-and-ownership)
