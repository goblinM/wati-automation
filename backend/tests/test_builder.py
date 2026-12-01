"""用工具响应替身复验构建状态，另以 SDK 模拟传输验证真实请求格式。

Exercise builder state transitions with scripted tool calls and verify the SDK request format
through a mock HTTP transport.
"""

import asyncio
from copy import deepcopy
import json

import httpx
import pytest
from openai import AsyncOpenAI
from pydantic import ValidationError

from app.builder.orchestrator import build
from app.builder.tools import execute_tool
from app.llm import gateway as gateway_module
from app.llm.gateway import ModelGateway, ToolCall
from app.schemas.api import Change, Create, Reply
from app.state import Workspace


FLOW = {
    "trigger": {"type": "keyword", "keyword": "VISIT"},
    "entry": "guide",
    "nodes": [{"id": "guide", "type": "send_message", "text": "Here is our guide."}],
    "edges": [],
}


def call(name: str, **arguments) -> ToolCall:
    """模拟一次 SDK 工具调用；脚本网关会分配唯一 ID 以检查结果关联。

    Create a simulated SDK tool call. The scripted gateway assigns its ID so the test can match it
    to a tool result.
    """
    return ToolCall("pending", name, json.dumps(arguments))


class Script:
    """按预设步骤驱动模型调用，并记录编排器发给模型的消息。

    Drive model calls from predefined steps and record the messages from the orchestrator.
    """

    def __init__(self, *steps):
        """保存本次预设模型动作，并保留每次调用的完整消息快照。

        Queue model actions and capture the messages sent on each call.
        """
        self.steps = iter(steps)
        self.messages = []

    async def next_action(self, messages, tools):
        """按顺序提交工具动作或注入超时，保留真实编排器及图校验器。

        Return each scripted tool call or inject a timeout while exercising the real orchestrator
        and validator.
        """
        self.messages.append(deepcopy(messages))
        step = next(self.steps)
        if isinstance(step, Exception):
            raise step
        return ToolCall(f"call-{len(self.messages)}", step.name, step.arguments)


def advance(session, *steps):
    """用新的有限预算推进同一检查点，返回模型所见的对话供断言。

    Advance the same checkpoint with a fresh call budget and return the model's message history
    for assertions.
    """
    script = Script(*steps)
    asyncio.run(build(session, script))
    return script


def test_resource_settings_validate_urls_and_preserve_the_operator_spelling():
    """资源配置区分两种链接，既有请求可省略配置，客户回复保留默认发言人。

    Validate typed optional settings, preserve exact URL spelling, and keep the original
    customer reply contract compatible.
    """
    settings = {"product_url": "https://shop.example", "seller_guide_url": "http://help.example/sell",
                "sales_team": "Retail", "sales_rep": "Ada"}
    payload = Create(prompt="Configure my flow.", resources=settings)
    assert payload.resources.model_dump(exclude_none=True) == settings
    assert Create(prompt="No resources yet.").resources.model_dump(exclude_none=True) == {}
    assert Reply(message="Hello").speaker == "customer"
    assert Reply(message="Glad to help!", speaker="sales").speaker == "sales"
    assert Change(instruction="Keep resources", base_revision=1).resources is None
    assert Change(instruction="Clear resources", base_revision=1, resources={}).resources.model_dump(exclude_none=True) == {}
    for field, bad_url in (("product_url", "javascript:open()"), ("seller_guide_url", "https:///path"),
                           ("product_url", "https://name:password@shop.example/catalog")):
        with pytest.raises(ValidationError):
            Create(prompt="A flow", resources={field: bad_url})


