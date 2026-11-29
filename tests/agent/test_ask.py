"""Single questions to a model under a spending limit."""

import anthropic
import pytest
from anthropic.types import Message, MessageTokensCount

from autoplay.core.agent.ask import Asker, AskError, OverBudget, UnreadableReply
from autoplay.core.capture.sampling import Picture

OPUS = "claude-opus-5-5"


def message(text: str, stop: str = "end_turn", out: int = 1000) -> Message:
    return Message.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": OPUS,
            "content": [
                {"type": "thinking", "thinking": "hm", "signature": "s"},
                {"type": "text", "text": text},
            ],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 10_000, "output_tokens": out},
        }
    )


class FakeClient:
    """Counts every prompt at `counted` tokens and answers with `reply`."""

    def __init__(self, reply=None, counted=10_000, error=None):
        self.reply, self.counted, self.error = reply, counted, error
        self.sent, self.options = [], []
        self.messages = self

    def with_options(self, **options):
        self.options.append(options)
        return self

    def count_tokens(self, **request):
        return MessageTokensCount(input_tokens=self.counted)

    def stream(self, **request):
        if self.error is not None:
            raise self.error
        self.sent.append(request)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.reply


def test_the_answer_is_the_json_object_and_the_cost_is_kept():
    client = FakeClient(message('Here it is:\n{"steps": [1, 2]}\n'))
    asker = Asker(1.0, client=client)
    picture = Picture(seconds=4.0, jpeg=b"\xff\xd8jpeg")
    assert asker.ask(OPUS, "system text", ["look", picture]) == {"steps": [1, 2]}
    # 10 000 input tokens at US$4 and 1 000 output tokens at US$20 per million.
    assert asker.spent_usd == pytest.approx(0.06)
    assert asker.calls == 1
    (request,) = client.sent
    assert request["model"] == OPUS
    assert request["system"] == "system text"
    assert request["max_tokens"] == 16000
    assert request["thinking"] == {"type": "adaptive"}
    text, image = request["messages"][0]["content"]
    assert text == {"type": "text", "text": "look"}
    assert image["source"]["media_type"] == "image/jpeg"
    assert client.options == [{"max_retries": 0}]


def test_a_question_whose_worst_case_does_not_fit_is_not_sent():
    # Worst case: 10 000 x 1.05 x US$4 + 16 000 x US$20 per million = US$0.362.
    client = FakeClient(message("{}"))
    asker = Asker(0.40, client=client)
    asker.ask(OPUS, "s", ["q"])
    with pytest.raises(OverBudget, match=r"past the limit of US\$0.40"):
        asker.ask(OPUS, "s", ["q"])
    assert len(client.sent) == 1
    assert asker.spent_usd == pytest.approx(0.06)


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        (message('{"a": 1', stop="max_tokens"), "cut off at 16000"),
        (message("I cannot tell."), "not a JSON object"),
        (message("[1, 2]"), "not a JSON object"),
    ],
)
def test_an_answer_that_cannot_be_read_is_still_paid_for(reply, words):
    asker = Asker(1.0, client=FakeClient(reply))
    with pytest.raises(UnreadableReply, match=words):
        asker.ask(OPUS, "s", ["q"])
    assert asker.spent_usd == pytest.approx(0.06)


def test_a_refusal_and_an_api_error_are_ask_errors():
    asker = Asker(1.0, client=FakeClient(message("", stop="refusal")))
    with pytest.raises(AskError, match="declined"):
        asker.ask(OPUS, "s", ["q"])
    error = anthropic.APIConnectionError(request=None)
    asker = Asker(1.0, client=FakeClient(error=error))
    with pytest.raises(AskError, match="APIConnectionError"):
        asker.ask(OPUS, "s", ["q"])
    assert asker.spent_usd == 0


def test_a_model_without_a_price_is_refused_before_anything_is_sent():
    client = FakeClient(message("{}"))
    with pytest.raises(ValueError, match="no price is known"):
        Asker(1.0, client=client).ask("claude-unknown", "s", ["q"])
    assert client.sent == []
