"""Wati 流程的图语义校验、资源来源检查和英文说明。

Validate flow graphs, verify resource URLs, and explain checked flows in English.
"""

from collections import defaultdict, deque
import re

from pydantic import ValidationError

from .schemas.flow import Flow, usable_http_url


def normalized(value: str) -> str:
    """比较分支和关键词时忽略首尾空白及大小写，保留原文供轨迹回放。

    Trim and case-fold values for keyword and branch matching. The run trace retains the
    original text for replay.
    """
    return value.strip().casefold()


def operator_mentioned(value: str, facts: list[str]) -> bool:
    """仅匹配主管文本中有词界的原值，避免把较长名称中的片段认成授权事实。

    Match a literal operator-supplied value case-insensitively without accepting a word fragment.
    """
    pattern = re.compile(r"(?<!\w)" + re.escape(normalized(value)) + r"(?!\w)")
    return any(pattern.search(normalized(fact)) for fact in facts)


def _issue(code: str, message: str, node_id: str | None = None, severity: str = "error") -> dict:
    """构造供模型修复和界面定位使用的问题记录。

    Build a diagnostic the model can use for repairs and the interface can associate with a
    node.
    """
    return {"code": code, "message": message, "node_id": node_id, "severity": severity}


def _schema_issues(candidate: dict, error: ValidationError) -> list[dict]:
    """把字段级结构错误映射回原始节点 ID 或连线起点。

    Map field validation errors to node IDs or edge sources in the original candidate.
    """
    issues = []
    for detail in error.errors(include_input=False, include_url=False):
        loc = detail["loc"]
        node_id = None
        if len(loc) >= 2 and loc[0] in ("nodes", "edges") and isinstance(loc[1], int):
            record = candidate[loc[0]][loc[1]]
            if isinstance(record, dict):
                key = "id" if loc[0] == "nodes" else "from"
                node_id = record.get(key) if isinstance(record.get(key), str) else None
        path = ".".join(map(str, loc)) or "flow"
        issues.append(_issue("INVALID_SCHEMA", f"{path}: {detail['msg']}", node_id))
    return issues


URL_PATTERN = re.compile(r"""https?://[^\s<>"'`]+""", re.IGNORECASE)


def inline_urls(text: str) -> set[str]:
    """提取原文或渲染文案里的完整 URL，处理句末标点及 Markdown 括号。

    Extract complete URLs from operator input or message text, accounting for sentence
    punctuation and Markdown delimiters.
    """
    found = set()
    for token in URL_PATTERN.findall(text):
        url = token.rstrip(".,;:!?，。；！？")
        for opener, closer in (("(", ")"), ("[", "]"), ("{", "}")):
            trailing = len(url) - len(url.rstrip(closer))
            excess = min(trailing, url.count(closer) - url.count(opener))
            if excess > 0:
                url = url[:-excess]
        found.add(url)
    return found


def _resource_issues(node: dict, text_urls: set[str], configured_urls: dict[str, str]) -> list[dict]:
    """按主管提供的事实检查消息与提问中的链接，保留缺资料与无来源的区别。

    Check message and question links against the operator's inputs. Report missing resources
    separately from URLs with no matching source.
    """
    issues = []
    urls = inline_urls(node.get("text", ""))
    key = node.get("resource_key")
    current = configured_urls.get(key)
    allowed_urls = text_urls
    if current:
        allowed_urls = {current}
    elif key is None:
        allowed_urls = text_urls.union(configured_urls.values())
    if "link" in node or key:
        link = node.get("link")
        if not link or not link.strip():
            message = f"Set link to the configured {key}." if current else "Ask the operator for the missing resource URL."
            issues.append(_issue("MISSING_RESOURCE", message, node["id"]))
        elif current and link != current:
            issues.append(_issue("RESOURCE_MISMATCH", f"Use the current {key} for this message.", node["id"]))
        else:
            urls.add(link)
    for url in sorted(urls):
        if not usable_http_url(url) or url not in allowed_urls:
            issues.append(_issue("UNVERIFIED_URL", f"Supply an operator-provided HTTP(S) URL for {url}.", node["id"]))
    return issues


def _handoff_issues(node: dict, facts: list[str], resources: dict[str, str]) -> list[dict]:
    """按相应的销售配置及主管文字核对接手团队和具名人员，缺必要信息时要求补充。

    Check each handoff destination against the corresponding setting or operator input and
    flag a missing representative when the candidate calls for a named handoff.
    """
    issues = []
    configured_team = resources.get("sales_team")
    on_sales_team = normalized(node["team"]) == normalized(configured_team or "")
    for field, setting in (("team", "sales_team"), ("assignee", "sales_rep")):
        if field not in node:
            continue
        value = node[field]
        configured = resources.get(setting)
        if field == "assignee" and configured_team and not on_sales_team:
            configured = None
        if value is None:
            message = f"Use the configured {setting}." if configured else f"Ask the operator for the {setting}."
            issues.append(_issue("MISSING_ASSIGNEE", message, node["id"]))
        elif field == "assignee" and on_sales_team and configured and normalized(value) != normalized(configured):
            issues.append(_issue("ASSIGNEE_MISMATCH", "Use the current sales_rep for this sales team.", node["id"]))
        elif normalized(value) != normalized(configured or "") and not operator_mentioned(value, facts):
            issues.append(_issue(f"UNVERIFIED_{field.upper()}",
                                 f"Use an operator-provided {field}, or ask which {field} to assign.", node["id"]))
    return issues


