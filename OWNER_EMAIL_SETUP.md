# A Writers Master Hub — owner teams, email alerts, bell-only notifications

## What this release changes

- Account owners may create **writers and bidders** using **My team**. Only the administrator can create editors and other account owners.
- Owners can **prepare, attach files, assign writers, request revisions, and cancel** orders linked to their own source accounts. An owner cannot assign another owner's writer or access another owner's orders.
- Admin can create and link an account owner to each source account, plus link existing writers/bidders to a given owner from **Team accounts → Link owner**.
- A bidder linked to an owner sees only that owner's active source accounts when recording an order. Bidders remain the only users who can register **new orders**.
- The large **Notifications** panel is removed from the dashboard. The **bell icon** in the top bar opens all in-app notifications.
- Email events: new staff account, writer assignment, writer revision request. Self-registered client accounts may also receive a welcome message if email is configured.
- Administrator can open **Team accounts → Email status** to inspect accepted, failed, and unconfigured email attempts.

## Safe update to an existing Railway site

1. **Back up your live persistent Railway volume** (`/data`), especially `/data/hub.sqlite` and `/data/uploads`. Verify the backup is usable.
2. Download the **UPDATE** ZIP and extract it on your computer. Do not upload the ZIP itself as a single file.
3. Open your **private** GitHub `a-writers-master-hub` repository.
4. Replace the four files below **in their existing paths** (not inside an extra subfolder):
   - `server.py`
   - `index.html`
   - `assets/app.js`
   - `assets/styles.css`
5. Optionally upload this guide to GitHub. Commit the changes.
6. In Railway: project → `a-writers-master-hub` service → **Deployments**. Confirm the newest deployment is **Active**.
7. Open your site's public HTTPS link, refresh with **Ctrl + Shift + R**, and log in. The first server start automatically adds the owner-team and email-log tables/columns without deleting existing users or orders.
8. If the deploy fails, open its logs. **Do not delete the `/data` volume or replace it with a fresh database.**

## Set up email alerts (requires a provider)

Railway Free, Trial, and Hobby plans block SMTP. This release uses **Resend's HTTPS API** instead (no extra Python package needed).

1. Create a Resend account at https://resend.com/ and add/verify a sending domain you own (DNS settings are required for production recipients). Choose a sender address on that verified domain.
2. Create a **sending API key** in Resend.
3. In **Railway → service → Variables**, add the following **three separate variables**:

   ```text
   RESEND_API_KEY=<your secret key, enter only in Railway>
   AWH_EMAIL_FROM=A Writers Master Hub <notifications@your-verified-domain.com>
   AWH_PUBLIC_URL=https://your-actual-site.up.railway.app
   ```

4. Replace the example values with your own. Use an **HTTPS** URL. Do not store API keys in GitHub or share screenshots displaying their values. Deploy the staged Railway variables.
5. As an admin, open **Team accounts → Email status**. It will display whether the credentials are configured.
6. Create a **test writer account with an email inbox you control** and assign a test order (recorded by a bidder). Check that the provider accepts the message and verify inbox delivery. Then request a revision and verify that second alert.

Notes:
- Without these variables, account and order workflows **still work** and **bell notifications still work**; email attempts show `not_configured` in admin mail logs.
- `sent` means the **email provider accepted the request**; it is **not proof** that the recipient inbox received it. Review provider delivery events if messages do not arrive.
- Welcome messages deliberately **do not include passwords**. Share temporary passwords privately and use unique passwords.
- The system sends no uploaded file attachments by email, only order references and a secure login link.
- This site needs a security and privacy review before handling real confidential client materials, including login rate limiting, email verification for public registration, and malware scanning for uploads.

## Owner permissions

**Administrator**: manages everyone, source accounts, links teams, records payments, fines, and email delivery status.

**Account owner**: sees only source accounts assigned to them; creates their own writers/bidders; prepares, assigns, or cancels only orders from those source accounts; and may request revisions. Owners cannot mark payouts paid, change exchange rates, create editors/admins/other owners, or manage other owners' accounts.

**Bidder**: alone records new orders, selecting a source account owned by their owner (if linked); cannot invent an order on another owner's account.

**Editor**: retains the existing company-wide preparation, assignment, and review controls.

**Writer**: sees assigned orders, uploads completed work, and sees in-app notifications and configured email alerts.

## Troubleshooting

- **No alert email**: Check Railway Variables exist **and were deployed**, verify the sender domain in Resend, and open **Team accounts → Email status** as admin.
- **Owner sees no orders**: In **Source accounts**, the admin must link that source account to the owner.
- **Owner sees no writers/bidders**: The owner should create their own users, or an admin should use **Team accounts → Link owner** for existing users.
- **No Assign button**: A bidder must first record the order, then an editor or its account owner must add instructions and a deadline.
- **Cannot cancel an order with recorded payouts**: The administrator must review the recorded payouts before cancellation.

Support resources: https://docs.railway.com/variables , https://docs.railway.com/networking/outbound-networking , https://resend.com/docs/send-with-python
