"""固定草稿回归，覆盖模型输出结构、链接归属、连线和全路径变量检查。

Use fixed drafts to test model output structure, URL provenance, graph edges, and variable
assignments on every path.
"""

import json
import unittest

from app.flow import explain_flow, validate_flow
from app.schemas.flow import flow_schema


def branch_graph():
    """构造两条路径汇合的候选，只有其中一条路径采集 contact_name。

    Build two paths that converge on the same condition, only one of which collects contact_name.
    """
    return {
        "trigger": {"type": "new_contact_message"}, "entry": "q",
        "nodes": [
            {"id": "q", "type": "ask_question", "text": "New or existing?", "save_as": "kind"},
            {"id": "branch", "type": "condition", "variable": "kind"},
            {"id": "name", "type": "ask_question", "text": "Your name?", "save_as": "contact_name"},
            {"id": "join", "type": "condition", "variable": "contact_name"},
            {"id": "last", "type": "assign_to_team", "team": "Desk"},
        ],
        "edges": [
            {"from": "q", "to": "branch"},
            {"from": "branch", "equals": "new", "to": "name"},
            {"from": "branch", "default": True, "to": "join"},
            {"from": "name", "to": "join"},
            {"from": "join", "equals": "Alex", "to": "last"},
        ],
    }


