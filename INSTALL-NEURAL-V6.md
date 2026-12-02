# AWMH V6 — pretrained academic classifier integration

**What this is:** V5 with an optional pretrained DeBERTa academic-writing classifier, not a replica of Turnitin. Source/model card: https://huggingface.co/desklib/ai-text-detector-academic-v1.01 (MIT; model publisher's architecture and training-domain description). Model weights are NOT bundled. The classifier is loaded from a local directory using safetensors only, without remote Python code. Document content stays on your server. The provider describes limitations for advanced paraphrasing/adversarial modifications. No separate neural paraphrase model is included. Existing statistical dual-stage mode remains available when neural mode is not configured.

**Important:** The attached article-review text is an evaluation sample, not a training feature. V6 does not hard-code its wording, author, topic, citations, or any score. The model's output has NOT been measured on this sample because weights and Transformers were not available in the build environment. No promise of 100% detection. A model's flagged-word share and confidence are distinct from a measured proportion of AI-authored text; neither establishes authorship. The provisional 0.95 screening cutoff is not an independently validated false-positive rate. Validate against human, AI and AI-paraphrased samples, including note-format reviews and multilingual writers, before operational use. Keep model flags advisory, not automatic fines or rejection. Existing editorial review holds are separate.

## 1. Protect production first
Verify `/data` is a persistent Railway volume and that the running `AWH_DB` is `/data/hub.sqlite`. The previously observed `/app/data/hub.sqlite` was not proven persistent. Take a verified external backup of SQLite (use SQLite backup API) and uploads before deploying or changing paths. Migrate data first if needed. Do not upload data, model files, secrets or backups to GitHub. This ZIP does not contain a database or startup credentials.

## 2. Test on your Windows computer first (recommended)
Extract the ZIP to a new folder and open a Command Prompt there. Use Python 3.12 and an isolated virtual environment. Model weights are approximately 1.7 GB at FP32, plus runtime/dependencies. Allow several GB of disk and RAM; CPU scans can be slow. Actual resource use is unmeasured. A Railway trial may not have enough resources; don't enable the model on production until a test environment completes a scan reliably.

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch
python -m pip install -r requirements.txt -r requirements-neural.txt
```
Open the model card above, review its license and Files/version history, and copy the exact trusted 40-character commit SHA. Replace the placeholder below with that SHA (do not include angle brackets).

```bat
python prepare_neural_model.py models/academic-detector --revision EXACT_40_CHARACTER_SHA
set AWH_NEURAL_MODEL_DIR=%CD%\models\academic-detector
set AWH_NEURAL_MODEL_REVISION=EXACT_40_CHARACTER_SHA
set AWH_NEURAL_REVIEW_THRESHOLD=0.95
python scan_neural_test.py "C:\path\to\article-review.txt"
```
Save the article review pasted into chat as a UTF-8 TXT file for this test; no need to edit the wording. The CLI prints real model results only if inference succeeds. `UNAVAILABLE` means no score was obtained. Test the earlier known AI-generated DOCX too, and a separate known-human document. Do not tune the model merely to pass either positive example. Verify the full classifier on an independent labeled collection. Exact revision recorded in the report is the configured revision; maintain verified matching weights in that local directory.

## 3. Deploy website code after protecting data
Use the current V5 ZIP contents plus the new V6 files: upload the root Python files, requirements and HTML plus `assets/app.js` and `assets/styles.css` to their correct paths. Preserve the existing bootstrap, main, Dockerfile, Railway config and any unrelated code. V6 code works without neural dependencies when neural mode is unset. Do not set the model directory yet. Confirm V6 frontend cache tag `20261202-neural-scanner-v6` in `/app/index.html` and test normal portal behavior.

## 4. Optional model runtime on Railway
Only after a separate test deployment demonstrates adequate memory/disk and latency. The example `Dockerfile.neural` installs CPU PyTorch and Transformers; compare it with the existing Dockerfile/start command, preserving correct bootstrap and port. If suitable, rename to `Dockerfile` and commit; ensure Railway uses the Dockerfile builder. This is not tested in Railway. The model dependency packages are large. Do not install dependencies manually in a live ephemeral container and expect them to survive redeployments. On a persistent volume, download the weights once in the service Console using `python prepare_neural_model.py /data/models/academic-detector --revision EXACT_40_CHARACTER_SHA`. Confirm the model directory is complete, then add these Railway service Variables (replace SHA):

```env
AWH_NEURAL_MODEL_DIR=/data/models/academic-detector
AWH_NEURAL_MODEL_REVISION=EXACT_40_CHARACTER_SHA
AWH_NEURAL_REVIEW_THRESHOLD=0.95
AWH_LM_THREADS=2
```
Do not run GPT-2 and the neural model together on a small instance. Remove/unset `AWH_LM_MODEL_DIR` when testing neural inference. Use one application worker for SQLite and model memory. If the server runs out of memory or requests time out, disable neural mode and use a dedicated adequately sized worker/service after further engineering. Current inference is synchronous and serial; it returns BUSY rather than queueing unlimited requests. Long text has a 5,000-word contextual cap and windows exceeding 768 model tokens produce UNAVAILABLE instead of silently truncating text. Unsupported/short texts need review. No real-world speed/accuracy guarantee.

## 5. Use the scanner
In Private AI Scanner, paste the article review or upload a file. Existing order uploads still run the scanner; existing results require Recheck full document. Cyan highlights are contextual generation-review flags; separate paraphrase percentage displays Not available in neural mode. Existing >5% flagged-sentence notifications remain advisory for order scans, not private scans. PDF reports show model revision, threshold, mean score and flagged shares. Keep all-time payment reports and existing permissions.

## Tests and limitations
Python compilation, JavaScript syntax, V5 scanner permission/PDF smoke tests and mocked neural scoring/missing-model tests passed in the development environment. No real DeBERTa inference, weights download, Railway deployment, measured accuracy, or 100% result was verified. Reviewers should evaluate content, evidence, process and author explanations independently of model scores.
