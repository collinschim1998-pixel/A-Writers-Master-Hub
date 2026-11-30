# A Writers Master Hub — Client, KPI & Cancellation Update

Version: 2026-11-13. This update is **for your existing Railway installation** and preserves the existing SQLite database, users, sessions, and uploaded order files. The database migration runs on the first startup of the updated server.

## What changed

- **Client request wizard:** The client dashboard uses a three-column request form: service/paper details, instructions and attachments, and a ranked list of account owners. The client chooses an account owner and can attach up to 10 accepted files (20 MB max each). Clients can view their requests and linked orders. Account owners can see requests for their own accounts.
- **Bidder-only financial orders:** Client requests are leads, **not paid orders**. Only bidders record billable orders, with USD amount, source account and order number. Bidders can optionally link a client request to the correct account owner. The client instructions are copied into a draft task, but the owner/editor still must approve preparation and assign a writer.
- **KPIs and rankings:** Account owners are ranked for clients. Account owners can rate bidders from 1–5 stars after checking order suitability and pricing. Clients can rate owners 1–5 stars only after a linked order is Finished. Writers have revision, late submission, recorded grammar/AI screening flags, and quality cancellation counts. All roles with permissions see the Performance page.
- **Two client cancellation outcomes:** **Client cancelled: quality/AI concern** voids unpaid earnings and counts negatively for the writer, bidder, and owner. **Client reassigned work** voids unpaid earnings but is excluded from the performance-score denominator for all parties. An **incorrect-entry** cancellation remains available only for new unassigned records. Reasons are required. Records are not deleted.
- **Fines and net pay:** Account owners and admins may impose order-linked fines, with an amount and a documented reason. Example: KSh 400 gross writer pay minus KSh 100 open fine = KSh 300 payable. Open fines cannot drive an unpaid payout below zero. Personal owner/editor earnings linked to an order are automatically voided if that order is cancelled before the personal earnings are paid; previously paid records remain in history. A fine entered after a worker has already been marked paid on that order is blocked; historical payouts are never silently rewritten. Paid amounts are snapshotted when payment is recorded.
- **Manual vs automatic:** KPI calculations and internal account balances are automatic, but external bank payouts do **not** happen automatically. QuillBot and ZeroGPT results continue to be **manually recorded**, and screening flags are not proof of misconduct. Client payment and a 14-day hold remain internal records.

## Performance scoring (initial policy; transparent and provisional)

All scores range from 0 to 100. A provisional label appears for under five orders, or for account owners/bidders with fewer than three ratings. Customers see this warning before choosing an owner. This is a transparent internal management indicator, not an independent certification.

- **Writer:** Starts at 100 points; tracked quality cancellations, late submissions, revisions, manually recorded grammar flags, and manually recorded AI-screening alerts affect the score. AI-screening flags have a small weight and always require human evaluation. Events from before this update may not be reconstructible, so early scores are provisional.
- **Bidder:** 55% account-owner star rating (neutral 75/100 starting score if unrated), 30% outcome quality (excluding neutral reassignments), and 15% correct pricing, represented by documented fines for underbid or unsuitable complex orders.
- **Account owner:** 45% verified client star rating (neutral 75/100 until rated), 35% order outcome quality, and 20% completion among resolved orders.
- **All roles:** A **client reassignment** is excluded from the KPI calculation's denominator. Poor-quality client cancellation counts against quality. Order totals still show all historical records.

These weights can be revised later if you want a formal scorecard. Use human investigation and agreed written policies before using flags or ratings in employment decisions.

## Install on the existing Railway website

1. Verify Railway has a **persistent volume mounted at `/data`** and `AWH_DB=/data/hub.sqlite`. Download a backup of the SQLite database **and** the `/data/uploads` folder before any update.
2. Download and extract the **UPDATE ZIP**. It includes `server.py`, `index.html`, `assets/app.js`, `assets/styles.css`, and these instructions.
3. In your private GitHub repository `a-writers-master-hub`, replace `server.py` and `index.html` in the repository root; replace `app.js` and `styles.css` **inside** the root-level `assets` directory. Maintain the exact paths.
4. Commit the changes. In Railway, open `thriving-radiance` → `a-writers-master-hub` → Deployments and wait for the new deployment to become **Active**.
5. Visit your website and press `Ctrl+Shift+R` to force a refresh. Make sure a client can see **Request Service**, account owners can see **My Requests**, and staff can open **Performance**.
6. Test with non-sensitive records before using the feature for actual clients. Confirm the account owner chosen by a client matches the source account for the bidder-linked order.

**Do not** upload your local `data` folder or `hub.sqlite` to GitHub. Do not overwrite your live volume, remove existing administrator accounts, or commit passwords/API keys.

## Manual acceptance checklist

- A new client selects an owner, fills in all 3 columns, and uploads a PDF.
- The owner can see only their own client's request, and a different client cannot see its attachments.
- A bidder can select a source account and optionally link a client request. Admins and editors cannot create paid orders.
- The owner prepares the instructions and assigns a writer. Writer accepts, uploads a file, and moves it to review.
- Owner rates bidder 1–5 stars, and KPI cards refresh.
- A KSh 400 writer payment with a KSh 100 fine shows KSh 300 net, and marking paid records KSh 300.
- Cancel one order as **client reassigned** (neutral); cancel another as **quality/AI concern** (negative). Both have zero new revenue and no outstanding writer/bidder payout.
- Complete a client-linked order and then confirm a client can rate its account owner.
- Confirm PDF income statements still download and other users cannot view each other's private statements.

## Limitations

- The wizard does not charge cards, transfer money, or verify balances on an external platform. Use an approved payment provider for real collection.
- Client requests are separate from externally acquired billable orders by design; only bidders can convert them into recorded paid orders.
- Actual email sending still requires `RESEND_API_KEY`, a verified `AWH_EMAIL_FROM`, and `AWH_PUBLIC_URL` in Railway.
- Production deployment needs a security review, backups and malware scanning before accepting confidential documents.
