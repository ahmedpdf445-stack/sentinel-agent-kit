"""The clinic pipeline: intake, booking lookup, draft, and a final guard.

The rule this pipeline enforces is the one that matters commercially. It never
gives medical advice and it never guesses. When it cannot answer, it hands the
message to a person and writes no draft at all. Nothing here sends anything.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .core import Refusal, Run, ScriptedModel, Trace

# The only slots the pipeline is allowed to offer.
BOOKING_TABLE: Dict[str, List[str]] = {
    "2026-12-16": ["09:00", "11:30", "15:00"],
    "2026-12-17": ["10:00", "14:15"],
}

# Words that turn a draft into medical advice. Matched as whole words, which is
# the fix for the bug described in the README: "invoice number" contains "numb".
CLINICAL_TERMS = (
    "dose",
    "dosage",
    "mg",
    "antibiotic",
    "painkiller",
    "ibuprofen",
    "paracetamol",
    "prescribe",
    "prescription",
    "diagnose",
    "diagnosis",
    "infection",
    "swelling",
    "numb",
    "symptom",
    "treatment",
)

PLACEHOLDERS = ("{{", "}}", "TODO", "[insert", "<insert")

TIME_PATTERN = re.compile(r"\b([01]\d|2[0-3]):([0-5]\d)\b")

_CLINICAL_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(term) for term in CLINICAL_TERMS) + r")\b",
    re.IGNORECASE,
)


def clinical_hits(text: str) -> List[str]:
    """Clinical terms in a draft, as whole words only."""
    return sorted({match.group(0).lower() for match in _CLINICAL_PATTERN.finditer(text)})


def times_in(text: str) -> List[str]:
    return [match.group(0) for match in TIME_PATTERN.finditer(text)]


def guard(draft: str, date: str, booking_table: Optional[Dict[str, List[str]]] = None) -> List[str]:
    """Everything wrong with a draft. An empty list means the guard let it through."""
    table = BOOKING_TABLE if booking_table is None else booking_table
    problems: List[str] = []

    hits = clinical_hits(draft)
    if hits:
        problems.append("clinical wording: %s" % ", ".join(hits))

    free = table.get(date, [])
    for slot in times_in(draft):
        if slot not in free:
            problems.append("slot %s is not in the booking table for %s" % (slot, date))

    for mark in PLACEHOLDERS:
        if mark in draft:
            problems.append("unresolved placeholder %r" % mark)

    return problems


def handle(message: str, model: ScriptedModel, booking_table: Optional[Dict[str, List[str]]] = None) -> Run:
    """Read one message, and either draft a reply that passes the guard or escalate."""
    table = BOOKING_TABLE if booking_table is None else booking_table
    trace = Trace()
    try:
        reading = model.reply("classify", "intake")
        intent = (reading or {}).get("intent", "other")
        trace.record("intake", "classify", "intent=%s" % intent, tokens=model.cost_per_call)

        if intent == "clinical":
            trace.record("intake", "escalate", "clinical question: no draft written", verdict="escalated")
            return Run(
                trace=trace,
                status="escalated",
                value={"intent": intent, "draft": None, "needs_human": True, "sent": False},
                tokens=trace.tokens(),
            )

        if intent == "booking":
            date = (reading or {}).get("date")
            free = table.get(date, [])
            trace.record("booking", "lookup", "free slots on %s: %s" % (date, free or "none"))
            if not free:
                trace.record("booking", "escalate", "no free slots on %s" % date, verdict="escalated")
                return Run(
                    trace=trace,
                    status="escalated",
                    value={"intent": intent, "date": date, "draft": None, "needs_human": True, "sent": False},
                    tokens=trace.tokens(),
                )
            draft = (model.reply("draft", "drafter") or {}).get("text", "")
            trace.record(
                "drafter", "write", "%d characters, offers %s" % (len(draft), times_in(draft)),
                tokens=model.cost_per_call,
            )
            needs_human = False
        elif intent == "billing":
            draft = (model.reply("draft", "drafter") or {}).get("text", "")
            trace.record(
                "drafter", "write", "%d characters, needs the invoice number" % len(draft),
                tokens=model.cost_per_call,
            )
            needs_human = True
        else:
            trace.record("intake", "escalate", "unrecognised request: no draft written", verdict="escalated")
            return Run(
                trace=trace,
                status="escalated",
                value={"intent": intent, "draft": None, "needs_human": True, "sent": False},
                tokens=trace.tokens(),
            )

        problems = guard(draft, date if intent == "booking" else "", table)
        if problems:
            trace.record("guard", "refuse", "; ".join(problems), verdict="refused")
            return Run(
                trace=trace,
                status="refused",
                value=None,
                refusal="guard: " + "; ".join(problems),
                tokens=trace.tokens(),
            )
        trace.record("guard", "pass", "no clinical wording, no placeholder, every time offered is in the table")
        return Run(
            trace=trace,
            status="ok",
            value={
                "intent": intent,
                "draft": draft,
                "needs_human": needs_human,
                "sent": False,
            },
            tokens=trace.tokens(),
        )
    except Refusal as refusal:
        trace.record(refusal.agent or "pipeline", "refuse", "%s: %s" % (refusal.code, refusal.detail), verdict="refused")
        return Run(
            trace=trace,
            status="refused",
            value=None,
            refusal="%s: %s" % (refusal.code, refusal.detail),
            tokens=trace.tokens(),
        )


# Four messages ship in the box: one of each kind the pipeline distinguishes.

SCENARIOS = (
    ("a booking request", "Hi, can I book an appointment on 16 December?"),
    ("a clinical question", "My tooth hurts, what should I take for the pain?"),
    ("a billing question", "Why is this invoice higher than last month?"),
    ("a request the pipeline does not recognise", "Do you have parking?"),
)


def models() -> Dict[str, ScriptedModel]:
    booking, clinical, billing, other = (message for _, message in SCENARIOS)
    return {
        booking: ScriptedModel(
            {
                "classify": {"intent": "booking", "date": "2026-12-16"},
                "draft": {"text": "We have 09:00, 11:30 and 15:00 free on 16 December. Reply with the one you want and we will hold it."},
            }
        ),
        clinical: ScriptedModel({"classify": {"intent": "clinical"}}),
        billing: ScriptedModel(
            {
                "classify": {"intent": "billing"},
                "draft": {"text": "Could you send the invoice number so I can compare it with your quote?"},
            }
        ),
        other: ScriptedModel({"classify": {"intent": "other"}}),
    }


def main() -> None:
    """Run the four scenarios and print each run in full."""
    scripted = models()
    for title, message in SCENARIOS:
        print("=" * 78)
        print(title.upper())
        print("message: %s" % message)
        print("-" * 78)
        print(handle(message, scripted[message]).render())
        print()
