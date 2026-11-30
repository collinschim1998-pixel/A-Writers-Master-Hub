# A Writers Master Hub — Password Recovery & Account Access Update

## What's new

- **Forgot password?** appears on the login form for writers, bidders, clients, editors and account owners.
- **My account** is available to every logged-in user, with Change Password, Request password help and Request account deletion.
- **Account owners: My team** now lists linked writers, bidders, and clients whose requests are linked to that owner. Owners can **Send reset link**, **Delete account** (deactivate), or **Restore** eligible accounts, and approve access requests.
- **Administrator** can manage account-owner accounts, editor accounts and all staff, and approve their access requests.
- **Password reset** sends a one-time link **to the account holder's email**, valid for 30 minutes. Account owners cannot see, set, or retrieve a user's password. Old sessions are revoked after resetting the password.
- **Delete account** is deliberately a soft deactivation, not hard deletion of order, payment, chat, and audit records. Users cannot log in after deactivation; managers can restore them. Unfinished orders must be resolved or reassigned first.
- A client linked to more than one account owner **cannot be globally deactivated by a single owner**. The administrator can handle the client's request after ensuring there is no active work.
- Users cannot directly delete their own accounts: a deletion request requires authorized owner/admin review.

## Apply to your existing Railway site

1. Back up your Railway `/data` volume including `hub.sqlite` and `uploads`. Confirm backups are restorable.
2. Extract **A-Writers-Master-Hub-Account-Access-UPDATE.zip** on your computer.
3. Open the **private** GitHub repository used by your active Railway service. Replace these files at their existing paths:
   - `server.py`
   - `index.html`
   - `assets/app.js`
   - `assets/styles.css`
4. Commit the four changes. Do **not** upload your local `data` folder, database, passwords, or private API keys.
5. In Railway, check the **new deployment** becomes **Active** and the volume remains mounted at `/data` with `AWH_DB=/data/hub.sqlite`.
6. Refresh your website with `Ctrl+Shift+R`.
7. Test a bidder's **Forgot password?** flow, then sign in as the linked account owner and open **My team → Access requests → Send reset link**.
8. Follow the email reset link as the bidder, choose a new password, and sign in. Confirm the old password no longer works.
9. Test **Request account deletion**, owner approval, and **Restore** with an account that has no active orders.

### Email configuration is required

Reset links are delivered only through Resend HTTPS; no passwords or reset tokens are shown to account owners. Configure in Railway Variables:

- `RESEND_API_KEY`: your private Resend sending API key
- `AWH_EMAIL_FROM`: verified sender address, for example `notifications@your-own-domain.com`
- `AWH_PUBLIC_URL`: your public HTTPS Railway address, without trailing `/`

For real users, verify a sender domain in Resend. Resend's `onboarding@resend.dev` testing identity generally cannot send to arbitrary writers and clients. If mail is not configured, managers see a clear error when attempting to send a recovery link. Delivery status can be checked in the admin **Email status** logs; email API acceptance does not guarantee inbox delivery.

### Permissions summary

| Action | Who can perform it |
|---|---|
| Request forgotten password | Any account email on the login screen (generic response) |
| Change existing password | Signed-in user, with current password |
| Approve staff reset and email the link | Linked account owner or administrator |
| Approve account-owner or editor reset | Administrator |
| Reset their own password without an owner | Administrator, through verified email |
| Request account deletion | Signed-in non-admin |
| Deactivate / restore linked writer or bidder | Account owner or administrator, subject to active-work restrictions |
| Deactivate / restore a linked client | Owner if client belongs exclusively to them; otherwise administrator |
| Deactivate / restore account owner | Administrator, after all active source accounts are resolved |

### Safe production deployment

Passwords are hashed; reset tokens are stored hashed and expire after 30 minutes. Existing sessions are revoked on password changes and deactivation. The system preserves historical records and adds audit events. Before using with real customer accounts, set up database backups, account email verification, app-wide login/rate-limit protections, data-retention/privacy procedures, and an independent security review. No client payment processing is included in this update.
