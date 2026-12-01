"""基于草稿版本快照的确定性会话执行器。

Execute each simulated conversation deterministically against a snapshot of its flow revision.
"""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re
from uuid import uuid4

from .flow import normalized, reply_condition


MAX_STEPS = 100
SECONDS_PER_UNIT = {"seconds": 1, "minutes": 60, "hours": 3600}
UNCERTAIN_LANGUAGE = re.compile(
    r"\b(?:not|no|never|neither|nor|without|non|cannot|unsure|uncertain|undecided|"
    r"maybe|perhaps|possibly|probably|might|whether|either|if|doubt)\b"
    r"|n['’]t\b|\b(?:could\s+be|hard\s+to\s+(?:tell|say)|anything\s+but|instead\s+of|rather\s+than)\b",
)


@dataclass(frozen=True)
class BranchMatch:
    """记录本次选边结果，以及仍在当前选择题时是否需要向客户澄清。

    Carry the selected edge and indicate when an active question needs clarification.
    """

    edge: dict | None
    ambiguous: bool = False


def _record(run: dict, kind: str, node_id: str | None = None, **details) -> None:
    """按执行顺序记录带虚拟时钟的事件，用于核对触发、分支和动作。

    Append a trace event with the current virtual time so operators can inspect trigger checks,
    branch decisions, and actions in order.
    """
    run["trace"].append({"type": kind, "node_id": node_id, "virtual_seconds": run["virtual_seconds"], **details})


def _message(run: dict, role: str, text: str, node_id: str | None = None, **fields) -> None:
    """保留客户和机器人原话，并携带渲染资源链接或销售署名所需的信息。

    Preserve the original message and attach the resource link or representative's name
    when needed to display it in the chat.
    """
    run["messages"].append({"role": role, "text": text, "node_id": node_id, **fields})


def _only_successor(outgoing: dict, node_id: str) -> str | None:
    """在已通过校验的普通节点上前进，无后继时结束这一条路径。

    Follow the single outgoing edge of a checked ordinary node, or end the path when there is no
    successor.
    """
    edges = outgoing.get(node_id, [])
    return edges[0]["to"] if edges else None


def _select_branch(edges: list[dict], answer: str, allow_phrases: bool) -> BranchMatch:
    """优先完整匹配，选择题还可识别一句话中的明确选项；矛盾或含糊时保留兜底和澄清标记。

    Prefer a complete answer match. Choice mode also recognizes one unambiguous option in a
    sentence. Return the fallback and flag answers that mention choices without committing.
    """
    text = normalized(answer)
    fallback = None
    mentions = []
    for edge in edges:
        if edge.get("default"):
            fallback = edge
            continue
        label = normalized(edge["equals"])
        if label == text:
            return BranchMatch(edge)
        if allow_phrases:
            words = r"\s+".join(re.escape(word) for word in label.split())
            pattern = re.compile(r"(?<!\w)" + words + r"(?!\w)")
            if pattern.search(text):
                mentions.append((edge, pattern))
    if not mentions:
        return BranchMatch(fallback)
    if len(mentions) == 1:
        edge, pattern = mentions[0]
        context = pattern.sub(" ", text)
        if not UNCERTAIN_LANGUAGE.search(context) and "?" not in context:
            return BranchMatch(edge)
    return BranchMatch(fallback, ambiguous=True)


def _advance(run: dict, node_id: str | None, direct_match: BranchMatch | None = None) -> None:
    """按固定草稿继续执行，直到要等客户回答、自然结束或触发停止保护。

    Follow the saved flow until it needs a customer reply, reaches the end of a path, or stops
    at a guard condition.
    """
    while node_id is not None:
        if run["_steps"] >= MAX_STEPS:
            run["status"] = "stopped"
            _record(run, "step_limit", node_id, reason=f"Stopped after {MAX_STEPS} node visits.")
            return
        run["_steps"] += 1
        node = run["_nodes"][node_id]
        kind = node["type"]
        if kind == "ask_question":
            run["current_question"] = {"node_id": node_id, "text": node["text"]}
            condition = reply_condition(node, run["_nodes"], run["_outgoing"])
            if condition and condition.get("match_mode") != "exact":
                run["current_question"]["options"] = [
                    edge["equals"] for edge in run["_outgoing"][condition["id"]] if "equals" in edge
                ]
            run["status"] = "waiting_reply"
            _message(run, "assistant", node["text"], node_id)
            _record(run, kind, node_id, text=node["text"])
            return
        if kind == "condition":
            answer = run["variables"][node["variable"]]
            match = direct_match or _select_branch(run["_outgoing"][node_id], answer, node.get("match_mode") == "choice")
            direct_match = None
            edge = match.edge
            if edge is None:
                run["status"] = "stopped"
                _record(run, "unmatched_answer", node_id, answer=answer)
                return
            _record(run, "branch_taken", node_id, answer=answer, to=edge["to"],
                    equals=edge.get("equals"), default=edge.get("default", False))
            node_id = edge["to"]
            continue
        if kind == "wait":
            run["virtual_seconds"] += node["duration"] * SECONDS_PER_UNIT[node["unit"]]
            _record(run, kind, node_id, duration=node["duration"], unit=node["unit"])
        elif kind == "assign_to_team":
            run["handoff"] = {"team": node["team"], "assignee": node.get("assignee")}
            run["_handoff_node"] = node_id
            _record(run, kind, node_id, **run["handoff"])
        elif kind == "send_message":
            text = node["text"]
            resource = {"link": node["link"]} if node.get("link") else {}
            _message(run, "assistant", text, node_id, **resource)
            _record(run, kind, node_id, text=text, **resource)
        else:
            raise ValueError(f"Unsupported node type: {kind}")
        node_id = _only_successor(run["_outgoing"], node_id)
    if run.get("handoff"):
        _join_handoff(run)
    else:
        run["status"] = "completed"


