# Hosting A Writers Master Hub on Railway

This ZIP contains **code only**, no existing passwords, accounts, orders, or uploads. Do not upload `data/`, `hub.sqlite`, backups, or passwords to GitHub. It is a test deployment package for your current FastAPI + SQLite application, not a security certification for public production use.

## A. Create a private GitHub repository
1. Sign in to https://github.com and choose **New repository**.
2. Name it `a-writers-master-hub`, set **Private**, create it without a README (the ZIP already contains one).
3. Extract this ZIP, open its inner `A-Writers-Master-Hub-RAILWAY-HOSTING` folder, and use GitHub **Add file > Upload files**. Drag the **contents** of that folder into the repository, so `Dockerfile`, `server.py`, `bootstrap_admin.py`, and `requirements.txt` appear at the repository **root**, while `assets/app.js` stays under `assets/`.
4. Commit. Verify that no `data/` or `.sqlite` file was uploaded.

## B. Deploy on Railway
1. Register at https://railway.com and choose **New Project > Deploy from GitHub repo**; authorize GitHub and select your private repository.
2. Railway detects the `Dockerfile`. The app will need variables before it can start. If the first deployment fails because no admin exists, continue setting the variables below, then redeploy.
3. **Create and attach a persistent volume** to the web service with mount path `/data` (right-click project canvas > **Volume**; select the service). **Do not skip this.**
4. In your service's **Variables** add exactly:

```
AWH_DB=/data/hub.sqlite
AWH_SECURE_COOKIES=1
AWH_BOOTSTRAP_NAME=Your business-owner name
AWH_BOOTSTRAP_EMAIL=your-own-email@example.com
AWH_BOOTSTRAP_PASSWORD=<create a new private 12+ character password>
```

Never use the placeholder values verbatim. Keep these values in Railway Variables; never put them in GitHub source code or send them in screenshots or chat. Apply changes and redeploy.

5. In **Deployments > View Logs**, confirm `Initial administrator created successfully` followed by `Uvicorn running`. No password should appear in logs.
6. In service **Settings > Networking > Public Networking**, choose **Generate Domain**. Railway provides an HTTPS `*.up.railway.app` web address. Log in with the email and password defined above.
7. Once your admin login succeeds, remove the three `AWH_BOOTSTRAP_*` variables and apply/redeploy. Your user database persists on the `/data` volume.
8. Under **Backups**, enable a daily backup of the attached volume, and periodically download an independent encrypted backup. A backup is not a replacement for a tested restore.

## C. Existing accounts, orders and attachments
This package creates a **separate cloud database** by default; your existing Windows data is NOT copied automatically. To migrate it, first stop local and cloud writes, take verified backups of your local `data/hub.sqlite` and entire `data/uploads/`, then use Railway CLI volume file upload/browse or SCP over authenticated Railway SSH to transfer them to `/data/`. Do **not** put this data on GitHub or email it. Restart the cloud service after migration; the existing admin will be recognized without overwriting passwords. If you have already made test data in the cloud, migration can replace it: plan a cutover before copying.

## D. Your own domain
After the site works on Railway's temporary domain, buy a domain only if desired. In Railway **Settings > Public Networking > Custom Domain**, enter your chosen domain and copy the **CNAME** and **TXT** records shown into your registrar's DNS. Do not guess values. Railway provisions HTTPS. Domain availability is not verified in this package.

## E. Important security limitations
This software is currently a **prototype**. Before using it for real clients or storing confidential files online, obtain a security review and add: rate limits/login abuse protection, secure password recovery and verification, malware scanning for uploads, production logging/monitoring, backup restore drills, privacy policy and data retention controls, and appropriate legal/compliance review. Set `AWH_SECURE_COOKIES=1` when accessed over HTTPS. Use one instance/worker for the SQLite-based application. Finance status changes are accounting marks, not actual transfers.

Official Railway help: https://railway.com/guides/fastapi and https://docs.railway.com/volumes and https://docs.railway.com/networking/public-networking.
