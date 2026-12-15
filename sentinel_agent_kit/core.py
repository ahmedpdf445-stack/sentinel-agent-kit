"""Core machinery: a run, an audit trace, a token budget and a refusal."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


class Refusal(Exception):
    """A run stops here, and the reason is part of the result.

    A refusal is not an error to retry. It is the pipeline saying it cannot stand
    behind an answer with what it has, which is a different thing from failing.
    """

    def __init__(self, code: str, detail: str, agent: str = "") -> None:
        super().__init__("%s: %s" % (code, detail))
        self.code = code
        self.detail = detail
        self.agent = agent


class BudgetExceeded(Exception):
    """Raised when a run spends more model tokens than it was allowed."""

    def __init__(self, limit: int, spent: int) -> None:
        super().__init__("spent %d of %d tokens" % (spent, limit))
        self.limit = limit
        self.spent = spent


@dataclass
class Step:
    """One recorded action by one agent."""

    agent: str
    action: str
    detail: str
    tokens: int = 0
    verdict: str = "ok"


@dataclass
class Trace:
    """An ordered record of which agent did what, printed with every run."""

    steps: List[Step] = field(default_factory=list)

    def record(self, agent: str, action: str, detail: str, tokens: int = 0, verdict: str = "ok") -> Step:
        step = Step(agent=agent, action=action, detail=detail, tokens=tokens, verdict=verdict)
        self.steps.append(step)
        return step

    def agents_in_order(self) -> List[str]:
        order: List[str] = []
        for step in self.steps:
            if not order or order[-1] != step.agent:
                order.append(step.agent)
        return order

    def tokens(self) -> int:
        return sum(step.tokens for step in self.steps)

    def render(self) -> str:
        if not self.steps:
            return "  (no steps)"
        width = max(len(step.agent) for step in self.steps)
        lines = []
        for index, step in enumerate(self.steps, 1):
            mark = "" if step.verdict == "ok" else "  [%s]" % step.verdict
            lines.append("  %2d. %-*s  %-13s %s%s" % (index, width, step.agent, step.action, step.detail, mark))
        return "\n".join(lines)


@dataclass
class Budget:
    """A hard ceiling on the tokens one run may spend."""

    limit: int
    spent: int = 0

    def charge(self, tokens: int) -> None:
        self.spent += tokens
        if self.spent > self.limit:
            raise BudgetExceeded(self.limit, self.spent)


class ScriptedModel:
    """A deterministic stand-in for a model call.

    Replies are keyed by step name. A step with one fixed answer gives a dict
    and gets the same answer every time it is called. A step whose answer
    changes, such as an intake that is sent back once by the critic, gives a
    list of dicts consumed in order. Asking a step for more answers than it was
    given raises a schema refusal rather than inventing one.

    There is no key, no network and no spend, so both demos run on a call. What
    changes when a real model sits behind this is in the Limits section of the
    README.
    """

    def __init__(self, replies: Dict[str, Any], cost_per_call: int = 120) -> None:
        self._replies: Dict[str, List[Any]] = {}
        self._reusable: Dict[str, bool] = {}
        for key, value in replies.items():
            self._replies[key] = list(value) if isinstance(value, list) else [value]
            self._reusable[key] = not isinstance(value, list)
        self._taken: Dict[str, int] = {}
        self.cost_per_call = cost_per_call
        self.calls = 0

    def reply(self, step: str, agent: str = "") -> Any:
        if step not in self._replies:
            raise Refusal("model_schema", "no reply scripted for step %r" % step, agent)
        queue = self._replies[step]
        index = self._taken.get(step, 0)
        self._taken[step] = index + 1
        if self._reusable[step]:
            index = 0
        elif index >= len(queue):
            raise Refusal("model_schema", "step %r ran more times than it was scripted for" % step, agent)
        self.calls += 1
        return copy.deepcopy(queue[index])


@dataclass
class Run:
    """What one pipeline run produced: a value, or the refusal that stopped it."""

    trace: Trace
    status: str
    value: Optional[Any] = None
    refusal: Optional[str] = None
    tokens: int = 0

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def refusal_code(self) -> Optional[str]:
        return self.refusal.split(":", 1)[0] if self.refusal else None

    def render(self) -> str:
        head = "status: %s" % self.status
        if self.refusal:
            head += "  (%s)" % self.refusal
        body = [head]
        if self.value is not None:
            body.append("result:")
            if isinstance(self.value, dict):
                width = max(len(str(key)) for key in self.value)
                for key, val in self.value.items():
                    body.append("  %-*s  %s" % (width, key, val))
            else:
                body.append("  %s" % (self.value,))
        body.append("trace:")
        body.append(self.trace.render())
        body.append("tokens: %d" % self.tokens)
        return "\n".join(body)
