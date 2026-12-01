"""执行模型选定的工具，保存问题、校验结果或已就绪的流程版本。

Execute the tool chosen by the model and save its question, validation results, or finalized
revision.
"""

import json
from uuid import uuid4

from pydantic import ValidationError

from ..flow import explain_flow, operator_mentioned, validate_flow
from ..llm.gateway import ToolCall
from ..schemas.tools import TOOLS, AskUser, CheckFlow


def operator_facts(session: dict) -> list[str]:
    """从主管原文、答案和修订指令中核对资源与触发词的来源。

    Use the operator's request, answers, and change instructions to verify URLs and keywords.
    """
    return [
        session["prompt"],
        *(item["answer"] for item in session["answers"]),
        *(item["instruction"] for item in session["changes"]),
    ]


def _keyword_issues(candidate: dict, facts: list[str]) -> list[dict]:
    """检查触发关键词在主管输入中是否有字面依据，保留词内标点并忽略大小写。

    Check for the literal trigger keyword in operator input, preserving punctuation and
    matching case the same way as the simulator.
    """
    trigger = candidate.get("trigger")
    if not isinstance(trigger, dict) or trigger.get("type") != "keyword":
        return []
    keyword = trigger.get("keyword")
    if not isinstance(keyword, str) or not keyword.strip():
        return []
    if operator_mentioned(keyword, facts):
        return []
    return [{
        "code": "UNVERIFIED_KEYWORD",
        "severity": "error",
        "node_id": None,
        "message": f"The trigger keyword {keyword!r} does not appear in the operator's inputs. "
                   "Use the trigger described by the operator, or ask what should start the flow.",
    }]


def execute_tool(session: dict, call: ToolCall) -> dict:
    """执行单个模型动作；参数或版本错误作为诊断回传，保留已有候选供下一步修订。

    Run one tool action. Return argument or revision errors as diagnostics and keep the candidate
    available for the next edit.
    """
    if call.name not in TOOLS:
        return {"ok": False, "code": "UNKNOWN_TOOL", "message": "Choose a tool from the allowed list."}
    model, _ = TOOLS[call.name]
    try:
        args = model.model_validate_json(call.arguments)
    except ValidationError as error:
        details = error.errors(include_url=False, include_context=False, include_input=False)
        return {"ok": False, "code": "INVALID_ARGUMENTS", "errors": details}

    if isinstance(args, CheckFlow):
        # JSON 解析器也可接受非有限数值，HTTP 端无法展示含此类值的候选。
        # The parser accepts non-finite numbers, but the HTTP response cannot serialize them.
        try:
            json.dumps(args.candidate, allow_nan=False)
        except ValueError:
            return {"ok": False, "code": "INVALID_ARGUMENTS", "message": "Use finite JSON numbers in the candidate."}
        facts = operator_facts(session)
        issues = validate_flow(args.candidate, facts=facts, resources=session.get("resources", {}))
        issues.extend(_keyword_issues(args.candidate, facts))
        revision = (session["revision"] or 0) + 1
        session.update(
            flow=args.candidate, revision=revision, issues=issues,
            checked_input_version=session["input_version"], explanation=None,
        )
        return {"ok": not any(i["severity"] == "error" for i in issues), "revision": revision, "issues": issues}

    if isinstance(args, AskUser):
        error_nodes = {i.get("node_id") for i in session["issues"] if i["severity"] == "error"}
        question = {
            "question_id": uuid4().hex, "text": args.question, "fields": args.fields,
            "node_id": error_nodes.pop() if len(error_nodes) == 1 else None,
        }
        session.update(status="needs_input", question=question)
        return {"ok": True, "question": question}

    if session["flow"] is None:
        return {"ok": False, "code": "NO_CANDIDATE", "message": "Call check_flow with a candidate first."}
    if session["checked_input_version"] != session["input_version"]:
        return {"ok": False, "code": "STALE_INPUT", "message": "Recheck a candidate using the latest operator input."}
    if args.revision != session["revision"]:
        return {"ok": False, "code": "STALE_REVISION", "revision": session["revision"]}
    if any(i["severity"] == "error" for i in session["issues"]):
        return {"ok": False, "code": "VALIDATION_FAILED", "issues": session["issues"]}
    explanation = explain_flow(session["flow"])
    session.update(status="ready", source="model", question=None, recovery=None, explanation=explanation)
    return {"ok": True, "revision": args.revision}