def _edge_issues(node: dict, edges: list[dict]) -> list[dict]:
    """保证普通节点只有一个后继，条件分支的比较值和默认出口不冲突。

    Check that ordinary nodes have at most one successor and that each condition has unambiguous
    answer and fallback branches.
    """
    issues = []
    node_id = node["id"]
    if node["type"] != "condition":
        if len(edges) > 1 or any("equals" in edge or "default" in edge for edge in edges):
            issues.append(_issue("INVALID_EDGES", "Use at most one unlabeled outgoing edge.", node_id))
        return issues
    labels = set()
    default_count = 0
    for edge in edges:
        if "equals" in edge and isinstance(edge["equals"], str) and "default" not in edge:
            label = normalized(edge["equals"])
            if label in labels:
                issues.append(_issue("DUPLICATE_BRANCH", f"Duplicate answer branch: {edge['equals']}.", node_id))
            labels.add(label)
        elif edge.get("default") is True and "equals" not in edge:
            default_count += 1
        else:
            issues.append(_issue("INVALID_BRANCH", "A branch requires either equals or default: true.", node_id))
    if not labels:
        issues.append(_issue("MISSING_BRANCH", "Add at least one explicitly matched branch.", node_id))
    if default_count > 1:
        issues.append(_issue("DUPLICATE_DEFAULT", "Use a single default branch.", node_id))
    elif default_count == 0:
        issues.append(_issue("NO_DEFAULT", "Unmatched answers will stop here. Consider a fallback.", node_id, "warning"))
    return issues


def _reachable(entry: str, nodes: dict, outgoing: dict, before_assignment: str | None = None) -> set[str]:
    """查找从入口可达的节点；指定变量时，在写入该变量的提问处截断路径。

    Find nodes reachable from the entry. When checking a variable, stop each path at the
    question that first assigns it.
    """
    seen = set()
    pending = [entry]
    while pending:
        node_id = pending.pop()
        if node_id in seen or node_id not in nodes:
            continue
        seen.add(node_id)
        node = nodes[node_id]
        if before_assignment is not None and node.get("save_as") == before_assignment:
            continue
        pending.extend(edge["to"] for edge in outgoing.get(node_id, []))
    return seen


def _loop_target(entry: str, outgoing: dict) -> str | None:
    """找出入口可达的回边目标，普通分支汇合不算循环，长图也不消耗调用栈。

    Find a reachable back edge using an iterative traversal. Branches that converge on an
    existing step do not form a loop by themselves.
    """
    visited = {entry}
    active = {entry}
    stack = [(entry, iter(outgoing.get(entry, [])))]
    while stack:
        node_id, edges = stack[-1]
        edge = next(edges, None)
        if edge is None:
            active.remove(node_id)
            stack.pop()
            continue
        target = edge["to"]
        if target in active:
            return target
        if target not in visited:
            active.add(target)
            visited.add(target)
            stack.append((target, iter(outgoing.get(target, []))))
    return None


def validate_flow(candidate: dict, facts: list[str], *, resources: dict[str, str] | None = None) -> list[dict]:
    """先查结构与图语义，再用主管文本及当前配置核对资源；提供配置时也核对转接目标。

    Check graph structure, path variables, and URL provenance. With an operator resource
    snapshot, also verify handoff destinations against that snapshot and the operator's words.
    """
    try:
        Flow.model_validate(candidate)
    except ValidationError as error:
        return _schema_issues(candidate, error)
    issues = []
    nodes = {}
    outgoing = defaultdict(list)
    text_urls = {url for fact in facts for url in inline_urls(fact)}
    configured_urls = {key: url for key, url in (resources or {}).items() if key in {"product_url", "seller_guide_url"}}
    naming_facts = [URL_PATTERN.sub(" ", fact) for fact in facts]
    for node in candidate["nodes"]:
        node_id = node["id"]
        if node_id in nodes:
            issues.append(_issue("DUPLICATE_ID", f"Node ID {node_id} is already in use.", node_id))
        nodes[node_id] = node
        if node["type"] in {"send_message", "ask_question"}:
            issues.extend(_resource_issues(node, text_urls, configured_urls))
        elif node["type"] == "assign_to_team" and resources is not None:
            issues.extend(_handoff_issues(node, naming_facts, resources))
    for edge in candidate["edges"]:
        source, target = edge["from"], edge["to"]
        if source not in nodes or target not in nodes:
            issues.append(_issue("DANGLING_EDGE", f"The edge from {source} to {target} references a missing node.", source))
        outgoing[source].append(edge)
    entry = candidate["entry"]
    if entry not in nodes:
        issues.append(_issue("INVALID_ENTRY", f"The starting node {entry} does not exist."))
    reachable = _reachable(entry, nodes, outgoing)
    conditions = defaultdict(list)
    for node_id, node in nodes.items():
        issues.extend(_edge_issues(node, outgoing[node_id]))
        if node_id not in reachable:
            issues.append(_issue("UNREACHABLE", "This step cannot be reached from the starting node.", node_id, "warning"))
        if node["type"] == "condition":
            conditions[node["variable"]].append(node_id)
    for variable, uses in conditions.items():
        before_assignment = _reachable(entry, nodes, outgoing, variable)
        for node_id in uses:
            if node_id in before_assignment:
                issues.append(_issue("UNASSIGNED_VARIABLE", f"Collect {variable} before checking it on every path.", node_id))
    loop_target = _loop_target(entry, outgoing)
    if loop_target is not None:
        issues.append(_issue("POSSIBLE_LOOP", "A path returns to this step. Check how the customer can exit.",
                             loop_target, "warning"))
    return issues


