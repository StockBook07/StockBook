# Stockbook — Feature Inventory

Audit date: 2026-12-14 · Source of the public feature list: `backend/app_features.json` · Tasks referenced here are tracked in [STOCKBOOK_PROGRESS_TRACKER.md](STOCKBOOK_PROGRESS_TRACKER.md).

## How "verified" is decided

| Level | Meaning |
|---|---|
| **Verified** | An automated test covers it *and* it passed on 2026-12-14 (130/130), or it was driven in a real browser in this session. |
| **Implemented, unverified** | The code is there and is used, but no automated test proves it; it may well work. |
| **Partial** | Some of the promised behaviour is missing. |
| **Broken / risky** | The code does something wrong in a known situation. |

"In use" (shops using it every day) is not something the code can show; that comes from the owner.

## 1. Daily shortlist

| Feature | Level | Evidence |
|---|---|---|
| Note an item (name, qty, company, section) | Verified | test_api, test_edit_and_order_qty, test_quick_wins |
| One search for everything | Verified | test_phase4::test_one_search_for_everything, test_smart_search |
| Spelling-tolerant suggestions | Verified | test_fuzzy_suggest |
| Speak / Hindi voice | Implemented, unverified | Browser speech API; no test (needs a phone) |
| Barcode scan | Verified (backend) | test_barcode_batches; camera part unverified |
| Paste a whole list | Verified | test_bulk_and_update |
| Notebook photo to list (Gemini) | Verified (plan limits, mocked AI) | test_phase5::test_notebook_paid_plans; real Gemini answers unverified |
| No double entries | Verified | test_duplicates, test_merge |
| Urgent items ring | Implemented, unverified | Android `Alerts.java`, `FeedWorker.java`; no test |
| Works without internet | **Broken / risky** | `frontend/src/lib/offlineQueue.js`: entries are not tied to shop/user (SEC-07) and refused entries are dropped silently (DAT-01) |

## 2. Orders to suppliers

| Feature | Level | Evidence |
|---|---|---|
| Supplier-wise board, ordered/pending, carries forward | Verified | test_board_follows_medicine, test_undo_pins, test_phase4 |
| WhatsApp text / PDF order | Verified | test_phase4::test_whatsapp_list_leaves_out_ordered_items, PDF tests |
| Best rate / schemes memory | Verified | test_phase5::test_rates_and_schemes |
| Supplier link (supplier sees own list) | Verified | test_phase5::test_supplier_link — links never expire (SEC-06) |
| Desk mode | Verified | test_desk |

## 3. Returns
Return list, sort later, ready to send, PDF/Word export — **Verified** (test_returns, test_return_pool).

## 4. Customers

| Feature | Level | Evidence |
|---|---|---|
| Customer orders, refill reminders, same-salt substitutes | Verified | test_pharmacy::test_orders_refills_salts_h1_lost_sales |
| Credit book (udhaar) | Verified | test_phase5::test_credit_book |
| Same-salt substitutes — medical safety | **Partial** | Shows alternatives by salt; no warning text that a pharmacist must confirm strength/form before substituting (PRV-05) |

## 5. Reports & records
Lost sales, supplier dues & credit notes, expiry alerts, Schedule H1 register, history with undo — **Verified** (test_pharmacy, test_undo_activity, test_delete_*). H1 register: legal format against the Drugs Rules not reviewed (PRV-06, assumption that columns match).

## 6. Tally, Marg, Busy
Two-way Tally link, Tally push upload, Marg/Busy import — **Verified** (15 Tally tests, test_phase5::test_marg_busy_import). Real Tally versions in the field: unverified.

## 7. Team & safety

| Feature | Level | Evidence |
|---|---|---|
| Staff logins, roles (admin / employee / desk) | Verified | test_api, test_desk |
| See and log out phones | Verified | test_devices, test_sessions_and_history_sync |
| Password viewing by admin | Verified — **to be removed** | test_passwords_view; SEC-01 |
| Automatic backups (local, second drive, Gmail) | Verified | test_backup, test_gmail_imap — not encrypted (SEC-05); `accounts.db` not included (DAT-02) |
| Backup restore keeps shops apart | Verified | test_multishop::test_restore_keeps_shops_apart |
| Auto update from GitHub | Verified | test_auto_update, test_updater_access — but no staging (REL-04) |
| Threat monitor (email alerts) | Verified | test_monitor |
| Help, WhatsApp support | Implemented, unverified | UI only |
| Tell us what you think (feedback to Master) | Verified on branch, **not merged** | test_feedback + browser run in this session |

## 8. Multi-shop server and Stockbook Master

| Feature | Level | Evidence |
|---|---|---|
| Shop sign-up with email code, forgot password | Verified | test_multishop::test_forgot_password, signup tests |
| Shops kept apart | Verified (sampled) | test_multishop::test_shops_are_kept_apart — not every endpoint group (TST-01) |
| Stockbook Master: shops, pause, delete, backups | Verified | test_multishop::test_stockbook_master, test_master_delete_shop |
| Master feedback inbox, brochure contact/reviews | Verified on branch, not merged | test_feedback |
| Plans: trial / active / paused, `paid_until` | **Partial** | Fields exist; no Free/Plus/Pro limits, no payments (COM-01, COM-03) |
| Master two-step login, Master action log | **Missing** | SEC-03 |

## 9. Little things
Phone/tablet/computer (PWA + Android), bigger letters, Hindi, first-day guide, setup checklist, dark mode — Implemented, mostly unverified by tests (UI). Daily quote / shloka / festival greetings / health tip — Verified (test_daily_content).

## Duplicate functionality

| ID | Duplicate | Suggestion |
|---|---|---|
| INV-01 | "Works without internet" listed twice in `app_features.json` (Daily shortlist and Little things) | Keep one |
| INV-02 | `OwnerShops.jsx` (shop-1 admin's shop list from before Master) vs Master → Shops | Once Master is set up the old page only shows "managed in Master"; remove it after all servers have Master (P2) |
| INV-04 | Three backup routes (second drive, Gmail, laptop download) with separate settings | Keep all, but show one "Backups" status in Master (OPS-02) |

## Possibly unnecessary

| ID | Feature | Why question it |
|---|---|---|
| INV-03 | Health tip of the day | Medical-advice content in a stock tool; needs a source and a disclaimer, or switch off by default (P2, see PRV-05) |
| INV-03 | Shloka / festival greetings on PDFs and WhatsApp orders | Pleasant, but printed on business documents to suppliers; make it opt-in (P3) |
| INV-05 | Password viewing | Replaced by reset (SEC-01) |

## Missing essential features (for a paid product)

| ID | Missing | Priority |
|---|---|---|
| COM-01 | Plan limits (Free / Plus / Pro) | P1 |
| COM-03 | Payment + GST invoice | P1 |
| PRV-02 | Terms and privacy acceptance record | P1 |
| SEC-03 | Master two-step login and action log | P1 |
| REL-01 | Automatic tests on every change | P0 |
| DAT-03 | Tested restore procedure | P1 |
| OPS-01 | Server health/disk/backup alerts in Master | P2 |
| COM-04 | Usage per shop (entries/day, last active) in Master | P2 |
| — | Shop's own full data export as Excel (all tables) | Assumption: partly covered by list exports and backup download; confirm (P2) |