def _join_handoff(run: dict) -> None:
    """在最后一个自动化步骤结束后显示一次转接提示和来自当前接待方的问候。

    Once the final automation step finishes, announce the handoff and greet the customer
    on behalf of the assigned person or team.
    """
    team = run["handoff"]["team"]
    assignee = run["handoff"]["assignee"]
    sender = assignee or team
    representative = f"{assignee} from {team}" if assignee else team
    greeting = (f"Hi, I'm {assignee} from {team}. How can I help you today?" if assignee
                else f"Hi, thanks for reaching out to {team}. How can we help you today?")
    run["status"] = "handed_off"
    node_id = run["_handoff_node"]
    _message(run, "system", f"{representative} joined the conversation.", node_id)
    _message(run, "sales", greeting, node_id, sender=sender)
    _record(run, "handoff_joined", node_id, **run["handoff"])


def start_run(flow_id: str, revision: int, flow: dict, event: dict) -> dict:
    """冻结已就绪版本与首条测试消息，通过适用的触发条件后才进入节点。

    Snapshot the ready revision and initial customer event. Enter the flow only when all
    applicable trigger checks pass.
    """
    message = event.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Enter a first customer message.")
    if not isinstance(event.get("is_new_contact"), bool):
        raise ValueError("Specify whether this is a new contact.")
    run = {
        "run_id": str(uuid4()), "flow_id": flow_id, "revision": revision,
        "status": "not_triggered", "event": deepcopy(event), "messages": [],
        "trace": [], "replies": [], "current_question": None, "virtual_seconds": 0,
        "variables": {}, "handoff": None, "_steps": 0,
        "_nodes": {node["id"]: deepcopy(node) for node in flow["nodes"]},
        "_outgoing": defaultdict(list),
    }
    for edge in flow["edges"]:
        run["_outgoing"][edge["from"]].append(deepcopy(edge))
    trigger = flow["trigger"]
    checks = {}
    if trigger["type"] == "keyword":
        checks["keyword"] = normalized(message) == normalized(trigger["keyword"])
    if trigger["type"] == "new_contact_message" or trigger.get("new_contact_only"):
        checks["new_contact"] = event["is_new_contact"]
    _message(run, "user", message)
    _record(run, "trigger_check", checks=checks, matched=all(checks.values()))
    if all(checks.values()):
        _advance(run, flow["entry"])
    return run


def reply_run(run: dict, message: str, speaker: str = "customer") -> dict:
    """推进待答问题，或在自动化完成后记录客户留言。转接会话还可接收销售发言。

    Answer a pending question or record a customer message after automation finishes.
    Handed-off conversations also accept messages from their representative.
    """
    if speaker not in ("customer", "sales"):
        raise ValueError("Choose the customer or sales speaker.")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Enter a nonempty message.")
    status = run["status"]
    if speaker == "sales" and status != "handed_off":
        raise ValueError("A representative can send messages only after handoff.")
    if status in {"completed", "handed_off"}:
        updated = deepcopy(run)
        if speaker == "sales":
            sender = updated["handoff"]["assignee"] or updated["handoff"]["team"]
            _message(updated, "sales", message, sender=sender)
        else:
            _message(updated, "user", message)
        event_type = "handoff_message" if status == "handed_off" else "post_completion_message"
        _record(updated, event_type, speaker=speaker, text=message)
        return updated
    if status != "waiting_reply":
        raise ValueError("This speaker cannot reply at the current step.")
    updated = deepcopy(run)
    question = updated["current_question"]
    node_id = question["node_id"]
    question_node = updated["_nodes"][node_id]
    saved_as = question_node["save_as"]
    updated["replies"].append({"node_id": node_id, "text": question["text"], "question": question["text"], "answer": message})
    _message(updated, "user", message, node_id)
    direct_match = None
    if question.get("options"):
        condition_id = _only_successor(updated["_outgoing"], node_id)
        edges = updated["_outgoing"][condition_id]
        direct_match = _select_branch(edges, message, allow_phrases=True)
        if direct_match.ambiguous:
            _message(updated, "assistant", "Please choose one option: " + " / ".join(question["options"]) + ".", node_id)
            _record(updated, "choice_clarification", node_id, answer=message, condition_node_id=condition_id)
            return updated
    updated["variables"][saved_as] = message
    _record(updated, "reply", node_id, answer=message, save_as=saved_as)
    updated["current_question"] = None
    _advance(updated, _only_successor(updated["_outgoing"], node_id), direct_match)
    return updated
