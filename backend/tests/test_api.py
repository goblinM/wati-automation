"""以 ASGI 请求验证构建检查点、旧版本试跑和样例与在线生成的边界。

Use ASGI requests to test build checkpoints, runs on earlier revisions, and the separate endpoints
for samples and model-generated flows.
"""

import asyncio
from copy import deepcopy
import json

import httpx

from app.llm.gateway import ToolCall
from app.main import create_app
from app.samples import SAMPLES


class ScriptedGateway:
    """按测试脚本回复工具动作，记录后端实际传给模型的上下文。

    Record the messages sent to the model and return the tool actions in the test script.
    """

    def __init__(self, actions):
        """每个列表项代表一次模型调用或一次可控超时。

        Use one list entry per model call, including calls that raise a simulated timeout.
        """
        self.actions = iter(actions)
        self.messages = []

    async def next_action(self, messages, tools):
        """截取实际请求，根据已声明动作返回带唯一标识的工具调用。

        Capture the request and give the next scripted tool call a unique ID.
        """
        self.messages.append(deepcopy(messages))
        action = next(self.actions)
        if isinstance(action, Exception):
            raise action
        name, args = action
        return ToolCall(f"call-{len(self.messages)}", name, json.dumps(args))


def client(gateway):
    """通过内存 HTTP 传输运行 FastAPI 完整入口，隔离外部模型服务。

    Exercise the FastAPI application through an in-memory HTTP transport with an injectable model
    gateway.
    """
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(gateway)), base_url="http://test")


def test_generated_buyer_seller_flow_routes_the_reply_to_the_question():
    """从主管原话补齐指南链接，修正无来源的触发词，再按第二条消息判断买卖身份。

    Supply the missing guide, repair an invented trigger keyword, and route customers by their
    reply to the bot rather than their opening message.
    """
    prompt = ("When a new contact messages us, ask if they are a buyer or a seller. "
              "Route buyers to Sales and send sellers our selling guide.")
    url = "https://example.com/operator-help"
    flow = {
        "trigger": {"type": "new_contact_message"}, "entry": "ask_role",
        "nodes": [
            {"id": "ask_role", "type": "ask_question", "text": "Are you a buyer or a seller?", "save_as": "role"},
            {"id": "route", "type": "condition", "variable": "role", "match_mode": "choice"},
            {"id": "sales", "type": "assign_to_team", "team": "Sales"},
            {"id": "guide", "type": "send_message", "text": "Here is the guide.", "link": url},
        ],
        "edges": [{"from": "ask_role", "to": "route"}, {"from": "route", "to": "sales", "equals": "buyer"},
                  {"from": "route", "to": "guide", "equals": "seller"}],
    }
    invented = {**flow, "trigger": {"type": "keyword", "keyword": "DEMO", "new_contact_only": True}}
    gateway = ScriptedGateway([
        ("ask_user", {"question": "What is the help article URL?", "fields": ["url"]}),
        ("check_flow", {"candidate": invented}),
        ("check_flow", {"candidate": flow}),
        ("finish", {"revision": 2}),
    ])

    async def scenario():
        """分开提交主管补充、客户开场和问题回答，核对三种输入的不同作用。

        Submit the operator clarification, customer opening, and customer reply separately.
        """
        async with client(gateway) as http:
            draft = (await http.post("/flows", json={"prompt": prompt})).raise_for_status().json()
            assert draft["status"] == "needs_input" and draft["question"]["fields"] == ["url"]
            path = f"/flows/{draft['flow_id']}"
            answer = {"question_id": draft["question"]["question_id"], "answer": url}
            ready = (await http.post(path + "/clarifications", json=answer)).raise_for_status().json()
            assert (ready["source"], ready["status"], ready["revision"]) == ("model", "ready", 2)
            diagnostic = json.loads(gateway.messages[2][-1]["content"])
            assert diagnostic["ok"] is False
            assert any(i["code"] == "UNVERIFIED_KEYWORD" and i["severity"] == "error" for i in diagnostic["issues"])

            for opening, reply, expected_branch in [
                ("hi", "i am a buyer", "buyer"),
                ("buyer", "I'm a seller.", "seller"),
                ("Hi, can you help?", "I'm a buyer and a seller", None),
            ]:
                event = {"message": opening, "is_new_contact": True}
                body = {"revision": ready["revision"], "event": event}
                run = (await http.post(path + "/runs", json=body)).raise_for_status().json()
                assert run["status"] == "waiting_reply" and run["variables"] == {}
                question = run["current_question"]
                assert question["text"] == "Are you a buyer or a seller?"
                assert question["options"] == ["buyer", "seller"]
                assert [step["type"] for step in run["trace"]] == ["trigger_check", "ask_question"]
                res = await http.post(f"/runs/{run['run_id']}/replies", json={"message": reply})
                finished = res.raise_for_status().json()
                assert finished["replies"][-1]["answer"] == reply
                assert finished["replies"][-1]["question"] == question["text"]
                assert [m["text"] for m in finished["messages"] if m["role"] == "user"] == [opening, reply]
                handoffs = [step["team"] for step in finished["trace"] if step["type"] == "assign_to_team"]
                assert handoffs == (["Sales"] if expected_branch == "buyer" else [])
                messages = [step for step in finished["trace"] if step["type"] == "send_message"]
                if expected_branch == "seller":
                    assert [step.get("link") for step in messages] == [url]
                else:
                    assert messages == []
                branches = [step["equals"] for step in finished["trace"] if step["type"] == "branch_taken"]
                if expected_branch is None:
                    assert finished["status"] == "waiting_reply" and not branches
                    assert finished["current_question"] == question and finished["variables"] == {}
                    choice = question["options"][1]
                    selected = await http.post(f"/runs/{run['run_id']}/replies", json={"message": choice})
                    resolved = selected.raise_for_status().json()
                    assert resolved["status"] == "completed" and resolved["messages"][-1]["link"] == url
                    assert [saved["answer"] for saved in resolved["replies"]] == [reply, choice]
                else:
                    assert finished["status"] == ("handed_off" if expected_branch == "buyer" else "completed")
                    assert branches == [expected_branch]
                    assert finished["variables"] == {"role": reply}
            old = {"message": "Hi, can you help?", "is_new_contact": False}
            skipped = (await http.post(path + "/runs", json={"revision": 2, "event": old})).raise_for_status().json()
            assert skipped["status"] == "not_triggered" and skipped["current_question"] is None
            assert [m["role"] for m in skipped["messages"]] == ["user"]

    asyncio.run(scenario())


