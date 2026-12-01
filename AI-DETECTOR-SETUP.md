# A Writers Master Hub — AI Detector workspace update

**Do not deploy yet if your current database exists only at `/app/data/hub.sqlite`.**

The user's new Railway service was observed on December 1, 2026 to have a database at `/app/data/hub.sqlite`, while `/data/hub.sqlite` did not exist and `AWH_DB` was unset. A code update/rebuild can discard that unmounted data. Before uploading to GitHub, make a verified **off-container backup** of both `/app/data/hub.sqlite` and `/app/data/uploads/`, attach a persistent Railway volume at `/data`, safely migrate the existing database and attachments there, and then set `AWH_DB=/data/hub.sqlite`. Do not set the new path while the old database is still elsewhere. Do not delete either project/volume. Stop new writes during database migration.

## What this update does

- Adds a **dedicated AI Detector page** to administrator, editor, account owner, and assigned writer dashboards.
- Lists only orders each role is already allowed to see and links each order's **latest undeleted final/revision file** to a score.
- Shows score source (real connected provider or manually recorded external result), waiting/failed status, and whether the result is **above the existing 10% review threshold**.
- Uses the existing Grammarly AI Detection API (Beta) workflow: Run AI check / Check result. The interface **does not invent scores**.
- Preserves existing file-specific 10% workflow hold; optional strict mode requires a new valid score for the latest document.
- Scanning an older superseded upload now returns a clear error.
- Keeps role-scoped file access and existing database schema. No database or files are in this package.

**This is not a new, self-trained detector**. It is a branded interface to an authorized AI detection service. An accurate 10% probability cannot be derived from simple word-pattern rules. Without a valid provider token, the site displays **Not connected** and supports manual recording of independently obtained results in order review.

## Installation, only AFTER data migration is confirmed

1. Extract the ZIP. Back up the existing code/GitHub commit and separately back up the live persistent database and uploaded files.
2. In the **new** GitHub repository connected to the **new** Railway service, replace only `server.py`, `index.html`, `assets/app.js`, `assets/styles.css`, keeping exact existing paths. **Do not touch your old Railway account.**
3. Commit the changes; Railway deploys as before. Do not replace `Dockerfile`, `railway.json`, `main.py`, or `bootstrap_admin.py` from the working deployment.
4. Hard refresh your website (Ctrl+Shift+R); log in as admin or writer; select **AI Detector** from the sidebar.
5. If you have authorized API entitlement, set `AWH_GRAMMARLY_AI_TOKEN` to an authorized bearer token from your organization in the **new** Railway service Variables; do not paste it into GitHub or chat. OAuth token scopes must include `ai-detection-api:read` and `ai-detection-api:write`. Tokens may expire. A normal Grammarly account or document link is not an API token. Configure proper authorized OAuth renewal if using this at scale.
6. Keep `AWH_AI_GATE_ENABLED=0` initially. Only enable `AWH_AI_GATE_ENABLED=1` after a real supported sample document is successfully checked end-to-end and the team understands that missing results will prevent submissions.

## Test

- Create or use an authorized test order (with no sensitive client documents). A writer uploads a .txt or .docx **final** file; open AI Detector.
- Without a token, the page must say Not connected, never show a fake percentage.
- With real authorization and a supported upload, click **Run AI check**, confirm sharing with Grammarly, then **Check result** after processing. The file must be <=4MB, word count >=30, and extracted text <=100,000 characters per provider docs.
- A real score >10% should flag the file and prevent status `In Review` and `Approved` until a newer version is reviewed. No automatic fine is applied.
- Upload a newer revision and confirm the previous file's score does not count toward the latest upload. Test writer versus other writer access.

## Known limits and safeguards

- Official Grammarly AI Detection API Beta supports .doc, .docx, .odt, .txt, .rtf only (not PDF or PPTX directly) and up to 4 MB. Existing uploads may have larger limits, but not the detector.
- The provider's percentage is an estimate of model-pattern matches, **not a proven proportion of AI authorship**; false positives and false negatives occur.
- Do not impose fines, reject a person, or make misconduct accusations solely on a detector percentage. Keep human review and an appeal process.
- External scan sends uploaded content to Grammarly after explicit user confirmation. Obtain client consent and review confidentiality/data processing terms before enabling it.
- A provider token being set is not proof it is valid; production scanning must be verified on the deployed site.

Docs: https://developer.grammarly.com/ai-detection-api.html
