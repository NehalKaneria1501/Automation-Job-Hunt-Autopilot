# 🚀 Job Hunt Autopilot — Executive Career Cockpit & AI Copilot

[![Deploy static content to Pages](https://github.com/NehalKaneria1501/Automation-Job-Hunt-Autopilot/actions/workflows/deploy.yml/badge.svg)](https://github.com/NehalKaneria1501/Automation-Job-Hunt-Autopilot/actions/workflows/deploy.yml)
[![Firebase](https://img.shields.io/badge/Firebase-AI%20Logic%20%7C%20Firestore-FFCA28?logo=firebase&logoColor=black)](https://console.firebase.google.com/project/job-hunt-autopilot-16ebb/overview)
[![Razorpay](https://img.shields.io/badge/Razorpay-Payment%20Gateway-02042B?logo=razorpay&logoColor=blue)](https://razorpay.com)
[![DocuSign](https://img.shields.io/badge/DocuSign-Offer%20Signing-21409A?logo=docusign&logoColor=white)](https://docusign.com)
[![Chrome DevTools](https://img.shields.io/badge/Chrome%20DevTools-MCP%20AI-4285F4?logo=google-chrome&logoColor=white)](https://developer.chrome.com/docs/devtools)

An enterprise-grade autonomous inbound email triage, security quarantine, and executive career accelerator cockpit designed for senior engineering talent, tech leads, and candidates navigating career transitions.

🌐 **Live Production App:** [https://nehalkaneria1501.github.io/Automation-Job-Hunt-Autopilot/](https://nehalkaneria1501.github.io/Automation-Job-Hunt-Autopilot/)

---

## 🌟 Core Architecture & Capabilities

```mermaid
graph TD
    A[Inbound Job Leads & Emails] --> B[Job Hunt Autopilot Engine]
    B --> C[4-Column Live Kanban Board]
    B --> D[Scam Quarantine Radar]
    B --> E[Autonomous 7-Day Follow-Up Queue]
    B --> F[Firebase AI Logic Copilot]
    B --> G[DocuSign Offer Digital Signing]
    B --> H[Razorpay Payment Gateway]
    F --> I[(Cloud Firestore)]
    H --> I
    G --> I
    I --> J[Analytics & Stream G-5B8CWW4EQB]
```

### 1. 🤖 Firebase AI Logic Career Copilot (Gemini Models)
- Integrated directly via the Google Firebase Web SDK for project `job-hunt-autopilot-16ebb`.
- Model: `gemini-1.5-flash` / `gemini-2.5-flash` client-side inference.
- Provides real-time guidance on systems design, Stripe Round 2 idempotency scaling loops, Datadog $300k TC compensation counters, and scam offer audits.
- Multi-tier resilience: Firebase AI Logic SDK ➔ Local Python FastAPI backend ➔ Zero-latency domain-grounded intelligence.

### 2. 🗄️ Cloud Firestore Real-Time Database (62 Live Documents)
Populated and synchronized across 10 structured collections:
- `companies` (18 top-tier product & fintech enterprises: Google, Stripe, Meta, Netflix, etc.)
- `hr_recruiters` (6 verified technical talent partners)
- `dsa_problems` (curated FAANG problems with interactive Python 3.12 & Node.js code tabs)
- `courses` (Scaler, Apna College, Edureka, Intellipaat, CodeWithHarry masterclasses)
- `interview_notes` (DSA 75 Cheat Sheet, HLD Blueprints, STAR behavioral models)
- `mentors` (1:1 mock interview staff mentors)
- `sdlc_stages` (6-phase end-to-end SDLC lifecycle)
- `ai_radar_logs` (AI scam forensic logs & MCP agentic intelligence)
- `maps_centers` (Offline learning & exam centers across 6 global hubs)
- `users` (Verified zero-trust candidate telemetry for Alex Chen)

### 3. 💳 Razorpay Payment Gateway Integration
- Active Key ID: `rzp_test_xeVAJ5Jg2C932Q`
- 1-Click checkout for:
  - Premium course & masterclass enrollments
  - High-yield interview notes subscription passes
  - VIP Executive & Pro Hunter annual memberships
- Complete Firebase E-Commerce tracking: `begin_checkout` ➔ `add_payment_info` ➔ `purchase`.
- Records completed transactions directly to Firestore collection `orders/{paymentId}`.

### 4. ✍️ DocuSign Digital Offer Signing Engine
- Legitimate job offers (e.g. Notion Labs $390,000 TC, Stripe $340,000 OTE) include a formal **DocuSign Envelope Verification** workflow (`docusign_env_94218734`).
- Interactive signature pad (Canvas draw or 1-Click cryptographic font adoption).
- SHA-256 certificate verification seal with tamper-evident audit trail.
- Synchronizes executed contract agreements to Cloud Firestore (`offer_contracts`).

### 5. 🛡️ Scam Quarantine Radar (Zero Compromise Mode)
Identifies and isolates fraudulent recruitment vectors before identity or financial damage occurs:
- **Advance Fee Scams**: Flagging demands for upfront equipment, training, or deposit fees.
- **Free-Mail Impersonators**: Detecting `@gmail.com`, `@rediffmail.com`, or `@outlook.com` spoofing corporate HR.
- **Premature KYC Harvesting**: Halting unauthorized requests for government IDs (Aadhaar, PAN, SSN) before technical screening.

### 6. 🛠️ Chrome DevTools AI & MCP Integration
- Chrome DevTools Model Context Protocol (MCP) bridge for browser telemetry.
- Real-time logging of console exceptions, network requests (Firebase, Razorpay, Gemini), and Core Web Vitals (LCP, FID, CLS).

---

## 🧪 The 20-Email Demo (what the app actually proves)

The demo replays a fixed sample inbox (`emails.json`, 20 messages) and derives
every board state from the email text and dates. Nothing is pre-baked into the
board columns.

- **Reference "today"**: the newest email in the sample inbox (currently
  **2026-11-02**). Override it with `JOBHUNT_TODAY=YYYY-MM-DD` to evaluate the
  same inbox against a real calendar day.
- **Tracker board**: one card per non-scam email in applied / interview /
  offer / rejected.
- **Scam radar**: red cards with the matched words and one of the three rule
  families — advance fee, free-mail corporate spoofing, or Aadhaar/PAN
  harvesting before an interview.
- **Follow-ups**: applications still in `applied` with **7 or more days of
  silence** (date difference, not a stored counter) get a pre-written nudge.
- **Interview prep**: generated for the most advanced round in the inbox
  (currently Stripe, Round 2) from that email's own topic words.

Run the engine and inspect the output without a browser:

```bash
python autopilot.py                 # prints the triage report
python autopilot.py --serve --port 8000
python autopilot.py --check-embedded # fails if app.js drifts from emails.json
```

`app.js` carries an embedded copy of the inbox for offline/static hosting.
After editing `emails.json`, refresh it with
`python autopilot.py --export-embedded` (the static build also fetches
`emails.json` directly, so the two cannot silently disagree).

## 🏃 Getting Started & Local Development

### Prerequisites
- Node.js 18+ or Python 3.10+
- Modern Web Browser (Chrome, Edge, Firefox, Safari)

### Run with Local Python Server
```bash
python autopilot.py --serve --port 8000
```
Open [http://localhost:8000](http://localhost:8000) in your browser.

### Deploy to Firebase
To deploy using the free Spark plan (no credit card required):
```bash
firebase deploy --only hosting,firestore
```

---

## 🔒 Security & Privacy
- **Zero-Trust Candidate Verification**: Session token secured via cryptographic authentication.
- **Content Security Policy (CSP)**: Hardened headers configured in `netlify.toml` and `index.html`.
- **E-Commerce Encryption**: 256-bit SSL encrypted checkout powered by Razorpay.

---

## 📄 License
MIT License. Created by [Nehal Kaneria](https://github.com/NehalKaneria1501).
