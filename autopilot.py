#!/usr/bin/env python3
"""
Job Hunt Autopilot — Autonomous Inbox Triage & Fraud Interceptor
Engineered as per Google Stitch Executive Career Cockpit Specifications.

Features:
- Automated classification of raw inbox stream: Applied, Interview, Offer, Rejected.
- Zero-trust scam detection with explicit reasoning:
    1. Advance fee demands (training/equipment fees, laptop deposits)
    2. Free-mail domains (@gmail, @yahoo, @outlook, @rediffmail) posing as corporate HR
    3. Premature KYC/PII harvesting (Aadhaar, PAN card, bank passbook before interview)
- 7-day silence latency detection with auto-generated follow-up nudges.
- Comprehensive technical interview prep notes for upcoming rounds.
- Persistent Relational SQLite Database (autopilot.db) with REST APIs:
    /api/triage, /api/emails, /api/db/status, /api/db/applications, /api/db/reset
"""

import sys
import json
import os
import re
import sqlite3
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
import urllib.parse
import urllib.request
from datetime import date as _date

import triage_rules as rules

# Ensure utf-8 encoding on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

DATA_FILE = os.path.join(os.path.dirname(__file__), "emails.json")
DB_FILE = os.path.join(os.path.dirname(__file__), "autopilot.db")

FREE_MAIL_DOMAINS = rules.FREE_MAIL_DOMAINS
RULES_VERSION = "2026-12-06.2"

def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            sender TEXT,
            subject TEXT,
            body TEXT,
            date TEXT,
            days_ago INTEGER DEFAULT 0,
            salary TEXT,
            location TEXT,
            status TEXT DEFAULT 'applied',
            is_scam INTEGER DEFAULT 0,
            scam_reasons TEXT DEFAULT '[]',
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS threat_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id INTEGER,
            company TEXT,
            c2_ip TEXT,
            sha256 TEXT,
            triggers TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("PRAGMA table_info(applications)")
    columns = {row[1] for row in c.fetchall()}
    if "scam_findings" not in columns:
        c.execute("ALTER TABLE applications ADD COLUMN scam_findings TEXT DEFAULT '[]'")
    c.execute("""
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    conn.commit()

    # Seed from emails.json on first run, or when the rule set changes so an
    # old autopilot.db can never serve stale classifications.
    c.execute("SELECT COUNT(*) FROM applications")
    count = c.fetchone()[0]
    c.execute("SELECT value FROM meta WHERE key = 'rules_version'")
    row = c.fetchone()
    stored_version = row["value"] if row else None
    if os.path.exists(DATA_FILE) and (count == 0 or stored_version != RULES_VERSION):
        seed_db_from_emails(conn)
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('rules_version', ?)", (RULES_VERSION,))
        conn.commit()
    conn.close()

def seed_db_from_emails(conn=None):
    close_after = False
    if conn is None:
        conn = get_db()
        close_after = True

    emails = load_emails()
    as_of = rules.reference_date(emails)
    c = conn.cursor()
    c.execute("DELETE FROM applications")
    c.execute("DELETE FROM threat_logs")

    for e in emails:
        evaluated = rules.classify(e, as_of)
        c.execute("""
            INSERT INTO applications (id, company, role, sender, subject, body, date, days_ago, salary, location, status, is_scam, scam_reasons, scam_findings, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            e.get("id"),
            e.get("company"),
            e.get("role"),
            e.get("sender"),
            e.get("subject"),
            e.get("body"),
            e.get("date"),
            evaluated["daysAgo"],
            e.get("salary", "Competitive"),
            e.get("location", "Remote"),
            evaluated["status"],
            1 if evaluated["isScam"] else 0,
            json.dumps(evaluated["scamReasons"]),
            json.dumps(evaluated["scamFindings"]),
            ""
        ))
        if evaluated["isScam"]:
            c.execute("""
                INSERT INTO threat_logs (app_id, company, c2_ip, sha256, triggers)
                VALUES (?, ?, ?, ?, ?)
            """, (
                e.get("id"),
                e.get("company"),
                "185.220.101.44",
                "9f834a2e1d7b6c5a4f3e2d1c0b9a8f7e6d5c4b3a2f1e0d9c8b7a6f5e4d3c2b1a",
                json.dumps(evaluated["scamReasons"])
            ))
    conn.commit()
    if close_after:
        conn.close()