def test_check_flow_uses_current_resource_slots_and_preserves_unrelated_routes():
    """重新检查草稿时，绑定的资源使用当前配置，其他团队和人员可从主管原话取得授权。

    Use the current URL for a bound resource while allowing explicitly named teams and
    representatives on unrelated paths.
    """
    settings = {"product_url": "https://shop.example/catalog", "seller_guide_url": "https://help.example/sell",
                "sales_team": "Retail", "sales_rep": "Ada"}
    state = Workspace().new_build("When a new contact messages, send the catalog then hand off to my "
                                  "sales representative. For returns use Pat in Support.", resources=settings)
    flow = {"trigger": {"type": "new_contact_message"}, "entry": "catalog", "edges": [
        {"from": "catalog", "to": "sales"}], "nodes": [
        {"type": "send_message", "id": "catalog", "text": "Browse our range.", "resource_key": "product_url",
         "link": settings["product_url"]},
        {"type": "assign_to_team", "id": "sales", "team": "Retail", "assignee": "Ada"}]}
    script = advance(state, call("check_flow", candidate=flow), call("finish", revision=1))
    assert json.loads(script.messages[0][1]["content"])["operator_resources"] == settings
    assert state["status"] == "ready" and "Ada" in state["explanation"]
    for key, value, codes in [("team", "Adventure", ["UNVERIFIED_TEAM", "UNVERIFIED_ASSIGNEE"]),
                              ("assignee", "Adele", ["ASSIGNEE_MISMATCH"]),
                              ("assignee", None, ["MISSING_ASSIGNEE"])]:
        candidate = deepcopy(flow)
        candidate["nodes"][1][key] = value
        report = execute_tool(state, call("check_flow", candidate=candidate))
        assert [(i["code"], i["node_id"]) for i in report["issues"]] == [(code, "sales") for code in codes]
    candidate = deepcopy(flow)
    candidate["nodes"][1].update(team="Support", assignee="Pat")
    assert execute_tool(state, call("check_flow", candidate=candidate))["ok"]
    candidate["nodes"][1]["assignee"] = settings["sales_rep"]
    assert [i["code"] for i in execute_tool(state, call("check_flow", candidate=candidate))["issues"]] == ["UNVERIFIED_ASSIGNEE"]
    state["resources"] = {**settings, "product_url": "https://new.example/catalog"}
    state["changes"].append({"instruction": "Use the new settings.", "resources": settings,
                             "observation": {"message": "For sales use Adele."}})
    state["input_version"] += 1
    for stale_url in (settings["product_url"], settings["seller_guide_url"]):
        candidate = deepcopy(flow)
        candidate["nodes"][0]["link"] = stale_url
        report = execute_tool(state, call("check_flow", candidate=candidate))
        assert [i["code"] for i in report["issues"]] == ["RESOURCE_MISMATCH"]
    candidate = deepcopy(flow)
    candidate["nodes"][0].update(link=state["resources"]["product_url"],
                                 text=f'Browse the catalog at {settings["product_url"]}.')
    old_answer_state = {**state, "answers": [{"answer": f'The original catalog was {settings["product_url"]}.'}]}
    report = execute_tool(old_answer_state, call("check_flow", candidate=candidate))
    assert [i["code"] for i in report["issues"]] == ["UNVERIFIED_URL"]
    state["resources"] = {}
    script = advance(state, call("check_flow", candidate=flow),
                     call("ask_user", question="Which product URL, team and representative?",
                          fields=["product_url", "sales_team", "sales_rep"]))
    snapshot = json.loads(script.messages[0][1]["content"])
    assert snapshot["operator_resources"] == {} and "resources" not in snapshot["operator_changes"][-1]
    assert {i["code"] for i in state["issues"]} == {"UNVERIFIED_URL", "UNVERIFIED_TEAM", "UNVERIFIED_ASSIGNEE"}
    assert state["status"] == "needs_input"


def test_missing_bound_resource_and_person_can_be_clarified_on_a_team_only_draft():
    """仅填写适用字段即可继续原有团队流程，主管补充后可提交需要链接和具名人员的版本。

    Accept the original team-only handoff and allow operator answers to authorize a URL
    and named representative when the revised flow needs them.
    """
    state = Workspace().new_build("Send our product page and assign the customer to Sales.")
    flow = {"trigger": {"type": "new_contact_message"}, "entry": "product", "edges": [
        {"from": "product", "to": "team"}], "nodes": [
        {"type": "send_message", "id": "product", "text": "Our products.", "resource_key": "product_url"},
        {"type": "assign_to_team", "id": "team", "team": "Sales"}]}
    assert [i["code"] for i in execute_tool(state, call("check_flow", candidate=flow))["issues"]] == ["MISSING_RESOURCE"]
    state["answers"].append({"answer": "Please use https://example.com/shop, and assign Mia in Sales."})
    state["input_version"] += 1
    flow["nodes"][0]["link"] = "https://example.com/shop"
    flow["nodes"][1]["assignee"] = "Mia"
    advance(state, call("check_flow", candidate=flow), call("finish", revision=2))
    assert state["status"] == "ready" and "Mia" in state["explanation"]


