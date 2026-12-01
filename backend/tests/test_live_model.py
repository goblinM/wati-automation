"""可选的在线生成验收，需由运行者显式启用并提供本人的模型配置。

Run the optional live-generation check when the operator enables it and provides model
credentials.
"""

import asyncio
import os
from uuid import uuid4

import httpx
import pytest

from app.main import create_app


pytestmark = pytest.mark.skipif(os.getenv("WATI_LIVE_TEST") != "1", reason="Set WATI_LIVE_TEST=1 to call the configured model.")


def test_live_model_builds_and_runs_a_fresh_keyword():
    """随机关键词搭配只对新客户生效的延时规则，核对模型实际生成的行为。

    Check the generated behavior for a random keyword and a delay restricted to new contacts.
    """
    assert os.getenv("LLM_API_KEY", "").strip(), "Provide LLM_API_KEY in the backend environment."
    keyword = "VISIT-" + uuid4().hex[:6].upper()
    prompt = (
        f'Only when a new contact texts the exact keyword {keyword}, wait 7 minutes '
        'and send exactly "Welcome to the tour."'
    )

    async def scenario():
        """通过对外接口创建一份新草稿，再用三种客户事件观察同一版本。

        Create a draft through the public API and run three customer events against the same
        revision.
        """
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://live-test") as http:
            response = await http.post("/flows", json={"prompt": prompt})
            response.raise_for_status()
            build = response.json()
            assert build["status"] == "ready", (build["status"], build["recovery"], build["issues"])
            for message, new, expected in [(keyword, False, "not_triggered"), ("other", True, "not_triggered"),
                                           (keyword, True, "completed")]:
                response = await http.post(f"/flows/{build['flow_id']}/runs", json={
                    "revision": build["revision"], "event": {"message": message, "is_new_contact": new},
                })
                response.raise_for_status()
                run = response.json()
                assert run["status"] == expected
                outgoing = [m["text"] for m in run["messages"] if m["role"] == "assistant"]
                assert outgoing == (["Welcome to the tour."] if expected == "completed" else [])
                assert run["virtual_seconds"] == (420 if expected == "completed" else 0)
    asyncio.run(scenario())


def test_live_model_routes_new_contacts_after_asking_their_role():
    """用真实生成的图检验新客任意开场和买卖身份回答，允许不同节点编号和措辞。

    Check new-contact entry and role-based routing on the generated graph without assuming node
    IDs or exact question wording.
    """
    assert os.getenv("LLM_API_KEY", "").strip(), "Provide LLM_API_KEY in the backend environment."
    suffix = uuid4().hex[:8]
    resources = {"product_url": f"https://store.example.com/products/{suffix}",
                 "seller_guide_url": f"https://example.com/help/{suffix}",
                 "sales_team": "Retail Sales", "sales_rep": "Jordan Park"}
    prompt = ("When a new contact messages us, ask if they're a buyer or seller. "
              "Send buyers our product page, then connect them with our sales representative. "
              "Send sellers our selling guide.")

    async def scenario():
        """观察普通问候及买家开场后的提问、实际回答的去向和既有联系人的触发结果。

        Observe greetings, a role word used as an opening, the eventual routing, and the
        trigger result for an existing contact.
        """
        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://live-test") as http:
            build = (await http.post("/flows", json={"prompt": prompt, "resources": resources})).raise_for_status().json()
            assert build["status"] == "ready", (build["status"], build["issues"], build["question"])
            assert build["flow"]["trigger"] == {"type": "new_contact_message"}
            scenarios = [
                ("Hi", True, "i am a buyer", "buyer"),
                ("buyer", True, "I'm a seller.", "seller"),
                ("Can you help?", False, None, None),
            ]
            for opening, new, answer, expected_role in scenarios:
                event = {"message": opening, "is_new_contact": new}
                body = {"revision": build["revision"], "event": event}
                trial = (await http.post(f"/flows/{build['flow_id']}/runs", json=body)).raise_for_status().json()
                if not new:
                    assert trial["status"] == "not_triggered" and trial["current_question"] is None
                    continue
                assert trial["status"] == "waiting_reply" and trial["variables"] == {}
                assert {s.strip().casefold() for s in trial["current_question"]["options"]} == {"buyer", "seller"}
                assert not any(e["type"] in {"assign_to_team", "branch_taken"} for e in trial["trace"])
                reply = await http.post(f"/runs/{trial['run_id']}/replies", json={"message": answer})
                done = reply.raise_for_status().json()
                links = [m["link"] for m in done["messages"] if m.get("link")]
                if expected_role == "seller":
                    assert done["status"] == "completed" and done["handoff"] is None
                    assert links == [resources["seller_guide_url"]]
                else:
                    assert done["status"] == "handed_off" and links == [resources["product_url"]]
                    assert done["handoff"] == {"team": "Retail Sales", "assignee": "Jordan Park"}
                    steps = [e["type"] for e in done["trace"]]
                    assert steps.index("send_message") < steps.index("assign_to_team")
                    followup = await http.post(f"/runs/{trial['run_id']}/replies", json={"message": "Which size do you need?", "speaker": "sales"})
                    assert followup.raise_for_status().json()["messages"][-1]["sender"] == "Jordan Park"
                assert done["replies"][-1]["answer"] == answer

    asyncio.run(scenario())
