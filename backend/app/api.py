"""主管构建与客户试跑的 HTTP 边界。

HTTP endpoints for building an automation as an operator and testing it as a customer.
"""

from copy import deepcopy

from fastapi import APIRouter, HTTPException, Request

from .builder.orchestrator import build
from .builder.tools import operator_facts
from .flow import explain_flow, validate_flow
from .samples import SAMPLES
from .schemas.api import BuildView, Change, Clarification, Create, Reply, Start
from .simulator import reply_run, start_run

router = APIRouter()


def _lookup(index: dict, key: str, kind: str) -> dict:
    """定位内存里的任务或试跑，服务重启或错误标识会得到明确的 404。

    Look up a build or run in memory. Return HTTP 404 for unknown IDs, including those from a
    previous server process.
    """
    if key not in index:
        raise HTTPException(404, f"{kind} not found")
    return index[key]


def _public_run(run: dict) -> dict:
    """输出完整的可展示运行快照，保留内部图与游标供后续回复使用。

    Return the complete public run snapshot. Keep the internal graph and execution state on the
    server for subsequent replies.
    """
    return {key: value for key, value in run.items() if not key.startswith("_")}


async def _advance(session: dict, request: Request) -> dict:
    """在第一次 await 前领取构建，防止并发恢复或重复提交造成双重推进。

    Mark the build as active before the first await so concurrent requests cannot advance the
    same checkpoint twice.
    """
    session.update(status="building", question=None, recovery=None, explanation=None)
    await build(session, request.app.state.gateway)
    return session


@router.post("/flows", response_model=BuildView)
async def generate(payload: Create, request: Request):
    """分配构建 ID，按主管原文执行首段工具循环并返回稳定检查点。

    Assign a build ID and run the first tool loop against the operator's request. Return the
    resulting checkpoint.
    """
    session = request.app.state.workspace.new_build(
        payload.prompt, resources=payload.resources.model_dump(exclude_none=True),
    )
    return await _advance(session, request)


@router.post("/flows/{flow_id}/clarifications", response_model=BuildView)
async def clarify(flow_id: str, payload: Clarification, request: Request):
    """先保存主管的答案再接续模型，即使下一轮超时也能恢复原任务。

    Save the operator's answer before calling the model again, so a timeout leaves the build
    ready to resume with that answer.
    """
    session = _lookup(request.app.state.workspace.flows, flow_id, "Flow")
    question = session["question"]
    if session["status"] != "needs_input" or not question or question["question_id"] != payload.question_id:
        raise HTTPException(409, "This question is no longer active")
    session["input_version"] += 1
    session["answers"].append({
        "question_id": payload.question_id, "answer": payload.answer,
        "fields": question["fields"], "text": question["text"], "input_version": session["input_version"],
    })
    return await _advance(session, request)


@router.post("/flows/{flow_id}/resume", response_model=BuildView)
async def resume(flow_id: str, request: Request):
    """从可恢复检查点开始下一段预算，同时保留输入版本与已消费的答案。

    Continue a recoverable build with a fresh tool-call budget, its current input version, and
    its saved answers.
    """
    session = _lookup(request.app.state.workspace.flows, flow_id, "Flow")
    if session["status"] != "blocked" or not (session["recovery"] or {}).get("can_resume"):
        raise HTTPException(409, "This build is not waiting for resume")
    return await _advance(session, request)


@router.post("/flows/{flow_id}/changes", response_model=BuildView)
async def change(flow_id: str, payload: Change, request: Request):
    """在当前已审阅版本上接收修改授权，将指定试跑作为独立的观察证据。

    Apply the operator's instruction to the reviewed revision. Store any referenced trial as
    separate evidence of what happened.
    """
    workspace = request.app.state.workspace
    session = _lookup(workspace.flows, flow_id, "Flow")
    if session["status"] != "ready" or session["revision"] != payload.base_revision:
        raise HTTPException(409, "Review the current ready revision before requesting a change")
    observation = None
    if payload.source_run_id is not None:
        run = _lookup(workspace.runs, payload.source_run_id, "Run")
        if (run["flow_id"], run["revision"]) != (flow_id, payload.base_revision):
            raise HTTPException(409, "The source run belongs to a different flow or revision")
        observation = {name: deepcopy(run[name]) for name in ("event", "replies", "trace")}
    session["input_version"] += 1
    if payload.resources is not None:
        session["resources"] = payload.resources.model_dump(exclude_none=True)
    session["changes"].append({
        **payload.model_dump(exclude_none=True), "observation": observation, "input_version": session["input_version"],
    })
    return await _advance(session, request)


@router.post("/flows/{flow_id}/runs")
async def start(flow_id: str, payload: Start, request: Request):
    """将一次模拟固定到当前 ready 版本，另分配独立的变量和虚拟时间。

    Start an independent simulation of the current ready revision with its own variables and
    virtual clock.
    """
    workspace = request.app.state.workspace
    session = _lookup(workspace.flows, flow_id, "Flow")
    if session["status"] != "ready" or session["revision"] != payload.revision:
        raise HTTPException(409, "Only the current ready revision can start a run")
    run = start_run(flow_id, payload.revision, session["flow"], payload.event.model_dump())
    workspace.runs[run["run_id"]] = run
    return _public_run(run)


@router.post("/runs/{run_id}/replies")
async def reply(run_id: str, payload: Reply, request: Request):
    """接收试跑问题的回答和自动化完成后的客户留言，转接后也接受该会话的销售发言。

    Accept a bot answer or customer follow-up in the same run, with representative
    messages enabled after handoff.
    """
    runs = request.app.state.workspace.runs
    run = _lookup(runs, run_id, "Run")
    if run["status"] not in {"waiting_reply", "handed_off", "completed"}:
        raise HTTPException(409, "This conversation is closed")
    if payload.speaker == "sales" and run["status"] != "handed_off":
        raise HTTPException(409, "A representative can send messages only after handoff")
    updated = reply_run(run, payload.message, speaker=payload.speaker)
    runs[run_id] = updated
    return _public_run(updated)


@router.get("/samples")
async def list_samples():
    """提供显式可选的参考草稿索引，供缺少模型凭据时体验执行器。

    List the prebuilt flows that operators can choose to try the simulator without model
    credentials.
    """
    return [{"id": key, "name": item["name"], "prompt": item["prompt"]} for key, item in SAMPLES.items()]


@router.post("/samples/{sample_id}/load", response_model=BuildView)
async def load_sample(sample_id: str, request: Request):
    """加载标记为 sample 的固定草稿，走实际图校验和模拟执行路径。

    Load and validate a prebuilt flow, mark its source as a sample, and make it available to the
    simulator.
    """
    sample = _lookup(SAMPLES, sample_id, "Sample")
    session = request.app.state.workspace.new_build(
        sample["prompt"], source="sample", resources=sample.get("resources"),
    )
    flow = deepcopy(sample["flow"])
    issues = validate_flow(flow, operator_facts(session), resources=session["resources"])
    if any(issue["severity"] == "error" for issue in issues):
        raise RuntimeError("Invalid bundled sample")
    session.update(status="ready", revision=1, checked_input_version=1, flow=flow,
                   issues=issues, explanation=explain_flow(flow))
    session["events"].append({"seq": 1, "tool": "load_sample", "revision": 1})
    return session
