# Notes for Claude

## Language
- The owner may write in Hindi (Devanagari), English or a mix of the two.
- Always reply in **Hinglish**: Hindi and English mixed, written in Roman (English) letters,
  e.g. "Fix ho gaya, ab Settings → Update now dabaiye."
- The app itself (buttons, labels, messages) stays in English.
- The owner doesn't code: explain things simply, without technical jargon.
- In chat, use the 😊 emoji instead of 🙂.

## Getting changes into the app
- The app's **Update app** button only takes new versions from `main` (see `backend/updater.py`).
- The owner wants every finished change in the app: once the build and tests pass, push the branch,
  open the PR and **merge it into `main` yourself**, without asking first.
- Use the REST API (`gh api repos/StockBook07/stockbook/pulls ...`, then
  `gh api -X PUT repos/StockBook07/stockbook/pulls/<n>/merge -f merge_method=merge`).
- If the merge is blocked, give the owner the PR link with simple steps:
  open it → Merge pull request → Confirm merge → press Update app.

## Features list (Settings → Features, the public /features page and the brochure PDF)
- It all comes from `backend/app_features.json`. Whenever you add a feature a shop owner would care about,
  add it there in the right group (short title + one simple line, plain English), mark it `"new": true`,
  take `"new"` off items older than about a month, and change `"updated"`. Skip small fixes and settings tweaks.
