"""主管构建与客户试跑 API 的请求、响应及字段约束。

Request and response models for building flows as an operator and testing them as a customer.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, StrictBool, field_validator

from .flow import usable_http_url


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]
Revision = Annotated[int, Field(strict=True, ge=1)]


class Input(BaseModel):
    """拒绝未声明的外部字段，防止客户端覆盖服务端版本或构建状态。

    Reject undeclared fields so clients cannot overwrite server-managed versions or build state.
    """
    model_config = ConfigDict(extra="forbid")


class Resources(Input):
    """主管为本次构建填写的产品页、卖家指南、销售团队和可选负责人。

    Product and seller-guide URLs, sales team, and optional representative supplied for this build.
    """
    product_url: Text | None = None
    seller_guide_url: Text | None = None
    sales_team: Text | None = None
    sales_rep: Text | None = None

    @field_validator("product_url", "seller_guide_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        """校验已配置的资源地址并保留原始拼写，以便核对模型输出。

        Validate each configured URL and keep its spelling for comparison with generated links.
        """
        if value is not None and not usable_http_url(value):
            raise ValueError("Use an absolute HTTP or HTTPS URL with a hostname and no embedded credentials.")
        return value


class Create(Input):
    """主管首次创建流程的完整业务需求。

    The original business rule the operator submits to create a flow.
    """
    prompt: Text
    resources: Resources = Field(default_factory=Resources)


class Clarification(Input):
    """主管对当前待答问题的补充，问题标识用于拒绝重复消费。

    An answer to the current question. Its ID prevents the same question from being answered
    twice.
    """
    question_id: Text
    answer: Text


class Change(Input):
    """面向一个已审阅版本的修改指令，可引用同版试跑中的实际观察。

    A change to a reviewed revision, optionally linked to an observation from a run of that
    revision.
    """
    base_revision: Revision
    instruction: Text
    source_run_id: Text | None = None
    resources: Resources | None = None


class Incoming(Input):
    """模拟客户的首条消息与新联系人身份共同决定能否触发流程。

    The first customer message and new-contact flag used to evaluate the trigger.
    """
    message: Text
    is_new_contact: StrictBool


class Start(Input):
    """指定当前要测试的草稿版本与初始触发事件。

    The draft revision to test and the incoming event that starts the simulation.
    """
    revision: Revision
    event: Incoming


class Reply(Input):
    """在试跑会话中标明发言人，已有客户端默认以客户身份回复。

    Identify the speaker in a simulation. Existing clients send customer replies by default.
    """
    message: Text
    speaker: Literal["customer", "sales"] = "customer"


class BuildView(BaseModel):
    """主管可见的检查点，不暴露模型 SDK 消息或进程内部对象。

    The checkpoint shown to the operator, with SDK messages and in-process objects kept private.
    """
    flow_id: str
    prompt: str
    resources: dict[str, str] = Field(default_factory=dict)
    source: str
    status: Literal["needs_input", "blocked", "ready"]
    input_version: int
    checked_input_version: int | None
    revision: int | None
    flow: dict | None
    issues: list[dict]
    question: dict | None
    answers: list[dict]
    changes: list[dict]
    events: list[dict]
    explanation: str | None
    recovery: dict | None
    last_tool_result: Any = None
