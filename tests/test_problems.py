"""What the owner reads when Claude can't answer: section 10.1, check B13."""
from __future__ import annotations

import re
from typing import Any

import anthropic
import httpx2
import pytest

from helpers import table_rows
from jarvis.brain.claude.errors import code_of
from jarvis.brain.mind import CallFailed
from jarvis.brain.problems import Problem, problem, problem_from

BILLING = "https://platform.claude.com/spending/billing"
CONSOLE = "https://platform.claude.com/"
STARTS_AFRESH = {"too_big", "first_bad_request", "bad_request", "refused_again", "context_full"}
REQUEST = httpx2.Request("POST", "http://127.0.0.1/v1/messages")


def spec_problems() -> dict[str, Problem]:
    """Code, text and button of every row of the table."""
    found = {}
    for code, _, text, button in table_rows("### 10.1 Problems with Claude"):
        code = code.strip("`")
        text = re.match(r'"(.*?)"(?: The key panel opens\.)?$', text)[1]
        button, opens_panel, _ = re.fullmatch(r'"?([^"]*)"?( opens the panel of (.*))?', button).groups()
        link = {"Open the billing page": BILLING, "Open the Console": CONSOLE}.get(button, "")
        assert bool(button) == bool(link or opens_panel)
        found[code] = Problem(code, text.replace("{model}", "Opus 5.6"), link, button, code in STARTS_AFRESH, "model_panel" if opens_panel else "")
    assert len(found) == 23
    return found


SPEC_PROBLEMS = spec_problems()


def status_error(kind: type[anthropic.APIStatusError], status: int, error_type: str = "", code: str = "") -> anthropic.APIStatusError:
    error: dict[str, Any] = {"type": error_type or "x_error", "message": "credit balance is too low, invalid api key, prompt is too long"}
    if code:
        error["details"] = {"error_code": code}
    return kind("some words that must not matter", response=httpx2.Response(status, request=REQUEST), body={"type": "error", "error": error})


def failed(error: BaseException, opened: bool) -> CallFailed:
    return CallFailed(error, opened, code_of(error, opened))


def timed_out(cause: BaseException | None) -> anthropic.APITimeoutError:
    error = anthropic.APITimeoutError(request=REQUEST)
    error.__cause__ = cause
    return error


ALWAYS = [
    (status_error(anthropic.EnforcedSpendLimitReachedError, 429, "rate_limit_error", "enforced_spend_limit_reached"), "spend_limit"),
    (status_error(anthropic.ContractSpendLimitReachedError, 429, "rate_limit_error", "contract_spend_limit_reached"), "spend_limit"),
    (status_error(anthropic.OrganizationOnHoldError, 400, "invalid_request_error", "organization_on_hold"), "on_hold"),
    (timed_out(None), "timeout"),
    (timed_out(httpx2.ReadTimeout("x")), "timeout"),
    (timed_out(httpx2.WriteTimeout("x")), "timeout"),
    (timed_out(httpx2.PoolTimeout("x")), "timeout"),
    (status_error(anthropic.GatewayTimeoutError, 504, "timeout_error"), "timeout"),
    (TimeoutError("15 minutes"), "timeout"),
    (status_error(anthropic.AuthenticationError, 401, "authentication_error"), "bad_key"),
    (status_error(anthropic.PaymentRequiredError, 402, "billing_error"), "no_credit"),
    (status_error(anthropic.PermissionDeniedError, 403, "permission_error"), "forbidden"),
    (status_error(anthropic.NotFoundError, 404, "not_found_error"), "no_model"),
    (status_error(anthropic.ContentTooLargeError, 413, "request_too_large"), "too_big"),
    (status_error(anthropic.RateLimitError, 429, "rate_limit_error"), "rate_limit"),
    (status_error(anthropic.OverloadedError, 529, "overloaded_error"), "overloaded"),
    (status_error(anthropic.InternalServerError, 500, "api_error"), "server"),
    (status_error(anthropic.InternalServerError, 502, "api_error"), "server"),
    (status_error(anthropic.RequestTimeoutError, 408), "server"),
    (status_error(anthropic.ConflictError, 409, "conflict_error"), "server"),
    (status_error(anthropic.UnprocessableEntityError, 422), "server"),
    (status_error(anthropic.APIStatusError, 418), "server"),
    (status_error(anthropic.APIStatusError, 200, "overloaded_error"), "overloaded"),
    (status_error(anthropic.APIStatusError, 200, "rate_limit_error"), "rate_limit"),
    (status_error(anthropic.APIStatusError, 200, "timeout_error"), "timeout"),
    (status_error(anthropic.APIStatusError, 200, "api_error"), "server"),
    (status_error(anthropic.APIStatusError, 200, "invalid_request_error"), "cut_off"),
    (status_error(anthropic.APIStatusError, 200, "something_new"), "cut_off"),
    (EOFError(), "cut_off"),
    (ValueError("Unable to parse tool parameter JSON from model."), "bad_reply"),
    (AssertionError(), "bad_reply"),
]


