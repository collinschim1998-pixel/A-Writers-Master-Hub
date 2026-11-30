# A Writers Master Hub — bidder-only orders, accounts, balance timers, and quality review

This release updates the existing A Writers Master Hub application, including the Railway-hosted version.

## What's new

- The **bidder role alone** can record a new order; the backend rejects attempts by admin, editor, account owner, writer or client.
- Bidder must select a source account created by administrator, plus order ID, received date, unit (pages/slides), quantity, USD price, and priority. Existing admin-configured USD/KSh rate is captured on creation.
- Admin manages **Source Accounts** (create, assign Account Owner, archive and restore). Historical records are preserved on archive. Source account owners use an `account_owner` login created under Team Accounts; they see financial performance on their linked account(s), not files and messages.
- Editor prepares instructions, attaches files, and sets **date + time in East Africa Time (UTC+3)** before assigning a writer. Orders show a live days/hours/minutes deadline countdown.
- Order revenue is **Pending** until marked Delivered by admin/editor, then moves to **On Hold** for 14 days. On the first dashboard request after the period expires it automatically displays as **Available**; no cron job needed. New delivery after revisions restarts the 14-day timer. This is an **internal accounting estimate**, *not proof that an external payment platform released funds*.
- Staff commission and writer CPP are retained; only admin can record actual payments. A payout does not itself alter the 14-day external revenue release clock.
- Admin/editor can record externally obtained QuillBot grammar issue count and ZeroGPT AI percentage on a task. The writer gets an in-app notice when QuillBot reports **>=1 issue** or ZeroGPT reports **>14%**. Screens identify those values as *manually entered*, not automatically scanned. Missing results show **Not checked**. Scores are not proof of authorship.
- Quick links open [QuillBot](https://quillbot.com/grammar-check), the [user-supplied QuillBot document](https://quillbot.com/docs/d/8c633496-b4fe-447d-8a2b-b71cd28ec419/edit) (editor/admin quality form), and [ZeroGPT](https://www.zerogpt.com/). QuillBot confirmed it has no API as of 2026-06-10. ZeroGPT business API is paid and **not yet connected**; no background request to either service is made by this application.
- Blue/teal workspace header and orange action buttons, stacked order cards, balance tabs, per-source-account financial progress and responsive layout.

## Apply update to existing Railway installation

1. **Before modifying GitHub**, ensure Railway's mounted persistent volume uses `/data` and `AWH_DB=/data/hub.sqlite`. Enable volume backups. Make sure you have a known-good backup of `hub.sqlite` and `/data/uploads`. Do not upload either to GitHub.
2. In the private GitHub repo connected to Railway, update the following *three paths*, keeping paths exactly as shown:
   - `server.py`
   - `assets/app.js`
   - `assets/styles.css`
3. To update using GitHub's website: upload `server.py` at the repository root. Open the existing `assets` directory and upload the two extracted files there. Commit changes. Do **not** upload a ZIP instead of its extracted files.
4. Railway should deploy the new commit. Check Deploy Logs and verify **Application startup complete**. If code complains about `assets`, check that `assets/app.js` and `assets/styles.css` are visible in GitHub under the repo root.
5. Log in as admin. In **Team accounts**, create an **Account owner** user if appropriate. In **Source accounts**, create at least one account and optionally link it to that user.
6. Log in as a bidder and test **Record secured order**. Assign it in the editor view; after delivery check On Hold / countdown in **Finance**.

The server runs automatic *additive* migrations on startup; accounts, sessions, tasks, payments and prior attachments are retained by the application. Always back up the production volume before applying an upgrade. Existing orders that predate the Source Account feature remain unassigned until explicitly handled; they are not silently moved or deleted.

## Fresh installation on Railway

1. Upload all extracted files, including `Dockerfile`, `bootstrap_admin.py`, `requirements.txt`, `server.py`, `index.html`, and the full `assets` directory, to the root of a private GitHub repository.
2. Deploy from GitHub on Railway (Dockerfile).
3. Attach volume at `/data`, then set `AWH_DB=/data/hub.sqlite`, `AWH_SECURE_COOKIES=1`.
4. If first install has no admin, temporarily add `AWH_BOOTSTRAP_NAME`, `AWH_BOOTSTRAP_EMAIL`, and `AWH_BOOTSTRAP_PASSWORD` as Railway Variables. Deploy, verify first login and persistent volume, then delete those three bootstrap variables and redeploy.
5. Generate a public HTTPS domain for the app's `PORT` (Railway usually allocates 8080).

Do not commit `.env`, database files, client documents or secrets.

## Security notes

This is a single-process SQLite application with per-role backend authorizations. It is not audited for production handling of confidential client data. Recommended before large-scale use: centralized backups/restore testing, malware scanning on uploads, rate limiting and login controls, 2FA for admins, HTTPS, privacy/retention policy, and a review of legal compliance and academic integrity. The provided external QuillBot document may require its own permissions; it is not copied or fetched by this application.
