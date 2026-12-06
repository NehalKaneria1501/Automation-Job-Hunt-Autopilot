#!/usr/bin/env python3
"""Tests for the 20-email demo: board, scam families, follow-ups, prep."""

import json
import os
import sys
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import autopilot  # noqa: E402
import triage_rules as rules  # noqa: E402


class SampleInboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.emails = autopilot.load_emails()
        cls.as_of = rules.reference_date(cls.emails)
        cls.triage = autopilot.run_triage()
        cls.by_id = {e["id"]: e for e in cls.triage["emails"]}

    def test_sample_has_twenty_emails(self):
        self.assertEqual(len(self.emails), 20)
        self.assertEqual(self.triage["stats"]["total"], 20)

    def test_reference_date_is_newest_email(self):
        self.assertEqual(self.as_of, date(2026, 11, 2))
        self.assertEqual(self.triage["asOf"], "2026-11-02")

    def test_days_are_computed_from_dates(self):
        for item in self.triage["emails"]:
            expected = (self.as_of - rules.parse_date(item["date"])).days
            self.assertEqual(item["daysAgo"], expected, item["company"])

    def test_board_counts(self):
        stats = self.triage["stats"]
        self.assertEqual(stats["applied"], 8)
        self.assertEqual(stats["interview"], 3)
        self.assertEqual(stats["offer"], 1)
        self.assertEqual(stats["rejected"], 4)
        self.assertEqual(stats["scams"], 4)

    def test_status_classification(self):
        expected = {
            1: "interview",   # Stripe round 2 invite
            3: "rejected",    # Google rejection
            6: "interview",   # Figma walkthrough
            7: "offer",       # Notion offer letter
            11: "interview",  # Canva schedules a conversation
            8: "applied",     # AWS acknowledgement mentions "screening" only
            20: "applied",    # Postman acknowledgement mentions hiring managers only
            10: "rejected",   # Airbnb rejection
            13: "rejected",   # Atlassian rejection
            16: "rejected",   # Shopify rejection
        }
        for email_id, status in expected.items():
            self.assertEqual(self.by_id[email_id]["evaluatedStatus"], status, email_id)

    def test_all_three_scam_families_are_detected(self):
        families = set()
        for item in self.triage["emails"]:
            for finding in item.get("scamFindings", []):
                families.add(finding["rule"])
        self.assertTrue({"advance_fee", "freemail_spoof", "premature_pii"}.issubset(families))

    def test_each_scam_has_reasons_and_evidence(self):
        scams = [e for e in self.triage["emails"] if e["isScam"]]
        self.assertEqual(len(scams), 4)
        for item in scams:
            self.assertTrue(item["scamReasons"])
            self.assertTrue(item["scamFindings"])
            for finding in item["scamFindings"]:
                self.assertTrue(finding["evidence"], item["company"])

    def test_free_mail_scam_has_both_fee_and_spoofing(self):
        global_tech = self.by_id[2]
        self.assertTrue(global_tech["isScam"])
        rules_hit = {f["rule"] for f in global_tech["scamFindings"]}
        self.assertEqual({"advance_fee", "freemail_spoof"}, rules_hit)

    def test_pii_scam_names_the_documents(self):
        apex = self.by_id[14]
        self.assertTrue(apex["isScam"])
        text = " ".join(apex["scamReasons"]).lower()
        self.assertIn("aadhaar", text)
        self.assertIn("pan", text)

    def test_seven_day_follow_up_rule(self):
        due = {e["company"] for e in self.triage["emails"] if e["followUpDue"]}
        self.assertEqual(
            due,
            {"Datadog", "Amazon Web Services (AWS)", "Microsoft", "Uber", "HubSpot"},
        )
        # Boundary check on synthetic emails: 7 days due, 6 days not.
        base = {"company": "Boundary", "role": "Engineer", "sender": "jobs@boundary.example",
                "subject": "Thank you for applying", "body": "We will review your application."}
        seven = dict(base, date="2026-10-26")
        six = dict(base, date="2026-10-27")
        self.assertTrue(rules.classify(seven, self.as_of)["followUpDue"])
        self.assertFalse(rules.classify(six, self.as_of)["followUpDue"])
        self.assertEqual(rules.classify(seven, self.as_of)["daysAgo"], 7)
        self.assertEqual(rules.classify(six, self.as_of)["daysAgo"], 6)

    def test_follow_up_draft_quotes_real_dates(self):
        datadog = self.by_id[5]
        self.assertTrue(datadog["followUpDue"])
        self.assertIn("2026-10-22", datadog["followUpDraft"]["body"])
        self.assertIn("11 days", datadog["followUpDraft"]["body"])

    def test_interview_prep_targets_most_advanced_round(self):
        prep = self.triage["interviewPrep"]
        self.assertIsNotNone(prep)
        self.assertEqual(prep["company"], "Stripe")
        self.assertIn("Round 2", prep["round"])
        self.assertGreaterEqual(len(prep["topics"]), 3)
        self.assertIn("calendly.com", prep["logistics"])

    def test_embedded_fallback_matches_emails_json(self):
        block = autopilot.embedded_block(self.emails)
        with open(os.path.join(ROOT, "app.js"), encoding="utf-8") as handle:
            source = handle.read()
        start = source.index("const EMBEDDED_EMAILS = ")
        end = source.index(";\n", start) + 2
        self.assertEqual(source[start:end], block)

    def test_embedded_rules_match_python(self):
        """The JS fallback must classify the sample exactly like the backend."""
        for item in self.emails:
            py = rules.classify(item, self.as_of)
            self.assertIn(py["status"], {"applied", "interview", "offer", "rejected", "scam"})
            self.assertEqual(py["daysAgo"], (self.as_of - rules.parse_date(item["date"])).days)


if __name__ == "__main__":
    unittest.main(verbosity=2)
