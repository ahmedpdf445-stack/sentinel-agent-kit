"""Seven tests for the quoting pipeline."""

import unittest

from sentinel_agent_kit import quoting
from sentinel_agent_kit.core import Budget, ScriptedModel

BRIEF = quoting.CLEAN_BRIEF


def model(**overrides):
    replies = {
        "intake": {
            "fields": {"deliverables": ["booking form", "runbook"], "deadline": "30 December 2026"},
            "unknowns": [],
        },
        "scope": {"work": {"booking form": "build", "runbook": "documentation"}},
        "estimate": {"hours": {"booking form": 24, "runbook": 6}},
        "critic": {"verdict": "ok"},
    }
    replies.update(overrides)
    return ScriptedModel(replies)


class CleanBrief(unittest.TestCase):
    def test_clean_brief_is_priced_by_all_four_agents_in_order(self):
        run = quoting.QuotingPipeline(model()).run(BRIEF)
        self.assertTrue(run.ok)
        self.assertEqual(run.trace.agents_in_order(), ["intake", "scope", "estimator", "critic"])
        self.assertEqual(run.value["total"], 24 * 60 + 6 * 40)
        self.assertEqual(run.value["deadline"], "30 December 2026")


class OpenUnknown(unittest.TestCase):
    def test_open_unknown_is_refused_instead_of_guessed(self):
        run = quoting.QuotingPipeline(
            model(
                intake={
                    "fields": {"deliverables": ["dashboard"], "deadline": None},
                    "unknowns": ["page count"],
                },
                scope={"work": {"dashboard": "build"}},
                estimate={"hours": {"dashboard": 16}},
            )
        ).run("We want a dashboard. We have not decided how many pages it needs.")
        self.assertEqual(run.status, "refused")
        self.assertEqual(run.refusal_code, "open_unknown")
        self.assertIsNone(run.value)


class InventedDeadline(unittest.TestCase):
    def test_invented_deadline_is_sent_back_once_and_becomes_an_assumption(self):
        revised = ScriptedModel(
            {
                "intake": [
                    {
                        "fields": {"deliverables": ["booking form"], "deadline": "14 days"},
                        "unknowns": [],
                    },
                    {
                        "fields": {"deliverables": ["booking form"], "deadline": None},
                        "unknowns": [],
                        "assumptions": ["the brief states no deadline, so the quote assumes 10 working days"],
                    },
                ],
                "scope": {"work": {"booking form": "build"}},
                "estimate": {"hours": {"booking form": 20}},
                "critic": {"verdict": "ok"},
            }
        )
        run = quoting.QuotingPipeline(revised).run("We need a booking form. As soon as you can.")
        self.assertTrue(run.ok)
        self.assertEqual(run.value["deadline"], "not stated")
        self.assertEqual(run.value["revisions"], 1)
        self.assertIn("10 working days", " ".join(run.value["assumptions"]))
        self.assertIn("revise", [step.verdict for step in run.trace.steps])


class UnpricedWork(unittest.TestCase):
    def test_work_that_is_not_on_the_rate_card_is_refused(self):
        run = quoting.QuotingPipeline(
            model(
                intake={
                    "fields": {"deliverables": ["booking form", "3D render"], "deadline": "30 December 2026"},
                    "unknowns": [],
                },
                scope={"work": {"booking form": "build", "3D render": "render"}},
                estimate={"hours": {"booking form": 12, "3D render": 6}},
            )
        ).run("Deliver a booking form and a 3D render of the waiting room. Deadline: 30 December 2026.")
        self.assertEqual(run.status, "refused")
        self.assertEqual(run.refusal_code, "no_rate")


class BudgetCeiling(unittest.TestCase):
    def test_a_run_that_spends_past_its_budget_aborts(self):
        run = quoting.QuotingPipeline(model(), budget=Budget(limit=300)).run(BRIEF)
        self.assertEqual(run.status, "aborted")
        self.assertEqual(run.refusal_code, "budget")
        self.assertIsNone(run.value)


class Auditability(unittest.TestCase):
    def test_every_step_records_the_agent_the_action_and_the_detail(self):
        run = quoting.QuotingPipeline(model()).run(BRIEF)
        self.assertGreaterEqual(len(run.trace.steps), 4)
        for step in run.trace.steps:
            self.assertTrue(step.agent)
            self.assertTrue(step.action)
            self.assertTrue(step.detail)


class RefusalsCarryNoPrice(unittest.TestCase):
    def test_a_refused_run_returns_no_number_at_all(self):
        run = quoting.QuotingPipeline(
            model(intake={"fields": {"deliverables": ["dashboard"], "deadline": None}, "unknowns": ["page count"]})
        ).run("We want a dashboard, page count undecided.")
        self.assertIsNone(run.value)
        self.assertNotIn("total", run.render())


if __name__ == "__main__":
    unittest.main()
