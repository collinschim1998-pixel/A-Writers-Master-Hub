# A Writers Master Hub — strict built-in document review

Release: 1 December 2026 · Code-only GitHub/Railway update

## What changed

- Removed the Grammarly document, Grammarly grammar checker and ZeroGPT links/buttons from the order's Quality review area.
- Disabled both external AI-scan endpoints and retired the manual external-score submission endpoint; historical data remains in the database for audit purposes.
- When an assigned writer uploads a draft, final file or revision (TXT, DOCX, text-based PDF, PPTX; up to 6 MB), the site immediately runs its **own on-server writing-pattern analysis**. It never calls an external AI detection provider.
- While uploading and analyzing, the writer sees **Uploading and checking writing patterns…**.
- Once the server responds, the writer is taken to the AI Detector page and shown an automatic report. Repeated/formulaic **exact excerpts from the uploaded text are highlighted in orange** with specific revision suggestions. This is an in-browser report; the original document is NOT edited or highlighted in place.
- If the built-in **writing-pattern score is 35 points or more**, submission is held for revision or a documented human review. That is a score **out of 100 STYLE POINTS, not 35% AI-generated**. Short, unreadable or unsupported documents also require a manager review to proceed.
- Only an authorized editor/account owner/administrator may log an exception, with a justification of at least 30 characters. Exceptions apply to **one uploaded file**, not future revisions. Writers cannot approve their own exceptions.
- The latest file must pass the check or have a documented human exception before it may advance to In Review/Approved. The backend enforces this rule; modifying browser controls does not bypass it.
- Old users, orders, attachments and historical financial data are preserved by additive database tables. This ZIP contains **no** database, credentials, or uploaded files.

**Important limitation:** A rule-based writing-pattern checker does **not** reliably determine whether text was written by AI. The highlighted passages are **possible editing concerns**, not an authorship verdict. Do not automatically impose fines, reject writers, or accuse anyone based only on this score. This design avoids inventing an AI percentage.

## CRITICAL: Your Railway database was not in permanent storage

Your screenshots from the new Railway account (`beneficial-illumination`) showed the existing database at **`/app/data/hub.sqlite`** and no database at `/data/hub.sqlite`. A GitHub push/redeploy can replace ephemeral files and lose your writers and orders.

**DO NOT DEPLOY THIS ZIP UNTIL YOU HAVE:**
1. Made and verified an independent **off-platform** backup of the live `/app/data/hub.sqlite` file and the entire `/app/data/uploads/` folder (if present).
2. Created/attached an actual Railway persistent volume mounted at `/data`.
3. Migrated the existing database and uploads from the off-platform backup to that volume. Check records before proceeding. Keep an independent recovery copy.
4. Set `AWH_DB=/data/hub.sqlite` in the website service's Railway Variables, and verify this points to the volume's existing migrated database (not an empty new database).
5. Confirm your administrator, writers, orders, and files are intact after a controlled restart. Do not delete the old volume/files or overwrite the existing database with a blank one.

**Do not attach a volume or set `AWH_DB` until the OFF-PLATFORM backup has been confirmed; the mount/setup can redeploy the service.** If unsure how to export the existing container files, ask for a step-by-step database migration before updating website code. Railway's service Console is not itself a permanent backup.

## Install ONLY after the database is protected

1. Download and extract the ZIP (do NOT upload the ZIP itself).
2. Open the **private GitHub repository connected to your new Railway service**, not the old production website's repository.
3. Replace these files in their existing locations:
   - `server.py` at repository root
   - `local_ai_review.py` at repository root (new/existing built-in checker module)
   - `requirements.txt` at repository root (includes `pypdf` for text PDFs)
   - `index.html` at repository root (updated cache-busting asset links)
   - `assets/app.js`
   - `assets/styles.css`
4. Keep the existing `Dockerfile`, `main.py`, `railway.json`, `bootstrap_admin.py`, recovery scripts, and other code unchanged. **Never upload data/, .sqlite files, passwords, email keys, or API tokens to GitHub.**
5. Commit. After Railway builds, check `Deployments -> Logs` for `Application startup complete`.
6. Open the site, press **Ctrl+Shift+R**, sign in, and open an assigned writer order.
7. Upload a harmless example TXT or DOCX with repeated transitions: a progress notice should appear; the AI Detector page and highlighted report should open automatically.
8. Try `Submit for review` on a flagged test file: it should be held. A revised file that clears the local flags can proceed. An authorized manager can record a documented file-specific exception if a flag is misleading.
9. Test a second writer cannot see another writer's report, and test that a revision does not inherit the previous file's exception.

No Grammarly API key is needed. You may remove `AWH_GRAMMARLY_AI_TOKEN` after confirming no other part of your system needs it. The old `AWH_AI_GATE_ENABLED` variable is no longer used for this built-in-only check: it is enforced by the server regardless.

## Known limits

- Supported: text-based TXT, DOCX, PDF, PPTX (up to 6 MB per scanned file). Scanned/image-only PDFs, DOC/RTF/XLSX/images, encrypted PDFs, and files with too little readable prose cannot be assessed automatically. Managers must document a human review to allow submission.
- Findings come from repeated wording, sentence openings, formulaic phrases and uniform structure, not a trained or validated authorship model. A low score does not prove human writing, and a high score does not prove AI use.
- Large file extraction takes server CPU; leave Railway on a single replica for the existing SQLite application. Add upload malware scanning, rate limiting, privacy safeguards, and a security review before handling sensitive documents in production.
- Orange highlights are excerpts in the website report, not annotations saved into the original DOCX/PDF.

## Local tests

- Verified upload -> automatic review -> actual highlighted excerpt -> backend hold.
- Verified writer cannot issue a manager override; authorized manager can with a reason.
- Verified override does NOT apply to a newer revision.
- Verified SQLite users/tasks survive additive schema initialization.
- Verified JS parses and website route loads; real Railway browser verification still required.
