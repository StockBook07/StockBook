# Stockbook — Setup Guide for Your Shop Computer

This guide turns your shop's Windows computer into the app's server.
**All your data stays on that computer.** No outside company stores it.

You need:
- The Windows computer at the shop (**Windows 10 or 11**), connected to the internet
- About **30 minutes** for the first setup
- Your phone

---

## Part 1 — Put the app on the computer (one time)

1. On the shop computer, open the app's GitHub page in a browser and sign in to GitHub.
2. Click the green **Code** button, then **Download ZIP**.
3. Open your **Downloads** folder, right-click the ZIP file and choose **Extract All…**
4. Move the extracted folder somewhere permanent and easy to find, for example
   `C:\Stockbook`. *(Don't leave it in Downloads, where it's easy to delete by accident.)*

## Part 2 — Run the setup (one time)

1. Open the `C:\Stockbook` folder.
2. **Right-click `1-Setup.bat`** and choose **Run as administrator**.
   Click **Yes** if Windows asks for permission.
   *If Windows shows a blue box saying "Windows protected your PC", click **More info**, then **Run anyway**.*
3. Follow the questions in the black window:
   - First it asks **"Is THIS the main Stockbook computer?"**. Press **Y** only on the **shop computer**
     that stays on 24 hours: it keeps all the data. On any other laptop (for example your personal one)
     press **N**. That laptop then just installs the app (Part 6) and shows the same data. If you
     start Stockbook there by mistake, it warns you and doesn't start.
   - If Python is missing, the setup installs it for you. When it says so,
     **close the window and run `1-Setup.bat` as administrator again**.
   - It asks you to create the **admin login** (for you or your father).
     Pick a username, for example `papa`, and a password.
     *(The password doesn't appear as you type. That's normal.)*
   - It asks whether to turn off sleep. Press **Y**. The computer must stay
     awake for the app to work.
4. When you see **SETUP COMPLETE**, press any key.

## Part 3 — Start the app

1. Double-click **`2-Start-Stockbook.bat`**.
2. A black window opens and shows addresses like:

   ```
   On this computer:  http://localhost:8000
   Shop Wi-Fi:        http://192.168.1.5:8000
   ```

3. **Keep this window open.** You can minimise it, but closing it stops the app.
4. From now on, the app **starts by itself** whenever the computer is turned on
   and you log in to Windows.

## Part 4 — Open it on a phone at the shop

1. Connect the phone to the **shop Wi-Fi**.
2. Open Chrome and type the **Shop Wi-Fi** address from the black window,
   for example `http://192.168.1.5:8000`.
3. Log in with the admin username and password you created.
4. **Tip:** in Chrome's ⋮ menu choose **Add to Home screen**. The app then
   opens like a normal phone app.

> If the address stops working one day, look at the black window again.
> Your router may have given the computer a new address.

## Part 5 — Set up your shop

1. **Settings → Team accounts:** create a login for your father and one for each employee
   (choose **Employee** for staff).
2. **Settings → Suppliers:** add your suppliers. *(Optional: importing from Tally creates them automatically.)*
3. **Medicine Database → Import from Tally:** brings in your Tally stock items and learns which item
   comes from which party, using your purchase bills (see "Tally kept on another computer" below).
   If an item comes from several parties, all of them are remembered. The most-used party becomes the default.
   Importing the same file again is safe, because bills are never counted twice.
4. *(Optional)* **Import CSV/Excel** still works for a plain list with the columns **Name**, **Company** and **Supplier**.

**Only one computer runs Stockbook** (the one at the shop). Every other laptop and phone just opens its address
in a browser. Don't install and start Stockbook on a second laptop, or you'll end up with two separate sets of data.

### Tally kept on another computer (for example at home) — pen drive, free
1. One time, in Tally Prime: **F1 (Help) → Settings → Connectivity → Client/Server configuration**.
   Set **TallyPrime acts as: Both** and **Port: 9000**, save with **Ctrl+A**, then restart Tally.
2. Copy the **`Tally-Export`** folder from the app's download onto a **pen drive**.
3. At home, with Tally open: plug in the pen drive and double-click **`Export-From-Tally.bat`** in that folder.
   It saves a file like `Stockbook-Tally-2026-11-29_2015.zip` on the pen drive. Nothing goes over the internet.
4. At the shop: **Medicine Database → Import from Tally** → choose that `.zip` file.
5. Do this once or twice a week. Each export reads only what's new (plus one week, so late entries
   aren't missed), and Stockbook skips anything it already has.

### If Tally is on the same computer as Stockbook — automatic
**Settings → Tally connection**: leave the address as `http://localhost:9000`, press **Sync now**, and choose
**Sync automatically → Every 30 minutes**. Tally must be open with your company loaded when it syncs.

## Part 6 — Stockbook app on every phone + use it from anywhere (Tailscale)

**Tailscale** connects your phones, laptops, the shop computer and the home Tally computer into one
private, encrypted network that works over any Wi-Fi or mobile data. Tailscale can't see or store your data.
*(Its free "Personal" plan is meant for non-commercial use.)*