def test_clarify_resume_then_test_combined_trigger():
    """部分事实、消费旧问题、网关超时、恢复和组合触发用同一任务连续验收。

    Follow one build through partial answers, a repeated question ID, timeout recovery, and a
    simulation with two trigger conditions.
    """
    sample = SAMPLES["new-contact-guide"]
    initial = {"entry": "msg", "trigger": {"type": "new_contact_message"},
               "nodes": [{"id": "msg", "type": "send_message", "text": "Hello"}], "edges": []}
    gateway = ScriptedGateway([
        ("check_flow", {"candidate": initial}),
        ("ask_user", {"question": "When and which URL?", "fields": ["duration", "url"]}),
        ("ask_user", {"question": "Which guide URL?", "fields": ["url"]}),
        TimeoutError(),
        ("finish", {"revision": 1}),
        ("check_flow", {"candidate": sample["flow"]}),
        ("finish", {"revision": 2}),
    ])

    async def scenario():
        """客户端在模型超时后仅重发恢复指令，沿用两条保存的答案。

        Resume after a model timeout using both saved answers without submitting them again.
        """
        async with client(gateway) as http:
            draft = (await http.post("/flows", json={"prompt": "Only when a new contact texts DEMO, send our guide later."})).json()
            path = f"/flows/{draft['flow_id']}"
            first = {"question_id": draft["question"]["question_id"], "answer": "20 minutes"}
            second_q = (await http.post(path + "/clarifications", json=first)).json()
            assert second_q["question"]["fields"] == ["url"]
            assert (await http.post(path + "/clarifications", json=first)).status_code == 409
            second = {"question_id": second_q["question"]["question_id"], "answer": "https://example.com/guide"}
            blocked = (await http.post(path + "/clarifications", json=second)).json()
            assert blocked["status"] == "blocked" and blocked["recovery"]["can_resume"]
            assert blocked["recovery"]["reason"] == "MODEL_TIMEOUT"
            assert [a["answer"] for a in blocked["answers"]] == [first["answer"], second["answer"]]
            ready = (await http.post(path + "/resume", json={})).json()
            assert (ready["status"], ready["input_version"], ready["checked_input_version"], ready["revision"]) == ("ready", 3, 3, 2)
            assert "STALE_INPUT" in json.dumps(gateway.messages[-2])
            assert (await http.post(path + "/resume", json={})).status_code == 409
            for message, new, status in [
                ("DEMO", False, "not_triggered"), ("hello", True, "not_triggered"),
                ("I want a DEMO", True, "not_triggered"), ("DEMO", True, "completed"),
            ]:
                data = {"revision": 2, "event": {"message": message, "is_new_contact": new}}
                run = (await http.post(path + "/runs", json=data)).json()
                assert run["status"] == status
                assert run["trace"][0]["checks"] == {"keyword": message == "DEMO", "new_contact": new}
                assert run["virtual_seconds"] == (1200 if status == "completed" else 0)
                assert not any(key.startswith("_") for key in run)
    asyncio.run(scenario())


