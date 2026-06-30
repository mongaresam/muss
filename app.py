"""
MUSS SACCO - Muchakos University Savings & Credit Cooperative
Complete Banking System - Flask Backend
Version 2.1 | Database Lock Fixed
""" 
from database.db import db_conn, close_db, query, execute
import os, secrets, logging, sqlite3, random, requests, smtplib, json, re
from contextlib import contextmanager
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, abort, send_file)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import io, csv

# --------------------------- APP CONFIG ---------------------------

app = Flask(__name__)
# Use a fixed fallback so sessions survive server restarts
app.secret_key = os.environ.get('SECRET_KEY', 'muss-sacco-secret-key-2025-do-not-share')

# -- Register custom Jinja2 filters ------------------------------
app.jinja_env.filters['enumerate'] = enumerate
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif', 'pdf'}
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)

SMTP_SERVER   = os.environ.get('SMTP_SERVER', 'smtp.gmail.com')
SMTP_PORT     = int(os.environ.get('SMTP_PORT', 587))
SMTP_EMAIL    = os.environ.get('SMTP_EMAIL', 'mongaresamuel08@gmail.com')
SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', 'nieckqwengvxuwzi')


AT_API_KEY    = os.environ.get('AFRICASTALKING_API_KEY', 'atsk_2c1031aac2458da1c00ad7ce4c0125dfaceaf2b6327c1854144ca77a2791c46e65a211f5')
AT_USERNAME   = os.environ.get('AFRICASTALKING_USERNAME', 'sandbox')
AT_SHORT_CODE = os.environ.get('AFRICASTALKING_SHORT_CODE', '13277')
SMS_SENDER_ID = os.environ.get('SMS_SENDER_ID', 'MUSS SACCO')


MPESA_CONSUMER_KEY    = os.environ.get('MPESA_CONSUMER_KEY', 'FCoGGJlYDDEbr2Lpc45VuBBTGinscxMLcycLANsumBPTBQvz')
MPESA_CONSUMER_SECRET = os.environ.get('MPESA_CONSUMER_SECRET', 'zsw5qXSTOPCZuFmGOjCiPjCRnAh0X9dVMO3ZaOicLvAdWJlXqsh6xbJFMdlZ3eFc')
MPESA_SHORTCODE       = os.environ.get('MPESA_SHORTCODE', '9289306')
MPESA_PASSKEY         = os.environ.get('MPESA_PASSKEY', 'Nd5nIZCgTqQwyDDHaqDfszaZqUwNpGBPNYjpIeAF+N6rMNtQd9H/qPrezrx/cVdHYWUKU0y1OXQL/xEDiHsrGUpbwqwfl+DWWVkB93DbGmVRoLPMUti+bOCp4IBUewCfTrGF3VWzExWEL39MD4qa9vUvfeBUUVMoxTkW8pbIsxn3cf/c9xlKQg1jUMFtp0rC4Grp7AJlptqTf3yr1lOC2RFqyqen47RawuiloC8vB27oaGT5DiMm7VGptLjCCvicppdGibaarmoPCQKZd7UTkLt90CZh8ccWwqhz1WmT7nfPHqdQJBvs69xrs6ScCJPaDlh+0rMaD+QRwoJBI/C7Eg==')
MPESA_CALLBACK_URL    = os.environ.get('MPESA_CALLBACK_URL', 'https://pulverize-ongoing-undress.ngrok-free.dev/callback')
# Set MPESA_ENV=live for production; 'sandbox' uses Safaricom sandbox endpoints
MPESA_ENV             = os.environ.get('MPESA_ENV', 'sandbox')
MPESA_TOKEN_URL       = ('https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials'
                         if os.environ.get('MPESA_ENV','sandbox') == 'sandbox'
                         else 'https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials')
MPESA_STK_URL         = ('https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest'
                         if os.environ.get('MPESA_ENV','sandbox') == 'sandbox'
                         else 'https://api.safaricom.co.ke/mpesa/stkpush/v1/processrequest')

EMAILJS_PUBLIC_KEY    = os.environ.get('EMAILJS_PUBLIC_KEY', 'INuz67EZgiPLSttiK')
EMAILJS_SERVICE_ID    = os.environ.get('EMAILJS_SERVICE_ID', 'service_1cwcmgh')
EMAILJS_TEMPLATE_ID   = os.environ.get('EMAILJS_TEMPLATE_ID', 'template_sd680ws')

# --------------------------- LOGGING ---------------------------

# Windows cp1252 fix: force UTF-8 on the stream handler
import sys as _sys
_stream_handler = logging.StreamHandler(_sys.stdout)
try:
    _stream_handler.stream = open(_sys.stdout.fileno(), mode='w',
                                  encoding='utf-8', buffering=1)
except Exception:
    pass  # In non-file stdout scenarios (e.g. pytests), ignore gracefully

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler('muss_sacco.log', encoding='utf-8'),
        _stream_handler,
    ]
)
logger = logging.getLogger('muss_sacco')

# --------------------------- DATABASE ---------------------------

DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'muss_sacco.db')


def get_db():
    """Open a database connection with WAL mode and a 30-second busy timeout."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)        # wait up to 30 s if locked
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys  = ON")
    conn.execute("PRAGMA journal_mode  = WAL")
    conn.execute("PRAGMA busy_timeout  = 30000")       # ms ? extra safety net
    conn.execute("PRAGMA synchronous   = NORMAL")      # faster writes, still safe in WAL
    return conn


@contextmanager
def db_conn():
    """
    Context manager ? guarantees the connection is always closed, even on error.

    Usage:
        with db_conn() as conn:
            conn.execute(...)
            conn.commit()
    """
    conn = get_db()
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# --------------------------- SCHEMA ---------------------------

def init_db():
    with db_conn() as conn:
        c = conn.cursor()

        c.execute('''CREATE TABLE IF NOT EXISTS members (
            member_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            member_no       TEXT UNIQUE NOT NULL,
            national_id     TEXT UNIQUE NOT NULL,
            full_name       TEXT NOT NULL,
            email           TEXT UNIQUE NOT NULL,
            google_email    TEXT,
            phone           TEXT NOT NULL,
            alt_phone       TEXT,
            password_hash   TEXT NOT NULL,
            date_of_birth   TEXT,
            gender          TEXT CHECK(gender IN ("male","female","other")),
            county          TEXT,
            sub_county      TEXT,
            address         TEXT,
            occupation      TEXT,
            employer        TEXT,
            monthly_income  REAL DEFAULT 0,
            next_of_kin_name  TEXT,
            next_of_kin_phone TEXT,
            next_of_kin_rel   TEXT,
            profile_photo   TEXT,
            id_front_photo  TEXT,
            id_back_photo   TEXT,
            is_verified     INTEGER DEFAULT 0,
            is_active       INTEGER DEFAULT 1,
            is_admin        INTEGER DEFAULT 0,
            role            TEXT DEFAULT "member",
            two_fa_enabled  INTEGER DEFAULT 0,
            two_fa_secret   TEXT,
            login_attempts  INTEGER DEFAULT 0,
            locked_until    TEXT,
            created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            last_login      TEXT
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS otp_codes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id   INTEGER,
            identifier  TEXT NOT NULL,
            otp_code    TEXT NOT NULL,
            purpose     TEXT DEFAULT "password_reset",
            expires_at  TEXT NOT NULL,
            used        INTEGER DEFAULT 0,
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS beneficiaries (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id    INTEGER NOT NULL,
            full_name    TEXT NOT NULL,
            relationship TEXT NOT NULL,
            national_id  TEXT,
            phone        TEXT,
            percentage   INTEGER DEFAULT 100,
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS savings_accounts (
            account_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id     INTEGER NOT NULL,
            account_no    TEXT UNIQUE NOT NULL,
            account_type  TEXT DEFAULT "regular"
                          CHECK(account_type IN ("regular","fixed","shares","holiday")),
            balance       REAL DEFAULT 0,
            interest_rate REAL DEFAULT 5.0,
            maturity_date TEXT,
            term_months   INTEGER,
            status        TEXT DEFAULT "active",
            created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS transactions (
            transaction_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            txn_ref          TEXT UNIQUE NOT NULL,
            member_id        INTEGER NOT NULL,
            account_id       INTEGER NOT NULL,
            transaction_type TEXT NOT NULL,
            amount           REAL NOT NULL,
            balance_after    REAL DEFAULT 0,
            payment_method   TEXT DEFAULT "mpesa",
            mpesa_code       TEXT,
            till_number      TEXT,
            paybill_number   TEXT,
            status           TEXT DEFAULT "completed",
            description      TEXT,
            initiated_by     TEXT DEFAULT "member",
            sms_sent         INTEGER DEFAULT 0,
            email_sent       INTEGER DEFAULT 0,
            created_at       TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(member_id)  REFERENCES members(member_id),
            FOREIGN KEY(account_id) REFERENCES savings_accounts(account_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS loan_products (
            product_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name               TEXT NOT NULL,
            description        TEXT,
            min_amount         REAL NOT NULL,
            max_amount         REAL NOT NULL,
            interest_rate      REAL NOT NULL,
            min_term           INTEGER NOT NULL,
            max_term           INTEGER NOT NULL,
            processing_fee     REAL DEFAULT 0,
            requires_guarantor INTEGER DEFAULT 0,
            min_guarantors     INTEGER DEFAULT 0,
            is_active          INTEGER DEFAULT 1
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS loan_applications (
            loan_id          INTEGER PRIMARY KEY AUTOINCREMENT,
            application_no   TEXT UNIQUE NOT NULL,
            member_id        INTEGER NOT NULL,
            product_id       INTEGER NOT NULL,
            amount_requested REAL NOT NULL,
            amount_approved  REAL,
            interest_rate    REAL,
            term_months      INTEGER NOT NULL,
            purpose          TEXT,
            collateral       TEXT,
            status           TEXT DEFAULT "pending",
            applied_date     TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_date    TEXT,
            approved_date    TEXT,
            disbursed_date   TEXT,
            rejected_reason  TEXT,
            reviewed_by      INTEGER,
            approved_by      INTEGER,
            notes            TEXT,
            sms_sent         INTEGER DEFAULT 0,
            email_sent       INTEGER DEFAULT 0,
            FOREIGN KEY(member_id)  REFERENCES members(member_id),
            FOREIGN KEY(product_id) REFERENCES loan_products(product_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS loans (
            loan_id           INTEGER PRIMARY KEY AUTOINCREMENT,
            application_no    TEXT UNIQUE NOT NULL,
            member_id         INTEGER NOT NULL,
            principal         REAL NOT NULL,
            interest_rate     REAL NOT NULL,
            monthly_payment   REAL NOT NULL,
            total_amount      REAL NOT NULL,
            amount_paid       REAL DEFAULT 0,
            outstanding       REAL NOT NULL,
            term_months       INTEGER NOT NULL,
            start_date        TEXT NOT NULL,
            next_payment_date TEXT,
            end_date          TEXT,
            status            TEXT DEFAULT "active",
            created_at        TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS loan_repayments (
            repayment_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            repayment_ref   TEXT UNIQUE NOT NULL,
            loan_id         INTEGER NOT NULL,
            member_id       INTEGER NOT NULL,
            amount          REAL NOT NULL,
            principal_paid  REAL,
            interest_paid   REAL,
            balance_after   REAL,
            payment_date    TEXT DEFAULT CURRENT_TIMESTAMP,
            payment_method  TEXT DEFAULT "mpesa",
            mpesa_code      TEXT,
            status          TEXT DEFAULT "completed",
            sms_sent        INTEGER DEFAULT 0,
            FOREIGN KEY(loan_id) REFERENCES loans(loan_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS guarantors (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            loan_application_id INTEGER NOT NULL,
            guarantor_member_id INTEGER NOT NULL,
            amount_guaranteed   REAL,
            status              TEXT DEFAULT "pending",
            confirmed_at        TEXT,
            FOREIGN KEY(loan_application_id) REFERENCES loan_applications(loan_id),
            FOREIGN KEY(guarantor_member_id) REFERENCES members(member_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS mpesa_requests (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            checkout_id         TEXT UNIQUE,
            merchant_request_id TEXT,
            member_id           INTEGER,
            phone               TEXT,
            amount              REAL,
            purpose             TEXT DEFAULT "deposit",
            account_ref         TEXT,
            status              TEXT DEFAULT "pending",
            mpesa_code          TEXT,
            result_code         TEXT,
            result_desc         TEXT,
            created_at          TEXT DEFAULT CURRENT_TIMESTAMP,
            completed_at        TEXT
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS notifications (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id  INTEGER,
            type       TEXT,
            title      TEXT NOT NULL,
            message    TEXT NOT NULL,
            is_read    INTEGER DEFAULT 0,
            action_url TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS sms_logs (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            phone    TEXT NOT NULL,
            message  TEXT NOT NULL,
            status   TEXT DEFAULT "pending",
            provider TEXT DEFAULT "africastalking",
            response TEXT,
            sent_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            error    TEXT
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS email_logs (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            recipient TEXT NOT NULL,
            subject   TEXT NOT NULL,
            body      TEXT,
            status    TEXT DEFAULT "pending",
            sent_at   TEXT DEFAULT CURRENT_TIMESTAMP,
            error     TEXT
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS audit_logs (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_id   INTEGER,
            actor_name TEXT,
            action     TEXT NOT NULL,
            entity     TEXT,
            entity_id  TEXT,
            details    TEXT,
            ip_address TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS settings (
            key        TEXT PRIMARY KEY,
            value      TEXT,
            label      TEXT,
            group_name TEXT DEFAULT "general"
        )''')

        c.execute('''CREATE TABLE IF NOT EXISTS dividends (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            amount    REAL NOT NULL,
            period    TEXT NOT NULL,
            status    TEXT DEFAULT "pending",
            paid_at   TEXT,
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')


        # -- CHAMA TABLES --------------------------------------------
        c.execute('''CREATE TABLE IF NOT EXISTS chamas (
            chama_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            chama_code      TEXT UNIQUE NOT NULL,
            name            TEXT NOT NULL,
            description     TEXT,
            purpose         TEXT,
            contribution_type TEXT DEFAULT "fixed",
            contribution_amt  REAL DEFAULT 0,
            frequency       TEXT DEFAULT "monthly",
            contribution_day  INTEGER DEFAULT 1,
            penalty_rate    REAL DEFAULT 5.0,
            grace_days      INTEGER DEFAULT 3,
            max_loan_multiplier REAL DEFAULT 3.0,
            loan_interest_rate  REAL DEFAULT 10.0,
            approval_type   TEXT DEFAULT "admin",
            vote_threshold  REAL DEFAULT 50.0,
            wallet_balance  REAL DEFAULT 0,
            status          TEXT DEFAULT "active",
            created_by      INTEGER NOT NULL,
            invite_token    TEXT UNIQUE,
            invite_expires  TEXT,
            created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(created_by) REFERENCES members(member_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_members (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chama_id    INTEGER NOT NULL,
            member_id   INTEGER NOT NULL,
            role        TEXT DEFAULT "member",
            payout_order INTEGER DEFAULT 0,
            status      TEXT DEFAULT "active",
            joined_at   TEXT DEFAULT CURRENT_TIMESTAMP,
            exited_at   TEXT,
            UNIQUE(chama_id, member_id),
            FOREIGN KEY(chama_id)  REFERENCES chamas(chama_id),
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_contributions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            contrib_ref     TEXT UNIQUE NOT NULL,
            chama_id        INTEGER NOT NULL,
            member_id       INTEGER NOT NULL,
            amount          REAL NOT NULL,
            cycle_month     TEXT NOT NULL,
            payment_method  TEXT DEFAULT "mpesa",
            mpesa_code      TEXT,
            status          TEXT DEFAULT "pending",
            penalty_amount  REAL DEFAULT 0,
            is_penalty_paid INTEGER DEFAULT 0,
            recorded_by     INTEGER,
            created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(chama_id)  REFERENCES chamas(chama_id),
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_loans (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            loan_ref        TEXT UNIQUE NOT NULL,
            chama_id        INTEGER NOT NULL,
            member_id       INTEGER NOT NULL,
            amount          REAL NOT NULL,
            interest_rate   REAL NOT NULL,
            term_months     INTEGER NOT NULL,
            monthly_payment REAL NOT NULL,
            total_amount    REAL NOT NULL,
            amount_paid     REAL DEFAULT 0,
            outstanding     REAL NOT NULL,
            purpose         TEXT,
            status          TEXT DEFAULT "pending",
            approved_by     INTEGER,
            disbursed_at    TEXT,
            next_due_date   TEXT,
            created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(chama_id)  REFERENCES chamas(chama_id),
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_payouts (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            payout_ref      TEXT UNIQUE NOT NULL,
            chama_id        INTEGER NOT NULL,
            member_id       INTEGER NOT NULL,
            cycle_number    INTEGER NOT NULL,
            amount          REAL NOT NULL,
            phone           TEXT,
            status          TEXT DEFAULT "pending",
            mpesa_code      TEXT,
            skip_reason     TEXT,
            approved_by     INTEGER,
            processed_at    TEXT,
            created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(chama_id)  REFERENCES chamas(chama_id),
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_wallet_ledger (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chama_id    INTEGER NOT NULL,
            entry_type  TEXT NOT NULL,
            category    TEXT NOT NULL,
            amount      REAL NOT NULL,
            balance_after REAL NOT NULL,
            ref         TEXT,
            description TEXT,
            created_by  INTEGER,
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(chama_id) REFERENCES chamas(chama_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_votes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chama_id    INTEGER NOT NULL,
            subject     TEXT NOT NULL,
            description TEXT,
            subject_type TEXT DEFAULT "loan",
            ref_id      INTEGER,
            mode        TEXT DEFAULT "public",
            threshold   REAL DEFAULT 50.0,
            status      TEXT DEFAULT "open",
            deadline    TEXT,
            created_by  INTEGER,
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(chama_id) REFERENCES chamas(chama_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS chama_vote_responses (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            vote_id   INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            choice    TEXT NOT NULL,
            voted_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(vote_id, member_id),
            FOREIGN KEY(vote_id)   REFERENCES chama_votes(id),
            FOREIGN KEY(member_id) REFERENCES members(member_id)
        )''')
        # -- END CHAMA TABLES -----------------------------------------

        conn.commit()
        _seed_defaults(conn)

    logger.info("[OK] MUSS SACCO Database ready")


def _seed_defaults(conn):
    c = conn.cursor()

    default_settings = [
        ('sacco_name',          'MUSS SACCO',                                   'SACCO Name',                   'general'),
        ('sacco_tagline',       'Muchakos University Savings & Credit Cooperative', 'Tagline',                  'general'),
        ('sacco_email',         'info@muss.co.ke',                              'SACCO Email',                  'general'),
        ('sacco_phone',         '+254700000000',                                'SACCO Phone',                  'general'),
        ('sacco_address',       'Machakos University, Machakos, Kenya',         'Address',                      'general'),
        ('paybill_number',      '123456',                                       'M-Pesa Paybill',               'mpesa'),
        ('till_number',         '654321',                                       'M-Pesa Till',                  'mpesa'),
        ('mpesa_account_ref',   'MUSS-SAVINGS',                                 'M-Pesa Account Ref',           'mpesa'),
        ('loan_interest_rate',  '12',                                           'Default Loan Interest Rate (%)', 'loans'),
        ('savings_interest_rate','5',                                           'Savings Interest Rate (%)',     'savings'),
        ('max_loan_multiplier', '3',                                            'Max Loan Multiplier (x savings)', 'loans'),
        ('min_savings_for_loan','1000',                                         'Min Savings to Qualify for Loan', 'loans'),
        ('processing_fee_rate', '1',                                            'Processing Fee Rate (%)',       'loans'),
        ('sms_enabled',         '1',                                            'SMS Notifications',             'notifications'),
        ('email_enabled',       '1',                                            'Email Notifications',           'notifications'),
        ('2fa_enabled',         '0',                                            '2FA for All Members',           'security'),
        ('registration_open',   '1',                                            'Open Registration',             'general'),
        ('maintenance_mode',    '0',                                            'Maintenance Mode',              'general'),
        ('share_value',         '500',                                          'Value per Share (KES)',          'shares'),
        ('dividend_rate',       '8',                                            'Annual Dividend Rate (%)',       'shares'),
    ]
    for key, val, label, grp in default_settings:
        c.execute(
            "INSERT OR IGNORE INTO settings (key, value, label, group_name) VALUES (?,?,?,?)",
            (key, val, label, grp)
        )

    c.execute("SELECT COUNT(*) FROM loan_products")
    if c.fetchone()[0] == 0:
        products = [
            ('Emergency Loan',    'Quick cash for urgent needs',        1000,   50000,  15, 1,  6,  500,   0, 0),
            ('School Fees Loan',  'Education financing for you & family', 5000, 200000, 12, 1,  24, 1000,  0, 0),
            ('Business Loan',     'Capital for business growth',        10000, 500000,  10, 6,  36, 2000,  1, 1),
            ('Asset Financing',   'Vehicles, equipment & assets',       20000,1000000,   9, 12, 60, 5000,  1, 2),
            ('Development Loan',  'Building & land development',        50000,2000000,   8, 12, 60,10000,  1, 2),
            ('Group Loan',        'Loan for self-help groups',           5000, 300000,  11, 3,  24, 1000,  0, 0),
        ]
        for p in products:
            c.execute(
                '''INSERT INTO loan_products
                   (name,description,min_amount,max_amount,interest_rate,
                    min_term,max_term,processing_fee,requires_guarantor,min_guarantors)
                   VALUES (?,?,?,?,?,?,?,?,?,?)''', p
            )

    c.execute("SELECT COUNT(*) FROM members WHERE is_admin=1")
    if c.fetchone()[0] == 0:
        admin_no = 'MUSS000000'
        c.execute(
            '''INSERT INTO members
               (member_no,national_id,full_name,email,phone,password_hash,
                is_verified,is_active,is_admin,role,created_at)
               VALUES (?,?,?,?,?,?,1,1,1,"superadmin",CURRENT_TIMESTAMP)''',
            (admin_no, 'ADMIN0001', 'System Administrator', 'admin@muss.co.ke',
             '+254700000000', generate_password_hash('Admin@MUSS2025'))
        )
        admin_id = c.lastrowid
        c.execute(
            "INSERT INTO savings_accounts (member_id,account_no,account_type) VALUES (?,?,?)",
            (admin_id, f"ACC{admin_no}", 'regular')
        )

    conn.commit()


init_db()

# --------------------------- SETTINGS HELPER ---------------------------

def get_setting(key, default=''):
    try:
        with db_conn() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row['value'] if row else default
    except Exception:
        return default


def get_all_settings():
    try:
        with db_conn() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            return {r['key']: r['value'] for r in rows}
    except Exception:
        return {}

# --------------------------- SMS MANAGER (Africa's Talking ? Production) ---------------------------

class SMSManager:
    """
    Production-grade Africa's Talking SMS wrapper.
    * Correct API endpoint + required Accept header for JSON responses
    * Sandbox vs live URL controlled by AT_USERNAME ('sandbox' triggers sandbox)
    * Full response logging with status codes and recipient statuses
    * Phone normalization handles 07xx, 254xx, +254xx, and 9-digit formats
    * Chunked message support (160 chars per SMS, auto-concatenate for longer)
    * Atomic DB log with log_id so update is always precise (no race condition)
    """

    # Africa's Talking messaging API base URLs
    AT_LIVE_URL    = "https://api.africastalking.com/version1/messaging"
    AT_SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"

    def _at_url(self):
        """Return sandbox URL when username is 'sandbox', else live URL."""
        if AT_USERNAME and AT_USERNAME.lower() == 'sandbox':
            return self.AT_SANDBOX_URL
        return self.AT_LIVE_URL

    # -- Phone normalisation ------------------------------------------
    @staticmethod
    def _clean_digits(phone: str) -> str:
        """Strip all non-digit characters and normalise to 9-digit core."""
        digits = re.sub(r'\D', '', str(phone or ''))
        # Strip country code prefix if present
        if digits.startswith('254') and len(digits) == 12:
            return digits[3:]   # 9-digit subscriber
        if digits.startswith('0') and len(digits) == 10:
            return digits[1:]   # strip leading 0
        if len(digits) == 9:
            return digits
        if len(digits) > 9:
            return digits[-9:]  # take last 9
        return digits

    def format_phone(self, phone: str) -> str:
        """E.164 format (+254XXXXXXXXX) - for Africa's Talking SMS."""
        core = self._clean_digits(phone)
        return '+254' + core if core else phone

    @staticmethod
    def mpesa_phone(phone: str) -> str:
        """Daraja format (254XXXXXXXXX, NO + prefix) - Safaricom rejects + sign."""
        digits = re.sub(r'\D', '', str(phone or ''))
        if digits.startswith('254') and len(digits) == 12:
            return digits           # already 254XXXXXXXXX
        if digits.startswith('0') and len(digits) == 10:
            return '254' + digits[1:]
        if len(digits) == 9:
            return '254' + digits
        if len(digits) > 9:
            return '254' + digits[-9:]
        return '254' + digits      # best-effort

    # -- Public interface ---------------------------------------------
    def send(self, phone: str, message: str) -> bool:
        formatted = self.format_phone(phone)
        log_id    = self._log(formatted, message)
        if get_setting('sms_enabled', '1') != '1':
            logger.info(f"[SMS DISABLED] To={formatted}: {message[:60]}")
            self._update_log(log_id, 'skipped', 'SMS notifications disabled in settings')
            return True
        return self._send_at(formatted, message, log_id)

    def bulk_send(self, phones: list, message: str) -> list:
        return [{'phone': p, 'ok': self.send(p, message)} for p in phones]

    # -- Internal -----------------------------------------------------
    def _send_at(self, phone: str, message: str, log_id: int) -> bool:
        if not AT_API_KEY or not AT_USERNAME:
            logger.warning(
                "Africa's Talking credentials missing (AT_API_KEY / AT_USERNAME). "
                "Set these env vars to enable live SMS."
            )
            self._update_log(log_id, 'skipped', 'AT credentials not configured')
            return True   # Treat as non-fatal so the rest of the flow continues

        # Build payload ? 'from' is optional on sandbox
        payload: dict = {
            'username': AT_USERNAME,
            'to':       phone,
            'message':  message[:918],  # AT max per request (6 ? 153 chars)
        }
        if AT_SHORT_CODE:
            payload['from'] = AT_SHORT_CODE

        try:
            resp = requests.post(
                self._at_url(),
                headers={
                    # CRITICAL: Accept must be application/json or AT returns XML
                    'Accept':       'application/json',
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'apiKey':       AT_API_KEY,
                },
                data=payload,
                timeout=20,
            )
            logger.info(f"AT SMS [U+2192] {phone} | HTTP {resp.status_code} | {resp.text[:200]}")

            if resp.status_code not in (200, 201):
                self._update_log(log_id, 'failed',
                                 f"HTTP {resp.status_code}: {resp.text[:300]}")
                return False

            try:
                body = resp.json()
            except ValueError:
                # Occasionally AT returns XML even with Accept:json on malformed request
                self._update_log(log_id, 'failed', f"Non-JSON response: {resp.text[:200]}")
                return False

            sms_data   = body.get('SMSMessageData', {})
            recipients = sms_data.get('Recipients', [])

            if not recipients:
                msg_txt = sms_data.get('Message', resp.text[:200])
                self._update_log(log_id, 'failed', msg_txt)
                logger.warning(f"AT SMS no recipients: {msg_txt}")
                return False

            # Check first recipient status
            first   = recipients[0]
            status  = first.get('status', '').lower()
            at_code = first.get('statusCode', '')

            if status in ('success', 'sent') or str(at_code) == '101':
                self._update_log(log_id, 'sent',
                                 f"AT messageId={first.get('messageId','?')} cost={first.get('cost','?')}")
                return True

            self._update_log(log_id, 'failed',
                             f"AT status={status} code={at_code} msg={first.get('statusMessage','')}")
            return False

        except requests.exceptions.Timeout:
            self._update_log(log_id, 'failed', 'Request timeout (20 s)')
            logger.error(f"AT SMS timeout [U+2192] {phone}")
            return False
        except requests.exceptions.ConnectionError as exc:
            self._update_log(log_id, 'failed', f'Connection error: {exc}')
            logger.error(f"AT SMS connection error: {exc}")
            return False
        except Exception as exc:
            self._update_log(log_id, 'failed', str(exc)[:300])
            logger.error(f"AT SMS unexpected error: {exc}", exc_info=True)
            return False

    # -- DB helpers ----------------------------------------------------
    def _log(self, phone: str, message: str) -> int:
        """Insert pending log row and return its row-id."""
        try:
            with db_conn() as conn:
                cur = conn.execute(
                    "INSERT INTO sms_logs (phone, message, status) VALUES (?, ?, 'pending')",
                    (phone, message)
                )
                conn.commit()
                return cur.lastrowid
        except Exception:
            return 0

    def _update_log(self, log_id: int, status: str, error: str = None):
        """Update log row by precise row-id ? no ORDER BY hack."""
        if not log_id:
            return
        try:
            with db_conn() as conn:
                conn.execute(
                    "UPDATE sms_logs SET status=?, error=? WHERE id=?",
                    (status, error, log_id)
                )
                conn.commit()
        except Exception:
            pass


sms = SMSManager()

# --------------------------- EMAIL MANAGER ---------------------------

class EmailManager:
    def send(self, to, subject, html_body, plain=None):
        if get_setting('email_enabled', '1') != '1':
            logger.info(f"[EMAIL DISABLED] {to}: {subject}")
            return True
        if not SMTP_EMAIL or not SMTP_PASSWORD:
            logger.warning("SMTP not configured [U+2014] email skipped")
            self._log(to, subject, 'skipped')
            return True
        try:
            msg = MIMEMultipart('alternative')
            msg['From']    = f"MUSS SACCO <{SMTP_EMAIL}>"
            msg['To']      = to
            msg['Subject'] = subject
            if plain:
                msg.attach(MIMEText(plain, 'plain'))
            msg.attach(MIMEText(html_body, 'html'))
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as srv:
                srv.ehlo()
                srv.starttls()
                srv.login(SMTP_EMAIL, SMTP_PASSWORD)
                srv.send_message(msg)
            self._log(to, subject, 'sent')
            return True
        except Exception as e:
            self._log(to, subject, 'failed', str(e))
            logger.error(f"Email error: {e}")
            return False

    def _log(self, to, subject, status, error=None):
        try:
            with db_conn() as conn:
                conn.execute(
                    "INSERT INTO email_logs (recipient, subject, status, error) VALUES (?,?,?,?)",
                    (to, subject, status, error)
                )
                conn.commit()
        except Exception:
            pass

    def make_html(self, title, body_html, cta_text=None, cta_url=None):
        cta = (
            f'<a href="{cta_url}" style="display:inline-block;margin-top:20px;'
            f'background:#1d4ed8;color:#fff;padding:12px 28px;border-radius:8px;'
            f'text-decoration:none;font-weight:600">{cta_text}</a>'
            if cta_text else ''
        )
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
body{{font-family:'Segoe UI',Arial,sans-serif;background:#f0f4ff;margin:0;padding:0}}
.wrap{{max-width:620px;margin:30px auto;background:#fff;border-radius:16px;overflow:hidden;
       box-shadow:0 4px 24px rgba(29,78,216,.12)}}
.header{{background:linear-gradient(135deg,#0a1628 0%,#1d4ed8 100%);padding:32px 40px;text-align:center}}
.header h1{{color:#fff;margin:0;font-size:24px;font-weight:700;letter-spacing:-0.5px}}
.header p{{color:#93c5fd;margin:6px 0 0;font-size:14px}}
.body{{padding:32px 40px}}
.body h2{{color:#0a1628;font-size:20px;margin:0 0 16px}}
.body p{{color:#374151;line-height:1.7;margin:0 0 12px}}
.info-box{{background:#eff6ff;border-left:4px solid #1d4ed8;padding:16px 20px;
           border-radius:0 8px 8px 0;margin:20px 0}}
.info-box p{{margin:4px 0;color:#1e40af;font-weight:500}}
.footer{{background:#f8fafc;padding:20px 40px;text-align:center;border-top:1px solid #e5e7eb}}
.footer p{{color:#6b7280;font-size:12px;margin:4px 0}}
</style></head><body>
<div class="wrap">
  <div class="header">
    <h1>? MUSS SACCO</h1>
    <p>Muchakos University Savings &amp; Credit Cooperative</p>
  </div>
  <div class="body"><h2>{title}</h2>{body_html}{cta}</div>
  <div class="footer">
    <p>MUSS SACCO | Machakos University, Kenya</p>
    <p>? +254 700 000 000 | [EMAIL] info@muss.co.ke</p>
    <p style="color:#9ca3af;font-size:11px">Automated message. Do not reply directly.</p>
  </div>
</div></body></html>"""


email_mgr = EmailManager()

# --------------------------- M-PESA STK PUSH ---------------------------

class MpesaManager:
    def get_token(self):
        if not MPESA_CONSUMER_KEY or not MPESA_CONSUMER_SECRET:
            return None
        try:
            import base64
            creds = base64.b64encode(
                f"{MPESA_CONSUMER_KEY}:{MPESA_CONSUMER_SECRET}".encode()
            ).decode()
            r = requests.get(
                MPESA_TOKEN_URL,
                headers={"Authorization": f"Basic {creds}"}, timeout=10
            )
            return r.json().get('access_token')
        except Exception as e:
            logger.error(f"MPesa token error: {e}")
            return None

    def stk_push(self, phone, amount, account_ref, description, member_id):
        token = self.get_token()
        if not token:
            return {'success': False, 'error': 'MPesa not configured'}
        try:
            import base64
            timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
            password  = base64.b64encode(
                f"{MPESA_SHORTCODE}{MPESA_PASSKEY}{timestamp}".encode()
            ).decode()
            # Daraja REQUIRES 254XXXXXXXXX format -- + prefix causes "Invalid PhoneNumber"
            formatted_phone = SMSManager.mpesa_phone(phone)
            payload = {
                "BusinessShortCode": MPESA_SHORTCODE,
                "Password":          password,
                "Timestamp":         timestamp,
                "TransactionType":   "CustomerPayBillOnline",
                "Amount":            int(amount),
                "PartyA":            formatted_phone,
                "PartyB":            MPESA_SHORTCODE,
                "PhoneNumber":       formatted_phone,
                "CallBackURL":       MPESA_CALLBACK_URL,
                "AccountReference":  account_ref,
                "TransactionDesc":   description,
            }
            r = requests.post(
                MPESA_STK_URL,
                headers={"Authorization": f"Bearer {token}",
                         "Content-Type": "application/json"},
                json=payload, timeout=30
            )
            result = r.json()
            if result.get('ResponseCode') == '0':
                with db_conn() as conn:
                    conn.execute(
                        '''INSERT INTO mpesa_requests
                           (checkout_id, merchant_request_id, member_id,
                            phone, amount, account_ref, status)
                           VALUES (?,?,?,?,?,?,"pending")''',
                        (result['CheckoutRequestID'], result['MerchantRequestID'],
                         member_id, formatted_phone, amount, account_ref)
                    )
                    conn.commit()
                return {
                    'success':     True,
                    'checkout_id': result['CheckoutRequestID'],
                    'message':     'STK push sent. Enter M-Pesa PIN on your phone.',
                }
            return {'success': False,
                    'error': result.get('errorMessage', 'STK push failed')}
        except Exception as e:
            logger.error(f"STK push error: {e}")
            return {'success': False, 'error': str(e)}


mpesa = MpesaManager()

# --------------------------- NOTIFICATION ENGINE ---------------------------

class Notifier:
    def notify(self, member_id, notif_type, data,
               send_sms_=True, send_email_=True):
        try:
            with db_conn() as conn:
                m = conn.execute(
                    "SELECT full_name, email, phone, member_no "
                    "FROM members WHERE member_id=?",
                    (member_id,)
                ).fetchone()
            if not m:
                return
            name = m['full_name'].split()[0]
            sms_msg, subj, html = self._build(notif_type, name, m['member_no'], data)

            if send_sms_ and m['phone'] and sms_msg:
                sms.send(m['phone'], sms_msg)
            if send_email_ and m['email'] and subj and html:
                email_mgr.send(m['email'], subj, html)

            titles = {
                'welcome':      'Welcome to MUSS SACCO! ?',
                'deposit':      'Deposit Confirmed [OK]',
                'withdrawal':   'Withdrawal Processed',
                'loan_applied': 'Loan Application Submitted',
                'loan_approved':'Loan Approved! ?',
                'loan_rejected':'Loan Application Update',
                'repayment':    'Loan Repayment Received',
                'otp':          'Security Code',
                'verified':     'Account Verified [OK]',
                'dividend':     'Dividend Credited [KES]',
            }
            with db_conn() as conn:
                conn.execute(
                    "INSERT INTO notifications "
                    "(member_id, type, title, message) VALUES (?,?,?,?)",
                    (member_id, notif_type,
                     titles.get(notif_type, 'Update'),
                     sms_msg or 'You have a new update.')
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Notifier error: {e}")

    def _build(self, t, name, member_no, d):
        amt  = d.get('amount', 0)
        bal  = d.get('balance', 0)
        ref  = d.get('ref', '')

        if t == 'welcome':
            s    = (f"MUSS SACCO: Welcome {name}! "
                    f"Member No: {member_no}. Start saving at muss.co.ke")
            subj = "Welcome to MUSS SACCO! ?"
            html = email_mgr.make_html(
                f"Welcome, {name}!",
                f"<p>Congratulations! Your MUSS SACCO account has been created.</p>"
                f'<div class="info-box">'
                f'<p>? Name: {d.get("full_name","")}</p>'
                f'<p>? Member No: <strong>{member_no}</strong></p>'
                f'<p>[EMAIL] Email: {d.get("email","")}</p></div>'
                f"<p>Your account is under review. We'll notify you once verified.</p>",
                "Login to Dashboard", "/login"
            )

        elif t == 'deposit':
            s    = (f"MUSS SACCO: KES {amt:,.0f} deposited. "
                    f"Ref: {ref}. New balance: KES {bal:,.0f}. Thank you!")
            subj = f"Deposit of KES {amt:,.0f} Confirmed [OK]"
            html = email_mgr.make_html(
                "Deposit Confirmed",
                f"<p>Dear {name}, your deposit has been successfully processed.</p>"
                f'<div class="info-box">'
                f'<p>[KES] Amount: <strong>KES {amt:,.2f}</strong></p>'
                f'<p>? Reference: {ref}</p>'
                f'<p>[CHT] New Balance: <strong>KES {bal:,.2f}</strong></p>'
                f'<p>? Date: {datetime.now().strftime("%d %b %Y %H:%M")}</p></div>',
                "View Account", "/savings"
            )

        elif t == 'loan_approved':
            lid  = d.get('loan_id', '')
            s    = (f"MUSS SACCO: APPROVED! Your loan of KES {amt:,.0f} "
                    f"(Ref: {lid}) is approved. Funds to be disbursed.")
            subj = f"Loan of KES {amt:,.0f} APPROVED! ?"
            html = email_mgr.make_html(
                "Loan Approved!",
                f"<p>Congratulations {name}! Your loan has been approved.</p>"
                f'<div class="info-box">'
                f'<p>? Loan ID: <strong>{lid}</strong></p>'
                f'<p>[KES] Amount: <strong>KES {amt:,.2f}</strong></p>'
                f'<p>? Approved: {datetime.now().strftime("%d %b %Y")}</p></div>'
                f"<p>Funds will be disbursed to your M-Pesa within 24 hours.</p>",
                "View Loan Details", "/loans"
            )

        elif t == 'loan_rejected':
            reason = d.get('reason', 'Does not meet criteria')
            s      = (f"MUSS SACCO: Loan of KES {amt:,.0f} not approved. "
                      f"Reason: {reason}. Visit branch for assistance.")
            subj   = "Loan Application Update"
            html   = email_mgr.make_html(
                "Loan Application Update",
                f"<p>Dear {name}, your loan application was not approved at this time.</p>"
                f'<div class="info-box">'
                f'<p>[ERROR] Reason: {reason}</p>'
                f'<p>[KES] Amount: KES {amt:,.2f}</p></div>'
                f"<p>You may reapply after 3 months or visit our offices.</p>",
                "Talk to Support", "/contact"
            )

        elif t == 'repayment':
            outstanding = d.get('outstanding', 0)
            s    = (f"MUSS SACCO: KES {amt:,.0f} repayment received. "
                    f"Outstanding: KES {outstanding:,.0f}. Keep it up!")
            subj = f"Loan Repayment of KES {amt:,.0f} Received"
            html = email_mgr.make_html(
                "Repayment Received",
                f"<p>Dear {name}, your loan repayment has been received. Thank you!</p>"
                f'<div class="info-box">'
                f'<p>? Amount Paid: <strong>KES {amt:,.2f}</strong></p>'
                f'<p>[CHT] Outstanding: KES {outstanding:,.2f}</p>'
                f'<p>? Date: {datetime.now().strftime("%d %b %Y %H:%M")}</p></div>',
                "View Loan", "/loans"
            )

        elif t == 'verified':
            s    = (f"MUSS SACCO: {name}, your account is VERIFIED! "
                    "All features are now unlocked. Welcome!")
            subj = "Account Verified [OK]"
            html = email_mgr.make_html(
                "Account Verified!",
                f"<p>Great news, {name}! Your MUSS SACCO account has been verified.</p>"
                f"<p>You can now access all features including loans.</p>",
                "Go to Dashboard", "/dashboard"
            )

        elif t == 'otp':
            otp_code = d.get('otp', '000000')
            s    = (f"MUSS SACCO: Your verification code is {otp_code}. "
                    "Valid 5 minutes. DO NOT share.")
            subj = "MUSS SACCO - Security Verification Code"
            html = email_mgr.make_html(
                "Security Verification",
                f"<p>Dear {name}, use the code below to complete your verification:</p>"
                f'<div style="background:#eff6ff;padding:24px;text-align:center;'
                f'border-radius:12px;margin:20px 0">'
                f'<span style="font-size:40px;font-weight:800;letter-spacing:12px;'
                f'color:#1d4ed8">{otp_code}</span></div>'
                f"<p>This code expires in <strong>5 minutes</strong>. "
                f"Never share it with anyone.</p>"
            )

        elif t == 'dividend':
            s    = (f"MUSS SACCO: {name}, KES {amt:,.0f} dividend credited! "
                    f"Period: {d.get('period','')}. Check dashboard.")
            subj = f"Dividend of KES {amt:,.0f} Credited [KES]"
            html = email_mgr.make_html(
                "Dividend Credited!",
                f"<p>Dear {name}, a dividend has been credited to your account.</p>"
                f'<div class="info-box">'
                f'<p>[KES] Amount: <strong>KES {amt:,.2f}</strong></p>'
                f'<p>? Period: {d.get("period","")}</p></div>',
                "View Account", "/savings"
            )

        else:
            s, subj, html = None, None, None

        return s, subj, html


notifier = Notifier()

# --------------------------- HELPERS ---------------------------

def allowed_file(filename):
    return ('.' in filename and
            filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS'])


def generate_member_no():
    with db_conn() as conn:
        last = conn.execute(
            "SELECT member_no FROM members "
            "WHERE member_no != 'MUSS000000' "
            "ORDER BY member_id DESC LIMIT 1"
        ).fetchone()
    if last:
        try:
            num = int(last['member_no'].replace('MUSS', '')) + 1
        except ValueError:
            num = 1
    else:
        num = 1
    return f"MUSS{str(num).zfill(6)}"


def generate_ref(prefix='TXN'):
    return f"{prefix}{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(100, 999)}"


def generate_otp():
    return ''.join(str(random.randint(0, 9)) for _ in range(6))


def store_otp(member_id, identifier, otp, purpose='password_reset'):
    exp = (datetime.now() + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
    with db_conn() as conn:
        conn.execute(
            "DELETE FROM otp_codes WHERE identifier=? AND purpose=?",
            (identifier, purpose)
        )
        conn.execute(
            "INSERT INTO otp_codes "
            "(member_id, identifier, otp_code, purpose, expires_at) "
            "VALUES (?,?,?,?,?)",
            (member_id, identifier, otp, purpose, exp)
        )
        conn.commit()


def verify_otp_code(identifier, otp, purpose='password_reset'):
    with db_conn() as conn:
        row = conn.execute(
            "SELECT id FROM otp_codes "
            "WHERE identifier=? AND otp_code=? AND purpose=? "
            "AND used=0 AND expires_at > datetime('now') LIMIT 1",
            (identifier, otp, purpose)
        ).fetchone()
        if row:
            conn.execute("UPDATE otp_codes SET used=1 WHERE id=?", (row['id'],))
            conn.commit()
    return row is not None


def calculate_emi(principal, annual_rate, months):
    if annual_rate == 0:
        return principal / months
    r = annual_rate / 100 / 12
    return principal * r * (1 + r) ** months / ((1 + r) ** months - 1)


def get_loan_eligibility(member_id):
    with db_conn() as conn:
        savings = (
            conn.execute(
                "SELECT SUM(balance) as s FROM savings_accounts "
                "WHERE member_id=? AND status='active'",
                (member_id,)
            ).fetchone()['s'] or 0
        )
        member = conn.execute(
            "SELECT monthly_income FROM members WHERE member_id=?",
            (member_id,)
        ).fetchone()
        income = member['monthly_income'] or 0
        outstanding = (
            conn.execute(
                "SELECT SUM(outstanding) as s FROM loans "
                "WHERE member_id=? AND status='active'",
                (member_id,)
            ).fetchone()['s'] or 0
        )

    multiplier  = float(get_setting('max_loan_multiplier', '3'))
    min_savings = float(get_setting('min_savings_for_loan', '1000'))
    max_by_sav  = savings * multiplier
    max_by_inc  = income * 6
    max_eligible = min(max_by_sav, max_by_inc) if income > 0 else max_by_sav
    available    = max(0, max_eligible - outstanding)

    return {
        'total_savings':      savings,
        'monthly_income':     income,
        'max_eligible':       max_eligible,
        'outstanding_loans':  outstanding,
        'available':          available,
        'qualifies':          savings >= min_savings,
        'min_savings_required': min_savings,
    }


def audit_log(actor_id, actor_name, action,
              entity=None, entity_id=None, details=None):
    try:
        with db_conn() as conn:
            conn.execute(
                "INSERT INTO audit_logs "
                "(actor_id, actor_name, action, entity, entity_id, details, ip_address) "
                "VALUES (?,?,?,?,?,?,?)",
                (actor_id, actor_name, action, entity,
                 str(entity_id) if entity_id else None,
                 json.dumps(details) if details else None,
                 request.remote_addr if request else None)
            )
            conn.commit()
    except Exception:
        pass

# --------------------------- DECORATORS ---------------------------

def login_required(f):
    @wraps(f)
    def decorated(*a, **kw):
        if 'member_id' not in session:
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('login', next=request.url))
        return f(*a, **kw)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*a, **kw):
        if 'member_id' not in session:
            return redirect(url_for('login'))
        if not session.get('is_admin'):
            flash('Admin access required.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*a, **kw)
    return decorated


def verified_required(f):
    @wraps(f)
    def decorated(*a, **kw):
        if 'member_id' not in session:
            return redirect(url_for('login'))
        with db_conn() as conn:
            m = conn.execute(
                "SELECT is_verified FROM members WHERE member_id=?",
                (session['member_id'],)
            ).fetchone()
        if m and not m['is_verified']:
            flash('Your account needs verification before accessing this feature.',
                  'warning')
            return redirect(url_for('dashboard'))
        return f(*a, **kw)
    return decorated

# -----------------------------------------------------------------
#                            ROUTES
# -----------------------------------------------------------------

@app.route('/')
def index():
    if 'member_id' in session:
        return redirect(url_for(
            'admin_dashboard' if session.get('is_admin') else 'dashboard'
        ))
    return render_template('index.html', settings=get_all_settings())


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'member_id' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password   = request.form.get('password', '')
        role       = request.form.get('role', 'member')

        try:
            with db_conn() as conn:
                if role == 'admin':
                    m = conn.execute(
                        "SELECT * FROM members "
                        "WHERE (email=? OR member_no=?) AND is_admin=1",
                        (identifier, identifier)
                    ).fetchone()
                else:
                    m = conn.execute(
                        "SELECT * FROM members "
                        "WHERE (email=? OR phone=? OR national_id=? OR member_no=?) "
                        "AND is_admin=0",
                        (identifier, identifier, identifier, identifier)
                    ).fetchone()
        except Exception as e:
            logger.error(f"Login DB error: {e}")
            flash('A database error occurred. Please try again.', 'danger')
            return render_template('login.html')

        if not m:
            flash('Account not found. Check your credentials.', 'danger')
            return render_template('login.html')

        # Account lock check
        if m['locked_until']:
            if datetime.now() < datetime.strptime(m['locked_until'],
                                                   '%Y-%m-%d %H:%M:%S'):
                flash(f'Account locked until {m["locked_until"]}.', 'danger')
                return render_template('login.html')

        if not check_password_hash(m['password_hash'], password):
            attempts  = (m['login_attempts'] or 0) + 1
            lock_time = None
            if attempts >= 5:
                lock_time = (datetime.now() + timedelta(minutes=15)).strftime(
                    '%Y-%m-%d %H:%M:%S'
                )
                flash('Too many failed attempts. Account locked for 15 minutes.',
                      'danger')
            else:
                flash(f'Invalid password. {5 - attempts} attempts remaining.',
                      'danger')
            try:
                with db_conn() as conn:
                    conn.execute(
                        "UPDATE members SET login_attempts=?, locked_until=? "
                        "WHERE member_id=?",
                        (attempts, lock_time, m['member_id'])
                    )
                    conn.commit()
            except Exception:
                pass
            return render_template('login.html')

        if not m['is_active']:
            flash('Your account is deactivated. Contact support.', 'danger')
            return render_template('login.html')

        # 2FA
        if m['two_fa_enabled']:
            otp = generate_otp()
            store_otp(m['member_id'], m['email'], otp, '2fa')
            notifier.notify(m['member_id'], 'otp', {'otp': otp})
            session['2fa_member_id']  = m['member_id']
            session['2fa_identifier'] = m['email']
            return redirect(url_for('verify_2fa'))

        # Success
        try:
            with db_conn() as conn:
                conn.execute(
                    "UPDATE members SET last_login=CURRENT_TIMESTAMP, "
                    "login_attempts=0, locked_until=NULL WHERE member_id=?",
                    (m['member_id'],)
                )
                conn.commit()
        except Exception:
            pass

        session.permanent       = True
        session['member_id']    = m['member_id']
        session['full_name']    = m['full_name']
        session['member_no']    = m['member_no']
        session['email']        = m['email']
        session['is_admin']     = bool(m['is_admin'])
        session['is_verified']  = bool(m['is_verified'])
        session['role']         = m['role']

        audit_log(m['member_id'], m['full_name'], 'LOGIN')
        flash(f"Welcome back, {m['full_name'].split()[0]}! ?", 'success')
        nxt = request.args.get('next')
        return redirect(nxt if nxt else url_for(
            'admin_dashboard' if m['is_admin'] else 'dashboard'
        ))

    return render_template('login.html')


@app.route('/2fa', methods=['GET', 'POST'])
def verify_2fa():
    if '2fa_member_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        otp   = request.form.get('otp', '').strip()
        mid   = session['2fa_member_id']
        ident = session['2fa_identifier']
        if verify_otp_code(ident, otp, '2fa'):
            try:
                with db_conn() as conn:
                    m = conn.execute(
                        "SELECT * FROM members WHERE member_id=?", (mid,)
                    ).fetchone()
                    conn.execute(
                        "UPDATE members SET last_login=CURRENT_TIMESTAMP, "
                        "login_attempts=0 WHERE member_id=?",
                        (mid,)
                    )
                    conn.commit()
            except Exception as e:
                logger.error(f"2FA DB error: {e}")
                flash('Database error during verification.', 'danger')
                return render_template('verify_2fa.html')

            session.pop('2fa_member_id',  None)
            session.pop('2fa_identifier', None)
            session['member_id']   = m['member_id']
            session['full_name']   = m['full_name']
            session['member_no']   = m['member_no']
            session['email']       = m['email']
            session['is_admin']    = bool(m['is_admin'])
            session['is_verified'] = bool(m['is_verified'])
            session['role']        = m['role']
            flash('2FA verified. Welcome!', 'success')
            return redirect(url_for(
                'admin_dashboard' if m['is_admin'] else 'dashboard'
            ))
        flash('Invalid or expired code. Try again.', 'danger')
    return render_template('verify_2fa.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if get_setting('registration_open', '1') != '1':
        flash('Registration is currently closed.', 'warning')
        return redirect(url_for('index'))

    if request.method == 'POST':
        data = {
            'full_name':        request.form.get('full_name', '').strip(),
            'national_id':      request.form.get('national_id', '').strip(),
            'email':            request.form.get('email', '').strip().lower(),
            'google_email':     request.form.get('google_email', '').strip().lower(),
            'phone':            request.form.get('phone', '').strip(),
            'alt_phone':        request.form.get('alt_phone', '').strip(),
            'date_of_birth':    request.form.get('dob', ''),
            'gender':           request.form.get('gender', ''),
            'county':           request.form.get('county', ''),
            'sub_county':       request.form.get('sub_county', ''),
            'address':          request.form.get('address', ''),
            'occupation':       request.form.get('occupation', ''),
            'employer':         request.form.get('employer', ''),
            'monthly_income':   float(request.form.get('monthly_income', 0) or 0),
            'next_of_kin_name': request.form.get('kin_name', ''),
            'next_of_kin_phone':request.form.get('kin_phone', ''),
            'next_of_kin_rel':  request.form.get('kin_rel', ''),
            'password':         request.form.get('password', ''),
            'confirm':          request.form.get('confirm_password', ''),
            'terms':            request.form.get('terms'),
        }

        errors = []
        if not data['full_name'] or len(data['full_name']) < 3:
            errors.append('Full name must be at least 3 characters.')
        if not data['national_id'] or len(data['national_id']) < 7:
            errors.append('Valid National ID required.')
        if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', data['email']):
            errors.append('Valid email address required.')
        # Accept common Kenyan formats: +2547XXXXXXXX, 07XXXXXXXX or 2547XXXXXXXX (digits)
        # This accepts either a leading +254 or a leading 0 followed by 9 digits.
        if not re.match(r'^(\+?254|0)\d{9}$', data['phone']):
            errors.append('Valid Kenyan phone number required (e.g. 0712345678).')
        if len(data['password']) < 8:
            errors.append('Password must be at least 8 characters.')
        if data['password'] != data['confirm']:
            errors.append('Passwords do not match.')
        if not data['terms']:
            errors.append('You must accept the Terms & Conditions.')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('register.html', form=data)

        try:
            with db_conn() as conn:
                existing = conn.execute(
                    "SELECT member_id FROM members "
                    "WHERE national_id=? OR email=? OR phone=?",
                    (data['national_id'], data['email'], data['phone'])
                ).fetchone()
                if existing:
                    flash('An account with this National ID, email, or phone '
                          'already exists.', 'danger')
                    return render_template('register.html', form=data)

                member_no = generate_member_no()
                acct_no   = f"ACC{member_no}"

                conn.execute(
                    '''INSERT INTO members
                       (member_no, national_id, full_name, email, google_email,
                        phone, alt_phone, password_hash, date_of_birth, gender,
                        county, sub_county, address, occupation, employer,
                        monthly_income, next_of_kin_name, next_of_kin_phone,
                        next_of_kin_rel)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (member_no, data['national_id'], data['full_name'],
                     data['email'], data['google_email'], data['phone'],
                     data['alt_phone'], generate_password_hash(data['password']),
                     data['date_of_birth'], data['gender'], data['county'],
                     data['sub_county'], data['address'], data['occupation'],
                     data['employer'], data['monthly_income'],
                     data['next_of_kin_name'], data['next_of_kin_phone'],
                     data['next_of_kin_rel'])
                )
                mid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                conn.execute(
                    "INSERT INTO savings_accounts "
                    "(member_id, account_no, account_type, interest_rate) "
                    "VALUES (?,?,?,?)",
                    (mid, acct_no, 'regular',
                     float(get_setting('savings_interest_rate', '5')))
                )
                conn.commit()

            notifier.notify(mid, 'welcome', {
                'full_name': data['full_name'], 'email': data['email']
            })
            audit_log(mid, data['full_name'], 'REGISTER', 'member', mid)
            flash(
                f'Registration successful! Your Member Number is '
                f'<strong>{member_no}</strong>. '
                f'An admin will verify your account soon.',
                'success'
            )
            return redirect(url_for('login'))

        except Exception as e:
            logger.error(f"Registration error: {e}")
            flash(f'Registration failed: {str(e)}', 'danger')

    return render_template('register.html', form={})


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    return render_template('forgot_password.html')


@app.route('/api/otp/request', methods=['POST'])
def otp_request():
    data       = request.get_json()
    identifier = data.get('identifier', '').strip()
    if not identifier:
        return jsonify({'error': 'Email or phone required'}), 400
    try:
        with db_conn() as conn:
            m = conn.execute(
                "SELECT member_id, full_name, email, phone FROM members "
                "WHERE email=? OR phone=?",
                (identifier, identifier)
            ).fetchone()
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    if not m:
        return jsonify({'error': 'No account found with this email or phone'}), 404

    otp = generate_otp()
    store_otp(m['member_id'], identifier, otp, 'password_reset')
    notifier.notify(m['member_id'], 'otp', {'otp': otp})
    session['reset_id']    = m['member_id']
    session['reset_ident'] = identifier
    return jsonify({'success': True,
                    'via': 'email' if '@' in identifier else 'sms'})


@app.route('/api/otp/verify', methods=['POST'])
def otp_verify():
    data       = request.get_json()
    identifier = data.get('identifier', '')
    otp        = data.get('otp', '')
    if verify_otp_code(identifier, otp, 'password_reset'):
        session['reset_verified'] = True
        return jsonify({'success': True})
    return jsonify({'error': 'Invalid or expired code'}), 400


@app.route('/api/password/reset', methods=['POST'])
def password_reset():
    if not session.get('reset_verified'):
        return jsonify({'error': 'Verification required'}), 401
    data   = request.get_json()
    new_pw = data.get('password', '')
    if len(new_pw) < 8:
        return jsonify({'error': 'Password too short'}), 400
    mid = session.get('reset_id')
    try:
        with db_conn() as conn:
            conn.execute(
                "UPDATE members SET password_hash=? WHERE member_id=?",
                (generate_password_hash(new_pw), mid)
            )
            conn.commit()
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    for k in ['reset_id', 'reset_ident', 'reset_verified']:
        session.pop(k, None)
    return jsonify({'success': True})


@app.route('/logout')
def logout():
    mid  = session.get('member_id')
    name = session.get('full_name', 'User')
    if mid:
        audit_log(mid, name, 'LOGOUT')
    session.clear()
    flash('You have been logged out securely.', 'info')
    return redirect(url_for('index'))

# --------------- MEMBER ROUTES ---------------

@app.route('/dashboard')
@login_required
def dashboard():
    mid = session['member_id']
    try:
        with db_conn() as conn:
            member   = conn.execute(
                "SELECT * FROM members WHERE member_id=?", (mid,)
            ).fetchone()
            savings  = conn.execute(
                "SELECT * FROM savings_accounts WHERE member_id=? AND status='active'",
                (mid,)
            ).fetchall()
            total_s  = sum(a['balance'] for a in savings)
            active_l = conn.execute(
                """SELECT l.*, la.purpose, lp.name as product_name
                   FROM loans l
                   JOIN loan_applications la ON l.application_no=la.application_no
                   JOIN loan_products lp ON la.product_id=lp.product_id
                   WHERE l.member_id=? AND l.status='active'""",
                (mid,)
            ).fetchall()
            total_l  = sum(l['outstanding'] for l in active_l)
            recent   = conn.execute(
                "SELECT * FROM transactions WHERE member_id=? "
                "ORDER BY created_at DESC LIMIT 8",
                (mid,)
            ).fetchall()
            notifs   = conn.execute(
                "SELECT * FROM notifications WHERE member_id=? "
                "ORDER BY created_at DESC LIMIT 6",
                (mid,)
            ).fetchall()
            unread   = conn.execute(
                "SELECT COUNT(*) FROM notifications "
                "WHERE member_id=? AND is_read=0",
                (mid,)
            ).fetchone()[0]
            pending_loans = conn.execute(
                "SELECT * FROM loan_applications WHERE member_id=? AND status='pending'",
                (mid,)
            ).fetchall()
    except Exception as e:
        logger.error(f"Dashboard error: {e}")
        flash('Error loading dashboard data.', 'danger')
        return render_template('member/dashboard.html',
                               member=None, savings=[], total_savings=0,
                               active_loans=[], total_loans=0, recent=[],
                               notifications=[], unread_count=0,
                               pending_loans=[], eligibility={}, settings={})

    eligibility = get_loan_eligibility(mid)
    return render_template(
        'member/dashboard.html',
        member=member, savings=savings, total_savings=total_s,
        active_loans=active_l, total_loans=total_l, recent=recent,
        notifications=notifs, unread_count=unread,
        pending_loans=pending_loans, eligibility=eligibility,
        settings=get_all_settings()
    )


@app.route('/savings')
@login_required
def savings():
    mid = session['member_id']
    with db_conn() as conn:
        accounts = conn.execute(
            "SELECT * FROM savings_accounts WHERE member_id=?", (mid,)
        ).fetchall()
        txns = conn.execute(
            """SELECT t.*, sa.account_type FROM transactions t
               JOIN savings_accounts sa ON t.account_id=sa.account_id
               WHERE t.member_id=? ORDER BY t.created_at DESC LIMIT 50""",
            (mid,)
        ).fetchall()
    return render_template('member/savings.html',
                           accounts=accounts, transactions=txns,
                           settings=get_all_settings())


@app.route('/deposit', methods=['GET', 'POST'])
@login_required
def deposit():
    mid = session['member_id']
    if request.method == 'POST':
        try:
            amount     = float(request.form.get('amount', 0))
            method     = request.form.get('payment_method', 'mpesa')
            mpesa_code = request.form.get('mpesa_code', '').strip().upper()
            desc       = request.form.get('description', 'Savings deposit')
            acct_type  = request.form.get('account_type', 'regular')

            if amount < 100:
                flash('Minimum deposit is KES 100.', 'danger')
                return redirect(url_for('savings'))

            with db_conn() as conn:
                acct = conn.execute(
                    "SELECT * FROM savings_accounts "
                    "WHERE member_id=? AND account_type=? AND status='active'",
                    (mid, acct_type)
                ).fetchone()
                if not acct:
                    flash('Account not found.', 'danger')
                    return redirect(url_for('savings'))

                ref     = generate_ref('DEP')
                new_bal = acct['balance'] + amount

                conn.execute(
                    """INSERT INTO transactions
                       (txn_ref, member_id, account_id, transaction_type, amount,
                        balance_after, payment_method, mpesa_code, status, description)
                       VALUES (?,?,?,'deposit',?,?,?,?,'completed',?)""",
                    (ref, mid, acct['account_id'], amount, new_bal,
                     method, mpesa_code, desc)
                )
                conn.execute(
                    "UPDATE savings_accounts SET balance=? WHERE account_id=?",
                    (new_bal, acct['account_id'])
                )
                conn.commit()

            notifier.notify(mid, 'deposit',
                            {'amount': amount, 'balance': new_bal, 'ref': ref})
            audit_log(mid, session['full_name'], 'DEPOSIT', 'transaction', ref,
                      {'amount': amount, 'method': method})
            flash(f'[OK] KES {amount:,.2f} deposited successfully! Reference: {ref}',
                  'success')

        except Exception as e:
            logger.error(f"Deposit error: {e}")
            flash(f'Deposit failed: {str(e)}', 'danger')

    return redirect(url_for('savings'))


@app.route('/api/mpesa/stk', methods=['POST'])
@login_required
def mpesa_stk():
    data = request.get_json()
    mid  = session['member_id']
    with db_conn() as conn:
        m = conn.execute(
            "SELECT phone, member_no FROM members WHERE member_id=?", (mid,)
        ).fetchone()
    phone   = data.get('phone', m['phone'])
    amount  = float(data.get('amount', 0))
    purpose = data.get('purpose', 'deposit')
    result  = mpesa.stk_push(
        phone, amount, m['member_no'],
        f'MUSS-{purpose.upper()}', mid
    )
    return jsonify(result)


@app.route('/mpesa/callback', methods=['POST'])
def mpesa_callback():
    data = request.get_json()
    try:
        body        = data.get('Body', {}).get('stkCallback', {})
        checkout_id = body.get('CheckoutRequestID')
        result_code = str(body.get('ResultCode', ''))
        result_desc = body.get('ResultDesc', '')

        with db_conn() as conn:
            req = conn.execute(
                "SELECT * FROM mpesa_requests WHERE checkout_id=?",
                (checkout_id,)
            ).fetchone()
            if not req:
                return jsonify({'ResultCode': 0})

            if result_code == '0':
                items = {
                    i['Name']: i['Value']
                    for i in body.get('CallbackMetadata', {}).get('Item', [])
                }
                mpesa_code = items.get('MpesaReceiptNumber', '')
                amount     = float(items.get('Amount', req['amount']))

                conn.execute(
                    "UPDATE mpesa_requests SET status='completed', mpesa_code=?, "
                    "result_code=?, result_desc=?, completed_at=CURRENT_TIMESTAMP "
                    "WHERE checkout_id=?",
                    (mpesa_code, result_code, result_desc, checkout_id)
                )
                acct = conn.execute(
                    "SELECT * FROM savings_accounts "
                    "WHERE member_id=? AND account_type='regular'",
                    (req['member_id'],)
                ).fetchone()
                if acct:
                    ref     = generate_ref('MPE')
                    new_bal = acct['balance'] + amount
                    conn.execute(
                        """INSERT INTO transactions
                           (txn_ref, member_id, account_id, transaction_type, amount,
                            balance_after, payment_method, mpesa_code, status, description)
                           VALUES (?,?,?,'deposit',?,?,'mpesa',?,'completed',
                                   'M-Pesa STK deposit')""",
                        (ref, req['member_id'], acct['account_id'],
                         amount, new_bal, mpesa_code)
                    )
                    conn.execute(
                        "UPDATE savings_accounts SET balance=? WHERE account_id=?",
                        (new_bal, acct['account_id'])
                    )
                    notifier.notify(req['member_id'], 'deposit',
                                    {'amount': amount, 'balance': new_bal,
                                     'ref': mpesa_code})
            else:
                conn.execute(
                    "UPDATE mpesa_requests SET status='failed', "
                    "result_code=?, result_desc=? WHERE checkout_id=?",
                    (result_code, result_desc, checkout_id)
                )
            conn.commit()
    except Exception as e:
        logger.error(f"MPesa callback error: {e}")
    return jsonify({'ResultCode': 0, 'ResultDesc': 'Success'})


@app.route('/loans')
@login_required
def loans():
    mid = session['member_id']
    with db_conn() as conn:
        active = conn.execute(
            """SELECT l.*, la.purpose, lp.name as product_name
               FROM loans l
               JOIN loan_applications la ON l.application_no=la.application_no
               JOIN loan_products lp ON la.product_id=lp.product_id
               WHERE l.member_id=? ORDER BY l.created_at DESC""",
            (mid,)
        ).fetchall()
        history = conn.execute(
            """SELECT la.*, lp.name as product_name
               FROM loan_applications la
               JOIN loan_products lp ON la.product_id=lp.product_id
               WHERE la.member_id=? ORDER BY la.applied_date DESC LIMIT 20""",
            (mid,)
        ).fetchall()
        products = conn.execute(
            "SELECT * FROM loan_products WHERE is_active=1"
        ).fetchall()
        repayments = conn.execute(
            """SELECT r.*, l.application_no FROM loan_repayments r
               JOIN loans l ON r.loan_id=l.loan_id
               WHERE r.member_id=? ORDER BY r.payment_date DESC LIMIT 20""",
            (mid,)
        ).fetchall()
    eligibility = get_loan_eligibility(mid)
    return render_template('member/loans.html', active_loans=active,
                           loan_history=history, products=products,
                           eligibility=eligibility, repayments=repayments)


@app.route('/apply-loan', methods=['GET', 'POST'])
@login_required
@verified_required
def apply_loan():
    mid = session['member_id']
    if request.method == 'POST':
        try:
            product_id = int(request.form.get('product_id'))
            amount     = float(request.form.get('amount'))
            term       = int(request.form.get('term_months'))
            purpose    = request.form.get('purpose', '')
            collateral = request.form.get('collateral', '')

            eligibility = get_loan_eligibility(mid)
            if not eligibility['qualifies']:
                flash(f'You need at least KES '
                      f'{eligibility["min_savings_required"]:,.0f} in savings.',
                      'danger')
                return redirect(url_for('loans'))
            if amount > eligibility['available']:
                flash(f'Amount exceeds your eligible limit of KES '
                      f'{eligibility["available"]:,.0f}.', 'danger')
                return redirect(url_for('loans'))

            with db_conn() as conn:
                product = conn.execute(
                    "SELECT * FROM loan_products WHERE product_id=?",
                    (product_id,)
                ).fetchone()
                if not product:
                    flash('Invalid loan product.', 'danger')
                    return redirect(url_for('loans'))
                pending = conn.execute(
                    "SELECT loan_id FROM loan_applications "
                    "WHERE member_id=? AND status='pending'",
                    (mid,)
                ).fetchone()
                if pending:
                    flash('You already have a pending loan application.', 'warning')
                    return redirect(url_for('loans'))

                app_no = generate_ref('LN')
                conn.execute(
                    """INSERT INTO loan_applications
                       (application_no, member_id, product_id, amount_requested,
                        term_months, purpose, collateral)
                       VALUES (?,?,?,?,?,?,?)""",
                    (app_no, mid, product_id, amount, term, purpose, collateral)
                )
                conn.commit()

            notifier.notify(mid, 'loan_applied', {'amount': amount, 'ref': app_no})
            audit_log(mid, session['full_name'], 'LOAN_APPLICATION',
                      'loan_application', app_no)
            flash(f'[OK] Loan application submitted! Reference: {app_no}. '
                  f"We'll notify you once reviewed.", 'success')
            return redirect(url_for('loans'))

        except Exception as e:
            logger.error(f"Apply loan error: {e}")
            flash(f'Application failed: {str(e)}', 'danger')

    with db_conn() as conn:
        products = conn.execute(
            "SELECT * FROM loan_products WHERE is_active=1"
        ).fetchall()
    eligibility = get_loan_eligibility(mid)
    return render_template('member/apply_loan.html',
                           products=products, eligibility=eligibility)


@app.route('/api/loan/calculate', methods=['POST'])
@login_required
def calculate_loan():
    data         = request.get_json()
    principal    = float(data.get('amount', 0))
    rate         = float(data.get('rate', 12))
    months       = int(data.get('months', 12))
    proc_fee_pct = float(data.get('processing_fee_pct', 1))

    if principal <= 0 or months <= 0:
        return jsonify({'error': 'Invalid input'}), 400

    emi          = calculate_emi(principal, rate, months)
    total        = emi * months
    total_int    = total - principal
    proc_fee     = principal * proc_fee_pct / 100
    disburse     = principal - proc_fee
    schedule     = []
    balance      = principal
    monthly_rate = rate / 100 / 12

    for i in range(1, months + 1):
        interest = balance * monthly_rate
        prin_pay = emi - interest
        balance  = max(0, balance - prin_pay)
        due_date = (datetime.now() + timedelta(days=30 * i)).strftime('%d %b %Y')
        schedule.append({
            'month':     i,
            'payment':   round(emi, 2),
            'principal': round(prin_pay, 2),
            'interest':  round(interest, 2),
            'balance':   round(balance, 2),
            'due_date':  due_date,
        })

    return jsonify({
        'emi':            round(emi, 2),
        'total':          round(total, 2),
        'total_interest': round(total_int, 2),
        'processing_fee': round(proc_fee, 2),
        'disbursement':   round(disburse, 2),
        'schedule':       schedule,
    })


@app.route('/loan/<int:loan_id>/repay', methods=['POST'])
@login_required
def repay_loan(loan_id):
    mid    = session['member_id']
    amount = float(request.form.get('amount', 0))
    method = request.form.get('method', 'mpesa')
    mcode  = request.form.get('mpesa_code', '').strip().upper()

    try:
        with db_conn() as conn:
            loan = conn.execute(
                "SELECT * FROM loans WHERE loan_id=? AND member_id=?",
                (loan_id, mid)
            ).fetchone()
            if not loan:
                flash('Loan not found.', 'danger')
                return redirect(url_for('loans'))

            if amount > loan['outstanding']:
                amount = loan['outstanding']

            monthly_rate   = loan['interest_rate'] / 100 / 12
            interest_paid  = loan['outstanding'] * monthly_rate
            principal_paid = amount - interest_paid
            new_outstanding = max(0, loan['outstanding'] - amount)
            new_paid        = loan['amount_paid'] + amount
            status          = 'completed' if new_outstanding <= 0 else 'active'
            ref             = generate_ref('RPY')

            conn.execute(
                """INSERT INTO loan_repayments
                   (repayment_ref, loan_id, member_id, amount, principal_paid,
                    interest_paid, balance_after, payment_method, mpesa_code)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (ref, loan_id, mid, amount, principal_paid, interest_paid,
                 new_outstanding, method, mcode)
            )
            conn.execute(
                "UPDATE loans SET amount_paid=?, outstanding=?, status=? "
                "WHERE loan_id=?",
                (new_paid, new_outstanding, status, loan_id)
            )
            if new_outstanding > 0:
                next_date = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
                conn.execute(
                    "UPDATE loans SET next_payment_date=? WHERE loan_id=?",
                    (next_date, loan_id)
                )
            conn.commit()

        msg = ('? Loan fully repaid! Congratulations!'
               if new_outstanding <= 0
               else f'[OK] KES {amount:,.2f} repayment received. '
                    f'Outstanding: KES {new_outstanding:,.2f}')

        notifier.notify(mid, 'repayment',
                        {'amount': amount, 'outstanding': new_outstanding})
        audit_log(mid, session['full_name'], 'LOAN_REPAYMENT', 'loan', loan_id,
                  {'amount': amount, 'ref': ref})
        flash(msg, 'success')

    except Exception as e:
        logger.error(f"Repayment error: {e}")
        flash(f'Repayment failed: {str(e)}', 'danger')

    return redirect(url_for('loans'))


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    mid = session['member_id']
    if request.method == 'POST':
        action = request.form.get('action', 'personal')
        try:
            with db_conn() as conn:
                if action == 'personal':
                    conn.execute(
                        """UPDATE members SET
                           full_name=?, phone=?, alt_phone=?, date_of_birth=?,
                           gender=?, county=?, sub_county=?, address=?,
                           occupation=?, employer=?, monthly_income=?,
                           google_email=?, next_of_kin_name=?,
                           next_of_kin_phone=?, next_of_kin_rel=?,
                           updated_at=CURRENT_TIMESTAMP
                           WHERE member_id=?""",
                        (request.form.get('full_name'),
                         request.form.get('phone'),
                         request.form.get('alt_phone'),
                         request.form.get('dob'),
                         request.form.get('gender'),
                         request.form.get('county'),
                         request.form.get('sub_county'),
                         request.form.get('address'),
                         request.form.get('occupation'),
                         request.form.get('employer'),
                         float(request.form.get('monthly_income') or 0),
                         request.form.get('google_email'),
                         request.form.get('kin_name'),
                         request.form.get('kin_phone'),
                         request.form.get('kin_rel'), mid)
                    )
                    flash('Profile updated successfully!', 'success')

                elif action == 'password':
                    old_pw = request.form.get('current_password')
                    new_pw = request.form.get('new_password')
                    conf   = request.form.get('confirm_password')
                    m = conn.execute(
                        "SELECT password_hash FROM members WHERE member_id=?",
                        (mid,)
                    ).fetchone()
                    if not check_password_hash(m['password_hash'], old_pw):
                        flash('Current password is incorrect.', 'danger')
                    elif new_pw != conf:
                        flash('New passwords do not match.', 'danger')
                    elif len(new_pw) < 8:
                        flash('Password must be at least 8 characters.', 'danger')
                    else:
                        conn.execute(
                            "UPDATE members SET password_hash=? WHERE member_id=?",
                            (generate_password_hash(new_pw), mid)
                        )
                        flash('Password changed successfully!', 'success')
                        audit_log(mid, session['full_name'], 'PASSWORD_CHANGE')

                elif action == 'photo':
                    if 'photo' in request.files:
                        f = request.files['photo']
                        if f and allowed_file(f.filename):
                            os.makedirs('static/uploads', exist_ok=True)
                            ext      = f.filename.rsplit('.', 1)[1].lower()
                            filename = f"profile_{mid}_{secrets.token_hex(8)}.{ext}"
                            f.save(f"static/uploads/{filename}")
                            conn.execute(
                                "UPDATE members SET profile_photo=? WHERE member_id=?",
                                (filename, mid)
                            )
                            flash('Profile photo updated!', 'success')

                elif action == '2fa':
                    enable = request.form.get('enable_2fa') == 'on'
                    conn.execute(
                        "UPDATE members SET two_fa_enabled=? WHERE member_id=?",
                        (int(enable), mid)
                    )
                    flash(f'2FA {"enabled" if enable else "disabled"} successfully!',
                          'success')

                conn.commit()

        except Exception as e:
            logger.error(f"Profile update error: {e}")
            flash(f'Update failed: {str(e)}', 'danger')

    with db_conn() as conn:
        member        = conn.execute(
            "SELECT * FROM members WHERE member_id=?", (mid,)
        ).fetchone()
        beneficiaries = conn.execute(
            "SELECT * FROM beneficiaries WHERE member_id=?", (mid,)
        ).fetchall()
    return render_template('member/profile.html',
                           member=member, beneficiaries=beneficiaries)


@app.route('/beneficiary/add', methods=['POST'])
@login_required
def add_beneficiary():
    mid = session['member_id']
    try:
        with db_conn() as conn:
            conn.execute(
                "INSERT INTO beneficiaries "
                "(member_id, full_name, relationship, national_id, phone, percentage) "
                "VALUES (?,?,?,?,?,?)",
                (mid, request.form.get('full_name'),
                 request.form.get('relationship'),
                 request.form.get('national_id'),
                 request.form.get('phone'),
                 int(request.form.get('percentage', 100)))
            )
            conn.commit()
        flash('Beneficiary added!', 'success')
    except Exception as e:
        flash(f'Failed to add beneficiary: {str(e)}', 'danger')
    return redirect(url_for('profile'))


@app.route('/statements')
@login_required
def statements():
    mid       = session['member_id']
    from_date = request.args.get(
        'from', (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
    )
    to_date   = request.args.get('to', datetime.now().strftime('%Y-%m-%d'))
    txn_type  = request.args.get('type', 'all')

    q      = """SELECT t.*, sa.account_type FROM transactions t
                JOIN savings_accounts sa ON t.account_id=sa.account_id
                WHERE t.member_id=? AND DATE(t.created_at) BETWEEN ? AND ?"""
    params = [mid, from_date, to_date]
    if txn_type != 'all':
        q += " AND t.transaction_type=?"
        params.append(txn_type)
    q += " ORDER BY t.created_at DESC"

    with db_conn() as conn:
        txns    = conn.execute(q, params).fetchall()
        summary = conn.execute(
            """SELECT
               SUM(CASE WHEN transaction_type='deposit' THEN amount ELSE 0 END) as total_in,
               SUM(CASE WHEN transaction_type='withdrawal' THEN amount ELSE 0 END) as total_out,
               COUNT(*) as count
               FROM transactions
               WHERE member_id=? AND DATE(created_at) BETWEEN ? AND ?""",
            (mid, from_date, to_date)
        ).fetchone()
        member   = conn.execute(
            "SELECT * FROM members WHERE member_id=?", (mid,)
        ).fetchone()
        accounts = conn.execute(
            "SELECT * FROM savings_accounts WHERE member_id=?", (mid,)
        ).fetchall()

    return render_template('member/statements.html',
                           transactions=txns, summary=summary,
                           member=member, accounts=accounts,
                           from_date=from_date, to_date=to_date,
                           txn_type=txn_type)


@app.route('/statements/download')
@login_required
def download_statement():
    mid       = session['member_id']
    from_date = request.args.get(
        'from', (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
    )
    to_date   = request.args.get('to', datetime.now().strftime('%Y-%m-%d'))

    with db_conn() as conn:
        member = conn.execute(
            "SELECT * FROM members WHERE member_id=?", (mid,)
        ).fetchone()
        txns   = conn.execute(
            """SELECT t.*, sa.account_type FROM transactions t
               JOIN savings_accounts sa ON t.account_id=sa.account_id
               WHERE t.member_id=? AND DATE(t.created_at) BETWEEN ? AND ?
               ORDER BY t.created_at DESC""",
            (mid, from_date, to_date)
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['MUSS SACCO - Account Statement'])
    writer.writerow([f'Member: {member["full_name"]} | No: {member["member_no"]}'])
    writer.writerow([f'Period: {from_date} to {to_date}'])
    writer.writerow([])
    writer.writerow(['Date', 'Reference', 'Description', 'Type',
                     'Amount', 'Balance', 'Method', 'Status'])
    for t in txns:
        writer.writerow([
            t['created_at'], t['txn_ref'], t['description'],
            t['transaction_type'].upper(), f"KES {t['amount']:,.2f}",
            f"KES {t['balance_after']:,.2f}", t['payment_method'], t['status']
        ])
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode()),
        mimetype='text/csv', as_attachment=True,
        download_name=f"MUSS_Statement_{member['member_no']}_{from_date}.csv"
    )


@app.route('/notifications')
@login_required
def notifications():
    mid = session['member_id']
    with db_conn() as conn:
        notifs = conn.execute(
            "SELECT * FROM notifications WHERE member_id=? "
            "ORDER BY created_at DESC LIMIT 50",
            (mid,)
        ).fetchall()
        conn.execute(
            "UPDATE notifications SET is_read=1 WHERE member_id=?", (mid,)
        )
        conn.commit()
    return render_template('member/notifications.html', notifications=notifs)


# notification_count merged into api_notification_count below

# --------------- ADMIN ROUTES ---------------

@app.route('/admin')
@admin_required
def admin_dashboard():
    try:
        with db_conn() as conn:
            total_members   = conn.execute(
                "SELECT COUNT(*) FROM members WHERE is_admin=0"
            ).fetchone()[0]
            verified        = conn.execute(
                "SELECT COUNT(*) FROM members WHERE is_admin=0 AND is_verified=1"
            ).fetchone()[0]
            pending_verify  = total_members - verified
            total_savings   = conn.execute(
                "SELECT COALESCE(SUM(balance),0) FROM savings_accounts"
            ).fetchone()[0]
            active_loans_c  = conn.execute(
                "SELECT COUNT(*) FROM loans WHERE status='active'"
            ).fetchone()[0]
            total_portfolio = conn.execute(
                "SELECT COALESCE(SUM(outstanding),0) FROM loans WHERE status='active'"
            ).fetchone()[0]
            pending_loans   = conn.execute(
                "SELECT COUNT(*) FROM loan_applications WHERE status='pending'"
            ).fetchone()[0]
            total_txns_today = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE DATE(created_at)=DATE('now')"
            ).fetchone()[0]
            today_deposits  = conn.execute(
                "SELECT COALESCE(SUM(amount),0) FROM transactions "
                "WHERE transaction_type='deposit' AND DATE(created_at)=DATE('now')"
            ).fetchone()[0]
            sms_sent        = conn.execute(
                "SELECT COUNT(*) FROM sms_logs WHERE status='sent'"
            ).fetchone()[0]
            emails_sent     = conn.execute(
                "SELECT COUNT(*) FROM email_logs WHERE status='sent'"
            ).fetchone()[0]
            recent_txns     = conn.execute(
                """SELECT t.*, m.full_name, m.member_no FROM transactions t
                   JOIN members m ON t.member_id=m.member_id
                   ORDER BY t.created_at DESC LIMIT 10"""
            ).fetchall()
            pending_loan_list = conn.execute(
                """SELECT la.*, m.full_name, m.member_no, m.phone, m.member_id,
                          lp.name as product_name,
                          (SELECT COALESCE(SUM(balance),0)
                           FROM savings_accounts WHERE member_id=la.member_id
                          ) as member_savings
                   FROM loan_applications la
                   JOIN members m ON la.member_id=m.member_id
                   JOIN loan_products lp ON la.product_id=lp.product_id
                   WHERE la.status='pending'
                   ORDER BY la.applied_date ASC LIMIT 5"""
            ).fetchall()
            new_members     = conn.execute(
                "SELECT * FROM members WHERE is_admin=0 ORDER BY created_at DESC LIMIT 5"
            ).fetchall()
    except Exception as e:
        logger.error(f"Admin dashboard error: {e}")
        flash('Error loading dashboard.', 'danger')
        return render_template('admin/dashboard.html',
                               total_members=0, pending_verify=0,
                               total_savings=0, active_loans_c=0,
                               total_portfolio=0, pending_loans=0,
                               total_txns_today=0, today_deposits=0,
                               sms_sent=0, emails_sent=0,
                               recent_txns=[], pending_loan_list=[],
                               new_members=[])

    return render_template(
        'admin/dashboard.html',
        total_members=total_members, pending_verify=pending_verify,
        total_savings=total_savings, active_loans_c=active_loans_c,
        total_portfolio=total_portfolio, pending_loans=pending_loans,
        total_txns_today=total_txns_today, today_deposits=today_deposits,
        sms_sent=sms_sent, emails_sent=emails_sent,
        recent_txns=recent_txns, pending_loan_list=pending_loan_list,
        new_members=new_members
    )


@app.route('/admin/members')
@admin_required
def admin_members():
    search   = request.args.get('q', '')
    status_f = request.args.get('status', 'all')
    q = """SELECT m.*,
               (SELECT COALESCE(SUM(balance),0)
                FROM savings_accounts WHERE member_id=m.member_id) as total_savings,
               (SELECT COALESCE(SUM(outstanding),0)
                FROM loans WHERE member_id=m.member_id AND status='active') as total_loans
           FROM members m WHERE m.is_admin=0"""
    params = []
    if search:
        q += (" AND (m.full_name LIKE ? OR m.member_no LIKE ? "
              "OR m.email LIKE ? OR m.national_id LIKE ? OR m.phone LIKE ?)")
        params.extend([f'%{search}%'] * 5)
    if status_f == 'verified':
        q += " AND m.is_verified=1"
    elif status_f == 'unverified':
        q += " AND m.is_verified=0"
    elif status_f == 'inactive':
        q += " AND m.is_active=0"
    q += " ORDER BY m.created_at DESC"

    with db_conn() as conn:
        members = conn.execute(q, params).fetchall()
    return render_template('admin/members.html',
                           members=members, search=search, status_f=status_f)


@app.route('/admin/member/<int:mid>')
@admin_required
def admin_member_detail(mid):
    with db_conn() as conn:
        member = conn.execute(
            "SELECT * FROM members WHERE member_id=?", (mid,)
        ).fetchone()
        if not member:
            abort(404)
        savings = conn.execute(
            "SELECT * FROM savings_accounts WHERE member_id=?", (mid,)
        ).fetchall()
        loans   = conn.execute(
            """SELECT l.*, la.purpose, lp.name as product_name
               FROM loans l
               JOIN loan_applications la ON l.application_no=la.application_no
               JOIN loan_products lp ON la.product_id=lp.product_id
               WHERE l.member_id=?""",
            (mid,)
        ).fetchall()
        txns    = conn.execute(
            "SELECT * FROM transactions WHERE member_id=? "
            "ORDER BY created_at DESC LIMIT 20",
            (mid,)
        ).fetchall()
        apps    = conn.execute(
            """SELECT la.*, lp.name as product_name FROM loan_applications la
               JOIN loan_products lp ON la.product_id=lp.product_id
               WHERE la.member_id=? ORDER BY la.applied_date DESC""",
            (mid,)
        ).fetchall()
        beneficiaries = conn.execute(
            "SELECT * FROM beneficiaries WHERE member_id=?", (mid,)
        ).fetchall()
    return render_template('admin/member_detail.html',
                           member=member, savings=savings, loans=loans,
                           transactions=txns, applications=apps,
                           beneficiaries=beneficiaries)


@app.route('/admin/member/<int:mid>/action', methods=['POST'])
@admin_required
def admin_member_action(mid):
    action = request.form.get('action')
    try:
        with db_conn() as conn:
            m = conn.execute(
                "SELECT * FROM members WHERE member_id=?", (mid,)
            ).fetchone()
            if not m:
                flash('Member not found.', 'danger')
                return redirect(url_for('admin_members'))

            if action == 'verify':
                conn.execute(
                    "UPDATE members SET is_verified=1 WHERE member_id=?", (mid,)
                )
                conn.commit()
                notifier.notify(mid, 'verified', {})
                flash(f'{m["full_name"]} verified successfully.', 'success')
                audit_log(session['member_id'], session['full_name'],
                          'VERIFY_MEMBER', 'member', mid)

            elif action == 'activate':
                conn.execute(
                    "UPDATE members SET is_active=1 WHERE member_id=?", (mid,)
                )
                conn.commit()
                flash('Member activated.', 'success')

            elif action == 'deactivate':
                conn.execute(
                    "UPDATE members SET is_active=0 WHERE member_id=?", (mid,)
                )
                conn.commit()
                flash('Member deactivated.', 'warning')
                audit_log(session['member_id'], session['full_name'],
                          'DEACTIVATE_MEMBER', 'member', mid)

            elif action == 'make_admin':
                conn.execute(
                    "UPDATE members SET is_admin=1, role='admin' WHERE member_id=?",
                    (mid,)
                )
                conn.commit()
                flash(f'{m["full_name"]} is now an admin.', 'success')

            elif action == 'deposit':
                amount = float(request.form.get('amount', 0))
                desc   = request.form.get('description', 'Admin credit')
                acct   = conn.execute(
                    "SELECT * FROM savings_accounts "
                    "WHERE member_id=? AND account_type='regular'",
                    (mid,)
                ).fetchone()
                if acct:
                    ref     = generate_ref('ADM')
                    new_bal = acct['balance'] + amount
                    conn.execute(
                        """INSERT INTO transactions
                           (txn_ref, member_id, account_id, transaction_type,
                            amount, balance_after, payment_method, status,
                            description, initiated_by)
                           VALUES (?,?,?,'deposit',?,?,'admin','completed',?,'admin')""",
                        (ref, mid, acct['account_id'], amount, new_bal, desc)
                    )
                    conn.execute(
                        "UPDATE savings_accounts SET balance=? WHERE account_id=?",
                        (new_bal, acct['account_id'])
                    )
                    conn.commit()
                    notifier.notify(mid, 'deposit',
                                    {'amount': amount, 'balance': new_bal, 'ref': ref})
                    flash(f'KES {amount:,.2f} credited to {m["full_name"]}.', 'success')
                    audit_log(session['member_id'], session['full_name'],
                              'ADMIN_DEPOSIT', 'member', mid,
                              {'amount': amount, 'member': m['full_name']})

    except Exception as e:
        logger.error(f"admin_member_action error: {e}")
        flash(f'Action failed: {str(e)}', 'danger')

    return redirect(url_for('admin_member_detail', mid=mid))


@app.route('/admin/loans')
@admin_required
def admin_loans():
    status_f = request.args.get('status', 'pending')
    q = """SELECT la.*, m.full_name, m.member_no, m.email, m.phone, m.member_id,
               lp.name as product_name,
               (SELECT COALESCE(SUM(balance),0)
                FROM savings_accounts WHERE member_id=la.member_id) as member_savings
           FROM loan_applications la
           JOIN members m ON la.member_id=m.member_id
           JOIN loan_products lp ON la.product_id=lp.product_id"""
    if status_f != 'all':
        q += f" WHERE la.status='{status_f}'"
    q += " ORDER BY la.applied_date DESC"

    with db_conn() as conn:
        applications = conn.execute(q).fetchall()
        active_loans = conn.execute(
            """SELECT l.*, m.full_name, m.member_no, la.purpose,
                      lp.name as product_name
               FROM loans l
               JOIN members m ON l.member_id=m.member_id
               JOIN loan_applications la ON l.application_no=la.application_no
               JOIN loan_products lp ON la.product_id=lp.product_id
               WHERE l.status='active'
               ORDER BY l.next_payment_date ASC"""
        ).fetchall()
        products = conn.execute(
            "SELECT * FROM loan_products WHERE is_active=1"
        ).fetchall()
    return render_template('admin/loans.html', applications=applications,
                           active_loans=active_loans, products=products,
                           status_f=status_f)


@app.route('/admin/loan/<int:app_id>/action', methods=['POST'])
@admin_required
def admin_loan_action(app_id):
    action = request.form.get('action')
    try:
        with db_conn() as conn:
            app_row = conn.execute(
                """SELECT la.*, m.full_name, m.email, m.phone
                   FROM loan_applications la
                   JOIN members m ON la.member_id=m.member_id
                   WHERE la.loan_id=?""",
                (app_id,)
            ).fetchone()
            if not app_row:
                flash('Loan application not found.', 'danger')
                return redirect(url_for('admin_loans'))

            if action == 'approve':
                principal = float(request.form.get('amount_approved',
                                                   app_row['amount_requested']))
                rate      = float(request.form.get('interest_rate',
                                                   get_setting('loan_interest_rate', '12')))
                term      = int(request.form.get('term_months', app_row['term_months']))
                notes     = request.form.get('notes', '')
                emi       = calculate_emi(principal, rate, term)
                total     = emi * term
                start     = datetime.now().strftime('%Y-%m-%d')
                end       = (datetime.now() + timedelta(days=30 * term)).strftime('%Y-%m-%d')
                next_pmt  = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')

                conn.execute(
                    """UPDATE loan_applications SET
                       status='approved', amount_approved=?, interest_rate=?,
                       approved_date=CURRENT_TIMESTAMP, approved_by=?, notes=?
                       WHERE loan_id=?""",
                    (principal, rate, session['member_id'], notes, app_id)
                )
                conn.execute(
                    """INSERT INTO loans
                       (application_no, member_id, principal, interest_rate,
                        monthly_payment, total_amount, outstanding, term_months,
                        start_date, end_date, next_payment_date)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (app_row['application_no'], app_row['member_id'],
                     principal, rate, emi, total, total, term,
                     start, end, next_pmt)
                )
                conn.commit()
                notifier.notify(app_row['member_id'], 'loan_approved',
                                {'amount': principal,
                                 'loan_id': app_row['application_no']})
                audit_log(session['member_id'], session['full_name'],
                          'APPROVE_LOAN', 'loan_application', app_id,
                          {'amount': principal, 'member': app_row['full_name']})
                flash(f'[OK] Loan approved: KES {principal:,.0f} for '
                      f'{app_row["full_name"]}.', 'success')

            elif action == 'reject':
                reason = request.form.get('reason', 'Does not meet criteria')
                conn.execute(
                    """UPDATE loan_applications SET status='rejected',
                       rejected_reason=?, reviewed_date=CURRENT_TIMESTAMP,
                       reviewed_by=? WHERE loan_id=?""",
                    (reason, session['member_id'], app_id)
                )
                conn.commit()
                notifier.notify(app_row['member_id'], 'loan_rejected',
                                {'amount': app_row['amount_requested'],
                                 'reason': reason})
                audit_log(session['member_id'], session['full_name'],
                          'REJECT_LOAN', 'loan_application', app_id,
                          {'reason': reason, 'member': app_row['full_name']})
                flash(f'Loan rejected for {app_row["full_name"]}.', 'warning')

    except Exception as e:
        logger.error(f"admin_loan_action error: {e}")
        flash(f'Action failed: {str(e)}', 'danger')

    return redirect(url_for('admin_loans'))


@app.route('/admin/transactions')
@admin_required
def admin_transactions():
    from_date = request.args.get(
        'from', (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    )
    to_date   = request.args.get('to', datetime.now().strftime('%Y-%m-%d'))
    txn_type  = request.args.get('type', 'all')

    q      = """SELECT t.*, m.full_name, m.member_no FROM transactions t
                JOIN members m ON t.member_id=m.member_id
                WHERE DATE(t.created_at) BETWEEN ? AND ?"""
    params = [from_date, to_date]
    if txn_type != 'all':
        q += " AND t.transaction_type=?"
        params.append(txn_type)
    q += " ORDER BY t.created_at DESC LIMIT 200"

    with db_conn() as conn:
        txns   = conn.execute(q, params).fetchall()
        totals = conn.execute(
            """SELECT
               COALESCE(SUM(CASE WHEN transaction_type='deposit'
                                 THEN amount ELSE 0 END),0) as total_in,
               COALESCE(SUM(CASE WHEN transaction_type='withdrawal'
                                 THEN amount ELSE 0 END),0) as total_out,
               COUNT(*) as count
               FROM transactions WHERE DATE(created_at) BETWEEN ? AND ?""",
            (from_date, to_date)
        ).fetchone()
    return render_template('admin/transactions.html', transactions=txns,
                           totals=totals, from_date=from_date,
                           to_date=to_date, txn_type=txn_type)


@app.route('/admin/reports')
@admin_required
def admin_reports():
    period = request.args.get('period', 'month')
    date_filters = {
        'today': "DATE(created_at) = DATE('now')",
        'week':  "created_at >= DATE('now', '-7 days')",
        'month': "created_at >= DATE('now', '-30 days')",
        'year':  "created_at >= DATE('now', '-365 days')",
    }
    date_filter = date_filters.get(period, "1=1")

    with db_conn() as conn:
        total_savings  = conn.execute(
            "SELECT COALESCE(SUM(balance),0) FROM savings_accounts WHERE status='active'"
        ).fetchone()[0]
        total_members  = conn.execute(
            "SELECT COUNT(*) FROM members WHERE is_admin=0"
        ).fetchone()[0]
        verified_m     = conn.execute(
            "SELECT COUNT(*) FROM members WHERE is_admin=0 AND is_verified=1"
        ).fetchone()[0]
        total_loans    = conn.execute(
            "SELECT COALESCE(SUM(outstanding),0) FROM loans WHERE status='active'"
        ).fetchone()[0]
        active_loans   = conn.execute(
            "SELECT COUNT(*) FROM loans WHERE status='active'"
        ).fetchone()[0]
        completed_l    = conn.execute(
            "SELECT COUNT(*) FROM loans WHERE status='completed'"
        ).fetchone()[0]
        defaulted_l    = conn.execute(
            "SELECT COUNT(*) FROM loans WHERE status='defaulted'"
        ).fetchone()[0]
        total_deposits = conn.execute(
            f"SELECT COALESCE(SUM(amount),0) FROM transactions "
            f"WHERE transaction_type='deposit' AND {date_filter}"
        ).fetchone()[0]
        txn_count      = conn.execute(
            f"SELECT COUNT(*) FROM transactions WHERE {date_filter}"
        ).fetchone()[0]
        monthly        = conn.execute(
            """SELECT strftime('%Y-%m', created_at) as month,
               SUM(CASE WHEN transaction_type='deposit' THEN amount ELSE 0 END) as deposits,
               COUNT(*) as txn_count
               FROM transactions WHERE created_at >= DATE('now', '-6 months')
               GROUP BY month ORDER BY month"""
        ).fetchall()
        loan_types     = conn.execute(
            """SELECT lp.name, COUNT(*) as cnt,
               COALESCE(SUM(la.amount_requested),0) as total
               FROM loan_applications la
               JOIN loan_products lp ON la.product_id=lp.product_id
               WHERE la.status IN ('approved','disbursed')
               GROUP BY lp.name"""
        ).fetchall()
        loan_status    = conn.execute(
            """SELECT status, COUNT(*) as cnt,
               COALESCE(SUM(amount_requested),0) as total
               FROM loan_applications GROUP BY status"""
        ).fetchall()
        top_savers     = conn.execute(
            """SELECT m.full_name, m.member_no,
               COALESCE(SUM(sa.balance),0) as total_savings
               FROM members m
               JOIN savings_accounts sa ON m.member_id=sa.member_id
               WHERE m.is_admin=0
               GROUP BY m.member_id ORDER BY total_savings DESC LIMIT 5"""
        ).fetchall()
        audit          = conn.execute(
            "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT 20"
        ).fetchall()

    return render_template(
        'admin/reports.html',
        total_savings=total_savings, total_members=total_members,
        verified_m=verified_m, total_loans=total_loans,
        active_loans=active_loans, completed_l=completed_l,
        defaulted_l=defaulted_l, total_deposits=total_deposits,
        txn_count=txn_count, monthly=monthly, loan_types=loan_types,
        loan_status=loan_status, top_savers=top_savers,
        audit=audit, period=period
    )


@app.route('/admin/reports/export')
@admin_required
def admin_export_report():
    report_type = request.args.get('type', 'members')
    output      = io.StringIO()
    writer      = csv.writer(output)

    with db_conn() as conn:
        if report_type == 'members':
            writer.writerow(['MUSS SACCO - Member Report',
                             datetime.now().strftime('%d %b %Y')])
            writer.writerow([])
            writer.writerow(['Member No', 'Name', 'National ID', 'Email', 'Phone',
                             'Status', 'Verified', 'Savings', 'Joined'])
            rows = conn.execute(
                """SELECT m.*, COALESCE(SUM(sa.balance),0) as savings
                   FROM members m
                   LEFT JOIN savings_accounts sa ON m.member_id=sa.member_id
                   WHERE m.is_admin=0 GROUP BY m.member_id ORDER BY m.created_at"""
            ).fetchall()
            for r in rows:
                writer.writerow([
                    r['member_no'], r['full_name'], r['national_id'],
                    r['email'], r['phone'],
                    'Active' if r['is_active'] else 'Inactive',
                    'Yes' if r['is_verified'] else 'No',
                    f"KES {r['savings']:,.2f}", r['created_at'][:10]
                ])

        elif report_type == 'loans':
            writer.writerow(['MUSS SACCO - Loan Report',
                             datetime.now().strftime('%d %b %Y')])
            writer.writerow([])
            writer.writerow(['App No', 'Member', 'Product', 'Amount', 'Rate',
                             'Term', 'Status', 'Applied', 'Approved'])
            rows = conn.execute(
                """SELECT la.*, m.full_name, m.member_no, lp.name as product
                   FROM loan_applications la
                   JOIN members m ON la.member_id=m.member_id
                   JOIN loan_products lp ON la.product_id=lp.product_id
                   ORDER BY la.applied_date DESC"""
            ).fetchall()
            for r in rows:
                writer.writerow([
                    r['application_no'], r['full_name'], r['product'],
                    f"KES {r['amount_requested']:,.2f}",
                    f"{r['interest_rate'] or 'N/A'}%",
                    f"{r['term_months']} months", r['status'],
                    r['applied_date'][:10],
                    r['approved_date'][:10] if r['approved_date'] else ''
                ])

        elif report_type == 'transactions':
            writer.writerow(['MUSS SACCO - Transaction Report',
                             datetime.now().strftime('%d %b %Y')])
            writer.writerow([])
            writer.writerow(['Reference', 'Member', 'Type', 'Amount',
                             'Balance After', 'Method', 'Status', 'Date'])
            rows = conn.execute(
                """SELECT t.*, m.full_name, m.member_no FROM transactions t
                   JOIN members m ON t.member_id=m.member_id
                   ORDER BY t.created_at DESC LIMIT 1000"""
            ).fetchall()
            for r in rows:
                writer.writerow([
                    r['txn_ref'], r['full_name'],
                    r['transaction_type'].upper(),
                    f"KES {r['amount']:,.2f}",
                    f"KES {r['balance_after']:,.2f}",
                    r['payment_method'], r['status'], r['created_at'][:19]
                ])

    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode()),
        mimetype='text/csv', as_attachment=True,
        download_name=(f"MUSS_{report_type.title()}_"
                       f"{datetime.now().strftime('%Y%m%d')}.csv")
    )


@app.route('/admin/settings', methods=['GET', 'POST'])
@admin_required
def admin_settings():
    if request.method == 'POST':
        try:
            with db_conn() as conn:
                # Use UPDATE so we preserve the existing label and group_name columns.
                # INSERT OR REPLACE would delete the old row first, wiping those fields.
                seen_keys = set()
                for key, val in request.form.items():
                    if key == 'csrf_token':
                        continue
                    if key in seen_keys:
                        # Checkbox trick: hidden=0 comes first, then checkbox=1.
                        # We only want the LAST value, so just overwrite.
                        pass
                    seen_keys.add(key)
                    updated = conn.execute(
                        "UPDATE settings SET value=? WHERE key=?",
                        (val, key)
                    ).rowcount
                    if updated == 0:
                        # Key doesn't exist yet ? insert it
                        conn.execute(
                            "INSERT INTO settings (key, value) VALUES (?,?)",
                            (key, val)
                        )
                conn.commit()
            audit_log(session['member_id'], session['full_name'], 'SETTINGS_UPDATE')
            flash('Settings saved successfully!', 'success')
        except Exception as e:
            flash(f'Settings save failed: {str(e)}', 'danger')
        # PRG pattern: redirect after POST so refreshing the page doesn't re-submit
        return redirect(url_for('admin_settings'))

    with db_conn() as conn:
        settings = conn.execute(
            "SELECT * FROM settings ORDER BY group_name, key"
        ).fetchall()
    grouped = {}
    for s in settings:
        g = s['group_name'] or 'general'
        grouped.setdefault(g, []).append(s)
    return render_template('admin/settings.html', settings=grouped)


@app.route('/admin/sms', methods=['GET', 'POST'])
@admin_required
def admin_sms():
    if request.method == 'POST':
        action  = request.form.get('action')
        if action == 'bulk':
            msg     = request.form.get('message', '')
            segment = request.form.get('segment', 'all')
            try:
                with db_conn() as conn:
                    if segment == 'all':
                        phones = [r['phone'] for r in conn.execute(
                            "SELECT phone FROM members "
                            "WHERE is_admin=0 AND phone IS NOT NULL AND is_active=1"
                        ).fetchall()]
                    elif segment == 'verified':
                        phones = [r['phone'] for r in conn.execute(
                            "SELECT phone FROM members "
                            "WHERE is_admin=0 AND is_verified=1 AND is_active=1"
                        ).fetchall()]
                    elif segment == 'borrowers':
                        phones = [r['phone'] for r in conn.execute(
                            "SELECT DISTINCT m.phone FROM members m "
                            "JOIN loans l ON m.member_id=l.member_id "
                            "WHERE l.status='active'"
                        ).fetchall()]
                    else:
                        phones = []

                results = sms.bulk_send([p for p in phones if p], msg)
                sent    = sum(1 for r in results if r['ok'])
                flash(f'Bulk SMS sent: {sent}/{len(results)} delivered.', 'success')
                audit_log(session['member_id'], session['full_name'],
                          'BULK_SMS', details={'count': len(results), 'msg': msg[:50]})
            except Exception as e:
                flash(f'Bulk SMS failed: {str(e)}', 'danger')

    with db_conn() as conn:
        logs    = conn.execute(
            "SELECT * FROM sms_logs ORDER BY sent_at DESC LIMIT 100"
        ).fetchall()
        members = conn.execute(
            "SELECT member_id, full_name, member_no, phone FROM members "
            "WHERE is_admin=0"
        ).fetchall()
    return render_template('admin/sms.html', logs=logs, members=members)


@app.route('/admin/audit')
@admin_required
def admin_audit():
    with db_conn() as conn:
        logs = conn.execute(
            "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT 200"
        ).fetchall()
    return render_template('admin/audit.html', logs=logs)

# --------------- API ENDPOINTS ---------------

@app.route('/api/stats/realtime')
@login_required
def realtime_stats():
    mid = session['member_id']
    with db_conn() as conn:
        savings  = conn.execute(
            "SELECT COALESCE(SUM(balance),0) as s FROM savings_accounts "
            "WHERE member_id=? AND status='active'",
            (mid,)
        ).fetchone()['s']
        loans    = conn.execute(
            "SELECT COALESCE(SUM(outstanding),0) as s FROM loans "
            "WHERE member_id=? AND status='active'",
            (mid,)
        ).fetchone()['s']
        last_txn = conn.execute(
            "SELECT * FROM transactions WHERE member_id=? "
            "ORDER BY created_at DESC LIMIT 1",
            (mid,)
        ).fetchone()
        notif_c  = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE member_id=? AND is_read=0",
            (mid,)
        ).fetchone()[0]
    return jsonify({
        'savings':       savings,
        'loans':         loans,
        'net_worth':     savings - loans,
        'last_txn':      dict(last_txn) if last_txn else None,
        'notifications': notif_c,
        'timestamp':     datetime.now().isoformat(),
    })


@app.route('/api/admin/stats')
@admin_required
def admin_stats_api():
    with db_conn() as conn:
        data = {
            'total_members':  conn.execute(
                "SELECT COUNT(*) FROM members WHERE is_admin=0"
            ).fetchone()[0],
            'total_savings':  conn.execute(
                "SELECT COALESCE(SUM(balance),0) FROM savings_accounts "
                "WHERE status='active'"
            ).fetchone()[0],
            'active_loans':   conn.execute(
                "SELECT COUNT(*) FROM loans WHERE status='active'"
            ).fetchone()[0],
            'pending_loans':  conn.execute(
                "SELECT COUNT(*) FROM loan_applications WHERE status='pending'"
            ).fetchone()[0],
            'today_deposits': conn.execute(
                "SELECT COALESCE(SUM(amount),0) FROM transactions "
                "WHERE transaction_type='deposit' AND DATE(created_at)=DATE('now')"
            ).fetchone()[0],
            'timestamp':      datetime.now().isoformat(),
        }
    return jsonify(data)


@app.route('/api/member/search')
@admin_required
def search_members():
    q = request.args.get('q', '')
    with db_conn() as conn:
        members = conn.execute(
            "SELECT member_id, full_name, member_no, phone, national_id "
            "FROM members WHERE is_admin=0 "
            "AND (full_name LIKE ? OR member_no LIKE ? OR national_id LIKE ?) "
            "LIMIT 10",
            (f'%{q}%', f'%{q}%', f'%{q}%')
        ).fetchall()
    return jsonify([dict(m) for m in members])

# --------------- ERROR HANDLERS ---------------

@app.errorhandler(404)
def not_found(e):
    return render_template('errors/404.html'), 404


@app.errorhandler(403)
def forbidden(e):
    return render_template('errors/403.html'), 403


@app.errorhandler(500)
def server_error(e):
    logger.error(f"500 error: {e}")
    return render_template('errors/500.html'), 500

# --------------- CONTEXT PROCESSOR ---------------

@app.context_processor
def inject_globals():
    mid    = session.get('member_id')
    unread = 0
    if mid:
        try:
            with db_conn() as conn:
                unread = conn.execute(
                    "SELECT COUNT(*) FROM notifications "
                    "WHERE member_id=? AND is_read=0",
                    (mid,)
                ).fetchone()[0]
        except Exception:
            pass
    return {
        'unread_count': unread,
        'settings':     get_all_settings(),
        'current_year': datetime.now().year,
        'now':          datetime.now(),
    }

# ===================================================================
# CHAMA MODULE ? Complete Route Implementation
# ===================================================================

def chama_generate_code():
    """Generate unique 6-char chama code like CHM-ABC123."""
    chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    code  = ''.join(random.choices(chars, k=6))
    return f'CHM-{code}'

def get_member_chamas(member_id):
    """Return all active chamas a member belongs to."""
    with db_conn() as conn:
        return conn.execute(
            """SELECT c.*, cm.role, cm.payout_order,
                      (SELECT COUNT(*) FROM chama_members WHERE chama_id=c.chama_id AND status='active') AS member_count
               FROM chamas c
               JOIN chama_members cm ON c.chama_id=cm.chama_id
               WHERE cm.member_id=? AND cm.status='active' AND c.status='active'
               ORDER BY c.name""",
            (member_id,)
        ).fetchall()

def chama_wallet_credit(conn, chama_id, amount, category, ref, description, created_by=None):
    """Credit chama wallet and write double-entry ledger row."""
    row = conn.execute("SELECT wallet_balance FROM chamas WHERE chama_id=?", (chama_id,)).fetchone()
    if not row:
        raise ValueError("Chama not found")
    new_bal = (row['wallet_balance'] or 0) + amount
    conn.execute("UPDATE chamas SET wallet_balance=? WHERE chama_id=?", (new_bal, chama_id))
    conn.execute(
        """INSERT INTO chama_wallet_ledger
           (chama_id,entry_type,category,amount,balance_after,ref,description,created_by)
           VALUES (?,?,?,?,?,?,?,?)""",
        (chama_id, 'credit', category, amount, new_bal, ref, description, created_by)
    )
    return new_bal

def chama_wallet_debit(conn, chama_id, amount, category, ref, description, created_by=None):
    """Debit chama wallet and write ledger row. Raises if insufficient funds."""
    row = conn.execute("SELECT wallet_balance FROM chamas WHERE chama_id=?", (chama_id,)).fetchone()
    if not row:
        raise ValueError("Chama not found")
    bal = row['wallet_balance'] or 0
    if bal < amount:
        raise ValueError(f"Insufficient wallet balance: KES {bal:,.2f} < KES {amount:,.2f}")
    new_bal = bal - amount
    conn.execute("UPDATE chamas SET wallet_balance=? WHERE chama_id=?", (new_bal, chama_id))
    conn.execute(
        """INSERT INTO chama_wallet_ledger
           (chama_id,entry_type,category,amount,balance_after,ref,description,created_by)
           VALUES (?,?,?,?,?,?,?,?)""",
        (chama_id, 'debit', category, amount, new_bal, ref, description, created_by)
    )
    return new_bal

def get_chama_role(chama_id, member_id):
    """Return member's role in a chama or None if not a member."""
    with db_conn() as conn:
        row = conn.execute(
            "SELECT role FROM chama_members WHERE chama_id=? AND member_id=? AND status='active'",
            (chama_id, member_id)
        ).fetchone()
    return row['role'] if row else None

def chama_required(f):
    """Decorator: ensure logged-in member is active member of the chama passed as chama_id URL param."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('member_id'):
            return redirect(url_for('login'))
        chama_id = kwargs.get('chama_id')
        if chama_id:
            role = get_chama_role(chama_id, session['member_id'])
            if not role:
                flash('You are not a member of this Chama.', 'danger')
                return redirect(url_for('chama_list'))
        return f(*args, **kwargs)
    return decorated

# --------------- MEMBER CHAMA ROUTES ---------------

@app.route('/chama')
@login_required
def chama_list():
    mid    = session['member_id']
    chamas = get_member_chamas(mid)
    # Also show open invites
    with db_conn() as conn:
        invites = conn.execute(
            """SELECT c.*, cm.role FROM chamas c
               JOIN chama_members cm ON c.chama_id=cm.chama_id
               WHERE cm.member_id=? AND cm.status='invited'""",
            (mid,)
        ).fetchall()
    return render_template('member/chama_list.html',
                           chamas=chamas, invites=invites)


@app.route('/chama/create', methods=['GET', 'POST'])
@login_required
def chama_create():
    if request.method == 'POST':
        name          = request.form.get('name', '').strip()
        description   = request.form.get('description', '').strip()
        purpose       = request.form.get('purpose', '').strip()
        contrib_type  = request.form.get('contribution_type', 'fixed')
        contrib_amt   = float(request.form.get('contribution_amt', 0) or 0)
        frequency     = request.form.get('frequency', 'monthly')
        penalty_rate  = float(request.form.get('penalty_rate', 5) or 5)
        grace_days    = int(request.form.get('grace_days', 3) or 3)
        loan_ir       = float(request.form.get('loan_interest_rate', 10) or 10)
        approval_type = request.form.get('approval_type', 'admin')

        if not name:
            flash('Chama name is required.', 'danger')
            return redirect(url_for('chama_create'))

        mid  = session['member_id']
        code = chama_generate_code()
        token = secrets.token_urlsafe(16)

        try:
            with db_conn() as conn:
                conn.execute(
                    """INSERT INTO chamas
                       (chama_code,name,description,purpose,contribution_type,
                        contribution_amt,frequency,penalty_rate,grace_days,
                        loan_interest_rate,approval_type,status,created_by,
                        invite_token,invite_expires)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,
                               datetime('now','+30 days'))""",
                    (code, name, description, purpose, contrib_type,
                     contrib_amt, frequency, penalty_rate, grace_days,
                     loan_ir, approval_type, 'active', mid, token)
                )
                chama_id = conn.execute(
                    "SELECT chama_id FROM chamas WHERE chama_code=?", (code,)
                ).fetchone()['chama_id']
                # Creator becomes admin
                conn.execute(
                    """INSERT INTO chama_members (chama_id,member_id,role,payout_order,status)
                       VALUES (?,?,'admin',1,'active')""",
                    (chama_id, mid)
                )
                conn.commit()
            audit_log(mid, session['full_name'], 'CHAMA_CREATE',
                      details={'chama_code': code, 'name': name})
            flash(f'Chama "{name}" created successfully! Code: {code}', 'success')
            return redirect(url_for('chama_detail', chama_id=chama_id))
        except Exception as e:
            flash(f'Error creating Chama: {e}', 'danger')

    return render_template('member/chama_create.html')


@app.route('/chama/<int:chama_id>')
@login_required
@chama_required
def chama_detail(chama_id):
    mid = session['member_id']
    with db_conn() as conn:
        chama   = conn.execute("SELECT * FROM chamas WHERE chama_id=?", (chama_id,)).fetchone()
        members = conn.execute(
            """SELECT cm.*, m.full_name, m.phone, m.member_no
               FROM chama_members cm
               JOIN members m ON cm.member_id=m.member_id
               WHERE cm.chama_id=? AND cm.status='active'
               ORDER BY cm.payout_order, m.full_name""",
            (chama_id,)
        ).fetchall()
        my_role = conn.execute(
            "SELECT role FROM chama_members WHERE chama_id=? AND member_id=? AND status='active'",
            (chama_id, mid)
        ).fetchone()
        # Recent contributions
        contributions = conn.execute(
            """SELECT cc.*, m.full_name FROM chama_contributions cc
               JOIN members m ON cc.member_id=m.member_id
               WHERE cc.chama_id=? ORDER BY cc.created_at DESC LIMIT 10""",
            (chama_id,)
        ).fetchall()
        # My contributions this month
        this_month = datetime.now().strftime('%Y-%m')
        my_contrib = conn.execute(
            """SELECT * FROM chama_contributions
               WHERE chama_id=? AND member_id=? AND cycle_month=? AND status='completed'""",
            (chama_id, mid, this_month)
        ).fetchone()
        # Pending loans
        pending_loans = conn.execute(
            """SELECT cl.*, m.full_name FROM chama_loans cl
               JOIN members m ON cl.member_id=m.member_id
               WHERE cl.chama_id=? AND cl.status='pending' ORDER BY cl.created_at DESC""",
            (chama_id,)
        ).fetchall()
        # Ledger
        ledger = conn.execute(
            "SELECT * FROM chama_wallet_ledger WHERE chama_id=? ORDER BY created_at DESC LIMIT 10",
            (chama_id,)
        ).fetchall()
        # Upcoming payout
        next_payout = conn.execute(
            """SELECT cp.*, m.full_name FROM chama_payouts cp
               JOIN members m ON cp.member_id=m.member_id
               WHERE cp.chama_id=? AND cp.status='pending'
               ORDER BY cp.cycle_number LIMIT 1""",
            (chama_id,)
        ).fetchone()

    return render_template('member/chama_detail.html',
                           chama=chama, members=members, my_role=my_role['role'] if my_role else 'member',
                           contributions=contributions, my_contrib=my_contrib,
                           pending_loans=pending_loans, ledger=ledger,
                           next_payout=next_payout)


@app.route('/chama/<int:chama_id>/contribute', methods=['POST'])
@login_required
@chama_required
def chama_contribute(chama_id):
    mid    = session['member_id']
    amount = float(request.form.get('amount', 0) or 0)
    method = request.form.get('payment_method', 'mpesa')
    month  = request.form.get('cycle_month', datetime.now().strftime('%Y-%m'))

    if amount <= 0:
        flash('Invalid amount.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    ref = generate_ref('CHC')
    try:
        with db_conn() as conn:
            # Check for duplicate contribution this month
            exists = conn.execute(
                """SELECT id FROM chama_contributions
                   WHERE chama_id=? AND member_id=? AND cycle_month=? AND status='completed'""",
                (chama_id, mid, month)
            ).fetchone()
            if exists:
                flash('You have already contributed for this cycle.', 'warning')
                return redirect(url_for('chama_detail', chama_id=chama_id))

            conn.execute(
                """INSERT INTO chama_contributions
                   (contrib_ref,chama_id,member_id,amount,cycle_month,payment_method,status)
                   VALUES (?,?,?,?,?,?,'completed')""",
                (ref, chama_id, mid, amount, month, method)
            )
            # Credit chama wallet
            chama_wallet_credit(conn, chama_id, amount, 'contribution', ref,
                                f'Contribution by member {mid} ? {month}', mid)
            conn.commit()

        audit_log(mid, session['full_name'], 'CHAMA_CONTRIBUTION',
                  details={'chama_id': chama_id, 'amount': amount, 'ref': ref})
        flash(f'Contribution of KES {amount:,.2f} recorded. Ref: {ref}', 'success')
    except Exception as e:
        flash(f'Contribution failed: {e}', 'danger')

    return redirect(url_for('chama_detail', chama_id=chama_id))


@app.route('/chama/contributions')
@login_required
def chama_contributions():
    mid = session['member_id']
    with db_conn() as conn:
        contribs = conn.execute(
            """SELECT cc.*, c.name AS chama_name
               FROM chama_contributions cc
               JOIN chamas c ON cc.chama_id=c.chama_id
               JOIN chama_members cm ON cm.chama_id=c.chama_id AND cm.member_id=cc.member_id
               WHERE cc.member_id=? ORDER BY cc.created_at DESC LIMIT 50""",
            (mid,)
        ).fetchall()
    return render_template('member/chama_contributions.html', contributions=contribs)


@app.route('/chama/<int:chama_id>/loan/apply', methods=['POST'])
@login_required
@chama_required
def chama_loan_apply(chama_id):
    mid     = session['member_id']
    amount  = float(request.form.get('amount', 0) or 0)
    term    = int(request.form.get('term_months', 3) or 3)
    purpose = request.form.get('purpose', '').strip()

    with db_conn() as conn:
        chama = conn.execute("SELECT * FROM chamas WHERE chama_id=?", (chama_id,)).fetchone()

    if not chama or amount <= 0:
        flash('Invalid loan request.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    ir            = chama['loan_interest_rate'] / 100 / 12
    monthly_pay   = amount * ir / (1 - (1 + ir) ** -term) if ir > 0 else amount / term
    total         = monthly_pay * term
    ref           = generate_ref('CHL')

    try:
        with db_conn() as conn:
            conn.execute(
                """INSERT INTO chama_loans
                   (loan_ref,chama_id,member_id,amount,interest_rate,term_months,
                    monthly_payment,total_amount,outstanding,purpose,status)
                   VALUES (?,?,?,?,?,?,?,?,?,?,'pending')""",
                (ref, chama_id, mid, amount, chama['loan_interest_rate'], term,
                 round(monthly_pay, 2), round(total, 2), amount, purpose or None)
            )
            conn.commit()
        flash(f'Loan application of KES {amount:,.2f} submitted. Ref: {ref}', 'success')
    except Exception as e:
        flash(f'Loan application failed: {e}', 'danger')

    return redirect(url_for('chama_detail', chama_id=chama_id))


@app.route('/chama/loans')
@login_required
def chama_loans():
    mid = session['member_id']
    with db_conn() as conn:
        loans = conn.execute(
            """SELECT cl.*, c.name AS chama_name
               FROM chama_loans cl
               JOIN chamas c ON cl.chama_id=c.chama_id
               WHERE cl.member_id=?
               ORDER BY cl.created_at DESC""",
            (mid,)
        ).fetchall()
    return render_template('member/chama_loans.html', loans=loans)


@app.route('/chama/<int:chama_id>/loan/<int:loan_id>/approve', methods=['POST'])
@login_required
@chama_required
def chama_loan_approve(chama_id, loan_id):
    mid    = session['member_id']
    action = request.form.get('action', 'approve')
    role   = get_chama_role(chama_id, mid)

    if role not in ('admin', 'treasurer'):
        flash('Only Chama Admin or Treasurer can approve loans.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    try:
        with db_conn() as conn:
            loan = conn.execute(
                "SELECT * FROM chama_loans WHERE id=? AND chama_id=?",
                (loan_id, chama_id)
            ).fetchone()
            if not loan:
                flash('Loan not found.', 'danger')
                return redirect(url_for('chama_detail', chama_id=chama_id))

            new_status = 'active' if action == 'approve' else 'rejected'
            conn.execute(
                "UPDATE chama_loans SET status=?, approved_by=?, disbursed_at=datetime('now') WHERE id=?",
                (new_status, mid, loan_id)
            )
            if action == 'approve':
                # Debit chama wallet
                chama_wallet_debit(conn, chama_id, loan['amount'], 'loan_disbursement',
                                   loan['loan_ref'], f'Loan disbursed to member {loan["member_id"]}', mid)
            conn.commit()

        action_label = 'approved' if action == 'approve' else 'rejected'
        flash(f'Loan {loan["loan_ref"]} {action_label}.', 'success')
        audit_log(mid, session['full_name'], f'CHAMA_LOAN_{action_label.upper()}',
                  details={'chama_id': chama_id, 'loan_id': loan_id})
    except Exception as e:
        flash(f'Action failed: {e}', 'danger')

    return redirect(url_for('chama_detail', chama_id=chama_id))


@app.route('/chama/merry-go-round')
@login_required
def chama_merry_list():
    mid = session['member_id']
    chamas = get_member_chamas(mid)
    payouts_by_chama = {}
    with db_conn() as conn:
        for ch in chamas:
            payouts_by_chama[ch['chama_id']] = conn.execute(
                """SELECT cp.*, m.full_name FROM chama_payouts cp
                   JOIN members m ON cp.member_id=m.member_id
                   WHERE cp.chama_id=? ORDER BY cp.cycle_number""",
                (ch['chama_id'],)
            ).fetchall()
    return render_template('member/chama_merry.html',
                           chamas=chamas, payouts_by_chama=payouts_by_chama)


@app.route('/chama/<int:chama_id>/join/<token>')
@login_required
def chama_join_invite(chama_id, token):
    mid = session['member_id']
    with db_conn() as conn:
        chama = conn.execute(
            """SELECT * FROM chamas WHERE chama_id=? AND invite_token=?
               AND (invite_expires IS NULL OR invite_expires > datetime('now'))
               AND status='active'""",
            (chama_id, token)
        ).fetchone()
        if not chama:
            flash('Invalid or expired invite link.', 'danger')
            return redirect(url_for('chama_list'))
        # Check already member
        existing = conn.execute(
            "SELECT id FROM chama_members WHERE chama_id=? AND member_id=?",
            (chama_id, mid)
        ).fetchone()
        if existing:
            flash('You are already a member of this Chama.', 'info')
            return redirect(url_for('chama_detail', chama_id=chama_id))

        # Get next payout order
        max_order = conn.execute(
            "SELECT COALESCE(MAX(payout_order),0) AS mx FROM chama_members WHERE chama_id=?",
            (chama_id,)
        ).fetchone()['mx']

        conn.execute(
            """INSERT INTO chama_members (chama_id,member_id,role,payout_order,status)
               VALUES (?,?,'member',?,'active')""",
            (chama_id, mid, max_order + 1)
        )
        conn.commit()

    flash(f'You have joined "{chama["name"]}"!', 'success')
    return redirect(url_for('chama_detail', chama_id=chama_id))


# --------------- ADMIN CHAMA ROUTES ---------------

@app.route('/admin/chamas')
@admin_required
def admin_chamas():
    with db_conn() as conn:
        chamas = conn.execute(
            """SELECT c.*,
                      (SELECT COUNT(*) FROM chama_members WHERE chama_id=c.chama_id AND status='active') AS member_count,
                      (SELECT COUNT(*) FROM chama_loans WHERE chama_id=c.chama_id AND status='active') AS active_loans,
                      (SELECT COUNT(*) FROM chama_contributions WHERE chama_id=c.chama_id AND status='completed') AS total_contribs,
                      m.full_name AS creator_name
               FROM chamas c
               JOIN members m ON c.created_by=m.member_id
               ORDER BY c.created_at DESC""",
        ).fetchall()
    return render_template('admin/chamas.html', chamas=chamas)


@app.route('/admin/chamas/<int:chama_id>')
@admin_required
def admin_chama_detail(chama_id):
    with db_conn() as conn:
        chama = conn.execute(
            "SELECT c.*, m.full_name AS creator_name FROM chamas c JOIN members m ON c.created_by=m.member_id WHERE c.chama_id=?",
            (chama_id,)
        ).fetchone()
        if not chama:
            flash('Chama not found.', 'danger')
            return redirect(url_for('admin_chamas'))
        members = conn.execute(
            """SELECT cm.*, m.full_name, m.phone, m.member_no, m.email
               FROM chama_members cm JOIN members m ON cm.member_id=m.member_id
               WHERE cm.chama_id=? ORDER BY cm.payout_order, m.full_name""",
            (chama_id,)
        ).fetchall()
        contributions = conn.execute(
            """SELECT cc.*, m.full_name FROM chama_contributions cc
               JOIN members m ON cc.member_id=m.member_id
               WHERE cc.chama_id=? ORDER BY cc.created_at DESC LIMIT 30""",
            (chama_id,)
        ).fetchall()
        loans = conn.execute(
            """SELECT cl.*, m.full_name FROM chama_loans cl
               JOIN members m ON cl.member_id=m.member_id
               WHERE cl.chama_id=? ORDER BY cl.created_at DESC""",
            (chama_id,)
        ).fetchall()
        ledger = conn.execute(
            "SELECT * FROM chama_wallet_ledger WHERE chama_id=? ORDER BY created_at DESC LIMIT 20",
            (chama_id,)
        ).fetchall()
        payouts = conn.execute(
            """SELECT cp.*, m.full_name FROM chama_payouts cp
               JOIN members m ON cp.member_id=m.member_id
               WHERE cp.chama_id=? ORDER BY cp.cycle_number""",
            (chama_id,)
        ).fetchall()
    return render_template('admin/chama_detail.html',
                           chama=chama, members=members, contributions=contributions,
                           loans=loans, ledger=ledger, payouts=payouts)


@app.route('/admin/chamas/<int:chama_id>/status', methods=['POST'])
@admin_required
def admin_chama_status(chama_id):
    new_status = request.form.get('status', 'active')
    if new_status not in ('active', 'suspended', 'closed'):
        flash('Invalid status.', 'danger')
        return redirect(url_for('admin_chama_detail', chama_id=chama_id))
    with db_conn() as conn:
        conn.execute("UPDATE chamas SET status=? WHERE chama_id=?", (new_status, chama_id))
        conn.commit()
    audit_log(session['member_id'], session['full_name'], 'ADMIN_CHAMA_STATUS_CHANGE',
              details={'chama_id': chama_id, 'new_status': new_status})
    flash(f'Chama status updated to {new_status}.', 'success')
    return redirect(url_for('admin_chama_detail', chama_id=chama_id))


@app.route('/admin/chamas/loans')
@admin_required
def admin_chamas_loans():
    with db_conn() as conn:
        loans = conn.execute(
            """SELECT cl.*, c.name AS chama_name, m.full_name, m.phone
               FROM chama_loans cl
               JOIN chamas c ON cl.chama_id=c.chama_id
               JOIN members m ON cl.member_id=m.member_id
               ORDER BY cl.created_at DESC LIMIT 100""",
        ).fetchall()
    return render_template('admin/chama_loans.html', loans=loans)


@app.route('/admin/chamas/payouts')
@admin_required
def admin_chamas_payouts():
    with db_conn() as conn:
        payouts = conn.execute(
            """SELECT cp.*, c.name AS chama_name, m.full_name, m.phone
               FROM chama_payouts cp
               JOIN chamas c ON cp.chama_id=c.chama_id
               JOIN members m ON cp.member_id=m.member_id
               ORDER BY cp.created_at DESC LIMIT 100""",
        ).fetchall()
    return render_template('admin/chama_payouts.html', payouts=payouts)


# -- API: Chama stats ----------------------------------------------

@app.route('/api/chama/<int:chama_id>/stats')
@login_required
@chama_required
def api_chama_stats(chama_id):
    with db_conn() as conn:
        chama  = conn.execute("SELECT wallet_balance FROM chamas WHERE chama_id=?", (chama_id,)).fetchone()
        loans  = conn.execute("SELECT COALESCE(SUM(outstanding),0) AS s FROM chama_loans WHERE chama_id=? AND status='active'", (chama_id,)).fetchone()['s']
        paid   = conn.execute("SELECT COALESCE(SUM(amount),0) AS s FROM chama_contributions WHERE chama_id=? AND status='completed'", (chama_id,)).fetchone()['s']
        members= conn.execute("SELECT COUNT(*) AS c FROM chama_members WHERE chama_id=? AND status='active'", (chama_id,)).fetchone()['c']
    return jsonify({
        'wallet_balance': chama['wallet_balance'] if chama else 0,
        'total_loans_outstanding': loans,
        'total_contributions': paid,
        'member_count': members,
        'timestamp': datetime.now().isoformat()
    })


@app.route('/api/notifications/count')
@login_required
def api_notification_count():
    mid = session.get('member_id')
    count = 0
    if mid:
        with db_conn() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM notifications WHERE member_id=? AND is_read=0",
                (mid,)
            ).fetchone()[0]
    return jsonify({'count': count})



# =============================================================
# NEW FEATURES -- v2.1 Enhancements
# =============================================================

# -- FEATURE 1: Analytics sparkline data for admin dashboard --
@app.route('/api/admin/analytics')
@admin_required
def admin_analytics():
    """7-day deposit/loan trend for dashboard charts."""
    with db_conn() as conn:
        daily = conn.execute(
            """SELECT DATE(created_at) as day,
               SUM(CASE WHEN transaction_type='deposit' THEN amount ELSE 0 END) as deposits,
               SUM(CASE WHEN transaction_type='withdrawal' THEN amount ELSE 0 END) as withdrawals,
               COUNT(*) as txn_count
               FROM transactions
               WHERE created_at >= DATE('now','-7 days')
               GROUP BY day ORDER BY day"""
        ).fetchall()
        new_members = conn.execute(
            """SELECT DATE(created_at) as day, COUNT(*) as count
               FROM members WHERE is_admin=0
               AND created_at >= DATE('now','-7 days')
               GROUP BY day ORDER BY day"""
        ).fetchall()
        loan_trend = conn.execute(
            """SELECT DATE(applied_date) as day, COUNT(*) as count,
               SUM(amount_requested) as volume
               FROM loan_applications
               WHERE applied_date >= DATE('now','-30 days')
               GROUP BY day ORDER BY day"""
        ).fetchall()
        chama_stats = conn.execute(
            """SELECT COUNT(*) as total,
               SUM(wallet_balance) as total_funds,
               SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) as active
               FROM chamas"""
        ).fetchone()
    return jsonify({
        'daily_transactions': [dict(r) for r in daily],
        'new_members':        [dict(r) for r in new_members],
        'loan_trend':         [dict(r) for r in loan_trend],
        'chama':              dict(chama_stats) if chama_stats else {},
        'generated_at':       datetime.now().isoformat(),
    })


# -- FEATURE 2: Admin individual SMS send ----------------------
@app.route('/admin/sms/send', methods=['POST'])
@admin_required
def admin_sms_send():
    """Send SMS to a specific member."""
    mid_target = request.form.get('member_id')
    message    = request.form.get('message', '').strip()
    if not mid_target or not message:
        flash('Member and message are required.', 'danger')
        return redirect(url_for('admin_sms'))
    try:
        with db_conn() as conn:
            m = conn.execute(
                "SELECT full_name, phone FROM members WHERE member_id=?",
                (mid_target,)
            ).fetchone()
        if not m:
            flash('Member not found.', 'danger')
            return redirect(url_for('admin_sms'))
        ok = sms.send(m['phone'], message)
        if ok:
            flash(f'SMS sent to {m["full_name"]} ({m["phone"]}).', 'success')
            audit_log(session['member_id'], session['full_name'], 'INDIVIDUAL_SMS',
                      details={'target': m['full_name'], 'msg': message[:50]})
        else:
            flash('SMS delivery failed. Check SMS logs.', 'danger')
    except Exception as e:
        flash(f'SMS failed: {e}', 'danger')
    return redirect(url_for('admin_sms'))


# -- FEATURE 3: Admin dividend distribution --------------------
@app.route('/admin/dividends/distribute', methods=['POST'])
@admin_required
def admin_distribute_dividends():
    """Credit dividend to all verified active members based on savings balance."""
    period = request.form.get('period', datetime.now().strftime('%Y-Q%q'))
    rate   = float(request.form.get('rate', get_setting('dividend_rate', '8')) or 8)
    try:
        with db_conn() as conn:
            members = conn.execute(
                """SELECT m.member_id, m.full_name,
                          COALESCE(SUM(sa.balance),0) as total_savings
                   FROM members m
                   JOIN savings_accounts sa ON m.member_id=sa.member_id
                   WHERE m.is_admin=0 AND m.is_verified=1 AND m.is_active=1
                   AND sa.status='active'
                   GROUP BY m.member_id HAVING total_savings > 0"""
            ).fetchall()
            distributed = 0
            for m in members:
                div_amount = round(m['total_savings'] * rate / 100, 2)
                if div_amount < 1:
                    continue
                # Credit to savings account
                acct = conn.execute(
                    "SELECT * FROM savings_accounts WHERE member_id=? AND account_type='regular'",
                    (m['member_id'],)
                ).fetchone()
                if not acct:
                    continue
                ref     = generate_ref('DIV')
                new_bal = acct['balance'] + div_amount
                conn.execute(
                    """INSERT INTO transactions
                       (txn_ref,member_id,account_id,transaction_type,amount,
                        balance_after,payment_method,status,description,initiated_by)
                       VALUES (?,?,?,'deposit',?,?,'internal','completed',?,'admin')""",
                    (ref, m['member_id'], acct['account_id'], div_amount, new_bal,
                     f'Dividend {rate}% - {period}')
                )
                conn.execute(
                    "UPDATE savings_accounts SET balance=? WHERE account_id=?",
                    (new_bal, acct['account_id'])
                )
                conn.execute(
                    "INSERT INTO dividends (member_id,amount,period,status,paid_at) VALUES (?,?,?,'paid',CURRENT_TIMESTAMP)",
                    (m['member_id'], div_amount, period)
                )
                distributed += 1
                notifier.notify(m['member_id'], 'dividend',
                                {'amount': div_amount, 'period': period})
            conn.commit()
        audit_log(session['member_id'], session['full_name'], 'DIVIDEND_DISTRIBUTION',
                  details={'period': period, 'rate': rate, 'members': distributed})
        flash(f'Dividends distributed to {distributed} members at {rate}% for {period}.', 'success')
    except Exception as e:
        flash(f'Dividend distribution failed: {e}', 'danger')
    return redirect(url_for('admin_reports'))


# -- FEATURE 4: Chama M-Pesa STK Push contribution ------------
@app.route('/chama/<int:chama_id>/mpesa/contribute', methods=['POST'])
@login_required
@chama_required
def chama_mpesa_contribute(chama_id):
    """Trigger M-Pesa STK push for a chama contribution."""
    mid    = session['member_id']
    amount = float(request.form.get('amount', 0) or 0)
    month  = request.form.get('cycle_month', datetime.now().strftime('%Y-%m'))
    if amount < 10:
        flash('Minimum contribution amount is KES 10.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    with db_conn() as conn:
        m     = conn.execute("SELECT phone, member_no FROM members WHERE member_id=?", (mid,)).fetchone()
        chama = conn.execute("SELECT name, chama_code FROM chamas WHERE chama_id=?", (chama_id,)).fetchone()
        # Check duplicate
        exists = conn.execute(
            """SELECT id FROM chama_contributions
               WHERE chama_id=? AND member_id=? AND cycle_month=? AND status='completed'""",
            (chama_id, mid, month)
        ).fetchone()
    if exists:
        flash('You have already contributed for this cycle.', 'warning')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    result = mpesa.stk_push(
        m['phone'], amount,
        chama['chama_code'],
        f"Chama contribution - {chama['name'][:18]}", mid
    )
    if result.get('success'):
        # Record pending contribution
        ref = generate_ref('CHC')
        with db_conn() as conn:
            conn.execute(
                """INSERT INTO chama_contributions
                   (contrib_ref,chama_id,member_id,amount,cycle_month,payment_method,status)
                   VALUES (?,?,?,?,?,'mpesa','pending')""",
                (ref, chama_id, mid, amount, month)
            )
            conn.commit()
        flash(f'M-Pesa prompt sent to {m["phone"]}. Enter PIN to complete contribution.', 'success')
    else:
        flash(f'STK push failed: {result.get("error","Unknown error")}', 'danger')
    return redirect(url_for('chama_detail', chama_id=chama_id))


# -- FEATURE 5: Member quick balance API ----------------------
@app.route('/api/member/balance')
@login_required
def api_member_balance():
    """Quick balance check -- used by dashboard real-time updates."""
    mid = session['member_id']
    with db_conn() as conn:
        savings = conn.execute(
            "SELECT COALESCE(SUM(balance),0) as s FROM savings_accounts WHERE member_id=? AND status='active'",
            (mid,)
        ).fetchone()['s']
        loans = conn.execute(
            "SELECT COALESCE(SUM(outstanding),0) as s FROM loans WHERE member_id=? AND status='active'",
            (mid,)
        ).fetchone()['s']
        last_txn = conn.execute(
            "SELECT amount, transaction_type, created_at FROM transactions WHERE member_id=? ORDER BY created_at DESC LIMIT 1",
            (mid,)
        ).fetchone()
    return jsonify({
        'savings':  round(savings, 2),
        'loans':    round(loans, 2),
        'net':      round(savings - loans, 2),
        'last_txn': dict(last_txn) if last_txn else None,
        'ts':       datetime.now().isoformat(),
    })


# -- FEATURE 6: Admin member financial summary export ---------
@app.route('/admin/member/<int:mid>/export')
@admin_required
def admin_member_export(mid):
    """Download full member financial summary as CSV."""
    with db_conn() as conn:
        member = conn.execute("SELECT * FROM members WHERE member_id=?", (mid,)).fetchone()
        if not member:
            abort(404)
        savings  = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?", (mid,)).fetchall()
        loans    = conn.execute(
            """SELECT l.*, la.purpose FROM loans l
               JOIN loan_applications la ON l.application_no=la.application_no
               WHERE l.member_id=?""", (mid,)
        ).fetchall()
        txns     = conn.execute(
            "SELECT * FROM transactions WHERE member_id=? ORDER BY created_at DESC LIMIT 200",
            (mid,)
        ).fetchall()

    out = io.StringIO()
    w   = csv.writer(out)
    w.writerow(['MUSS SACCO - Member Financial Summary'])
    w.writerow([f'Member: {member["full_name"]} | No: {member["member_no"]} | ID: {member["national_id"]}'])
    w.writerow([f'Generated: {datetime.now().strftime("%d %b %Y %H:%M")}'])
    w.writerow([])
    w.writerow(['=== SAVINGS ACCOUNTS ==='])
    w.writerow(['Account No', 'Type', 'Balance', 'Interest Rate', 'Status'])
    for s in savings:
        w.writerow([s['account_no'], s['account_type'], f"KES {s['balance']:,.2f}",
                    f"{s['interest_rate']}%", s['status']])
    w.writerow([])
    w.writerow(['=== ACTIVE LOANS ==='])
    w.writerow(['Application No', 'Principal', 'Outstanding', 'Rate', 'Monthly', 'Purpose'])
    for l in loans:
        w.writerow([l['application_no'], f"KES {l['principal']:,.2f}",
                    f"KES {l['outstanding']:,.2f}", f"{l['interest_rate']}%",
                    f"KES {l['monthly_payment']:,.2f}", l.get('purpose','--')])
    w.writerow([])
    w.writerow(['=== LAST 200 TRANSACTIONS ==='])
    w.writerow(['Date', 'Reference', 'Type', 'Amount', 'Balance After', 'Method', 'Status'])
    for t in txns:
        w.writerow([t['created_at'][:19], t['txn_ref'],
                    t['transaction_type'].upper(), f"KES {t['amount']:,.2f}",
                    f"KES {t['balance_after']:,.2f}", t['payment_method'], t['status']])
    out.seek(0)
    return send_file(
        io.BytesIO(out.getvalue().encode()),
        mimetype='text/csv', as_attachment=True,
        download_name=f"MUSS_{member['member_no']}_Summary_{datetime.now().strftime('%Y%m%d')}.csv"
    )


# -- FEATURE 7: Chama invite link regeneration -----------------
@app.route('/chama/<int:chama_id>/invite/regenerate', methods=['POST'])
@login_required
@chama_required
def chama_regenerate_invite(chama_id):
    """Regenerate invite link -- admin only."""
    mid  = session['member_id']
    role = get_chama_role(chama_id, mid)
    if role != 'admin':
        flash('Only Chama Admin can regenerate invite links.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))
    new_token   = secrets.token_urlsafe(20)
    new_expires = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S')
    with db_conn() as conn:
        conn.execute(
            "UPDATE chamas SET invite_token=?, invite_expires=? WHERE chama_id=?",
            (new_token, new_expires, chama_id)
        )
        conn.commit()
    flash('Invite link regenerated. Valid for 30 days.', 'success')
    return redirect(url_for('chama_detail', chama_id=chama_id))


# -- FEATURE 8: Mark single notification read -----------------
@app.route('/notifications/<int:notif_id>/read', methods=['POST'])
@login_required
def mark_notification_read(notif_id):
    mid = session['member_id']
    with db_conn() as conn:
        conn.execute(
            "UPDATE notifications SET is_read=1 WHERE id=? AND member_id=?",
            (notif_id, mid)
        )
        conn.commit()
    return jsonify({'ok': True})


# -- FEATURE 9: Admin public stats (landing page) --------------
@app.route('/api/public/stats')
def public_stats():
    """Public stats for the landing page -- no auth required."""
    try:
        with db_conn() as conn:
            members  = conn.execute("SELECT COUNT(*) FROM members WHERE is_admin=0 AND is_active=1").fetchone()[0]
            savings  = conn.execute("SELECT COALESCE(SUM(balance),0) FROM savings_accounts WHERE status='active'").fetchone()[0]
            loans_c  = conn.execute("SELECT COUNT(*) FROM loans WHERE status='active'").fetchone()[0]
            chamas_c = conn.execute("SELECT COUNT(*) FROM chamas WHERE status='active'").fetchone()[0]
        return jsonify({
            'active_members':  members,
            'total_savings':   round(savings, 2),
            'active_loans':    loans_c,
            'active_chamas':   chamas_c,
        })
    except Exception:
        return jsonify({'active_members':0,'total_savings':0,'active_loans':0,'active_chamas':0})


# -- FEATURE 10: Chama remove member (admin) ------------------
@app.route('/chama/<int:chama_id>/member/<int:target_id>/remove', methods=['POST'])
@login_required
@chama_required
def chama_remove_member(chama_id, target_id):
    mid  = session['member_id']
    role = get_chama_role(chama_id, mid)
    if role != 'admin':
        flash('Only Chama Admin can remove members.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))
    if target_id == mid:
        flash('You cannot remove yourself as admin.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))
    with db_conn() as conn:
        conn.execute(
            "UPDATE chama_members SET status='exited', exited_at=CURRENT_TIMESTAMP WHERE chama_id=? AND member_id=?",
            (chama_id, target_id)
        )
        conn.commit()
    audit_log(mid, session['full_name'], 'CHAMA_REMOVE_MEMBER',
              details={'chama_id': chama_id, 'removed': target_id})
    flash('Member removed from Chama.', 'success')
    return redirect(url_for('chama_detail', chama_id=chama_id))


# -- FEATURE 11: Chama set payout order -----------------------
@app.route('/chama/<int:chama_id>/payout/order', methods=['POST'])
@login_required
@chama_required
def chama_set_payout_order(chama_id):
    """Admin sets the merry-go-round payout order."""
    mid  = session['member_id']
    role = get_chama_role(chama_id, mid)
    if role not in ('admin', 'treasurer'):
        flash('Only Admin or Treasurer can set payout order.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))
    # Expecting JSON body: {"order": [member_id, member_id, ...]}
    data  = request.get_json() or {}
    order = data.get('order', [])
    with db_conn() as conn:
        for idx, mem_id in enumerate(order, 1):
            conn.execute(
                "UPDATE chama_members SET payout_order=? WHERE chama_id=? AND member_id=?",
                (idx, chama_id, mem_id)
            )
        conn.commit()
    audit_log(mid, session['full_name'], 'CHAMA_SET_PAYOUT_ORDER',
              details={'chama_id': chama_id, 'order': order})
    return jsonify({'ok': True, 'message': f'Payout order set for {len(order)} members.'})


# -- FEATURE 12: Chama record a payout ------------------------
@app.route('/chama/<int:chama_id>/payout/add', methods=['POST'])
@login_required
@chama_required
def chama_add_payout(chama_id):
    """Admin/Treasurer records a merry-go-round payout cycle."""
    mid  = session['member_id']
    role = get_chama_role(chama_id, mid)
    if role not in ('admin', 'treasurer'):
        flash('Only Admin or Treasurer can record payouts.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    target_member = int(request.form.get('member_id', 0))
    cycle         = int(request.form.get('cycle_number', 1))
    amount        = float(request.form.get('amount', 0) or 0)

    if not target_member or amount <= 0:
        flash('Invalid payout details.', 'danger')
        return redirect(url_for('chama_detail', chama_id=chama_id))

    ref = generate_ref('CPO')
    try:
        with db_conn() as conn:
            target = conn.execute("SELECT phone FROM members WHERE member_id=?", (target_member,)).fetchone()
            conn.execute(
                """INSERT INTO chama_payouts
                   (payout_ref,chama_id,member_id,cycle_number,amount,phone,status,approved_by)
                   VALUES (?,?,?,?,?,?,'pending',?)""",
                (ref, chama_id, target_member, cycle, amount,
                 target['phone'] if target else None, mid)
            )
            # Debit from chama wallet
            chama_wallet_debit(conn, chama_id, amount, 'payout', ref,
                               f'Merry-go-round payout cycle {cycle}', mid)
            conn.commit()

        # Trigger M-Pesa payout
        if target and target['phone']:
            result = mpesa.stk_push(target['phone'], amount, ref,
                                    f'Chama payout cycle {cycle}', target_member)
            if result.get('success'):
                with db_conn() as conn:
                    conn.execute(
                        "UPDATE chama_payouts SET status='processing' WHERE payout_ref=?", (ref,)
                    )
                    conn.commit()
                flash(f'Payout of KES {amount:,.2f} initiated via M-Pesa. Ref: {ref}', 'success')
            else:
                flash(f'Payout recorded but M-Pesa push failed: {result.get("error")}', 'warning')
        else:
            flash(f'Payout of KES {amount:,.2f} recorded (no phone for M-Pesa). Ref: {ref}', 'success')

        audit_log(mid, session['full_name'], 'CHAMA_PAYOUT',
                  details={'chama_id': chama_id, 'member': target_member,
                           'amount': amount, 'cycle': cycle})
    except Exception as e:
        flash(f'Payout failed: {e}', 'danger')
    return redirect(url_for('chama_detail', chama_id=chama_id))
    


# --------------- RUN ---------------

if __name__ == '__main__':
    for d in ['instance', 'static/uploads',
              'templates/admin', 'templates/member', 'templates/errors']:
        os.makedirs(d, exist_ok=True)
    app.run(debug=True, host='0.0.0.0', port=5000)
    app.teardown_appcontext(close_db)