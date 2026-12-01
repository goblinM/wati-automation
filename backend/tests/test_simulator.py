"""以固定图验证触发、逐步执行、重新试跑以及跨版本隔离。

Use fixed graphs to test triggers, execution steps, replay, and isolation between revisions.
"""

import unittest

from app.simulator import reply_run, start_run


def keyword_flow():
    """测试图限定新联系人和关键词，在一个分支等待、另一个分支直接转接。

    Build a flow for new contacts matching a keyword, with a wait on one branch and an immediate
    handoff on the other.
    """
    return {
        "trigger": {"type": "keyword", "keyword": "VISIT", "new_contact_only": True},
        "entry": "question",
        "nodes": [
            {"id": "question", "type": "ask_question", "text": "Tour or callback?", "save_as": "purpose"},
            {"id": "route", "type": "condition", "variable": "purpose"},
            {"id": "delay", "type": "wait", "duration": 15, "unit": "minutes"},
            {"id": "guide", "type": "send_message", "text": "Read the guide.", "link": "https://example.com/tour"},
            {"id": "team", "type": "assign_to_team", "team": "Reception"},
        ],
        "edges": [
            {"from": "question", "to": "route"},
            {"from": "route", "equals": "tour", "to": "delay"},
            {"from": "delay", "to": "guide"},
            {"from": "route", "equals": "callback", "to": "team"},
        ],
    }