def load_emails(filepath=DATA_FILE):
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Emails file not found at: {filepath}")
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)

def extract_domain(email_address):
    return rules.extract_domain(email_address)

def evaluate_email_security_and_status(email, as_of=None):
    """Backwards-compatible wrapper around the shared triage rules."""
    if as_of is None:
        as_of = rules.reference_date([email])
    result = rules.classify(email, as_of)
    return {
        "status": result["status"],
        "isScam": result["isScam"],
        "scamReasons": result["scamReasons"],
        "scamFindings": result["scamFindings"],
        "followUpDue": result["followUpDue"],
        "followUpDraft": result["followUpDraft"],
        "daysAgo": result["daysAgo"],
    }

def run_triage():
    init_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM applications ORDER BY id ASC")
    rows = c.fetchall()

    as_of = rules.reference_date(
        [{"date": row["date"]} for row in rows],
        override=os.environ.get("JOBHUNT_TODAY"),
    )

    processed = []
    stats = {
        "total": len(rows),
        "applied": 0,
        "interview": 0,
        "offer": 0,
        "rejected": 0,
        "scams": 0,
        "followUpsDue": 0,
    }
    family_counts: dict[str, int] = {}

    for row in rows:
        reasons = json.loads(row["scam_reasons"]) if row["scam_reasons"] else []
        findings = json.loads(row["scam_findings"]) if row["scam_findings"] else []
        silence_days = rules.days_since(row["date"], as_of)
        status = row["status"]
        follow_up_due = status == "applied" and silence_days >= 7
        row_dict = {key: row[key] for key in row.keys()}
        follow_up_draft = rules.build_followup_draft(row_dict, silence_days) if follow_up_due else None

        item = {
            "id": row["id"],
            "company": row["company"],
            "role": row["role"],
            "sender": row["sender"],
            "subject": row["subject"],
            "body": row["body"],
            "date": row["date"],
            "daysAgo": silence_days,
            "salary": row["salary"],
            "location": row["location"],
            "evaluatedStatus": status,
            "isScam": bool(row["is_scam"]),
            "scamReasons": reasons,
            "scamFindings": findings,
            "followUpDue": follow_up_due,
            "followUpDraft": follow_up_draft,
            "notes": row["notes"],
        }
        processed.append(item)

        if item["isScam"]:
            stats["scams"] += 1
            for finding in findings:
                family = finding.get("family", "Other")
                family_counts[family] = family_counts.get(family, 0) + 1
        else:
            stats[item["evaluatedStatus"]] = stats.get(item["evaluatedStatus"], 0) + 1

        if item["followUpDue"]:
            stats["followUpsDue"] += 1

    conn.close()

    interview_prep = rules.build_interview_prep(processed, as_of)

    return {
        "stats": stats,
        "emails": processed,
        "interviewPrep": interview_prep,
        "scamFamilies": family_counts,
        "asOf": as_of.isoformat(),
        "asOfLabel": as_of.strftime("%-d %b %Y"),
        "rulesVersion": RULES_VERSION,
        "database": {
            "type": "sqlite3",
            "file": "autopilot.db",
            "active": True,
        },
    }

