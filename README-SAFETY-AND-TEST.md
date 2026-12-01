# A Writers Master Hub — Sentence-level editorial diagnostic v3

**What this fixes**

The prior 1000-word known AI-generated test file was 0/100 with 0 of 75 sentences flagged because the local checker searched only for repetition and very regular prose. This code adds conservative checks for broad claims without a specific example, vague recurring framing, and missing evidence markers. The signals flag **editing questions**, **not AI authorship**. A style-based checker **cannot determine whether a passage was AI-generated or paraphrased by AI**.

Verified *locally* against the provided known AI-generated test document:
- 1,000 readable words; 75 sentences read.
- Previous method: 0 pattern points and 0 sentences flagged.
- Updated method: **21 pattern points and 20/75 sentences (26.7%) flagged for editorial review**.
- This test is NOT a validation of AI detection accuracy. The scores are not probabilities. Some genuine human documents will be flagged; many AI-generated documents will not. No fine or authorship verdict should be based on them.
- Existing >5% sentence-alert workflow will apply after **Recheck full document** and send in-app notifications according to your installed `server.py`. The current 35-point strict hold remains unchanged.

**How to install — only after storage safety is resolved**

1. In the new Railway service's Console, read-only check: `echo "${AWH_DB:-UNSET}"; ls -lh /app/data/hub.sqlite /data/hub.sqlite 2>/dev/null`.
2. If the live database is still at `/app/data/hub.sqlite`, **do not redeploy**. First create a verified off-container backup of the SQLite database AND all `/app/data/uploads` files, migrate both to a separate persistent volume mounted at `/data`, set `AWH_DB=/data/hub.sqlite`, and verify order/account access across a redeploy. A backup remaining inside `/app` is insufficient.
3. Replace **only** `local_ai_review.py` at the root of the *new* site's private GitHub repository with the file in this ZIP; do not upload any data, database, uploaded client files or passwords.
4. Commit; wait for Railway **Active** and successful startup logs.
5. Open your website, go to **AI Detector**, find **Order 4444**, click **Recheck full document** (old database results are retained until a recheck). Confirm the new result and try downloading the PDF report.

**What this does NOT do**

- It does not provide an AI-generated percentage or determine human vs AI authorship.
- It cannot recognize all paraphrases or prove plagiarism.
- It does not install a trained text classifier, change the strict 35-point rule, or delete existing scores.
- It does not override permissions, apply fines, or modify finance, orders, users, or the payment month setting.
- It is not tested on your live website. Thorough acceptance and fairness testing are essential before using results to make staff decisions.

**For genuine AI-authorship research:** adopt a separately trained detector, test it on a diverse holdout set of confirmed human and AI-written papers (including rewritten/paraphrased examples), evaluate precision/recall and false-positive rate by genre/language, and use document revision history and human review. Pretrained models are fallible, especially on unfamiliar models and paraphrases. A local stylistic score can at most guide discussion.
