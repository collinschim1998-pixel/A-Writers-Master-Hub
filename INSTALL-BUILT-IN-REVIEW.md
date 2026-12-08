# A Writers Master Hub — Built-in Writing-Pattern Checker

**Version: December 1, 2026**  
**No Grammarly, ZeroGPT, paid scanning API, or external sending required for the built-in review.**

## What the new feature does

- Adds **Built-in AI Pattern Checker** to the existing AI Detector screen for administrators, editors, account owners, and assigned writers.
- Automatically reviews a writer's newly uploaded **final** or **revision** file when supported.
- Lets authorized staff click **Run built-in check** or **Recheck with built-in checker** for the latest file.
- Extracts readable text from **TXT, DOCX, searchable/text-based PDF, or PPTX**, up to **6 MB** each.
- Reports a **writing-pattern score (0–100 points)** with explanations for repeated generic transitions, repeated four-word phrases, repeated sentence openings, uniform sentence/paragraph lengths and unusually low vocabulary variety.
- Suggests a **human review at 35 or more points**. This is NOT a percent of AI-generated text, and cannot establish who wrote the text.
- Stores file-specific results in a new `local_ai_reviews` SQLite table, with the file SHA-256 for provenance. Old reports cannot clear or classify newer files.
- Limits access by the **existing order permissions**. Writers can only view their own assigned orders.
- Notifies order managers when a *new uploaded file* triggers human review. No automatic fine or misconduct accusation. File upload is not blocked by the heuristic.
- Still supports optional external Grammarly checks already present in your older release, but **they are not required** for the built-in checker.

### Why this is not labeled a true "AI percentage"

A simple offline heuristic cannot reliably determine the fraction of text written by AI. Human-written academic work may be polished, repetitive, uniform or templated, too. False positives and negatives are expected. Scores here represent the number and weight of **style-pattern observations**, not a reliable authorship probability. **Do not apply a 10% AI threshold to this local score.** Your old real-provider AI threshold is a separate feature.

## CRITICAL: preserve your new Railway database before updating

Your **new** Railway service (`beneficial-illumination`) previously showed:

- Existing database: `/app/data/hub.sqlite`
- No file at `/data/hub.sqlite`
- `AWH_DB` variable unset

That means you may lose the database on your next rebuild. **DO NOT deploy this update until you have a verified off-container backup of `/app/data/hub.sqlite` AND `/app/data/uploads/`, and have migrated them to a persistent Railway volume.** Do not simply set `AWH_DB=/data/hub.sqlite` before moving the actual data. Stop new submissions during migration. Do not assume a Railway volume backup includes unmounted `/app/data` files.

You can use Railway's Console to check existing storage without modifying it:

```bash
ls -lh /app/data/hub.sqlite /data/hub.sqlite
```

To inspect the backup needs, list file sizes (read-only):

```bash
du -sh /app/data /app/data/uploads 2>/dev/null
```

For a backup/migration, use a secure file-transfer method that you can verify, such as a container-to-local transfer tool supported by your Railway account. Ensure the **SQLite database and its WAL/SHM state are consistent** (stop writes and use SQLite's `.backup` API for the database). Keep an independent copy before attaching the new volume, since attaching a volume may require a redeployment. If you don't have a reliable export path, do not deploy yet.

## Installation AFTER backup and database migration

1. Download and unzip **A-Writers-Master-Hub-BUILT-IN-AI-Checker-UPDATE.zip**.
2. Open your **new** private GitHub repository connected to Railway project `beneficial-illumination`. Do not update the old Railway account.
3. Upload these extracted files, keeping their exact relative paths:

```
server.py
local_ai_review.py         <-- NEW (required)
requirements.txt          <-- MODIFIED (adds pypdf)
index.html
assets/app.js
assets/styles.css
```

4. Commit your GitHub changes. **Do not upload your `data/` directory, the SQLite file, files containing customer work, passwords, API keys, or test databases.**
5. Keep your existing Railway `Dockerfile`, `main.py`, `railway.json`, `bootstrap_admin.py` and volume unchanged. Do not reinitialize your administrator.
6. Confirm the newest Railway deployment says `Active` and the logs show `Application startup complete`.
7. Open your new website, press **Ctrl + Shift + R**, sign in as admin/owner/writer, and go to **AI Detector / Built-in AI Pattern Checker**.
8. Try a non-sensitive TXT or DOCX test file (at least **180 words and 7 sentences**). Upload as **Completed work** or **Revision** on a test order. The built-in report should appear on the page.
9. Confirm existing writer records, orders, payments and attachments remain present after the update.

### Railway settings

- `AWH_DB=/data/hub.sqlite` **only after the existing database was securely migrated to `/data`**.
- `AWH_SECURE_COOKIES=1` for HTTPS.
- `AWH_AI_GATE_ENABLED=0` **recommended for this built-in-only setup**. `1` is the old strict **external score** gate; turning it on without real external results can stop writer submissions. The built-in points are not used as external AI percentages.
- **No new API key is required.**

### Technical testing performed

- Python and JavaScript syntax checked.
- TXT, DOCX, text-based PDF, and PPTX extraction tested with generated sample files.
- The checker flagged deliberately repetitive sample text, but it makes no validated accuracy claims.
- FastAPI TestClient: authenticated writer scan, automatic scan on writer upload, order-scoped access denial for an unrelated writer, retention of accounts, latest-version enforcement and readback from the SQLite table.
- **Not tested on your live Railway service**; no changes were made to your Railway project or its database.

## Limitations

- DOC (old Word binary), scanned PDF images, ODT, XLSX, and photos are not supported by the built-in checker. It does not perform OCR.
- Pages containing too little readable text return `Not enough readable text` instead of making a guess.
- A low score is NOT proof a writer did not use AI, and a high score is NOT proof a writer did.
- Avoid penalizing staff based only on heuristic flags. Examine references, drafting history, claims, citations, and the writer's explanation.
- More advanced detection would require a trained, validated model with representative data; the model would still have limitations and false positives.
