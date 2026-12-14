# Test server (staging) for Stockbook, Stockbook Master and the Tally connector

Written 2026-12-14 (Prompt 2.4). **Not set up yet** — it needs the owner to create the server (step 1); no paid
service is used and nothing here touches the live server.

## Options compared

| Option | Cost per month | Safety (separation from live) | Good for | Verdict |
|---|---|---|---|---|
| **A. A second Oracle Cloud "Always Free" server** (same free account as the live one) | **₹0** while it stays inside Oracle's Always Free limits (2 × VM.Standard.E2.1.Micro, or Ampere A1 up to the free total) — check the instance shows *Always Free eligible* before creating | Separate machine, separate disk, separate address, separate logins; a mistake on it cannot reach live files | Everything: website, Stockbook Master, phones (APK pointed at it by hand), the Tally connector over the internet | **Recommended** |
| B. A second copy on the live server (other folder, other address) | ₹0 | Same machine and memory as the live shops (the live server may have only 1 GB); a wrong command or a full disk affects live shops | — | Not recommended |
| C. On the owner's Windows laptop or Tally computer (`1-Setup.bat`) | ₹0 | Separate, but no https, no phone access, and the Windows version starts from `main` | A quick look only | Only if A is not possible |
| D. A paid small server (any provider) | about ₹400–900 | Separate | Same as A | Only if Oracle refuses a second free server; **needs the owner's approval first** |

Oracle may reclaim an Always Free server that is almost idle for a long time; for a test server that is fine
(it is rebuilt with the same script). Oracle asks for no extra payment for Always Free items, but the owner should
look at **Billing → Cost analysis** once after creating it to confirm ₹0.

## What the test server has (built into the code on `commercial-readiness`, `STOCKBOOK_STAGING=1`)

| Requirement | How |
|---|---|
| Separate URL, clearly marked | Its own address (e.g. a new free DuckDNS name `test-<shop>.duckdns.org`); a red **STAGING / TEST** band on every screen and `[TEST]` in the browser tab |
| Separate databases, logins, test shops, Tally key, settings and secrets | Separate machine; its own folders (`/opt/stockbook-staging`, `/var/lib/stockbook-staging`); its own sign-in secret made on first start; its own admin login; its own Tally upload key |
| Restricted access, https | Free https certificate (Caddy); a separate **gate password** asked before any screen opens; the app's own `/api` requests are protected by the test logins and the Tally key, as on the live server (a browser gate cannot cover them: the app sends its login in the same header); not listed by search engines |
| No access to live data | The installer refuses to run on a server with the live Stockbook; it never reads, copies or connects to the live server |
| No real notifications | Emails (sign-up codes, alerts) are **not sent**; they are written to `staging-outbox.log` on the test server only. Gmail backup is off |
| No payments | Stockbook has no live payments today; nothing to switch off |
| No automatic deployment | It never updates itself; it is moved to a new version only by running the installer again on the server. GitHub's "tell the server" message goes only to the live server |
| No automatic customer updates | It hands out no phone app. The Tally script version it hands out is set for the test server only (`STOCKBOOK_AGENT_APPROVED`); the live server stays on the approved version 4 |
| Synthetic data | Test shops are new, empty shops filled by the Tally test (a **copy** of the Tally company) or by typed test items. Live shop databases are **not** copied without the owner's separate written approval |

## Resources

1 small virtual server (1 GB memory is enough with the 2 GB swap the installer adds), about 3 GB of disk for the
app and a few hundred MB for test data. A free DuckDNS name. Nothing else.

## Setting it up (owner + Claude, about 30 minutes)

1. **Owner — create the server:** Oracle Cloud → Compute → Instances → **Create instance**, name `stockbook-test`,
   Ubuntu 22.04, an *Always Free eligible* shape, new or existing public subnet, **Generate a key pair** and save the
   private key (a **new** key, kept apart from the live server's key). Open ports 80 and 443 on its subnet
   (same as `SERVER-SETUP-FREE.md` step 2.4).
2. **Owner — a free address:** on duckdns.org add a new sub-domain, e.g. `test-<shop>`, with the new server's IP.
3. **Owner — install (SSH to the new server, not the live one):**
   ```
   curl -fsSL https://raw.githubusercontent.com/StockBook07/Stockbook/commercial-readiness/server-setup/install-staging.sh -o install-staging.sh
   sudo bash install-staging.sh test-<shop>.duckdns.org commercial-readiness 5
   ```
   The last number lets **only this test server** hand Tally connector version 5 to a test Tally computer.
   It asks for a new **gate password** (10+ characters, not any live password) and a new **test admin login**.
4. **Check:** the address opens only after the gate password; the red STAGING / TEST band shows; Settings shows
   the test shop, not the live one; `https://test-<shop>.duckdns.org/api/health` shows `"staging": true`.
5. **Test shops:** sign up a second test shop from the login page; the email code is read on the test server with
   `sudo tail -20 /var/lib/stockbook-staging/staging-outbox.log`.

## Moving it to a newer version

`sudo bash /opt/stockbook-staging/server-setup/install-staging.sh test-<shop>.duckdns.org commercial-readiness 5`
(keeps the test data). It refuses `main` and `release/*`.

## Removing it

1. Oracle Cloud → Compute → Instances → `stockbook-test` → **Terminate**, tick **Permanently delete the attached
   boot volume**.
2. duckdns.org → delete the `test-<shop>` sub-domain.
3. On the Tally computer, delete the `C:\Stockbook-Tally-TEST` folder (the live `C:\Stockbook-Tally` is not touched).
4. Delete the test server's SSH key file from the laptop.
Nothing on the live server needs to change, because the live server never knew about the test server.

## Not covered yet

- The Stockbook phone app can be pointed at the test server only by a test build; the published apps always
  open the live address. Phone tests on staging use Chrome on the phone (the same web app).
- Stockbook Master is tested in the browser at `https://test-<shop>.duckdns.org/master` (after the gate password).
