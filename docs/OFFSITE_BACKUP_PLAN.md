# Off-site backup plan (Prompt 3, Batch 4)

Status: **plan only. Nothing here is set up on the live server.** The steps that create a storage place or
change the server need the owner's approval first.

## What exists today

| Copy | Where | Locked? | Covers |
|---|---|---|---|
| Nightly backup | On the server itself | No (the server's own disk) | Every shop (paused shops too, Batch 3), shop list |
| Pre-release backup | Server and the owner's laptop | Yes, owner's password | All databases, login key, server settings |
| Gmail backup | The shop's own Gmail | Yes, if the shop set a backup password (Batch 4) | That one shop only |
| "Download full backup" / `download-backup.ps1` | A shop computer | Yes, if the shop set a backup password | That one shop only |

Gap: the nightly copies sit on the same server as the data. If the server is lost, they are lost with it.
The only copies outside are the ones the owner takes by hand before a release.

## Rules this plan follows

- The platform backup goes to a place **StockBook controls**, never to one pharmacy's Gmail.
- The server never holds a key that can **open** the off-site copies (see "Locking" below).
- One shop's data is never sent to another shop's destination.
- Free first. No paid service without the owner's approval.
- Basic backup and recovery stay free for every plan.

## Locking without keeping a password on the server

The nightly job can't ask anyone for a password. So the off-site copy uses a **key pair**:

- The **public key** is kept on the server. It can only *lock* files.
- The **private key** stays with the owner (on paper or USB, plus one spare copy). It is the only way to *open* them.

Someone who breaks into the server gets locked files and a key that can't open them. The tool: `age`
(free, small, widely used), or `openssl` with an RSA key if `age` can't be installed.
We use **age v1.4.0**, pinned by checksum (`offsite-backup.sh install-age`). Its keys are post-quantum by
default (`age1pq1...`, about 1,960 letters), so the locked copies stay safe for many years. Ubuntu's own `age`
package is older and can't use these keys. Because the public key is long, it goes to the server as a file
(`age-keygen -y -o stockbook-offsite-public.txt`, then `scp`), not by pasting.

**How the lock works (exact):** age format v1 (age-encryption.org/v1). The recipient type is
`mlkem768x25519`: a hybrid of ML-KEM-768 (the NIST post-quantum standard, FIPS 203) and X25519. A random
file key is wrapped for that recipient; the data is encrypted with ChaCha20-Poly1305 in 64 KiB chunks
(authenticated: any change to the file makes opening fail). Public key: `age1pq1...` (1,959 letters).
The private key (a 77-letter line that begins with the words AGE SECRET KEY PQ) is kept only on the owner's laptop and pen drive.
`age-inspect FILE` shows the recipient type of any copy without opening it.

**What the server can do in the bucket:** only add new files, through a write-only pre-authenticated
link (object listing off). `offsite-backup.sh verify-locks` proves it: adding works; overwriting (blocked by
the 30-day retention rule), listing, downloading and deleting are refused. The link is a secret: it is kept
only in `/etc/stockbook/offsite.conf` (root only), never in GitHub, chat or screenshots. If it leaks: delete
it in Oracle, make a new one, run `setup` again. Even then nobody can read the copies (they need the
private key) or delete them during the 30 days.

## Recommended destination (free)

**Oracle Cloud Object Storage, in the owner's existing Oracle account.** Always Free in the home region
(Mumbai): **10 GiB of Standard storage + 10 GiB of Archive storage** (20 GiB in total, as the Oracle console
says). The bucket is Standard, so the limit that matters is **10 GiB**; the monitor warns at 80% of it.
Oracle's console also says: above 20 GiB after the free trial ends (1 Jan 2027) without upgrading, data is
deleted. Never press Upgrade unless the owner decides to pay.

- It is a different system from the server's disk, run by Oracle, and it is free within the limit.
- The server gets a write-only key for one storage bucket. It can add files, but it can't read or delete them.
- Keep 30 nightly copies. Older ones are removed by a storage rule, not by the server.
- Measured 16 Dec 2026: 2.8 MB a night (the plan guessed 15 MB), so 31 nights is about 87 MB: under 1% of
  the free 10 GiB. Uploads: 2 a night, about 60 a month (the free tier allows 50,000 requests a month).

**Second copy:** the owner's laptop pulls a locked copy once a week. The pre-release steps already do this.

A different Oracle region, or another free provider, can be added later if needed.

## Steps (each needs the owner's approval when it comes)

1. The owner creates the key pair on the laptop. Claude gives the exact commands. The private key never
   leaves the laptop and is never typed into chat.
2. The owner creates a bucket in Oracle Cloud and a write-only access key. Claude guides this click by click.
3. Claude prepares the nightly job: lock with the public key, upload, record the result. The 15-minute
   check alerts when the upload fails.
4. A restore test on the staging server (or the laptop): download one copy and open it with the private key,
   then check every database.

## What happens if...

- **The owner loses the private key:** the off-site copies can't be opened. The nightly copies on the
  server and the pre-release copies still work. Make a new key pair; new copies use it.
- **The server is lost:** download the latest copy from Oracle, open it with the private key, and restore
  it on a new server. The login key is inside, so saved passwords and keys keep working.
- **The Oracle account is lost:** the laptop's weekly copy is the fallback.
