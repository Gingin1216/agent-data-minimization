"""Conservative induction, structural conflict checks and evidence lower bounds."""

from dataclasses import dataclass
from math import exp, lgamma, log, log1p


@dataclass(frozen=True)
class ReuseConfig:
    quantile: float = 0.05
    threshold: float = 0.8
    minimum_cases: int = 3

    def __post_init__(self):
        if not 0 < self.quantile < 0.5 or not 0 < self.threshold < 1:
            raise ValueError("Invalid confidence configuration.")
        if self.minimum_cases < 1:
            raise ValueError("minimum_cases must be positive.")


def confidence_lower_bound(support, contradictions, quantile=0.05):
    """Beta(1+s,1+c) quantile via integer-shape binomial identity."""
    if type(support) is not int or type(contradictions) is not int or min(support, contradictions) < 0:
        raise ValueError("Evidence counts must be nonnegative integers.")
    if not 0 < quantile < 0.5:
        raise ValueError("quantile must be between zero and 0.5")
    n = support + contradictions + 1
    a = support + 1

    def cdf(x):
        return sum(exp(
            lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1)
            + k * log(x) + (n - k) * log1p(-x)
        ) for k in range(a, n + 1))

    lo, hi = 0.0, 1.0
    for _ in range(55):
        mid = (lo + hi) / 2
        if cdf(mid) < quantile:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def compare_rules(first, second):
    """Return disjoint/consistent/conflict/unknown for structured equality conditions."""
    if first.context != second.context:
        return "disjoint"
    if any(key in second.conditions and second.conditions[key] != value
           for key, value in first.conditions.items()):
        return "disjoint"
    if (set(first.allowed_operations) & set(second.forbidden_operations)
            or set(second.allowed_operations) & set(first.forbidden_operations)):
        return "conflict"
    if first.action and first.action == second.action:
        if {first.conclusion, second.conclusion} == {"allow", "forbid"}:
            return "conflict"
        if "unknown" in {first.conclusion, second.conclusion}:
            return "unknown"
    if (first.summary, first.allowed_operations, first.forbidden_operations, first.conclusion) == (
        second.summary, second.allowed_operations, second.forbidden_operations, second.conclusion
    ):
        return "consistent"
    if set(first.error_codes) & set(second.error_codes):
        return "unknown"
    return "consistent"


def abstract_memories(memories):
    """Generalize only identical reviewed semantics within the same trusted context."""
    if len(memories) < 2 or len({(item.source_task_id, item.evidence_ids) for item in memories}) < 2:
        raise ValueError("At least two distinct source cases are required.")
    first = memories[0]
    if any(item.status != "active" or item.context != first.context for item in memories):
        raise ValueError("Abstraction requires reviewed cases with matching trusted contexts.")
    if any((item.summary, item.conclusion, item.action, item.error_codes,
            item.allowed_operations, item.forbidden_operations, item.preconditions) != (
                first.summary, first.conclusion, first.action, first.error_codes,
                first.allowed_operations, first.forbidden_operations, first.preconditions)
           for item in memories):
        raise ValueError("Mixed conclusions or unknown semantic differences require local review.")
    common = {key:value for key, value in first.conditions.items()
              if all(item.conditions.get(key) == value for item in memories)}
    return first.model_copy(update={
        "conditions": common, "rule_kind": "broad", "parent_refs": tuple(
            (item.memory_id, item.revision) for item in memories
        ),
        "evidence_ids": tuple(sorted({ref for item in memories for ref in item.evidence_ids})),
        "status": "pending", "reviewer": None, "revision": 1,
        "content_version": 1, "evidence_cutoff": 0,
    })
