"""One-time owner account setup. Run in the same folder as server.py."""
import getpass
from fastapi import HTTPException
from server import db, create_user

print('A Writers Master Hub · Owner setup')
with db() as con:
    count = con.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
if count:
    print('An administrator already exists. You can now start the website.')
else:
    name = input('Owner name: ').strip()
    email = input('Owner email: ').strip()
    password = getpass.getpass('Choose password (10+ characters, letters and numbers): ')
    try:
        with db() as con:
            create_user(con, name, email, password, 'admin')
        print('Owner created. Start the website and log in with your credentials.')
    except HTTPException as e:
        print('Could not create owner:', e.detail)
