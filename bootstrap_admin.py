"""First-deploy admin creation for Railway (never embeds credentials in code).

Existing admins are never changed.  Variables can be removed once creation succeeds.
"""
import os
import sys
from fastapi import HTTPException
from server import db, create_user


def main():
    with db() as con:
        existing = con.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
    if existing:
        print("Administrator already exists; skipping bootstrap.")
        return 0
    name = os.environ.get('AWH_BOOTSTRAP_NAME','').strip()
    email = os.environ.get('AWH_BOOTSTRAP_EMAIL','').strip()
    password = os.environ.get('AWH_BOOTSTRAP_PASSWORD','')
    if not name or not email or not password:
        print("SETUP REQUIRED: Add AWH_BOOTSTRAP_NAME, AWH_BOOTSTRAP_EMAIL and AWH_BOOTSTRAP_PASSWORD in Railway Variables. No administrator exists yet.", file=sys.stderr)
        return 1
    if len(password) < 12:
        print('SETUP ERROR: Administrator password must be at least 12 characters.', file=sys.stderr)
        return 1
    try:
        with db() as con:
            if con.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]:
                return 0
            create_user(con, name, email, password, 'admin')
        print('Initial administrator created successfully. Remove bootstrap variables after first successful login.')
        return 0
    except HTTPException as e:
        print('SETUP ERROR: ' + str(e.detail), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
