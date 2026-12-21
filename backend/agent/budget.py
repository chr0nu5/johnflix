"""A single monthly ceiling for concurrent chat and SSE workers. All monetary fields are micro-USD."""

import json
from decimal import Decimal, ROUND_CEILING

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import MonthlyUsage


class BudgetExceeded(Exception):
    pass


def month():
    return timezone.now().strftime("%Y-%m")


def limit():
    return int(Decimal(settings.AGENT_MONTHLY_USD) * 1_000_000)


def cost(prompt, cached, completion):
    # USD per million tokens == micro-USD per token. Allow for cache writes.
    standard, read, out = (Decimal(value) for value in settings.AGENT_RATES.split(","))
    if min(standard, read, out) < 0 or read > standard:
        raise ValueError("Invalid AGENT_RATES")
    return int(
        ((prompt - cached) * standard + cached * read + completion * out).to_integral_value(ROUND_CEILING)
    )


def status():
    row = MonthlyUsage.objects.filter(month=month()).first() or MonthlyUsage()
    return dict(
        month=month(),
        model=settings.AGENT_MODEL,
        limit_usd=limit() / 1e6,
        estimated_usd=row.charged / 1e6,
        pending_usd=row.reserved / 1e6,
        requests=row.requests,
        tokens=row.input_tokens + row.output_tokens,
    )


def reserve(body):
    # Conservative bound for text-only requests including schemas and framing.
    size = len(json.dumps(body, ensure_ascii=False).encode()) + 2048
    upper = cost(size, 0, settings.AGENT_MAX_OUTPUT)
    with transaction.atomic():
        row, _ = MonthlyUsage.objects.select_for_update().get_or_create(month=month())
        if row.charged + row.reserved + upper > limit():
            raise BudgetExceeded
        MonthlyUsage.objects.filter(pk=row.pk).update(
            reserved=F("reserved") + upper, requests=F("requests") + 1
        )
    return row.pk, upper


def settle(hold, usage):
    key, upper = hold
    n = getattr(usage, "prompt_tokens", None)
    out = getattr(usage, "completion_tokens", None)
    read = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", None) or 0
    if all(type(x) is int and x >= 0 for x in (n, out, read)) and read <= n:
        amount = cost(n, read, out)
    else:
        # A lost SSE trailer must never reopen the cap.
        n, out, amount = 0, 0, upper
    MonthlyUsage.objects.filter(pk=key).update(
        reserved=F("reserved") - upper,
        charged=F("charged") + amount,
        input_tokens=F("input_tokens") + n,
        output_tokens=F("output_tokens") + out,
    )


def _measured_stream(stream, hold):
    usage = None
    try:
        for chunk in stream:
            usage = getattr(chunk, "usage", None) or usage
            yield chunk
    finally:
        settle(hold, usage)


def complete(client, *, model, messages, stream=False, **options):
    body = dict(model=model, messages=messages, **options)
    if model.startswith(("gpt-6", "gpt-5")):
        body.update(reasoning_effort="none", max_completion_tokens=settings.AGENT_MAX_OUTPUT, store=False)
    else:
        body.update(max_tokens=settings.AGENT_MAX_OUTPUT)
    if stream:
        body["stream"] = True
        if model.startswith("gpt-"):
            body["stream_options"] = {"include_usage": True}
    hold = reserve(body)
    try:
        result = client.chat.completions.create(**body)
    except Exception:
        settle(hold, None)
        raise
    if stream:
        return _measured_stream(result, hold)
    settle(hold, getattr(result, "usage", None))
    return result
