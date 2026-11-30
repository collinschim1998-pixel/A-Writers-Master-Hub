# A Writers Master Hub — Account Owner Workflow Update

This update builds on the **PDF Income Reports** release. It is designed for an existing Railway-hosted installation. No database or user information is included.

## Changes

- Account owners may **create, edit, archive and restore** their own source accounts. They cannot transfer their accounts to another owner; only the administrator can do that.
- Owners may approve and process **their own source-account orders**. The review sequence is: **In Review → Good Work / Approved → Delivered → Sent to Client → Finished**. Only the **Finished** action confirms client payment and starts the 14-day hold.
- They can mark their **own team writers and bidders** as paid or unpaid. This **records** a payout; it does not transfer funds. Only the administrator can record payments for another owner's workers. Administrators receive a notification when an owner records a payment.
- In the order's **Quality review** section, open the QuillBot and ZeroGPT website links, manually record results, and select **Good work — Approve** or **Issues found — Revise**. No automatic scanning has been implemented. The reviewer is asked to document an approval if the most recent results exceed 14% AI-likely text or report at least one writing issue. A screening score is **not proof of AI authorship**.
- Administrators and account owners can record **documented fines**, with an amount, recipient and reason. Owners may fine only people on their own team, and their fines must refer to one of their orders. No fine is automatically charged or deducted from external payments; only authorized, lawful and contractually agreed fines should be recorded. Owner fines are visible to the administrator. Owners may waive only fines that they recorded.
- Requests for revision remain possible after delivery and recorded client/staff payment, without erasing those records.
- Monthly PDF income statements, Resend email alerts, previous CPP and bidder calculations, attachments, and the orange interface remain included.

## Safe update for Railway

1. **Back up** the current Railway `/data` volume, including `hub.sqlite` and `uploads/`. Keep the existing project and volume.
2. Download and extract **A-Writers-Master-Hub-Owner-Approval-UPDATE.zip** to your computer. **Do not upload the ZIP file itself** to GitHub.
3. Open the private GitHub repository connected to your live Railway service.
4. Replace at the **repository root**: `server.py`.
5. Replace inside the existing `assets/` folder: `app.js` and `styles.css`.
6. Commit the changes. Railway should start a new deployment automatically. Check **Deploy Logs** for errors and verify the new deployment is **Active**.
7. Open the site and press **Ctrl + Shift + R** to clear its old cached JavaScript and CSS.
8. Log in with an **account owner** account and test creating a source account, reviewing one test submission, and marking a test payment. Check that another owner does not have access to it.
9. Verify your `/data` volume is mounted, and that database records and attachments remain accessible. If the deployment fails, restore the code from the prior GitHub commit. Do not delete the volume.

No Railway variable changes are required for this update. Your existing `RESEND_API_KEY`, `AWH_EMAIL_FROM`, and `AWH_PUBLIC_URL` settings can stay in Railway Variables (never in GitHub).

## Quality and revision messages

**Quality issues:** “Your submission needs revision. QuillBot identified writing issues that require correction. Please review grammar, sentence clarity and formatting, then upload the updated document for another review.”

**AI review concern:** “ZeroGPT flagged sections of the submission for further review. This is a screening result, not proof of AI use. Please review the indicated passages, verify the originality and clarity of your work, and resubmit an updated document with relevant supporting reports.”

**Fine notice:** “A fine has been recorded for this order after a manual review. Please check the documented reason and amount in your account. If you disagree, contact your account owner or the administrator.”

Do not apply automated financial penalties based only on an AI detector or grammar tool; results require human verification.

## Limitations

- External QuillBot and ZeroGPT checks are **manual**; buttons are links and a form for recording reviewed results.
- “Mark paid” is bookkeeping; money is transferred separately.
- The 14-day Available stage is a locally calculated estimate, not a confirmation of external-platform payout.
- Live deployment has not been tested with your Railway account or sensitive customer data. Verify permissions before production use.