def test_validation_feedback_reaches_model_with_id_and_node():
    """第一次候选的悬空边会成为第二轮真实工具反馈，修订后才能提交。

    Check that the next model call receives the dangling-edge diagnostic and that the corrected
    revision can finish.
    """
    state = Workspace().new_build("When someone texts VISIT, send a greeting.")
    broken = {**FLOW, "edges": [{"from": "guide", "to": "typo"}]}
    script = advance(state, call("check_flow", candidate=broken),
                     call("check_flow", candidate=FLOW), call("finish", revision=2))
    assistant, result = script.messages[1][-2:]
    assert assistant["tool_calls"][0]["id"] == result["tool_call_id"] == "call-1"
    assert any(i["code"] == "DANGLING_EDGE" and i["node_id"] == "guide"
               for i in json.loads(result["content"])["issues"])
    assert state["status"] == "ready" and state["revision"] == 2
    assert "VISIT" in state["explanation"]


def test_unverified_trigger_cannot_finish_until_the_operator_supplies_the_keyword():
    """新草稿不能采用只存在于试跑观察中的触发词，主管补充后才能通过复检。

    Block a keyword found only in a run observation until the operator provides it.
    """
    state = Workspace().new_build("When someone contacts us, send our guide.")
    state["changes"].append({"instruction": "Adjust the trigger.", "observation": {"message": "VISIT"}})
    script = advance(state, call("check_flow", candidate=FLOW), call("finish", revision=1),
                     call("ask_user", question="What event should start the flow?", fields=["trigger"]))
    issues = json.loads(script.messages[1][-1]["content"])["issues"]
    assert [(issue["code"], issue["severity"], issue["node_id"]) for issue in issues] == [
        ("UNVERIFIED_KEYWORD", "error", None),
    ]
    assert json.loads(script.messages[2][-1]["content"])["code"] == "VALIDATION_FAILED"
    assert state["status"] == "needs_input"
    state["answers"].append({"question_id": state["question"]["question_id"], "answer": "Use Visit."})
    state.update(input_version=2, question=None)
    advance(state, call("check_flow", candidate=FLOW), call("finish", revision=2))
    assert state["status"] == "ready" and state["issues"] == []


@pytest.mark.parametrize(("keyword", "source_text", "verified"), [
    ("GO", "Use the first message sent by a guest from Chicago.", False),
    ("DEMO", "Start on incoming messages about demographics.", False),
    ("VIP", "Use the keyword vip_support.", False),
    ("Free Trial", "Change the first message to “FREE TRIAL”.", True),
    ("#tour-2", "Use the keyword '#TOUR-2'.", True),
    ("C++", "Use C++ as the keyword.", True),
    ("GO?", "Use GO! as the keyword.", False),
])
def test_keyword_matches_literal_operator_change(keyword, source_text, verified):
    """触发词来源可取最新修订指令，保留短语和标点，并排除单词中的片段。

    Match keywords against the change instruction, preserving phrases and punctuation
    and rejecting fragments of longer words.
    """
    state = Workspace().new_build("When someone contacts us, send a welcome message.")
    state["changes"].append({"instruction": source_text})
    candidate = {**FLOW, "trigger": {"type": "keyword", "keyword": keyword}}
    result = execute_tool(state, call("check_flow", candidate=candidate))
    assert result["ok"] is verified
    assert [issue["code"] for issue in result["issues"]] == ([] if verified else ["UNVERIFIED_KEYWORD"])