def test_fallback_change_preserves_other_routes_and_old_run():
    """由异常试跑发起修改，复测新默认路径和原买卖分支，并验证旧快照隔离。

    Request a fallback from a stopped run, then check the new path, the buyer and seller paths,
    and a run on the earlier revision.
    """
    revised = deepcopy(SAMPLES["buyer-seller"]["flow"])
    revised["nodes"].append({"id": "support", "type": "assign_to_team", "team": "Support"})
    revised["edges"].append({"from": "route", "to": "support", "default": True})
    gateway = ScriptedGateway([("check_flow", {"candidate": revised}), ("finish", {"revision": 2})])

    async def scenario():
        """在修订前保留一条暂停的试跑，随后比较两个版本处理同一回答的差异。

        Keep one run paused across the revision and compare how each version handles the same
        reply.
        """
        async with client(gateway) as http:
            draft = (await http.post("/samples/buyer-seller/load")).json()
            assert draft["source"] == "sample"
            path = "/flows/" + draft["flow_id"]
            event = {"message": "Hi", "is_new_contact": True}

            async def start(revision):
                """用同一首条事件创建互相独立的模拟客户会话。

                Start independent simulated conversations using the same initial customer event.
                """
                return (await http.post(path + "/runs", json={"event": event, "revision": revision})).json()

            async def answer(run, text):
                """向本次试跑提交客户回答，并检查服务返回了完整快照。

                Submit a customer reply and return the successful response for snapshot
                assertions.
                """
                res = await http.post(f"/runs/{run['run_id']}/replies", json={"message": text})
                assert res.status_code == 200, res.text
                return res.json()

            held = await start(1)
            failed = await answer(await start(1), "not sure")
            assert failed["trace"][-1]["type"] == "unmatched_answer"
            change = {"base_revision": 1, "source_run_id": failed["run_id"], "instruction": "Route all other answers to Support."}
            ready = (await http.post(path + "/changes", json=change)).json()
            assert ready["revision"] == 2 and ready["status"] == "ready" and ready["source"] == "model"
            assert (await http.post(path + "/changes", json=change)).status_code == 409
            assert (await http.post(path + "/changes", json={**change, "base_revision": 2})).status_code == 409
            old = await answer(held, "not sure")
            assert old["status"] == "stopped" and old["revision"] == 1
            guide = SAMPLES["buyer-seller"]["resources"]["seller_guide_url"]
            for text, expected in [("not sure", "Support"), ("buyer", "Sales"), ("seller", guide)]:
                run = await answer(await start(2), text)
                if text == "seller":
                    assert run["status"] == "completed" and run["messages"][-1]["link"] == expected
                else:
                    assert run["status"] == "handed_off" and run["handoff"]["team"] == expected
            assert (await http.post(f"/runs/{old['run_id']}/replies", json={"message": "again"})).status_code == 409

    asyncio.run(scenario())


