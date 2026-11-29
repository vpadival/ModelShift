import json
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.experiment_models import BenchmarkTask, TaskScore

DATASETS = Path(__file__).resolve().parents[2] / "datasets"
EVALUATOR_VERSION = "support-json-v1"


class SupportDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    intent: str
    action: str
    escalation: bool


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


def evaluate(text: str, task: BenchmarkTask) -> TaskScore:
    try:
        decision = SupportDecision.model_validate(
            json.loads(text, object_pairs_hook=_unique_object)
        )
    except (ValueError, RecursionError):
        return TaskScore()
    intent = decision.intent == task.expected_intent
    action = decision.action == task.expected_action
    escalation = decision.escalation == task.expected_escalation
    return TaskScore(
        format_compliant=True,
        intent_correct=intent,
        action_correct=action,
        escalation_correct=escalation,
        success=intent and action and escalation,
    )


@dataclass(frozen=True)
class Dataset:
    tasks: list[BenchmarkTask]
    policy: str
    dataset_sha256: str
    policy_sha256: str

    def prompt(self, task: BenchmarkTask) -> str:
        return (
            "Classify the customer message using the following "
            "fictional support policy. "
            "Return exactly one JSON object with three keys: intent (string), "
            "action (string), escalation (boolean). Use the exact policy codes. "
            "Do not wrap the JSON in Markdown or add any text.\n\n"
            f"{self.policy}\n\nCustomer message:\n{task.prompt}"
        )


def load_dataset() -> Dataset:
    # Normalize line endings for consistent hashes on Windows and Linux.
    policy = (DATASETS / "support_policy.md").read_text(encoding="utf-8")
    contents = (DATASETS / "support_tasks.jsonl").read_text(encoding="utf-8")
    groups: dict[str, list[BenchmarkTask]] = defaultdict(list)
    seen: set[str] = set()
    prompts: set[str] = set()
    for line in contents.splitlines():
        task = BenchmarkTask.model_validate_json(line)
        if task.id in seen or task.prompt in prompts:
            raise ValueError("Dataset contains duplicate IDs or prompts.")
        label = f"| `{task.expected_intent}` | `{task.expected_action}` | "
        if f"{label}{str(task.expected_escalation).lower()} |" not in policy:
            raise ValueError("Dataset label is outside the support policy.")
        seen.add(task.id)
        prompts.add(task.prompt)
        groups[task.category].append(task)
    if len(groups) != 5 or any(len(tasks) != 20 for tasks in groups.values()):
        raise ValueError("Expected five categories of twenty tasks.")
    # Take one task from each category per round, including for small smoke runs.
    tasks = [task for batch in zip_longest(*groups.values()) for task in batch if task]
    return Dataset(
        tasks,
        policy,
        sha256(contents.encode()).hexdigest(),
        sha256(policy.encode()).hexdigest(),
    )
