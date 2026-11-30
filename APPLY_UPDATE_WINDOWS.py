#!/usr/bin/env python3
"""Safely update local A Writers Master Hub code, preserving data and accounts.

Requires Python 3.10+. Uses the standard library only. Never writes to data/.
"""
from __future__ import annotations
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
RELATIVE_FILES = ["server.py", "assets/app.js", "assets/styles.css", "README.md", "requirements.txt"]


def fatal(message: str) -> int:
    print(f"\nERROR: {message}")
    return 1


def main() -> int:
    print("\n====================================================")
    print(" A WRITERS MASTER HUB - SAFE ORDER WORKFLOW UPDATE")
    print("====================================================")
    print("This updater upgrades order numbers, bidder entries, cancellations, revisions, and payouts. Your database is preserved.")
    print("BEFORE CONTINUING: Stop the website server (Ctrl+C).")
    default = Path.home() / "Downloads" / "A-Writers-Master-Hub"
    response = input(f"\nInstalled website folder [{default}]: ").strip().strip('"')
    target = Path(response).expanduser() if response else default
    target = target.resolve()
    print(f"\nChecking installed folder: {target}")

    for rel in ("server.py", "assets/app.js", "assets/styles.css", "requirements.txt"):
        if not (target / rel).is_file():
            return fatal(f"Installed website file missing: {target / rel}")
    for rel in RELATIVE_FILES:
        if not (BASE / rel).is_file():
            return fatal(f"Update package file missing: {BASE / rel}. Extract ALL files from the ZIP first.")

    db = target / "data" / "hub.sqlite"
    if not db.is_file():
        print("\nWARNING: This website folder has no data\\hub.sqlite.")
        print("If you already have accounts, you may be pointing at the WRONG folder.")
        if input("Type MISSING-DATA to continue anyway: ").strip() != "MISSING-DATA":
            print("Canceled. No files changed.")
            return 1
    print(f"Existing database: {'FOUND' if db.is_file() else 'NOT FOUND'}")
    if input("\nType YES to back up and install the update: ").strip() != "YES":
        print("Canceled. No files changed.")
        return 0

    backups = target / ("backup-before-order-workflow-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    # Avoid any possibility of colliding with a prior backup.
    if backups.exists():
        backups = target / (backups.name + "-2")
    original = {}
    print("\nBacking up current files ...")
    try:
        backups.mkdir(parents=True, exist_ok=False)
        for rel in RELATIVE_FILES:
            old = target / rel
            if old.is_file():
                saved = backups / rel
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, saved)
                original[rel] = saved
                print(f"  BACKED UP: {rel}")
            else:
                original[rel] = None
        if db.is_file():
            shutil.copy2(db, backups / "hub.sqlite")
            print("  BACKED UP: data\\hub.sqlite (copy only; NOT modified)")
    except Exception as exc:
        return fatal(f"Could not complete backup: {type(exc).__name__}: {exc}.\nNo site files changed. Check permissions and stop the server.")

    updated=[]
    print("\nInstalling updated files ...")
    try:
        for rel in RELATIVE_FILES:
            existing = target / rel
            temp = existing.with_name(existing.name + ".new-update")
            # Stage on the same filesystem so replacement is atomic per file.
            try:
                shutil.copy2(BASE / rel, temp)
                os.replace(temp, existing)
            finally:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
            updated.append(rel)
            print(f"  UPDATED: {rel}")
    except Exception as exc:
        print(f"\nCOPY ERROR at {rel}: {type(exc).__name__}: {exc}")
        print("Restoring earlier updated files from backup ...")
        restore_failed=[]
        for changed in reversed(updated):
            try:
                saved=original.get(changed)
                dest=target / changed
                if saved is None:
                    dest.unlink(missing_ok=True)
                else:
                    shutil.copy2(saved,dest)
                print(f"  RESTORED: {changed}")
            except Exception as restore_exc:
                restore_failed.append(f"{changed}: {restore_exc}")
        if restore_failed:
            print("WARNING: Some files could not be restored automatically:")
            for failure in restore_failed: print("  "+failure)
        print(f"Backup location: {backups}")
        print("Please send a screenshot of THIS specific error line. Leave the data folder untouched.")
        return 1

    print("\nSUCCESS: Order workflow update installed.")
    print(f"Backup: {backups}")
    print("Your data folder, logins, attachments and order database were NOT overwritten.")
    print("\nNext: Open your original folder, run START_HERE_WINDOWS.bat,")
    print("then in Chrome visit http://127.0.0.1:8000 and press Ctrl+Shift+R.")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCanceled.")
        sys.exit(1)
