"""将兼容 OpenAI Chat Completions 的模型响应转换为单次工具动作。

Convert an OpenAI-compatible Chat Completions response into one tool call.
"""

import os
from dataclasses import dataclass

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI


@dataclass(frozen=True)
class ToolCall:
    """规范化供应商返回的工具请求，以调用 ID 关联真实反馈。

    Represent a provider's tool call and match its result by call ID.
    """
    id: str
    name: str
    arguments: str

    def assistant_message(self) -> dict:
        """保留模型产生的调用 ID 和原始参数，将校验反馈送回对应的对话位置。

        Preserve the call ID and raw arguments so the next turn can pair
        validation feedback with the original assistant message.
        """
        return {
            "role": "assistant",
            "tool_calls": [{
                "type": "function",
                "id": self.id,
                "function": {"name": self.name, "arguments": self.arguments},
            }],
        }


class ModelFailure(Exception):
    """以面向构建任务的原因码报告供应商、配置或协议问题。

    Report provider, configuration and protocol failures with a build-specific reason code.
    """
    def __init__(self, code: str, message: str):
        """为构建任务提供明确的停止原因，避免把供应商响应或请求密钥写入事件。

        Store a reason the builder can report without exposing provider responses or credentials.
        """
        super().__init__(message)
        self.code = code


class ModelGateway:
    """从后端环境读取配置，每次向模型请求一个受限的工具动作。

    Read provider settings from the backend environment and request one allowed tool call per turn.
    """
    async def next_action(self, messages: list[dict], tools: list[dict]) -> ToolCall:
        """用后端环境配置发起一次真实模型调用，并验证响应恰好包含一个可关联的工具动作。

        Call the configured provider and require exactly one tool call with an ID for its result.
        """
        key = os.getenv("LLM_API_KEY", "").strip()
        if not key:
            raise ModelFailure("MODEL_NOT_CONFIGURED", "Set LLM_API_KEY on the backend.")
        try:
            async with AsyncOpenAI(
                api_key=key,
                base_url=os.getenv("LLM_API_URL") or None,
                timeout=30.0,
                max_retries=0,
            ) as client:
                response = await client.chat.completions.create(
                    model=os.getenv("LLM_MODEL") or "gpt-4o-mini",
                    messages=messages,
                    tools=tools,
                    tool_choice="required",
                    parallel_tool_calls=False,
                )
        except APITimeoutError:
            raise ModelFailure("MODEL_TIMEOUT", "The model timed out. Continue to retry.") from None
        except APIStatusError as error:
            raise ModelFailure(
                "MODEL_REQUEST_FAILED",
                f"Model provider returned HTTP {error.status_code}. Check the model and configuration.",
            ) from None
        except APIConnectionError:
            raise ModelFailure("MODEL_UNAVAILABLE", "Cannot reach the configured model service.") from None
        calls = response.choices[0].message.tool_calls if response.choices else None
        if not calls or len(calls) != 1 or calls[0].type != "function":
            raise ModelFailure("MODEL_PROTOCOL", "Expected exactly one function call from the model.")
        call = calls[0]
        if not call.id or not call.function.name or not isinstance(call.function.arguments, str):
            raise ModelFailure("MODEL_PROTOCOL", "Model returned an incomplete function call.")
        return ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
