# A Writers Master Hub — PDF income statements

## What this update adds

All authenticated **writers, bidders, editors, and account owners** can open **My balance** (editors: **My balance**), select a month, and click **Download PDF**. The administrator can use **Finance → PDF income report** to choose any staff account or the overall business statement.

The downloadable PDF includes a statement reference, the account name/role, report month, date generated, financial summary, order numbers, order statuses, payment status, and relevant fines. It is an **internal income/activity statement**, not a tax invoice, external marketplace receipt, or proof of a bank transfer.

- **Writer:** CPP × pages/slides for the writer's assigned orders, client-confirmed versus pending earnings, 14-day hold/available breakdown, administrator-recorded paid status, and open fines **recorded within the statement month**.
- **Bidder:** 10% commission on each credited USD order converted at that order's recorded KSh rate; client payment, hold/available, administrator-recorded payouts, and open fines **recorded within the statement month**.
- **Editor:** Personal editing earnings recorded by the administrator, paid/unpaid status, plus revenue of orders for which that editor recorded the preparation activity. **Order revenue is not shown as personal salary**.
- **Account owner:** Estimated margin on the owner's linked source accounts, alongside **separate personal earnings** if the administrator recorded any. A source-account balance is not automatically personal compensation.
- **Administrator:** Business-wide income activity; can download each team member's report and record editor/account-owner pay.

The report **month uses each order's received date**; other admin-recorded earnings and fines are grouped by the date those records were created. Paid/unpaid labels reflect their latest saved status at download time, not necessarily the month in which the payout occurred. These are internal records; bank disbursements and external platform release dates are not verified by this site.

## Record editor and account-owner earnings

1. Log in as Administrator.
2. Open **Finance**.
3. Under **Editor & owner earnings**, choose **Record earnings**.
4. Select the editor or account owner; optionally link an order, enter the actual agreed amount (KSh), and a short explanation.
5. Click **Save earnings**.
6. When you have actually paid the person, click **Mark paid**. This changes the tracking status only; it does **not** transfer any money.

For writers and bidders, keep using the existing per-order administrator payout controls. Only the administrator can change these payment records.

## Update your EXISTING Railway-hosted website

**Do not re-create the project, replace your `/data` volume, reset the database, or upload the ZIP file directly to GitHub.**

1. **Back up your Railway volume** (`/data`), especially `/data/hub.sqlite` and `/data/uploads`. Verify that you can restore the backup. Keep an additional independent off-site copy of critical records.
2. Download `A-Writers-Master-Hub-PDF-Income-Reports-UPDATE.zip` and **Extract All**.
3. In your private GitHub repository `a-writers-master-hub`, replace **these files at these exact paths**:
   - `server.py`
   - `requirements.txt`  **(required: adds ReportLab for PDFs)**
   - `assets/app.js`
   - `assets/styles.css`
4. Commit the extracted **files**, not the ZIP itself. Ensure `server.py` and `requirements.txt` appear directly in the repository root and `app.js` / `styles.css` inside `assets`.
5. Railway should build from GitHub automatically. Open **Railway → thriving-radiance → a-writers-master-hub → Deployments**, confirm the new deployment is **Active**, and check logs for import errors.
6. Open your actual HTTPS website and hard-refresh using **Ctrl+Shift+R**. Log in as writer, bidder, editor, or account owner, open **My balance**, and test **Download PDF**. Test as admin in **Finance**.
7. If you see `ModuleNotFoundError: reportlab`, verify **requirements.txt** was updated in GitHub and redeploy.
8. If anything goes wrong, don't delete your data or volume. Revert the GitHub commit and redeploy the previous known-working code. Keep the database backup available for recovery.

### Files in this update

- `server.py`: secure report generation and admin-only editor/account-owner earnings ledger
- `requirements.txt`: includes ReportLab
- `assets/app.js`: buttons, report month/recipient selection, and earnings UI
- `assets/styles.css`: responsive report controls

## Financial and privacy cautions

PDFs are generated server-side based on authenticated accounts. Staff cannot select another person's report; the administrator can select staff reports. The statements disclose private financial information, so download and share them only through trusted channels. They are **not** official tax invoices or proof of received cash. If you need Kenya tax invoices, add the legally required invoice fields and fiscal processes separately.

This feature has passed automated API, PDF, and authorization tests. A browser-based visual check on your actual Railway deployment is still required. Existing saved accounts and order data are preserved by the schema additions when installed as described. Do not use the live website for sensitive customer files until appropriate security and backup controls are in place.
