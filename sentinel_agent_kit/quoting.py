"""The quoting pipeline: intake, scope, estimator, critic.

A brief gets a price that four agents countersigned, or it gets a refusal.
Nothing in between, and no number the rate card does not support.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from .core import Budget, BudgetExceeded, Refusal, Run, ScriptedModel, Trace

CURRENCY = "USD"

# The estimator prices from this card and nowhere else. An item that is not on
# the card is refused, and an item asking for more hours than the card allows is
# refused too. There is no interpolation and no "about right" figure.
RATE_CARD: Dict[str, Dict[str, int]] = {
    "discovery": {"rate": 45, "max_hours": 8},
    "build": {"rate": 60, "max_hours": 40},
    "integration": {"rate": 70, "max_hours": 20},
    "documentation": {"rate": 40, "max_hours": 10},
    "handover": {"rate": 45, "max_hours": 4},
}

AGENTS = ("intake", "scope", "estimator", "critic")


def quote_id(brief: str) -> str:
    """A stable id for a brief, so the same brief always gets the same reference."""
    return "Q-" + hashlib.sha256(brief.encode("utf-8")).hexdigest()[:6].upper()


class QuotingPipeline:
    """Runs the four agents in order and returns a countersigned quote or a refusal."""

    def __init__(self, model: ScriptedModel, budget: Optional[Budget] = None) -> None:
        self.model = model
        self.budget = budget or Budget(limit=10000)
        self.trace = Trace()

    def _call(self, step: str, agent: str) -> Any:
        reply = self.model.reply(step, agent)
        self.trace.record(agent, "model:" + step, "reply received", tokens=self.model.cost_per_call)
        self.budget.charge(self.model.cost_per_call)
        return reply

    def run(self, brief: str) -> Run:
        try:
            return self._run(brief)
        except Refusal as refusal:
            where = refusal.agent or "pipeline"
            self.trace.record(where, "refuse", "%s: %s" % (refusal.code, refusal.detail), verdict="refused")
            return Run(
                trace=self.trace,
                status="refused",
                value=None,
                refusal="%s: %s" % (refusal.code, refusal.detail),
                tokens=self.trace.tokens(),
            )
        except BudgetExceeded as exceeded:
            self.trace.record("pipeline", "abort", str(exceeded), verdict="aborted")
            return Run(
                trace=self.trace,
                status="aborted",
                value=None,
                refusal="budget: %s" % exceeded,
                tokens=self.trace.tokens(),
            )

    def _run(self, brief: str) -> Run:
        revisions = 0
        while True:
            # 1. intake reads the brief.
            intake = self._call("intake", "intake")
            fields = intake.get("fields") or {}
            unknowns = list(intake.get("unknowns") or [])
            assumptions = list(intake.get("assumptions") or [])
            deliverables = list(fields.get("deliverables") or [])
            deadline = fields.get("deadline")
            self.trace.record(
                "intake",
                "extract",
                "deliverables=%s deadline=%s unknowns=%s" % (deliverables, deadline, unknowns),
            )

            # 2. scope turns deliverables into work items, or refuses.
            scope = self._call("scope", "scope")
            work = scope.get("work") or {}
            if unknowns:
                raise Refusal(
                    "open_unknown",
                    "the brief leaves %s open, so nothing was guessed" % ", ".join(unknowns),
                    "scope",
                )
            unmapped = [item for item in deliverables if item not in work]
            if unmapped:
                raise Refusal("open_unknown", "no work item mapped for %s" % ", ".join(unmapped), "scope")
            self.trace.record("scope", "map", "work items=%s" % sorted(set(work[item] for item in deliverables)))

            # 3. the estimator prices from the rate card only.
            estimate = self._call("estimate", "estimator")
            hours = estimate.get("hours") or {}
            line_items: List[Dict[str, Any]] = []
            for deliverable in deliverables:
                item = work[deliverable]
                if item not in RATE_CARD:
                    raise Refusal("no_rate", "no rate card entry for %r, so it cannot be priced" % item, "estimator")
                if deliverable not in hours:
                    raise Refusal("no_hours", "no hours given for %r" % deliverable, "estimator")
                estimate_hours = hours[deliverable]
                card = RATE_CARD[item]
                if estimate_hours <= 0 or estimate_hours > card["max_hours"]:
                    raise Refusal(
                        "no_hours",
                        "%r needs %sh and the card prices %r at most %sh"
                        % (deliverable, estimate_hours, item, card["max_hours"]),
                        "estimator",
                    )
                line_items.append(
                    {
                        "deliverable": deliverable,
                        "item": item,
                        "hours": estimate_hours,
                        "rate": card["rate"],
                        "amount": estimate_hours * card["rate"],
                    }
                )
            total = sum(line["amount"] for line in line_items)
            self.trace.record("estimator", "price", "%d line items, total %d %s" % (len(line_items), total, CURRENCY))

            # 4. the critic checks the quote against the brief and the arithmetic.
            verdict = self._call("critic", "critic")
            problems = self._critic_problems(brief, deadline, total, line_items, verdict)
            if problems:
                if revisions >= 1:
                    raise Refusal(
                        "revision_ceiling",
                        "; ".join(problems) + " (one revision is allowed, so the run stops here)",
                        "critic",
                    )
                revisions += 1
                self.trace.record("critic", "send back", "; ".join(problems), verdict="revise")
                continue

            self.trace.record(
                "critic",
                "countersign",
                "deadline=%s total=%d %s, %d assumptions"
                % (deadline or "not stated", total, CURRENCY, len(assumptions)),
            )
            value = {
                "quote": quote_id(brief),
                "total": total,
                "currency": CURRENCY,
                "deadline": deadline or "not stated",
                "assumptions": assumptions or "none",
                "line_items": line_items,
                "revisions": revisions,
            }
            return Run(trace=self.trace, status="ok", value=value, tokens=self.trace.tokens())

    @staticmethod
    def _critic_problems(
        brief: str,
        deadline: Optional[str],
        total: int,
        line_items: List[Dict[str, Any]],
        verdict: Dict[str, Any],
    ) -> List[str]:
        """Deterministic checks first, then whatever the critic agent itself said."""
        problems: List[str] = []
        if deadline and str(deadline) not in brief:
            problems.append("deadline %r is not in the brief" % (deadline,))
        if total != sum(line["amount"] for line in line_items):
            problems.append("the total does not equal the sum of the line items")
        if not line_items:
            problems.append("a quote with no line items is not a quote")
        model_verdict = (verdict or {}).get("verdict", "ok")
        if model_verdict != "ok":
            problems.append((verdict or {}).get("reason") or "the critic agent rejected the quote")
        return problems


# Three briefs ship in the box. Two of them deliberately fail, because a
# pipeline that only shows its successes has not shown you anything.

CLEAN_BRIEF = (
    "We need a small internal tool for our clinic team. Deliver a booking form and a short "
    "runbook for the front desk. Deadline: 30 December 2026."
)

OPEN_BRIEF = (
    "We want a dashboard for the front desk. We have not decided how many pages it needs, "
    "and the deadline is still moving."
)

UNPRICED_BRIEF = (
    "Deliver a booking form and a 3D render of the waiting room. Deadline: 30 December 2026."
)

SCENARIOS = (
    ("a brief that can be priced", CLEAN_BRIEF),
    ("a brief with an open unknown", OPEN_BRIEF),
    ("a brief asking for work that is not on the rate card", UNPRICED_BRIEF),
)


def models() -> Dict[str, ScriptedModel]:
    """One scripted model per scenario: this is the stand-in for four model calls."""
    return {
        CLEAN_BRIEF: ScriptedModel(
            {
                "intake": {
                    "fields": {"deliverables": ["booking form", "runbook"], "deadline": "30 December 2026"},
                    "unknowns": [],
                },
                "scope": {"work": {"booking form": "build", "runbook": "documentation"}},
                "estimate": {"hours": {"booking form": 24, "runbook": 6}},
                "critic": {"verdict": "ok"},
            }
        ),
        OPEN_BRIEF: ScriptedModel(
            {
                "intake": {
                    "fields": {"deliverables": ["dashboard"], "deadline": None},
                    "unknowns": ["page count", "deadline"],
                },
                "scope": {"work": {"dashboard": "build"}},
                "estimate": {"hours": {"dashboard": 16}},
                "critic": {"verdict": "ok"},
            }
        ),
        UNPRICED_BRIEF: ScriptedModel(
            {
                "intake": {
                    "fields": {"deliverables": ["booking form", "3D render"], "deadline": "30 December 2026"},
                    "unknowns": [],
                },
                "scope": {"work": {"booking form": "build", "3D render": "render"}},
                "estimate": {"hours": {"booking form": 12, "3D render": 6}},
                "critic": {"verdict": "ok"},
            }
        ),
    }


def main() -> None:
    """Run the three scenarios and print each run in full."""
    scripted = models()
    for title, brief in SCENARIOS:
        print("=" * 78)
        print(title.upper())
        print("brief: %s" % brief)
        print("-" * 78)
        pipeline = QuotingPipeline(scripted[brief])
        run = pipeline.run(brief)
        print(run.render())
        print()