class FlowTest(unittest.TestCase):
    """校验器按照图上实际关系发现问题，保留可修复的位置与问题码。

    Check that the validator reports graph problems with the node locations and codes needed to
    fix them.
    """

    def test_every_entry_path_must_have_collected_the_variable(self):
        """某条分支已提问也不能掩盖另一条到达同条件时变量未赋值。

        Report an unassigned variable when any incoming path skips the question that would set it.
        """
        candidate = branch_graph()
        issues = validate_flow(candidate, [])
        self.assertTrue(any(i["code"] == "UNASSIGNED_VARIABLE" and i["node_id"] == "join" for i in issues))
        candidate["edges"][2]["to"] = "name"
        self.assertEqual([(i["code"], i["severity"]) for i in validate_flow(candidate, [])],
                         [("NO_DEFAULT", "warning")])

    def test_dangling_and_normalized_duplicate_edges(self):
        """统一匹配规则后，同一回答不能选中两条边，悬空引用需定位。

        Locate dangling references and reject edges that match the same normalized reply.
        """
        candidate = branch_graph()
        candidate["edges"].append({"from": "branch", "equals": " NEW ", "to": "absent"})
        issues = validate_flow(candidate, [])
        self.assertTrue({("DANGLING_EDGE", "branch"), ("DUPLICATE_BRANCH", "branch")}
                        <= {(i["code"], i["node_id"]) for i in issues})

    def test_invalid_durations_and_units_point_to_node(self):
        """浮点数、布尔值、零、负时长和未知单位不应进入已检查草稿。

        Report the wait node for floating-point, boolean, zero, or negative durations and unknown
        time units.
        """
        for value, unit in [(0, "minutes"), (-1, "seconds"), (True, "minutes"), (1.5, "hours"), (10, "days")]:
            with self.subTest(duration=value, unit=unit):
                item = {"id": "delay", "type": "wait", "duration": value, "unit": unit}
                graph = {"trigger": {"type": "keyword", "keyword": "GO"}, "entry": "delay",
                         "nodes": [item], "edges": []}
                self.assertTrue(any(i["severity"] == "error" and i["node_id"] == "delay"
                                    for i in validate_flow(graph, [])))

    def test_supplied_facts_authorize_urls_including_inline_links(self):
        """空链接须追问，仅使用主管原文或后续补充中出现的准确资源。

        Flag missing links and require each resource URL to match one supplied by the operator.
        """
        node = {"id": "m", "type": "send_message", "text": "Read this.", "link": None}
        graph = {"trigger": {"type": "keyword", "keyword": "LINK"},
                 "entry": "m", "nodes": [node], "edges": []}
        self.assertEqual(validate_flow(graph, [])[0]["code"], "MISSING_RESOURCE")
        node["link"] = "https://example.com/guide"
        self.assertEqual(validate_flow(graph, ["https://example.com/guide-new"])[0]["code"], "UNVERIFIED_URL")
        facts = ["Send our guide.", "See [guide](https://example.com/guide)."]
        self.assertEqual(validate_flow(graph, facts), [])
        node["text"] += " https://other.test/unapproved"
        self.assertEqual(validate_flow(graph, facts)[0]["code"], "UNVERIFIED_URL")
        node.pop("link")
        node["text"] = "Hello."
        self.assertEqual(validate_flow(graph, []), [])

    def test_invalid_extra_fields_and_duplicate_identifiers(self):
        """不支持的节点字段、重复节点名、非法入口都产生可见诊断。

        Report unsupported node fields, duplicate node IDs, and an invalid entry point.
        """
        graph = branch_graph()
        graph["nodes"][0]["extra"] = True
        self.assertEqual(validate_flow(graph, [])[0]["node_id"], "q")
        del graph["nodes"][0]["extra"]
        graph["nodes"].append(graph["nodes"][0])
        graph["entry"] = "unknown"
        codes = {i["code"] for i in validate_flow(graph, [])}
        self.assertTrue({"INVALID_ENTRY", "DUPLICATE_ID"} <= codes)

    def test_edge_labels_and_unreachable_nodes(self):
        """普通节点与条件节点分别限制出边类型，独立节点给出可达性提醒。

        Enforce different edge labels for ordinary and condition nodes and warn about unreachable
        nodes.
        """
        graph = branch_graph()
        graph["edges"][0]["equals"] = "unused"
        graph["edges"][1]["default"] = False
        graph["edges"].append({"from": "branch", "default": True, "to": "last"})
        graph["nodes"].append({"id": "island", "type": "send_message", "text": "unused"})
        codes = {i["code"] for i in validate_flow(graph, [])}
        self.assertTrue({"INVALID_EDGES", "INVALID_BRANCH", "DUPLICATE_DEFAULT", "UNREACHABLE"} <= codes)

    def test_explanation_stays_bound_to_draft(self):
        """解释引用实际触发条件、分支值和接手团队，循环也能生成有限文案。

        Use the draft's trigger, branch values, and team names in the explanation and describe
        loops in finite text.
        """
        graph = branch_graph()
        graph["trigger"] = {"type": "keyword", "keyword": "VISIT", "new_contact_only": True}
        self.assertIn("The customer can keep messaging in this chat.", explain_flow(graph))
        graph["edges"].append({"from": "last", "to": "q"})
        explanation = explain_flow(graph)
        for fact in ("new contact", "VISIT", "Alex", "Desk", "other answers"):
            self.assertIn(fact.casefold(), explanation.casefold())
        self.assertIn("loops back to step 1", explanation)
        self.assertLess(len(explanation), 2000)

    def test_review_explains_choice_and_exact_reply_modes(self):
        """主管能区分可点选的分支与严格比较，错误的模式值应阻止提交。

        Show operators how customers can answer, and reject unsupported condition modes.
        """
        graph = branch_graph()
        graph["edges"][2]["to"] = "name"
        condition = graph["nodes"][1]
        self.assertIn('Quick replies offer “new”.', explain_flow(graph))
        condition["match_mode"] = "exact"
        question_step = explain_flow(graph).splitlines()[1]
        self.assertIn("Compare the whole reply", question_step)
        self.assertNotIn("Quick replies", question_step)
        condition["match_mode"] = "fuzzy"
        self.assertIn(("INVALID_SCHEMA", "branch"),
                      [(item["code"], item["node_id"]) for item in validate_flow(graph, [])])

    def test_malformed_model_payloads_return_diagnostics(self):
        """嵌套数组链接、非数组连线和错误的顶层值都应给出结构诊断而非抛异常。

        Return schema diagnostics for nested link arrays, malformed edges, and invalid top-level
        values.
        """
        base = {"entry": "guide", "trigger": {"type": "new_contact_message"}, "edges": [],
                "nodes": [{"id": "guide", "type": "send_message", "text": "Guide."}]}
        for edges in (None, {}, "not an array", [None], [["guide", "next"]], [{"from": ["nested"], "to": 1}]):
            with self.subTest(edges=edges):
                issues = validate_flow({**base, "edges": edges}, [])
                self.assertTrue(all(i["code"] == "INVALID_SCHEMA" for i in issues))
                self.assertTrue(issues)
        for candidate in (None, [], {"nodes": [0]}, {**base, "nodes": [{**base["nodes"][0], "link": [["url"]]}]}):
            issues = validate_flow(candidate, [])
            self.assertTrue(issues)
            self.assertEqual(issues[0]["code"], "INVALID_SCHEMA")
        self.assertEqual(issues[0]["node_id"], "guide")

    def test_deep_shared_paths_and_back_edge(self):
        """千步分支汇合保持可达且不会误报循环，加入回边后解释能指出循环位置。

        Verify that a deep graph with converging branches stays reachable and that the explanation
        locates an added back edge.
        """
        graph = branch_graph()
        graph["edges"][2]["to"] = "name"
        graph["edges"].append({"from": "last", "to": "tail0"})
        length = 1300
        for index in range(length):
            graph["nodes"].append({"id": f"tail{index}", "type": "wait", "duration": 1, "unit": "seconds"})
            if index:
                graph["edges"].append({"from": f"tail{index - 1}", "to": f"tail{index}"})
        self.assertEqual([i["code"] for i in validate_flow(graph, [])], ["NO_DEFAULT"])
        self.assertEqual(len(explain_flow(graph).splitlines()), 1 + len(graph["nodes"]))
        graph["edges"].append({"from": f"tail{length - 1}", "to": "branch"})
        issues = validate_flow(graph, [])
        self.assertIn(("POSSIBLE_LOOP", "branch", "warning"),
                      [(i["code"], i["node_id"], i["severity"]) for i in issues])
        self.assertIn("loops back to step 2", explain_flow(graph))

    def test_flow_schema_can_be_embedded_in_tool(self):
        """提供给模型的 schema 可作为另一个对象属性嵌入，没有失效的根引用。

        Check that the flow schema can be embedded as a tool parameter without dangling root
        references.
        """
        schema = flow_schema()
        self.assertEqual(set(schema["required"]), {"trigger", "entry", "nodes", "edges"})
        encoded = json.dumps(schema)
        for kind in ("new_contact_only", "assign_to_team", "save_as", "duration"):
            self.assertIn(kind, encoded)
        self.assertNotIn('"$ref"', encoded)