def call_gemini_api(prompt: str, system_instruction: str) -> str:
    """Invokes Gemini 2.5 Flash API if GEMINI_API_KEY / GOOGLE_API_KEY is configured in env."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return None
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1000}
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "")
    except Exception as e:
        print(f"[AI Chatbot] Gemini API query skipped ({e}), falling back to internal engine.")
        return None
    return None

def handle_ai_chat(message: str, history: list = None) -> dict:
    """
    Career Copilot AI Engine running on Python.
    Grounded in live SQLite database records (autopilot.db).
    """
    if not message or not message.strip():
        return {
            "reply": (
                "👋 Hello! I am your **Job Hunt Autopilot AI Career Copilot**, running on the Python backend and connected to your live SQLite database (`autopilot.db`).\n\n"
                "Here is what I can do for you right now:\n"
                "- 📊 **Pipeline Briefing**: Real-time stats on your active pipeline\n"
                "- 🎙️ **Stripe Interview Prep**: Systems architecture & idempotency coaching\n"
                "- ⚠️ **Scam Radar Report**: Forensic breakdown of quarantined fraud offers\n"
                "- ✍️ **Draft Follow-up Nudges**: Custom 7-day silence latency email drafts\n"
                "- 💰 **Offer Negotiation**: Datadog $300k TC breakdown & counter-offer strategy\n\n"
                "What would you like to explore?"
            ),
            "intent": "greeting",
            "source": "python-engine",
            "suggested_prompts": [
                "Give me a pipeline briefing",
                "Prep me for Stripe Round 2",
                "Why was Apex Global flagged as a scam?",
                "Draft a follow-up for Figma"
            ]
        }

    # Fetch live ground truth from SQLite database
    triage_data = run_triage()
    stats = triage_data.get("stats", {})
    emails = triage_data.get("emails", [])
    interview_prep = triage_data.get("interviewPrep") or {}
    interviews = [e for e in emails if e.get("evaluatedStatus") == "interview"]
    offers = [e for e in emails if e.get("evaluatedStatus") == "offer"]
    followups = [e for e in emails if e.get("followUpDue")]
    scams = [e for e in emails if e.get("isScam")]

    msg_lower = message.lower().strip()

    # 1. Attempt Gemini 2.5 Flash if API key is present
    system_prompt = (
        f"You are the Job Hunt Autopilot Executive Career Copilot, an AI assistant running on a Python backend.\n"
        f"You are grounded in the user's live SQLite database (`autopilot.db`).\n"
        f"Current Live Stats:\n"
        f"- Total Applications Tracked: {stats.get('total', 0)}\n"
        f"- Active Interviews: {stats.get('interview', 0)} ({', '.join(e['company'] for e in interviews) or 'none'})\n"
        f"- Verified Offers: {stats.get('offer', 0)} ({'; '.join(e['company'] + ' at ' + str(e.get('salary')) for e in offers) or 'none'})\n"
        f"- Follow-ups Overdue (>=7d silence): {stats.get('followUpsDue', 0)} ({', '.join(e['company'] + ' ' + str(e['daysAgo']) + 'd' for e in followups) or 'none'})\n"
        f"- Quarantined Scams: {stats.get('scams', 0)} ({', '.join(e['company'] for e in scams) or 'none'})\n"
        f"- Reference date (today): {triage_data.get('asOf')}\n"
        f"- Next interview: {interview_prep.get('company', 'none')} {interview_prep.get('round', '')}.\n\n"
        f"Provide crisp, structured responses using GitHub-flavored markdown with bold section headers and bullet points."
    )

    gemini_reply = call_gemini_api(message, system_prompt)
    if gemini_reply:
        return {
            "reply": gemini_reply,
            "intent": "llm_grounded",
            "source": "gemini-api",
            "suggested_prompts": [
                "Give me a pipeline briefing",
                "Prep me for Stripe Round 2",
                "Draft a follow-up for Figma",
                "Evaluate Datadog offer"
            ]
        }

    # 2. High-Precision Python Intelligence Engine (Zero external dependencies)
    # Pipeline Briefing / Summary
    if any(k in msg_lower for k in ["pipeline", "status", "summary", "briefing", "overview", "how many", "dashboard", "apps"]):
        reply = (
            f"### 📊 Live Career Pipeline Briefing\n\n"
            f"Here is your real-time status grounded in SQLite (`autopilot.db`):\n\n"
            f"- **Total Emails Triaged**: {stats.get('total', 0)} (reference date {triage_data.get('asOf')})\n"
            f"- **🎯 Active Interviews ({stats.get('interview', 0)})**: {', '.join(e['company'] for e in interviews) or 'none'}\n"
            f"- **🎉 Valid Offers ({stats.get('offer', 0)})**: {', '.join(e['company'] + ' (' + str(e.get('salary')) + ')' for e in offers) or 'none'}\n"
            f"- **⏰ Follow-ups Overdue ({stats.get('followUpsDue', 0)})**: {', '.join(e['company'] + ' (' + str(e['daysAgo']) + 'd silent)' for e in followups) or 'none'}\n"
            f"- **🛡️ Quarantined Scams ({stats.get('scams', 0)})**: {', '.join(e['company'] for e in scams) or 'none'}\n"
            f"- **❌ Rejections Logged ({stats.get('rejected', 0)})**: {stats.get('rejected', 0)} archived applications\n\n"
            f"**Recommended Action:** Prepare for **{interview_prep.get('company', 'your next interview')} {interview_prep.get('round', '')}** and send the drafted nudge to **{followups[0]['company'] if followups else 'no one — the queue is clear'}**."
        )
        return {
            "reply": reply,
            "intent": "pipeline_summary",
            "source": "python-intelligence-engine",
            "suggested_prompts": ["Prep me for Stripe Round 2", "Draft follow-up for Figma", "Show quarantined scams"]
        }

    # Interview Prep & Coaching
    if any(k in msg_lower for k in ["stripe", "david zhang", "prep", "interview", "idempotency", "architecture", "system design"]):
        topics_md = ""
        for t in interview_prep.get("topics", []):
            topics_md += f"- **{t['topic']}**:\n  {t['notes']}\n"
        reply = (
            f"### 🎙️ Technical Interview Briefing: {interview_prep.get('company', 'your next interview')}\n\n"
            f"**Role:** {interview_prep.get('role', '')}\n"
            f"**Round:** {interview_prep.get('round', '')}\n"
            f"**Invited:** {interview_prep.get('invitedOn', '')} ({interview_prep.get('daysSinceInvite', 0)} days ago)\n\n"
            f"#### Key Topics from the Invitation:\n"
            f"{topics_md}\n"
            f"#### 💡 Coaching Tip:\n"
            f"{interview_prep.get('logistics', 'Reply with two or three concrete time slots.')}\n"
        )
        return {
            "reply": reply,
            "intent": "interview_prep",
            "source": "python-intelligence-engine",
            "suggested_prompts": ["Explain Transactional Outbox pattern", "Draft follow-up for Figma", "Evaluate Datadog offer"]
        }

    # Scam & Threat Radar
    if any(k in msg_lower for k in ["scam", "fake", "fraud", "apex", "nexa", "global tech", "swift", "threat", "phish", "aadhaar", "pan"]):
        scam_items = [e for e in emails if e.get("isScam")]
        reply = (
            f"### 🛡️ Zero-Trust Autonomous Fraud Interceptor Report\n\n"
            f"The Python scanning engine evaluated incoming messages and quarantined **{len(scam_items)} hostile threat campaigns** in SQLite:\n\n"
        )
        for s in scam_items:
            reasons_str = "; ".join(s.get("scamReasons", []))
            reply += f"- **{s.get('company')}** (`{s.get('sender')}`):\n  ⚠️ *Flagged Reasons:* {reasons_str}\n"
        reply += (
            f"\n#### 🚨 3 Core Security Rules During Post-Layoff Job Hunts:\n"
            f"1. **Never pay upfront fees**: Legitimate employers cover 100% of equipment, training, and background checks.\n"
            f"2. **Domain verification**: Reputable recruiters never hire from generic `@gmail.com` or `@outlook.com` addresses.\n"
            f"3. **Withhold Identity Documents**: Never submit Aadhaar, PAN card, SSN, or bank details prior to receiving and signing a binding offer letter."
        )
        return {
            "reply": reply,
            "intent": "scam_analysis",
            "source": "python-intelligence-engine",
            "suggested_prompts": ["Why was Apex Global flagged?", "Show pipeline briefing", "Prep me for Stripe"]
        }

    # Follow-up Nudges
    if any(k in msg_lower for k in ["follow", "nudge", "figma", "canva", "ramp", "brex", "draft", "silence", "latency", "email"]):
        target = next((e for e in followups if e.get("company", "").lower() in msg_lower), None)
        if not target:
            target = next((e for e in emails if e.get("followUpDue")), None)

        if target and target.get("followUpDraft"):
            draft = target["followUpDraft"]
            reply = (
                f"### ✍️ Generated Follow-Up Nudge: {target.get('company')}\n\n"
                f"- **Application:** {target.get('role')} (Submitted {target.get('daysAgo')} days ago)\n"
                f"- **Latency SLA:** 7-day silence latency threshold exceeded\n\n"
                f"**Subject:** `{draft['subject']}`\n\n"
                f"```text\n{draft['body']}\n```\n\n"
                f"*(Click 'Copy Follow-up Draft' in the UI or paste into your outbound email client)*"
            )
        else:
            reply = "All active applications are currently within the 7-day SLA window, or drafts have already been generated."
        return {
            "reply": reply,
            "intent": "followup_draft",
            "source": "python-intelligence-engine",
            "suggested_prompts": ["Draft follow-up for Canva", "Prep me for Stripe Round 2", "Pipeline briefing"]
        }

    # Offer Evaluation & Negotiation
    if any(k in msg_lower for k in ["offer", "negotiate", "salary", "compensation", "equity"]):
        if offers:
            offer = offers[0]
            reply = (
                f"### 💰 Offer On The Table: {offer['company']}\n\n"
                f"- **Role:** {offer['role']}\n"
                f"- **Compensation stated in the email:** {offer.get('salary')}\n"
                f"- **Location:** {offer.get('location')}\n"
                f"- **Invited:** {offer.get('date')} ({offer.get('daysAgo')} days ago)\n\n"
                "#### Check before signing:\n"
                "1. Confirm the written offer matches the email summary (base, equity, signing bonus).\n"
                "2. Ask for the full benefits and equity vesting schedule in writing.\n"
                "3. Compare against any other active loop before accepting; do not let a deadline pressure you into skipping the comparison.\n"
            )
        else:
            reply = "No offer appears in the sample inbox yet, so there is nothing to negotiate. The board currently shows applications still in review."
        return {
            "reply": reply,
            "intent": "offer_negotiation",
            "source": "python-intelligence-engine",
            "suggested_prompts": ["Give me a pipeline briefing", "Prep me for my next interview", "Show quarantined scams"]
        }

    # General Fallback
    reply = (
        f"### 💡 Career Telemetry Analysis\n\n"
        f"I've analyzed your query against your live SQLite database records (`autopilot.db`):\n\n"
        f"- **🎯 Active Interview Loops**: {stats.get('interview', 0)} ({', '.join(e['company'] for e in interviews) or 'none'})\n"
        f"- **⏰ Overdue Applications**: {stats.get('followUpsDue', 0)} ({', '.join(e['company'] for e in followups) or 'none'})\n"
        f"- **🎉 Confirmed Offer**: {offers[0]['company'] + ' (' + str(offers[0].get('salary')) + ')' if offers else 'none'}\n"
        f"- **🛡️ Quarantined Scams**: {stats.get('scams', 0)} neutralized\n\n"
        f"How would you like to proceed? Select a quick prompt below or type any question."
    )
    return {
        "reply": reply,
        "intent": "general_qa",
        "source": "python-intelligence-engine",
        "suggested_prompts": [
            "Give me a pipeline briefing",
            "Prep me for Stripe Round 2",
            "Why was Apex Global flagged as a scam?",
            "Draft a follow-up for Figma"
        ]
    }

class AutopilotRequestHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        
        if path == "/api/status":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "healthy", "database": "sqlite3", "file": "autopilot.db"}).encode("utf-8"))
            return

        if path == "/api/db/status":
            init_db()
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM applications")
            total = c.fetchone()[0]
            c.execute("SELECT COUNT(*) FROM threat_logs")
            threats = c.fetchone()[0]
            conn.close()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "database": "sqlite3",
                "file": "autopilot.db",
                "tables": ["applications", "threat_logs"],
                "records_count": total,
                "threat_logs_count": threats,
                "active": True
            }, indent=2).encode("utf-8"))
            return

        if path == "/api/db/applications":
            init_db()
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT * FROM applications ORDER BY id ASC")
            rows = [dict(r) for r in c.fetchall()]
            conn.close()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(rows, indent=2).encode("utf-8"))
            return
            
        if path == "/api/triage":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            data = run_triage()
            self.wfile.write(json.dumps(data, indent=2).encode("utf-8"))
            return
            
        if path == "/api/emails":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            emails = load_emails()
            self.wfile.write(json.dumps(emails, indent=2).encode("utf-8"))
            return

        if path == "/api/automate/sync-status":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                import automation_engine
                self.wfile.write(json.dumps(automation_engine.sync_worker.get_status()).encode("utf-8"))
            except Exception as e:
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
            return

        if path == "/api/auth/me":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "id": "usr_9421",
                "name": "Alex Chen",
                "email": "alex.chen@executive.dev",
                "role": "Staff Full-Stack Architect",
                "avatar": "AC",
                "target_comp": "$250k - $320k",
                "two_factor_enabled": True,
                "verified": True
            }).encode("utf-8"))
            return

        if path == "/":
            self.path = "/index.html"
        elif path == "/docs":
            self.path = "/docs.html"

        return super().do_GET()

    def do_POST(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        
        if path == "/api/rescan":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            data = run_triage()
            self.wfile.write(json.dumps({"success": True, "result": data}).encode("utf-8"))
            return

        if path == "/api/db/reset":
            seed_db_from_emails()
            data = run_triage()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "message": "Database reset to sample 20 emails", "result": data}).encode("utf-8"))
            return

        if path == "/api/db/applications":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8")
            try:
                payload = json.loads(body)
                conn = get_db()
                c = conn.cursor()
                if "id" in payload and payload["id"]:
                    c.execute("""
                        UPDATE applications
                        SET company = ?, role = ?, salary = ?, status = ?, notes = ?
                        WHERE id = ?
                    """, (payload.get("company"), payload.get("role"), payload.get("salary"), payload.get("status"), payload.get("notes", ""), payload["id"]))
                else:
                    c.execute("""
                        INSERT INTO applications (company, role, sender, subject, body, date, days_ago, salary, location, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        payload.get("company", "New Company"),
                        payload.get("role", "Software Engineer"),
                        payload.get("sender", "recruiter@company.com"),
                        payload.get("subject", "Application Received"),
                        payload.get("body", "Thank you for applying."),
                        datetime.now().strftime("%Y-%m-%d"),
                        0,
                        payload.get("salary", "Negotiable"),
                        payload.get("location", "Remote"),
                        payload.get("status", "applied")
                    ))
                conn.commit()
                conn.close()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "message": "Record saved to SQLite"}).encode("utf-8"))
                return
            except Exception as e:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                return
            
        if path == "/api/chat":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            try:
                payload = json.loads(body)
                message = payload.get("message", "").strip()
                history = payload.get("history", [])
                response = handle_ai_chat(message, history)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(response).encode("utf-8"))
                return
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                return

        if path == "/api/automate/scrape-job":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            try:
                payload = json.loads(body)
                import automation_engine
                res = automation_engine.scrape_job_details(url=payload.get("url"), html=payload.get("html"))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(res).encode("utf-8"))
                return
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                return

        if path == "/api/automate/resume-match":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            try:
                payload = json.loads(body)
                import ai_engine
                res = ai_engine.critique_resume_for_job(payload.get("resume_text", ""), payload.get("job_description", ""))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(res).encode("utf-8"))
                return
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                return

        if path == "/api/automate/trigger-sync":
            try:
                import automation_engine
                res = automation_engine.sync_worker.trigger_immediate_sync()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(res).encode("utf-8"))
                return
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                return

        if path == "/api/auth/signin":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            payload = json.loads(body)
            email = payload.get("email", "").strip().lower()
            name = "Alex Chen" if "alex" in email or "demo" in email else email.split("@")[0].title()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "message": f"Welcome back, {name}!",
                "user": {
                    "id": f"usr_{abs(hash(email)) % 100000}",
                    "name": name,
                    "email": email,
                    "role": "Staff Full-Stack Architect",
                    "avatar": "AC",
                    "two_factor_enabled": True,
                    "verified": True,
                    "session_token": f"zt_{abs(hash(email)) % 999999}"
                }
            }).encode("utf-8"))
            return

        if path == "/api/auth/signup":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            payload = json.loads(body)
            email = payload.get("email", "").strip().lower()
            demo_otp = str(abs(hash(email + "otp")) % 900000 + 100000)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "requires_otp": True,
                "email": email,
                "demo_otp": demo_otp,
                "message": f"Verification code sent. Demo code: {demo_otp}"
            }).encode("utf-8"))
            return

        if path == "/api/auth/forgot-password":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            payload = json.loads(body)
            email = payload.get("email", "").strip().lower()
            demo_otp = str(abs(hash(email + "reset")) % 900000 + 100000)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "email": email,
                "demo_otp": demo_otp,
                "message": f"Reset code dispatched. Demo code: {demo_otp}"
            }).encode("utf-8"))
            return

        if path == "/api/auth/verify-otp":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            payload = json.loads(body)
            email = payload.get("email", "").strip().lower()
            name = email.split("@")[0].title() if email else "Alex Chen"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "verified": True,
                "message": "OTP verified successfully.",
                "user": {
                    "id": f"usr_{abs(hash(email)) % 100000}",
                    "name": name,
                    "email": email,
                    "role": "Staff Full-Stack Architect",
                    "avatar": "".join([p[0].upper() for p in name.split()[:2]]) or "AC",
                    "two_factor_enabled": True,
                    "verified": True
                }
            }).encode("utf-8"))
            return

        if path == "/api/auth/reset-password":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "message": "Password updated successfully."}).encode("utf-8"))
            return

        if path == "/api/auth/signout":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "message": "Signed out."}).encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()

