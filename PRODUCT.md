# SIFT — Product brief

## Vision

Make “pause and check” the default habit before any UPI payment, QR scan, link tap or code share in India. SIFT gives people and support teams a fast, honest second opinion: here is the evidence, here is what to do next, and here is what we cannot verify.

## The problem

Financial scams in India arrive through everyday channels: SMS, WhatsApp, phone calls and links. They ask for a small “registration fee” for a job, a UPI PIN for a “refund”, an OTP to “complete KYC”, or a click on a shortened link. Victims often sense something is wrong but have no quick way to check the warning signs. Bank and fintech support agents face the same messages at scale and need fast, explainable triage, not a black-box score.

Existing tools are either opaque, slow, or overclaim. SIFT takes the opposite approach: show the evidence, state the limits, and never store the message.

## Who it is for

1. **Everyday users in India** — students, job seekers, first-time UPI users, families — who receive a suspicious message and want a clear answer on a phone in seconds.
2. **Small businesses** — shop owners and office teams who receive fake payment requests, vendor-change messages and invoice links.
3. **Bank and fintech fraud-support teams** — support desks that want an API-first triage layer with structured evidence before a human agent steps in.

## What the product is today (v1.0.0)

- **Web app** at `/`: check a message, a link or a screenshot; get a risk level, evidence-strength label, plain-language reasons, next steps, and limits.
- **Local history and feedback** in the browser (`localStorage`). Nothing is stored on the server.
- **Screenshot text extraction** in the browser with Tesseract OCR; the image is not uploaded.
- **Evidence-first engine**:
  - 6 deterministic scam rules (credential requests, upfront job fees, UPI refund manipulation, account pressure, reward-claim fees, urgency).
  - TF-IDF + Logistic Regression classifier trained on the public UCI SMS Spam Collection. Held-out test accuracy: **99.28%** (spam precision 98.62%, recall 95.97%) on the public SMS spam test set. Real Indian scam messages may differ.
  - Local URL structure parser (shorteners, IP hosts, punycode, embedded credentials, deep subdomains, encoded components). Links are never opened.
- **Partner API v1**: demo API keys stored hashed, single checks, batch endpoint (up to 25 items), rate limits, `/api/meta`, OpenAPI docs at `/docs`.
- **Real product pages**: How it works, For banks, Trust & privacy, FAQ, Contact.
- **Safe reporting guidance** for cybercrime.gov.in and the 1930 helpline, with incident-specific next steps.

## Why SIFT is different

- **Evidence-first, not a score-first black box.** Every result lists the exact rule, link or model signal and the phrase that triggered it.
- **Rules stay authoritative.** A model prediction adds supporting evidence only. Missing model artifacts fall back to rules-only with no fabricated score.
- **Honest claims.** Public SMS results are reported as measured, with their limits. No fake customers, logos, testimonials or “zero transmission” claims.
- **Low data retention by design.** Checks are processed in memory; history lives on the user's device.
- **Built for Indian patterns.** Explicit rules target UPI refund/PIN scams, fake internship fees, KYC/OTP phishing, account pressure and lottery fees — the cases where a generic English spam model alone is weak.

## Market hypothesis (to validate)

India is one of the largest digital payment markets in the world, with UPI used by hundreds of millions of people. Financial fraud through messages and links is a mass-market problem. We see three adoption paths:

1. **Consumer reach** through a free mobile-first web app shared in family, college and workplace groups.
2. **Small-business tooling** through a simple shared check page and awareness material.
3. **B2B API** licensed to banks, NBFCs, payment apps and BPO support desks as a low-cost triage layer.

These are hypotheses. SIFT has no paying customers yet, and we will not claim market size or partnerships we have not verified. Early discovery should measure: how often users check before paying, how often they report, how many support tickets can be deflected to a clear evidence trail, and whether a bank pilot reduces handling time.

## Go-to-market plan

- **Phase 1 — awareness (now):** launch the free web app, publish honest accuracy and limits, share with colleges, WhatsApp groups and small-business networks, and collect feedback on what gets missed.
- **Phase 2 — support-desk pilot:** offer a free 4–6 week API pilot to one bank, NBFC or fintech support team. Measure triage time, escalation accuracy and agent feedback. Do not charge until the pilot shows value.
- **Phase 3 — India-specific dataset:** partner with campus and support teams to collect consented, hand-labeled Indian scam messages (with personal data removed) and publish a small transparent evaluation set. Keep the public SMS number separate.
- **Phase 4 — language coverage:** add Hinglish, Hindi and regional-language rule patterns and a clearly evaluated model, with the same evidence-first display.

## Roadmap

### Shipped in v1.0.0
- Rules engine, trained SMS classifier, URL structure check, evidence trail, confidence label.
- Check message / link / screenshot flows, local history, local feedback, safe reporting guidance.
- Product pages, API v1 with keys and batch endpoint, rate limits, meta endpoint.
- Test suite, coverage, CI workflow, Render config, security notes, contribution guide, MIT license.

### Next 30 days (validate and harden)
- Hand-label a small India-focused scenario set (50–100 messages, consented or synthetic, clearly marked as a pilot set) and publish its limits.
- Add persistent database option (Postgres) for keys and usage counters if pilots need it; keep messages out of storage.
- Add a lightweight team dashboard with usage counts and no message content.
- Improve rule coverage for loan-app harassment, insurance/IRDAI impersonation and fake e-challan links.
- Collect optional local feedback summary export for user-initiated research (no automatic upload).

### 60–90 days (pilot-ready)
- Bank pilot integration guide, webhook-free batch workflow, API key rotation and admin revocation.
- Hindi and Hinglish rule patterns plus browser-language UI.
- Public status page and uptime target for paid pilots.
- Independent review of claims and privacy policy before any paid launch.

## Business model options

- **Free consumer app** with rate-limited checks.
- **Paid API plan** for support desks based on monthly check volume, with audit logs and key management.
- **Small-business plan** with shared team page and awareness reports.
- No ad tracking and no selling of message data.

## Risks and how we handle them

- **False sense of safety:** every result says it is uncertain, lists what cannot be verified, and never calls a message “safe”.
- **Model mismatch with Indian scams:** rules carry explicit Indian scam patterns; the model is labelled as supporting evidence and its evaluation data is disclosed.
- **False positives hurting legitimate senders:** protective advice like “Never share your OTP” is handled carefully and tested; feedback stays local and honest.
- **Privacy trust:** no message storage, no URL opening, no external AI calls, hashed keys, clear privacy page.
- **Single-founder capacity:** keep the stack small (FastAPI + static frontend + SQLite), document every step, and use tests and CI to protect quality.

## Honest status

SIFT is pre-launch. It has a working app, API, tests, CI and deployment config. It has no paying customers, no signed bank partnerships and no measured accuracy on real Indian scam messages yet. The first goal is to deploy, collect real usage feedback and run one honest pilot.
