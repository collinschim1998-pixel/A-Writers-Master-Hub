#!/usr/bin/env python3
"""Interactive, local-to-the-container administrator password recovery.

Run ONLY inside the owner's Railway application container via authenticated
Railway SSH. Uses the existing AWH_DB database. Does not create users or
reset an administrator unless the operator explicitly confirms the email.
"""
from __future__ import annotations

import getpass
import hashlib
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROUNDS = 250_000


def abort(msg: str) -> None:
    print(f"ERROR: {msg}")
    raise SystemExit(1)


def main() -> None:
    path_raw = os.environ.get('AWH_DB', '').strip()
    if not path_raw:
        abort('AWH_DB is unset. Do not reset an unknown/default database.')
    path = Path(path_raw).expanduser()
    if not path.is_absolute() or not path.is_file():
        abort(f'Existing database not found at {path}. No database was created.')
    print('A Writers Master Hub — administrator recovery')
    print('Database:', path)
    print('This tool changes ONLY an existing administrator password.')
    print('Make a Railway volume backup first. Do not share any password.')
    con = sqlite3.connect(str(path), timeout=20)
    con.row_factory = sqlite3.Row
    try:
        table = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        if not table:
            abort('users table missing. This is not the correct database.')
        columns = {r['name'] for r in con.execute('PRAGMA table_info(users)')}
        if not {'id', 'email', 'role', 'password_hash'} <= columns:
            abort('Database users table does not have the expected fields.')
        admin_records = con.execute("SELECT id, email FROM users WHERE role='admin' ORDER BY id").fetchall()
        if not admin_records:
            abort('This database contains no administrator accounts.')
        print('\nExisting administrator account email(s):')
        for a in admin_records:
            print(' -', a['email'])
        print('\nUse one of the listed admin emails to sign in after resetting.')
        selected = input('Type the exact administrator email to reset: ').strip().lower()
        user = next((r for r in admin_records if r['email'].lower() == selected), None)
        if user is None:
            abort('No administrator matches that email. Nothing was changed.')
        pwd = getpass.getpass('New password (12–128 characters, letters and numbers): ')
        if not 12 <= len(pwd) <= 128 or not any(x.isalpha() for x in pwd) or not any(x.isdigit() for x in pwd):
            abort('Password must be 12–128 characters and contain letters and numbers.')
        confirm = getpass.getpass('Repeat the new password: ')
        if not secrets.compare_digest(pwd, confirm):
            abort('Passwords did not match. Nothing was changed.')
        if input(f'Type RESET to change only {selected}: ').strip() != 'RESET':
            abort('Cancelled. Nothing was changed.')
        backup_dir = path.parent / 'backups'
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f-UTC')
        backup = backup_dir / f'hub-before-admin-reset-{stamp}.sqlite'
        try:
            with sqlite3.connect(str(backup)) as backup_con:
                con.backup(backup_con)
                result = backup_con.execute('PRAGMA integrity_check').fetchone()
                if not result or result[0] != 'ok':
                    abort('Database backup integrity check failed. Nothing was changed.')
        except BaseException:
            try: backup.unlink(missing_ok=True)
            except OSError: pass
            raise
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac('sha256', pwd.encode('utf-8'), salt, ROUNDS)
        saved = f'pbkdf2_sha256${ROUNDS}${salt.hex()}${digest.hex()}'
        with con:
            con.execute("UPDATE users SET password_hash=? WHERE id=? AND role='admin'", (saved, user['id']))
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'").fetchone():
                con.execute('DELETE FROM sessions WHERE user_id=?', (user['id'],))
        print('\nSUCCESS: Password updated for existing admin', selected)
        print('Verified backup created at:', backup)
        print('Log in with this email and the password you just entered.')
        print('No users, orders, payment records, or uploads were deleted.')
    except (sqlite3.Error, OSError) as exc:
        abort(f'{type(exc).__name__}: {exc}')
    finally:
        con.close()


if __name__ == '__main__':
    main()