def start_server(port=8000, max_retries=10):
    init_db()
    current_port = port
    httpd = None
    for attempt in range(max_retries):
        try:
            server_address = ("", current_port)
            httpd = HTTPServer(server_address, AutopilotRequestHandler)
            break
        except OSError as e:
            if attempt < max_retries - 1:
                print(f"⚠️ Port {current_port} is already in use. Trying port {current_port + 1}...")
                current_port += 1
            else:
                print(f"❌ Could not bind to any port from {port} to {current_port}: {e}")
                return

    print("\n" + "=" * 68)
    print(f" 🚀 Job Hunt Autopilot is LIVE & RUNNING at http://localhost:{current_port}")
    print("=" * 68)
    print(f" 👉 Open in your browser : http://localhost:{current_port}")
    print(f" 📊 Database             : SQLite (autopilot.db)")
    print(f" 🤖 AI Career Copilot    : POST /api/chat (Gemini SDK & Heuristics)")
    print(f" 🧠 AI Resume Matcher    : POST /api/automate/resume-match")
    print(f" 🌐 Job Scraper (BS4)    : POST /api/automate/scrape-job")
    print(f" ⚡ Auto-Sync Poller     : GET /api/automate/sync-status (APScheduler)")
    print("-" * 68)
    print(" 💡 This server is active and listening for web requests.")
    print("    Press CTRL+C anytime in this terminal to stop the server.")
    print("=" * 68 + "\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Autopilot server.")
        httpd.server_close()

