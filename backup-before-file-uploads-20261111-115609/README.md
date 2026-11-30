# A Writers Master Hub — Task Files Update

This update adds **file attachments** to the existing orange CPP and Bidder edition of A Writers Master Hub. Editors can upload assignment instructions and reference materials; writers can download those files, upload draft/final/revision documents, and submit their work for editor review. Existing CPP, 10% bidder commissions, KSh/USD conversion, accounts and notifications remain in place.

## Update an existing Windows installation (recommended)

1. **Stop the site server first** using `Ctrl+C` in the Command Prompt window running the website.
2. Keep a backup of the entire `A-Writers-Master-Hub` folder, especially its `data` folder. Do not delete your original installation. **Do not send your `data` folder or database to anyone** because it contains account details and private documents.
3. Download the **FILE-ATTACHMENTS-UPDATE** ZIP, right-click it, select **Extract All**, and open the extracted update directory.
4. Double-click `APPLY_UPDATE_WINDOWS.bat` **inside the extracted update directory**. Press **Enter** if the displayed default matches your actual website installation path. Type **YES** and press Enter to confirm.
5. The updater backs up your current code and database, updates `server.py`, `assets/app.js`, `assets/styles.css`, `README.md`, and `requirements.txt`, but **does not overwrite `data/`**. Any existing files in `data/uploads/` are preserved.
6. Return to your original installed folder and double-click `START_HERE_WINDOWS.bat`. It installs the `python-multipart` dependency on the first run. If prompted for an admin account, use your existing login; don't make a new installation.
7. In Chrome, open **http://127.0.0.1:8000** and press **Ctrl+Shift+R** to load the new interface.

If the updater stops with `COPY ERROR`, send a screenshot showing that line. The updater attempts to restore the earlier code files from its backup. It never intentionally modifies your existing `data` folder. If pip is missing, use `py -m ensurepip --upgrade`.

## Uploading an editor's assignment files

- Log in as **Administrator** or **Editor**, choose **New task**, and fill in the title, service, deadline, page/slide quantity, CPP, writer and pricing.
- Use the new **Attach order instructions and reference files** control to select one or more Word, PDF, PowerPoint or other supported documents before you click Save.
- For an existing task, open the task and click **Assign to writer**. The assignment dialog contains **Add instructions or reference files for the writer**.
- You can also open any active task, find **Task attachments**, select **Instructions**, **Reference material**, or **Editor feedback**, and upload more files.
- The assigned writer receives an in-app notification and can find the files in **My assignments → task → Task attachments**.

## Uploading a writer's documents

- Log in as **Writer**, open the assigned task and click **Start task**.
- Under **Task attachments**, select **Draft**, **Completed work**, or **Revision file**, choose files, then **Upload selected files**.
- Alternatively, when selecting **Submit for review** or **Resubmit revisions**, attach one or more documents along with the work summary. The files are uploaded **before** the status changes to **In Review**.
- Editors can download these files, review the work and request revisions. Attachments remain linked to that task after the server restarts.

## File limits and access

- Allowed extensions: `.pdf`, `.doc`, `.docx`, `.ppt`, `.pptx`, `.xls`, `.xlsx`, `.txt`, `.rtf`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.odt`, `.odp`.
- Maximum **20 MB per file**, up to **10 files per submission** through the browser. Files are uploaded individually; if one fails, previously uploaded files remain saved and can be seen in the task.
- Files are kept inside the **original installation folder's `data/uploads/<task id>/`**. Do not move/delete this folder. Back it up together with `data/hub.sqlite`.
- Only authenticated users allowed to see the task can access its files; bidder accounts cannot download writer documents merely because they sourced the order.
- Attachments are downloaded rather than rendered directly in the web page. No automatic malware scanning or encryption-at-rest has been integrated; do not use this local-only prototype for confidential production data before professional security review and properly secured hosting.

## Existing features preserved

- CPP = number of pages or slides × agreed KSh rate per page/slide.
- Bidder commission = order USD × saved KSh/USD exchange rate × 10%.
- Administrator, Editor, Writer, Bidder, Client logins; notifications; revisions and approvals; manual payment tracking.
- **Payments are not automatic.** The website records payout status but cannot send money.

**Note:** The software supports editing, tutoring, formatting and research guidance. Ensure services comply with academic integrity requirements.
