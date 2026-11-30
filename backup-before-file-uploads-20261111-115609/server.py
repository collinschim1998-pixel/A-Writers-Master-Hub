"""A Writers Master Hub: functional local multi-user project portal.
Run: python -m uvicorn server:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import uuid
import sqlite3
import time
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get('AWH_DB', str(HERE / 'data' / 'hub.sqlite')))
DATABASE.parent.mkdir(parents=True, exist_ok=True)
SESSION_SECONDS = 7 * 24 * 3600
PASSWORD_ROUNDS = 250_000
SERVICES = ['Proofreading & Editing', 'Research Guidance', 'Citation Formatting', 'Document Formatting', 'Writing Coaching', 'Quality Review']
VALID_STATUSES = ['New', 'Assigned', 'In Progress', 'In Review', 'Revision Requested', 'Approved', 'Delivered']
UPLOAD_FOLDER = DATABASE.parent / 'uploads'
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_FILE_TYPES = {'.pdf', '.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx', '.txt', '.rtf', '.csv', '.png', '.jpg', '.jpeg', '.odt', '.odp'}
FILE_CATEGORIES = {'instructions', 'reference', 'feedback', 'draft', 'final', 'revision'}

app = FastAPI(title='A Writers Master Hub', docs_url=None, redoc_url=None)
app.mount('/assets', StaticFiles(directory=str(HERE / 'assets')), name='assets')


def db():
    conn = sqlite3.connect(str(DATABASE), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=5000')
    return conn


def initialize():
    # Preserve existing account IDs and all current orders.
    con = sqlite3.connect(str(DATABASE), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=OFF')  # Only during the controlled users-table migration.
    try:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
          password_hash TEXT NOT NULL,
          role TEXT NOT NULL CHECK (role IN ('admin','editor','writer','client','bidder')),
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
          csrf_token TEXT NOT NULL, expires_at INTEGER NOT NULL,
          FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL, service TEXT NOT NULL, instructions TEXT NOT NULL,
          deadline TEXT NOT NULL, priority TEXT NOT NULL,
          created_by INTEGER NOT NULL, writer_id INTEGER,
          status TEXT NOT NULL DEFAULT 'New', work_note TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          FOREIGN KEY (created_by) REFERENCES users(id),
          FOREIGN KEY (writer_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS notifications (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL, task_id INTEGER,
          text TEXT NOT NULL, read_at TEXT, created_at TEXT NOT NULL,
          FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
          FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
          body TEXT NOT NULL, created_at TEXT NOT NULL,
          FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
          FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS settings (
          name TEXT PRIMARY KEY, value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS task_files (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL,
          uploader_id INTEGER NOT NULL,
          category TEXT NOT NULL,
          original_name TEXT NOT NULL,
          stored_name TEXT NOT NULL UNIQUE,
          size_bytes INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
          FOREIGN KEY (uploader_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS ix_task_files_task ON task_files(task_id);
        CREATE INDEX IF NOT EXISTS ix_tasks_writer ON tasks(writer_id);
        CREATE INDEX IF NOT EXISTS ix_notifications_user ON notifications(user_id,read_at);
        CREATE INDEX IF NOT EXISTS ix_messages_task ON messages(task_id);
        ''')
        existing_schema = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()['sql']
        fields = {r['name'] for r in con.execute('PRAGMA table_info(tasks)').fetchall()}
        additions = {
            'unit_type': "TEXT NOT NULL DEFAULT 'Pages'",
            'quantity': 'INTEGER NOT NULL DEFAULT 1',
            'cpp_kes': 'REAL NOT NULL DEFAULT 0',
            'order_usd': 'REAL NOT NULL DEFAULT 0',
            'usd_kes_rate': 'REAL NOT NULL DEFAULT 123',
            'bidder_id': 'INTEGER REFERENCES users(id)',
            'commission_pct': 'REAL NOT NULL DEFAULT 10',
            'writer_paid_at': 'TEXT',
            'bidder_paid_at': 'TEXT'
        }
        needs_change = "'bidder'" not in existing_schema or bool(additions.keys() - fields)
        if needs_change and DATABASE.exists():
            from shutil import copyfile
            backup = DATABASE.with_name('hub-before-finance-update.sqlite')
            if not backup.exists():
                backup_con = sqlite3.connect(str(backup))
                try:
                    con.backup(backup_con)
                finally:
                    backup_con.close()
        if "'bidder'" not in existing_schema:
            con.execute('BEGIN')
            con.execute('''CREATE TABLE users_finance_new (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
              password_hash TEXT NOT NULL,
              role TEXT NOT NULL CHECK (role IN ('admin','editor','writer','client','bidder')),
              created_at TEXT NOT NULL
            )''')
            con.execute('INSERT INTO users_finance_new SELECT id,name,email,password_hash,role,created_at FROM users')
            con.execute('DROP TABLE users')
            con.execute('ALTER TABLE users_finance_new RENAME TO users')
            con.commit()
        for field, definition in additions.items():
            if field not in fields:
                con.execute(f'ALTER TABLE tasks ADD COLUMN {field} {definition}')
        con.execute("INSERT OR IGNORE INTO settings(name,value) VALUES('usd_kes_rate','123')")
        con.execute('CREATE INDEX IF NOT EXISTS ix_tasks_bidder ON tasks(bidder_id)')
        con.commit()
        violations = con.execute('PRAGMA foreign_key_check').fetchall()
        if violations:
            raise RuntimeError(f'Existing database has broken references: {len(violations)}')
    finally:
        con.close()

initialize()


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    result = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, PASSWORD_ROUNDS)
    return f'pbkdf2_sha256${PASSWORD_ROUNDS}${salt.hex()}${result.hex()}'


def verify_password(password: str, saved: str) -> bool:
    try:
        method, rounds, salt, expected = saved.split('$')
        if method != 'pbkdf2_sha256':
            return False
        computed = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(computed, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def check_password(password: str) -> None:
    if len(password) < 10 or len(password) > 128:
        raise HTTPException(400, 'Password must contain 10–128 characters.')
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(400, 'Use at least one letter and one number in your password.')


def check_name(name: str) -> str:
    name = name.strip()
    if not 2 <= len(name) <= 90:
        raise HTTPException(400, 'Name must contain 2–90 characters.')
    return name


def check_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 180 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise HTTPException(400, 'Enter a valid email address.')
    return email


def create_user(con: sqlite3.Connection, name: str, email: str, password: str, role: str) -> int:
    name, email = check_name(name), check_email(email)
    check_password(password)
    if role not in {'admin', 'editor', 'writer', 'client', 'bidder'}:
        raise HTTPException(400, 'Invalid role.')
    try:
        cur = con.execute('INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)',
                          (name, email, password_hash(password), role, timestamp()))
        return cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'An account with this email already exists.')


def safe_user(u: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {k: u[k] for k in ('id', 'name', 'email', 'role')}


def session_request(request: Request, csrf: bool = False) -> tuple[sqlite3.Connection, sqlite3.Row]:
    token = request.cookies.get('awh_session')
    if not token:
        raise HTTPException(401, 'Please log in to continue.')
    con = db()
    hashed = hashlib.sha256(token.encode()).hexdigest()
    user = con.execute('''SELECT users.*, sessions.csrf_token, sessions.expires_at
                      FROM sessions JOIN users ON users.id = sessions.user_id
                      WHERE sessions.token_hash = ?''', (hashed,)).fetchone()
    if not user or user['expires_at'] <= int(time.time()):
        con.close()
        raise HTTPException(401, 'Your session has expired. Please log in again.')
    if csrf and not hmac.compare_digest(request.headers.get('x-csrf-token',''), user['csrf_token']):
        con.close()
        raise HTTPException(403, 'Security token missing. Refresh the page and retry.')
    return con, user


def authorize(user: sqlite3.Row, allowed: set[str]) -> None:
    if user['role'] not in allowed:
        raise HTTPException(403, 'Your account does not have permission to do that.')


def issue_session(con: sqlite3.Connection, response: Response, user_id: int):
    token = secrets.token_urlsafe(40)
    csrf = secrets.token_urlsafe(28)
    con.execute('INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at) VALUES(?,?,?,?)',
                (hashlib.sha256(token.encode()).hexdigest(), user_id, csrf, int(time.time()) + SESSION_SECONDS))
    secure = os.environ.get('AWH_SECURE_COOKIES', '0') == '1'
    response.set_cookie('awh_session', token, max_age=SESSION_SECONDS, path='/',
                        secure=secure, httponly=True, samesite='lax')
    return csrf


def notify(con: sqlite3.Connection, recipients: list[int], text: str, task_id: int | None = None):
    for uid in set(recipients):
        if uid:
            con.execute('INSERT INTO notifications(user_id,task_id,text,created_at) VALUES(?,?,?,?)',
                        (uid, task_id, text, timestamp()))


def managers(con: sqlite3.Connection) -> list[int]:
    return [u['id'] for u in con.execute("SELECT id FROM users WHERE role IN ('admin','editor')")]


def visible_tasks_sql(user: sqlite3.Row) -> tuple[str, list[Any]]:
    if user['role'] in ('admin', 'editor'):
        return '1=1', []
    if user['role'] == 'writer':
        return 't.writer_id=?', [user['id']]
    if user['role'] == 'bidder':
        return 't.bidder_id=?', [user['id']]
    return 't.created_by=?', [user['id']]


def fetch_task(con: sqlite3.Connection, tid: int, user: sqlite3.Row):
    clause, params = visible_tasks_sql(user)
    task = con.execute(f'''SELECT t.*, c.name AS created_by_name, w.name AS writer_name, b.name AS bidder_name
                          FROM tasks t JOIN users c ON c.id=t.created_by
                          LEFT JOIN users w ON w.id=t.writer_id
                          LEFT JOIN users b ON b.id=t.bidder_id
                          WHERE t.id=? AND {clause}''', [tid] + params).fetchone()
    if not task:
        raise HTTPException(404, 'Task not found or access denied.')
    return task


def money(v) -> Decimal:
    try:
        d = Decimal(str(v))
        if not d.is_finite(): raise ValueError()
        return d.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (ValueError, InvalidOperation, TypeError):
        raise HTTPException(400, 'Enter a valid monetary amount.')


def validate_money(value, *, positive=False, label='Amount') -> float:
    amount = money(value)
    if (amount <= 0 if positive else amount < 0) or amount > Decimal('100000000'):
        raise HTTPException(400, f'{label} must be {"greater than zero" if positive else "zero or greater"} and within the allowed range.')
    return float(amount)


def current_rate(con):
    return float(con.execute("SELECT value FROM settings WHERE name='usd_kes_rate'").fetchone()['value'])


def task_dict(t: sqlite3.Row, role: str) -> dict[str, Any]:
    obj = dict(t)
    value = money(obj['order_usd']) * money(obj['usd_kes_rate'])
    revenue = value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    writer = (Decimal(obj['quantity']) * money(obj['cpp_kes'])).quantize(Decimal('0.01')) if obj['writer_id'] else Decimal('0')
    bidder = (revenue * money(obj['commission_pct']) / 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if obj['bidder_id'] else Decimal('0')
    obj.update({'revenue_kes': float(revenue), 'writer_pay_kes': float(writer),
                'bidder_commission_kes': float(bidder), 'owner_balance_kes': float(revenue - writer - bidder)})
    if role == 'writer':
        for field in ('order_usd','usd_kes_rate','bidder_id','bidder_name','commission_pct', 'revenue_kes','bidder_commission_kes','owner_balance_kes','bidder_paid_at'):
            obj.pop(field, None)
    elif role == 'bidder':
        for field in ('cpp_kes','writer_pay_kes','writer_paid_at','owner_balance_kes','writer_id','writer_name'):
            obj.pop(field, None)
    elif role == 'client':
        for field in ('order_usd','usd_kes_rate','bidder_id','bidder_name','commission_pct','revenue_kes','writer_pay_kes','cpp_kes','bidder_commission_kes','owner_balance_kes','writer_paid_at','bidder_paid_at'):
            obj.pop(field, None)
    elif role == 'editor':
        obj.pop('owner_balance_kes', None)
        obj.pop('writer_paid_at', None)
        obj.pop('bidder_paid_at', None)
    return obj


class Credentials(BaseModel):
    email: str
    password: str

class Registration(Credentials):
    name: str

class StaffRegistration(Registration):
    role: str

class TaskCreate(BaseModel):
    title: str
    service: str
    instructions: str
    deadline: str
    priority: str = 'Normal'
    writer_id: int | None = None
    unit_type: str = 'Pages'
    quantity: int = Field(default=1, ge=1, le=10000)
    cpp_kes: float = 0
    order_usd: float = 0
    usd_kes_rate: float | None = None
    bidder_id: int | None = None

class Assign(BaseModel):
    writer_id: int
    unit_type: str = 'Pages'
    quantity: int = Field(default=1, ge=1, le=10000)
    cpp_kes: float = Field(gt=0)
    order_usd: float = Field(ge=0)
    usd_kes_rate: float = Field(gt=0)
    bidder_id: int | None = None

class RateChange(BaseModel):
    usd_kes_rate: float = Field(gt=0, le=10000)

class PayoutChange(BaseModel):
    recipient: str
    paid: bool

class StatusChange(BaseModel):
    status: str
    note: str = ''

class NewMessage(BaseModel):
    body: str


@app.get('/')
def index():
    return FileResponse(HERE / 'index.html')

@app.get('/api/me')
def me(request: Request):
    con, u = session_request(request)
    try:
        unread = con.execute('SELECT count(*) AS n FROM notifications WHERE user_id=? AND read_at IS NULL', (u['id'],)).fetchone()['n']
        return {'user': safe_user(u), 'csrf': u['csrf_token'], 'unread': unread}
    finally: con.close()

@app.post('/api/register', status_code=201)
def register(data: Registration, response: Response):
    with db() as con:
        uid = create_user(con, data.name, data.email, data.password, 'client')
        csrf = issue_session(con, response, uid)
        user = con.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    return {'user': safe_user(user), 'csrf': csrf}

@app.post('/api/login')
def login(data: Credentials, response: Response):
    with db() as con:
        u = con.execute('SELECT * FROM users WHERE email=?', (check_email(data.email),)).fetchone()
        if not u or not verify_password(data.password, u['password_hash']):
            raise HTTPException(401, 'Incorrect email or password.')
        csrf = issue_session(con, response, u['id'])
    return {'user': safe_user(u), 'csrf': csrf}

@app.post('/api/logout')
def logout(request: Request, response: Response):
    con, u = session_request(request, csrf=True)
    with con:
        con.execute('DELETE FROM sessions WHERE token_hash=?',
                    (hashlib.sha256(request.cookies['awh_session'].encode()).hexdigest(),))
    con.close()
    response.delete_cookie('awh_session', path='/')
    return {'ok': True}

@app.get('/api/users')
def users(request: Request):
    con, u = session_request(request)
    try:
        authorize(u, {'admin', 'editor'})
        if u['role'] == 'editor':
            return [safe_user(x) for x in con.execute("SELECT * FROM users WHERE role IN ('writer','bidder') ORDER BY role,name")]
        return [safe_user(x) for x in con.execute('SELECT * FROM users ORDER BY role,name')]
    finally: con.close()

@app.post('/api/users', status_code=201)
def add_user(data: StaffRegistration, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin'})
        if data.role not in {'writer', 'editor', 'client', 'bidder'}:
            raise HTTPException(400, 'Only the site owner can create staff. Additional administrators cannot be added here.')
        with con:
            uid = create_user(con, data.name, data.email, data.password, data.role)
            notify(con, [uid], 'Welcome to A Writers Master Hub. Your account is ready.')
            usr = con.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
        return safe_user(usr)
    finally: con.close()

@app.get('/api/settings')
def settings(request: Request):
    con, u = session_request(request)
    try:
        authorize(u, {'admin','editor','bidder'})
        return {'usd_kes_rate': current_rate(con), 'bidder_commission_pct': 10}
    finally: con.close()


@app.post('/api/settings/rate')
def set_exchange_rate(data: RateChange, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin'})
        rate = validate_money(data.usd_kes_rate, positive=True, label='Exchange rate')
        if rate > 10000: raise HTTPException(400, 'Exchange rate is too large.')
        with con:
            con.execute("UPDATE settings SET value=? WHERE name='usd_kes_rate'", (str(rate),))
        return {'usd_kes_rate': rate, 'note': 'New orders use this rate; existing orders keep their saved rate.'}
    finally: con.close()


@app.get('/api/tasks')
def tasks(request: Request):
    con, u = session_request(request)
    try:
        clause, params = visible_tasks_sql(u)
        rows = con.execute(f'''SELECT t.*, c.name AS created_by_name, w.name AS writer_name, b.name AS bidder_name
                  FROM tasks t JOIN users c ON c.id=t.created_by LEFT JOIN users w ON w.id=t.writer_id LEFT JOIN users b ON b.id=t.bidder_id
                  WHERE {clause} ORDER BY t.updated_at DESC, t.id DESC''', params).fetchall()
        return [task_dict(x, u["role"]) for x in rows]
    finally: con.close()

@app.post('/api/tasks', status_code=201)
def create_task(data: TaskCreate, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin','editor','client','bidder'})
        title = data.title.strip()
        instructions = data.instructions.strip()
        if not (5 <= len(title) <= 130): raise HTTPException(400, 'Task title must have 5–130 characters.')
        if not (10 <= len(instructions) <= 8000): raise HTTPException(400, 'Instructions must have 10–8,000 characters.')
        if data.service not in SERVICES: raise HTTPException(400, 'Choose a service from the list.')
        if data.priority not in ('Normal', 'Urgent'): raise HTTPException(400, 'Invalid priority.')
        if data.unit_type not in ('Pages', 'Slides'): raise HTTPException(400, 'Choose pages or slides.')
        if not 1 <= data.quantity <= 10000: raise HTTPException(400, 'Quantity must be between 1 and 10,000.')
        try:
            day = date.fromisoformat(data.deadline)
            if day < date.today(): raise ValueError()
        except ValueError:
            raise HTTPException(400, 'Choose today or a future deadline (YYYY-MM-DD).')
        can_manage = u['role'] in ('editor','admin')
        if data.writer_id and not can_manage:
            raise HTTPException(403, 'Only editors can assign a writer.')
        writer = None
        if data.writer_id:
            writer = con.execute("SELECT * FROM users WHERE id=? AND role='writer'", (data.writer_id,)).fetchone()
            if not writer: raise HTTPException(400, 'Choose a valid writer.')
        if u['role'] == 'bidder':
            bidder_id, writer_id = u['id'], None
        elif can_manage:
            bidder_id, writer_id = data.bidder_id, data.writer_id
        else:
            bidder_id, writer_id = None, None
        if bidder_id is not None and not con.execute("SELECT id FROM users WHERE id=? AND role='bidder'", (bidder_id,)).fetchone():
            raise HTTPException(400, 'Choose a valid bidder.')
        cpp = validate_money(data.cpp_kes if can_manage else 0, label='CPP')
        amount_usd = validate_money(data.order_usd if (can_manage or u['role']=='bidder') else 0, label='USD order amount')
        rate = validate_money((data.usd_kes_rate if can_manage and data.usd_kes_rate is not None else current_rate(con)), positive=True, label='Exchange rate')
        if rate > 10000: raise HTTPException(400, 'Exchange rate must be 10,000 or less.')
        if writer_id and cpp <= 0:
            raise HTTPException(400, 'Set writer CPP above zero before assigning.')
        now = timestamp()
        with con:
            result = con.execute('''INSERT INTO tasks(title,service,instructions,deadline,priority,created_by,writer_id,status,created_at,updated_at,unit_type,quantity,cpp_kes,order_usd,usd_kes_rate,bidder_id,commission_pct)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                  (title, data.service, instructions, data.deadline, data.priority, u['id'], writer_id,
                   'Assigned' if writer else 'New', now, now,data.unit_type,data.quantity,cpp,amount_usd,rate,bidder_id,10))
            tid = result.lastrowid
            notify(con, [x for x in managers(con) if x != u['id']], f'New order #{tid}: {title}', tid)
            if writer:
                notify(con, [writer['id']], f'{u["name"]} assigned you order #{tid}: {title}', tid)
            if bidder_id and bidder_id != u['id']:
                notify(con, [bidder_id], f'You were credited as bidder for order #{tid}.', tid)
        return {'id': tid, 'status': 'Assigned' if writer else 'New'}
    finally: con.close()

@app.post('/api/tasks/{task_id}/assign')
def assign_task(task_id: int, data: Assign, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'editor', 'admin'})
        task = fetch_task(con, task_id, u)
        if task['status'] not in ('New', 'Assigned'):
            raise HTTPException(409, 'Only new or assigned tasks can be repriced or reassigned.')
        writer = con.execute("SELECT * FROM users WHERE id=? AND role='writer'", (data.writer_id,)).fetchone()
        if not writer: raise HTTPException(400, 'Select a registered writer.')
        if data.unit_type not in ('Pages','Slides'): raise HTTPException(400, 'Select Pages or Slides.')
        cpp = validate_money(data.cpp_kes, positive=True, label='CPP')
        usd = validate_money(data.order_usd, label='USD price')
        rate = validate_money(data.usd_kes_rate, positive=True, label='Exchange rate')
        if rate > 10000: raise HTTPException(400, 'Exchange rate must be 10,000 or less.')
        bidder_id = data.bidder_id
        if task['created_by'] == task['bidder_id'] and task['bidder_id'] and bidder_id != task['bidder_id']:
            raise HTTPException(403, 'The order was recorded by this bidder; do not change its bidder attribution.')
        if bidder_id and not con.execute("SELECT id FROM users WHERE id=? AND role='bidder'", (bidder_id,)).fetchone():
            raise HTTPException(400, 'Select a registered bidder.')
        with con:
            con.execute('''UPDATE tasks SET writer_id=?,status='Assigned',updated_at=?,unit_type=?,quantity=?,cpp_kes=?,order_usd=?,usd_kes_rate=?,bidder_id=? WHERE id=?''',
                        (data.writer_id, timestamp(), data.unit_type, data.quantity, cpp, usd, rate, bidder_id, task_id))
            notify(con, [data.writer_id], f'{u["name"]} assigned you order #{task_id}: {task["title"]} ({data.quantity} {data.unit_type.lower()}; KSh {cpp:.2f}/{data.unit_type.lower()[:-1]}).', task_id)
            if task['writer_id'] and task['writer_id'] != data.writer_id:
                notify(con, [task['writer_id']], f'Assignment #{task_id} was transferred to another writer.', task_id)
            if task['created_by'] not in (u['id'], data.writer_id):
                notify(con, [task['created_by']], f'Order #{task_id} was assigned to {writer["name"]}.', task_id)
            if bidder_id and bidder_id not in (u['id'],task['bidder_id']):
                notify(con, [bidder_id], f'You were credited as bidder for order #{task_id}.',task_id)
        return {'ok': True}
    finally: con.close()


@app.post('/api/tasks/{task_id}/payout')
def update_payout(task_id: int, data: PayoutChange, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin'})
        task = fetch_task(con, task_id, u)
        if data.recipient not in ('writer', 'bidder'):
            raise HTTPException(400, 'Recipient must be writer or bidder.')
        if data.paid and task['status'] != 'Delivered':
            raise HTTPException(409, 'Mark the order Delivered before recording payout.')
        if data.recipient=='writer' and (not task['writer_id'] or task['cpp_kes'] <= 0):
            raise HTTPException(409, 'This order does not have a writer payout.')
        if data.recipient=='bidder' and (not task['bidder_id'] or task['order_usd'] <= 0):
            raise HTTPException(409, 'This order does not have a bidder payout.')
        field = 'writer_paid_at' if data.recipient == 'writer' else 'bidder_paid_at'
        with con:
            con.execute(f'UPDATE tasks SET {field}=?, updated_at=? WHERE id=?',
                        (timestamp() if data.paid else None, timestamp(), task_id))
            who = task['writer_id'] if data.recipient=='writer' else task['bidder_id']
            notify(con, [who], f'Order #{task_id}: {data.recipient} payout marked {"paid" if data.paid else "unpaid"} by administrator.', task_id)
        return {'ok':True, 'recipient':data.recipient, 'paid':data.paid}
    finally: con.close()

@app.post('/api/tasks/{task_id}/status')
def change_status(task_id: int, data: StatusChange, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        task = fetch_task(con, task_id, u)
        status = data.status
        note = data.note.strip()
        transitions = {
            'Assigned': {'writer': {'In Progress'}},
            'In Progress': {'writer': {'In Review'}},
            'Revision Requested': {'writer': {'In Review'}},
            'In Review': {'editor': {'Revision Requested', 'Approved'}, 'admin': {'Revision Requested', 'Approved'}},
            'Approved': {'editor': {'Delivered'}, 'admin': {'Delivered'}}
        }
        allowed = transitions.get(task['status'], {}).get(u['role'], set())
        if status not in allowed:
            raise HTTPException(409, 'This status change is not permitted for your role or this stage.')
        if u['role'] == 'writer' and task['writer_id'] != u['id']:
            raise HTTPException(403, 'This task is not assigned to you.')
        if status in ('In Review', 'Revision Requested') and len(note) < 8:
            raise HTTPException(400, 'Include an update or revision note of at least 8 characters.')
        if len(note) > 3000: raise HTTPException(400, 'Note is too long.')
        with con:
            con.execute('UPDATE tasks SET status=?,work_note=?,updated_at=? WHERE id=?',
                        (status, note if status == 'In Review' else task['work_note'], timestamp(), task_id))
            if note:
                con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',
                            (task_id, u['id'], note, timestamp()))
            if status == 'In Review':
                receivers = [x for x in managers(con) if x != u['id']]
            elif status == 'Revision Requested':
                receivers = [task['writer_id']]
            elif status == 'In Progress':
                receivers = [x for x in managers(con) if x != u['id']]
            else:
                receivers = [task['writer_id'], task['created_by']]
            notify(con, receivers, f'Task #{task_id} changed to {status} by {u["name"]}.', task_id)
        return {'ok': True, 'status': status}
    finally: con.close()

def file_row_to_public(row: sqlite3.Row) -> dict[str, Any]:
    return {'id': row['id'], 'task_id': row['task_id'], 'name': row['original_name'],
            'category': row['category'], 'size_bytes': row['size_bytes'],
            'uploaded_by': row['uploader_name'], 'created_at': row['created_at']}


def can_read_upload(user: sqlite3.Row, row: sqlite3.Row) -> bool:
    # Bidder attribution alone is not permission to download a writer's files.
    return user['role'] != 'bidder' or row['uploader_id'] == user['id']


@app.get('/api/tasks/{task_id}/files')
def list_task_files(task_id: int, request: Request):
    con, u = session_request(request)
    try:
        fetch_task(con, task_id, u)
        rows = con.execute('''SELECT f.*, x.name AS uploader_name FROM task_files f
                              JOIN users x ON x.id=f.uploader_id
                              WHERE f.task_id=? ORDER BY f.id''', (task_id,)).fetchall()
        return [file_row_to_public(f) for f in rows if can_read_upload(u, f)]
    finally:
        con.close()


@app.post('/api/tasks/{task_id}/files', status_code=201)
async def upload_task_file(task_id: int, request: Request,
                           file: UploadFile = File(...), category: str = Form('reference')):
    con, u = session_request(request, csrf=True)
    stored_path = None
    try:
        t = fetch_task(con, task_id, u)
        role = u['role']
        if role in ('admin', 'editor'):
            permitted = {'instructions', 'reference', 'feedback'}
        elif role == 'writer' and t['writer_id'] == u['id']:
            permitted = {'draft', 'final', 'revision'}
        elif role in ('client', 'bidder') and t['created_by'] == u['id']:
            permitted = {'instructions', 'reference'}
        else:
            permitted = set()
        if category not in permitted:
            raise HTTPException(403, 'You cannot upload that type of file to this task.')
        if t['status'] in ('Approved', 'Delivered'):
            raise HTTPException(409, 'This task is completed and no longer accepts new attachments.')
        if role == 'writer' and t['status'] not in ('Assigned','In Progress','In Review','Revision Requested'):
            raise HTTPException(409, 'You can upload work after the task has been assigned to you.')
        if not file.filename:
            raise HTTPException(400, 'Choose a file to upload.')
        original_name = Path(str(file.filename).replace('\\', '/')).name.strip()
        if not original_name or len(original_name) > 180 or any(ord(c)<32 for c in original_name):
            raise HTTPException(400, 'Use a filename of up to 180 characters without control characters.')
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_FILE_TYPES:
            raise HTTPException(400, 'Unsupported file type. Use PDF, Word, PowerPoint, Excel, text, or common image files.')
        folder = UPLOAD_FOLDER / str(task_id)
        folder.mkdir(parents=True, exist_ok=True)
        stored_name = uuid.uuid4().hex + ext
        stored_path = folder / stored_name
        size = 0
        try:
            with stored_path.open('xb') as output:
                while True:
                    part = await file.read(1024 * 1024)
                    if not part:
                        break
                    size += len(part)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(413, 'File exceeds 20 MB. Please upload a smaller file.')
                    output.write(part)
            if not size:
                raise HTTPException(400, 'Empty files cannot be uploaded.')
            with con:
                cur = con.execute('''INSERT INTO task_files(task_id,uploader_id,category,original_name,stored_name,size_bytes,created_at)
                                     VALUES(?,?,?,?,?,?,?)''',
                                  (task_id, u['id'], category, original_name, stored_name, size, timestamp()))
                file_id = cur.lastrowid
                recipients = ([t['writer_id']] if role in ('admin','editor','client','bidder') else managers(con))
                notify(con, [x for x in recipients if x and x != u['id']],
                       f'{u["name"]} attached {original_name} to task #{task_id}.', task_id)
            row = con.execute('''SELECT f.*, x.name AS uploader_name FROM task_files f
                                 JOIN users x ON x.id=f.uploader_id WHERE f.id=?''', (file_id,)).fetchone()
            return file_row_to_public(row)
        except Exception:
            try:
                stored_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
    finally:
        await file.close()
        con.close()


@app.get('/api/tasks/{task_id}/files/{file_id}')
def download_task_file(task_id: int, file_id: int, request: Request):
    con, u = session_request(request)
    try:
        fetch_task(con, task_id, u)
        row = con.execute('SELECT * FROM task_files WHERE id=? AND task_id=?', (file_id, task_id)).fetchone()
        if not row or not can_read_upload(u,row):
            raise HTTPException(404, 'Attachment not found or access denied.')
        stored_path = UPLOAD_FOLDER / str(task_id) / row['stored_name']
        if not stored_path.is_file():
            raise HTTPException(404, 'File is no longer available on the server.')
        return FileResponse(stored_path, filename=row['original_name'], media_type='application/octet-stream',
                            headers={'X-Content-Type-Options':'nosniff', 'Cache-Control':'private, no-store'})
    finally:
        con.close()


@app.get('/api/tasks/{task_id}/messages')
def messages(task_id: int, request: Request):
    con, u = session_request(request)
    try:
        fetch_task(con, task_id, u)
        return [dict(m) for m in con.execute('''SELECT m.id,m.body,m.created_at,u.name AS sender
                    FROM messages m JOIN users u ON u.id=m.user_id
                    WHERE m.task_id=? ORDER BY m.id''', (task_id,))]
    finally: con.close()

@app.post('/api/tasks/{task_id}/messages', status_code=201)
def add_message(task_id: int, data: NewMessage, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        task = fetch_task(con, task_id, u)
        body = data.body.strip()
        if not 1 <= len(body) <= 2000: raise HTTPException(400, 'Message must contain 1–2,000 characters.')
        with con:
            con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',
                        (task_id, u['id'], body, timestamp()))
            notify(con, [x for x in [task['created_by'],task['writer_id'],*managers(con)] if x != u['id']],
                   f'New message from {u["name"]} on task #{task_id}.', task_id)
        return {'ok': True}
    finally: con.close()

@app.get('/api/notifications')
def notifications(request: Request):
    con, u = session_request(request)
    try:
        items = [dict(n) for n in con.execute('''SELECT id,text,task_id,created_at,read_at FROM notifications
                            WHERE user_id=? ORDER BY id DESC LIMIT 80''', (u['id'],))]
        return {'items': items, 'unread': sum(n['read_at'] is None for n in items)}
    finally: con.close()

@app.post('/api/notifications/{notification_id}/read')
def read_notification(notification_id: int, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        with con:
            con.execute('UPDATE notifications SET read_at=? WHERE id=? AND user_id=? AND read_at IS NULL',
                        (timestamp(), notification_id, u['id']))
        return {'ok': True}
    finally: con.close()

@app.post('/api/notifications/read-all')
def read_all(request: Request):
    con, u = session_request(request, csrf=True)
    try:
        with con:
            con.execute('UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL',
                        (timestamp(), u['id']))
        return {'ok': True}
    finally: con.close()