def test_seller_can_keep_chatting_after_receiving_the_guide():
    """卖家在收到指南后连续留言时，保持原客户会话并只发送一次自动回复。

    Keep successive seller messages on the original run after delivering the guide once.
    """
    async def scenario():
        """通过真实 HTTP 接口确认结束后留言不重复执行业务节点，也不调用模型。

        Verify through the HTTP API that follow-ups neither rerun automation nor call the model.
        """
        gateway = ScriptedGateway([])
        async with client(gateway) as http:
            draft = (await http.post("/samples/buyer-seller/load")).raise_for_status().json()
            started = await http.post(f"/flows/{draft['flow_id']}/runs", json={
                "revision": draft["revision"], "event": {"message": "hello", "is_new_contact": True},
            })
            run = started.raise_for_status().json()
            thread = f"/runs/{run['run_id']}/replies"
            complete = (await http.post(thread, json={"message": "seller"})).raise_for_status().json()
            assert complete["status"] == "completed" and complete["handoff"] is None
            assert complete["messages"][-1]["link"] == draft["resources"]["seller_guide_url"]
            assert (await http.post(thread, json={"speaker": "sales", "message": "Hello"})).status_code == 409
            followups = ["Thanks!", "Can I ask about the guide?"]
            for index, text in enumerate(followups, start=1):
                result = (await http.post(thread, json={"message": text})).raise_for_status().json()
                assert result["status"] == "completed" and result["current_question"] is None
                for key in ("run_id", "revision", "event", "variables", "replies", "handoff", "virtual_seconds"):
                    assert result[key] == complete[key]
                assert result["messages"] == complete["messages"] + [
                    {"role": "user", "text": message, "node_id": None} for message in followups[:index]
                ]
                assert result["trace"] == complete["trace"] + [
                    {"type": "post_completion_message", "node_id": None, "virtual_seconds": 0,
                     "speaker": "customer", "text": message} for message in followups[:index]
                ]
            assert gateway.messages == []

    asyncio.run(scenario())


def test_revising_business_details_updates_new_conversations_only():
    """核对配置通过生成和修订接口生效，已接手的销售始终与原试聊绑定。

    Exercise resource configuration and replacement through HTTP and keep open chats assigned
    to their original representative.
    """
    sample = SAMPLES["buyer-seller"]
    updated_resources = {**sample["resources"], "product_url": "https://shop.example/products",
                         "sales_team": "Store Desk", "sales_rep": "Morgan Lane"}
    revised = deepcopy(sample["flow"])
    for node in revised["nodes"]:
        if node.get("resource_key") == "product_url":
            node["link"] = updated_resources["product_url"]
        if node["type"] == "assign_to_team":
            node.update(team=updated_resources["sales_team"], assignee=updated_resources["sales_rep"])
    gateway = ScriptedGateway([
        ("check_flow", {"candidate": sample["flow"]}), ("finish", {"revision": 1}),
        ("check_flow", {"candidate": revised}), ("finish", {"revision": 2}),
    ])

    async def scenario():
        """在两个草稿版本上模拟同一买家，并确认交接前后允许的发言身份。

        Simulate a buyer on both revisions and verify which speakers may post before and after handoff.
        """
        async with client(gateway) as http:
            draft = (await http.post("/flows", json={"prompt": sample["prompt"], "resources": sample["resources"]})).raise_for_status().json()
            assert draft["status"] == "ready" and draft["resources"] == sample["resources"]
            path = "/flows/" + draft["flow_id"]
            event = {"message": "hi", "is_new_contact": True}
            old = (await http.post(path + "/runs", json={"revision": 1, "event": event})).raise_for_status().json()
            thread = f"/runs/{old['run_id']}/replies"
            assert (await http.post(thread, json={"message": "hello", "speaker": "sales"})).status_code == 409
            old = (await http.post(thread, json={"message": "I am a buyer"})).raise_for_status().json()
            assert old["handoff"]["assignee"] == sample["resources"]["sales_rep"]
            ready = (await http.post(path + "/changes", json={
                "base_revision": 1, "instruction": "Use the revised business details.", "resources": updated_resources,
            })).raise_for_status().json()
            assert ready["status"] == "ready" and ready["resources"] == updated_resources
            new = (await http.post(path + "/runs", json={"revision": 2, "event": event})).raise_for_status().json()
            trial = (await http.post(f"/runs/{new['run_id']}/replies", json={"message": "buyer"})).raise_for_status().json()
            assert trial["handoff"] == {"team": "Store Desk", "assignee": "Morgan Lane"}
            transcript = trial["messages"]
            assert [m["role"] for m in transcript[-3:]] == ["assistant", "system", "sales"]
            assert transcript[-3]["link"] == updated_resources["product_url"]
            assert transcript[-1]["sender"] == "Morgan Lane"
            await_response = await http.post(thread, json={"message": "Do you have this in blue?"})
            assert await_response.raise_for_status().json()["messages"][-1]["role"] == "user"
            conversation = (await http.post(thread, json={"message": "Which model caught your eye?", "speaker": "sales"})).raise_for_status().json()
            assert conversation["messages"][-1]["sender"] == sample["resources"]["sales_rep"]
            assert conversation["run_id"] == old["run_id"] and conversation["revision"] == 1
            invalid = {**updated_resources, "product_url": "file:///etc/passwd"}
            assert (await http.post("/flows", json={"prompt": sample["prompt"], "resources": invalid})).status_code == 422

    asyncio.run(scenario())


