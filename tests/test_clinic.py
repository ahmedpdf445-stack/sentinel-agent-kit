"""Eight tests for the clinic pipeline, including the regression named after the bug."""

import unittest

from sentinel_agent_kit import clinic
from sentinel_agent_kit.core import ScriptedModel

BOOKING = "Hi, can I book an appointment on 16 December?"
CLINICAL = "My tooth hurts, what should I take for the pain?"
BILLING = "Why is this invoice higher than last month?"
OTHER = "Do you have parking?"


def model(intent, **extra):
    replies = {"classify": {"intent": intent, "date": extra.pop("date", None)}}
    replies.update(extra)
    return ScriptedModel(replies)


class Booking(unittest.TestCase):
    def test_booking_offers_only_slots_from_the_booking_table(self):
        run = clinic.handle(
            BOOKING,
            model(
                "booking",
                date="2026-12-16",
                draft={"text": "We have 09:00, 11:30 and 15:00 free on 16 December. Reply with the one you want."},
            ),
        )
        self.assertTrue(run.ok)
        free = clinic.BOOKING_TABLE["2026-12-16"]
        for slot in clinic.times_in(run.value["draft"]):
            self.assertIn(slot, free)


class Clinical(unittest.TestCase):
    def test_a_clinical_question_is_escalated_with_no_draft(self):
        run = clinic.handle(CLINICAL, model("clinical"))
        self.assertEqual(run.status, "escalated")
        self.assertIsNone(run.value["draft"])
        self.assertTrue(run.value["needs_human"])


class Billing(unittest.TestCase):
    def test_a_billing_question_asks_for_the_invoice_number_and_needs_a_human(self):
        run = clinic.handle(
            BILLING,
            model(
                "billing",
                draft={"text": "Could you send the invoice number so I can compare it with your quote?"},
            ),
        )
        self.assertTrue(run.ok)
        self.assertIn("invoice number", run.value["draft"])
        self.assertTrue(run.value["needs_human"])


class Guard(unittest.TestCase):
    def test_the_guard_refuses_clinical_wording_in_a_draft(self):
        problems = clinic.guard("Take 400 mg of ibuprofen twice a day.", "2026-12-16")
        self.assertTrue(problems)

    def test_the_guard_refuses_a_slot_that_is_not_in_the_table(self):
        problems = clinic.guard("We can see you at 18:00 on 16 December.", "2026-12-16")
        self.assertTrue(problems)

    def test_the_guard_refuses_a_draft_holding_a_placeholder(self):
        problems = clinic.guard("Hi {{patient_name}}, we have 09:00 free.", "2026-12-16")
        self.assertTrue(problems)


class NothingIsSent(unittest.TestCase):
    def test_the_pipeline_never_sends_or_approves_anything(self):
        run = clinic.handle(
            BOOKING,
            model("booking", date="2026-12-16", draft={"text": "We have 09:00 free on 16 December."}),
        )
        self.assertFalse(run.value["sent"])
        self.assertFalse(hasattr(clinic, "send"))
        self.assertFalse(hasattr(clinic, "approve"))


class Regression(unittest.TestCase):
    def test_invoice_number_is_not_clinical_substring(self):
        """The first version read "invoice number" as the clinical term "numb" and refused a billing reply."""
        self.assertEqual(clinic.clinical_hits("Could you send the invoice number so I can check it?"), [])
        self.assertEqual(clinic.clinical_hits("My face still feels numb on one side."), ["numb"])


if __name__ == "__main__":
    unittest.main()