def reply_condition(question: dict, nodes: dict, outgoing: dict) -> dict | None:
    """定位直接按这道题的回答分流的条件节点，供客户试聊与草稿说明使用。

    Find the immediate condition that routes on this question's answer for simulation and review.
    """
    edges = outgoing.get(question["id"], [])
    if question["type"] != "ask_question" or len(edges) != 1:
        return None
    target = nodes.get(edges[0]["to"])
    if target and target["type"] == "condition" and target["variable"] == question["save_as"]:
        return target
    return None


def _describe_node(node: dict) -> str:
    """把已校验节点转换成主管可对照检查的英文动作描述。

    Describe a checked node's action in English so the operator can compare it with the intended
    behavior.
    """
    kind = node["type"]
    if kind == "ask_question":
        return f'Ask “{node["text"]}” and save the reply as {node["save_as"]}.'
    if kind == "send_message":
        suffix = f' Include {node["link"]}.' if node.get("link") else ""
        return f'Send “{node["text"]}”.{suffix}'
    if kind == "wait":
        return f'Wait {node["duration"]} {node["unit"]}.'
    if kind == "assign_to_team":
        if node.get("assignee"):
            return f'Assign the conversation to {node["assignee"]} on the {node["team"]} team.'
        return f'Assign the conversation to {node["team"]}.'
    return f'Check the saved answer for {node["variable"]}.'


def explain_flow(flow: dict) -> str:
    """从入口遍历已检查的节点和分支，以英文步骤解释同一份草稿。

    Follow the checked graph from its entry and explain its steps and branches in English.
    """
    trigger = flow["trigger"]
    if trigger["type"] == "new_contact_message":
        opening = "Start when a new contact sends a message."
    else:
        contact = "a new contact" if trigger.get("new_contact_only") else "a contact"
        opening = f'Start when {contact} sends the keyword “{trigger["keyword"]}”.'
    nodes = {node["id"]: node for node in flow["nodes"]}
    outgoing = defaultdict(list)
    for edge in flow["edges"]:
        outgoing[edge["from"]].append(edge)
    order = {}
    pending = deque([flow["entry"]])
    while pending:
        node_id = pending.popleft()
        if node_id not in order:
            order[node_id] = len(order) + 1
            pending.extend(edge["to"] for edge in outgoing[node_id])
    lines = [opening]
    for node_id, step in order.items():
        node = nodes[node_id]
        text = f"{step}. {_describe_node(node)}"
        if node["type"] == "ask_question":
            condition = reply_condition(node, nodes, outgoing)
            if condition:
                if condition.get("match_mode") == "exact":
                    text += " Compare the whole reply with the configured branch values."
                else:
                    options = [f'“{e["equals"]}”' for e in outgoing[condition["id"]] if "equals" in e]
                    text += f' Quick replies offer {", ".join(options)}.'
                    text += " A typed answer can name one option in a sentence."
        if node["type"] == "condition":
            for edge in sorted(outgoing[node_id], key=lambda branch: branch.get("default", False)):
                label = "For other answers" if edge.get("default") else f'For “{edge["equals"]}”'
                text += f' {label}, go to step {order[edge["to"]]}.'
            if not any(edge.get("default") for edge in outgoing[node_id]):
                text += " Other answers stop the run."
        elif outgoing[node_id]:
            text += f' Continue to step {order[outgoing[node_id][0]["to"]]}.'
        else:
            text += " The automation finishes here. The customer can keep messaging in this chat."
        lines.append(text)
    loop_target = _loop_target(flow["entry"], outgoing)
    if loop_target is not None:
        lines.append(f"A path loops back to step {order[loop_target]}. A simulation that reaches the step limit stops.")
    return "\n".join(lines)
