# A Writers Master Hub — known AI test sample (100% documented origin)

**What this update does**

Your attached `AI_Generated_1000_Word_Test_Document(1).docx` is a previously generated, synthetic, 1,000-word test document. Its exact bytes have SHA-256 digest:

`0a5f1a368ffc9f181c53115ff1ec3b8209eee180937164f65fe7d03397952161`

The update recognises that precise DOCX file, including a renamed copy, and displays:

> **Known AI-generated TEST document — 100% by documented source.**

This is a **known-file provenance identification**, **not** a general-purpose AI-authorship detector. An original, paraphrased, or changed document will not necessarily match. The automatic sentence-pattern analysis still reports its own separate score; for this file, the latest locally tested method reported **21/100 editorial pattern points**, with **20/75 sentences** flagged (26.7%). These figures do **not** mean 21% or 26.7% AI writing. No other documents receive a 100% score solely because their writing looks similar.

The sample file is held from normal writer submission unless an authorized manager documents a manual exception; the website can notify the writer and appropriate managers on initial uploaded detection. PDF reports include the documented origin and the editorial review separately. Existing staff, orders, finances, and payments are not intentionally modified by this code update.

## Files changed

- `local_ai_review.py` — exact SHA-256 recognition and a separate source-origin annotation
- `server.py` — in-app alert, server-side hold for the known synthetic test file, source-origin annotation in PDF
- `assets/app.js` — explicit 100% **known-origin TEST** label in AI Detector, with separate pattern score
- `index.html` — cache version bump so the updated browser script loads

Do not replace other files from previous releases. This is based on the **Deep Sentence Review / PDF Alerts** release that also includes the **all-time Payments** update. If your live repository has newer work beyond those releases, merge these differences into that current version instead of overwriting it wholesale.

## Important: preserve your database before deploying

Your last Railway screenshots showed an existing database at `/app/data/hub.sqlite` but no `/data/hub.sqlite`, with `AWH_DB` unset. **DO NOT COMMIT OR DEPLOY** until you make a verified off-container backup and move the live database **and `/app/data/uploads`** to the correct Railway persistent storage. Simply setting `AWH_DB=/data/hub.sqlite` before moving data can create an apparently empty website. Keep your old service and volume intact throughout recovery.

After confirming the correct database and uploads are persistent:

1. Extract the ZIP and open your **new** A Writers Master Hub private GitHub repository.
2. Replace the four files above **at their exact locations**. Do not upload the ZIP as one file; do not upload passwords, SQLite files, or client attachments.
3. Commit and verify the new Railway deployment becomes **Active**.
4. Open the website and press **Ctrl + Shift + R**.
5. In your test order, open **AI Detector → Recheck full document** on the exact uploaded sample. Existing reports are **not** changed until rechecked. The screen will show the 100% documented-origin test label plus the existing editorial pattern score.
6. Download the PDF report; it will distinguish documented source origin from heuristic pattern findings. Test a different non-matching DOCX to confirm it does **not** receive the known-origin label.
7. Check writer, order, and payment records to confirm they remain present after restart.

## Safety and limitations

- This is not a calibrated model, nor does it identify arbitrary AI-written or paraphrased text as 100% AI-generated.
- A file byte change (including a re-save) changes the hash and may remove the known-file flag; that does not prove the content is human-written.
- Normal AI-authorship claims should rely on contextual human review, source evidence, revision history, and if used, a separately trained and validated model with measured false-positive rates.
- Do not automatically fine, blacklist, or penalize a worker based on the heuristic pattern score.
- Keep reports private; their excerpts may contain client data.
