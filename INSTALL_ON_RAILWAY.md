# A Writers Master Hub — Client Draft, Grammarly & AI Review Gate

**Update date:** 30 November 2026. Update for the existing Railway-hosted website. The package contains **only** `server.py`, `index.html`, `assets/app.js`, `assets/styles.css`, and this guide. It contains **no** `hub.sqlite`, uploaded files, accounts, or secrets.

## What is included

1. **Client request form:** Subject, Topic, and other typed fields survive dashboard refresh and tab rendering. Draft text is temporarily kept in the current browser tab (session storage) while the user is logged in; it is cleared after a successful submission or logout. Files need to be selected again after a full page reload for browser-security reasons.
2. **Delete submitted files:** The previous update's writer-file Delete button and manager-authorized Delete controls remain. A confirmation is required. A deletion audit record is kept, while the physical file is removed. Backups are necessary to recover a deleted attachment.
3. **Notification times:** Bell notifications show Just now, minutes ago, hours ago, or days ago and update as time passes.
4. **System Announcements:** The administrator broadcasts an announcement to all active accounts through the System Announcements page and the notification bell. This does not send bulk emails.
5. **Grammarly instead of QuillBot:** The quality panel now links to your **specific Grammarly document** `https://coda.grammarly.com/d/Hourly-Rounding-and-Falls_dVYsGs88cLP/Hourly-Rounding-and-Falls_suIchnPT#_luj6mq7a`, the regular Grammarly grammar checker, and ZeroGPT. The document link opens that document only; it is not an API and does not automatically check new uploads. Reviewers can enter genuine Grammarly issue counts.
6. **10% AI screening limit:** The website blocks submission for review and approval for the **latest final/revision file** if its recorded AI score is above **10%**. On strict mode, missing scores also block progression. Reviews are file-specific, and automated provider scores take precedence over manually entered ones. No automatic penalties or final authorship judgments are made from detector scores.
7. **Optional real automated AI scanning:** Connect **Grammarly AI Detection API (Beta)**, if your organization has authorized access. A writer or manager may click **Run AI check** on a completed-work DOC/DOCX/ODT/TXT/RTF file. The file is sent to the provider only after explicit confirmation; the provider processes the document, and the user clicks **Check AI result** to retrieve the score. Files must be at most **4 MB**. PDF and PowerPoint files are not directly supported by this beta API. If an API token is unavailable, the website **does not invent an AI score** and reviewers can only record results obtained elsewhere.

## Important: protect your existing writers and orders

**Do not deploy until you have verified a recoverable backup.** On Railway, confirm the service's persistent volume is mounted at `/data` and its `AWH_DB` variable reads `/data/hub.sqlite`. Take a fresh backup of this volume, including `/data/uploads`. If older accounts disappeared after a previous deployment, investigate/recover the correct database first. Code updates will not recover already missing accounts. **Never upload a database, files, or a password to GitHub.**

## Updating GitHub + Railway

1. Download and extract the **UPDATE** ZIP.
2. In your private `a-writers-master-hub` GitHub repository (the one connected to the *working* Railway service), replace **only** `server.py`, `index.html`, `assets/app.js`, and `assets/styles.css` in their existing folders. Upload the contents of the ZIP, not the ZIP file itself.
3. Commit the files. The existing `Dockerfile`, `requirements.txt`, and `bootstrap_admin.py` remain unchanged; this update adds no Python package dependencies.
4. Railway should deploy the commit. Check **Deployments** and logs for the Active status. Refresh the page with `Ctrl+Shift+R`.
5. Test with non-sensitive sample records first. Confirm that old writers/orders still appear before entering new data.

## Optional strict AI gate: Railway Variables

By default, **scores above 10% block progress when an actual score is recorded**, but submissions without a score remain possible until strict mode is enabled. To require a check for each newest final/revision file:

```env
AWH_AI_GATE_ENABLED=1
```

**Important:** Only enable strict mode after confirming how your reviewers will obtain scores. With strict mode on and no provider integration, writers cannot submit a new file until a manager has manually recorded a genuine external score for that exact file. This can interrupt work. A new upload always requires a new check. When strict mode and the Grammarly API token are both configured, manually entered scores cannot substitute for provider results.

**For provider-powered checks (optional):** The Grammarly beta API requires an organization-authorized OAuth Bearer access token with `ai-detection-api:read` and `ai-detection-api:write` scopes. Only if you have that integration entitlement, add the secret under Railway's service **Variables**:

```env
AWH_GRAMMARLY_AI_TOKEN=<PRIVATE_AUTHORIZED_OAUTH_ACCESS_TOKEN>
```

**Never** put this token in GitHub, send it in chat, or take screenshots showing its value. OAuth access tokens can expire and require renewal. There is no supported mechanism for using your personal Grammarly document URL as a scanning credential. For external data handling, obtain consent before uploading any confidential document to Grammarly, and review your service agreement and institutional requirements.

## Check your work

1. **Client:** Enter Subject = Nursing, Topic = Biology, then move into another box. Wait 15 seconds. Check that both remain, and try navigating away and returning in the same tab.
2. **File deletion:** Upload a harmless test file as a writer. Confirm the Delete button removes it after confirmation, and that another writer cannot delete it.
3. **Notification timestamps:** Trigger a new assignment; open the bell and watch Just now change to minutes ago.
4. **Announcements:** As admin, publish a test System Announcement. Verify that a writer's bell displays it.
5. **Manual quality score:** As manager, open a test order with a final file, record a *real* external AI score of e.g. 12% with the matching file selected. Writer submission of that exact file should be rejected with a clear 10% threshold message. Do not use fabricated scores for real staff evaluations.
6. **API scan (optional):** Only if the authorized Grammarly token is connected, upload a small DOCX or TXT test file, choose Run AI check and confirm provider sharing, then choose Check AI result to retrieve it. The score is stored in `quality_reviews` and associated with that file.

## Troubleshooting

- **Submit blocked: AI screening required** — Strict mode is enabled and the newest file lacks a matching result. Run the connected AI check or, if no provider is connected, have an authorized reviewer enter a genuine external score for that file.
- **Automatic scanning not connected** — No authorized Grammarly AI API access token is set. A Grammarly document link is not an API. Manual checks remain available.
- **Provider returned no score** — Beta may not support the file, may not find enough words, or processing failed. Submit a supported Word/text file, or request manual review.
- **Previously checked file passes but new file blocked** — By design. Each newer file needs its own check.
- **Missing writers/orders** — Do not create duplicate accounts or change the production volume path until checking backups and original database location.
- **Coda/Grammarly link not accessible** — The specific document is private or requires permission. It is simply a shortcut, not automatic integration.

**AI detection is probabilistic.** A score exceeding 10% is a configurable workflow hold, not a reliable determination of authorship or misconduct. A responsible reviewer should inspect work and evidence before making any penalty decision.
