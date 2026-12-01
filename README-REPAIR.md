# A Writers Master Hub — Railway start-up repair

The logs say `Could not import module "main"`. The source application is `server.py`, not `main.py`. An uploaded file named `main(1).py` also will not match a start command that imports `main`.

This package is **code only**. It has no orders, writers, passwords, database, or uploaded client documents. It contains the complete application code plus:
- `main.py`: a compatibility module exporting `server.app`.
- `Dockerfile`: installs Python dependencies and starts the application.
- `bootstrap_admin.py`: creates the first admin only when none exists.
- `railway.json`: tells Railway to build from Dockerfile and **overrides any stale `main:app` start command** with bootstrap and `server:app`.

## Instructions
1. **If the Railway service already holds data, first verify and back up its existing `/data` volume. Do not delete or replace the volume.** The deploy requires `AWH_DB=/data/hub.sqlite` and a volume mounted at `/data`.
2. Extract this ZIP. In GitHub, open your private repo connected to the crashing Railway service. Upload the **contents** of the extracted folder to the repository root (not the ZIP or an extra directory). Replace the existing code files as necessary. In GitHub verify these exact paths:

```
Dockerfile
railway.json
main.py
server.py
bootstrap_admin.py
requirements.txt
index.html
assets/app.js
assets/styles.css
```

3. Remove or rename the incorrect `main(1).py` from GitHub if present. `main.py` must be spelled exactly, although the package's Railway configuration starts `server:app` directly.
4. Commit the changes. Railway should build with Dockerfile. Under Settings > Source, make sure the repo/branch is correct. Under Settings > Build, ensure the root directory is the folder containing Dockerfile (for this package, normally `/`).
5. After deploying, check the **newest** build and deploy logs. If `SETUP REQUIRED` appears, add first-admin variables only if the database has no admin (and only after volume is mounted): `AWH_BOOTSTRAP_NAME`, `AWH_BOOTSTRAP_EMAIL`, `AWH_BOOTSTRAP_PASSWORD` (a fresh private 12+ character password). Once logged in, remove the bootstrap variables. Never share them or put them in GitHub.
6. In Railway Variables keep `AWH_DB=/data/hub.sqlite`, `AWH_SECURE_COOKIES=1`. Do not enable `AWH_AI_GATE_ENABLED=1` unless you have a working AI-scoring workflow.
7. Success in logs: `Application startup complete` and `Uvicorn running`. Use the public HTTPS URL. If it still fails, check actual **Build Logs** and **Deploy Logs**, not just the old failed deployment.

## Data warning
This repair does **not** transfer old accounts from another Railway service. If your original site has writer/order data, keep its volume and project intact until you have a verified backup and controlled migration. Do not upload the local `data/` directory or SQLite file to GitHub. Use one replica/worker with SQLite and configure volume backups. 

This package was tested locally using a temporary database, not on your specific Railway deployment. Actual service configuration and mounted storage still need confirmation.