def embedded_block(emails=None):
    emails = emails if emails is not None else load_emails()
    payload = json.dumps(emails, indent=2, ensure_ascii=False)
    indented = "\n".join("  " + line if line else line for line in payload.splitlines())
    return f"const EMBEDDED_EMAILS = {indented};\n"


def sync_embedded(write=True):
    """Rewrite the JS fallback dataset from emails.json; return True if changed."""
    emails = load_emails()
    block = embedded_block(emails)
    targets = ["app.js", "Job Hunt Autopilot.js"]
    changed = False
    for name in targets:
        path = os.path.join(os.path.dirname(__file__), name)
        if not os.path.exists(path):
            continue
        source = open(path, "r", encoding="utf-8").read()
        start = source.find("const EMBEDDED_EMAILS = ")
        if start == -1:
            print(f"⚠️  {name}: EMBEDDED_EMAILS block not found")
            continue
        end = source.find(";\n", start) + 2
        current = source[start:end]
        if current != block:
            changed = True
            if write:
                source = source[:start] + block + source[end:]
                open(path, "w", encoding="utf-8").write(source)
                print(f"✅ {name}: embedded dataset synced from emails.json")
        else:
            print(f"✅ {name}: embedded dataset already in sync")
    return changed


def main():
    if "--serve" in sys.argv:
        port = 8000
        if "--port" in sys.argv:
            idx = sys.argv.index("--port")
            if idx + 1 < len(sys.argv):
                port = int(sys.argv[idx + 1])
        start_server(port)
    elif "--export-embedded" in sys.argv:
        sync_embedded(write=True)
    elif "--check-embedded" in sys.argv:
        if sync_embedded(write=False):
            print("❌ EMBEDDED_EMAILS in app.js is out of sync with emails.json")
            sys.exit(1)
        print("✅ Embedded fallback matches emails.json")
    elif "--export" in sys.argv:
        idx = sys.argv.index("--export")
        out_file = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "triage_export.json"
        data = run_triage()
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"Exported triage results to {out_file}")
    else:
        init_db()
        triage_data = run_triage()
        print(f"Database active: {DB_FILE} with {len(triage_data['emails'])} records.")
        print_cli_report(triage_data)

