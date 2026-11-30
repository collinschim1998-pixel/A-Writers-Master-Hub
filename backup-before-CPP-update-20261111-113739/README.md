# A Writers Master Hub — Orange Order & Finance Edition

This version adds **Bidder accounts**, **per-page/per-slide CPP**, **USD → KSh conversion**, **10% bidder commissions**, a finance dashboard, manual payout tracking, and retained writer/editor notifications. It keeps the existing orange theme and multi-user task system.

## Install on Windows (first-time setup)

1. Extract the entire ZIP to a normal folder, for example `Downloads\A-Writers-Master-Hub`. Do not run Python scripts directly inside the ZIP.
2. Install Python 3.10 or later from python.org. Verify `py --version` and `py -m pip --version` in Command Prompt.
3. Double-click `START_HERE_WINDOWS.bat` inside the extracted folder, **not from another folder**. The script changes to its own folder before installing required packages.
4. The script installs dependencies, offers administrator creation if needed, and starts the local web server.
5. Open `http://127.0.0.1:8000` in your browser. Leave the server window running while using the website.

If Windows displays `No module named pip`, run `py -m ensurepip --upgrade` once in Command Prompt, then restart the script.

## Update your EXISTING website without losing logins or orders

**Do not replace or delete the `data` folder in your existing website.** This stores your users, passwords, and task records in `data\hub.sqlite`.

1. Close the Command Prompt server with `Ctrl+C` and close any other running website process.
2. Back up the *entire* `A-Writers-Master-Hub` folder. Especially preserve `data\hub.sqlite`.
3. Download the **UPDATE-EXISTING** ZIP and extract it into a temporary folder.
4. Double-click `APPLY_UPDATE_WINDOWS.bat` in the extracted update folder and confirm your website path. The updater copies only `server.py`, `assets\app.js`, `assets\styles.css`, and `README.md`; **it does not touch your database**.
5. Restart `START_HERE_WINDOWS.bat`, then refresh your browser with `Ctrl+Shift+R`.
6. On first start, the server checks and adds database columns for finance and bidding. It also automatically creates `data\hub-before-finance-update.sqlite` before migrating an older database. Existing users and tasks stay intact. If you copied a complete folder backup beforehand, keep it separately.

**Never share a ZIP containing your `data\hub.sqlite` with others:** it contains password hashes, accounts, and potentially private orders.

## Roles and workflow

- **Administrator:** creates Editors, Writers, and Bidders under *Team accounts*, edits the *default* USD→KSh rate under *Finance & payouts*, sees all internal financials, assigns tasks, and marks writer/bidder payouts paid after delivery.
- **Bidder:** logs in, records a sourced order with task title, USD sale value, pages/slides and deadline. The order is automatically attributed to that bidder. The bidder sees **only their sourced orders** and commission estimates. They cannot assign writers or change writer pay.
- **Editor:** opens *Tasks & orders*, assigns a Writer, sets number of pages/slides, **writer CPP**, order USD price, exchange rate, and bidder (if applicable). The writer is notified. A bidder-created order retains its bidder attribution.
- **Writer:** sees only assigned orders, their CPP and pay, receives notifications, starts, submits and revises work.
- **Client:** can create service requests and see only their own requests; no sensitive internal pricing is exposed.

Each new order starts as `New` (unless created and assigned by an editor). It proceeds through `Assigned`, `In Progress`, `In Review`, `Approved`, and `Delivered`. Revisions remain available as before. The Administrator can then manually mark writer and bidder payouts as paid; **the website does not send funds**.

## Finance formulas

- **USD order price** = the order amount your account received, in US dollars.
- **KES revenue** = `order_usd × usd_kes_rate`.
- **Bidder commission** = `KES revenue × 10%`, if a bidder is credited.
- **Writer wage** = `number_of_pages_or_slides × CPP_in_KES`, if assigned to a writer.
- **Business balance** = `KES revenue − bidder commission − writer wage` (before fees, taxes, rent, or other costs; may be negative).
- **Example:** $4 × 123 = **KSh 492.00**; bidder 10% = **KSh 49.20**. At 4 slides × KSh 25 CPP, writer gets **KSh 100.00** and business retains **KSh 342.80** before other costs.

The Administrator can edit the **default** exchange rate for *new* orders. Every order stores its own rate when created, so later default-rate changes do **not** silently recalculate historical transactions. Editors can modify the rate and other costing **only before the writer begins work**, through *Assign writer* (or *Reassign writer*).

Existing orders from the previous website appear with the default finance values (USD 0, CPP 0). Open a not-yet-started order and use **Assign writer** to enter prices, rate, quantities and bidder. For orders already in progress, avoid modifying historic records without explicit financial reconciliation.

## Security and limitations

- This runs on `127.0.0.1` (your own PC), not on the public internet; other people cannot log in remotely unless you deploy it securely.
- User passwords are hashed. No email/password reset service or file upload support is implemented by this release.
- All payout flags are **manual bookkeeping only**. M-Pesa, bank transfer, Stripe, email, and external FX feeds are **not connected**.
- The 123 KES/USD default was specified by the owner; it is a manually entered business rate, not a claim about today's market FX rate.
- Local-only software is not yet security-audited for real customers; deploy with HTTPS, managed backups, strong secrets, restricted access, and security testing before handling sensitive customer data.
- Academically appropriate services include editing, tutoring, research planning and writing coaching; users remain responsible for their institution's academic integrity rules.

## Troubleshooting

- `requirements.txt` not found: open a Command Prompt in the folder containing `server.py` **and** `requirements.txt`, or use the included `.bat` launcher.
- `127.0.0.1 refused to connect`: leave the server Command Prompt open and check for a startup traceback.
- Old screens after updating: press `Ctrl+Shift+R` in Chrome, then log out/in if needed.
- Update fails: verify you chose the original folder containing `server.py` and `data`, not an empty ZIP extraction folder.
