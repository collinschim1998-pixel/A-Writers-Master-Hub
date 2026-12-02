# A Writers Master Hub — Statistical review upgrade

Based on the known-origin test update, retaining all-time payment reports, automatic upload checks, PDF reports, sentence highlights, the >5% flagged-sentence notification, and existing manager-review permissions. No database, credentials, model weights, or training corpus is included.

## 1. Safe installation

**Back up your database and uploaded documents externally first.** If `AWH_DB` is unset or your database is at `/app/data/hub.sqlite`, do not deploy until the database and uploads have been safely migrated to a persistent volume. Keep the existing service, working Dockerfile, railway.json and administrator setup. Set `AWH_DB=/data/hub.sqlite` only after the correct database is present there. Never upload the database or private documents to GitHub.

Extract this ZIP. Commit these runtime files together to the correct repository/branch: `server.py`, `local_ai_review.py`, `statistical_ai.py`, `requirements.txt`, `index.html`, `assets/app.js`, `assets/styles.css`. The optional training/setup scripts can also be committed; do not store a private corpus in the repo. Check the active deployment, refresh with Ctrl+Shift+R, and choose Recheck full document for older uploads. New supported writer files are checked automatically.

## 2. What works immediately

Ten measured features: sentence-length CV, adjacent-sentence-length variation, moving-average type-token ratio (50 words), hapax fraction, repeated trigram fraction, two-word starter diversity, paragraph-length CV, punctuation rate, average sentence length and lexical entropy. Office paragraph boundaries are preserved. The existing pattern points are a separate editorial rubric, not an authorship score. Whole-sentence highlights are editorial evidence only. Existing exact-hash test recognition remains explicitly separate from classifier predictions. At least 180 English words and seven sentences are required. TXT, DOCX, readable PDF, PPTX up to 6 MB; PDF page and extraction limits remain. A scan may use up to 120,000 extracted characters.

## 3. Optional real local perplexity

A CPU language model increases memory, build size and latency. Do not add it to a small trial deployment without checking resource limits. Test with a separate service or staging database first. CPU PyTorch plus DistilGPT-2 require substantial disk and RAM; no claim is made about your service's capacity. Only one model inference runs at a time per process; concurrent scans return BUSY for the model and keep basic stats. Long documents have a 4,096-token prefix cap; the report discloses possible truncation.

On a trusted internet-connected machine (Linux example), install dependencies:

```
python -m pip install 'torch>=2.6,<3' --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-statistical-model.txt
```

Download a pinned trusted revision of https://huggingface.co/distilbert/distilgpt2 (select an exact 40-character commit hash on the model repository):

```
python prepare_local_model.py ./distilgpt2 --revision YOUR_40_CHARACTER_COMMIT_HASH
```

The helper downloads weights/tokenizer only, not any writer text. The application uses local safetensors and `local_files_only=True` with remote code disabled. To enable it on Railway, install the two dependency commands in the working Dockerfile during build (not as ephemeral Console installs), and securely place the model directory on a persistent volume or bake the pinned model into the container image. Do not commit model weights to GitHub. Configure the path that actually exists on your server, for example:

```
AWH_LM_MODEL_DIR=/data/models/distilgpt2
AWH_LM_MODEL_ID=distilbert/distilgpt2@YOUR_40_CHARACTER_COMMIT_HASH
AWH_LM_THREADS=2
```

Use the same model ID and weights for training and production. No API token is required. If not configured, the checker says so; if loading fails or the engine is busy, it says unavailable/busy. No invented perplexity. Recheck later. The existing editorial gate remains separate; model availability does not change its decisions. Sliding-window NLL scores each predicted token once, exponentiates the mean to compute perplexity, and records token/window loss variability. Lower perplexity is only predictability, not AI proof.

## 4. Train and calibrate a separate classifier

No valid human/AI training corpus was supplied. Obtain consented, verified, matched-topic and matched-genre human and machine-written examples, including paraphrases. Include multiple model families, authors, non-native writers, and writing styles. Keep related prompts, writers, texts, drafts and paraphrases in the same group and split. Do not train on the known test file to claim independent performance. Keep private samples off GitHub. Prepare a CSV with columns:

```
path,label,group,split
human/example.docx,human,author_topic_001,train
ai/example.txt,ai,author_topic_002,calibration
```

These are format examples, not a usable dataset. The utility requires at least 50 documents per class for training and 30 per class each for calibration and test, with at least 10 distinct groups per class/split. These minimums are merely plumbing safeguards; a larger diverse independent corpus is needed to estimate low false-positive rates precisely. Use `train`, `calibration`, and `test`; group leakage and exact duplicate extracted text are rejected. Manually audit near duplicates and dataset labels. Install `python -m pip install -r requirements-training.txt` on the training machine. Run one mode:

```
python train_statistical_ai.py corpus.csv classifier.json --mode stats --target-fpr 0.05
```

Or, with the local language model installed and environment variables set on the training machine:

```
python train_statistical_ai.py corpus.csv classifier.json --mode lm --target-fpr 0.05
```

The trainer fits a standardized logistic regression on train only, chooses a review cutoff based on the calibration human sample, and reports false-positive rate, true-positive rate and ROC AUC on held-out test data. The output is a JSON coefficient artifact, not executable pickle. The 5% calibration false-positive *target* is not a guarantee on new documents, and differs from the existing >5% flagged-sentence alert. Inspect test results, evaluate subgroup and paraphrase performance, and reject weak models. Do not tune repeatedly on the same test set. A model score is not a measured AI-authored percentage or calibrated probability of authorship. Only if satisfied with independent validation, securely copy classifier.json to your persistent server volume and set:

```
AWH_CLASSIFIER_PATH=/data/models/classifier.json
```

The classifier contributes an independent advisory notification, not an automatic penalty or authorship verdict. Current submission holds still depend on existing editorial rules and the known test fixture, not classifier scores. Model-derived sentence-level attribution is not implemented; the highlights remain editorial findings. The model never reports a fake 100% detection rate. If the artifact is missing/incompatible, the report shows unavailable.

## 5. Verification in this environment

- Actual supplied DOCX: 1,000 words, 75 sentences in existing editorial analysis; 32/100 editorial points and 20/75 sentences flagged (26.7%); independent statistics computed. Known test origin remains 100% by exact file hash only. The extra editorial points compared with V3 reflect preserved paragraph boundaries, not a validated improvement in AI detection.
- PDF generated successfully with the statistics and model availability notes.
- Training, calibration, held-out evaluation and JSON inference exercised using synthetic software-test fixtures only; no actual accuracy result is claimed or shipped.
- Sliding-window token accounting tested using artificial logits, not real pretrained GPT-2 weights. Real GPT-2 inference, actual corpus accuracy, live notifications and Railway resource usage require deployment/staging validation.
- Python syntax and JS syntax checks passed.

Reference for sliding windows: https://huggingface.co/docs/transformers/perplexity . Research on detector robustness: https://arxiv.org/abs/2405.07940 .
