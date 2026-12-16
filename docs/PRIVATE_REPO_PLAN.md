# Plan: making the GitHub repository private (not done — needs the owner's decision)

Written 2026-12-14. **Nothing here has been changed.** The repository `StockBook07/stockbook` is public today.
Changing visibility, deleting branches or rewriting history needs the owner's explicit approval.

## What depends on the repository today

| Piece | How it uses GitHub now | If the repository becomes private |
|---|---|---|
| Live server updates (`backend/updater.py`) | `git fetch` of `main` (later `release/stable`). It uses the server's own **deploy key** (SSH) when one is added; otherwise plain `origin` (works only while public). | Works **only if** the server's deploy key is added (Master → Updates shows the public half and the "add key" link). Add and test it **before** switching. The private half stays on the server. |
| `tell-server.yml` | GitHub Actions calls `POST /api/system/new-version` on the server. | Unchanged. |
| Stockbook phone app updates (`AppUpdater.java`) | Asks the Stockbook server first (`/api/app/…`, the server's own copy); GitHub release `apk-latest` is the fallback. | Server copy keeps working. The GitHub fallback stops (private release files need a login). Phones on very old app versions that only know GitHub would stop getting updates — check on one phone of each kind that the installed app version asks the server first (the current code does; confirm the version phones actually have before switching). |
| Server's copy of the app (`backend/upkeep.py`) | Fetches branch `apk-files` / `apk-files-beta` with the same deploy key. | Works with the deploy key. |
| Stockbook Master app | Same updater, file `StockbookMaster.apk` / `master-version.json`. | Same as the Stockbook app. |
| Health check (`backend/monitor.py`) | Checks the GitHub `apk-latest` files only when the server has no copy. | Already written not to raise a false alarm when the repository is private. |
| Tally connector updates | Served by the Stockbook server (`/api/tally/agent-script`) with the shop's Tally key; only an owner-approved version (see `TALLY_ENRICHMENT.md`). | Unchanged. First installation: the `Tally-Export` folder must be given to shops another way (a zip from the owner, or a download added to the server later) instead of the GitHub download. |
| README / SETUP docs download links | Point to GitHub releases. | Links stop working for the public; replace them with the server's own copy (`https://<server>/api/app/Stockbook.apk`, already used by the app). |
| Website `/features` and the brochure | Served by the Stockbook server from `backend/app_features.json`. | Unchanged. |
| Automated builds (`ci.yml`, `android-apk.yml`, `release.yml`, `publish-android.yml`) | Run on GitHub Actions. | Keep working, but private repositories have a monthly limit of free Actions minutes; public ones do not. Check the current numbers on GitHub's pricing page before switching, and watch usage in the first month. |
| Branch protection / rulesets (runbook section 2) | Some protections are free only on public repositories for personal accounts. | Check GitHub's current plan details; on a free personal account the owner may lose some protections when private. The `Release` workflow's own checks (owner-only, required checks) still apply. |
| Developer access | Anyone can read; only collaborators can write. | Only invited collaborators can read. Claude's access goes through the Claude GitHub App, which must stay installed on the repository. |

## What going private does NOT do

- It does **not** remove copies already made: forks, clones, downloads, search engine and archive copies, or
  packages and APKs already given out. Anything that was ever public (including old commits) must be treated as
  already seen by others.
- It does not change any secret. If a secret was ever committed (the earlier secret scan found none in the current
  tree; history is scanned by gitleaks in CI), the only fix is to **change that secret**, not to hide the repository.

## Things to check in the public repository now (read-only review)

- Security write-ups (`docs/STOCKBOOK_SECURITY_AUDIT.md`, parts of the runbook) describe weaknesses and how they are
  fixed. Keep them factual and do not add exploit details for anything not yet fixed; move very sensitive notes to a
  private place (not this repository) until the fix is released.
- The live server address appears in the code (`Settings.jsx`, `tell-server.yml`). That is expected for an app; the
  server must not rely on its address being secret.
- No passwords, keys or `.env` values are in the repository (CI secret scan). Keep it that way.

## Safer order, if the owner decides to go private

1. Add the server's deploy key on GitHub (Master → Updates) and confirm Master → Updates can check for updates.
2. Confirm the server has its own copy of the phone apps (Master → Server: "Phone app updates" ok).
3. Make a release tag of the current live version (runbook section 2), so there is a named way back.
4. Replace README/SETUP download links with the server's own copy (`/api/app/Stockbook.apk`); give shops the Tally-Export folder from
   the server or as a zip.
5. Switch to private (owner, GitHub → Settings → General → Danger zone). Then check: Master → Updates works,
   a phone gets "you're up to date", Actions runs on the next push, Release still works.
6. If anything fails: switch back to public (the owner can), fix, try again.

Alternatives if private is not wanted yet: keep the repository public but keep business-sensitive documents out of
it; or keep a private copy for development and publish only release snapshots.

## Batch 4 review (16 Dec 2026, read-only; nothing changed)

What could be read from here:

| Item | Found |
|---|---|
| Visibility | public |
| Branch protection on `main` | none |
| Rulesets | none |
| Workflow permissions | `ci.yml` read-only, `tell-server.yml` none, `android-apk.yml` write (it publishes the app files) |
| Phone app (APK) builds | only on a push to `main` that changes `android/`, so only after an approved merge |
| Collaborators, deploy keys, Actions settings, repository secrets | **not readable from this session**: the owner checks them (steps below) |

New in Batch 4 (on branch, not live): **Controlled release**. Stockbook Master can approve one exact version
(full commit id, Master password + 2-step code). While it is on, the server only puts in that version, even if
something else reaches `main`. It is off by default. Turning it on is the owner's decision. Until then the
protection is: nothing is merged into `main` without the owner's written approval.

### Owner steps on GitHub (free, about 10 minutes; nothing is bought)

1. **Protect `main`.** Repository → Settings → Rules → Rulesets → New branch ruleset. Name: `main`.
   - Enforcement: Active.
   - Target: Default branch.
   - Tick:
     - Restrict deletions;
     - Block force pushes;
     - Require a pull request before merging;
     - Require status checks to pass: Backend tests, Python 3.9 start, Frontend build and tests, Secret scan.
   - Save.
2. **Who can write.** Settings → Collaborators. Only people you know should be there. Remove anyone you don't.
3. **Workflow permissions.** Settings → Actions → General → Workflow permissions: choose **Read repository
   contents**. The app-build workflow asks for its own write permission, so it keeps working.
4. **Deploy keys.** Settings → Deploy keys. Only the server's own key should be there, marked **Read-only**.
5. **Secrets.** Settings → Secrets and variables → Actions. Expected: the app signing key only. Never paste
   these values anywhere else.

Then tell Claude "GitHub steps done". The next merge will show whether the rules work. Private visibility is
a separate decision, using the safer order above.