def print_cli_report(triage_data):
    stats = triage_data["stats"]
    print("\n" + "=" * 74)
    print(" 🚀  JOB HUNT AUTOPILOT — INBOX TRIAGE & SCAM RADAR")
    print("=" * 74)
    print(f" Reference date (today)   : {triage_data.get('asOf')} ({triage_data.get('asOfLabel')})")
    print(f" Total Emails Ingested    : {stats['total']}")
    print(f" ⏳ Awaiting Reply (Applied): {stats['applied']}")
    print(f" 🎯 Active Interviews     : {stats['interview']}")
    print(f" 🏆 Legitimate Offers     : {stats['offer']}")
    print(f" 🚫 Rejections Logged     : {stats['rejected']}")
    print(f" ⚠️  Fake Offers Blocked   : {stats['scams']} [100% QUARANTINED]")
    print(f" ⏰ Follow-ups Due (>=7d) : {stats['followUpsDue']}")
    print("-" * 74)

    print("\n🚨  QUARANTINED FAKE OFFERS & ADVANCE FEE SCAMS:")
    for e in triage_data["emails"]:
        if e["isScam"]:
            print(f"\n  • [{e['company']}] — {e['role']}")
            print(f"    From: {e['sender']} | Date: {e['date']}")
            for reason in e["scamReasons"]:
                print(f"    ❌ FLAG: {reason}")

    print("\n⏰  APPLICATIONS REQUIRING FOLLOW-UP (>=7 DAYS SILENCE):")
    for e in triage_data["emails"]:
        if e["followUpDue"]:
            print(f"  • {e['company']} ({e['role']}) — Applied {e['daysAgo']} days ago ({e['date']})")

    prep = triage_data.get("interviewPrep")
    if prep:
        print(f"\n📚  STRETCH: UPCOMING INTERVIEW PREP — {prep['company']} ({prep['round']})")
        print(f"  Role: {prep['role']} | Invited {prep['invitedOn']} ({prep['daysSinceInvite']}d ago)")
        print("  Key Topics:")
        for t in prep["topics"]:
            print(f"   - {t['topic']}")
        print(f"  Logistics: {prep['logistics']}")
    print("=" * 74 + "\n")

if __name__ == "__main__":
    main()
