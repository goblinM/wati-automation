"""单进程工作台的构建任务和独立模拟会话。

Store build tasks and their independent simulation runs within one server process.
"""

from uuid import uuid4


class Workspace:
    """在一次服务生命周期内保存构建检查点与各次试跑的完整快照。

    Keep build checkpoints and complete run snapshots for the lifetime of this application.
    """

    def __init__(self):
        """为当前应用创建独立索引，测试应用之间不会共享任务。

        Create separate build and run indexes for this workspace so test applications have
        independent state.
        """
        self.flows: dict[str, dict] = {}
        self.runs: dict[str, dict] = {}

    def new_build(self, prompt: str, source: str = "model", *, resources: dict[str, str] | None = None) -> dict:
        """在首次模型调用前保存原文和构建 ID，使无候选时也能接收澄清。

        Store the operator's request and assign a build ID before calling the model.
        Clarifications can then refer to a build that has no draft yet.
        """
        session = {
            "flow_id": uuid4().hex, "prompt": prompt, "source": source,
            "resources": dict(resources or {}),
            "input_version": 1, "checked_input_version": None,
            "revision": None, "status": "building", "flow": None,
            "issues": [], "question": None, "answers": [], "changes": [],
            "events": [], "explanation": None, "last_tool_result": None,
            "recovery": None,
        }
        self.flows[session["flow_id"]] = session
        return session