@pytest.mark.parametrize("opened", [False, True])
@pytest.mark.parametrize("first_call", [False, True])
@pytest.mark.parametrize("error, code", ALWAYS, ids=lambda value: value if isinstance(value, str) else type(value).__name__)
def test_b13_whatever_the_moment(error: BaseException, code: str, first_call: bool, opened: bool) -> None:
    assert problem_from(failed(error, opened), first_call, "claude-opus-5-6") == SPEC_PROBLEMS[code]


@pytest.mark.parametrize("first_call", [False, True])
def test_b13_a_bad_request_for_want_of_credit(first_call: bool) -> None:
    """The conversation goes on once there is credit again. The SDK puts the whole answer into the text of the error."""
    answer = {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API."}}
    error = anthropic.BadRequestError(f"Error code: 400 - {answer}", response=httpx2.Response(400, request=REQUEST), body=answer)
    assert problem_from(failed(error, False), first_call, "claude-opus-5-6") == SPEC_PROBLEMS["no_credit"]


def test_b13_a_bad_request_first_and_later() -> None:
    error = status_error(anthropic.BadRequestError, 400, "invalid_request_error")
    assert problem_from(failed(error, False), True, "claude-opus-5-6") == SPEC_PROBLEMS["first_bad_request"]
    assert problem_from(failed(error, False), False, "claude-opus-5-6") == SPEC_PROBLEMS["bad_request"]


def test_b13_a_lost_connection_before_and_after_the_stream_opened() -> None:
    error = anthropic.APIConnectionError(message="x", request=REQUEST)
    assert problem_from(failed(error, False), False, "claude-opus-5-6") == SPEC_PROBLEMS["offline"]
    assert problem_from(failed(error, True), False, "claude-opus-5-6") == SPEC_PROBLEMS["cut_off"]


def test_b13_a_time_limit_while_connecting() -> None:
    error = timed_out(httpx2.ConnectTimeout("x"))
    assert problem_from(failed(error, False), False, "claude-opus-5-6") == SPEC_PROBLEMS["offline"]


def test_b13_anything_else_is_a_fault_of_jarvis() -> None:
    assert problem_from(failed(KeyError("x"), True), False, "claude-opus-5-6") == SPEC_PROBLEMS["internal"]


@pytest.mark.parametrize("code", SPEC_PROBLEMS)
def test_b13_every_text(code: str) -> None:
    assert problem(code, "claude-opus-5-6") == SPEC_PROBLEMS[code]


def test_b13_the_model_is_named() -> None:
    error = status_error(anthropic.NotFoundError, 404, "not_found_error")
    text = problem_from(failed(error, False), True, "claude-opus-9").text
    assert text == "Claude no longer offers Opus 9. Choose another model."


def test_b13_no_text_shows_anything_technical() -> None:
    for shown in SPEC_PROBLEMS.values():
        assert not re.search(r"Error|Traceback|\b[45]\d\d\b|exception|HTTP", shown.text)
