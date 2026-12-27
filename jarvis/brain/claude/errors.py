"""Which problem is behind an error of Claude's library."""

from __future__ import annotations

# The one message whose wording counts: nothing else tells this 400 from a request that Claude can't take.
NO_CREDIT = "credit balance is too low"

ERROR_EVENTS = {
    "overloaded_error": "overloaded",
    "rate_limit_error": "rate_limit",
    "timeout_error": "timeout",
    "api_error": "server",
}


def code_of(error: BaseException, opened: bool) -> str:
    """One of the codes in problems.py. opened: Claude had begun to answer."""
    import anthropic
    import httpx2

    if isinstance(error, anthropic.APIStatusError) and error.status_code < 400:
        # Claude reported it inside a stream that had started well.
        return ERROR_EVENTS.get(error.type or "", "cut_off")
    never_connected = isinstance(error.__cause__, httpx2.ConnectTimeout)
    if isinstance(error, (anthropic.EnforcedSpendLimitReachedError, anthropic.ContractSpendLimitReachedError)):
        return "spend_limit"
    if isinstance(error, anthropic.OrganizationOnHoldError):
        return "on_hold"
    if isinstance(error, anthropic.APITimeoutError):
        return "offline" if never_connected and not opened else "timeout"
    if isinstance(error, anthropic.APIConnectionError):
        return "cut_off" if opened else "offline"
    if isinstance(error, (anthropic.GatewayTimeoutError, TimeoutError)):
        return "timeout"
    if isinstance(error, anthropic.BadRequestError):
        return "no_credit" if NO_CREDIT in str(error) else "bad_request"
    for kind, code in (
        (anthropic.AuthenticationError, "bad_key"),
        (anthropic.PaymentRequiredError, "no_credit"),
        (anthropic.PermissionDeniedError, "forbidden"),
        (anthropic.NotFoundError, "no_model"),
        (anthropic.ContentTooLargeError, "too_big"),
        (anthropic.RateLimitError, "rate_limit"),
        (anthropic.OverloadedError, "overloaded"),
        (anthropic.APIStatusError, "server"),
        (EOFError, "cut_off"),
        ((ValueError, AssertionError), "bad_reply"),
    ):
        if isinstance(error, kind):
            return code
    return "internal"
