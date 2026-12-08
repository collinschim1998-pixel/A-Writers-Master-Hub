# A Writers Master Hub V9 — Simple AI Scanner & Direct Orders

## Changes
- AI Detector and Private AI Scanner: concise percentage and highlighted passages. Technical analysis tables and AI PDF generation/download routes removed. Financial PDF reports remain.
- Trained-model results show the percentage of qualifying words flagged (an estimate, not proof). If no model is installed, the display labels the separate percentage of sentences flagged by editorial patterns. Short/unreadable files show “Unable to scan.” Known synthetic fixture matches are separately labeled. Model accuracy and thresholds have not changed. Existing stored analysis and notification policies are retained; no AI PDFs are generated for new scans.
- Admin and account owner can create new orders. Direct orders have no credited bidder and 0% commission, enforced on the server at creation and assignment. Account owners can only create on their own active source accounts. Bidder-created orders retain 10% commission. Existing orders and historical payment entries are unchanged. Editors/writers/clients cannot create financial orders. Pending client requests can be linked by the source-account owner or admin; existing bidder assignment for client chat stays unchanged.
- Underbid approvals, clarification pauses, and biweekly Friday payout cycle from V8/V7 remain. Automatic payment marking is bookkeeping, not a transfer.

## Install
1. Back up the production database and uploaded files externally. Verify the Railway service uses its own persistent volume mounted at `/data` and `AWH_DB=/data/hub.sqlite`. If it still uses `/app/data/hub.sqlite`, migrate the data safely before any redeploy; do not just change the variable or mount over existing files.
2. Extract this ZIP. For an existing V8 installation replace `server.py`, `index.html`, `assets/app.js`, and `assets/styles.css` in the correct private GitHub repository. Other runtime modules are included to support updating older versions, but preserve working `Dockerfile`, `railway.json`, startup scripts, secrets, and model settings. No database is in this ZIP.
3. Commit, check Railway deployment logs and Active status, then hard refresh (Ctrl+Shift+R).
4. As admin and account owner, record test orders. Verify the commission is zero, assign a writer, and verify it remains zero. Check a bidder-created order still shows 10%. Cancel test orders as appropriate.
5. In Private AI Scanner paste text or upload a supported file. Verify the simple result, no AI PDF download, and a clear unavailable status for short or unreadable files. Model results require the previously configured local classifier; V9 does not bundle model weights or improve accuracy.
6. Test the finance PDF and check old orders/earnings. Keep `AWH_AUTO_MARK_PAID` at your existing setting; review financial records before enabling automatic marks.

## Local checks
11 Python API and payment/clarification regression tests passed, including model fixture plumbing, private scan permissions, no AI PDF, direct-order scope, zero commission after assignment and finance PDF. Node syntax and scanner-render tests passed. Existing tests may emit SQLite ResourceWarning messages. Actual browser and live deployment not tested. No real model weights or independent accuracy assessment included.
