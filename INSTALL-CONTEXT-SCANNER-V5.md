# A Writers Master Hub — Contextual Scanner V5

This code-only update is based on the previous Statistical AI Review V4 package. It keeps all-time payment reports, existing order uploads, PDF reports and the editorial review workflow. It adds a private scanner and a separately trainable two-stage statistical model. It does **not** contain a trained classifier, transformer weights, customer data or secrets. It is not Turnitin or ZeroGPT, and its accuracy has not been established.

## 1. Protect your data before deployment

Your earlier Railway Console showed `/app/data/hub.sqlite`, outside the intended persistent mount. If that is still true, make a verified external backup of the database and uploads before changing any deployment. Do not merely change AWH_DB to an empty path: migrate your actual database and uploaded files to an attached volume first. Do not upload backups, data directories, models containing private training data, or passwords to GitHub. Keep one application replica for SQLite. Retain your current startup files (Dockerfile, railway.json, main.py and bootstrap_admin.py).

## 2. Install the code

Extract the update ZIP. In your private GitHub repository connected to the correct Railway service, replace or add the following at the exact paths shown:

- server.py
- local_ai_review.py
- statistical_ai.py
- window_ai.py (new)
- requirements.txt
- index.html
- assets/app.js
- assets/styles.css

The default package uses existing lightweight dependencies. Commit these files together; wait for an Active deployment and use Ctrl+Shift+R. Leave the existing `/data` volume, AWH_DB and email configuration unchanged. No additional variable is necessary for the private scanner and basic statistics. Keep the retired external AI gate disabled. Do not replace the database. The remaining scripts and guides are for offline training and local testing; they are not required to serve the website.

## 3. Private AI Scanner

The sidebar now includes **Private AI Scanner** for writers, account owners, editors and administrators. Paste English prose OR upload a TXT, DOCX, text-based PDF or PPTX up to 6 MB. Select Run private scan. A progress message appears until the server returns its result. Download PDF report before leaving the page. A private scan is not attached to an order, creates no review history or team alerts, and is not added to the training dataset. Uploads use temporary storage; the server returns the report directly. Normal HTTP/infrastructure logs and temporary request handling are subject to your hosting configuration. Do not claim compliance or absolute confidentiality without a security review.

The existing automatic scan on an order's completed-work upload remains. Recheck old files to populate the new contextual field. The previous 5% editorial sentence-review alert is retained. When the trained window model is configured, exceeding 5% of *qualifying sentences* flagged by it also sends a separate advisory team alert on orders. Neither percentage measures proven AI-written text. Private scans deliberately send no alerts. Model flags do not automatically fine or reject a writer.

## 4. How the new model works

- Approximately 300-word windows overlap by roughly half their sentence count; tail windows cover remaining sentences. The method operates on English prose with at least 180 qualifying words and seven sentences. Contextual scanning supports up to 5,000 words and 36 windows; longer documents need splitting. Sentence boundaries are approximate; headings, abbreviations and non-prose can affect them. The earlier extraction limits still apply. Do not interpret short/unsupported text as human-written.
- Stage 1 learns a logistic statistical classifier distinguishing verified human samples from AI-generated and automatically paraphrased AI samples. Stage 2 learns a separate classifier distinguishing unmodified AI outputs from automatically paraphrased AI outputs. Stage 2 labels only sentences already above the first cutoff.
- Features are sentence-length variation, adjacent length variation, moving vocabulary diversity, repeated trigrams, lexical entropy, starter diversity and other measurable V4 statistics. Paragraph variability is excluded from window features because the text is segmented by sentence. Local DistilGPT-2 perplexity is retained separately as an optional document-level metric; these new window classifiers do not use GPT-2 or transformer embeddings.
- A sentence receives the mean of scores from overlapping windows containing it. The model labels are contextual screening signals, not independent sentence probabilities. Cyan = generation review, purple = conditional paraphrase review, orange = existing editorial review. Word shares count flagged qualifying sentence words once. Only the first 100 model-flagged sentences are shown; totals include all scored sentences. The model does not compare text to a document database. The earlier exact benchmark-origin label, if shown for the known synthetic test file, is strictly separate from model output.
- Without a compatible trained JSON artifact, the interface shows NOT_CONFIGURED rather than estimating a score. If the artifact is invalid, it shows UNAVAILABLE. A zero score is not fabricated for unavailable inference.

## 5. Train and evaluate before use

Train on a local computer, not the live website. Use Python 3.10+ and `python -m pip install -r requirements-training.txt`. Prepare a manifest.csv with these columns:

```csv
path,label,group,split
samples/human_001.txt,human,topic_author_001,train
samples/ai_001.txt,ai,topic_author_001,train
samples/paraphrase_001.txt,ai_paraphrased,topic_author_001,train
```

The three rows are an illustration, not a usable training set. Labels must be supported by documented provenance. Each label needs at least 50 training documents, 30 calibration documents and 30 test documents, with at least 10 distinct groups per label in every split (330 documents minimum). Prefer a much larger, diverse corpus, including varied English proficiency, disciplines, human edits, model families and paraphrasers. Related prompts, authors, drafts and paraphrases must stay in one split. Do not include the 1,000-word evaluation benchmark in training if you wish to test on it. Use only lawful, consented data. Whole-document labels are valid only for homogeneous documents; mixed passages require independent sentence-level annotations and testing. Never treat paraphrasing alone as proof of AI use.

Run:

```bash
python train_window_ai.py manifest.csv models/context-classifier.json --target-fpr 0.05
```

The script weights windows by document, uses disjoint calibration data to select thresholds based on the maximum mapped sentence score within each negative document, and prints held-out document false-positive rate, recall and ROC AUC separately for both models. These are empirical estimates, not guaranteed rates or sentence-level validation. The second model is calibrated against unmodified AI documents and evaluated separately; it does not prove paraphrasing against all human writing. Test mixed documents and subgroup false-positive rates manually before any live use. Do not deploy an artifact that fails your quality requirements. Never tune against the held-out test set. Re-train and calibrate on new data if performance is inadequate.

After successful independent evaluation, securely transfer only the JSON model to your persistent Railway volume. Add this optional variable:

```env
AWH_WINDOW_CLASSIFIER_PATH=/data/models/context-classifier.json
```

The server reads the trained coefficients locally. No model calls leave the server. No API keys are needed. Default statistical inference is CPU-friendly; optional local GPT-2 weights are not included. For optional GPT-2 and the older document-level classifier, follow INSTALL-STATISTICAL-REVIEW.md. Neither is a prerequisite for contextual scoring.

## 6. Tests and limitations

Run `python -m pip install httpx` in an isolated development environment, then `python test_context_scanner.py` to test private scanner authentication, role access, CSRF, uploads, PDF creation, and overlap coverage. The script uses an isolated temporary database and synthetic model coefficients only to exercise the inference branch. Never install those fake coefficients in production. JavaScript syntax was checked; the live browser/Railway service was not tested. No independent detector performance or parity with Turnitin is claimed. Turnitin's public guidance itself warns that low reported proportions are less reliable (https://guides.turnitin.com/hc/en-us/articles/28294949544717-AI-writing-detection-model). The application should be used for editorial support, not automated accusations, employment penalties or academic misconduct decisions.
