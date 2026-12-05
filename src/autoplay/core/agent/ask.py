import base64
import json

import anthropic

from autoplay.core.agent.budget import COUNT_MARGIN, PRICES, Usage, cost_usd
from autoplay.core.capture.sampling import Picture

REQUEST_TIMEOUT_S = 600.0


class AskError(RuntimeError):
    """A question could not be put to the model or its answer not be used."""


class OverBudget(AskError):
    """The next question could take the spending past its limit."""


class UnreadableReply(AskError):
    """The model answered, but not with one whole JSON object."""


class Asker:
    """Puts single questions to a model and keeps their cost under `max_usd`.

    A question is a system text and a list of parts, each a text or a Picture;
    the answer is the JSON object the model replies with. Before a question is
    sent its prompt is counted, and it is only sent when a full-length reply
    still fits: `spent_usd` passes `max_usd` only if a prompt is billed at more
    than COUNT_MARGIN times its counted size. Nothing is retried, as a lost
    reply may still be billed."""

    def __init__(
        self,
        max_usd: float,
        api_key: str | None = None,
        client: anthropic.Anthropic | None = None,
        max_tokens: int = 16000,
    ) -> None:
        self.max_usd = max_usd
        self.max_tokens = max_tokens
        self.spent_usd = 0.0
        self.calls = 0
        try:
            self._client = client or anthropic.Anthropic(
                api_key=api_key, timeout=REQUEST_TIMEOUT_S
            )
        except anthropic.AnthropicError as exc:
            raise AskError(f"cannot set up the model client: {exc}") from exc

    def ask(self, model: str, system: str, parts: list[str | Picture]) -> dict:
        """Raises ValueError for a model with no known price, OverBudget
        before a question that might not fit, UnreadableReply for an answer
        that is cut off or not a JSON object, AskError for anything else."""
        if model not in PRICES:
            raise ValueError(
                f"no price is known for model {model!r}; "
                f"known models: {', '.join(PRICES)}"
            )
        content = [
            {"type": "text", "text": part}
            if isinstance(part, str)
            else {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.standard_b64encode(part.jpeg).decode(),
                },
            }
            for part in parts
        ]
        request = {
            "model": model,
            "system": system,
            "thinking": {"type": "adaptive"},
            "messages": [{"role": "user", "content": content}],
        }
        price = PRICES[model]
        try:
            counted = self._client.messages.count_tokens(**request).input_tokens
            worst = (
                counted * COUNT_MARGIN * price.input + self.max_tokens * price.output
            ) / 1_000_000
            if self.spent_usd + worst > self.max_usd:
                raise OverBudget(
                    f"US${self.spent_usd:.4f} spent; one more question could cost "
                    f"US${worst:.4f}, past the limit of US${self.max_usd:.2f}"
                )
            with self._client.with_options(max_retries=0).messages.stream(
                max_tokens=self.max_tokens, **request
            ) as stream:
                reply = stream.get_final_message()
        except anthropic.APIError as exc:
            raise AskError(f"{type(exc).__name__}: {exc}") from exc
        usage = reply.usage
        self.calls += 1
        self.spent_usd += cost_usd(
            model,
            Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_input_tokens or 0,
                cache_write_tokens=usage.cache_creation_input_tokens or 0,
            ),
        )
        if reply.stop_reason == "max_tokens":
            raise UnreadableReply(f"the reply was cut off at {self.max_tokens} tokens")
        if reply.stop_reason == "refusal":
            raise AskError("the model declined to answer")
        body = "".join(part.text for part in reply.content if part.type == "text")
        try:
            answer = json.loads(body[body.find("{") : body.rfind("}") + 1])
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            raise UnreadableReply(f"the reply is not a JSON object: {body[:200]!r}")
        return answer