def test_partial_answers_and_resume_enforce_current_input_version():
    """部分回答生成新问题，超时后保留资料，继续时要求按当前事实再检查。

    Check that a partial answer prompts a new question and that recovery requires validation
    against the saved facts.
    """
    state = Workspace().new_build("When someone texts VISIT, send our guide later.")
    missing = deepcopy(FLOW)
    missing["nodes"][0]["link"] = None
    advance(state, call("check_flow", candidate=missing),
            call("ask_user", question="How long and which URL?", fields=["delay", "url"]))
    first = state["question"]
    assert state["status"] == "needs_input" and first["node_id"] == "guide"
    assert state["issues"][0]["code"] == "MISSING_RESOURCE"
    state["answers"].append({"question_id": first["question_id"], "answer": "20 minutes"})
    state.update(input_version=2, question=None)
    advance(state, call("ask_user", question="What is the guide URL?", fields=["url"]))
    second = state["question"]
    assert first["question_id"] != second["question_id"] and second["fields"] == ["url"]
    state["answers"].append({"question_id": second["question_id"], "answer": "https://example.com/guide"})
    state.update(input_version=3, question=None)
    advance(state, TimeoutError())
    assert state["status"] == "blocked" and state["recovery"]["reason"] == "MODEL_TIMEOUT"
    assert state["last_tool_result"]["tool"] == "ask_user"
    complete = deepcopy(FLOW)
    complete["nodes"][0]["link"] = "https://example.com/guide"
    complete["entry"] = "delay"
    complete["nodes"].append({"type": "wait", "id": "delay", "duration": 20, "unit": "minutes"})
    complete["edges"].append({"from": "delay", "to": "guide"})
    script = advance(state, call("finish", revision=1), call("check_flow", candidate=complete),
                     call("finish", revision=2))
    assert json.loads(script.messages[1][-1]["content"])["code"] == "STALE_INPUT"
    assert json.loads(script.messages[0][1]["content"])["operator_answers"] == state["answers"]
    assert state["status"] == "ready" and state["checked_input_version"] == 3
    assert state["revision"] == 2 and len(state["answers"]) == 2


def test_ask_before_first_draft():
    """模型可先询问影响执行的资料，此时问题和流程版本均不绑定节点。

    Allow the model to ask for missing execution details before a candidate, revision, or node
    exists.
    """
    state = Workspace().new_build("Send our guide later.")
    advance(state, call("ask_user", question="What trigger and delay?", fields=["trigger", "delay"]))
    assert state["question"]["node_id"] is None
    assert state["status"] == "needs_input" and state["revision"] is state["flow"] is None


def test_change_context_keeps_customer_url_separate_from_authorized_facts():
    """修订模型读到真实观察与指令，客户消息中的 URL 仍不能作为主管授权的资源。

    Keep the operator's change instruction separate from run observations so a customer URL cannot
    authorize a resource.
    """
    state = Workspace().new_build("When someone texts VISIT send a message.")
    advance(state, call("check_flow", candidate=FLOW), call("finish", revision=1))
    change = {"instruction": "Add the guide link.", "base_revision": 1, "source_run_id": "r1",
              "observation": {"answer": "https://customer.example/guide"}, "input_version": 2}
    state["changes"].append(change)
    state["input_version"] = 2
    candidate = deepcopy(FLOW)
    candidate["nodes"][0]["link"] = change["observation"]["answer"]
    script = advance(state, call("finish", revision=1), call("check_flow", candidate=candidate),
                     call("finish", revision=2))
    snapshot = json.loads(script.messages[0][1]["content"])
    assert snapshot["operator_changes"][0]["instruction"] == change["instruction"]
    assert "observation" not in snapshot["operator_changes"][0]
    assert snapshot["simulation_observations"][0]["observation"] == change["observation"]
    assert json.loads(script.messages[1][-1]["content"])["code"] == "STALE_INPUT"
    assert state["status"] == "blocked" and state["recovery"]["reason"] == "STEP_LIMIT"
    assert state["last_tool_result"]["code"] == "VALIDATION_FAILED"
    assert state["issues"][0]["code"] == "UNVERIFIED_URL"
    assert state["recovery"]["can_resume"]


def test_malformed_arguments_return_diagnostic_without_losing_budget():
    """模型可读取错误参数诊断并在剩余预算内给出有效动作。

    Return an argument diagnostic to the model and allow a valid action within the remaining call
    budget.
    """
    state = Workspace().new_build("Send our guide.")
    script = advance(state, ToolCall("pending", "check_flow", "{"),
                     call("ask_user", question="What URL?", fields=["url"]))
    assert json.loads(script.messages[1][-1]["content"])["code"] == "INVALID_ARGUMENTS"
    assert state["status"] == "needs_input" and state["revision"] is None


