# URGENT: Save your current Railway database BEFORE deploying any code

The new Railway project's screenshot on December 1 showed the database at `/app/data/hub.sqlite`, while `/data/hub.sqlite` did not exist and `AWH_DB` was unset. Your deployment's existing records may be on ephemeral container storage. **A GitHub push can replace the running container and permanently lose these records.** The attached code update is not safe to deploy until you have an independent usable backup and durable storage.

## First: Export a consistent backup from Railway Console

Open **the NEW Railway account → beneficial-illumination → A-Writers-Master-Hub → Console**. Do NOT run `railway login` or `railway link` inside this Console. Stop entering new orders temporarily.

At the `root@...:/app#` prompt, paste this multi-line command exactly. It snapshots the SQLite database using SQLite's backup API and adds attachments, if present, to a private ZIP. It does not delete or alter your existing data.

```bash
python - <<'PY'
from pathlib import Path
import sqlite3, zipfile, tempfile, datetime
source=Path('/app/data/hub.sqlite')
if not source.is_file():
    raise SystemExit('STOP: original database not found; do not redeploy')
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
backup=Path('/app')/f'awmh-data-backup-{stamp}.zip'
with tempfile.TemporaryDirectory() as tmp:
    snapshot=Path(tmp)/'hub.sqlite'
    with sqlite3.connect(f'file:{source}?mode=ro',uri=True) as dbin, sqlite3.connect(snapshot) as dbout:
        dbin.backup(dbout)
    with zipfile.ZipFile(backup,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(snapshot,arcname='hub.sqlite')
        upload_root=Path('/app/data/uploads')
        if upload_root.is_dir():
            for file in upload_root.rglob('*'):
                if file.is_file(): z.write(file,arcname='uploads/'+str(file.relative_to(upload_root)))
    with zipfile.ZipFile(backup) as z:
        assert z.testzip() is None and 'hub.sqlite' in z.namelist()
print('BACKUP_READY:',backup, 'size_bytes:',backup.stat().st_size)
PY
```

Use the **Files** browser at the bottom of the Railway Console to navigate to `/app`, find the displayed `awmh-data-backup-...zip`, and **download it to your computer**. Keep it private: it contains client documents, password hashes, and business details. Verify the downloaded ZIP opens and contains `hub.sqlite` and (if files existed) `uploads/`. Keep an additional copy in secure storage.

## Then: Move the existing data onto permanent storage

1. In the new Railway service, create/attach a **persistent volume**. Use mount path `/data` (not `/app/data`) if you will use `AWH_DB=/data/hub.sqlite`.
2. After attaching the volume, the service may redeploy. That is why the independent backup MUST be saved first.
3. In the new instance Console, confirm `ls -la /data` shows the mounted directory. Upload the saved ZIP into the new instance through the Console Files browser (for example to `/app/awmh-data-backup.zip`).
4. Before restoring, confirm that `/data/hub.sqlite` does not already contain different business records. If it does, STOP and reconcile first; never blindly overwrite.
5. Extract the backup's `hub.sqlite` and `uploads/` inside `/data` without losing the directory layout. Confirm with `ls -lh /data/hub.sqlite` and your uploads listing.
6. Set Railway Variable `AWH_DB=/data/hub.sqlite`, keep `AWH_SECURE_COOKIES=1`, and redeploy. Only once you have confirmed that the original administrator and orders reappear and persist through a service restart should you install the AI Detector code update.

If you are not comfortable restoring a SQLite database, stop after step 1 and request migration guidance before proceeding. **Never upload your database or attachment ZIP to GitHub or share it in this chat.**