class SimulatorTest(unittest.TestCase):
    """运行快照与当前草稿分离，每个结束状态均可从实际返回的轨迹验证。

    Check run snapshots against their execution traces, including runs whose original draft has
    since changed.
    """

    def test_compound_gate_keeps_individual_results_and_event(self):
        """每项触发条件独立反馈，任一项未满足时不执行机器人动作。

        Record each trigger check independently and run bot actions only when all checks pass.
        """
        for message, new, pass_keyword in [("hello", True, False), ("VISIT", False, True)]:
            event = {"message": message, "is_new_contact": new}
            run = start_run("draft", 1, keyword_flow(), event)
            self.assertEqual(run["event"], event)
            self.assertEqual(run["status"], "not_triggered")
            self.assertEqual([m["role"] for m in run["messages"]], ["user"])
            self.assertEqual(run["trace"][0]["checks"], {"keyword": pass_keyword, "new_contact": new})
            with self.assertRaises(ValueError):
                reply_run(run, "tour")

    def test_start_question_is_distinct_from_trigger_and_replies_are_snapshots(self):
        """首条消息不填回答，虚拟延时只在命中分支出现且原始回复可回放。

        Keep the trigger message separate from the answer, apply the delay on its branch, and
        preserve the reply for replay.
        """
        initial = start_run("draft", 7, keyword_flow(), {"message": " ViSiT ", "is_new_contact": True})
        self.assertEqual(initial["status"], "waiting_reply")
        self.assertEqual(initial["variables"], {})
        final = reply_run(initial, " Tour ")
        self.assertEqual(final["current_question"], None)
        self.assertEqual(final["status"], "completed")
        self.assertEqual(final["revision"], 7)
        self.assertEqual(final["virtual_seconds"], 900)
        self.assertEqual(final["variables"]["purpose"], " Tour ")
        self.assertEqual(final["replies"][0]["question"], "Tour or callback?")
        self.assertEqual(final["replies"][0]["node_id"], "question")
        self.assertEqual(final["replies"][0]["answer"], " Tour ")
        self.assertEqual(final["messages"][-1]["text"], "Read the guide.")
        self.assertEqual(final["messages"][-1]["link"], "https://example.com/tour")
        self.assertEqual([e["type"] for e in final["trace"]],
                         ["trigger_check", "ask_question", "reply", "branch_taken", "wait", "send_message"])
        self.assertEqual(initial["replies"], [])
        direct = reply_run(initial, "callback")
        self.assertEqual(direct["status"], "handed_off")
        self.assertEqual(direct["virtual_seconds"], 0)
        self.assertEqual(direct["trace"][-1]["team"], "Reception")
        self.assertEqual(direct["messages"][-1]["sender"], "Reception")

    def test_old_snapshot_and_replay_on_new_fallback(self):
        """修订只影响新试跑，旧会话保留原问题、未匹配回答、版本和终止轨迹。

        Apply the revision to new runs and preserve the earlier run's question, unmatched reply,
        revision, and final trace.
        """
        graph = keyword_flow()
        old = start_run("draft", 1, graph, {"message": "VISIT", "is_new_contact": True})
        graph["nodes"].append({"id": "support", "type": "assign_to_team", "team": "Support"})
        graph["edges"].append({"from": "route", "default": True, "to": "support"})
        stopped = reply_run(old, "not sure")
        self.assertEqual(stopped["status"], "stopped")
        self.assertEqual(stopped["trace"][-1]["type"], "unmatched_answer")
        self.assertEqual(stopped["trace"][-1]["answer"], "not sure")
        fresh = start_run("draft", 2, graph, stopped["event"])
        self.assertNotEqual(stopped["run_id"], fresh["run_id"])
        stored_reply = stopped["replies"][0]
        self.assertEqual(stored_reply["question"], fresh["current_question"]["text"])
        replayed = reply_run(fresh, stored_reply["answer"])
        self.assertEqual(replayed["trace"][-1]["team"], "Support")
        self.assertEqual(stopped["revision"], 1)
        self.assertEqual(stopped["trace"][-1]["node_id"], "route")

    def test_terminal_question_requires_nonempty_answer(self):
        """无后继的提问也要等待有效输入，只在消费客户答复后完成。

        Keep a terminal question open until it receives a nonempty customer reply.
        """
        graph = {"trigger": {"type": "new_contact_message"}, "entry": "q",
                 "nodes": [{"id": "q", "type": "ask_question", "text": "Name?", "save_as": "name"}],
                 "edges": []}
        with self.assertRaises(ValueError):
            start_run("draft", 1, graph, {"message": "   ", "is_new_contact": True})
        initial = start_run("draft", 1, graph, {"message": "hello", "is_new_contact": True})
        self.assertNotIn("options", initial["current_question"])
        with self.assertRaises(ValueError):
            reply_run(initial, "   ")
        complete = reply_run(initial, "Ada")
        self.assertEqual(complete["status"], "completed")
        continued = reply_run(complete, "Ben")
        self.assertEqual(continued["messages"][-1]["text"], "Ben")
        self.assertEqual(continued["trace"][-1]["type"], "post_completion_message")
        self.assertEqual(continued["replies"], complete["replies"])
        self.assertEqual(continued["variables"], {"name": "Ada"})
        self.assertEqual(complete["messages"][-1]["text"], "Ada")
        with self.assertRaises(ValueError):
            reply_run(complete, "Ben", speaker="sales")

    def test_choice_options_and_sentence_replies_come_from_the_graph(self):
        """只展示显式选择标签，按句中独立短语选路，同时保留客户完整回答。

        Derive choices from explicit edges, match whole phrases, and keep the original reply.
        """
        graph = keyword_flow()
        graph["edges"][1]["equals"] = "Group Tour"
        graph["edges"].insert(0, {"from": "route", "to": "team", "default": True})
        event = {"message": "VISIT", "is_new_contact": True}
        run = start_run("draft", 1, graph, event)
        self.assertEqual(run["current_question"]["options"], ["Group Tour", "callback"])
        reply = "I'd like a GROUP   TOUR, please!"
        matched = reply_run(run, reply)
        taken = next(step for step in matched["trace"] if step["type"] == "branch_taken")
        self.assertEqual((taken["equals"], taken["answer"], taken["default"]), ("Group Tour", reply, False))
        self.assertEqual(matched["variables"]["purpose"], reply)
        self.assertEqual(matched["replies"][-1]["answer"], reply)
        substring = reply_run(run, "We are group tourists.")
        self.assertTrue(next(step for step in substring["trace"] if step["type"] == "branch_taken")["default"])
        self.assertEqual(start_run("draft", 1, graph, {**event, "message": "I'd like a VISIT!"})["status"],
                         "not_triggered")

    def test_ambiguous_choice_waits_for_correction_and_replays_both_replies(self):
        """模糊或否定选择不触发兜底，重放能在同一道题依次复现澄清与纠正。

        Keep ambiguous mentions at the question even with a fallback. Replay both the ambiguous
        reply and its correction against the same question.
        """
        graph = keyword_flow()
        graph["edges"].append({"from": "route", "to": "team", "default": True})
        initial = start_run("draft", 1, graph, {"message": "VISIT", "is_new_contact": True})
        for text in ("tour or callback", "I'm not requesting a tour.", "Maybe a callback",
                     "I don’t need a callback", "Anything but a tour.", "Would a tour work?"):
            with self.subTest(text=text):
                paused = reply_run(initial, text)
                self.assertEqual(paused["status"], "waiting_reply")
                self.assertEqual(paused["current_question"], initial["current_question"])
                self.assertEqual(paused["variables"], {})
                self.assertEqual([msg["role"] for msg in paused["messages"][-2:]], ["user", "assistant"])
                self.assertEqual(paused["trace"][-1]["type"], "choice_clarification")
                self.assertFalse(any(step["type"] == "branch_taken" for step in paused["trace"]))
        corrected = reply_run(paused, "callback")
        replay = start_run("draft", 2, graph, corrected["event"])
        for saved in corrected["replies"]:
            self.assertEqual(replay["current_question"]["text"], saved["question"])
            self.assertEqual(replay["current_question"]["node_id"], saved["node_id"])
            replay = reply_run(replay, saved["answer"])
        self.assertEqual(corrected["replies"], replay["replies"])
        self.assertEqual(len(replay["replies"]), 2)
        self.assertEqual(replay["trace"][-1]["team"], "Reception")
        unknown = reply_run(initial, "not sure")
        self.assertTrue(next(step for step in unknown["trace"] if step["type"] == "branch_taken")["default"])

    def test_exact_comparison_hides_options_and_accepts_only_full_answer(self):
        """精确条件隐藏可能敏感的预期值，不根据回复中提及的字符串选路。

        Hide the expected values of an exact comparison and require a complete answer match.
        """
        graph = keyword_flow()
        graph["nodes"][1]["match_mode"] = "exact"
        initial = start_run("draft", 2, graph, {"message": "VISIT", "is_new_contact": True})
        self.assertNotIn("options", initial["current_question"])
        self.assertEqual(reply_run(initial, "Please arrange a callback.")["status"], "stopped")
        self.assertEqual(reply_run(initial, " CALLBACK ")["trace"][-1]["team"], "Reception")

    def test_nonadjacent_conditions_need_explicit_choice_mode_for_phrase_matching(self):
        """有中间动作时保持旧式精确比较，只有显式 choice 能解释长句且不能回跳重问。

        Keep later conditions exact by default. Explicit choice mode can match a sentence but
        cannot rewind past intervening actions to clarify an ambiguous answer.
        """
        graph = keyword_flow()
        graph["nodes"].append({"id": "tick", "type": "wait", "duration": 1, "unit": "seconds"})
        graph["edges"][0]["to"] = "tick"
        graph["edges"].append({"from": "tick", "to": "route"})
        event = {"message": "VISIT", "is_new_contact": True}
        old = start_run("draft", 1, graph, event)
        self.assertNotIn("options", old["current_question"])
        self.assertEqual(reply_run(old, "I want a callback")["status"], "stopped")
        graph["nodes"][1]["match_mode"] = "choice"
        new = start_run("draft", 2, graph, event)
        self.assertEqual(reply_run(new, "I want a callback")["trace"][-1]["team"], "Reception")
        self.assertEqual(reply_run(new, "tour or callback")["status"], "stopped")

    def test_default_listed_first_cannot_swallow_explicit_match(self):
        """即使模型把兜底边放在第一条，明确值仍必须走自己的动作路径。

        Prefer an explicit match even when the model lists the default edge first.
        """
        graph = keyword_flow()
        graph["edges"].insert(0, {"from": "route", "to": "team", "default": True})
        started = start_run("draft", 2, graph, {"message": "VISIT", "is_new_contact": True})
        explicit = reply_run(started, "tour")
        self.assertEqual(explicit["trace"][-1]["type"], "send_message")
        fallback = reply_run(started, "else")
        self.assertTrue(next(step for step in fallback["trace"] if step["type"] == "branch_taken")["default"])
        self.assertEqual(fallback["trace"][-1]["team"], "Reception")

    def test_preexisting_contact_can_match_simple_keyword_and_cycle_stops(self):
        """省略联系人限制的旧草稿仍能启动，成环的草稿受累计步数保护。

        Allow existing contacts to match a keyword-only trigger and stop cyclic runs at the
        cumulative step limit.
        """
        graph = {"trigger": {"type": "keyword", "keyword": "X"}, "entry": "tick",
                 "nodes": [{"id": "tick", "type": "wait", "duration": 1, "unit": "seconds"}],
                 "edges": [{"from": "tick", "to": "tick"}]}
        result = start_run("loop", 1, graph, {"message": "x", "is_new_contact": False})
        self.assertEqual(result["status"], "stopped")
        self.assertEqual(result["trace"][-1]["type"], "step_limit")
        self.assertEqual(result["virtual_seconds"], len(result["trace"]) - 2)

    def test_named_handoff_allows_both_speakers_without_restarting_the_automation(self):
        """具名销售和客户可以在同一试跑中继续聊天，自动化问答历史与问候保持独立。

        Keep the named sales representative and customer in the same run, without replaying the
        greeting or consuming a bot question for a human message.
        """
        graph = keyword_flow()
        graph["nodes"][-1]["assignee"] = "Alice"
        initial = start_run("draft", 1, graph, {"message": "VISIT", "is_new_contact": True})
        self.assertIsNone(initial["handoff"])
        with self.assertRaises(ValueError):
            reply_run(initial, "Hello", speaker="sales")
        joined = reply_run(initial, "callback")
        self.assertEqual(joined["status"], "handed_off")
        self.assertEqual(joined["handoff"], {"team": "Reception", "assignee": "Alice"})
        notice, greeting = joined["messages"][-2:]
        self.assertIn("Alice from Reception joined", notice["text"])
        self.assertEqual((notice["role"], greeting["role"], greeting["sender"]), ("system", "sales", "Alice"))
        self.assertIn("How can I help", greeting["text"])
        with self.assertRaises(ValueError):
            reply_run(joined, " ", speaker="sales")
        with self.assertRaises(ValueError):
            reply_run(joined, "Hello", speaker="bot")
        updated = joined
        for speaker, text in [("customer", "Can we talk at 4?"), ("sales", "That works for me."), ("customer", "Thanks!")]:
            updated = reply_run(updated, text, speaker=speaker)
            self.assertEqual(updated["messages"][-1]["text"], text)
            self.assertEqual(updated["trace"][-1]["speaker"], speaker)
        self.assertEqual(updated["run_id"], initial["run_id"])
        self.assertEqual(updated["status"], "handed_off")
        self.assertEqual([m["role"] for m in updated["messages"][-3:]], ["user", "sales", "user"])
        self.assertEqual(updated["messages"][-2]["sender"], "Alice")
        self.assertEqual(len(updated["messages"]), len(joined["messages"]) + 3)
        self.assertEqual(updated["replies"], joined["replies"])
        self.assertEqual(updated["variables"], {"purpose": "callback"})
        self.assertEqual(sum(step["type"] == "handoff_joined" for step in updated["trace"]), 1)

    def test_handoff_waits_for_question_and_message_after_assignment(self):
        """转接节点后仍处理待答问题和发送动作，直到这些步骤结束才允许销售发言。

        Run the question and message following assignment before opening the handoff chat.
        """
        graph = keyword_flow()
        graph["nodes"].append({"id": "time", "type": "ask_question", "text": "What time?", "save_as": "time"})
        graph["edges"].extend([{"from": "team", "to": "time"}, {"from": "time", "to": "guide"}])
        initial = start_run("draft", 1, graph, {"message": "VISIT", "is_new_contact": True})
        pending = reply_run(initial, "callback")
        self.assertEqual(pending["status"], "waiting_reply")
        self.assertFalse(any(m["role"] == "sales" for m in pending["messages"]))
        with self.assertRaises(ValueError):
            reply_run(pending, "Not yet", speaker="sales")
        joined = reply_run(pending, "2pm")
        self.assertEqual(joined["status"], "handed_off")
        self.assertEqual([step["type"] for step in joined["trace"][-2:]], ["send_message", "handoff_joined"])
        self.assertEqual(joined["messages"][-3]["link"], "https://example.com/tour")
        self.assertEqual(joined["handoff"], {"team": "Reception", "assignee": None})
        self.assertEqual(reply_run(joined, "Hello", speaker="sales")["messages"][-1]["sender"], "Reception")

    def test_resource_url_is_separate_and_quoted_message_is_preserved(self):
        """消息文案已包含地址时只保留一份原文，并单独提供实际资源链接。

        Keep the operator's original text when it already mentions the URL, and expose the
        structured link for rendering.
        """
        graph = keyword_flow()
        node = next(node for node in graph["nodes"] if node["id"] == "guide")
        node["text"] = f"Start here: {node['link']}"
        start = start_run("draft", 1, graph, {"message": "VISIT", "is_new_contact": True})
        complete = reply_run(start, "tour")
        self.assertEqual(complete["status"], "completed")
        self.assertIsNone(complete["handoff"])
        self.assertEqual(complete["messages"][-1], {
            "role": "assistant", "text": node["text"], "link": node["link"], "node_id": "guide"
        })
