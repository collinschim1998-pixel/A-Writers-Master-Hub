A WRITERS MASTER HUB — RAILWAY ADMIN LOGIN RECOVERY

WHY LOGIN FAILS
The startup message "Administrator already exists; skipping bootstrap" means
AWH_BOOTSTRAP_EMAIL and AWH_BOOTSTRAP_PASSWORD are no longer used to create
or replace the existing admin. You must log in with the SAVED admin account.

FIRST TRY (NO CODE CHANGES)
1. Try the ORIGINAL administrator email and password used when the database
   was first created. This may be different from the latest Railway Variables.
2. Try the "Forgot password?" link using the ORIGINAL admin email if your
   Resend password-reset email feature is actually configured and working.
3. Never publish screenshots showing a password. Rotate the exposed password.

IF EMAIL RECOVERY IS NOT CONFIGURED
This package provides an interactive password reset for an existing admin.
It will NOT create a new admin or new database, and will not change email.

A. In Railway, back up the volume attached at /data. Check that the correct
   service has AWH_DB=/data/hub.sqlite and the volume exists.
B. Upload railway_admin_recovery.py ALONE to the ROOT of your private GitHub
   repo next to server.py. Commit. Let Railway redeploy successfully.
C. On your own Windows PC, install Railway CLI if needed:
      npm i -g @railway/cli
   (Requires Node.js and npm. Alternatively use Scoop: scoop install railway.)
D. In Command Prompt or PowerShell on your PC:
      railway login
      railway link
      railway ssh
   Select the correct project, environment, and WEBSITE service when prompted.
   Railway may prompt you to register an SSH key.
E. Once inside the RUNNING Railway service container, type:
      python railway_admin_recovery.py
   Read the admin email(s) it lists. Select the exact one you own.
   Enter a NEW unique password; entry is hidden. Type RESET to confirm.
   The script creates a SQLite backup and changes only that admin's password,
   invalidating that admin's existing sessions.
F. Exit the remote shell using:
      exit
   Sign in to the WEBSITE using the selected existing admin email and new password.
G. AFTER access is restored, delete railway_admin_recovery.py from GitHub,
   commit and redeploy. Keep the volume attached. Remove AWH_BOOTSTRAP_*
   variables once admin login is verified. Do not expose reset tools publicly.

NOTES
- "railway shell" and "railway run" are NOT the same as "railway ssh";
  they run commands locally and won't access the live volume. Use SSH.
- If AWH_DB is unset, the file doesn't exist, or admin email is not listed,
  the script stops without changing anything.
- Do not delete the database or Railway service to fix account access.
- Recovery requires you to control the authenticated Railway project.

Official CLI docs:
https://docs.railway.com/cli
https://docs.railway.com/cli/ssh
