from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal, Protocol

from .errors import ConfigurationError, ModelError

ToolChoice = Literal["auto", "required", "none"]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ModelReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class ChatModel(Protocol):
    def complete(
        self, messages: list[dict], tools: list[dict], tool_choice: ToolChoice, timeout_s: float
    ) -> ModelReply:
        """Messages use the OpenAI chat format."""
        ...


@contextmanager
def openai_errors(model: str):
    """Turn OpenAI client failures into readable ModelErrors."""
    import openai

    try:
        yield
    except openai.AuthenticationError as exc:
        raise ModelError("OpenAI rejected the API key.") from exc
    except openai.RateLimitError as exc:
        raise ModelError("The OpenAI rate limit or quota was reached. Try again later.") from exc
    except openai.APITimeoutError as exc:
        raise ModelError("OpenAI took too long to respond. Try again.") from exc
    except openai.BadRequestError as exc:
        raise ModelError(f"OpenAI rejected the request for model '{model}'.") from exc
    except openai.OpenAIError as exc:
        raise ModelError("The OpenAI request failed. Try again shortly.") from exc


class OpenAIChatModel:
    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise ConfigurationError("OPENAI_API_KEY is not set.")
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, max_retries=1)
        self._model = model

    def complete(
        self, messages: list[dict], tools: list[dict], tool_choice: ToolChoice, timeout_s: float
    ) -> ModelReply:
        options: dict = {"temperature": 0} if self._model.startswith("gpt-4") else {"reasoning_effort": "none"}
        if tools:
            options["tools"] = [{"type": "function", "function": spec} for spec in tools]
            options["tool_choice"] = tool_choice
        with openai_errors(self._model):
            response = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                timeout=timeout_s,
                **options,
            )

        message = response.choices[0].message
        usage = response.usage
        return ModelReply(
            text=(message.content or "").strip(),
            tool_calls=[
                ToolCall(call.id, call.function.name, call.function.arguments)
                for call in message.tool_calls or []
            ],
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )
