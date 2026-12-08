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
from datetime import date, datetime, timezone, timedelta
from io import BytesIO
from xml.sax.saxutils import escape as xml_escape
import asyncio
import json
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from html import escape as html_escape
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, File, Form, BackgroundTasks
from fastapi.responses import FileResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import payout_cycle
from local_ai_review import analyze_file, analyze_document_text, MAX_EXTRACTED_CHARS, LOCAL_EXTENSIONS, MAX_REVIEW_BYTES, LOCAL_REVIEW_THRESHOLD

HERE = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get('AWH_DB', str(HERE / 'data' / 'hub.sqlite')))
DATABASE.parent.mkdir(parents=True, exist_ok=True)
SESSION_SECONDS = 7 * 24 * 3600
PASSWORD_ROUNDS = 250_000
SERVICES = ['Proofreading & Editing', 'Research Guidance', 'Citation Formatting', 'Document Formatting', 'Writing Coaching', 'Quality Review']
PENDING_SERVICE = 'Pending editor details'
VALID_STATUSES = ['New', 'Assigned', 'In Progress', 'In Review', 'Revision Requested', 'Approved', 'Delivered', 'Sent to Client', 'Finished', 'Cancelled', 'Needs Clarification']
UPLOAD_FOLDER = DATABASE.parent / 'uploads'
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
# A provider result is an estimate, not proof of authorship. Review remains human-led.
AI_REVIEW_LIMIT = 10.0
AI_GATE_ENABLED = os.environ.get('AWH_AI_GATE_ENABLED', '0').strip().lower() in ('1','true','yes')
GRAMMARLY_TOKEN = ''  # External scanning intentionally disabled in built-in-only version.
GRAMMARLY_AI_URL = 'https://api.grammarly.com/ecosystem/api/v1/ai-detection'
GRAMMARLY_EXTS = {'.doc','.docx','.odt','.txt','.rtf'}
GRAMMARLY_MAX_BYTES = 4 * 1024 * 1024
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
          role TEXT NOT NULL CHECK (role IN ('admin','editor','writer','client','bidder','account_owner')),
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
            'bidder_paid_at': 'TEXT',
            'order_number': 'TEXT',
            'received_date': "TEXT NOT NULL DEFAULT ''",
            'prepared_at': 'TEXT',
            'cancelled_at': 'TEXT',
            'cancelled_by': 'INTEGER',
            'cancel_reason': "TEXT NOT NULL DEFAULT ''",
            'client_paid_at': 'TEXT',
            'sent_to_client_at': 'TEXT',
            'deadline_alert_sent_at': 'TEXT',
            'paper_type': "TEXT NOT NULL DEFAULT 'Other'",
            'subject': "TEXT NOT NULL DEFAULT 'General'",
            'word_count': 'INTEGER NOT NULL DEFAULT 0',
            'citation_format': "TEXT NOT NULL DEFAULT 'Not specified'",
            'source_count': 'INTEGER NOT NULL DEFAULT 0',
            'work_service': "TEXT NOT NULL DEFAULT 'Writing'",
            'cancel_type': "TEXT NOT NULL DEFAULT ''",
            'client_request_id': 'INTEGER',
            'writer_paid_amount_kes': 'REAL',
            'bidder_paid_amount_kes': 'REAL'
        }
        needs_change = "'bidder'" not in existing_schema or "'account_owner'" not in existing_schema or bool(additions.keys() - fields)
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
              role TEXT NOT NULL CHECK (role IN ('admin','editor','writer','client','bidder','account_owner')),
              created_at TEXT NOT NULL
            )''')
            con.execute('INSERT INTO users_finance_new SELECT id,name,email,password_hash,role,created_at FROM users')
            con.execute('DROP TABLE users')
            con.execute('ALTER TABLE users_finance_new RENAME TO users')
            con.commit()
        # Add account-owner login permissions while preserving existing user IDs and sessions.
        if "'account_owner'" not in existing_schema:
            con.execute('BEGIN')
            con.execute('''CREATE TABLE users_owners_new (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
              password_hash TEXT NOT NULL,
              role TEXT NOT NULL CHECK (role IN ('admin','editor','writer','client','bidder','account_owner')),
              created_at TEXT NOT NULL
            )''')
            con.execute('INSERT INTO users_owners_new SELECT id,name,email,password_hash,role,created_at FROM users')
            con.execute('DROP TABLE users')
            con.execute('ALTER TABLE users_owners_new RENAME TO users')
            con.commit()
        con.executescript('''
        CREATE TABLE IF NOT EXISTS source_accounts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          label TEXT NOT NULL UNIQUE,
          platform TEXT NOT NULL DEFAULT '',
          owner_user_id INTEGER REFERENCES users(id),
          active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS quality_reviews (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL REFERENCES tasks(id),
          file_id INTEGER REFERENCES task_files(id),
          reviewer_id INTEGER NOT NULL REFERENCES users(id),
          ai_percentage REAL,
          grammar_issues INTEGER,
          note TEXT NOT NULL DEFAULT '',
          checked_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_quality_task ON quality_reviews(task_id);
        CREATE TABLE IF NOT EXISTS fines (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          recipient_id INTEGER NOT NULL REFERENCES users(id),
          order_id INTEGER REFERENCES tasks(id),
          amount_kes REAL NOT NULL CHECK (amount_kes>0),
          reason TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'Open' CHECK(status IN ('Open','Waived')),
          created_by INTEGER NOT NULL REFERENCES users(id),
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_fines_recipient ON fines(recipient_id,status);
        ''')
        con.executescript("""
        CREATE TABLE IF NOT EXISTS client_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL REFERENCES users(id),
            owner_id INTEGER NOT NULL REFERENCES users(id),
            title TEXT NOT NULL, paper_type TEXT NOT NULL, subject TEXT NOT NULL,
            work_service TEXT NOT NULL, unit_type TEXT NOT NULL,
            quantity INTEGER NOT NULL, word_count INTEGER NOT NULL,
            citation_format TEXT NOT NULL, source_count INTEGER NOT NULL,
            instructions TEXT NOT NULL, deadline TEXT NOT NULL,
            created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Requested',
            priority TEXT NOT NULL DEFAULT 'Normal',
            linked_task_id INTEGER REFERENCES tasks(id)
        );
        CREATE INDEX IF NOT EXISTS ix_client_requests_owner ON client_requests(owner_id);
        CREATE INDEX IF NOT EXISTS ix_client_requests_client ON client_requests(client_id);
        CREATE TABLE IF NOT EXISTS client_request_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL REFERENCES client_requests(id),
            uploader_id INTEGER NOT NULL REFERENCES users(id),
            original_name TEXT NOT NULL, stored_name TEXT NOT NULL UNIQUE,
            size_bytes INTEGER NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS order_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL REFERENCES tasks(id),
            event_type TEXT NOT NULL, actor_id INTEGER NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_events_task ON order_events(task_id,event_type);
        CREATE TABLE IF NOT EXISTS bidder_reviews (
            task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
            owner_id INTEGER NOT NULL REFERENCES users(id),
            bidder_id INTEGER NOT NULL REFERENCES users(id),
            stars INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
            note TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS owner_reviews (
            request_id INTEGER PRIMARY KEY REFERENCES client_requests(id),
            client_id INTEGER NOT NULL REFERENCES users(id),
            owner_id INTEGER NOT NULL REFERENCES users(id),
            stars INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
            note TEXT NOT NULL, created_at TEXT NOT NULL
        );
        """)
        # Owner-scoped team memberships are added without rebuilding users or losing sessions.
        user_columns={r['name'] for r in con.execute('PRAGMA table_info(users)').fetchall()}
        if 'owner_user_id' not in user_columns:
            con.execute('ALTER TABLE users ADD COLUMN owner_user_id INTEGER REFERENCES users(id)')
        con.executescript('''
        CREATE TABLE IF NOT EXISTS email_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER REFERENCES users(id),
          recipient TEXT NOT NULL,
          event TEXT NOT NULL,
          status TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_users_owner ON users(owner_user_id);
        CREATE TABLE IF NOT EXISTS staff_income (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          recipient_id INTEGER NOT NULL REFERENCES users(id),
          order_id INTEGER REFERENCES tasks(id),
          amount_kes REAL NOT NULL CHECK (amount_kes>0),
          description TEXT NOT NULL,
          created_at TEXT NOT NULL,
          paid_at TEXT,
          created_by INTEGER NOT NULL REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS ix_staff_income_recipient ON staff_income(recipient_id,created_at);
        ''')
        staff_columns={r['name'] for r in con.execute('PRAGMA table_info(staff_income)').fetchall()}
        if 'voided_at' not in staff_columns:
            con.execute('ALTER TABLE staff_income ADD COLUMN voided_at TEXT')
        if 'void_reason' not in staff_columns:
            con.execute("ALTER TABLE staff_income ADD COLUMN void_reason TEXT NOT NULL DEFAULT ''")
        additions.update({
            'source_account_id':'INTEGER REFERENCES source_accounts(id)',
            'delivered_at':'TEXT',
            'hold_release_at':'TEXT'
        })
        for field, definition in additions.items():
            if field not in fields:
                con.execute(f'ALTER TABLE tasks ADD COLUMN {field} {definition}')
        con.execute('''UPDATE staff_income SET voided_at=(SELECT cancelled_at FROM tasks WHERE id=staff_income.order_id),
          void_reason='Cancelled order: no personal earnings are due' WHERE paid_at IS NULL AND voided_at IS NULL
          AND order_id IN (SELECT id FROM tasks WHERE status='Cancelled')''')
        # Older orders keep their existing numeric IDs and receive unique searchable order numbers.
        con.execute("UPDATE tasks SET order_number='AWM-' || printf('%06d',id) WHERE order_number IS NULL OR trim(order_number)=''")
        con.execute("UPDATE tasks SET received_date=substr(created_at,1,10) WHERE received_date IS NULL OR received_date=''")
        con.execute("UPDATE tasks SET prepared_at=created_at WHERE prepared_at IS NULL AND (writer_id IS NOT NULL OR (length(trim(instructions)) >= 10 AND length(trim(deadline)) = 10)) AND service<>?", (PENDING_SERVICE,))
        # Client/bidder conversations, feedback, and privacy-limited presence.
        request_columns={r['name'] for r in con.execute('PRAGMA table_info(client_requests)').fetchall()}
        if 'bidder_id' not in request_columns:
            con.execute('ALTER TABLE client_requests ADD COLUMN bidder_id INTEGER REFERENCES users(id)')
        user_cols={r['name'] for r in con.execute('PRAGMA table_info(users)').fetchall()}
        if 'last_seen_at' not in user_cols:
            con.execute('ALTER TABLE users ADD COLUMN last_seen_at TEXT')
        note_cols={r['name'] for r in con.execute('PRAGMA table_info(notifications)').fetchall()}
        if 'request_id' not in note_cols:
            con.execute('ALTER TABLE notifications ADD COLUMN request_id INTEGER')
        con.executescript('''
        CREATE TABLE IF NOT EXISTS request_messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          request_id INTEGER NOT NULL REFERENCES client_requests(id),
          sender_id INTEGER NOT NULL REFERENCES users(id),
          body TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_request_messages_req ON request_messages(request_id,id);
        CREATE TABLE IF NOT EXISTS request_feedback (
          request_id INTEGER PRIMARY KEY REFERENCES client_requests(id),
          client_id INTEGER NOT NULL REFERENCES users(id),
          verdict TEXT NOT NULL CHECK (verdict IN ('satisfied','unsatisfied')),
          reason TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_request_bidder ON client_requests(bidder_id);
        ''')
        # Account access controls: soft-deactivation preserves historical orders and finance.
        ucols={r['name'] for r in con.execute('PRAGMA table_info(users)').fetchall()}
        if 'disabled_at' not in ucols:
            con.execute('ALTER TABLE users ADD COLUMN disabled_at TEXT')
        if 'disabled_by' not in ucols:
            con.execute('ALTER TABLE users ADD COLUMN disabled_by INTEGER')
        if 'disabled_reason' not in ucols:
            con.execute("ALTER TABLE users ADD COLUMN disabled_reason TEXT NOT NULL DEFAULT ''")
        con.executescript('''
        CREATE TABLE IF NOT EXISTS account_access_requests (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          kind TEXT NOT NULL CHECK(kind IN ('password_reset','deactivation')),
          status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Rejected','Completed')),
          reviewer_id INTEGER REFERENCES users(id),
          owner_id INTEGER REFERENCES users(id),
          reason TEXT NOT NULL DEFAULT '',
          requested_at TEXT NOT NULL,
          reviewed_at TEXT,
          token_hash TEXT UNIQUE,
          token_expires_at TEXT
        );
        CREATE INDEX IF NOT EXISTS ix_account_requests_user ON account_access_requests(user_id,kind,status);
        CREATE INDEX IF NOT EXISTS ix_account_requests_owner ON account_access_requests(owner_id,status);
        CREATE TABLE IF NOT EXISTS account_security_audit (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          actor_id INTEGER REFERENCES users(id),
          affected_id INTEGER REFERENCES users(id),
          action TEXT NOT NULL,
          reason TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        );
        ''')
        # Announcements and file-removal history. No existing rows or uploaded files are overwritten.
        con.executescript('''
        CREATE TABLE IF NOT EXISTS system_announcements (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          author_id INTEGER NOT NULL REFERENCES users(id),
          title TEXT NOT NULL,
          body TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_system_announcement_time ON system_announcements(id DESC);
        ''')
        existing_notif_cols={r['name'] for r in con.execute('PRAGMA table_info(notifications)').fetchall()}
        if 'announcement_id' not in existing_notif_cols:
            con.execute('ALTER TABLE notifications ADD COLUMN announcement_id INTEGER REFERENCES system_announcements(id)')
        for upload_table in ('task_files','client_request_files'):
            upload_cols={r['name'] for r in con.execute(f'PRAGMA table_info({upload_table})').fetchall()}
            if 'deleted_at' not in upload_cols:
                con.execute(f'ALTER TABLE {upload_table} ADD COLUMN deleted_at TEXT')
            if 'deleted_by' not in upload_cols:
                con.execute(f'ALTER TABLE {upload_table} ADD COLUMN deleted_by INTEGER REFERENCES users(id)')
        # Provider jobs are metadata only; original accounts, orders, and documents are untouched.
        con.executescript('''
        CREATE TABLE IF NOT EXISTS ai_scan_jobs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL REFERENCES tasks(id),
          file_id INTEGER NOT NULL REFERENCES task_files(id),
          requested_by INTEGER NOT NULL REFERENCES users(id),
          provider TEXT NOT NULL DEFAULT 'Grammarly AI Detection API',
          request_id TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'PENDING',
          error_message TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          finished_at TEXT
        );
        CREATE INDEX IF NOT EXISTS ix_ai_scan_task_file ON ai_scan_jobs(task_id,file_id,id);
        CREATE TABLE IF NOT EXISTS local_ai_reviews (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL REFERENCES tasks(id),
          file_id INTEGER NOT NULL REFERENCES task_files(id),
          reviewed_by INTEGER NOT NULL REFERENCES users(id),
          checked_at TEXT NOT NULL,
          method TEXT NOT NULL DEFAULT 'local-writing-patterns-v1',
          file_sha256 TEXT NOT NULL,
          score INTEGER,
          status TEXT NOT NULL,
          report_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_local_ai_review_task_file ON local_ai_reviews(task_id,file_id,id);
        CREATE TABLE IF NOT EXISTS local_review_overrides (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id INTEGER NOT NULL REFERENCES tasks(id),
          file_id INTEGER NOT NULL REFERENCES task_files(id),
          approved_by INTEGER NOT NULL REFERENCES users(id),
          reason TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_local_overrides_file ON local_review_overrides(task_id,file_id,id);
        ''')
        # Additive payout-cycle schema; preserve all prior paid amounts and dates.
        for table, cols in (('tasks', {'last_finished_at':'TEXT','writer_paid_method':'TEXT','bidder_paid_method':'TEXT'}), ('staff_income', {'paid_method':'TEXT'})):
            current={r['name'] for r in con.execute(f'PRAGMA table_info({table})')}
            for col, definition in cols.items():
                if col not in current:
                    con.execute(f'ALTER TABLE {table} ADD COLUMN {col} {definition}')
        con.execute("""UPDATE tasks SET last_finished_at=COALESCE(
            (SELECT MAX(created_at) FROM order_events WHERE task_id=tasks.id AND event_type='Finished'),client_paid_at)
            WHERE last_finished_at IS NULL AND status='Finished'""")
        con.execute("""CREATE TABLE IF NOT EXISTS scheduled_payouts (
            id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
            recipient_type TEXT NOT NULL CHECK(recipient_type IN ('writer','bidder','staff_income')),
            record_id INTEGER NOT NULL, recipient_id INTEGER NOT NULL REFERENCES users(id),
            cycle_date TEXT NOT NULL, amount_kes REAL NOT NULL, recorded_at TEXT NOT NULL,
            UNIQUE(recipient_type,record_id))""")
        # V8 issue history is additive. Never alter prior financial records.
        con.execute("""CREATE TABLE IF NOT EXISTS order_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL REFERENCES tasks(id),
            kind TEXT NOT NULL CHECK(kind IN ('underbid','clarification')),
            requested_by INTEGER NOT NULL REFERENCES users(id), reason TEXT NOT NULL,
            requested_units INTEGER, created_at TEXT NOT NULL, prior_status TEXT,
            prior_deadline TEXT, remaining_seconds INTEGER,
            resolved_at TEXT, resolved_by INTEGER REFERENCES users(id), resolution TEXT,
            outcome TEXT, approved_units INTEGER, extra_usd REAL, old_quantity INTEGER,
            old_usd REAL, new_deadline TEXT)""")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_open_order_issue ON order_issues(task_id,kind) WHERE resolved_at IS NULL")
        if 'deadline_at_event' not in {r['name'] for r in con.execute('PRAGMA table_info(order_events)')}:
            con.execute('ALTER TABLE order_events ADD COLUMN deadline_at_event TEXT')
        # Backfill pre-update requests from their linked order's bidder, preserving all records.
        con.execute('''UPDATE client_requests SET bidder_id=(SELECT bidder_id FROM tasks WHERE tasks.id=client_requests.linked_task_id)
                       WHERE bidder_id IS NULL AND linked_task_id IS NOT NULL''')
        # Existing unlinked requests can be picked up by the owner's first available bidder.
        con.execute('''UPDATE client_requests SET bidder_id=(SELECT id FROM users
                WHERE role='bidder' AND owner_user_id=client_requests.owner_id ORDER BY id LIMIT 1)
                WHERE bidder_id IS NULL AND status='Requested' AND EXISTS
                (SELECT 1 FROM users WHERE role='bidder' AND owner_user_id=client_requests.owner_id)''')
        con.execute('CREATE UNIQUE INDEX IF NOT EXISTS ix_tasks_order_number ON tasks(order_number COLLATE NOCASE)')
        con.execute('CREATE UNIQUE INDEX IF NOT EXISTS ix_tasks_client_request ON tasks(client_request_id) WHERE client_request_id IS NOT NULL')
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
    if role not in {'admin', 'editor', 'writer', 'client', 'bidder', 'account_owner'}:
        raise HTTPException(400, 'Invalid role.')
    try:
        cur = con.execute('INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)',
                          (name, email, password_hash(password), role, timestamp()))
        return cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'An account with this email already exists.')


def safe_user(u: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {k: u[k] for k in ('id', 'name', 'email', 'role', 'owner_user_id', 'disabled_at')}


def session_request(request: Request, csrf: bool = False) -> tuple[sqlite3.Connection, sqlite3.Row]:
    token = request.cookies.get('awh_session')
    if not token:
        raise HTTPException(401, 'Please log in to continue.')
    con = db()
    hashed = hashlib.sha256(token.encode()).hexdigest()
    user = con.execute('''SELECT users.*, sessions.csrf_token, sessions.expires_at
                      FROM sessions JOIN users ON users.id = sessions.user_id
                      WHERE sessions.token_hash = ?''', (hashed,)).fetchone()
    if not user or user['expires_at'] <= int(time.time()) or user['disabled_at']:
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


def notify_request(con, recipients: list[int], text: str, request_id: int):
    for uid in set(x for x in recipients if x):
        con.execute('INSERT INTO notifications(user_id,request_id,text,created_at) VALUES(?,?,?,?)',
                    (uid,request_id,text,timestamp()))


def presence_info(row):
    last=row['last_seen_at'] if row else None
    try:
        live=bool(last and (datetime.now(timezone.utc)-datetime.fromisoformat(last.replace('Z','+00:00'))).total_seconds()<90)
    except (ValueError,TypeError):live=False
    return {'id':row['id'] if row else None,'name':row['name'] if row else 'Unassigned',
            'role':row['role'] if row else None,'last_seen':last,'online':live}



def mail_configured() -> bool:
    return all(os.environ.get(k, '').strip() for k in ('RESEND_API_KEY', 'AWH_EMAIL_FROM', 'AWH_PUBLIC_URL'))


def send_event_email(user_id: int, email: str, subject: str, message: str, event: str):
    """Resend's HTTPS API works on Railway Trial/Hobby; no plaintext passwords are emailed."""
    status, detail = 'not_configured', 'Email provider not configured.'
    if mail_configured():
        try:
            url = os.environ['AWH_PUBLIC_URL'].strip().rstrip('/')
            if not url.startswith('https://'):
                raise ValueError('AWH_PUBLIC_URL must be HTTPS.')
            body = json.dumps({
                'from': os.environ['AWH_EMAIL_FROM'].strip(), 'to': [email],
                'subject': subject,
                'html': '<div style="font-family:Arial,sans-serif;line-height:1.6">'
                        '<h2>A Writers Master Hub</h2><p>' + html_escape(message) +
                        '</p><p><a href="' + html_escape(url, quote=True) + '">Open your workspace</a></p>'
                        '<small>This notification does not include your password or confidential files.</small></div>'
            }).encode('utf-8')
            request = urllib.request.Request('https://api.resend.com/emails', data=body,
                headers={'Authorization': 'Bearer ' + os.environ['RESEND_API_KEY'],
                         'Content-Type': 'application/json', 'User-Agent': 'A-Writers-Master-Hub/1.0'},
                method='POST')
            with urllib.request.urlopen(request, timeout=8) as response:
                if response.status not in (200, 201, 202):
                    raise RuntimeError('Email API returned HTTP ' + str(response.status))
            status, detail = 'sent', 'Accepted by the email service (inbox delivery not guaranteed).'
        except urllib.error.HTTPError as exc:
            status, detail = 'error', 'Email provider returned HTTP ' + str(exc.code)
        except Exception as exc:
            # Avoid logging API keys, request bodies, or full provider responses.
            status, detail = 'error', type(exc).__name__
    try:
        with db() as con:
            con.execute('INSERT INTO email_logs(user_id,recipient,event,status,detail,created_at) VALUES(?,?,?,?,?,?)',
                        (user_id, email, event, status, detail, timestamp()))
    except Exception as exc:
        print('Email log could not be saved: '+type(exc).__name__,flush=True)


def queue_event_email(background: BackgroundTasks, con: sqlite3.Connection, recipient_ids: list[int], event: str, subject: str, message: str):
    unique = [int(x) for x in set(recipient_ids) if x]
    if not unique: return
    marks=','.join('?' for _ in unique)
    for row in con.execute(f'SELECT id,email FROM users WHERE id IN ({marks})', unique):
        background.add_task(send_event_email, row['id'], row['email'], subject, message, event)


def owner_user_for_source(con, source_id):
    if source_id is None: return None
    row=con.execute('SELECT owner_user_id FROM source_accounts WHERE id=?',(source_id,)).fetchone()
    return row['owner_user_id'] if row else None


def managers(con: sqlite3.Connection) -> list[int]:
    return [u['id'] for u in con.execute("SELECT id FROM users WHERE role IN ('admin','editor')")]


def visible_tasks_sql(user: sqlite3.Row) -> tuple[str, list[Any]]:
    if user['role'] in ('admin', 'editor'):
        return '1=1', []
    if user['role'] == 'writer':
        return 't.writer_id=?', [user['id']]
    if user['role'] == 'bidder':
        return 't.bidder_id=?', [user['id']]
    if user['role'] == 'account_owner':
        return 't.source_account_id IN (SELECT id FROM source_accounts WHERE owner_user_id=?)', [user['id']]
    if user['role'] == 'client':
        return 't.client_request_id IN (SELECT id FROM client_requests WHERE client_id=?)', [user['id']]
    return 't.created_by=?', [user['id']]


def fetch_task(con: sqlite3.Connection, tid: int, user: sqlite3.Row):
    clause, params = visible_tasks_sql(user)
    task = con.execute(f'''SELECT t.*, c.name AS created_by_name, w.name AS writer_name, b.name AS bidder_name, sa.label AS source_account_name, sa.platform AS source_platform
                          FROM tasks t JOIN users c ON c.id=t.created_by
                          LEFT JOIN users w ON w.id=t.writer_id
                          LEFT JOIN users b ON b.id=t.bidder_id
                          LEFT JOIN source_accounts sa ON sa.id=t.source_account_id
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


def task_dict(t: sqlite3.Row, role: str, con: sqlite3.Connection | None = None) -> dict[str, Any]:
    obj = dict(t)
    obj['prepared'] = bool(obj.get('prepared_at'))
    if con is not None:
        issues = [dict(r) for r in con.execute("SELECT * FROM order_issues WHERE task_id=? AND resolved_at IS NULL ORDER BY id",(obj['id'],))]
        if role=='client':
            issues=[{k:r[k] for k in ('id','kind','created_at')} for r in issues if r['kind']=='clarification']
        elif role=='writer':
            for r in issues:
                for k in ('old_usd','extra_usd'):r.pop(k,None)
        obj['open_issues']=issues
    else: obj['open_issues']=[]
    obj['has_writer'] = bool(obj.get('writer_id'))
    value = money(obj['order_usd']) * money(obj['usd_kes_rate'])
    revenue = value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    writer = (Decimal(obj['quantity']) * money(obj['cpp_kes'])).quantize(Decimal('0.01')) if obj['writer_id'] else Decimal('0')
    bidder = (revenue * money(obj['commission_pct']) / 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if obj['bidder_id'] else Decimal('0')
    # Cancelled entries remain in the audit log but are never counted as payable earnings.
    if obj['status'] == 'Cancelled':
        revenue = writer = bidder = Decimal('0')
    now = datetime.now(timezone.utc)
    release_at = obj.get('hold_release_at')
    if obj['status'] == 'Cancelled':
        revenue_stage = 'Cancelled'
    elif not obj.get('client_paid_at'):
        revenue_stage = 'Pending'
    elif release_at and payout_cycle.parse(release_at) is None:
        revenue_stage = 'On Hold'
    elif release_at and payout_cycle.parse(release_at) > now:
        revenue_stage = 'On Hold'
    else:
        revenue_stage = 'Available'
    fine_writer=fine_bidder=Decimal('0')
    if con is not None and obj['status']!='Cancelled':
        grouped=con.execute("SELECT recipient_id,SUM(amount_kes) AS total FROM fines WHERE order_id=? AND status='Open' GROUP BY recipient_id",(obj['id'],)).fetchall()
        fines_by={row['recipient_id']:money(row['total']) for row in grouped}
        fine_writer=fines_by.get(obj['writer_id'],Decimal('0')) if obj['writer_id'] else Decimal('0')
        fine_bidder=fines_by.get(obj['bidder_id'],Decimal('0')) if obj['bidder_id'] else Decimal('0')
    writer_net=max(Decimal('0'),writer-fine_writer)
    bidder_net=max(Decimal('0'),bidder-fine_bidder)
    obj.update({'writer_fines_kes':float(fine_writer),'bidder_fines_kes':float(fine_bidder),
                'writer_net_kes':float(writer_net),'bidder_net_kes':float(bidder_net),
                'writer_paid_amount_kes': obj.get('writer_paid_amount_kes'),
                'bidder_paid_amount_kes': obj.get('bidder_paid_amount_kes')})
    due=payout_cycle.eligible_cycle(obj)
    obj['payout_cycle_date']=due.date().isoformat() if due else None
    obj['payout_cycle_enabled']=payout_cycle.enabled()
    obj['revenue_stage'] = revenue_stage
    obj['client_paid'] = bool(obj.get('client_paid_at'))
    obj.update({'revenue_kes': float(revenue), 'writer_pay_kes': float(writer),
                'bidder_commission_kes': float(bidder), 'owner_balance_kes': float(revenue - writer_net - bidder_net)})
    if role == 'writer':
        for field in ('order_usd','usd_kes_rate','bidder_id','bidder_name','commission_pct', 'revenue_kes','bidder_commission_kes','bidder_net_kes','bidder_fines_kes','bidder_paid_amount_kes','owner_balance_kes','bidder_paid_at','bidder_paid_method'):
            obj.pop(field, None)
    elif role == 'bidder':
        for field in ('cpp_kes','writer_pay_kes','writer_net_kes','writer_fines_kes','writer_paid_amount_kes','writer_paid_at','owner_balance_kes','writer_id','writer_name','writer_paid_method'):
            obj.pop(field, None)
    elif role == 'client':
        for field in ('order_usd','usd_kes_rate','bidder_id','bidder_name','commission_pct','revenue_kes','writer_pay_kes','cpp_kes','bidder_commission_kes','owner_balance_kes','writer_paid_at','bidder_paid_at','writer_paid_method','bidder_paid_method','payout_cycle_date','payout_cycle_enabled'):
            obj.pop(field, None)
    elif role == 'editor':
        obj.pop('owner_balance_kes', None)
        obj.pop('writer_paid_at', None)
        obj.pop('bidder_paid_at', None)
        obj.pop('writer_paid_method', None)
        obj.pop('bidder_paid_method', None)
    return obj


class Credentials(BaseModel):
    email: str
    password: str

class Registration(Credentials):
    name: str

class StaffRegistration(Registration):
    role: str
    owner_user_id: int | None = None

class TeamOwnerChange(BaseModel):
    owner_user_id: int | None = None

class TaskCreate(BaseModel):
    order_number: str = ''
    received_date: str = ''
    title: str = ''
    service: str = ''
    instructions: str = ''
    deadline: str = ''
    priority: str = 'Normal'
    writer_id: int | None = None
    unit_type: str = 'Pages'
    quantity: int = Field(default=1, ge=1, le=10000)
    cpp_kes: float = 0
    order_usd: float = 0
    usd_kes_rate: float | None = None
    bidder_id: int | None = None
    source_account_id: int | None = None
    client_request_id: int | None = None

class PrepareOrder(BaseModel):
    title: str
    service: str
    instructions: str
    deadline: str
    paper_type: str = 'Other'
    subject: str = 'General'
    word_count: int = Field(default=0, ge=0, le=2000000)
    citation_format: str = 'Not specified'
    source_count: int = Field(default=0, ge=0, le=10000)
    work_service: str = 'Writing'

class CancelOrder(BaseModel):
    reason: str = Field(min_length=8, max_length=1500)
    cancel_type: str = 'entry_error'

class Assign(BaseModel):
    writer_id: int
    unit_type: str = 'Pages'
    quantity: int = Field(default=1, ge=1, le=10000)
    cpp_kes: float = Field(gt=0)
    order_usd: float = Field(ge=0)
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

class FineCreate(BaseModel):
    recipient_id: int
    order_id: int | None = None
    amount_kes: float = Field(gt=0)
    reason: str = Field(min_length=5, max_length=500)

class FineChange(BaseModel):
    status: str

class SourceAccountCreate(BaseModel):
    label: str = Field(min_length=2, max_length=100)
    platform: str = Field(default='', max_length=80)
    owner_user_id: int | None = None

class SourceAccountUpdate(BaseModel):
    active: bool | None = None
    owner_user_id: int | None = None
    label: str | None = None
    platform: str | None = None

class QualityReviewCreate(BaseModel):
    file_id: int | None = None
    ai_percentage: float | None = Field(default=None, ge=0, le=100)
    grammar_issues: int | None = Field(default=None, ge=0, le=10000)
    note: str = Field(default='', max_length=2000)


@app.get('/')
def index():
    return FileResponse(HERE / 'index.html')

# ACCOUNT RECOVERY & ACCOUNT OWNER MANAGEMENT
# Password recovery links are emailed directly to account holders and never shown to owners.
RECOVERY_TTL_MINUTES = 30
RECOVERY_REQUEST_COOLDOWN_MINUTES = 15


def _request_owner(con, user):
    if user['role'] in ('writer','bidder'):
        return user['owner_user_id']
    if user['role']=='client':
        result=con.execute('SELECT owner_id FROM client_requests WHERE client_id=? ORDER BY id DESC LIMIT 1',(user['id'],)).fetchone()
        return result['owner_id'] if result else None
    return None


def _can_manage_access(con,actor,target,*,deactivate=False):
    if actor['id']==target['id']:
        return False
    if actor['role']=='admin':
        # Prevent accounts administrators use to manage the site from being self-deleted.
        return target['role']!='admin'
    if actor['role']!='account_owner':
        return False
    if target['role'] in ('writer','bidder'):
        return target['owner_user_id']==actor['id']
    if target['role']=='client':
        link=con.execute('SELECT 1 FROM client_requests WHERE client_id=? AND owner_id=? LIMIT 1',(target['id'],actor['id'])).fetchone()
        if not link:
            return False
        # A client shared with another owner can receive a reset email but cannot be
        # globally disabled by a single owner.
        if deactivate and con.execute('SELECT 1 FROM client_requests WHERE client_id=? AND owner_id<>? LIMIT 1',(target['id'],actor['id'])).fetchone():
            return False
        return True
    return False


def _ensure_no_open_work(con,target):
    # Deactivation should not abandon work or remove access to unresolved client requests.
    if target['role']=='writer':
        active=con.execute("SELECT 1 FROM tasks WHERE writer_id=? AND status NOT IN ('Finished','Cancelled') LIMIT 1",(target['id'],)).fetchone()
    elif target['role']=='bidder':
        active=con.execute("SELECT 1 FROM tasks WHERE bidder_id=? AND status NOT IN ('Finished','Cancelled') LIMIT 1",(target['id'],)).fetchone()
        active=active or con.execute("SELECT 1 FROM client_requests WHERE bidder_id=? AND status='Requested' LIMIT 1",(target['id'],)).fetchone()
    elif target['role']=='client':
        active=con.execute("SELECT 1 FROM client_requests WHERE client_id=? AND status NOT IN ('Completed','Cancelled') LIMIT 1",(target['id'],)).fetchone()
    else:
        active=con.execute("SELECT 1 FROM source_accounts WHERE owner_user_id=? AND active=1 LIMIT 1",(target['id'],)).fetchone() if target['role']=='account_owner' else False
    if active:
        raise HTTPException(409,'Resolve or reassign active orders and requests before deleting this account.')


def _disable_user(con,actor_id,target,reason):
    _ensure_no_open_work(con,target)
    now=timestamp()
    con.execute('UPDATE users SET disabled_at=?,disabled_by=?,disabled_reason=? WHERE id=? AND disabled_at IS NULL',(now,actor_id,reason,target['id']))
    con.execute('DELETE FROM sessions WHERE user_id=?',(target['id'],))
    con.execute("UPDATE account_access_requests SET status='Rejected',reviewed_at=? WHERE user_id=? AND status='Pending'",(now,target['id']))
    con.execute('UPDATE account_access_requests SET token_hash=NULL,token_expires_at=NULL WHERE user_id=?',(target['id'],))
    con.execute('INSERT INTO account_security_audit(actor_id,affected_id,action,reason,created_at) VALUES(?,?,?,?,?)',(actor_id,target['id'],'deactivate',reason,now))


def _issue_reset_link(con,target,reviewer_id,request_id,background_tasks):
    if not mail_configured():
        raise HTTPException(503,'Email recovery is not configured. Ask the administrator to set up a verified email sender.')
    if target['disabled_at']:
        raise HTTPException(409,'This account is disabled. Ask an administrator to restore it first.')
    token=secrets.token_urlsafe(40)
    now=datetime.now(timezone.utc)
    expire=(now+timedelta(minutes=RECOVERY_TTL_MINUTES)).isoformat(timespec='seconds')
    con.execute("UPDATE account_access_requests SET token_hash=NULL,token_expires_at=NULL WHERE user_id=? AND kind='password_reset'",(target['id'],))
    if request_id is None:
        cur=con.execute("""INSERT INTO account_access_requests(user_id,kind,status,reviewer_id,owner_id,reason,requested_at,reviewed_at,token_hash,token_expires_at)
                         VALUES(?,'password_reset','Approved',?,?,?, ?,?,?,?)""",
                        (target['id'],reviewer_id,_request_owner(con,target),'Reset email initiated by authorized account manager',timestamp(),timestamp(),hashlib.sha256(token.encode()).hexdigest(),expire))
        request_id=cur.lastrowid
    else:
        con.execute("""UPDATE account_access_requests SET status='Approved',reviewer_id=?,reviewed_at=?,token_hash=?,token_expires_at=? WHERE id=?""",
                    (reviewer_id,timestamp(),hashlib.sha256(token.encode()).hexdigest(),expire,request_id))
    con.execute('INSERT INTO account_security_audit(actor_id,affected_id,action,reason,created_at) VALUES(?,?,?,?,?)',
                (reviewer_id,target['id'],'password_link_authorized','Email-only recovery',timestamp()))
    background_tasks.add_task(send_password_recovery_email,target['id'],target['email'],token)
    return request_id


def send_password_recovery_email(user_id,email,token):
    # The secret goes only to the verified recipient via HTTPS and is never logged.
    status,detail='not_configured','Email provider not configured.'
    if mail_configured():
        try:
            base=os.environ['AWH_PUBLIC_URL'].strip().rstrip('/')
            if not base.startswith('https://'):
                raise ValueError('Public website URL must use HTTPS.')
            url=base+'/#reset='+token
            body=json.dumps({'from':os.environ['AWH_EMAIL_FROM'].strip(),'to':[email],
               'subject':'A Writers Master Hub — reset your password',
               'html':'<div style="font-family:Arial,sans-serif;line-height:1.6"><h2>Reset your password</h2>'
                      '<p>A password reset was authorized for your A Writers Master Hub account.</p>'
                      '<p><a href="'+html_escape(url,quote=True)+'">Set a new password</a></p>'
                      '<p>This link expires in 30 minutes and can be used once. If you did not request this, ignore the email.</p></div>'}).encode()
            req=urllib.request.Request('https://api.resend.com/emails',data=body,
                 headers={'Authorization':'Bearer '+os.environ['RESEND_API_KEY'],'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=10) as reply:
                if reply.status not in (200,201,202):
                    raise RuntimeError('Email API returned HTTP '+str(reply.status))
            status,detail='sent','Email provider accepted the request (delivery not guaranteed).'
        except urllib.error.HTTPError as e:
            status,detail='error','Email provider returned HTTP '+str(e.code)
        except Exception as e:
            status,detail='error',type(e).__name__
    with db() as conn:
        conn.execute('INSERT INTO email_logs(user_id,recipient,event,status,detail,created_at) VALUES(?,?,?,?,?,?)',
                     (user_id,email,'password_recovery',status,detail,timestamp()))


class RecoveryEmail(BaseModel):
    email: str

class RecoverPassword(BaseModel):
    token: str = Field(min_length=30,max_length=256)
    new_password: str

class AccessRequestCreate(BaseModel):
    kind: str = 'deactivation'
    reason: str = Field(min_length=8,max_length=500)

class AccessDecision(BaseModel):
    approve: bool

class AccessReason(BaseModel):
    reason: str = Field(min_length=8,max_length=500)

class PasswordChange(BaseModel):
    old_password: str
    new_password: str


@app.post('/api/password-recovery/request')
def password_recovery_request(data:RecoveryEmail,background_tasks:BackgroundTasks):
    # Identical response for unknown, disabled and valid accounts to prevent email enumeration.
    try: email=check_email(data.email)
    except HTTPException: return {'message':'If this email is registered, recovery instructions will be processed.'}
    with db() as con:
        target=con.execute('SELECT * FROM users WHERE email=? AND disabled_at IS NULL',(email,)).fetchone()
        if target:
            cutoff=(datetime.now(timezone.utc)-timedelta(minutes=RECOVERY_REQUEST_COOLDOWN_MINUTES)).isoformat()
            existing=con.execute("SELECT 1 FROM account_access_requests WHERE user_id=? AND kind='password_reset' AND requested_at>=? LIMIT 1",(target['id'],cutoff)).fetchone()
            if not existing:
                owner_id=_request_owner(con,target)
                if target['role']=='admin' and mail_configured():
                    _issue_reset_link(con,target,target['id'],None,background_tasks)
                else:
                    con.execute("""INSERT INTO account_access_requests(user_id,kind,status,owner_id,reason,requested_at)
                        VALUES(?,'password_reset','Pending',?,'Account holder requested recovery',?)""",(target['id'],owner_id,timestamp()))
                    reviewers=[owner_id] if owner_id else [r['id'] for r in con.execute("SELECT id FROM users WHERE role='admin' AND disabled_at IS NULL")]
                    notify(con,reviewers,'A password recovery request needs your approval.')
    return {'message':'If this email is registered, recovery instructions will be processed. Ask your account owner or administrator to approve the request.'}


@app.post('/api/password-recovery/complete')
def password_recovery_complete(data:RecoverPassword):
    check_password(data.new_password)
    hashed=hashlib.sha256(data.token.encode()).hexdigest()
    with db() as con:
        r=con.execute("""SELECT a.*,u.disabled_at FROM account_access_requests a JOIN users u ON u.id=a.user_id
               WHERE a.token_hash=? AND a.kind='password_reset' AND a.status='Approved'""",(hashed,)).fetchone()
        if not r or r['disabled_at'] or not r['token_expires_at'] or datetime.fromisoformat(r['token_expires_at'])<=datetime.now(timezone.utc):
            raise HTTPException(400,'This reset link is invalid or expired. Request a new link.')
        con.execute('UPDATE users SET password_hash=? WHERE id=?',(password_hash(data.new_password),r['user_id']))
        con.execute('DELETE FROM sessions WHERE user_id=?',(r['user_id'],))
        con.execute("UPDATE account_access_requests SET status='Completed',token_hash=NULL,token_expires_at=NULL WHERE id=?",(r['id'],))
        con.execute("UPDATE account_access_requests SET token_hash=NULL,token_expires_at=NULL WHERE user_id=? AND kind='password_reset'",(r['user_id'],))
        con.execute('INSERT INTO account_security_audit(actor_id,affected_id,action,created_at) VALUES(?,?,?,?)',(r['user_id'],r['user_id'],'password_reset_completed',timestamp()))
    return {'ok':True,'message':'Your password was changed. Sign in with the new password.'}


@app.post('/api/account-access/change-password')
def account_change_password(data:PasswordChange,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        if not verify_password(data.old_password,u['password_hash']):
            raise HTTPException(400,'Current password is incorrect.')
        check_password(data.new_password)
        with con:
            con.execute('UPDATE users SET password_hash=? WHERE id=?',(password_hash(data.new_password),u['id']))
            con.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],))
            con.execute('INSERT INTO account_security_audit(actor_id,affected_id,action,created_at) VALUES(?,?,?,?)',(u['id'],u['id'],'password_changed',timestamp()))
        return {'ok':True,'message':'Password changed. Sign in again.'}
    finally: con.close()


@app.post('/api/account-access/request-deletion')
def account_request_deletion(data:AccessRequestCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        if u['role']=='admin':
            raise HTTPException(400,'Administrator accounts require a separate owner-controlled recovery process.')
        with con:
            prior=con.execute("SELECT id FROM account_access_requests WHERE user_id=? AND kind='deactivation' AND status='Pending'",(u['id'],)).fetchone()
            if not prior:
                con.execute("INSERT INTO account_access_requests(user_id,kind,reason,owner_id,requested_at) VALUES(?,'deactivation',?,?,?)",(u['id'],data.reason,_request_owner(con,u),timestamp()))
                recipient=_request_owner(con,u)
                notify(con,[recipient] if recipient else [x['id'] for x in con.execute("SELECT id FROM users WHERE role='admin' AND disabled_at IS NULL")],
                       'An account deletion request needs review.')
        return {'ok':True,'message':'Your deletion request was sent for review. Your account remains active until approved.'}
    finally:con.close()


@app.get('/api/account-access/requests')
def account_access_requests(request:Request):
    con,u=session_request(request)
    try:
        authorize(u,{'admin','account_owner'})
        rows=con.execute("""SELECT a.id,a.user_id,a.kind,a.status,a.reason,a.requested_at,a.owner_id,
                     p.name AS user_name,p.email AS user_email,p.role AS user_role
                     FROM account_access_requests a JOIN users p ON p.id=a.user_id
                     WHERE a.status='Pending' ORDER BY a.requested_at DESC""").fetchall()
        return [dict(r) for r in rows if (u['role']=='admin' or (r['owner_id']==u['id'] and
                _can_manage_access(con,u,con.execute('SELECT * FROM users WHERE id=?',(r['user_id'],)).fetchone(),
                                   deactivate=r['kind']=='deactivation')))]
    finally:con.close()


@app.post('/api/account-access/requests/{access_id}/decision')
def access_decision(access_id:int,data:AccessDecision,request:Request,background_tasks:BackgroundTasks):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        row=con.execute("SELECT * FROM account_access_requests WHERE id=? AND status='Pending'",(access_id,)).fetchone()
        if not row: raise HTTPException(404,'Pending request not found.')
        target=con.execute('SELECT * FROM users WHERE id=?',(row['user_id'],)).fetchone()
        if not _can_manage_access(con,u,target,deactivate=row['kind']=='deactivation'):
            raise HTTPException(403,'This account is not in your authorized team.')
        if u['role']=='account_owner' and row['owner_id']!=u['id']:
            raise HTTPException(403,'Another account owner is responsible for this request.')
        with con:
            if data.approve and row['kind']=='password_reset':
                _issue_reset_link(con,target,u['id'],access_id,background_tasks)
            elif data.approve:
                _disable_user(con,u['id'],target,row['reason'])
                con.execute("UPDATE account_access_requests SET status='Completed',reviewer_id=?,reviewed_at=? WHERE id=?",(u['id'],timestamp(),access_id))
            else:
                con.execute("UPDATE account_access_requests SET status='Rejected',reviewer_id=?,reviewed_at=? WHERE id=?",(u['id'],timestamp(),access_id))
                notify(con,[target['id']],'Your account access request was declined. Contact your account owner for details.')
        return {'ok':True,'status':'Approved' if data.approve else 'Rejected'}
    finally:con.close()


@app.post('/api/account-access/users/{user_id}/send-reset')
def account_send_reset(user_id:int,request:Request,background_tasks:BackgroundTasks):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        target=con.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
        if not target: raise HTTPException(404,'Account not found.')
        if not _can_manage_access(con,u,target):raise HTTPException(403,'You cannot reset this account.')
        with con:
            _issue_reset_link(con,target,u['id'],None,background_tasks)
        return {'ok':True,'message':'A private reset link was requested for the account holder’s email.'}
    finally:con.close()


@app.post('/api/account-access/users/{user_id}/deactivate')
def account_deactivate(user_id:int,data:AccessReason,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        target=con.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
        if not target:raise HTTPException(404,'Account not found.')
        if target['disabled_at']:raise HTTPException(409,'This account is already deactivated.')
        if not _can_manage_access(con,u,target,deactivate=True):raise HTTPException(403,'You cannot delete this account. Shared clients require administrator review.')
        with con: _disable_user(con,u['id'],target,data.reason)
        return {'ok':True,'message':'Account access deactivated. Orders and financial records were preserved.'}
    finally:con.close()


@app.post('/api/account-access/users/{user_id}/restore')
def account_restore(user_id:int,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        target=con.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
        if not target:raise HTTPException(404,'Account not found.')
        if not _can_manage_access(con,u,target,deactivate=True):raise HTTPException(403,'You cannot restore this account.')
        with con:
            con.execute("UPDATE users SET disabled_at=NULL,disabled_by=NULL,disabled_reason='' WHERE id=?",(user_id,))
            con.execute('INSERT INTO account_security_audit(actor_id,affected_id,action,created_at) VALUES(?,?,?,?)',(u['id'],user_id,'reactivate',timestamp()))
        return {'ok':True}
    finally:con.close()


@app.get('/api/me')
def me(request: Request):
    con, u = session_request(request)
    try:
        unread = con.execute('SELECT count(*) AS n FROM notifications WHERE user_id=? AND read_at IS NULL', (u['id'],)).fetchone()['n']
        return {'user': safe_user(u), 'csrf': u['csrf_token'], 'unread': unread}
    finally: con.close()

@app.post('/api/register', status_code=201)
def register(data: Registration, response: Response, background_tasks: BackgroundTasks):
    with db() as con:
        uid = create_user(con, data.name, data.email, data.password, 'client')
        csrf = issue_session(con, response, uid)
        notify(con, [uid], 'Your A Writers Master Hub account was created.')
        queue_event_email(background_tasks, con, [uid], 'account_created', 'Your A Writers Master Hub account is ready',
                          'Your client account has been created. Log in to your workspace.')
        user = con.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    return {'user': safe_user(user), 'csrf': csrf}

@app.post('/api/login')
def login(data: Credentials, response: Response):
    with db() as con:
        u = con.execute('SELECT * FROM users WHERE email=?', (check_email(data.email),)).fetchone()
        if not u or u['disabled_at'] or not verify_password(data.password, u['password_hash']):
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
        authorize(u, {'admin', 'editor', 'account_owner'})
        if u['role'] == 'editor':
            return [safe_user(x) for x in con.execute("SELECT * FROM users WHERE role IN ('writer','bidder') ORDER BY role,name")]
        if u['role'] == 'account_owner':
            return [safe_user(x) for x in con.execute("""SELECT * FROM users WHERE (owner_user_id=? AND role IN ('writer','bidder'))
                       OR (role='client' AND id IN (SELECT client_id FROM client_requests WHERE owner_id=?))
                       ORDER BY role,name""", (u['id'],u['id']))]
        return [safe_user(x) for x in con.execute('SELECT * FROM users ORDER BY role,name')]
    finally: con.close()

@app.post('/api/users', status_code=201)
def add_user(data: StaffRegistration, request: Request, background_tasks: BackgroundTasks):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin','account_owner'})
        if u['role']=='account_owner':
            if data.role not in {'writer','bidder'}:
                raise HTTPException(403,'Account owners can create writers and bidders only.')
            owner_id=u['id']
        else:
            if data.role not in {'writer', 'editor', 'client', 'bidder', 'account_owner'}:
                raise HTTPException(400,'Only the administrator can create editor and account-owner roles.')
            owner_id=data.owner_user_id if data.role in ('writer','bidder') else None
            if owner_id is not None and not con.execute("SELECT 1 FROM users WHERE id=? AND role='account_owner'",(owner_id,)).fetchone():
                raise HTTPException(400,'Choose a valid account owner.')
        with con:
            uid=create_user(con,data.name,data.email,data.password,data.role)
            if owner_id:
                con.execute('UPDATE users SET owner_user_id=? WHERE id=?',(owner_id,uid))
            notify(con,[uid],'Welcome to A Writers Master Hub. Your account is ready.')
            queue_event_email(background_tasks,con,[uid],'account_created',
                              'A Writers Master Hub account created',
                              'Your '+data.role+' account has been created. Ask your administrator or account owner for your initial password through a private channel.')
            usr=con.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        return safe_user(usr)
    finally: con.close()

@app.patch('/api/users/{user_id}/owner')
def change_team_owner(user_id:int,data:TeamOwnerChange,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin'})
        member=con.execute("SELECT * FROM users WHERE id=? AND role IN ('writer','bidder')",(user_id,)).fetchone()
        if not member:raise HTTPException(404,'Writer or bidder not found.')
        if data.owner_user_id is not None and not con.execute("SELECT 1 FROM users WHERE id=? AND role='account_owner'",(data.owner_user_id,)).fetchone():
            raise HTTPException(400,'Select a valid account owner.')
        with con:
            con.execute('UPDATE users SET owner_user_id=? WHERE id=?',(data.owner_user_id,user_id))
        return {'ok':True}
    finally:con.close()

@app.get('/api/mail-status')
def mail_status(request: Request):
    con,u=session_request(request)
    try:
        authorize(u,{'admin'})
        logs=[dict(r) for r in con.execute('SELECT id,recipient,event,status,detail,created_at FROM email_logs ORDER BY id DESC LIMIT 30')]
        return {'configured':mail_configured(),'logs':logs}
    finally: con.close()

def source_account_view(con, row):
    out = dict(row)
    tasks = con.execute("SELECT * FROM tasks WHERE source_account_id=? AND status<>'Cancelled'", (row['id'],)).fetchall()
    revenue = [task_dict(t,'admin',con) for t in tasks]
    out.update({'orders':len(tasks),'revenue_usd':round(sum(float(t['order_usd']) for t in tasks),2),
                'pending_kes':round(sum(t['revenue_kes'] for t in revenue if t['revenue_stage']=='Pending'),2),
                'on_hold_kes':round(sum(t['revenue_kes'] for t in revenue if t['revenue_stage']=='On Hold'),2),
                'available_kes':round(sum(t['revenue_kes'] for t in revenue if t['revenue_stage']=='Available'),2)})
    coming=[datetime.fromisoformat(t['hold_release_at']) for t in tasks if t['hold_release_at'] and task_dict(t,'admin',con)['revenue_stage']=='On Hold']
    out['next_release_at']=min(coming).isoformat() if coming else None
    return out

@app.get('/api/source-accounts')
def source_accounts(request: Request):
    con,u=session_request(request)
    try:
        if u['role'] == 'admin':
            clause, args='1=1',[]
        elif u['role'] == 'account_owner':
            clause,args='sa.owner_user_id=?',[u['id']]
        elif u['role'] in ('editor','bidder'):
            if u['role']=='bidder' and u['owner_user_id'] is not None:
                clause,args='sa.active=1 AND sa.owner_user_id=?',[u['owner_user_id']]
            else:
                clause,args='sa.active=1',[]
        else:
            raise HTTPException(403,'Accounts are not available to your role.')
        rows=con.execute(f"""SELECT sa.*, owner.name AS owner_name FROM source_accounts sa
                       LEFT JOIN users owner ON owner.id=sa.owner_user_id
                       WHERE {clause} ORDER BY sa.active DESC,sa.label""",args).fetchall()
        return [source_account_view(con,r) if u['role'] in ('admin','account_owner') else
                {'id':r['id'],'label':r['label'],'platform':r['platform'],'active':r['active']} for r in rows]
    finally:con.close()

@app.post('/api/source-accounts',status_code=201)
def add_source_account(data:SourceAccountCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        name=data.label.strip()
        if len(name)<2 or len(name)>100:raise HTTPException(400,'Account label must be 2–100 characters.')
        owner_id = u['id'] if u['role']=='account_owner' else data.owner_user_id
        if owner_id is not None and not con.execute("SELECT 1 FROM users WHERE id=? AND role='account_owner'",(owner_id,)).fetchone():
            raise HTTPException(400,'Select a registered account owner.')
        try:
            with con:
                cur=con.execute('INSERT INTO source_accounts(label,platform,owner_user_id,created_at) VALUES(?,?,?,?)',
                          (name,data.platform.strip(),owner_id,timestamp()))
            return {'id':cur.lastrowid}
        except sqlite3.IntegrityError:
            raise HTTPException(409,'An account with this label already exists.')
    finally:con.close()

@app.patch('/api/source-accounts/{account_id}')
def update_source_account(account_id:int,data:SourceAccountUpdate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        account=con.execute('SELECT * FROM source_accounts WHERE id=?',(account_id,)).fetchone()
        if not account:raise HTTPException(404,'Source account not found.')
        if u['role']=='account_owner' and account['owner_user_id']!=u['id']:
            raise HTTPException(403,'You can edit only your own source accounts.')
        if u['role']=='account_owner' and 'owner_user_id' in data.model_fields_set and data.owner_user_id!=u['id']:
            raise HTTPException(403,'Only the administrator can transfer an account to another owner.')
        name=data.label.strip() if data.label is not None else account['label']
        platform=data.platform.strip() if data.platform is not None else account['platform']
        owner=data.owner_user_id if 'owner_user_id' in data.model_fields_set else account['owner_user_id']
        if owner is not None and not con.execute("SELECT 1 FROM users WHERE id=? AND role='account_owner'",(owner,)).fetchone():
            raise HTTPException(400,'Select a valid account owner.')
        if not 2<=len(name)<=100:raise HTTPException(400,'Account label must be 2–100 characters.')
        with con:
            con.execute('UPDATE source_accounts SET label=?,platform=?,owner_user_id=?,active=? WHERE id=?',
                        (name,platform,owner,int(data.active) if data.active is not None else account['active'],account_id))
        return {'ok':True}
    finally:con.close()

def latest_work_file(con: sqlite3.Connection, task_id: int):
    return con.execute("""SELECT * FROM task_files WHERE task_id=?
       AND category IN ('final','revision') AND deleted_at IS NULL
       ORDER BY id DESC LIMIT 1""",(task_id,)).fetchone()


def latest_file_review(con: sqlite3.Connection, task_id: int, file_id: int):
    # Prefer the provider result if present, so manual scores cannot erase an automated flag.
    provider=con.execute("""SELECT * FROM quality_reviews WHERE task_id=? AND file_id=?
        AND ai_percentage IS NOT NULL AND note LIKE 'Grammarly AI Detection API scan #%'
        ORDER BY id DESC LIMIT 1""",(task_id,file_id)).fetchone()
    if provider:return provider
    return con.execute("""SELECT * FROM quality_reviews WHERE task_id=? AND file_id=?
         AND ai_percentage IS NOT NULL ORDER BY id DESC LIMIT 1""",(task_id,file_id)).fetchone()


def provider_json(req: urllib.request.Request):
    try:
        with urllib.request.urlopen(req, timeout=14) as resp:
            return json.loads(resp.read(512_000).decode('utf-8'))
    except (urllib.error.URLError, ValueError, TimeoutError) as err:
        # Provider credentials and response bodies must not leak to clients or logs.
        raise HTTPException(502, f'External AI service unavailable ({type(err).__name__}). Retry later.')


def grammarly_headers():
    return {'Authorization':'Bearer '+GRAMMARLY_TOKEN,'Accept':'application/json','User-Agent':'A-Writers-Master-Hub/1.0'}


def save_grammarly_result(con, job, payload):
    state = str(payload.get('status','PENDING')).upper()
    if state == 'FAILED':
        with con:
            con.execute("UPDATE ai_scan_jobs SET status='FAILED',error_message='Provider could not analyze this file',finished_at=? WHERE id=?",(timestamp(),job['id']))
        return {'status':'FAILED','message':'Provider could not analyze this file. Use another supported document.'}
    if state!='COMPLETED':
        return {'status':'PENDING','message':'Provider is processing the document. Check the result again shortly.'}
    score=payload.get('score')
    if not score or score.get('ai_generated_percentage') is None:
        with con:
            con.execute("UPDATE ai_scan_jobs SET status='FAILED',error_message='No score (possibly insufficient text)',finished_at=? WHERE id=?",(timestamp(),job['id']))
        return {'status':'FAILED','message':'Provider returned no score. The document may be too short or unsupported.'}
    value=float(score['ai_generated_percentage'])*100
    if not 0<=value<=100:
        raise HTTPException(502,'The AI service returned an invalid score.')
    exists=con.execute("SELECT 1 FROM quality_reviews WHERE task_id=? AND file_id=? AND note LIKE ? LIMIT 1",
                       (job['task_id'],job['file_id'],f'%scan #{job["id"]}%')).fetchone()
    with con:
        if not exists:
            con.execute('''INSERT INTO quality_reviews(task_id,file_id,reviewer_id,ai_percentage,grammar_issues,note,checked_at)
                           VALUES(?,?,?,?,?,?,?)''',(job['task_id'],job['file_id'],job['requested_by'],round(value,2),None,
                              f'Grammarly AI Detection API scan #{job["id"]} (automated screening; may produce false positives).',timestamp()))
        con.execute("UPDATE ai_scan_jobs SET status='COMPLETED',finished_at=? WHERE id=?",(timestamp(),job['id']))
        if value>AI_REVIEW_LIMIT:
            task=con.execute('SELECT writer_id,order_number FROM tasks WHERE id=?',(job['task_id'],)).fetchone()
            if task and task['writer_id']:
                notify(con,[task['writer_id']],f'Order {task["order_number"]}: AI screening estimated {value:.1f}%, above the 10% review threshold. Please discuss flagged sections with your editor.',job['task_id'])
    return {'status':'COMPLETED','ai_percentage':round(value,2),'needs_review':value>AI_REVIEW_LIMIT,
            'message':'Manual review required' if value>AI_REVIEW_LIMIT else 'Screening complete; human review is still required'}


@app.get('/api/quality-configuration')
def quality_configuration(request:Request):
    con,u=session_request(request)
    try:
        return {'strict_gate':True,'provider_connected':False,'provider':None,
                'local_threshold':LOCAL_REVIEW_THRESHOLD,
                'notes':'The built-in checker flags writing patterns, not verified AI authorship.'}
    finally:con.close()


def perform_builtin_review(con, task_id: int, file_row, reviewer_id: int, *, notify_team: bool = False):
    """Local-only writing-pattern review, never a verified AI-authorship percentage."""
    path = UPLOAD_FOLDER / str(task_id) / file_row['stored_name']
    if not path.is_file():
        raise ValueError('The uploaded document is unavailable in storage.')
    result = analyze_file(path)
    previous = con.execute('''SELECT report_json FROM local_ai_reviews
        WHERE task_id=? AND file_id=? ORDER BY id DESC LIMIT 1''',
        (task_id, file_row['id'])).fetchone()
    old_flagged = False
    old_known_benchmark = False
    old_model_flag = False
    old_window_flag = False
    if previous:
        try:
            previous_report = json.loads(previous['report_json'])
            old_flagged = float(previous_report.get('flagged_sentence_percent') or 0) > 5
            old_known_benchmark = bool(previous_report.get('known_ai_test_sample'))
            old_model_flag = bool(previous_report.get('statistics', {}).get('classifier', {}).get('review_suggested'))
            old_window_flag = float(previous_report.get('window_analysis', {}).get('flagged_sentence_percent') or 0) > 5
        except (ValueError, TypeError, KeyError):
            pass
    with con:
        con.execute("""INSERT INTO local_ai_reviews
            (task_id,file_id,reviewed_by,checked_at,file_sha256,score,status,report_json)
            VALUES(?,?,?,?,?,?,?,?)""",
            (task_id,file_row['id'],reviewer_id,timestamp(),result['sha256'],
             result.get('score'),result['status'],json.dumps(result,ensure_ascii=False)))
        # The threshold below applies to the share of sentences FLAGGED FOR
        # REVIEW; it is not a measured proportion of AI-authored content.
        fraction = result.get('flagged_sentence_percent')
        if notify_team:
            is_known_benchmark = bool(result.get('known_ai_test_sample'))
            notify_benchmark = is_known_benchmark and not old_known_benchmark
            notify_style = fraction is not None and fraction > 5 and not old_flagged
            notify_model = bool(result.get('statistics', {}).get('classifier', {}).get('review_suggested')) and not old_model_flag
            notify_window = float(result.get('window_analysis', {}).get('flagged_sentence_percent') or 0) > 5 and not old_window_flag
            if notify_benchmark or notify_style or notify_model or notify_window:
                task = con.execute('SELECT order_number,source_account_id,writer_id FROM tasks WHERE id=?',(task_id,)).fetchone()
                recipients = managers(con)
                own = owner_user_for_source(con,task['source_account_id'])
                if own: recipients.append(own)
                if task['writer_id']: recipients.append(task['writer_id'])
                if notify_benchmark:
                    message=f'Order {task["order_number"]}: known AI test file matched. Review required.'
                elif notify_window:
                    share=result['window_analysis']['flagged_sentence_percent']
                    message=f'Order {task["order_number"]}: {share:.1f}% of sentences flagged by AI screening. Review highlights.'
                elif notify_style:
                    message=f'Order {task["order_number"]}: {fraction:.1f}% of sentences flagged for editorial review. See highlights.'
                else:
                    message=f'Order {task["order_number"]}: model review recommended. See report.'
                notify(con,list(set(recipients)),message,task_id)
    return result


class LocalReviewOverrideRequest(BaseModel):
    reason: str = Field(min_length=30, max_length=2000)


@app.get('/api/tasks/{task_id}/local-ai-report/{file_id}')
def get_local_report(task_id: int, file_id: int, request: Request):
    con, user = session_request(request)
    try:
        fetch_task(con,task_id,user)
        authorize(user,{'admin','editor','account_owner','writer'})
        file_row = con.execute('''SELECT * FROM task_files WHERE id=? AND task_id=?
                           AND deleted_at IS NULL''',(file_id,task_id)).fetchone()
        if not file_row or not can_read_upload(user,file_row):
            raise HTTPException(404,'File not available.')
        if user['role']=='writer':
            task = fetch_task(con,task_id,user)
            if task['writer_id']!=user['id']:
                raise HTTPException(403,'Not your assigned order.')
        row=con.execute('''SELECT report_json,checked_at FROM local_ai_reviews
                    WHERE task_id=? AND file_id=? ORDER BY id DESC LIMIT 1''',
                    (task_id,file_id)).fetchone()
        result=json.loads(row['report_json']) if row else None
        override=con.execute('''SELECT o.reason,o.created_at,u.name AS reviewer
                     FROM local_review_overrides o JOIN users u ON u.id=o.approved_by
                     WHERE o.task_id=? AND o.file_id=? ORDER BY o.id DESC LIMIT 1''',
                     (task_id,file_id)).fetchone()
        return {'file_id':file_id,'report':result,
                'checked_at':row['checked_at'] if row else None,
                'override':dict(override) if override else None}
    finally:
        con.close()




# Private scans are deliberately separate from orders, with no saved report or notifications.
import tempfile as _scan_tempfile
import threading as _scan_threading
_PRIVATE_SCAN_LOCK = _scan_threading.Lock()

@app.post('/api/private-ai-scan')
def private_ai_scan(request: Request, text: str = Form(default=''), file: UploadFile | None = File(default=None)):
    con, user = session_request(request,csrf=True)
    try:
        authorize(user,{'admin','editor','account_owner','writer'})
    finally:
        con.close()
    text=text.strip()
    if bool(text)==bool(file and file.filename):
        raise HTTPException(400,'Choose exactly one input: paste text OR upload a document.')
    if len(text)>MAX_EXTRACTED_CHARS:
        raise HTTPException(413,'Pasted text is too long. Split into smaller documents.')
    if not _PRIVATE_SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(429,'Private scanner is busy. Try again shortly.')
    try:
        if file and file.filename:
            suffix=Path(file.filename).suffix.lower()
            if suffix not in LOCAL_EXTENSIONS:
                raise HTTPException(400,'Supported files: TXT, DOCX, text-based PDF, PPTX.')
            with _scan_tempfile.TemporaryDirectory(prefix='awmh-private-') as td:
                p=Path(td)/('document'+suffix)
                data=file.file.read(MAX_REVIEW_BYTES+1)
                if not data or len(data)>MAX_REVIEW_BYTES:
                    raise HTTPException(413,'Select a nonempty document no larger than 6 MB.')
                p.write_bytes(data)
                report=analyze_file(p)
        else:
            report=analyze_document_text(text)
        report['private_scan']=True
        checked=timestamp()
        from fastapi.responses import JSONResponse
        return JSONResponse({'report':report,'checked_at':checked},headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc
    finally:
        if file: file.file.close()
        _PRIVATE_SCAN_LOCK.release()


@app.post('/api/tasks/{task_id}/local-ai-override/{file_id}')
def override_local_report(task_id: int, file_id: int, body: LocalReviewOverrideRequest,
                          request: Request):
    con, user = session_request(request,csrf=True)
    try:
        authorize(user,{'admin','editor','account_owner'})
        task=fetch_task(con,task_id,user)
        file_row=latest_work_file(con,task_id)
        if not file_row or file_row['id']!=file_id:
            raise HTTPException(409,'Only the latest submitted work file can receive a manual exception.')
        reason=body.reason.strip()
        if len(reason)<30:
            raise HTTPException(400,'Document your manual review in at least 30 characters.')
        with con:
            con.execute('''INSERT INTO local_review_overrides
                (task_id,file_id,approved_by,reason,created_at) VALUES(?,?,?,?,?)''',
                (task_id,file_id,user['id'],reason,timestamp()))
            notify(con,[task['writer_id']],
                f'Order {task["order_number"]}: a manager completed a documented manual writing-pattern review for your latest file.',task_id)
        return {'ok':True,'message':'Human-review exception recorded for this file only. No AI-authorship conclusion was made.'}
    finally:
        con.close()


@app.post('/api/tasks/{task_id}/local-ai-review/{file_id}')
def review_file_locally(task_id: int, file_id: int, request: Request):
    """Analyze only the latest authorized completed-work upload, entirely on server."""
    con, u = session_request(request, csrf=True)
    try:
        task = fetch_task(con,task_id,u)
        authorize(u,{'admin','editor','account_owner','writer'})
        if u['role']=='writer' and task['writer_id']!=u['id']:
            raise HTTPException(403,'This order is not assigned to you.')
        work = latest_work_file(con,task_id)
        if work is None or work['id'] != file_id:
            raise HTTPException(409,'Only the latest completed-work or revision file can be checked.')
        if not can_read_upload(u, work):
            raise HTTPException(403,'Access denied.')
        if Path(work['original_name']).suffix.lower() not in LOCAL_EXTENSIONS:
            raise HTTPException(400,'Use TXT, DOCX, PDF (selectable text), or PPTX for built-in review.')
        if work['size_bytes'] > MAX_REVIEW_BYTES:
            raise HTTPException(413,'The built-in checker supports files up to 6 MB.')
        try:
            result=perform_builtin_review(con,task_id,work,u['id'],notify_team=False)
        except ValueError as err:
            raise HTTPException(422,str(err))
        return result
    finally:
        con.close()


@app.get('/api/ai-detector/queue')
def ai_detector_queue(request: Request):
    """Show only authorized orders and their latest local writing-pattern results."""
    con, u = session_request(request)
    try:
        authorize(u, {'admin', 'editor', 'account_owner', 'writer'})
        clause, params = visible_tasks_sql(u)
        tasks = con.execute(f"""SELECT t.id, t.order_number, t.title, t.status, t.updated_at,
                             w.name AS writer_name
                             FROM tasks t LEFT JOIN users w ON w.id=t.writer_id
                             WHERE {clause} ORDER BY t.updated_at DESC, t.id DESC LIMIT 150""", params).fetchall()
        result = []
        for task in tasks:
            work = latest_work_file(con, task['id'])
            score = latest_file_review(con, task['id'], work['id']) if work else None
            job = (con.execute("""SELECT id, status, created_at, finished_at FROM ai_scan_jobs
                         WHERE task_id=? AND file_id=? ORDER BY id DESC LIMIT 1""",
                         (task['id'], work['id'])).fetchone() if work else None)
            percentage = score['ai_percentage'] if score else None
            provider = bool(score and score['note'].startswith('Grammarly AI Detection API scan #'))
            file_name = work['original_name'] if work else None
            supported = bool(work and Path(file_name).suffix.lower() in GRAMMARLY_EXTS
                             and work['size_bytes'] <= GRAMMARLY_MAX_BYTES)
            previous = (con.execute('''SELECT * FROM local_ai_reviews
                        WHERE task_id=? AND file_id=? ORDER BY id DESC LIMIT 1''',
                        (task['id'],work['id'])).fetchone() if work else None)
            local_result = json.loads(previous['report_json']) if previous else None
            local_supported = bool(work and Path(file_name).suffix.lower() in LOCAL_EXTENSIONS
                                   and work['size_bytes']<=MAX_REVIEW_BYTES)
            result.append({
                'local_review': local_result,
                'local_supported': local_supported,
                'task_id': task['id'], 'order_number': task['order_number'],
                'title': task['title'], 'status': task['status'],
                'writer_name': task['writer_name'],
                'file_id': work['id'] if work else None,
                'file_name': file_name,
                'file_size': work['size_bytes'] if work else None,
                'file_uploaded_at': work['created_at'] if work else None,
                'supported': supported,
                'ai_percentage': percentage,
                'source': 'provider' if provider else 'external-manual' if score else None,
                'review_required': bool(percentage is not None and percentage > AI_REVIEW_LIMIT),
                'scan_status': job['status'] if job else None,
                'scan_requested_at': job['created_at'] if job else None,
                'scan_finished_at': job['finished_at'] if job else None,
            })
        return {'items': result, 'provider_connected': False,
                'provider': None,
                'strict_gate': True, 'review_threshold': None,
                'local_threshold': LOCAL_REVIEW_THRESHOLD,
                'local_available': True,
                'note': 'Flagged-sentence percentages are the fraction needing editorial attention, never AI-generated percentages.'}
    finally:
        con.close()


@app.post('/api/tasks/{task_id}/ai-scan/{file_id}')
def start_ai_scan(task_id:int,file_id:int,request:Request):
    raise HTTPException(410, 'External scanning was removed. Use the built-in writing-pattern checker.')
    con,u=session_request(request,csrf=True)
    try:
        task=fetch_task(con,task_id,u)
        if u['role'] not in ('admin','editor','account_owner','writer'):
            raise HTTPException(403,'Only assigned writers and authorized reviewers may request a scan.')
        if u['role']=='writer' and task['writer_id']!=u['id']:
            raise HTTPException(403,'This order is not assigned to you.')
        file_row=con.execute("SELECT * FROM task_files WHERE task_id=? AND id=? AND deleted_at IS NULL",(task_id,file_id)).fetchone()
        if not file_row or file_row['category'] not in ('final','revision'):
            raise HTTPException(404,'Upload a completed-work or revision file first.')
        newest = latest_work_file(con, task_id)
        if not newest or newest['id'] != file_id:
            raise HTTPException(409,'This file is not the latest completed-work upload. Select the newest final or revision file.')
        if not GRAMMARLY_TOKEN:
            raise HTTPException(503,'Automatic scanning is not connected. Ask the administrator to configure an authorized Grammarly AI API access token.')
        if Path(file_row['original_name']).suffix.lower() not in GRAMMARLY_EXTS or file_row['size_bytes']>GRAMMARLY_MAX_BYTES:
            raise HTTPException(400,'Use a DOC, DOCX, ODT, TXT, or RTF file smaller than 4 MB for automatic screening.')
        existing=con.execute("SELECT * FROM ai_scan_jobs WHERE task_id=? AND file_id=? AND status IN ('PENDING','COMPLETED') ORDER BY id DESC LIMIT 1",(task_id,file_id)).fetchone()
        if existing:
            return {'status':existing['status'],'job_id':existing['id'],'message':'A scan already exists for this file. Check its result.'}
        contents=(UPLOAD_FOLDER/str(task_id)/file_row['stored_name']).read_bytes()
        headers={**grammarly_headers(),'Content-Type':'application/json'}
        result=provider_json(urllib.request.Request(GRAMMARLY_AI_URL,data=json.dumps({'filename':file_row['original_name']}).encode(),headers=headers,method='POST'))
        upload_url=result.get('file_upload_url','')
        host=(urlsplit(upload_url).hostname or '').lower()
        if urlsplit(upload_url).scheme!='https' or not (host.endswith('.amazonaws.com') or host=='amazonaws.com'):
            raise HTTPException(502,'AI provider returned an unexpected upload endpoint.')
        if not result.get('score_request_id'):
            raise HTTPException(502,'AI provider did not return a request identifier.')
        try:
            with urllib.request.urlopen(urllib.request.Request(upload_url,data=contents,method='PUT'),timeout=22) as resp:
                if resp.status not in (200,201,204):raise HTTPException(502,'Document transfer to AI provider failed.')
        except (urllib.error.URLError, TimeoutError) as err:
            raise HTTPException(502,f'Could not transfer document to AI provider ({type(err).__name__}).')
        with con:
            rowid=con.execute('''INSERT INTO ai_scan_jobs(task_id,file_id,requested_by,request_id,created_at)
                             VALUES(?,?,?,?,?)''',(task_id,file_id,u['id'],result['score_request_id'],timestamp())).lastrowid
        return {'status':'PENDING','job_id':rowid,'message':'File submitted for automatic screening. Select Check AI result in a few moments.'}
    finally:con.close()


@app.get('/api/tasks/{task_id}/ai-scan/{file_id}')
def get_ai_scan(task_id:int,file_id:int,request:Request):
    raise HTTPException(410, 'External scanning was removed. Use the built-in writing-pattern checker.')
    con,u=session_request(request)
    try:
        task=fetch_task(con,task_id,u)
        job=con.execute('''SELECT * FROM ai_scan_jobs WHERE task_id=? AND file_id=? ORDER BY id DESC LIMIT 1''',(task_id,file_id)).fetchone()
        if not job:return {'status':'NOT_SCANNED','message':'No scan has been requested for this file.'}
        if job['status']!='PENDING':
            return {'status':job['status'],'message':job['error_message'] or 'Previously completed','job_id':job['id'],
                    'ai_percentage':(latest_file_review(con,task_id,file_id) or {'ai_percentage':None})['ai_percentage']}
        if not GRAMMARLY_TOKEN:return {'status':'PENDING','message':'Detector connection is currently unavailable.'}
        result=provider_json(urllib.request.Request(GRAMMARLY_AI_URL+'/'+job['request_id'],headers=grammarly_headers()))
        return {**save_grammarly_result(con,job,result),'job_id':job['id']}
    finally:con.close()


@app.get('/api/tasks/{task_id}/quality')
def quality_checks(task_id:int,request:Request):
    con,u=session_request(request)
    try:
        fetch_task(con,task_id,u)
        r=con.execute("""SELECT q.*,v.name reviewer_name FROM quality_reviews q
                          JOIN users v ON v.id=q.reviewer_id WHERE task_id=? ORDER BY q.id DESC LIMIT 20""",(task_id,)).fetchall()
        return [dict(x) for x in r]
    finally:con.close()

@app.post('/api/tasks/{task_id}/quality')
def record_quality(task_id:int,data:QualityReviewCreate,request:Request):
    raise HTTPException(410, 'External manual scores are retired. Use built-in writing-pattern reviews instead.')
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','editor','account_owner'})
        task=fetch_task(con,task_id,u)
        if data.ai_percentage is None and data.grammar_issues is None:
            raise HTTPException(400,'Record at least one actual external review result.')
        if data.file_id is not None and not con.execute('SELECT 1 FROM task_files WHERE id=? AND task_id=?',(data.file_id,task_id)).fetchone():
            raise HTTPException(400,'The chosen attachment is not on this order.')
        work = latest_work_file(con,task_id)
        reviewed_file = data.file_id if data.file_id is not None else (work['id'] if work else None)
        with con:
            con.execute("""INSERT INTO quality_reviews(task_id,file_id,reviewer_id,ai_percentage,grammar_issues,note,checked_at)
                           VALUES(?,?,?,?,?,?,?)""", (task_id,reviewed_file,u['id'],data.ai_percentage,data.grammar_issues,data.note.strip(),timestamp()))
            flags=[]
            if data.ai_percentage is not None and data.ai_percentage>AI_REVIEW_LIMIT:flags.append(f'External AI check reported {data.ai_percentage:g}% (over the 10% review threshold)')
            if data.grammar_issues is not None and data.grammar_issues>=1:flags.append(f'Grammarly review reported {data.grammar_issues} issue(s)')
            if flags and task['writer_id']:
                notify(con,[task['writer_id']],f'Order {task["order_number"]}: quality review needs attention: '+ '; '.join(flags),task_id)
        return {'ok':True,'flags':flags,'source':'Manually recorded external results; not verified by this website.'}
    finally:con.close()

@app.get('/api/settings')
def settings(request: Request):
    con, u = session_request(request)
    try:
        authorize(u, {'admin','editor','bidder','account_owner'})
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
        rows = con.execute(f'''SELECT t.*, c.name AS created_by_name, w.name AS writer_name, b.name AS bidder_name, sa.label AS source_account_name, sa.platform AS source_platform
                  FROM tasks t JOIN users c ON c.id=t.created_by LEFT JOIN users w ON w.id=t.writer_id LEFT JOIN users b ON b.id=t.bidder_id
                          LEFT JOIN source_accounts sa ON sa.id=t.source_account_id
                  WHERE {clause} ORDER BY t.updated_at DESC, t.id DESC''', params).fetchall()
        return [task_dict(x, u["role"],con) for x in rows]
    finally: con.close()

def check_order_number(value: str, *, required: bool = True) -> str:
    val = value.strip()
    if not val and not required:
        return 'AWM-' + uuid.uuid4().hex[:10].upper()
    if not 3 <= len(val) <= 65 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]*', val):
        raise HTTPException(400, 'Order number must be 3–65 letters, numbers, dots, underscores, dashes, or slashes.')
    return val


def check_received_date(value: str, *, allow_blank: bool = False) -> str:
    if not value.strip() and allow_blank: return date.today().isoformat()
    try:
        got = date.fromisoformat(value.strip())
        if got > date.today(): raise ValueError()
        return got.isoformat()
    except ValueError:
        raise HTTPException(400, 'Order received date must be today or an earlier valid date.')


EAT = timezone(timedelta(hours=3))

def parse_deadline(value: str) -> str:
    try:
        value = value.strip()
        if len(value) == 10:  # Backward compatibility for date-only orders.
            dt = datetime.combine(date.fromisoformat(value), datetime.min.time().replace(hour=23,minute=59),tzinfo=EAT)
        else:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=EAT)
        if dt <= datetime.now(timezone.utc):raise ValueError()
        return dt.astimezone(timezone.utc).isoformat(timespec='minutes')
    except ValueError:
        raise HTTPException(400,'Enter a future date and time; local times are interpreted as East Africa Time (UTC+3).')

def check_preparation(title: str, service: str, instructions: str, deadline: str) -> tuple[str, str, str, str]:
    title=title.strip()
    instructions=instructions.strip()
    if not 5<=len(title)<=130:raise HTTPException(400,'Task title must contain 5–130 characters.')
    if service not in SERVICES and service != 'Writing':raise HTTPException(400,'Choose a valid service.')
    if not 10<=len(instructions)<=8000:raise HTTPException(400,'Instructions must be 10–8,000 characters.')
    return title,service,instructions,parse_deadline(deadline)

@app.post('/api/tasks', status_code=201)
def create_task(data: TaskCreate, request: Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'bidder','admin','account_owner'})
        is_bidder=u['role']=='bidder'
        if data.writer_id is not None: raise HTTPException(400,'Editors assign writers after preparing the order.')
        if data.priority not in ('Normal','Urgent'): raise HTTPException(400,'Invalid priority.')
        if data.unit_type not in ('Pages','Slides'): raise HTTPException(400,'Choose Pages or Slides.')
        num=check_order_number(data.order_number)
        received=check_received_date(data.received_date)
        usd=validate_money(data.order_usd,positive=True,label='Order USD')
        if data.source_account_id is None:raise HTTPException(400,'Select the account that received this order.')
        account=con.execute('SELECT id,owner_user_id FROM source_accounts WHERE id=? AND active=1',(data.source_account_id,)).fetchone()
        if not account:raise HTTPException(400,'Choose an active source account.')
        if (u['role']=='account_owner' and account['owner_user_id']!=u['id']) or (is_bidder and u['owner_user_id'] is not None and account['owner_user_id']!=u['owner_user_id']):
            raise HTTPException(403,'You can record orders only for your account owner’s source accounts.')
        linked_request=None
        if data.client_request_id is not None:
            linked_request=con.execute('SELECT * FROM client_requests WHERE id=?',(data.client_request_id,)).fetchone()
            if not linked_request or linked_request['status']!='Requested' or linked_request['owner_id']!=account['owner_user_id'] or (is_bidder and linked_request['bidder_id']!=u['id']):
                raise HTTPException(403,'Choose a pending request linked to this source account and your role.')
        rate=current_rate(con)
        now=timestamp()
        try:
            with con:
                cur=con.execute("""INSERT INTO tasks(title,service,instructions,deadline,priority,created_by,writer_id,status,created_at,updated_at,
                    unit_type,quantity,cpp_kes,order_usd,usd_kes_rate,bidder_id,commission_pct,order_number,received_date,prepared_at,source_account_id,client_request_id)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (f'Order {num} — {data.quantity} {data.unit_type.lower()}',PENDING_SERVICE,
                     'Awaiting editor instructions and files.','',data.priority,u['id'],None,'New',now,now,
                     data.unit_type,data.quantity,0,usd,rate,u['id'] if is_bidder else None,10 if is_bidder else 0,num,received,None,data.source_account_id,data.client_request_id))
                if linked_request:
                    # Use the client's actual instructions as the starting draft, but do not
                    # mark the task prepared: an owner/editor must review and approve them.
                    con.execute('''UPDATE tasks SET title=?,instructions=?,deadline=?,paper_type=?,subject=?,word_count=?,citation_format=?,source_count=?,work_service=?
                       WHERE id=?''',
                       (linked_request['title'],linked_request['instructions'],linked_request['deadline'],linked_request['paper_type'],linked_request['subject'],
                        linked_request['word_count'],linked_request['citation_format'],linked_request['source_count'],linked_request['work_service'],cur.lastrowid))
                    con.execute("UPDATE client_requests SET linked_task_id=?,status='Recorded' WHERE id=?",(cur.lastrowid,linked_request['id']))
                    notify(con,[linked_request['client_id']],f'Your request #{linked_request["id"]} was linked to order {num}.',cur.lastrowid)
                tid=cur.lastrowid
                notify(con,[*managers(con),account['owner_user_id']],f'New order {num} recorded on a source account, ready for preparation.',tid)
        except sqlite3.IntegrityError:
            raise HTTPException(409,'Order number already exists. Enter a different order number.')
        return {'id':tid,'order_number':num,'status':'New'}
    finally:con.close()

@app.post('/api/tasks/{task_id}/prepare')
def prepare_order(task_id: int, data: PrepareOrder, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin','editor','account_owner'})
        t = fetch_task(con,task_id,u)
        if t['status'] != 'New' or t['writer_id'] is not None:
            raise HTTPException(409, 'Prepare instructions before a writer is assigned.')
        title,service,instructions,deadline = check_preparation(data.title,data.service,data.instructions,data.deadline)
        paper_type = data.paper_type.strip() or 'Other'
        subject = data.subject.strip() or 'General'
        citation = data.citation_format.strip() or 'Not specified'
        work_service = data.work_service.strip() or 'Writing'
        if any(len(x)>120 for x in (paper_type,subject,citation,work_service)):
            raise HTTPException(400,'Keep paper type, subject, citation format, and service under 120 characters.')
        with con:
            con.execute('''UPDATE tasks SET title=?,service=?,instructions=?,deadline=?,prepared_at=?,updated_at=?,
                paper_type=?,subject=?,word_count=?,citation_format=?,source_count=?,work_service=?,deadline_alert_sent_at=NULL WHERE id=?''',
                        (title,service,instructions,deadline,timestamp(),timestamp(),
                         paper_type,subject,data.word_count,citation,data.source_count,work_service,task_id))
            con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',
                        (task_id,u['id'],'Editor prepared the order instructions and deadline.',timestamp()))
        return {'ok':True,'order_number':t['order_number'],'prepared':True}
    finally: con.close()


@app.post('/api/tasks/{task_id}/cancel')
def cancel_order(task_id: int, data: CancelOrder, request: Request):
    con,u = session_request(request,csrf=True)
    try:
        con.execute('BEGIN IMMEDIATE')
        t=fetch_task(con,task_id,u)
        if u['role'] not in ('admin','editor','bidder','account_owner'):
            raise HTTPException(403,'You cannot cancel this order.')
        if u['role']=='bidder' and not (t['created_by']==u['id'] and t['bidder_id']==u['id'] and t['status']=='New' and t['writer_id'] is None):
            raise HTTPException(403, 'Bidders may cancel only their own orders before assignment. Ask an editor about assigned orders.')
        if t['status']=='Cancelled': raise HTTPException(409, 'This order is already cancelled.')
        if (t['writer_paid_at'] or t['bidder_paid_at']) and u['role'] != 'admin':
            raise HTTPException(409,'A payout is already recorded; only an administrator may cancel this order. Past payments remain in the audit history.')
        cancel_type=data.cancel_type
        if cancel_type not in {'quality_ai','client_reassigned','entry_error'}:
            raise HTTPException(400,'Choose a cancellation reason category.')
        if u['role']=='bidder' and cancel_type!='entry_error':
            raise HTTPException(403,'Only an account owner, editor or administrator can classify a client cancellation.')
        if u['role']!='bidder' and cancel_type=='entry_error' and (t['writer_id'] or t['status']!='New'):
            raise HTTPException(409,'Entry-error cancellations are for unassigned records only.')
        reason=data.reason.strip()
        if not 8<=len(reason)<=1500: raise HTTPException(400,'Provide a cancellation reason of 8–1,500 characters.')
        with con:
            con.execute("UPDATE tasks SET status='Cancelled',cancelled_at=?,cancelled_by=?,cancel_reason=?,cancel_type=?,updated_at=? WHERE id=?",
                        (timestamp(),u['id'],reason,cancel_type,timestamp(),task_id))
            con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',
                        (task_id,u['id'],'ORDER CANCELLED ('+cancel_type+'): '+reason,timestamp()))
            con.execute('INSERT INTO order_events(task_id,event_type,actor_id,created_at) VALUES(?,?,?,?)',(task_id,'Cancelled:'+cancel_type,u['id'],timestamp()))
            con.execute("UPDATE order_issues SET resolved_at=?,resolved_by=?,outcome='cancelled',resolution='Order cancelled' WHERE task_id=? AND resolved_at IS NULL",(timestamp(),u['id'],task_id))
            con.execute("UPDATE staff_income SET voided_at=?,void_reason=? WHERE order_id=? AND paid_at IS NULL AND voided_at IS NULL",
                        (timestamp(),'Cancelled order: '+reason[:250],task_id))
            if t['client_request_id']:
                con.execute("UPDATE client_requests SET status='Cancelled' WHERE id=?",(t['client_request_id'],))
            notify(con,[x for x in [t['writer_id'],t['bidder_id'],t['created_by'],owner_user_for_source(con,t['source_account_id']),*managers(con)] if x!=u['id']],
                   f'Order {t["order_number"]} cancelled by {u["name"]}.',task_id)
        return {'ok':True,'status':'Cancelled','note':'Outstanding earnings are void. Any payments already made remain visible as historical records.'}
    finally: con.close()

@app.post('/api/tasks/{task_id}/assign')
def assign_task(task_id: int, data: Assign, request: Request, background_tasks: BackgroundTasks):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'editor', 'admin', 'account_owner'})
        task = fetch_task(con, task_id, u)
        if con.execute('SELECT 1 FROM order_issues WHERE task_id=? AND resolved_at IS NULL',(task_id,)).fetchone():
            raise HTTPException(409,'Resolve open order issues before reassigning.')
        if task['status'] not in ('New', 'Assigned'):
            raise HTTPException(409, 'Only new or assigned orders can be repriced or reassigned.')
        if not task['prepared_at'] or not task['deadline'] or task['service']==PENDING_SERVICE:
            raise HTTPException(409, 'An editor must save instructions and a deadline before assigning a writer.')
        writer = con.execute("SELECT * FROM users WHERE id=? AND role='writer'", (data.writer_id,)).fetchone()
        if not writer: raise HTTPException(400, 'Select a registered writer.')
        if u['role']=='account_owner' and writer['owner_user_id'] != u['id']:
            raise HTTPException(403,'Select one of your own writers.')
        if data.unit_type not in ('Pages','Slides'): raise HTTPException(400, 'Select Pages or Slides.')
        cpp = validate_money(data.cpp_kes, positive=True, label='CPP')
        usd = float(task['order_usd'])  # Only bidder records original USD value.
        rate = task['usd_kes_rate']  # Admin-managed rate captured when order was recorded.
        bidder_id = data.bidder_id
        if task['commission_pct']==0 and task['bidder_id'] is None and bidder_id is not None:
            raise HTTPException(403,'Direct order: no bidder commission or attribution.')
        if task['created_by'] == task['bidder_id'] and task['bidder_id'] and bidder_id != task['bidder_id']:
            raise HTTPException(403, 'The order was recorded by this bidder; do not change its bidder attribution.')
        if bidder_id and not con.execute("SELECT id FROM users WHERE id=? AND role='bidder'", (bidder_id,)).fetchone():
            raise HTTPException(400, 'Select a registered bidder.')
        if u['role']=='account_owner' and bidder_id:
            b=con.execute('SELECT owner_user_id FROM users WHERE id=?',(bidder_id,)).fetchone()
            if not b or b['owner_user_id']!=u['id']:
                raise HTTPException(403,'Select one of your own bidders.')
        with con:
            con.execute('''UPDATE tasks SET writer_id=?,status='Assigned',updated_at=?,unit_type=?,quantity=?,cpp_kes=?,order_usd=?,usd_kes_rate=?,bidder_id=?,deadline_alert_sent_at=NULL WHERE id=?''',
                        (data.writer_id, timestamp(), data.unit_type, data.quantity, cpp, usd, rate, bidder_id, task_id))
            notify(con, [data.writer_id], f'{u["name"]} assigned you order {task["order_number"]}: {task["title"]} ({data.quantity} {data.unit_type.lower()}; KSh {cpp:.2f}/{data.unit_type.lower()[:-1]}).', task_id)
            queue_event_email(background_tasks, con, [data.writer_id], 'order_assigned',
                              'New assignment: '+task['order_number'],
                              'Order '+task['order_number']+' has been assigned to you. Sign in for the deadline, instructions and files.')
            if task['writer_id'] and task['writer_id'] != data.writer_id:
                notify(con, [task['writer_id']], f'Assignment #{task_id} was transferred to another writer.', task_id)
            owner_id=owner_user_for_source(con,task['source_account_id'])
            if owner_id and owner_id not in (u['id'], data.writer_id):
                notify(con,[owner_id],f'Order {task["order_number"]} assigned to {writer["name"]}.',task_id)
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
        authorize(u, {'admin','account_owner'})
        con.execute('BEGIN IMMEDIATE')
        task = fetch_task(con, task_id, u)
        if data.recipient not in ('writer', 'bidder'):
            raise HTTPException(400, 'Recipient must be writer or bidder.')
        if task['status'] == 'Cancelled':
            raise HTTPException(409, 'Cancelled orders are not payable.')
        if data.paid and task['status']=='Needs Clarification':
            raise HTTPException(409,'Resolve client clarification before recording a payout.')
        if not task['client_paid_at']:
            raise HTTPException(409, 'Confirm the client has paid by marking the order Finished before recording a payout.')
        if data.recipient=='writer' and (not task['writer_id'] or task['cpp_kes'] <= 0):
            raise HTTPException(409, 'This order does not have a writer payout.')
        if data.recipient=='bidder' and (not task['bidder_id'] or task['order_usd'] <= 0):
            raise HTTPException(409, 'This order does not have a bidder payout.')
        field = 'writer_paid_at' if data.recipient == 'writer' else 'bidder_paid_at'
        amount_field = 'writer_paid_amount_kes' if data.recipient=='writer' else 'bidder_paid_amount_kes'
        totals=task_dict(task,'admin',con)
        net_amount=totals['writer_net_kes'] if data.recipient=='writer' else totals['bidder_net_kes']
        if data.paid and net_amount<=0:
            raise HTTPException(409,'No outstanding payable amount remains after fines.')
        who = task['writer_id'] if data.recipient=='writer' else task['bidder_id']
        if u['role']=='account_owner':
            staff=con.execute('SELECT owner_user_id FROM users WHERE id=?',(who,)).fetchone()
            if not staff or staff['owner_user_id'] != u['id']:
                raise HTTPException(403,'Only your team members can be marked paid. Ask the administrator to handle this payout.')
        if data.paid and task[field]:
            raise HTTPException(409,'Already marked paid. Undo the existing record before making a correction.')
        if data.paid and payout_cycle.enabled():
            due=payout_cycle.eligible_cycle(task)
            if not due or due>datetime.now(timezone.utc):
                raise HTTPException(409,'Payment is not yet due: the order must be Finished, complete its full hold, and reach its scheduled Friday.')
        with con:
            method_field=data.recipient+'_paid_method'
            con.execute(f'UPDATE tasks SET {field}=?, {amount_field}=?, {method_field}=?, updated_at=? WHERE id=?',
                        (timestamp() if data.paid else None, net_amount if data.paid else None, 'manual' if data.paid else 'manual_hold', timestamp(), task_id))
            con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',
                        (task_id,u['id'],f'PAYMENT RECORD: {data.recipient} marked {"PAID" if data.paid else "UNPAID"} at net KSh {net_amount:.2f} by {u["name"]}.',timestamp()))
            notify(con, [who], f'Order {task["order_number"]}: {data.recipient} payment marked {"paid" if data.paid else "unpaid"} by {u["name"]}.', task_id)
            if u['role']=='account_owner':
                admins=[r['id'] for r in con.execute("SELECT id FROM users WHERE role='admin'")]
                notify(con,admins,f'Account owner {u["name"]} recorded a {data.recipient} payment change on order {task["order_number"]}.',task_id)
        return {'ok':True, 'recipient':data.recipient, 'paid':data.paid}
    finally: con.close()

# Writer-reported issues, scoped to the assigned order. Owner records client approval.
class OrderIssueCreate(BaseModel):
    kind: str
    reason: str = Field(min_length=5,max_length=1500)
    extra_units: int | None = Field(default=None,ge=1,le=10000)

class OrderIssueResolve(BaseModel):
    decision: str
    note: str = Field(min_length=5,max_length=2000)
    extra_units: int | None = Field(default=None,ge=1,le=10000)
    extra_usd: float = 0
    client_agreed: bool = False
    deadline: str = ''

ISSUE_ACTIVE = ('Assigned','In Progress','Revision Requested')

def _deadline_dt(value):
    if not value: return None
    try:
        if len(value)==10: return datetime.combine(date.fromisoformat(value),datetime.min.time().replace(hour=23,minute=59),tzinfo=EAT).astimezone(timezone.utc)
        dt=datetime.fromisoformat(value)
        return (dt if dt.tzinfo else dt.replace(tzinfo=EAT)).astimezone(timezone.utc)
    except (ValueError,TypeError): return None

def _was_late(when,deadline):
    a,b=_deadline_dt(when),_deadline_dt(deadline)
    return bool(a and b and a>b)

def _issue_recipients(con,t):
    owner=owner_user_for_source(con,t['source_account_id'])
    return [owner,t['bidder_id']] if owner else [*managers(con),t['bidder_id']]

def _issue_message(con,t,u,text):
    con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',(t['id'],u['id'],text,timestamp()))

@app.post('/api/tasks/{task_id}/issues',status_code=201)
def report_order_issue(task_id:int,data:OrderIssueCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'writer'})
        con.execute('BEGIN IMMEDIATE')
        t=fetch_task(con,task_id,u)
        if t['writer_id']!=u['id'] or t['status'] not in ISSUE_ACTIVE+('Needs Clarification',):
            raise HTTPException(409,'This order is not active.')
        if data.kind not in ('underbid','clarification') or len(data.reason.strip())<5:
            raise HTTPException(400,'Select an issue and describe it.')
        if data.kind=='underbid' and (not data.extra_units or t['client_paid_at'] or t['writer_paid_at'] or t['bidder_paid_at']):
            raise HTTPException(409,'Enter extra units on an unpaid order.')
        if con.execute('SELECT 1 FROM order_issues WHERE task_id=? AND kind=? AND resolved_at IS NULL',(task_id,data.kind)).fetchone():
            raise HTTPException(409,'This issue is already open.')
        if data.kind=='clarification' and t['status']=='Needs Clarification':
            raise HTTPException(409,'Clarification is already pending.')
        now=datetime.now(timezone.utc); stamp=now.isoformat(timespec='seconds')
        remaining=None
        if data.kind=='clarification':
            dt=_deadline_dt(t['deadline']);remaining=max(0,int((dt-now).total_seconds())) if dt else 0
            # Freeze past submission deadlines before extending the task deadline.
            con.execute("UPDATE order_events SET deadline_at_event=? WHERE task_id=? AND event_type='In Review' AND deadline_at_event IS NULL",(t['deadline'],task_id))
        cur=con.execute('''INSERT INTO order_issues(task_id,kind,requested_by,reason,requested_units,created_at,prior_status,prior_deadline,remaining_seconds,old_quantity,old_usd)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(task_id,data.kind,u['id'],data.reason.strip(),data.extra_units if data.kind=='underbid' else None,stamp,t['status'],t['deadline'],remaining,t['quantity'],t['order_usd']))
        if data.kind=='clarification':
            con.execute("UPDATE tasks SET status='Needs Clarification',updated_at=? WHERE id=?",(stamp,task_id))
            msg=f'Order {t["order_number"]}: needs client clarification. Deadline paused.'
            # Client-facing notification contains no private pay or internal underbid information.
            if t['client_request_id']:
                req=con.execute('SELECT client_id FROM client_requests WHERE id=?',(t['client_request_id'],)).fetchone()
                if req:notify_request(con,[req['client_id']],f'Order {t["order_number"]}: please clarify the instructions in your bidder chat.',t['client_request_id'])
        else:
            con.execute('UPDATE tasks SET updated_at=? WHERE id=?',(stamp,task_id))
            msg=f'Order {t["order_number"]}: writer reported an underbid (+{data.extra_units} {t["unit_type"].lower()} requested).'
        _issue_message(con,t,u,msg+' '+data.reason.strip())
        notify(con,_issue_recipients(con,t),msg,task_id)
        con.commit();return {'id':cur.lastrowid,'message':msg}
    finally:con.close()

@app.post('/api/tasks/{task_id}/issues/{issue_id}/resolve')
def resolve_order_issue(task_id:int,issue_id:int,data:OrderIssueResolve,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        con.execute('BEGIN IMMEDIATE');t=fetch_task(con,task_id,u)
        if issue_id==0:
            # Direct owner approval, without requiring the writer to create an issue first.
            if data.decision!='approve' or not data.client_agreed or not t['writer_id']:
                raise HTTPException(400,'Confirm client approval on an assigned order.')
            if con.execute("SELECT 1 FROM order_issues WHERE task_id=? AND kind='underbid' AND resolved_at IS NULL",(task_id,)).fetchone():
                raise HTTPException(409,'Resolve the existing underbid request instead.')
            issue_id=con.execute('''INSERT INTO order_issues(task_id,kind,requested_by,reason,requested_units,created_at,prior_status,prior_deadline,old_quantity,old_usd) VALUES(?,?,?,?,?,?,?,?,?,?)''',(task_id,'underbid',u['id'],'Owner recorded client-approved additional work',data.extra_units,timestamp(),t['status'],t['deadline'],t['quantity'],t['order_usd'])).lastrowid
        issue=con.execute('SELECT * FROM order_issues WHERE id=? AND task_id=? AND resolved_at IS NULL',(issue_id,task_id)).fetchone()
        if not issue:raise HTTPException(404,'Open issue not found.')
        note=data.note.strip()
        if len(note)<5:raise HTTPException(400,'Enter a resolution note.')
        if t['status']=='Cancelled':raise HTTPException(409,'Order cancelled.')
        stamp=timestamp();new_deadline=None;units=None;extra=None
        if issue['kind']=='underbid':
            if data.decision not in ('approve','reject'):raise HTTPException(400,'Choose approve or decline.')
            if data.decision=='approve':
                if not data.client_agreed:raise HTTPException(400,'Confirm client approval first.')
                if t['status'] not in ISSUE_ACTIVE+('Needs Clarification','In Review') or t['client_paid_at'] or t['writer_paid_at'] or t['bidder_paid_at']:
                    raise HTTPException(409,'Cannot change quantity after payment or completion.')
                units=data.extra_units
                if not units or t['quantity']+units>10000:raise HTTPException(400,'Enter valid additional units.')
                extra=validate_money(data.extra_usd,label='Additional client amount')
                new_usd=validate_money(money(t['order_usd'])+money(extra),label='Order total')
                con.execute('UPDATE order_issues SET old_quantity=?,old_usd=? WHERE id=?',(t['quantity'],t['order_usd'],issue_id))
                # If scope expands during review, send it back without a quality-revision KPI event.
                new_status='In Progress' if t['status']=='In Review' else t['status']
                con.execute('UPDATE tasks SET quantity=?,order_usd=?,status=?,updated_at=? WHERE id=?',(t['quantity']+units,new_usd,new_status,stamp,task_id))
                msg=f'Order {t["order_number"]}: +{units} {t["unit_type"].lower()} approved. New total: {t["quantity"]+units}.'
            else:msg=f'Order {t["order_number"]}: underbid request declined.'
        else:
            if data.decision!='resume' or t['status']!='Needs Clarification':raise HTTPException(409,'This order is not awaiting clarification.')
            if issue['prior_status'] not in ISSUE_ACTIVE:raise HTTPException(409,'Invalid previous order status.')
            if data.deadline.strip():new_deadline=parse_deadline(data.deadline)
            elif (issue['remaining_seconds'] or 0)>0:
                new_deadline=(datetime.now(timezone.utc)+timedelta(seconds=issue['remaining_seconds'])).isoformat(timespec='seconds')
            else:raise HTTPException(400,'Set a new future deadline for this order.')
            con.execute('UPDATE tasks SET status=?,deadline=?,instructions=?,deadline_alert_sent_at=NULL,updated_at=? WHERE id=?',(issue['prior_status'],new_deadline,t['instructions']+'\n\nClient clarification: '+note,stamp,task_id))
            msg=f'Order {t["order_number"]}: clarification received. Deadline resumed.'
        con.execute('UPDATE order_issues SET resolved_at=?,resolved_by=?,resolution=?,outcome=?,approved_units=?,extra_usd=?,new_deadline=? WHERE id=?',(stamp,u['id'],note,data.decision,units,extra,new_deadline,issue_id))
        _issue_message(con,t,u,msg+' '+note)
        notify(con,[t['writer_id'],t['bidder_id'],owner_user_for_source(con,t['source_account_id'])],msg,task_id)
        con.commit();return {'message':msg,'deadline':new_deadline}
    finally:con.close()

@app.post('/api/tasks/{task_id}/status')
def change_status(task_id: int, data: StatusChange, request: Request, background_tasks: BackgroundTasks):
    con, u = session_request(request, csrf=True)
    try:
        con.execute('BEGIN IMMEDIATE')
        task = fetch_task(con, task_id, u)
        status = data.status
        note = data.note.strip()
        if task['status']=='Needs Clarification':
            raise HTTPException(409,'Waiting for client clarification. Resume the order first.')
        transitions = {
            'Assigned': {'writer': {'In Progress'}},
            'In Progress': {'writer': {'In Review'}},
            'Revision Requested': {'writer': {'In Review'}},
            'In Review': {r: {'Revision Requested', 'Approved'} for r in ('editor','admin','account_owner')},
            'Approved': {r: {'Delivered'} for r in ('editor','admin','account_owner')},
            'Delivered': {r: {'Sent to Client'} for r in ('editor','admin','account_owner')},
            'Sent to Client': {r: {'Finished'} for r in ('editor','admin','account_owner')}
        }
        allowed = transitions.get(task['status'], {}).get(u['role'], set())
        if status == 'Revision Requested' and task['writer_id'] and task['status'] not in ('New','Cancelled'):
            if u['role'] in ('admin','editor','account_owner') or (u['role'] in ('client','bidder') and task['created_by']==u['id']):
                allowed = allowed | {'Revision Requested'}
        if status in ('Approved','Delivered','Sent to Client','Finished') and con.execute("SELECT 1 FROM order_issues WHERE task_id=? AND kind='underbid' AND resolved_at IS NULL",(task_id,)).fetchone():
            raise HTTPException(409,'Resolve the underbid request before approving this order.')
        if status not in allowed:
            raise HTTPException(409, 'This status change is not permitted for your role or this stage.')
        if u['role'] == 'writer' and task['writer_id'] != u['id']:
            raise HTTPException(403, 'This task is not assigned to you.')
        if status in ('In Review', 'Revision Requested') and len(note) < 8:
            raise HTTPException(400, 'Include an update or revision note of at least 8 characters.')
        if status in ('In Review','Approved'):
            latest_file = latest_work_file(con, task_id)
            if not latest_file:
                raise HTTPException(409, 'Upload a final or revision file first. The built-in review is required.')
            override = con.execute('''SELECT id FROM local_review_overrides WHERE task_id=? AND file_id=?
                ORDER BY id DESC LIMIT 1''',(task_id, latest_file['id'])).fetchone()
            current = con.execute('''SELECT status,score,report_json FROM local_ai_reviews
                WHERE task_id=? AND file_id=? ORDER BY id DESC LIMIT 1''',
                (task_id, latest_file['id'])).fetchone()
            if not override:
                if not current:
                    raise HTTPException(409,'Built-in check is required for the latest file. Upload a supported TXT, DOCX, text-based PDF, or PPTX (up to 6 MB), or request documented manager review.')
                if current['report_json'] and json.loads(current['report_json']).get('known_ai_test_sample'):
                    raise HTTPException(409, 'Submission on hold: this exact upload matches a known AI-generated TEST document by file hash. The origin is documented for this test sample, not inferred from writing style. Upload your actual work or request documented human review.')
                if current['status']=='REVIEW_SUGGESTED':
                    raise HTTPException(409, 'Submission on hold: built-in writing-pattern review identified passages to discuss or revise. Open AI Detector to view highlights. A manager can approve an exception after human review.')
                if current['status'] != 'NO_STRONG_FLAGS':
                    raise HTTPException(409, 'The latest file could not be conclusively checked (too short or unreadable). Upload a readable document, or ask a manager for documented manual review.')
        if len(note) > 3000: raise HTTPException(400, 'Note is too long.')
        with con:
            now=timestamp()
            delivered=now if status=='Delivered' else task['delivered_at']
            sent_to_client=now if status=='Sent to Client' else task['sent_to_client_at']
            # A revision after client payment may be delivered again, but the original 14-day
            # revenue hold must not be reset and the client's payment record is never erased.
            client_paid=now if status=='Finished' and not task['client_paid_at'] else task['client_paid_at']
            hold_release=(datetime.now(timezone.utc)+timedelta(days=14)).isoformat(timespec='seconds') if status=='Finished' and not task['client_paid_at'] else task['hold_release_at']
            con.execute('UPDATE tasks SET status=?,work_note=?,delivered_at=?,sent_to_client_at=?,client_paid_at=?,hold_release_at=?,last_finished_at=?,updated_at=? WHERE id=?',
                        (status, note if status == 'In Review' else task['work_note'], delivered, sent_to_client, client_paid, hold_release, now if status=='Finished' else task['last_finished_at'], now, task_id))
            con.execute('INSERT INTO order_events(task_id,event_type,actor_id,created_at,deadline_at_event) VALUES(?,?,?,?,?)',(task_id,status,u['id'],now,task['deadline']))
            if status=='Finished' and task['client_request_id']:
                con.execute("UPDATE client_requests SET status='Completed' WHERE id=?",(task['client_request_id'],))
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
            notify(con, [*receivers, owner_user_for_source(con,task['source_account_id'])], f'Order {task["order_number"]} changed to {status} by {u["name"]}.', task_id)
            if status=='Revision Requested':
                queue_event_email(background_tasks,con,[task['writer_id']],'revision_requested',
                    'Revision requested: '+task['order_number'],
                    'A revision has been requested for order '+task['order_number']+'. Open your workspace for the feedback and deadline. The original payment record remains unchanged.')
        return {'ok': True, 'status': status}
    finally: con.close()

def file_row_to_public(row: sqlite3.Row) -> dict[str, Any]:
    return {'id': row['id'], 'task_id': row['task_id'], 'name': row['original_name'],
            'category': row['category'], 'size_bytes': row['size_bytes'],
            'uploaded_by': row['uploader_name'], 'uploader_id': row['uploader_id'], 'created_at': row['created_at']}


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
                              WHERE f.task_id=? AND f.deleted_at IS NULL ORDER BY f.id''', (task_id,)).fetchall()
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
        if role in ('admin', 'editor', 'account_owner'):
            permitted = {'instructions', 'reference', 'feedback'}
        elif role == 'writer' and t['writer_id'] == u['id']:
            permitted = {'draft', 'final', 'revision'}
        elif role in ('client', 'bidder') and t['created_by'] == u['id']:
            permitted = {'instructions', 'reference'}
        else:
            permitted = set()
        if category not in permitted:
            raise HTTPException(403, 'You cannot upload that type of file to this task.')
        if t['status']=='Cancelled':
            raise HTTPException(409, 'Cancelled orders do not accept new attachments.')
        if t['status'] in ('Approved','Delivered','Finished') and role=='writer':
            raise HTTPException(409, 'Completed orders are read-only for writers until a revision is requested.')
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
            response = file_row_to_public(row)
            if role=='writer' and category in ('draft','final','revision') and ext in LOCAL_EXTENSIONS and size<=MAX_REVIEW_BYTES:
                # Built-in scanner failure must never erase an otherwise valid upload.
                try:
                    response['local_review'] = perform_builtin_review(
                        con,task_id,row,u['id'],notify_team=(role=='writer'))
                except (ValueError, OSError, Exception) as err:
                    # Keep the upload for a human review, but never claim it passed.
                    response['local_review'] = {'status':'ERROR','message':str(err)[:180]}
            elif role=='writer' and category in ('draft','final','revision'):
                response['local_review']={'status':'UNSUPPORTED',
                    'message':'Built-in scan needs TXT, DOCX, text-based PDF or PPTX up to 6 MB. A manager can review other files manually.'}
            return response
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
        row = con.execute('SELECT * FROM task_files WHERE id=? AND task_id=? AND deleted_at IS NULL', (file_id, task_id)).fetchone()
        if not row or not can_read_upload(u,row):
            raise HTTPException(404, 'Attachment not found or access denied.')
        stored_path = UPLOAD_FOLDER / str(task_id) / row['stored_name']
        if not stored_path.is_file():
            raise HTTPException(404, 'File is no longer available on the server.')
        return FileResponse(stored_path, filename=row['original_name'], media_type='application/octet-stream',
                            headers={'X-Content-Type-Options':'nosniff', 'Cache-Control':'private, no-store'})
    finally:
        con.close()


@app.delete('/api/tasks/{task_id}/files/{file_id}')
def delete_task_file(task_id: int, file_id: int, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        t = fetch_task(con, task_id, u)
        row = con.execute('SELECT * FROM task_files WHERE id=? AND task_id=? AND deleted_at IS NULL',
                          (file_id, task_id)).fetchone()
        if not row or not can_read_upload(u, row):
            raise HTTPException(404, 'Attachment not found or access denied.')
        if u['id'] != row['uploader_id'] and u['role'] not in ('admin', 'editor', 'account_owner'):
            raise HTTPException(403, 'You can only delete files you uploaded.')
        stored_path = UPLOAD_FOLDER / str(task_id) / row['stored_name']
        with con:
            updated = con.execute('UPDATE task_files SET deleted_at=?,deleted_by=? WHERE id=? AND deleted_at IS NULL',
                                  (timestamp(), u['id'], file_id)).rowcount
            if not updated:
                raise HTTPException(409, 'File has already been deleted.')
            recipients = [row['uploader_id'], t['writer_id']]
            recipients += managers(con)
            if t['source_account_id']:
                owner = owner_user_for_source(con, t['source_account_id'])
                if owner: recipients.append(owner)
            notify(con, [x for x in recipients if x and x != u['id']],
                   f'{u["name"]} deleted an attachment from order {t["order_number"]}: {row["original_name"]}', task_id)
        # Physical deletion follows the auditable database update. Deletion metadata is retained.
        try:
            stored_path.unlink(missing_ok=True)
        except OSError:
            pass
        return {'ok': True, 'message': 'Attachment deleted. The deletion remains in the audit record.'}
    finally:
        con.close()


@app.get('/api/tasks/{task_id}/messages')
def messages(task_id: int, request: Request):
    con, u = session_request(request)
    try:
        if u['role']=='client':
            raise HTTPException(403,'Use the private client-bidder request chat.')
        fetch_task(con, task_id, u)
        return [dict(m) for m in con.execute('''SELECT m.id,m.body,m.created_at,u.name AS sender
                    FROM messages m JOIN users u ON u.id=m.user_id
                    WHERE m.task_id=? ORDER BY m.id''', (task_id,))]
    finally: con.close()

@app.post('/api/tasks/{task_id}/messages', status_code=201)
def add_message(task_id: int, data: NewMessage, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        if u['role']=='client':
            raise HTTPException(403,'Use the private client-bidder request chat.')
        task = fetch_task(con, task_id, u)
        body = data.body.strip()
        if not 1 <= len(body) <= 2000: raise HTTPException(400, 'Message must contain 1–2,000 characters.')
        with con:
            con.execute('INSERT INTO messages(task_id,user_id,body,created_at) VALUES(?,?,?,?)',
                        (task_id, u['id'], body, timestamp()))
            notify(con, [x for x in [task['created_by'],task['writer_id'],task['bidder_id'],owner_user_for_source(con,task['source_account_id']),*managers(con)] if x != u['id']],
                   f'New message from {u["name"]} on task #{task_id}.', task_id)
        return {'ok': True}
    finally: con.close()

def send_deadline_warnings() -> int:
    """Send one in-app 3-hour warning per order/deadline, even without browser polling."""
    con=db()
    fired=0
    try:
        now=datetime.now(timezone.utc)
        rows=con.execute("""SELECT id,order_number,deadline,writer_id,status FROM tasks
            WHERE deadline_alert_sent_at IS NULL AND writer_id IS NOT NULL
              AND status IN ('Assigned','In Progress','In Review','Revision Requested','Approved')
              AND deadline<>''""").fetchall()
        with con:
            for row in rows:
                try: remaining=(datetime.fromisoformat(row['deadline'])-now).total_seconds()
                except (ValueError,TypeError):continue
                if 0 < remaining <= 10800:
                    claimed=con.execute("UPDATE tasks SET deadline_alert_sent_at=? WHERE id=? AND deadline_alert_sent_at IS NULL AND status IN ('Assigned','In Progress','In Review','Revision Requested','Approved') AND deadline=?",
                                        (timestamp(),row['id'],row['deadline'])).rowcount
                    if claimed:
                        users=[row['writer_id'],*managers(con)]
                        notify(con,users,f'URGENT: Order {row["order_number"]} is due within 3 hours.',row['id'])
                        fired+=1
    finally:con.close()
    return fired


def run_scheduled_payouts(now=None):
    """Idempotent accounting-only payouts; never initiates an external transfer."""
    now=now or datetime.now(timezone.utc)
    cycle=payout_cycle.current_cycle(now)
    if not payout_cycle.enabled() or cycle is None:return 0
    con=db();count=0;stamp=now.astimezone(timezone.utc).isoformat(timespec='seconds')
    try:
        con.execute('BEGIN IMMEDIATE')
        with con:
            rows=con.execute("SELECT * FROM tasks WHERE status='Finished' AND client_paid_at IS NOT NULL AND hold_release_at IS NOT NULL").fetchall()
            admins=[x['id'] for x in con.execute("SELECT id FROM users WHERE role='admin'")]
            def claim(task,kind,record_id,uid,amount,due):
                if not uid or amount<=0 or not due or due>cycle:return False
                return bool(con.execute("""INSERT OR IGNORE INTO scheduled_payouts
                    (task_id,recipient_type,record_id,recipient_id,cycle_date,amount_kes,recorded_at) VALUES(?,?,?,?,?,?,?)""",
                    (task['id'],kind,record_id,uid,due.date().isoformat(),amount,stamp)).rowcount)
            for task in rows:
                due=payout_cycle.eligible_cycle(task)
                if not due or due>cycle:continue
                totals=task_dict(task,'admin',con)
                owner=owner_user_for_source(con,task['source_account_id'])
                for kind in ('writer','bidder'):
                    uid=task[kind+'_id'];amount=totals[kind+'_net_kes']
                    if task[kind+'_paid_at'] or task[kind+'_paid_method']=='manual_hold' or not claim(task,kind,task['id'],uid,amount,due):continue
                    con.execute(f"UPDATE tasks SET {kind}_paid_at=?,{kind}_paid_amount_kes=?,{kind}_paid_method='scheduled' WHERE id=?",(stamp,amount,task['id']))
                    notify(con,[uid,owner,*admins],f'Order {task["order_number"]}: {kind} KSh {amount:,.2f} marked paid in the {due.date()} Friday accounting cycle. This is an internal record, not confirmation of money transfer.',task['id'])
                    count+=1
                extras=con.execute("SELECT * FROM staff_income WHERE order_id=? AND paid_at IS NULL AND voided_at IS NULL AND COALESCE(paid_method,'')<>'manual_hold'",(task['id'],)).fetchall()
                for x in extras:
                    extra_due=payout_cycle.eligible_cycle(task,x['created_at']);amount=float(money(x['amount_kes']))
                    if not claim(task,'staff_income',x['id'],x['recipient_id'],amount,extra_due):continue
                    con.execute("UPDATE staff_income SET paid_at=?,paid_method='scheduled' WHERE id=?",(stamp,x['id']))
                    notify(con,[x['recipient_id'],*admins],f'Order {task["order_number"]}: recorded earnings KSh {amount:,.2f} marked paid in the {extra_due.date()} Friday accounting cycle. No external transfer was made.',task['id'])
                    count+=1
        return count
    finally:con.close()

@app.get('/api/payout-schedule')
def payout_schedule(request:Request):
    con,u=session_request(request)
    try:
        authorize(u,{'admin','account_owner','editor','writer','bidder'})
        return payout_cycle.cycle_info(datetime.now(timezone.utc))
    finally:con.close()

async def deadline_warning_loop():
    while True:
        try: await asyncio.to_thread(send_deadline_warnings)
        except asyncio.CancelledError: raise
        except Exception as exc: print(f'Deadline warning check failed: {exc}',flush=True)
        try: await asyncio.to_thread(run_scheduled_payouts)
        except asyncio.CancelledError: raise
        except Exception as exc: print(f'Scheduled payout check failed: {type(exc).__name__}',flush=True)
        await asyncio.sleep(45)


@app.on_event('startup')
async def start_deadline_loop():
    app.state.deadline_loop=asyncio.create_task(deadline_warning_loop())


@app.on_event('shutdown')
async def stop_deadline_loop():
    work=getattr(app.state,'deadline_loop',None)
    if work:
        work.cancel()
        try: await work
        except asyncio.CancelledError: pass


@app.get('/api/fines')
def list_fines(request:Request):
    con,u=session_request(request)
    try:
        authorize(u,{'admin','writer','bidder','account_owner'})
        clause=('1=1' if u['role']=='admin' else 'ru.owner_user_id=?' if u['role']=='account_owner' else 'f.recipient_id=?')
        params=[] if u['role']=='admin' else [u['id']]
        rows=con.execute(f"""SELECT f.*,ru.name AS recipient_name,ru.role AS recipient_role,
                    au.name AS admin_name,t.order_number AS order_number
                    FROM fines f JOIN users ru ON ru.id=f.recipient_id
                    JOIN users au ON au.id=f.created_by LEFT JOIN tasks t ON t.id=f.order_id
                    WHERE {clause} ORDER BY f.id DESC""",params).fetchall()
        return [dict(row) for row in rows]
    finally:con.close()


@app.post('/api/fines',status_code=201)
def add_fine(data:FineCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        con.execute('BEGIN IMMEDIATE')
        recipient=con.execute("SELECT * FROM users WHERE id=? AND role IN ('writer','bidder')",(data.recipient_id,)).fetchone()
        if not recipient:raise HTTPException(400,'Choose a writer or bidder.')
        if u['role']=='account_owner':
            if recipient['owner_user_id']!=u['id']:
                raise HTTPException(403,'You may fine only writers or bidders on your own team.')
            if not data.order_id:
                raise HTTPException(400,'Account-owner fines must be linked to a specific order.')
            linked=fetch_task(con,data.order_id,u)
            expected=linked['writer_id'] if recipient['role']=='writer' else linked['bidder_id']
            if expected != recipient['id']:
                raise HTTPException(403,'The recipient must be the writer or bidder credited on this order.')
        if data.order_id:
            linked=fetch_task(con,data.order_id,u)
            expected=linked['writer_id'] if recipient['role']=='writer' else linked['bidder_id']
            if expected!=recipient['id']:
                raise HTTPException(403,'Fine recipient must be assigned to the linked order.')
            already=linked['writer_paid_at'] if recipient['role']=='writer' else linked['bidder_paid_at']
            if already:
                raise HTTPException(409,'This payout was already marked paid. Reconcile the historical payment before recording a new deduction.')
        amount=validate_money(data.amount_kes,positive=True,label='Fine amount')
        reason=data.reason.strip()
        if not 5<=len(reason)<=500: raise HTTPException(400,'Fine reason must contain 5–500 characters.')
        if data.order_id and not con.execute('SELECT id FROM tasks WHERE id=?',(data.order_id,)).fetchone():
            raise HTTPException(404,'Linked order not found.')
        with con:
            cur=con.execute('INSERT INTO fines(recipient_id,order_id,amount_kes,reason,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                         (recipient['id'],data.order_id,amount,reason,u['id'],timestamp(),timestamp()))
            notify(con,[recipient['id']],f'Fine recorded: KSh {amount:.2f}. Reason: {reason[:120]}',data.order_id)
            if u['role']=='account_owner':
                admins=[r['id'] for r in con.execute("SELECT id FROM users WHERE role='admin'")]
                notify(con,admins,f'Account owner {u["name"]} recorded a KSh {amount:.2f} fine for {recipient["name"]}.',data.order_id)
        return {'id':cur.lastrowid,'status':'Open'}
    finally:con.close()


@app.post('/api/fines/{fine_id}/status')
def change_fine(fine_id:int,data:FineChange,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin','account_owner'})
        if data.status not in ('Open','Waived'):raise HTTPException(400,'Choose Open or Waived.')
        f=con.execute('SELECT * FROM fines WHERE id=?',(fine_id,)).fetchone()
        if not f:raise HTTPException(404,'Fine not found.')
        if u['role']=='account_owner':
            if f['created_by']!=u['id']:
                raise HTTPException(403,'You can update only fines you recorded.')
            fetch_task(con,f['order_id'],u)
        with con:
            con.execute('UPDATE fines SET status=?,updated_at=? WHERE id=?',(data.status,timestamp(),fine_id))
            notify(con,[f['recipient_id']],f'Fine #{fine_id} is now {data.status.lower()}.',f['order_id'])
        return {'ok':True,'status':data.status}
    finally:con.close()


# Financial statement endpoints. Server-generated PDFs avoid client-side financial tampering.
class StaffIncomeCreate(BaseModel):
    recipient_id: int
    order_id: int | None = None
    amount_kes: float
    description: str

class StaffIncomePaid(BaseModel):
    paid: bool


@app.get('/api/staff-income')
def staff_income(request: Request):
    con, u = session_request(request)
    try:
        authorize(u, {'admin', 'editor', 'account_owner'})
        where, params = ('1=1', []) if u['role'] == 'admin' else ('s.recipient_id=?', [u['id']])
        rows = con.execute(f'''SELECT s.id,s.recipient_id,r.name AS recipient_name,r.role,
              s.order_id,t.order_number,s.amount_kes,s.description,s.created_at,s.paid_at,s.paid_method,s.voided_at,s.void_reason
              FROM staff_income s JOIN users r ON r.id=s.recipient_id
              LEFT JOIN tasks t ON t.id=s.order_id
              WHERE {where} ORDER BY s.id DESC''',params).fetchall()
        result=[]
        for x in rows:
            item=dict(x)
            linked=con.execute('SELECT * FROM tasks WHERE id=?',(x['order_id'],)).fetchone() if x['order_id'] else None
            due=payout_cycle.eligible_cycle(linked,x['created_at']) if linked and not x['voided_at'] else None
            item['payout_cycle_date']=due.date().isoformat() if due else None
            result.append(item)
        return result
    finally: con.close()


@app.post('/api/staff-income', status_code=201)
def create_staff_income(data: StaffIncomeCreate, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin'})
        user = con.execute("SELECT id,role FROM users WHERE id=? AND role IN ('editor','account_owner')",(data.recipient_id,)).fetchone()
        if not user: raise HTTPException(400, 'Choose an editor or account owner.')
        amount = validate_money(data.amount_kes, positive=True, label='Earnings amount')
        description = data.description.strip()
        if not 4 <= len(description) <= 300:
            raise HTTPException(400, 'Description must be 4 to 300 characters.')
        if data.order_id is not None:
            t=con.execute('SELECT status FROM tasks WHERE id=?',(data.order_id,)).fetchone()
            if not t:raise HTTPException(404,'Linked order not found.')
            if t['status']=='Cancelled':raise HTTPException(409,'Cannot record earnings for a cancelled order.')
        with con:
            result = con.execute('''INSERT INTO staff_income(recipient_id,order_id,amount_kes,description,created_at,created_by)
                                VALUES(?,?,?,?,?,?)''',(data.recipient_id,data.order_id,amount,description,timestamp(),u['id']))
            notify(con,[data.recipient_id],f'Earnings recorded: KSh {amount:,.2f} ({description[:90]}).',data.order_id)
        return {'id':result.lastrowid, 'ok':True}
    finally: con.close()


@app.post('/api/staff-income/{item_id}/payout')
def pay_staff_income(item_id: int, data: StaffIncomePaid, request: Request):
    con, u = session_request(request, csrf=True)
    try:
        authorize(u, {'admin'})
        con.execute('BEGIN IMMEDIATE')
        item = con.execute('SELECT * FROM staff_income WHERE id=?',(item_id,)).fetchone()
        if not item: raise HTTPException(404,'Earnings record not found.')
        if item['voided_at']:
            raise HTTPException(409,'This earnings record was voided after the order was cancelled.')
        if item['order_id']:
            t=con.execute('SELECT * FROM tasks WHERE id=?',(item['order_id'],)).fetchone()
            if t and t['status']=='Cancelled':raise HTTPException(409,'Cancelled orders cannot generate new personal payouts.')
            if data.paid and payout_cycle.enabled():
                due=payout_cycle.eligible_cycle(t,item['created_at']) if t else None
                if not due or due>datetime.now(timezone.utc):raise HTTPException(409,'Linked earnings are not due until the eligible Friday cycle.')
        if data.paid and item['paid_at']:raise HTTPException(409,'Already marked paid.')
        with con:
            con.execute('UPDATE staff_income SET paid_at=?,paid_method=? WHERE id=?',(timestamp() if data.paid else None,'manual' if data.paid else 'manual_hold',item_id))
            notify(con,[item['recipient_id']],f'Earnings #{item_id} marked {"paid" if data.paid else "unpaid"} by administrator.',item['order_id'])
        return {'ok':True}
    finally: con.close()


def _pdf_date(date_text: str | None) -> str:
    if not date_text: return '-'
    return date_text[:10]


def _pdf_money(value) -> str:
    return 'KSh {:,.2f}'.format(float(money(value)))


def _pdf_p(txt) -> str:
    return xml_escape(str(txt or '-'))


def _month_bounds(month: str) -> tuple[str,str]:
    if not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])', month):
        raise HTTPException(400, 'Month must be formatted YYYY-MM.')
    year, m = [int(n) for n in month.split('-')]
    if not 2020 <= year <= 2100:
        raise HTTPException(400,'Select a month between 2020 and 2100.')
    nxt = f'{year+1}-01-01' if m == 12 else f'{year}-{m+1:02}-01'
    return f'{year}-{m:02}-01', nxt


def _statement_story(report_user, month, rows, summary, extra_rows=None, fines=None):
    styles = getSampleStyleSheet()
    navy=colors.HexColor('#193046');orange=colors.HexColor('#EC5C12')
    light=colors.HexColor('#FFF4EA')
    title_style=ParagraphStyle('BrandTitle',parent=styles['Heading1'],fontName='Helvetica-Bold',fontSize=17,textColor=navy,spaceAfter=3)
    small=ParagraphStyle('SmallData',parent=styles['Normal'],fontName='Helvetica',fontSize=8.3,leading=11,textColor=navy)
    tiny=ParagraphStyle('Tiny',parent=small,fontSize=7.1,leading=9)
    bold=ParagraphStyle('BoldData',parent=small,fontName='Helvetica-Bold')
    header=ParagraphStyle('HeaderData',parent=bold,textColor=colors.white)
    note=ParagraphStyle('ReportNote',parent=small,textColor=colors.HexColor('#64748B'),leading=11,spaceBefore=6,spaceAfter=9)
    story=[Paragraph('A WRITERS MASTER HUB',title_style),
           Paragraph('INCOME &amp; ACTIVITY STATEMENT',ParagraphStyle('ReportTitle',parent=styles['Heading2'],fontSize=11,textColor=orange,spaceAfter=10)),
           Paragraph(f'<b>Account:</b> {_pdf_p(report_user["name"])} &nbsp; <b>Role:</b> {_pdf_p(report_user["role"].replace("_"," ").title())}',small),
           Paragraph(f'<b>Statement:</b> AWMH-ST-{("ALL" if month == "All time" else month.replace("-",""))}-{report_user["id"]} &nbsp; <b>Period:</b> {_pdf_p(month)}',small),
           Paragraph(f'<b>Generated:</b> {datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")}',small),
           Paragraph('<b>Record:</b> Financial activity statement, not a tax invoice or proof of funds transferred.',note)]
    # Summary table remains meaningful even for no orders.
    cells=[]
    for label,value in summary:
        cells.append([Paragraph(_pdf_p(label),small),Paragraph(_pdf_money(value),bold)])
    summary_table=Table(cells,colWidths=[105*mm,69*mm],hAlign='LEFT')
    summary_table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),light),('GRID',(0,0),(-1,-1),0.2,colors.HexColor('#F4DEC8')),('LEFTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
    story.extend([summary_table,Spacer(1,12)])
    story.append(Paragraph('Order / payment details',ParagraphStyle('SubHead',parent=styles['Heading3'],fontSize=10,textColor=navy,spaceAfter=6)))
    table_rows=[[Paragraph(x,header) for x in ('Order','Received','Status','Amount','Paid')]]
    for r in rows:
        table_rows.append([Paragraph(_pdf_p(str(v)),tiny) for v in r])
    if len(table_rows)==1:
        table_rows.append([Paragraph('No matching orders for the selected period.',small),'','','',''])
    t=Table(table_rows,colWidths=[35*mm,25*mm,52*mm,34*mm,28*mm],repeatRows=1,hAlign='LEFT')
    t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),navy),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F8FAFC')]),('LINEBELOW',(0,1),(-1,-1),0.25,colors.HexColor('#E2E8F0')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
    story.extend([t,Spacer(1,10)])
    if extra_rows:
        story.append(Paragraph('Other recorded earnings',ParagraphStyle('SubHead2',parent=styles['Heading3'],fontSize=10,textColor=navy,spaceAfter=5)))
        extra=Table([[Paragraph(_pdf_p(x),tiny) for x in r] for r in extra_rows], colWidths=[30*mm,111*mm,33*mm])
        extra.setStyle(TableStyle([('ROWBACKGROUNDS',(0,0),(-1,-1),[colors.white,light]),('BOTTOMPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),5)]))
        story.extend([extra,Spacer(1,8)])
    if fines:
        story.append(Paragraph('Recorded fines (applied to unpaid, linked order earnings only)',ParagraphStyle('SubHead3',parent=styles['Heading3'],fontSize=10,textColor=navy,spaceAfter=5)))
        for f in fines:
            story.append(Paragraph(f'{_pdf_p(_pdf_date(f["created_at"]))}: {_pdf_p(f["reason"])} — {_pdf_money(f["amount_kes"])} ({_pdf_p(f["status"])})',small))
    story.extend([Spacer(1,8),Paragraph('Figures reflect the internal records at generation time. Paid can be recorded manually or by the Friday accounting scheduler; it is not bank confirmation. Scheduled records do not transfer money. Cancelled orders have no current payable value. Previously recorded payouts remain on record.',note),
                  Paragraph('Questions about a statement should be directed to the A Writers Master Hub administrator.',tiny)])
    return story


def _make_income_pdf(con, subject, month: str | None = None):
    # With no month selected, report all existing records. Explicit YYYY-MM
    # requests remain supported for older bookmarks and API consumers.
    all_time = month is None
    if not all_time:
        start, next_month = _month_bounds(month)
    role=subject['role']
    query='''SELECT t.*,a.label AS source_account_name FROM tasks t
       LEFT JOIN source_accounts a ON a.id=t.source_account_id WHERE 1=1'''
    params=[]
    if not all_time:
        query += ''' AND COALESCE(NULLIF(t.received_date,''),substr(t.created_at,1,10)) >= ?
                     AND COALESCE(NULLIF(t.received_date,''),substr(t.created_at,1,10)) < ?'''
        params.extend([start,next_month])
    if role=='writer':
        query += ' AND t.writer_id=?';params.append(subject['id'])
    elif role=='bidder':
        query += ' AND t.bidder_id=?';params.append(subject['id'])
    elif role=='account_owner':
        query += ' AND t.source_account_id IN (SELECT id FROM source_accounts WHERE owner_user_id=?)';params.append(subject['id'])
    elif role=='editor':
        # Editor financial income is recorded separately in staff_income, not assumed from orders.
        # Include orders where their authored preparation is reliably recorded in messages.
        query += ''' AND EXISTS(SELECT 1 FROM messages m WHERE m.task_id=t.id AND m.user_id=?
            AND m.body='Editor prepared the order instructions and deadline.')'''
        params.append(subject['id'])
    elif role!='admin':
        raise HTTPException(403, 'Reports are not available for this role.')
    tasks=con.execute(query+' ORDER BY t.received_date,t.id',params).fetchall()
    ledger=[];gross=Decimal(0);confirmed=Decimal(0);recorded_paid=Decimal(0);pending=Decimal(0);held=Decimal(0);available=Decimal(0)
    for t in tasks:
        entry=task_dict(t,'admin',con)
        if role=='writer':
            amount=money(entry['writer_net_kes']); is_paid=bool(t['writer_paid_at'])
        elif role=='bidder':
            amount=money(entry['bidder_net_kes']);is_paid=bool(t['bidder_paid_at'])
        elif role=='account_owner':
            amount=money(entry['owner_balance_kes']);is_paid=bool(t['client_paid_at'])
        else:
            amount=money(entry['revenue_kes']);is_paid=bool(t['client_paid_at'])
        gross+=amount
        if t['client_paid_at']:confirmed+=amount
        else:pending+=amount
        if entry['revenue_stage']=='On Hold':held+=amount
        if entry['revenue_stage']=='Available':available+=amount
        if is_paid:recorded_paid+=money(t['writer_paid_amount_kes'] if role=='writer' and t['writer_paid_amount_kes'] is not None else t['bidder_paid_amount_kes'] if role=='bidder' and t['bidder_paid_amount_kes'] is not None else amount)
        payment_label=('Paid' if is_paid else 'Unpaid') if role in ('writer','bidder') else ('Client paid' if t['client_paid_at'] else 'Pending')
        if role in ('writer','bidder') and is_paid:
            if t[role+'_paid_method']=='scheduled':payment_label='Paid (cycle record)'
            snapshot=t[role+'_paid_amount_kes']
            if snapshot is not None:amount=money(snapshot)
        status_label=t['status'] + (' / '+entry['revenue_stage'] if entry['revenue_stage'] in ('On Hold','Available') else '')
        ledger.append([t['order_number'] or f'#{t["id"]}',t['received_date'] or _pdf_date(t['created_at']),status_label,_pdf_money(amount), payment_label])
    extras=[];extra_total=Decimal(0);extra_paid=Decimal(0)
    if role in ('editor','account_owner','admin'):
        clauses=[]
        args=[]
        if role!='admin':
            clauses.append('s.recipient_id=?');args.append(subject['id'])
        if not all_time:
            clauses.extend(['s.created_at >= ?','s.created_at < ?'])
            args.extend([start,next_month])
        where=(' WHERE '+' AND '.join(clauses)) if clauses else ''
        income=con.execute(f'''SELECT s.*,t.order_number FROM staff_income s LEFT JOIN tasks t ON t.id=s.order_id
          {where} ORDER BY s.id''',args).fetchall()
        for x in income:
            if x['voided_at']:
                extras.append([_pdf_date(x['created_at']),
                  (f'{x["order_number"]}: ' if x['order_number'] else '')+x['description']+' (cancelled/voided)',
                  _pdf_money(0)+' / Voided'])
                continue
            extra_total+=money(x['amount_kes'])
            if x['paid_at']:extra_paid+=money(x['amount_kes'])
            extras.append([_pdf_date(x['created_at']), (f'{x["order_number"]}: ' if x['order_number'] else '')+x['description'],_pdf_money(x['amount_kes']) + (' / Paid (cycle record)' if x['paid_at'] and x['paid_method']=='scheduled' else ' / Paid' if x['paid_at'] else ' / Unpaid')])
    fine_rows=[];open_fines=Decimal(0)
    if role in ('writer','bidder'):
        if all_time:
            fine_rows=con.execute('SELECT amount_kes,reason,status,created_at FROM fines WHERE recipient_id=? ORDER BY id',(subject['id'],)).fetchall()
        else:
            fine_rows=con.execute('SELECT amount_kes,reason,status,created_at FROM fines WHERE recipient_id=? AND created_at>=? AND created_at<? ORDER BY id',(subject['id'],start,next_month)).fetchall()
        open_fines=sum((money(f['amount_kes']) for f in fine_rows if f['status']=='Open'),Decimal(0))
    if role in ('writer','bidder'):
        summary=[('Order earnings / commission',gross),('Client-confirmed earnings',confirmed),('On hold (14-day period)',held),('Available after hold',available),('Awaiting client payment',pending),('Marked paid on these orders',recorded_paid),('Open fines (all dates)' if all_time else 'Open fines recorded this month',open_fines)]
    elif role=='account_owner':
        summary=[('Estimated account margin',gross),('Margin on client-paid orders',confirmed),('On-hold account margin',held),('Available account margin',available),('Margin awaiting client payment',pending),('Personal earnings recorded by admin',extra_total),('Personal earnings marked paid',extra_paid)]
    elif role=='editor':
        summary=[('Personal earnings recorded by admin',extra_total),('Personal earnings marked paid',extra_paid),('Personal earnings outstanding',extra_total-extra_paid),('Revenue of orders prepared',gross)]
    else:
        summary=[('Orders recorded revenue',gross),('Client-confirmed revenue',confirmed),('Pending client payments',pending),('Editor/owner earnings recorded',extra_total),('Editor/owner earnings marked paid',extra_paid)]
    if role in ('account_owner','admin'):
        # Additional interpretation prevents business revenue being presented as personal salary.
        explanation=('Account margin represents business revenue less writer and bidder amounts, not personal wages.' if role=='account_owner' else 'This is an organization-wide report.')
        extras.insert(0,['Note',explanation,''])
    period='All time' if all_time else month
    buffer=BytesIO()
    doc=SimpleDocTemplate(buffer,pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,topMargin=18*mm,bottomMargin=18*mm,title=f'A Writers Master Hub - {period} - {subject["name"]}',author='A Writers Master Hub')
    doc.build(_statement_story(subject,period,ledger,summary,extras,fine_rows))
    return buffer.getvalue()


@app.get('/api/reports/income.pdf')
def income_pdf(request: Request, month: str | None = None, user_id: int | None = None):
    con,u=session_request(request)
    try:
        authorize(u, {'admin','editor','writer','bidder','account_owner'})
        target_id=user_id if user_id is not None else u['id']
        if target_id!=u['id'] and u['role']!='admin':
            raise HTTPException(403, 'You can download only your own income report.')
        subject=con.execute('SELECT * FROM users WHERE id=?',(target_id,)).fetchone()
        if not subject: raise HTTPException(404,'Account not found.')
        if subject['role'] not in {'admin','editor','writer','bidder','account_owner'}:
            raise HTTPException(403,'Financial statements are not available for that role.')
        # An omitted month now means an all-time statement, not the current month.
        month=(month or '').strip() or None
        if month is not None and month.lower() in ('all','all-time'):
            month=None
        pdf=_make_income_pdf(con,subject,month)
        name=f'AWMH-income-{target_id}-{month or "all-time"}.pdf'
        return Response(content=pdf, media_type='application/pdf',headers={
            'Content-Disposition': f'attachment; filename="{name}"',
            'Cache-Control': 'private, no-store, max-age=0',
            'X-Content-Type-Options': 'nosniff'
        })
    finally: con.close()



# ── Client requests, marketplace owner selection, verified review scores ──────────
# Requests are leads, not payable orders: only a bidder may create a billable task.
class ClientRequestCreate(BaseModel):
    owner_id: int
    title: str = Field(min_length=5,max_length=130)
    paper_type: str = Field(min_length=2,max_length=120)
    subject: str = Field(min_length=2,max_length=120)
    work_service: str = 'Editing'
    unit_type: str = 'Pages'
    quantity: int = Field(ge=1,le=10000)
    word_count: int = Field(ge=0,le=2000000)
    citation_format: str = Field(min_length=1,max_length=120)
    source_count: int = Field(ge=0,le=10000)
    instructions: str = Field(min_length=10,max_length=8000)
    deadline: str
    priority: str = 'Normal'
    consultancy_ack: bool = False

class RatingCreate(BaseModel):
    stars: int = Field(ge=1,le=5)
    note: str = Field(min_length=5,max_length=500)


def _kpi(con, role, uid):
    user=con.execute('SELECT id,name,role,owner_user_id FROM users WHERE id=? AND role=?',(uid,role)).fetchone()
    if not user: raise HTTPException(404,'Account not found.')
    if role=='account_owner':
        tasks=con.execute('SELECT * FROM tasks WHERE source_account_id IN (SELECT id FROM source_accounts WHERE owner_user_id=?)',(uid,)).fetchall()
        reviews=con.execute('SELECT stars FROM owner_reviews WHERE owner_id=?',(uid,)).fetchall()
    elif role=='writer':
        tasks=con.execute('SELECT * FROM tasks WHERE writer_id=?',(uid,)).fetchall()
        reviews=[]
    else:
        tasks=con.execute('SELECT * FROM tasks WHERE bidder_id=?',(uid,)).fetchall()
        reviews=con.execute('SELECT stars FROM bidder_reviews WHERE bidder_id=?',(uid,)).fetchall()
    total=len(tasks)
    # A client reassignment must be completely neutral: exclude its quality/revision
    # signals from staff performance, while keeping it in historical order counts.
    ids=[t['id'] for t in tasks if t['cancel_type']!='client_reassigned']
    bad=sum(t['status']=='Cancelled' and t['cancel_type']=='quality_ai' for t in tasks)
    reassigned=sum(t['status']=='Cancelled' and t['cancel_type']=='client_reassigned' for t in tasks)
    finished=sum(bool(t['client_paid_at']) and t['status']!='Cancelled' for t in tasks)
    score_denominator=max(1,total-reassigned)  # Reassignments do not alter staff KPI scores.
    star_avg=round(sum(x['stars'] for x in reviews)/len(reviews),2) if reviews else None
    rating_pct=(star_avg*20 if star_avg is not None else 75)
    quality_pct=100*(1-bad/score_denominator)
    # Pending orders are not counted as failed. Reassignment is neutral.
    resolved=finished+bad
    completion_pct=100*(finished/max(resolved,1)) if resolved else 100
    other={'revisions':0,'late':0,'grammar_flags':0,'ai_flags':0,'pricing_fines':0}
    if ids:
        qmarks=','.join('?'*len(ids))
        if role=='writer':
            events=con.execute(f'SELECT e.event_type,e.created_at,COALESCE(e.deadline_at_event,t.deadline) AS deadline FROM order_events e JOIN tasks t ON t.id=e.task_id WHERE e.task_id IN ({qmarks})',ids).fetchall()
            other['revisions']=sum(e['event_type']=='Revision Requested' for e in events)
            other['late']=sum(e['event_type']=='In Review' and _was_late(e['created_at'],e['deadline']) for e in events)
            rows=con.execute(f'''SELECT q.task_id,q.ai_percentage,q.grammar_issues
             FROM quality_reviews q JOIN (SELECT task_id,MAX(id) AS mx FROM quality_reviews
             WHERE task_id IN ({qmarks}) GROUP BY task_id) last ON last.mx=q.id''',ids).fetchall()
            other['grammar_flags']=sum(q['grammar_issues'] is not None and q['grammar_issues']>0 for q in rows)
            other['ai_flags']=sum(q['ai_percentage'] is not None and q['ai_percentage']>AI_REVIEW_LIMIT for q in rows)
        if role=='bidder':
            other['pricing_fines']=con.execute('''SELECT count(*) n FROM fines f JOIN tasks t ON t.id=f.order_id
              WHERE f.recipient_id=? AND coalesce(t.cancel_type,'')<>'client_reassigned' AND (lower(f.reason) LIKE '%underbid%' OR lower(f.reason) LIKE '%complex%') AND f.status='Open' ''',(uid,)).fetchone()['n']
    if role=='writer':
        # Screening flags are weak signals and have small weight; reviewers make decisions.
        score=max(0,round(100-(25*bad+10*other['late']+8*other['revisions']+8*other['grammar_flags']+4*other['ai_flags'])/score_denominator))
    elif role=='bidder':
        pricing_pct=max(0,100-100*other['pricing_fines']/score_denominator)
        score=round(.55*rating_pct+.30*quality_pct+.15*pricing_pct)
    else:
        score=round(.45*rating_pct+.35*quality_pct+.20*completion_pct)
    return {'user_id':uid,'name':user['name'],'role':role,'score':max(0,min(100,score)),
       'stars':star_avg,'ratings':len(reviews),'orders':total,'finished':finished,
       'quality_cancellations':bad,'neutral_reassignments':reassigned,
       'provisional':total<5 or (role!='writer' and len(reviews)<3),**other}


@app.get('/api/kpis')
def kpis(request:Request):
    con,u=session_request(request)
    try:
        if u['role']=='client':
            roles=['account_owner']
        elif u['role'] in ('admin','editor'):
            roles=['account_owner','bidder','writer']
        elif u['role']=='account_owner':
            roles=['account_owner','bidder','writer']
        else:
            roles=[u['role']]
        result={}
        for role in roles:
            users=con.execute('SELECT id FROM users WHERE role=? ORDER BY name',(role,)).fetchall()
            if u['role']=='account_owner' and role in ('writer','bidder'):
                users=[x for x in users if con.execute('SELECT owner_user_id FROM users WHERE id=?',(x['id'],)).fetchone()['owner_user_id']==u['id']]
            elif u['role'] in ('writer','bidder'):
                users=[x for x in users if x['id']==u['id']]
            result[role+'s']=sorted([_kpi(con,role,x['id']) for x in users],key=lambda x:(-x['score'],-x['orders'],x['name']))
        return result
    finally:con.close()


@app.get('/api/client/owners')
def client_owners(request:Request):
    con,u=session_request(request)
    try:
        authorize(u,{'client','admin'})
        owners=con.execute("SELECT id FROM users WHERE role='account_owner' AND disabled_at IS NULL ORDER BY name").fetchall()
        return sorted([_kpi(con,'account_owner',o['id']) for o in owners],key=lambda x:-x['score'])
    finally:con.close()


@app.get('/api/requests')
def client_requests(request:Request):
    con,u=session_request(request)
    try:
        if u['role']=='client': clause,args='r.client_id=?',[u['id']]
        elif u['role']=='account_owner':clause,args='r.owner_id=?',[u['id']]
        elif u['role']=='bidder':clause,args="r.bidder_id=?",[u['id']]
        elif u['role'] in ('admin','editor'):clause,args='1=1',[]
        else: return []
        rows=con.execute(f'''SELECT r.*,o.name AS owner_name,c.name AS client_name,b.name AS bidder_name,b.last_seen_at AS bidder_last_seen,
           t.order_number AS linked_order_number,t.status AS linked_order_status,
           rf.verdict AS client_verdict,rf.reason AS client_feedback_reason
           FROM client_requests r JOIN users o ON o.id=r.owner_id JOIN users c ON c.id=r.client_id
           LEFT JOIN users b ON b.id=r.bidder_id
           LEFT JOIN tasks t ON t.id=r.linked_task_id
           LEFT JOIN request_feedback rf ON rf.request_id=r.id
           WHERE {clause} ORDER BY r.id DESC''',args).fetchall()
        return [dict(x) for x in rows]
    finally:con.close()


@app.post('/api/requests',status_code=201)
def create_client_request(data:ClientRequestCreate,request:Request,background_tasks:BackgroundTasks):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'client'})
        if not data.consultancy_ack:
            raise HTTPException(400,'Please confirm that you understand our academic-consulting and original-work policy.')
        owner=con.execute("SELECT id,name FROM users WHERE id=? AND role='account_owner'",(data.owner_id,)).fetchone()
        if not owner:raise HTTPException(400,'Choose an available account owner.')
        if data.unit_type not in ('Pages','Slides') or data.work_service not in ('Writing Coaching','Editing','Proofreading','Research Guidance','Citation Formatting','Document Formatting'):
            raise HTTPException(400,'Choose a valid service and billing unit.')
        if data.priority not in ('Normal','Urgent'):raise HTTPException(400,'Choose Normal or Urgent.')
        deadline=parse_deadline(data.deadline)
        # Route the request to the least-busy bidder assigned to the selected account owner.
        bidder=con.execute('''SELECT b.id FROM users b
             WHERE b.role='bidder' AND b.disabled_at IS NULL AND b.owner_user_id=?
             ORDER BY (SELECT COUNT(*) FROM client_requests r WHERE r.bidder_id=b.id AND r.status='Requested') ASC,b.id ASC LIMIT 1''',
             (data.owner_id,)).fetchone()
        bidder_id=bidder['id'] if bidder else None
        with con:
            cur=con.execute('''INSERT INTO client_requests(client_id,owner_id,title,paper_type,subject,work_service,unit_type,quantity,word_count,citation_format,source_count,instructions,deadline,priority,created_at,bidder_id)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(u['id'],data.owner_id,data.title.strip(),data.paper_type.strip(),data.subject.strip(),data.work_service,data.unit_type,data.quantity,data.word_count,data.citation_format.strip(),data.source_count,data.instructions.strip(),deadline,data.priority,timestamp(),bidder_id))
            ids=[owner['id']]+([bidder_id] if bidder_id else [])
            notify_request(con,ids,f'Client request #{cur.lastrowid} received. '+('Assigned to your bidder dashboard.' if bidder_id else 'Add a bidder to this team.'),cur.lastrowid)
            notify_request(con,[u['id']],f'Request #{cur.lastrowid} submitted. '+('A bidder has been assigned.' if bidder_id else 'Awaiting bidder assignment.'),cur.lastrowid)
            if bidder_id:
                queue_event_email(background_tasks,con,[bidder_id],'client_request',f'Client request #{cur.lastrowid} assigned to you',
                                  f'You have a new client consultation request #{cur.lastrowid}. Log in to see the instructions and chat with the client.')
            queue_event_email(background_tasks,con,[owner['id']],'client_request',f'New client request #{cur.lastrowid}',
                              f'A client selected you for request #{cur.lastrowid}. Review the details in your dashboard.')
        return {'id':cur.lastrowid,'status':'Requested','bidder_id':bidder_id,'note':'Request routed to a bidder.' if bidder_id else 'Request saved. The owner must assign a bidder.'}
    finally:con.close()


def _fetch_request(con,request_id,u):
    row=con.execute('SELECT * FROM client_requests WHERE id=?',(request_id,)).fetchone()
    if not row:raise HTTPException(404,'Request not found.')
    if u['role'] in ('admin','editor') or (u['role']=='client' and row['client_id']==u['id']) or (u['role']=='account_owner' and row['owner_id']==u['id']):return row
    if u['role']=='bidder' and row['bidder_id']==u['id']:return row
    raise HTTPException(403,'You cannot access this client request.')


@app.get('/api/requests/{request_id}/files')
def request_files(request_id:int,request:Request):
    con,u=session_request(request)
    try:
        _fetch_request(con,request_id,u)
        return [dict(x) for x in con.execute('''SELECT f.id,f.uploader_id,f.original_name AS name,f.size_bytes,f.created_at,
           usr.name AS uploaded_by FROM client_request_files f JOIN users usr ON usr.id=f.uploader_id
           WHERE request_id=? AND f.deleted_at IS NULL ORDER BY f.id''',(request_id,))]
    finally:con.close()


@app.post('/api/requests/{request_id}/files',status_code=201)
async def upload_request_file(request_id:int,request:Request,file:UploadFile=File(...)):
    con,u=session_request(request,csrf=True)
    path=None
    try:
        rec=_fetch_request(con,request_id,u)
        if (u['role']!='client' or rec['client_id']!=u['id']) and u['role'] not in ('admin','account_owner'):
            raise HTTPException(403,'Only the client or selected account owner can attach files.')
        if not file.filename:raise HTTPException(400,'Choose a file.')
        name=Path(str(file.filename).replace('\\','/')).name.strip()
        if not name or len(name)>180 or any(ord(x)<32 for x in name):raise HTTPException(400,'Invalid filename.')
        ext=Path(name).suffix.lower()
        if ext not in ALLOWED_FILE_TYPES:raise HTTPException(400,'Unsupported file format.')
        folder=UPLOAD_FOLDER/'client_requests'/str(request_id)
        folder.mkdir(parents=True,exist_ok=True)
        stored=uuid.uuid4().hex+ext
        path=folder/stored
        size=0
        try:
            with path.open('xb') as out:
                while True:
                    part=await file.read(1024*1024)
                    if not part:break
                    size+=len(part)
                    if size>MAX_UPLOAD_BYTES:raise HTTPException(413,'File limit is 20 MB.')
                    out.write(part)
            if size==0:raise HTTPException(400,'Empty file.')
            with con:
                fid=con.execute('''INSERT INTO client_request_files(request_id,uploader_id,original_name,stored_name,size_bytes,created_at)
                    VALUES(?,?,?,?,?,?)''',(request_id,u['id'],name,stored,size,timestamp())).lastrowid
                notify(con,[rec['owner_id'],rec['client_id']],f'File added to request #{request_id}: {name}')
            return {'id':fid,'name':name,'size_bytes':size}
        except Exception:
            path.unlink(missing_ok=True)
            raise
    finally:
        await file.close();con.close()


@app.get('/api/requests/{request_id}/files/{file_id}')
def download_request_file(request_id:int,file_id:int,request:Request):
    con,u=session_request(request)
    try:
        _fetch_request(con,request_id,u)
        row=con.execute('SELECT * FROM client_request_files WHERE id=? AND request_id=? AND deleted_at IS NULL',(file_id,request_id)).fetchone()
        if not row:raise HTTPException(404,'File not found.')
        p=UPLOAD_FOLDER/'client_requests'/str(request_id)/row['stored_name']
        if not p.is_file():raise HTTPException(404,'File missing from storage.')
        return FileResponse(p,filename=row['original_name'],media_type='application/octet-stream')
    finally:con.close()


@app.delete('/api/requests/{request_id}/files/{file_id}')
def delete_request_file(request_id: int, file_id: int, request: Request):
    con,u=session_request(request,csrf=True)
    try:
        req=_fetch_request(con, request_id, u)
        row=con.execute('SELECT * FROM client_request_files WHERE id=? AND request_id=? AND deleted_at IS NULL',
                        (file_id,request_id)).fetchone()
        if not row:
            raise HTTPException(404,'File not found.')
        if u['id']!=row['uploader_id'] and u['role'] not in ('admin','account_owner'):
            raise HTTPException(403,'You can only delete files you uploaded.')
        file_path=UPLOAD_FOLDER/'client_requests'/str(request_id)/row['stored_name']
        with con:
            con.execute('UPDATE client_request_files SET deleted_at=?, deleted_by=? WHERE id=? AND deleted_at IS NULL',
                        (timestamp(),u['id'],file_id))
            notify_request(con,[x for x in (req['client_id'],req['owner_id'],req['bidder_id']) if x and x!=u['id']],
                           f'{u["name"]} removed a file from request #{request_id}: {row["original_name"]}',request_id)
        try: file_path.unlink(missing_ok=True)
        except OSError: pass
        return {'ok':True,'message':'Attachment removed. Deletion is recorded.'}
    finally: con.close()


@app.post('/api/tasks/{task_id}/rate-bidder')
def rate_bidder(task_id:int,data:RatingCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'account_owner'})
        t=fetch_task(con,task_id,u)
        if not t['bidder_id'] or owner_user_for_source(con,t['source_account_id'])!=u['id']:
            raise HTTPException(403,'You can rate bidders only on your own source accounts.')
        with con:
            con.execute('''INSERT INTO bidder_reviews(task_id,owner_id,bidder_id,stars,note,created_at)
              VALUES(?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET stars=excluded.stars,note=excluded.note,created_at=excluded.created_at''',
              (task_id,u['id'],t['bidder_id'],data.stars,data.note.strip(),timestamp()))
            notify(con,[t['bidder_id']],f'Your bid on order {t["order_number"]} received an owner review: {data.stars}/5 stars.',task_id)
        return {'ok':True,'stars':data.stars}
    finally:con.close()


@app.post('/api/requests/{request_id}/rate-owner')
def rate_owner(request_id:int,data:RatingCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'client'})
        rec=_fetch_request(con,request_id,u)
        if not rec['linked_task_id']:
            raise HTTPException(409,'An owner can be rated only after the request was linked to an order.')
        t=con.execute('SELECT status,client_paid_at FROM tasks WHERE id=?',(rec['linked_task_id'],)).fetchone()
        if not t or not t['client_paid_at'] or t['status']=='Cancelled':
            raise HTTPException(409,'You may rate the account owner after the order is finished and client payment is confirmed.')
        with con:
            con.execute('''INSERT INTO owner_reviews(request_id,client_id,owner_id,stars,note,created_at)
              VALUES(?,?,?,?,?,?) ON CONFLICT(request_id) DO UPDATE SET stars=excluded.stars,note=excluded.note,created_at=excluded.created_at''',
              (request_id,u['id'],rec['owner_id'],data.stars,data.note.strip(),timestamp()))
            notify(con,[rec['owner_id']],f'Client rated your service {data.stars}/5 stars on request #{request_id}.')
        return {'ok':True}
    finally:con.close()

class AnnouncementCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=5, max_length=3000)


@app.get('/api/announcements')
def list_system_announcements(request: Request):
    con,u=session_request(request)
    try:
        return [dict(x) for x in con.execute('''SELECT a.id,a.title,a.body,a.created_at,
           usr.name AS author_name FROM system_announcements a
           JOIN users usr ON usr.id=a.author_id ORDER BY a.id DESC LIMIT 100''')]
    finally: con.close()


@app.post('/api/announcements',status_code=201)
def create_system_announcement(data:AnnouncementCreate,request:Request):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'admin'})
        title=data.title.strip();body=data.body.strip()
        if len(title)<3 or len(body)<5:
            raise HTTPException(422,'Provide a title and a message.')
        with con:
            a_id=con.execute('''INSERT INTO system_announcements(author_id,title,body,created_at)
                VALUES(?,?,?,?)''',(u['id'],title,body,timestamp())).lastrowid
            # In-app broadcast only. One notification per active account; no password or email is exposed.
            con.execute('''INSERT INTO notifications(user_id,text,created_at,announcement_id)
                SELECT id,?, ?, ? FROM users WHERE disabled_at IS NULL''',
                (f'System Announcement: {title}',timestamp(),a_id))
        return {'ok':True,'id':a_id,'message':'Announcement broadcast to active accounts.'}
    finally: con.close()


@app.get('/api/notifications')
def notifications(request: Request):
    con, u = session_request(request)
    try:
        items = [dict(n) for n in con.execute('''SELECT id,text,task_id,request_id,announcement_id,created_at,read_at FROM notifications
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


# Client-to-bidder chat on service requests; messages remain separate from staff audit discussions.
class RequestFeedback(BaseModel):
    verdict: str
    reason: str = Field(default='',max_length=1500)

class BidderAssign(BaseModel):
    bidder_id: int

@app.post('/api/presence/heartbeat')
def heartbeat(request: Request):
    con,u=session_request(request,csrf=True)
    try:
        with con:
            con.execute('UPDATE users SET last_seen_at=? WHERE id=?',(timestamp(),u['id']))
        return {'ok':True}
    finally:con.close()

@app.get('/api/requests/{request_id}/chat')
def request_chat(request_id:int,request:Request):
    con,u=session_request(request)
    try:
        rec=_fetch_request(con,request_id,u)
        rows=con.execute('''SELECT m.id,m.body,m.created_at,m.sender_id,usr.name AS sender,usr.role
            FROM request_messages m JOIN users usr ON usr.id=m.sender_id
            WHERE m.request_id=? ORDER BY m.id ASC LIMIT 300''',(request_id,)).fetchall()
        participants=[]
        for uid in (rec['client_id'],rec['bidder_id']):
            if uid:
                other=con.execute('SELECT id,name,role,last_seen_at FROM users WHERE id=?',(uid,)).fetchone()
                if other: participants.append(presence_info(other))
        return {'messages':[dict(x) for x in rows], 'participants':participants,'assigned':bool(rec['bidder_id'])}
    finally:con.close()

@app.post('/api/requests/{request_id}/chat',status_code=201)
def send_request_chat(request_id:int,data:NewMessage,request:Request,background_tasks:BackgroundTasks):
    con,u=session_request(request,csrf=True)
    try:
        rec=_fetch_request(con,request_id,u)
        if not ((u['role']=='client' and rec['client_id']==u['id']) or
                (u['role']=='bidder' and rec['bidder_id']==u['id'])):
            raise HTTPException(403,'Only the assigned client and bidder can send messages in this chat.')
        if not rec['bidder_id']:raise HTTPException(409,'A bidder must be assigned before chat is available.')
        body=data.body.strip()
        if not 1<=len(body)<=2000:raise HTTPException(400,'Message must contain 1–2,000 characters.')
        target=rec['bidder_id'] if u['role']=='client' else rec['client_id']
        with con:
            con.execute('INSERT INTO request_messages(request_id,sender_id,body,created_at) VALUES(?,?,?,?)',
                        (request_id,u['id'],body,timestamp()))
            notify_request(con,[target],f'New chat message from {u["name"]} on request #{request_id}.',request_id)
        return {'ok':True}
    finally:con.close()

@app.post('/api/requests/{request_id}/bidder')
def assign_request_bidder(request_id:int,data:BidderAssign,request:Request,background_tasks:BackgroundTasks):
    con,u=session_request(request,csrf=True)
    try:
        rec=_fetch_request(con,request_id,u)
        if u['role']!='admin' and not (u['role']=='account_owner' and rec['owner_id']==u['id']):
            raise HTTPException(403,'Only the assigned account owner or administrator may choose a bidder.')
        if rec['linked_task_id']:raise HTTPException(409,'The linked order has already been recorded.')
        bidder=con.execute("SELECT id FROM users WHERE id=? AND role='bidder' AND owner_user_id=?",
                           (data.bidder_id,rec['owner_id'])).fetchone()
        if not bidder:raise HTTPException(403,'Choose a bidder from this account owner’s team.')
        with con:
            con.execute('UPDATE client_requests SET bidder_id=? WHERE id=?',(data.bidder_id,request_id))
            notify_request(con,[data.bidder_id,rec['client_id']],
                f'Request #{request_id}: bidder assigned. Open the request chat.',request_id)
            queue_event_email(background_tasks,con,[data.bidder_id],'client_request',f'New service request #{request_id}',
                f'You were assigned client request #{request_id}. Log in to review it and message the client.')
        return {'ok':True}
    finally:con.close()

@app.post('/api/requests/{request_id}/feedback')
def client_feedback(request_id:int,data:RequestFeedback,request:Request,background_tasks:BackgroundTasks):
    con,u=session_request(request,csrf=True)
    try:
        authorize(u,{'client'})
        rec=_fetch_request(con,request_id,u)
        if data.verdict not in ('satisfied','unsatisfied'):
            raise HTTPException(400,'Choose Satisfied or Unsatisfied.')
        reason=data.reason.strip()
        if data.verdict=='unsatisfied' and len(reason)<8:
            raise HTTPException(400,'Please explain what needs to be corrected (at least 8 characters).')
        if not rec['linked_task_id']:
            raise HTTPException(409,'You can rate work only after a bidder has recorded the order.')
        t=con.execute('SELECT status,writer_id FROM tasks WHERE id=?',(rec['linked_task_id'],)).fetchone()
        if not t or t['status'] not in ('Delivered','Sent to Client','Finished','Revision Requested','Approved'):
            raise HTTPException(409,'Feedback is available after work has been reviewed for delivery.')
        now=timestamp()
        with con:
            con.execute('''INSERT INTO request_feedback(request_id,client_id,verdict,reason,created_at,updated_at)
                         VALUES(?,?,?,?,?,?) ON CONFLICT(request_id) DO UPDATE SET
                         verdict=excluded.verdict,reason=excluded.reason,updated_at=excluded.updated_at''',
                        (request_id,u['id'],data.verdict,reason,now,now))
            targets=[rec['owner_id'],rec['bidder_id']]
            if data.verdict=='unsatisfied' and t['writer_id']:targets.append(t['writer_id'])
            notify_request(con,targets,f'Client marked request #{request_id} {data.verdict}.'+
                           (f' Reason: {reason[:160]}' if reason else ''),request_id)
            queue_event_email(background_tasks,con,[x for x in targets if x],'client_feedback',
                              f'Client feedback for request #{request_id}',
                              f'Client selected {data.verdict} for request #{request_id}. Log in to review the feedback and respond.')
        return {'ok':True,'verdict':data.verdict}
    finally:con.close()

@app.get('/api/tasks/{task_id}/presence')
def task_presence(task_id:int,request:Request):
    con,u=session_request(request)
    try:
        t=fetch_task(con,task_id,u)
        ids={t['writer_id'],t['bidder_id'],t['created_by']}
        if t['source_account_id']:
            ids.add(owner_user_for_source(con,t['source_account_id']))
        ids.discard(None)
        ids.discard(u['id'])
        results=[]
        for uid in ids:
            other=con.execute('SELECT id,name,role,last_seen_at FROM users WHERE id=?',(uid,)).fetchone()
            if other:results.append(presence_info(other))
        return results
    finally:con.close()
