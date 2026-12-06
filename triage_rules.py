#!/usr/bin/env python3
"""Job Hunt Autopilot — shared triage rules.

Single source of truth for:
  * parsing the sample inbox dates and computing "days of silence"
  * status classification (applied / interview / offer / rejected)
  * the three scam rule families (advance fee, free-mail spoofing, premature PII)
  * the 7-day follow-up rule and draft
  * interview prep for the most advanced upcoming round

The same rules are mirrored in ``app.js`` for the static/offline build.
Keep the two in sync; ``python autopilot.py --export-embedded`` refreshes the
JavaScript copy of the sample inbox and ``--check-embedded`` fails if it drifts.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Iterable

DATE_FORMAT = "%Y-%m-%d"

FREE_MAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com",
    "live.com", "rediffmail.com", "mail.com", "proton.me", "protonmail.com", "aol.com",
}

# --- Rule 1: advance fee -----------------------------------------------------
FEE_TERMS = [
    "training fee", "equipment & training fee", "equipment and training fee",
    "refundable equipment", "security deposit", "courier charge", "courier insurance fee",
    "anti-cheating assessment fee", "anti-cheating assessment fees",
    "assessment fee", "assessment fees", "processing fee", "registration fee",
    "onboarding fee", "mandatory refundable", "refundable deposit",
    "deposit of ₹", "deposit of $", "deposit ₹", "deposit $", "deposit of rs",
    "zelle", "gpay", "phonepe", "paytm", "western union", "moneygram",
    "bitcoin", "crypto", "usdt", "gift card",
]

# --- Rule 2: free-mail sender posing as a company ---------------------------
FREEMAIL_CUES = [
    "selected", "congratulations", "immediate offer", "direct selection",
    "direct hiring", "appointment letter", "offer letter", "salary is", "lpa",
    "ctc", "joining", "urgent requirement", "urgently require",
    "shortlisted", "document verification", "background check", "kyc",
    "no interview", "without interview", "without technical interview",
]

# --- Rule 3: premature identity documents ----------------------------------
PII_TERMS = [
    "aadhaar", "aadhar", "pan card", "pan number", "bank passbook",
    "bank statement", "salary slip", "salary slips", "pay slip",
    "passport copy", "ssn", "social security number",
]
PII_PREMATURE_CUES = [
    "prior to interview", "prior to any interview", "prior to scheduling",
    "prior to issuing", "before scheduling", "before any interview",
    "before technical", "before your interview", "before the interview",
    "without interview", "within 12 hours", "within 24 hours", "within 48 hours",
    "pre-onboarding", "onboarding form", "immediately to claim",
]

OFFER_CUES = [
    "offer letter", "offer of employment", "extend an offer", "extending an offer",
    "pleased to offer", "delighted to offer", "job offer", "formal offer",
]
REJECTION_CUES = [
    "not to move forward", "not moving forward", "not be moving forward",
    "will not be moving forward", "decided not to move forward",
    "unable to move forward", "not selected", "decided to pursue",
    "pursue candidates", "proceed with other candidates", "other candidates",
    "unfortunately", "filled this position", "position has been filled",
    "regret to inform", "not able to offer",
]
INTERVIEW_CUES = [
    "interview", "technical chat", "technical conversation", "walkthrough",
    "calendly.com", "invite you", "invitation", "would like to invite",
    "would like to schedule", "schedule a", "schedule an", "pick a time",
    "phone screen", "screening call", "next steps", "conversation with",
]

LOOKALIKE_HINTS = ["micros0ft", "amaz0n", "g00gle", "app1e", "netfl1x", "str1pe"]


def parse_date(value: Any) -> date | None:
    """Parse an ISO date (2026-11-02) or datetime string into a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in (DATE_FORMAT, "%Y/%m/%d", "%d-%m-%Y", "%d %b %Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[: len(fmt) + 2] if fmt == "%Y-%m-%dT%H:%M:%S" else text, fmt).date()
        except ValueError:
            continue
    return None


def reference_date(emails: Iterable[dict], override: str | None = None) -> date:
    """The demo's "today".

    Defaults to the newest email in the sample inbox, so the static snapshot is
    replayed as if it had just landed. Set JOBHUNT_TODAY=YYYY-MM-DD to evaluate
    against a real calendar day instead.
    """
    if override:
        parsed = parse_date(override)
        if parsed:
            return parsed
    dates = [parse_date(e.get("date")) for e in emails]
    dates = [d for d in dates if d]
    return max(dates) if dates else date.today()


def days_since(email_date: Any, as_of: date) -> int:
    parsed = parse_date(email_date)
    if not parsed:
        return 0
    return max((as_of - parsed).days, 0)


def extract_domain(email_address: str) -> str:
    match = re.search(r"@([\w.-]+)", (email_address or "").lower())
    return match.group(1).strip(".") if match else ""


def _matched(text: str, terms: Iterable[str]) -> list[str]:
    return [term for term in terms if term in text]


def _is_lookalike(domain: str) -> bool:
    return any(hint in domain for hint in LOOKALIKE_HINTS)


def _distinct(values: list[str]) -> list[str]:
    """Drop matched terms that are substrings of a longer match."""
    kept: list[str] = []
    for value in sorted(values, key=len, reverse=True):
        if not any(value in existing for existing in kept):
            kept.append(value)
    return [value for value in values if value in kept]


def _quote(values: list[str], limit: int = 2) -> str:
    return ", ".join('“%s”' % v for v in _distinct(values)[:limit])


def build_followup_draft(email: dict, silence_days: int) -> dict:
    company = email.get("company", "the team")
    role = email.get("role", "the role")
    return {
        "subject": f"Following up on application: {role} — Alex Chen",
        "body": (
            f"Dear {company} Hiring Team,\n\n"
            f"I applied for the {role} role on {email.get('date', 'a recent date')} and "
            f"have not heard back in {silence_days} days. I am still very interested in "
            f"{company}'s work on {role.lower()} and would welcome the chance to discuss "
            "how my background in distributed systems and platform reliability fits your roadmap.\n\n"
            "Is there any update on the next step? I am happy to share additional work "
            "samples or availability.\n\n"
            "Thank you for your time.\n\n"
            "Best regards,\nAlex Chen\n"
            "https://linkedin.com/in/alexchen • https://github.com/alexchen"
        ),
    }


def classify(email: dict, as_of: date) -> dict:
    """Classify one email. Returns status, scam findings, follow-up and draft."""
    sender = email.get("sender", "") or ""
    subject = email.get("subject", "") or ""
    body = email.get("body", "") or ""
    text = f"{subject}\n{body}".lower()
    sender_domain = extract_domain(sender)
    silence_days = days_since(email.get("date"), as_of)

    findings: list[dict] = []

    fee_hits = _matched(text, FEE_TERMS)
    if fee_hits:
        findings.append({
            "rule": "advance_fee",
            "family": "Advance Fee Scam",
            "evidence": _distinct(fee_hits)[:4],
            "reason": (
                "Advance Fee Scam: asks for money before onboarding "
                f"(matched {_quote(fee_hits)}). Legitimate employers never charge "
                "candidates for equipment, training or “verification”."
            ),
        })

    freemail_hits: list[str] = []
    if sender_domain in FREE_MAIL_DOMAINS:
        freemail_hits = _matched(text, FREEMAIL_CUES)
        if freemail_hits:
            findings.append({
                "rule": "freemail_spoof",
                "family": "Free-mail Corporate Spoofing",
                "evidence": [f"@{sender_domain}"] + _distinct(freemail_hits)[:3],
                "reason": (
                    f"Free-mail Corporate Spoofing: sender uses a free mailbox "
                    f"(@{sender_domain}) instead of a company domain while posing as "
                    f"recruiter (matched {_quote(freemail_hits)})."
                ),
            })

    pii_hits = _matched(text, PII_TERMS)
    premature_hits = _matched(text, PII_PREMATURE_CUES)
    if pii_hits and (premature_hits or sender_domain in FREE_MAIL_DOMAINS or _is_lookalike(sender_domain)):
        evidence = _distinct(pii_hits)[:3]
        if premature_hits:
            evidence = evidence + _distinct(premature_hits)[:2]
        findings.append({
            "rule": "premature_pii",
            "family": "Premature Aadhaar / PAN Harvesting",
            "evidence": evidence,
            "reason": (
                "Identity Theft & PII Harvesting: asks for Aadhaar / PAN / bank "
                f"documents before any interview (matched {_quote(pii_hits)}"
                + (f" + {_quote(premature_hits)}" if premature_hits else "")
                + "). No legitimate employer collects government IDs at application stage."
            ),
        })

    # A lookalike domain posing as a brand is its own spoof signal family.
    if not findings and _is_lookalike(sender_domain):
        findings.append({
            "rule": "lookalike_domain",
            "family": "Look-alike Domain Spoofing",
            "evidence": [f"@{sender_domain}"],
            "reason": (
                f"Look-alike Domain Spoofing: sender domain @{sender_domain} imitates a "
                "known company but is not the company's real domain."
            ),
        })

    is_scam = bool(findings)

    if is_scam:
        status = "scam"
    elif _matched(text, OFFER_CUES):
        status = "offer"
    elif _matched(text, REJECTION_CUES):
        status = "rejected"
    elif _matched(text, INTERVIEW_CUES):
        status = "interview"
    else:
        status = "applied"

    follow_up_due = status == "applied" and silence_days >= 7
    follow_up_draft = build_followup_draft(email, silence_days) if follow_up_due else None

    return {
        "status": status,
        "isScam": is_scam,
        "scamReasons": [finding["reason"] for finding in findings],
        "scamFindings": findings,
        "followUpDue": follow_up_due,
        "followUpDraft": follow_up_draft,
        "daysAgo": silence_days,
    }


def _topic_pack(text: str) -> list[dict]:
    """Derive prep topics from the invitation's own wording."""
    topics: list[dict] = []
    if any(k in text for k in ("payment", "idempoten", "billing", "ledger", "charge")):
        topics.append({
            "topic": "Idempotency & exactly-once charging",
            "notes": "Hash the request key per (merchant, amount, currency); store the result in a "
                     "unique-constrained table; return the stored response on retry. Mention Redis "
                     "locks with TTLs and the transactional outbox for the ledger write.",
        })
        topics.append({
            "topic": "Event-driven webhooks & retries",
            "notes": "Exponential backoff with decorrelated jitter, per-endpoint circuit breakers, "
                     "a dead-letter queue with manual replay, and signed payloads with replay "
                     "protection (timestamp + nonce).",
        })
    if any(k in text for k in ("distributed", "resilience", "scaling", "kubernetes", "platform", "systems")):
        topics.append({
            "topic": "Designing for failure at scale",
            "notes": "Walk a request path through load balancer, service and datastore. Cover "
                     "timeouts, retries, bulkheads, backpressure, and how you would prove the "
                     "design with load tests and chaos drills.",
        })
    if any(k in text for k in ("architecture", "system design", "walkthrough")):
        topics.append({
            "topic": "Architecture walkthrough",
            "notes": "Pick one project you can draw from memory: requirements, constraints, the "
                     "naive version, the bottleneck, the change you made, and the measured result.",
        })
    if any(k in text for k in ("frontend", "component", "design system", "canvas", "portfolio")):
        topics.append({
            "topic": "Frontend architecture deep-dive",
            "notes": "Component boundaries, state ownership, rendering performance (memoisation, "
                     "virtualisation), accessibility, and how you test UI behaviour end to end.",
        })
    if not topics:
        topics = [
            {"topic": "System design drill",
             "notes": "One read-heavy and one write-heavy design, each with capacity numbers, "
                      "failure modes and a trade-off you would revisit."},
            {"topic": "STAR stories",
             "notes": "Prepare three: a launch, an incident, and a disagreement you resolved with data."},
        ]
    return topics[:4]


def build_interview_prep(emails: list[dict], as_of: date) -> dict | None:
    """Prep notes for the most advanced upcoming interview in the inbox."""
    interviews = [e for e in emails if e.get("evaluatedStatus") == "interview"]
    if not interviews:
        return None

    def rank(item: dict) -> tuple:
        subject = f"{item.get('subject', '')} {item.get('body', '')}".lower()
        advanced = 1 if any(k in subject for k in ("round 2", "round 3", "final", "onsite", "panel")) else 0
        return (advanced, -days_since(item.get("date"), as_of), item.get("id", 0))

    chosen = max(interviews, key=rank)
    text = f"{chosen.get('subject', '')} {chosen.get('body', '')}".lower()
    prepare_text = text
    round_label = "Technical interview"
    for marker in ("round 2", "round 3", "final round", "onsite", "panel"):
        if marker in text:
            round_label = marker.title()
            break

    link = ""
    link_match = re.search(r"https?://\S+", chosen.get("body", ""))
    if link_match:
        link = link_match.group(0).rstrip(".,)")

    return {
        "emailId": chosen.get("id"),
        "company": chosen.get("company", ""),
        "role": chosen.get("role", ""),
        "round": round_label,
        "subject": chosen.get("subject", ""),
        "sender": chosen.get("sender", ""),
        "invitedOn": chosen.get("date", ""),
        "daysSinceInvite": days_since(chosen.get("date"), as_of),
        "salary": chosen.get("salary", ""),
        "location": chosen.get("location", ""),
        "topics": _topic_pack(prepare_text),
        "questionsToAsk": [
            "What does success look like in the first 90 days for this team?",
            "Which part of the platform is under the most strain right now, and why?",
            "How are design decisions reviewed and rolled back when they go wrong?",
        ],
        "logistics": (
            f"Reply with a slot using the link in the invite ({link})." if link
            else "Reply to the invite with two or three concrete time slots."
        ),
    }