### A. Shop computer (once)
1. Install Tailscale from **tailscale.com/download** and sign in (for example with your Google account).
2. Open **login.tailscale.com/admin/dns** and turn on **MagicDNS** and **HTTPS Certificates**.
3. In `C:\Stockbook`, right-click **`3-Setup-Phone-App.bat`** → **Run as administrator**.
   It shows the app link, like `https://shop-pc.tail1234.ts.net`. The black Stockbook window shows it too.

### B. Each phone and laptop (once)
1. Install **Tailscale** (Play Store / App Store / tailscale.com) and sign in. Keep it switched on.
2. Open the app link in **Chrome** (iPhone: **Safari**).
3. Log in, then tap **Install app** at the top (iPhone: **Share → Add to Home Screen**).
4. From now on open **Stockbook from its icon**. It opens full screen like any app, and stays logged in
   until that person's password is changed.

### C. Employees: their own Tailscale login, limited to Stockbook
So staff can only reach Stockbook (not your home computer or anything else):
1. In **login.tailscale.com/admin/users** click **Invite users** and invite each employee's Google account.
   (Free plan: up to 6 people in total, e.g. you, Papa and up to 4 staff.)
2. In **login.tailscale.com/admin/machines**, open the shop computer → **Edit ACL tags** → add `tag:shop`.
3. In **login.tailscale.com/admin/acls** replace the policy with this (put your own email addresses):

   ```json
   {
     "groups":     { "group:owners": ["you@gmail.com", "papa@gmail.com"] },
     "tagOwners":  { "tag:shop": ["group:owners"] },
     "acls": [
       { "action": "accept", "src": ["group:owners"],     "dst": ["*:*"] },
       { "action": "accept", "src": ["autogroup:member"], "dst": ["tag:shop:443,8000"] },
       { "action": "accept", "src": ["tag:shop"],         "dst": ["group:owners:9000"] }
     ]
   }
   ```
   Meaning: you and Papa can reach everything; everyone else can only open Stockbook;
   the shop computer may read Tally (port 9000) on your devices.

### D. Home Tally computer: automatic sync, no pen drive
1. Install Tailscale on the Tally computer and sign in with **your** account.
2. In Tally Prime: **F1 → Settings → Connectivity → Client/Server configuration** →
   **TallyPrime acts as: Both**, **Port 9000** → **Ctrl+A**, restart Tally.
3. Copy **`Tally-Computer-Setup.bat`** to that computer → right-click → **Run as administrator**.
   It shows an address like `http://100.101.102.103:9000`.
4. In Stockbook: **Settings → Tally connection**
   - **Tally address:** that address
   - **Company name(s):** leave empty, or if each year is a separate company in Tally, one name per line
   - **Read old bills from the last:** **10 years (all old data)**
   - **Sync automatically:** **Every 30 minutes** → **Save** → **Sync now**
5. The first sync reads all the years (it can take several minutes; progress is shown). After that
   only new bills are read. If Tally is closed midway, the next sync continues from where it stopped.
   Whenever Tally is open at home, the shop is updated within 30 minutes.

---

## Backups (very important)

- A backup is made **automatically every time the app starts** and **every day at 9:00 PM**
  (if the computer is on).
- Backups are saved in the Stockbook folder under `backend\backups`. The last 60 are kept.
- To back up right now, double-click **`Backup-Now.bat`**, or press **Backup now** in **Settings → Backups**.
- **Strongly recommended:** keep an extra copy on **another drive**, so one faulty drive can't take your data:
  1. In the Stockbook folder, double-click **`Set-Backup-Drive.bat`**.
  2. It lists your drives and shows which drive Stockbook's data is on. Type a **different** drive letter
     (for example `E`) and press Enter.
  3. It makes a first backup straight away to check. From then on every backup goes to both places,
     and photos are copied too.
  4. **Settings → Backups** in the app shows when the last backup was made and whether the extra copy worked.
- Best protection is a drive on a **different physical disk** (second hard disk or a USB drive). Another
  partition of the same disk protects against Windows problems, but not against the disk itself failing.
- Your live data is the single file `backend\data\stockbook.db` in the Stockbook folder (plus `backend\data\photos`).

### Restoring a backup
1. Close the black Stockbook window.
2. Open a Command Prompt in `C:\Stockbook\backend` and run:
   `.venv\Scripts\python.exe manage.py restore backups\stockbook-2026-11-14_210000.db`
   (use the name of the backup you want).
3. Start `2-Start-Stockbook.bat` again.

---

## Common problems

| Problem | Fix |
|---|---|
| Forgot the admin password | Double-click **`Reset-Admin-Password.bat`** and type the admin username and a new password. |
| An employee forgot their password | Admin: **Settings → Team accounts → 🔑 key icon** next to their name. |
| Phone says "site can't be reached" | Check the black window is open, the phone is on shop Wi-Fi (or Tailscale is on), and the address matches the black window. |
| Black window says the address is already in use | The app is already running (it auto-starts). Close the extra window. |
| Computer was restarted | Log in to Windows. The app starts by itself. |

## Updating the app later

1. Close the black Stockbook window.
2. Download the new ZIP and extract it.
3. Copy the new files **over** your `C:\Stockbook` folder, choosing **Replace**.
   **Never delete the `backend\data` or `backend\backups` folders.** They hold your data.
4. Run `1-Setup.bat` as administrator again. It's safe, nothing is lost.
   When it asks for the admin login, you can type your existing username to keep it (or set a new password).