def test_nonfinite_candidate_never_leaks_to_http_snapshot():
    """模型生成的无限数值无法进入合法响应，保留诊断供下一次检查修正。

    Reject an infinite value before it reaches an HTTP snapshot and return the diagnostic for the
    next attempt.
    """
    state = Workspace().new_build("When someone texts VISIT, send a message.")
    invalid = call("check_flow", candidate={"duration": float("inf")})
    script = advance(state, invalid, call("check_flow", candidate=FLOW), call("finish", revision=1))
    assert json.loads(script.messages[1][-1]["content"])["code"] == "INVALID_ARGUMENTS"
    assert state["revision"] == 1 and state["status"] == "ready"


def test_missing_model_config_never_fabricates_a_candidate(monkeypatch):
    """缺少模型凭证时直接返回已阻塞的空草稿，保持需求可恢复。

    Preserve a recoverable build with no candidate when model credentials are missing.
    """
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    state = Workspace().new_build("When someone texts VISIT send a message.")
    asyncio.run(build(state, ModelGateway()))
    assert state["recovery"]["reason"] == "MODEL_NOT_CONFIGURED"
    assert "LLM_API_KEY" in state["recovery"]["message"]
    assert state["revision"] is None and state["last_tool_result"] is None


@pytest.mark.parametrize(
    ("configured_url", "sdk_url", "expected_route"),
    [
        ("https://provider.test/custom/v1", "https://other.test/v1", "https://provider.test/custom/v1/chat/completions"),
        (None, "https://other.test/v1", "https://other.test/v1/chat/completions"),
        (None, None, "https://api.openai.com/v1/chat/completions"),
    ],
)
def test_sdk_tool_call_round_trip_uses_provider_ids(monkeypatch, configured_url, sdk_url, expected_route):
    """对真实 SDK 注入 HTTP 传输，在不发出外部请求的情况下校验供应商消息格式。

    Check the provider's message format using the real SDK with an in-memory HTTP transport.
    """
    bodies = []

    def provider(request):
        """读取 SDK 发出的请求，模拟供应商提交草稿和完成动作的两次 JSON 响应。

        Inspect the SDK requests and return provider responses for the draft check and finish
        calls.
        """
        assert str(request.url) == expected_route
        assert request.headers["Authorization"] == "Bearer test-local"
        bodies.append(json.loads(request.content))
        action = call("check_flow", candidate=FLOW) if len(bodies) == 1 else call("finish", revision=1)
        return httpx.Response(200, json={
            "id": "chat-1", "object": "chat.completion", "model": "test", "created": 0,
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "tool_calls": [{
                    "id": f"sdk-{len(bodies)}", "type": "function",
                    "function": {"name": action.name, "arguments": action.arguments},
                }],
            }}],
        })

    def client(**kwargs):
        """保留 SDK 的正常请求构造、解析和超时配置，仅替换网络传输层。

        Replace the network transport while retaining the SDK's request construction, parsing, and
        timeout settings.
        """
        return AsyncOpenAI(http_client=httpx.AsyncClient(transport=httpx.MockTransport(provider)), **kwargs)

    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.setenv("LLM_API_KEY", "test-local")
    monkeypatch.delenv("OPENAI_CUSTOM_HEADERS", raising=False)
    for key, value in (("LLM_API_URL", configured_url), ("OPENAI_BASE_URL", sdk_url)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    monkeypatch.setattr(gateway_module, "AsyncOpenAI", client)
    state = Workspace().new_build("When someone texts VISIT send a message.")
    asyncio.run(build(state, ModelGateway()))
    assert state["status"] == "ready"
    assert {item["function"]["name"] for item in bodies[0]["tools"]} == {"check_flow", "ask_user", "finish"}
    assert bodies[0]["model"] == "test" and bodies[0]["parallel_tool_calls"] is False
    assert bodies[1]["messages"][-2]["tool_calls"][0]["id"] == "sdk-1"
    assert bodies[1]["messages"][-1]["tool_call_id"] == "sdk-1"
