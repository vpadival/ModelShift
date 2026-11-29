from collections import Counter
from decimal import Decimal
from math import ceil
from statistics import mean

from pydantic import BaseModel

from app.experiment_models import BenchmarkAttempt


class Metrics(BaseModel):
    attempted: int
    successful: int
    errors: int
    task_success_rate: float | None
    intent_accuracy: float | None
    action_accuracy: float | None
    escalation_accuracy: float | None
    format_compliance: float | None
    average_latency_ms: float | None
    p95_latency_ms: float | None
    error_rate: float | None
    input_tokens: int | None
    output_tokens: int | None
    input_usage_reported: int
    output_usage_reported: int
    provider_requests: int
    priced_requests: int
    estimated_total_cost_usd: Decimal | None
    cost_per_success_usd: Decimal | None
    attempts_by_category: dict[str, int]
    distinct_tasks_by_category: dict[str, int]


def summarize(attempts: list[BenchmarkAttempt]) -> Metrics:
    finished = [row for row in attempts if row.status != "running"]
    count = len(finished)
    successful = sum(row.score.success for row in finished)
    errors = sum(row.status == "failed" for row in finished)
    latencies = sorted(row.latency_ms for row in finished if row.latency_ms is not None)
    calls = sum(row.provider_called for row in finished)
    input_counts = [
        row.usage.input_tokens
        for row in finished
        if row.usage and row.usage.input_tokens is not None
    ]
    output_counts = [
        row.usage.output_tokens
        for row in finished
        if row.usage and row.usage.output_tokens is not None
    ]
    costs = [
        row.estimated_cost_usd for row in finished if row.estimated_cost_usd is not None
    ]
    total = sum(costs, Decimal(0)) if calls and len(costs) == calls else None

    def rate(numerator: int) -> float | None:
        return numerator / count if count else None

    return Metrics(
        attempted=count,
        successful=successful,
        errors=errors,
        task_success_rate=rate(successful),
        intent_accuracy=rate(sum(row.score.intent_correct for row in finished)),
        action_accuracy=rate(sum(row.score.action_correct for row in finished)),
        escalation_accuracy=rate(sum(row.score.escalation_correct for row in finished)),
        format_compliance=rate(sum(row.score.format_compliant for row in finished)),
        average_latency_ms=round(mean(latencies), 3) if latencies else None,
        p95_latency_ms=latencies[ceil(0.95 * len(latencies)) - 1]
        if latencies
        else None,
        error_rate=rate(errors),
        input_tokens=sum(input_counts) if input_counts else None,
        output_tokens=sum(output_counts) if output_counts else None,
        input_usage_reported=len(input_counts),
        output_usage_reported=len(output_counts),
        provider_requests=calls,
        priced_requests=len(costs),
        estimated_total_cost_usd=total,
        cost_per_success_usd=total / successful
        if total is not None and successful
        else None,
        attempts_by_category=dict(Counter(row.category for row in finished)),
        distinct_tasks_by_category=dict(
            Counter(
                category
                for category, _ in {(row.category, row.task_id) for row in finished}
            )
        ),
    )
