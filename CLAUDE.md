# Notes for Claude

## Language
- The owner may write in Hindi (Devanagari), English or a mix of the two.
- Always reply in **Hinglish**: Hindi and English mixed, written in Roman (English) letters,
  e.g. "Fix ho gaya, ab Settings → Update now dabaiye."
- The app itself (buttons, labels, messages) stays in English.
- The owner doesn't code: explain things simply, without technical jargon.
- In chat, use the 😊 emoji instead of 🙂.

## Getting changes into the app — owner approval required (since 2026-12-14)
The owner decided on controlled releases. These rules replace the old "merge it yourself" rule.

**Never, without the owner's explicit approval in the conversation for that specific change:**
- merge anything into `main` (no PR merge through the API, no push to `main`);
- move a release branch (`release/stable`, `release/beta`) or run the *Release* workflow;
- run the *Publish Android app* workflow, or push to `apk-files` / `apk-files-beta`, or change the `apk-latest` release;
- deploy to, restart or change the production server, its databases or any shop's data;
- change repository settings, visibility, branch protection, or rewrite Git history (no force-push to shared branches).

**What to do instead:**
- Work on the development branch you were given (commercial-readiness work goes on `commercial-readiness`,
  emergency fixes on a `hotfix/...` branch made from the live version).
- Run the backend tests and the frontend build before every push; report the exact results.
- Push the branch, then tell the owner what is ready and **ask** whether to open a PR / merge. When asking,
  name the change and the target plainly (e.g. "Kya main feedback wala kaam `main` mein merge kar doon?").
- An approval covers only the change it names. "Merge X" does not approve releasing X to shops:
  that is a separate step (see `docs/RUNBOOK_RELEASE_AND_RECOVERY.md`).

**Important until the switch to release branches is done:** the live server still follows `main`
(its updater and the *tell-server* workflow), so a merge into `main` reaches every shop. Treat any merge
into `main` as a production release and never do it without the owner's approval for that exact change.

**How releases will work after the switch:** `main` is the tested integration branch. Servers follow `release/stable`
(or `release/beta` for a test server), never `main`; the owner moves those branches with the *Release*
workflow in GitHub Actions, which refuses a commit whose checks failed. Phone apps reach phones only through
the owner-run *Publish Android app* workflow. Rollback = run *Release* again with the previous version.

Never print secrets (keys, passwords, tokens, `.env` values) in chat, docs or commits; name only where they live.

## Features list (Settings → Features, the public /features page and the brochure PDF)
- It all comes from `backend/app_features.json`. Whenever you add a feature a shop owner would care about,
  add it there in the right group (short title + one simple line, plain English), mark it `"new": true`,
  take `"new"` off items older than about a month, and change `"updated"`. Skip small fixes and settings tweaks.
