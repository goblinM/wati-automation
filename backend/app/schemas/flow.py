"""主管审阅的 Flow 模型及构建工具使用的完整 JSON Schema。

Flow models for operator review and the full JSON Schema used by the build tools.
"""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]


def usable_http_url(value: str) -> bool:
    """检查主管配置或候选动作中的链接是否是可用的 HTTP(S) 绝对地址。

    Check URLs in operator settings and candidate actions for a valid HTTP(S) scheme and host.
    """
    if "\\" in value or any(character.isspace() or ord(character) < 32 for character in value):
        return False
    try:
        parsed = urlsplit(value)
        return (parsed.scheme in {"http", "https"} and bool(parsed.hostname) and parsed.port != 0
                and parsed.username is None and parsed.password is None)
    except ValueError:
        return False


class StrictModel(BaseModel):
    """模型只接受契约声明的键和值类型，防止拼错的参数被默默忽略。

    Accept only the declared keys and value types so misspelled parameters raise a validation
    error.
    """

    model_config = ConfigDict(extra="forbid", strict=True)


class NewContact(StrictModel):
    """新联系人发来的第一条消息可启动流程。

    Start the flow when a new contact sends their first message.
    """

    type: Literal["new_contact_message"]


class Keyword(StrictModel):
    """首条消息匹配关键词，可选同时限制为新联系人。

    Match the first message to a keyword, optionally requiring the sender to be a new contact.
    """

    type: Literal["keyword"]
    keyword: NonBlank
    new_contact_only: bool = False


class Node(StrictModel):
    """节点 ID 是当前草稿中连线和问题定位共同使用的引用。

    Edges and validation diagnostics refer to a node by its ID within the draft.
    """

    id: NonBlank


class SendMessage(Node):
    """发送客户可见的文字，显式空链接代表主管尚未补充资源。

    Send text to the customer. An explicit null link means the operator still needs to supply the
    resource.
    """

    type: Literal["send_message"]
    text: NonBlank
    link: str | None = Field(default=None, description=(
        "Omit for plain text. For a required resource use the operator-provided URL, "
        "or null if the operator has not supplied it."
    ))
    resource_key: Literal["product_url", "seller_guide_url"] | None = Field(default=None, description=(
        "Identify the requested product page or seller guide. Use its configured URL in link; "
        "use null for link when missing. Omit resource_key for unrelated links and plain text."
    ))


class AskQuestion(Node):
    """暂停试跑等待客户回复，并在命名变量中保存客户原话。

    Pause for a customer reply and store their exact words in the named variable.
    """

    type: Literal["ask_question"]
    text: NonBlank
    save_as: NonBlank


class Condition(Node):
    """比较当前会话中已写入的变量并选择唯一的出边。

    Compare a value saved in the current session to select an outgoing edge.
    """

    type: Literal["condition"]
    variable: NonBlank
    match_mode: Literal["choice", "exact"] | None = Field(default=None, description=(
        "Use choice for customer options: accept a selected label or one clear label within a reply. "
        "Use exact when the entire reply must match. If omitted, a question feeding this condition "
        "directly on its saved variable supports choice replies; other comparisons use exact matching."
    ))


class AssignTeam(Node):
    """在模拟轨迹中记录本次对话要转交的团队。

    Record in the simulation trace which team should receive the conversation.
    """

    type: Literal["assign_to_team"]
    team: NonBlank
    assignee: NonBlank | None = Field(default=None, description=(
        "The authorized representative for a named handoff. Use null if a required name is missing. "
        "Omit assignee when the operator requests only a team."
    ))


class Wait(Node):
    """将指定时长应用到当前分支的虚拟时间。

    Advance virtual time on the current branch by the specified duration.
    """

    type: Literal["wait"]
    duration: Annotated[int, Field(gt=0)]
    unit: Literal["seconds", "minutes", "hours"]


class Edge(StrictModel):
    """表达从一个节点到另一个节点的普通连接或带标签的条件连接。

    Connect two nodes with an ordinary edge or a labeled condition branch.
    """

    source: NonBlank = Field(alias="from")
    to: NonBlank
    equals: NonBlank | None = Field(default=None, description="Only on an explicit condition branch; otherwise omit.")
    default: bool | None = Field(default=None, description="Use true for a fallback branch; otherwise omit.")


class Flow(StrictModel):
    """主管审阅、校验器检查与模拟器执行的共同草稿结构。

    The draft that the operator reviews, the validator checks, and the simulator executes.
    """

    trigger: Annotated[NewContact | Keyword, Field(discriminator="type")]
    entry: NonBlank
    nodes: Annotated[list[Annotated[SendMessage | AskQuestion | Condition | AssignTeam | Wait,
                                    Field(discriminator="type")]], Field(min_length=1)]
    edges: list[Edge]


def flow_schema() -> dict:
    """展开嵌套类型引用，以便把完整流程契约嵌入工具的 candidate 参数中。

    Expand nested type references so the complete flow schema can be embedded in the candidate
    argument.
    """
    schema = Flow.model_json_schema()
    definitions = schema.pop("$defs")

    def expand(item):
        """把当前片段中的本地引用还原成可独立嵌入的 JSON Schema。

        Resolve local references in this fragment so the schema can be embedded on its own.
        """
        if isinstance(item, list):
            return [expand(value) for value in item]
        if isinstance(item, dict):
            if "$ref" in item:
                return expand(definitions[item["$ref"].split("/")[-1]])
            return {key: expand(value) for key, value in item.items() if key != "discriminator"}
        return item

    return expand(schema)
