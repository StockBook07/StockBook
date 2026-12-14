# Stockbook — Commercial Readiness

Audit date: 2026-12-14 · All prices and limits below are **experiments to be set from Stockbook Master**, not fixed decisions. Nothing here is legal or tax advice.

## Verdict

| Stage | Ready? | What blocks it |
|---|---|---|
| Free pilot with 5–20 known shops | **Yes, after the P0 batch** | REL-01/02 (test gate), SEC-07 + DAT-01 (offline entries), DAT-02 (accounts backup) |
| Charging money | **No** | COM-01 plan limits, COM-03 payments + GST invoice, PRV-01/02/03 (privacy text, terms acceptance, data-processing statement), SEC-01 (password viewing), SEC-03 (Master two-step login), REL-04 (staging) |
| Public launch / Play Store | No | All of the above + Play Store data-safety form matching the privacy page, support process, trademark decision ("STOCK BOOK" is registered by another firm in classes 9 and 42; the search showed them valid until 05/10/2026 — that date has passed, so check on ipindia whether they were renewed) |

## Plan proposal (experiment)

Principles: a **permanent Free plan** that is genuinely useful every day; security, backups and data export in **every** plan; no intrusive ads; legal registers never behind a paywall; paid plans sell time saved, not safety.

| | **Free** | **Plus** ₹149/month or ₹1,499/year | **Pro** ₹299/month or ₹2,999/year |
|---|---|---|---|
| Shortlist, voice, search, scan, paste list | ✔ | ✔ | ✔ |
| Supplier board, WhatsApp/PDF orders, returns | ✔ | ✔ | ✔ |
| Works offline, undo, history | ✔ | ✔ | ✔ |
| Schedule H1 register, expiry alerts | ✔ (legal/safety) | ✔ | ✔ |
| Staff logins | up to 3 | up to 10 | unlimited |
| Daily backup, backup download, full data export | ✔ | ✔ | ✔ |
| Customers, refill reminders, credit book | — | ✔ | ✔ |
| Supplier links, best rate memory, lost sales, dues | — | ✔ | ✔ |
| Marg/Busy import | — | ✔ | ✔ |
| Notebook photo to list (AI) | — | 100 photos/month | 500 photos/month |
| Two-way Tally, desk mode | — | — | ✔ |
| Support | Help page + WhatsApp | WhatsApp | WhatsApp, same-day |

**Business plan** (several branches, central reports): deferred until at least 10 paying Pro shops ask for it (P3).

Trial: instead of the current "30 days then paused", every new shop is **Free forever** and may switch on a **30-day Pro trial** once (COM-02). When a paid plan lapses, the shop drops to Free — **its data is never locked or deleted** for non-payment; it can always read, export and back up.

## Operating costs (current setup)

| Item | Cost today | Risk / note |
|---|---|---|
| Server: Oracle Cloud Always Free VM | ₹0 | Free tier can reclaim idle machines and has no support; single server = single point of failure. Budget for a paid VM (≈ ₹800–1,500/month, assumption) before 50+ shops |
| Address: DuckDNS + Caddy HTTPS | ₹0 | Free subdomain looks less trustworthy; an own domain ≈ ₹800–1,000/year (assumption) |
| GitHub private repo + Actions | ₹0 at current use | Actions minutes are limited on private repos; APK builds use most |
| Gemini (notebook photos) | Pay per use | Assumption to verify on Google's price page: roughly ₹0.1–0.5 per photo with a Flash model. 500 photos ≈ ₹50–250/month → keep Pro at ≤ 500 photos; Free gets none |
| Email codes (SMTP, Gmail) | ₹0 | Gmail sending limits (~500/day); move to a transactional mail service if sign-ups grow |
| Gmail backup storage | ₹0 up to 15 GB | Photos fill it; add encrypted object storage later (SEC-05) |
| Play Store developer account | one-time ≈ US$25 | Only if publishing there |
| Payment gateway (when added) | ~2% per payment (assumption) | UPI links via Razorpay/Cashfree or a static UPI QR + manual "mark paid" in Master to start |
| Owner's support time | The real cost | Feedback inbox (branch) + Help page reduce it |

At ₹149–299/month, ~10 paying shops cover a paid server, domain and AI use with margin.

## Launch checklist

| ID | Pri | Item |
|---|---|---|
| COM-01 | P1 | Plan limits enforced on the server, set per shop in Master (with "experiment" values editable) |
| COM-02 | P1 | Free forever + one-time Pro trial; lapse → Free, never lock data |
| COM-03 | P1 | Payment (UPI link/QR), automatic `paid_until`, GST invoice PDF (GST registration needed above the threshold — check with a CA) |
| COM-04 | P2 | Master: usage per shop (last active, entries/week, photos used) |
| COM-05 | P2 | Master: announcements to shops (new version, downtime) |
| COM-06 | P2 | Referral: "invite a pharmacist" gives one free month |
| PRV-01/02/03 | P1 | Privacy page (Gemini), terms acceptance with version, data-processing statement |
| COM-07 | P1 | Business details for invoices and the Terms (legal name, address, GST if any) — **to be provided by the owner; not invented here** |
| COM-08 | P1 | Trademark: pick a name that is not "STOCK BOOK", or check on ipindia whether the other firm renewed after 05/10/2026 and get a trademark agent's advice |
| OPS-01 | P2 | Uptime and disk alerts; written support hours |

## What helps sell (from the code, already built)
Two-minute start, Hindi and voice, works offline, WhatsApp orders, Tally two-way link, H1 register, undo instead of "are you sure", automatic backups, every phone visible and removable. These are genuine daily-use strengths; the paid plans should lean on time saved (supplier board, links, Tally, notebook photo).
