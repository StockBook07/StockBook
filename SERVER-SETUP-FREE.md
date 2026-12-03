# Stockbook on your own free server (₹0)

This puts Stockbook on a small server of your own that is **on 24 hours** and opens from **anywhere**
(shop, home, mobile data). No laptop has to stay on, no monthly fee.

| Piece | What | Cost |
|---|---|---|
| Server | Oracle Cloud **Always Free** virtual computer (choose an India region) | ₹0 |
| Address | **DuckDNS** free address, e.g. `myshop.duckdns.org`, with free https | ₹0 |
| Phones | **Stockbook Android app** (APK) | ₹0 |
| Tally | The Tally computer sends new items/bills to the server every 30 min | ₹0 |
| Safety | The shop laptop downloads a full backup from the server every day | ₹0 |

> **Good to know**
> - Oracle asks for a card during sign-up **only to verify you**. "Always Free" items are not charged.
>   Only choose things marked **Always Free eligible**.
> - Your data sits on **your** server in Oracle's data centre (in India if you pick an India region).
>   Only you have the login.
> - Oracle can reclaim Always Free servers that sit almost unused for a long time. That's why
>   step 7 keeps a **daily copy of everything on your laptop**. If it ever happens, make a new server
>   and restore the backup in a few minutes.

---

## 1. Free address (DuckDNS), 2 minutes
1. Open **duckdns.org** and sign in with Google.
2. Under **domains**, type a name, e.g. `myshopstock`, and click **add domain**.
   Your address is now `myshopstock.duckdns.org`. Leave the page open; you'll paste the server's IP in step 3.

## 2. Free server (Oracle Cloud), about 20 minutes
1. Go to **oracle.com/cloud/free** → **Start for free** and sign up.
   - **Home Region:** choose **India West (Mumbai)** or **India South (Hyderabad)**. This can't be changed later.
2. When the console opens: **☰ menu → Compute → Instances → Create instance**.
   - **Name:** `stockbook`
   - **Image:** click *Change image* → **Canonical Ubuntu 22.04**
   - **Shape:** click *Change shape* → **Ampere → VM.Standard.A1.Flex**, **1 OCPU, 6 GB memory**
     (marked *Always Free eligible*). If **Create** later says **"Out of capacity"** (common in Mumbai), go back and
     choose **Specialty and previous generation → VM.Standard.E2.1.Micro** (also Always Free; 1 GB memory is enough,
     the installer adds swap). Check the image is still **Canonical Ubuntu 22.04**.
   - **Networking:** choose **Create new virtual cloud network** + **Create new public subnet**, and turn on
     **Automatically assign public IPv4 address**. If the switch stays grey, first create the network with
     **Networking → Virtual cloud networks → Start VCN Wizard → Create VCN with Internet Connectivity**, then pick
     that VCN and its **public subnet** here. Leave IPv6 off.
   - **Add SSH keys:** choose **Generate a key pair for me** and click **Save private key**. Keep this file safe.
   - Click **Create**. Wait until it shows **Running**, then copy the **Public IP address**.
3. Back on **duckdns.org**: paste that IP into **current ip** next to your domain and click **update ip**.
4. Open the web ports: on the instance page click the **Subnet** link → **Security Lists** → the default list →
   **Add Ingress Rules**:
   - Source CIDR `0.0.0.0/0`, IP Protocol **TCP**, Destination Port Range `80` → **Add**
   - Do it once more with port `443`.

## 3. Install Stockbook on the server, about 5 minutes
1. Connect to the server. Easiest is from your Windows laptop. Open **PowerShell** and run
   (use the path of the key file you saved and your server's IP):
   ```
   icacls "C:\Users\you\Downloads\ssh-key.key" /inheritance:r /grant:r "$($env:USERNAME):(R)"
   ssh -i "C:\Users\you\Downloads\ssh-key.key" ubuntu@YOUR.SERVER.IP
   ```
   Type `yes` if it asks about the fingerprint.
2. On the server, run these two lines (put your own DuckDNS address):
   ```
   curl -fsSL https://raw.githubusercontent.com/StockBook07/Stockbook/main/server-setup/install.sh -o install.sh
   sudo bash install.sh myshopstock.duckdns.org
   ```
3. At the end it asks you to create the **admin login**. Then it shows:
   `Stockbook is running: https://myshopstock.duckdns.org`
4. Open that address in Chrome and log in. (The first time, the https certificate can take a minute.)

The server starts Stockbook by itself after restarts and makes a backup on the server every day at 9 PM.

## 4. Bring over the data you already have (if any)
On the computer where you used Stockbook so far:
**Settings → Backups → Download full backup**.
On the new server (`https://myshopstock.duckdns.org`):
**Settings → Backups → Restore from a backup file** → choose that file. Then log in again.
Everything moves over: users, medicines, suppliers, Tally data, photos.

After that, the old computer is no longer the main one. Run `1-Setup.bat` there again and answer **N**
(or simply don't start Stockbook there any more).

## 5. Phones: Stockbook app
On each phone:
1. Open **Settings → Android app** in Stockbook (or this link) and download **Stockbook.apk**:
   `https://github.com/StockBook07/Stockbook/releases/latest/download/Stockbook.apk`
2. Open the file. If asked, allow **Install unknown apps** for Chrome / Files.
3. Open Stockbook, type the address `https://myshopstock.duckdns.org`, and log in.
   It stays logged in until that person's password is changed.

iPhone: open the address in Safari → Share → **Add to Home Screen**.

## 6. Tally computer (at home): sends data by itself
1. Copy the **`Tally-Export`** folder (from the Stockbook download) to that computer, e.g. `C:\Stockbook-Tally`.
2. One time in Tally Prime: **F1 → Settings → Connectivity → Client/Server configuration** →
   **TallyPrime acts as: Both**, **Port 9000** → **Ctrl+A**, restart Tally.
3. In Stockbook: **Settings → Keys for other computers** and copy the **Tally upload key**.
4. On the Tally computer double-click **`Setup-Auto-Upload.bat`** and enter the server address and that key.
   The first time it sends up to 10 years of bills (it can take a while; keep Tally open).
   After that it sends new items and bills every 30 minutes whenever Tally is open.

## 7. Shop laptop: daily copy of everything (important)
1. Copy the **`Server-Backup`** folder to the laptop's disk, e.g. `D:\Stockbook-Server-Backup`.
2. In Stockbook: **Settings → Keys for other computers** and copy the **Backup key**.
3. Double-click **`Setup-Backup-Download.bat`**, enter the server address, the backup key and a folder
   (e.g. `D:\StockbookServerBackups`). It downloads a full backup every day at 10 PM and at login,
   and keeps the last 30.

## Updating Stockbook on the server later
Connect like in step 3.1 and run:
```
sudo bash /opt/stockbook/server-setup/install.sh myshopstock.duckdns.org
```
Your data is kept. Phones get the new version automatically.

## If something doesn't work
| Problem | Check |
|---|---|
| Address doesn't open | DuckDNS shows the server's current IP? Ports 80 and 443 added in Oracle's Security List? |
| "Too many wrong passwords" | Wait the minutes shown; it protects against password guessing. |
| Tally upload says key is wrong | Copy the **Tally upload key** again from Settings into `Setup-Auto-Upload.bat`. |
| Server was removed by Oracle | Create a new one (steps 2–3), then **Restore** the newest file from your laptop's backup folder. |
