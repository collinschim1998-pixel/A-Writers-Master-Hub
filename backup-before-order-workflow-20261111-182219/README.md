# A Writers Master Hub — Order Numbers, Cancellations, Revisions & Payouts

This is a locally hosted orange-themed task and earnings management portal for legitimate proofreading, coaching, formatting, and research-support services. It is **not** a hosted SaaS service and **does not move money automatically**.

## What's new

- Every order now has a unique, searchable **order number**. Legacy orders automatically receive an identifier such as `AWM-000123`; their original database ID is preserved.
- **Bidders** record their own order number, date received, billing unit (pages/slides), quantity, USD amount, and Normal/Urgent priority. The USD→KSh rate is read-only for bidders and editors and defaults to 123 unless an admin changes it. Recorded orders appear in `New` status pending editor preparation.
- **Admin/editors** prepare the title, service, deadline, full instructions, and any supporting attachments **before** assigning a writer. The assignment form can also upload additional instructions *before* it assigns and notifies the writer.
- **Cancellation** is available for bidders to cancel their own **unassigned** orders, and for admins/editors to cancel any unpaid order. Cancellation is a **soft delete**, not permanent erasure: the order and its audit trail remain in the **Cancelled** filter, and the cancelled order is excluded from payable totals. Orders with recorded payments must have their payment records reviewed/reopened by admin first.
- **Revisions can be requested even after Approved/Delivered.** Editors/admins and the original client or bidder can request changes after an assignment. An assigned writer then resubmits; the order can be approved and delivered again. **Existing paid records remain paid** during revisions so no duplicate payout is created.
- **Only admins** can click **Mark writer paid** or **Mark bidder paid** (or undo a recorded payment). The finance page now shows **Paid and Unpaid** totals separately for both roles. A mark is only a manual accounting record, not a payment processor.
- Existing PDF, DOCX, PPTX, XLSX, image and other supported task attachments remain accessible. Max 20 MB per file (10 at a time), accessible by the intended users.

## Example

If a bidder records a USD $4 order with the administrator's KSh 123/USD rate:

- Order income = $4 × 123 = **KSh 492**
- Bidder commission = KSh 492 × 10% = **KSh 49.20**
- A writer assigned 4 slides at KSh 25/slide earns **KSh 100.00**
- Business balance before other expenses = **KSh 342.80**

All order exchange rates are snapshots taken when orders are recorded; changing the admin default applies to *new* orders only.

## Recommended: update an existing site without losing data

1. **Stop your server** by pressing `Ctrl+C` in the Command Prompt that runs A Writers Master Hub. Close other website server instances.
2. Make an extra copy of `C:\Users\Administrator\Downloads\A-Writers-Master-Hub\data` for safety (both `hub.sqlite` and the `uploads` folder). Do **not** delete this folder.
3. Download **A-Writers-Master-Hub-Order-Workflow-UPDATE.zip** and choose **Extract All**.
4. Open the extracted folder, run **APPLY_UPDATE_WINDOWS.bat**.
5. At `Installed website folder`, press **Enter** if the displayed path is your existing `C:\Users\Administrator\Downloads\A-Writers-Master-Hub`; otherwise paste your actual folder path.
6. Enter **YES** (all capital letters) after verifying the destination path.
7. Wait for `SUCCESS: Order workflow update installed`. If you see a `COPY ERROR at ...` line, do not delete your data; share the error text.
8. Start the website in the **original folder** via `START_HERE_WINDOWS.bat`. Browse to <http://127.0.0.1:8000>, and press `Ctrl+Shift+R` in Chrome to load the new JavaScript.

The updater backs up overwritten code files and the existing `hub.sqlite` to a dated folder under your installation directory. It **does not overwrite any file in `data`**. Database tables and missing fields migrate safely when the updated server starts. Keep your backup until you verify everything.

### What to test

1. Log in as the **administrator**. Create one bidder and one writer under **Team accounts**, if you haven't already.
2. Go to **Finance & payouts**, confirm the USD/KSh rate, and change it if needed.
3. Log in as **bidder**, click **Record order**, enter an order number, date, Pages/Slides, quantity, USD amount and priority. For example, $4 at KSh 123 shows KSh 49.20 commission.
4. Log in as **editor or administrator**. Find the order by number. Click **Add instructions, files & deadline**. Save the full instructions, choose a future deadline, upload any reference files, and then click **Assign writer**. Enter writer CPP and quantity.
5. Log in as **writer**. View the task, download its files, upload the edited work, submit it for review.
6. Log in as **editor**, approve and mark delivered. Then click **Request revision — reopen completed**, enter the revision note and optionally attach feedback files. The writer can resubmit.
7. Log in as **admin**. On **Finance & payouts**, click **Mark paid** next to a bidder or writer. The amount moves to the Paid total and leaves Unpaid. The bidder/writer has no payment-editing controls.
8. Create another bidder order with a different order number; before an editor assigns it, choose **Cancel incorrect order**. It will remain in the **Cancelled** filter and no longer count as income or unpaid commission.

## Fresh installs

For a fresh installation only, extract the **FULL.zip** archive, open the `A-Writers-Master-Hub` folder and run `START_HERE_WINDOWS.bat`. It will install dependencies, prompt for your initial admin account if none exists, and start the server. Your website remains at <http://127.0.0.1:8000> while the black window stays running. The FULL version does not include your existing database, uploaded files, or passwords.

## Important safety and accounting limitations

- This is a **local development/operations prototype**, not yet security-hardened for public Internet hosting. Use legitimate editing, coaching, formatting, and research support and comply with applicable academic integrity requirements.
- Passwords are hashed, but there is no email password-recovery service, no automated invoices/bank transfers/M-Pesa transfers, and no malware scanning for uploads.
- The 'Paid' setting is a record that a human administrator made a payment, not proof of transfer. It can be undone by the admin if entered incorrectly; payment actions and cancellations are logged on the order's message/audit panel.
- No forex rates are fetched online. The admin types the rate; each order stores its rate.
- Cancellations are soft deletes. Permanent removal is intentionally disabled to protect the order and payment history.
- Store copies of `data/hub.sqlite` **and** `data/uploads/` in a secure location. Back up with the server stopped.
- Do not share passwords in screenshots.
