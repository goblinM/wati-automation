"""从业务输入与候选检查点恢复有界的构建工具循环。

Resume the bounded tool loop from the operator’s input and the saved candidate.
"""

import asyncio
import json
import logging

from ..llm.gateway import ModelFailure
from ..prompts.builder import build_messages
from ..schemas.tools import tool_definitions
from .tools import execute_tool


logger = logging.getLogger(__name__)
MAX_MODEL_CALLS = 3


def record(session: dict, **fields) -> None:
    """按同一任务的时间顺序记录工具动作和阻塞点，便于跨澄清、恢复及修订复核。

    Append a tool action or stop reason to the build history across clarifications, retries, and
    revisions.
    """
    session["events"].append({
        "seq": len(session["events"]) + 1, "revision": session["revision"],
        "input_version": session["input_version"], **fields,
    })


def block(session: dict, reason: str, message: str) -> None:
    """暂停本次请求并说明恢复入口，保留最近候选、业务输入和真实工具结果。

    Pause the request with recovery instructions and retain the candidate, operator input, and
    last tool result.
    """
    session.update(status="blocked", recovery={"reason": reason, "message": message, "can_resume": True})
    record(session, tool=None, stop_reason=reason)


async def build(session: dict, gateway) -> None:
    """用最多三次模型调用推进同一任务，让模型依真实工具结果决定修图、澄清或提交版本。

    Give the model up to three calls to revise the graph, ask for details, or submit a revision
    based on tool feedback.
    """
    session.update(status="building", explanation=None, recovery=None)
    messages = build_messages(session)
    definitions = tool_definitions()
    for _ in range(MAX_MODEL_CALLS):
        try:
            call = await asyncio.wait_for(gateway.next_action(messages, definitions), timeout=35)
        except (asyncio.TimeoutError, TimeoutError):
            block(session, "MODEL_TIMEOUT", "The model timed out. Continue from the saved checkpoint.")
            return
        except ModelFailure as error:
            block(session, error.code, str(error))
            return
        except Exception:
            logger.exception("Model gateway failed for flow %s", session["flow_id"])
            block(session, "MODEL_REQUEST_FAILED", "The model service could not complete the request.")
            return

        try:
            result = execute_tool(session, call)
        except Exception:
            logger.exception("Tool %s failed for flow %s", call.name, session["flow_id"])
            session["last_tool_result"] = {"tool": call.name, "call_id": call.id, "ok": False, "code": "TOOL_FAILED"}
            record(session, tool=call.name, call_id=call.id, issue_codes=["TOOL_FAILED"])
            block(session, "TOOL_FAILED", "The tool failed before producing a result. Retry from the saved checkpoint.")
            return
        session["last_tool_result"] = {"tool": call.name, "call_id": call.id, **result}
        codes = [issue["code"] for issue in result.get("issues", [])]
        if result.get("code"):
            codes.append(result["code"])
        terminal = session["status"] in {"ready", "needs_input"}
        record(
            session, tool=call.name, call_id=call.id, issue_codes=codes,
            stop_reason=session["status"] if terminal else None,
        )
        if terminal:
            return
        messages.extend([
            call.assistant_message(),
            {"role": "tool", "tool_call_id": call.id, "content": json.dumps(result, ensure_ascii=False)},
        ])
    block(session, "STEP_LIMIT", "Three model calls used. Continue building from the latest result.")