def test_missing_model_returns_blocked_not_sample(monkeypatch):
    """无密钥时在线生成报告配置问题，独立的样例入口仍能试跑。

    Check that missing credentials block model generation while the sample endpoint still loads
    ready flows.
    """
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def scenario():
        """从公共 HTTP 入口核对未配置模型和用户输入错误的对外表现。

        Check how the HTTP endpoints report missing configuration, invalid input, and unknown
        sample IDs.
        """
        async with client(None) as http:
            assert (await http.post("/flows", json={"prompt": " "})).status_code == 422
            result = (await http.post("/flows", json={"prompt": SAMPLES["buyer-seller"]["prompt"]})).json()
            assert result["status"] == "blocked" and result["flow"] is None
            assert result["recovery"]["reason"] == "MODEL_NOT_CONFIGURED"
            assert (await http.post("/samples/unknown/load")).status_code == 404
            for sample in (await http.get("/samples")).json():
                draft = (await http.post(f"/samples/{sample['id']}/load")).json()
                assert draft["status"] == "ready" and draft["source"] == "sample"
    asyncio.run(scenario())


def test_concurrent_resume_claims_only_one_budget():
    """让第一次恢复停在模型调用处，验证另一个恢复请求不能领取同一检查点。

    Hold one resume request at the model call and verify that a second request cannot claim the
    same checkpoint.
    """
    async def scenario():
        """在单个事件循环重叠两个 HTTP 请求，满足实际服务的并发调度方式。

        Overlap two HTTP requests on one event loop to reproduce the server's scheduling.
        """
        entered, release = asyncio.Event(), asyncio.Event()

        class SlowRecovery(ScriptedGateway):
            """第二次模型调用阻塞到测试放行，为另一个恢复请求留下并发窗口。

            Hold the second model call until the test releases it so another resume request can
            arrive.
            """
            async def next_action(self, messages, tools):
                """模拟超过一轮网络往返的模型延时，并记录请求是否被重复发送。

                Signal when the call starts, then delay its response so the test can detect
                duplicate requests.
                """
                if len(self.messages) == 1:
                    entered.set()
                    await release.wait()
                return await super().next_action(messages, tools)

        gateway = SlowRecovery([TimeoutError(), ("ask_user", {"question": "Which team?", "fields": ["team"]})])
        async with client(gateway) as http:
            result = (await http.post("/flows", json={"prompt": "Assign new contacts to a team."})).json()
            path = f"/flows/{result['flow_id']}/resume"
            accepted = asyncio.create_task(http.post(path, json={}))
            await asyncio.wait_for(entered.wait(), 2)
            try:
                assert (await http.post(path, json={})).status_code == 409
            finally:
                release.set()
            resumed = (await accepted).json()
            assert resumed["status"] == "needs_input" and resumed["input_version"] == 1
            assert len(gateway.messages) == 2
    asyncio.run(scenario())
