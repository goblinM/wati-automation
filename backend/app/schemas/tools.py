"""定义构建 Agent 能选择的工具及模型需要提供的参数。

Tools available to the build agent and the arguments the model must supply.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .flow import flow_schema


class Arguments(BaseModel):
    """拒绝多余或类型错误的工具参数，让模型通过诊断自行修正。

    Reject extra fields and incorrect types so the model can correct its arguments from the
    diagnostics.
    """

    model_config = ConfigDict(extra="forbid", strict=True)


class CheckFlow(Arguments):
    """保留模型提交的原图，供公共图校验器定位每个问题。

    Keep the graph as the model submitted it so the shared validator can locate each issue.
    """

    candidate: dict


NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AskUser(Arguments):
    """保存向主管提出的具体问题和希望补充的字段。

    Record the question for the operator and the fields that still need an answer.
    """

    question: NonBlank
    fields: list[NonBlank] = Field(min_length=1)


class Finish(Arguments):
    """绑定待提交的确切候选版本，避免模型误用旧图。

    Identify the exact candidate revision to submit so a stale draft cannot be finalized.
    """

    revision: int = Field(ge=1)


TOOLS = {
    "check_flow": (CheckFlow, "Save and validate the complete candidate. Read its revision and diagnostics."),
    "ask_user": (AskUser, "Ask the operator for missing business facts, listing the outstanding fields."),
    "finish": (Finish, "Submit the latest checked revision after resolving its blocking errors."),
}


def tool_definitions() -> list[dict]:
    """为本轮提供工具的参数契约，候选参数复用校验器的完整节点与连线定义。

    Build the tool schemas for this turn using the validator’s node and edge definitions for the
    candidate.
    """
    result = []
    for name, (model, description) in TOOLS.items():
        schema = model.model_json_schema()
        if name == "check_flow":
            schema["properties"]["candidate"] = flow_schema()
        result.append({
            "type": "function",
            "function": {"name": name, "description": description, "parameters": schema},
        })
    return result
