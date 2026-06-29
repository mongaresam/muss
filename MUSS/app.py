"""
MUSS SACCO - Muchakos University Savings & Credit Cooperative
Complete System: Member Portal + Admin Panel + M-Pesa + SMS + Email + 2FA
"""

import os, secrets, logging, sqlite3, random, string, requests, smtplib, json, csv, io
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for, session,
                   flash, jsonify, send_file, make_response)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# ==================== FLASK APP ====================

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(32))
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['UPLOAD_FOLDER'] = 'static/uploads'

# ==================== CONFIGURATION ====================

SMTP_SERVER   = os.environ.get('SMTP_SERVER', 'smtp.gmail.com')
SMTP_PORT     = int(os.environ.get('SMTP_PORT', 587))
SMTP_EMAIL    = os.environ.get('SMTP_EMAIL', '')
SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', '')

AT_API_KEY   = os.environ.get('AFRICASTALKING_API_KEY', '')
AT_USERNAME  = os.environ.get('AFRICASTALKING_USERNAME', '')
AT_SHORTCODE = os.environ.get('AFRICASTALKING_SHORT_CODE', '')

MPESA_CONSUMER_KEY    = os.environ.get('MPESA_CONSUMER_KEY', '')
MPESA_CONSUMER_SECRET = os.environ.get('MPESA_CONSUMER_SECRET', '')
MPESA_SHORTCODE       = os.environ.get('MPESA_SHORTCODE', '174379')
MPESA_PASSKEY         = os.environ.get('MPESA_PASSKEY', '')
MPESA_CALLBACK_URL    = os.environ.get('MPESA_CALLBACK_URL', 'https://muss.co.ke/api/mpesa/callback')

EMAILJS_PUBLIC_KEY  = os.environ.get('EMAILJS_PUBLIC_KEY', 'YOUR_KEY')
EMAILJS_SERVICE_ID  = os.environ.get('EMAILJS_SERVICE_ID', 'service_muss')
EMAILJS_TEMPLATE_ID = os.environ.get('EMAILJS_TEMPLATE_ID', 'template_muss')

# ==================== LOGGING ====================

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[logging.FileHandler('muss_sacco.log'), logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# ==================== DATABASE ====================

DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'muss_sacco.db')

def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS members (
        member_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_no TEXT UNIQUE NOT NULL,
        national_id TEXT UNIQUE NOT NULL,
        full_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        phone TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        date_of_birth TEXT,
        gender TEXT,
        address TEXT,
        county TEXT,
        occupation TEXT,
        employer TEXT,
        monthly_income REAL DEFAULT 0,
        google_email TEXT,
        profile_photo TEXT,
        beneficiary_name TEXT,
        beneficiary_phone TEXT,
        beneficiary_relationship TEXT,
        beneficiary_id_no TEXT,
        is_verified INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        is_admin INTEGER DEFAULT 0,
        two_fa_enabled INTEGER DEFAULT 0,
        two_fa_secret TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        last_login TEXT,
        last_ip TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS password_resets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        identifier TEXT NOT NULL,
        otp_code TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS two_fa_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER NOT NULL,
        code TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS savings_accounts (
        account_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER NOT NULL,
        account_type TEXT DEFAULT 'regular',
        balance REAL DEFAULT 0,
        interest_rate REAL DEFAULT 5.0,
        fixed_amount REAL DEFAULT 0,
        fixed_term INTEGER DEFAULT 0,
        fixed_maturity TEXT,
        status TEXT DEFAULT 'active',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(member_id) REFERENCES members(member_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER NOT NULL,
        account_id INTEGER NOT NULL,
        transaction_type TEXT NOT NULL,
        amount REAL NOT NULL,
        balance_after REAL DEFAULT 0,
        payment_method TEXT DEFAULT 'mpesa',
        mpesa_code TEXT,
        mpesa_receipt TEXT,
        status TEXT DEFAULT 'completed',
        description TEXT,
        reference TEXT UNIQUE,
        approved_by INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(member_id) REFERENCES members(member_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS loan_products (
        product_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        min_amount REAL NOT NULL,
        max_amount REAL NOT NULL,
        interest_rate REAL NOT NULL,
        min_term INTEGER NOT NULL,
        max_term INTEGER NOT NULL,
        processing_fee REAL DEFAULT 0,
        max_multiplier REAL DEFAULT 3.0,
        description TEXT,
        is_active INTEGER DEFAULT 1
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS loan_applications (
        loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_no TEXT UNIQUE NOT NULL,
        member_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        amount_requested REAL NOT NULL,
        amount_approved REAL,
        interest_rate REAL,
        term_months INTEGER NOT NULL,
        purpose TEXT,
        guarantor1_id TEXT,
        guarantor2_id TEXT,
        collateral TEXT,
        status TEXT DEFAULT 'pending',
        applied_date TEXT DEFAULT CURRENT_TIMESTAMP,
        reviewed_date TEXT,
        approved_date TEXT,
        disbursed_date TEXT,
        rejected_reason TEXT,
        approved_by INTEGER,
        admin_notes TEXT,
        FOREIGN KEY(member_id) REFERENCES members(member_id),
        FOREIGN KEY(product_id) REFERENCES loan_products(product_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS loans (
        loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_no TEXT UNIQUE NOT NULL,
        member_id INTEGER NOT NULL,
        product_id INTEGER,
        principal REAL NOT NULL,
        interest_rate REAL NOT NULL,
        monthly_payment REAL NOT NULL,
        total_amount REAL NOT NULL,
        amount_paid REAL DEFAULT 0,
        outstanding REAL NOT NULL,
        term_months INTEGER NOT NULL,
        paid_months INTEGER DEFAULT 0,
        start_date TEXT NOT NULL,
        end_date TEXT,
        next_payment_date TEXT,
        status TEXT DEFAULT 'active',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(member_id) REFERENCES members(member_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS loan_repayments (
        repayment_id INTEGER PRIMARY KEY AUTOINCREMENT,
        loan_id INTEGER NOT NULL,
        member_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        principal_paid REAL DEFAULT 0,
        interest_paid REAL DEFAULT 0,
        balance_after REAL DEFAULT 0,
        payment_method TEXT DEFAULT 'mpesa',
        mpesa_code TEXT,
        reference TEXT,
        payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
        status TEXT DEFAULT 'completed',
        FOREIGN KEY(loan_id) REFERENCES loans(loan_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS mpesa_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        checkout_request_id TEXT,
        merchant_request_id TEXT,
        member_id INTEGER,
        phone TEXT,
        amount REAL,
        account_ref TEXT,
        transaction_desc TEXT,
        mpesa_receipt TEXT,
        result_code TEXT,
        result_desc TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        callback_at TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS notifications (
        notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER,
        type TEXT,
        title TEXT,
        message TEXT,
        is_read INTEGER DEFAULT 0,
        sent_via TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(member_id) REFERENCES members(member_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS sms_logs (
        sms_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER,
        phone_number TEXT NOT NULL,
        message TEXT NOT NULL,
        status TEXT DEFAULT 'pending',
        provider TEXT DEFAULT 'africastalking',
        message_id TEXT,
        error_message TEXT,
        sent_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS email_logs (
        email_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER,
        recipient TEXT NOT NULL,
        subject TEXT NOT NULL,
        message TEXT,
        status TEXT DEFAULT 'pending',
        error_message TEXT,
        sent_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS audit_logs (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER,
        action TEXT NOT NULL,
        entity_type TEXT,
        entity_id INTEGER,
        details TEXT,
        ip_address TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS sacco_settings (
        id INTEGER PRIMARY KEY DEFAULT 1,
        sacco_name TEXT DEFAULT 'MUSS - Muchakos University Savings SACCO',
        sacco_email TEXT DEFAULT 'info@muss.co.ke',
        sacco_phone TEXT DEFAULT '+254700000000',
        sacco_address TEXT DEFAULT 'Machakos University, Machakos, Kenya',
        paybill_number TEXT DEFAULT '123456',
        till_number TEXT DEFAULT '5012345',
        loan_interest_rate REAL DEFAULT 12.0,
        savings_interest_rate REAL DEFAULT 5.0,
        shares_interest_rate REAL DEFAULT 8.0,
        max_loan_multiplier REAL DEFAULT 3.0,
        min_savings_for_loan REAL DEFAULT 1000,
        registration_fee REAL DEFAULT 500,
        monthly_contribution REAL DEFAULT 500,
        sms_enabled INTEGER DEFAULT 1,
        email_enabled INTEGER DEFAULT 1,
        mpesa_enabled INTEGER DEFAULT 1,
        two_fa_required INTEGER DEFAULT 0,
        sms_provider TEXT DEFAULT 'africastalking',
        emailjs_public_key TEXT DEFAULT '',
        emailjs_service_id TEXT DEFAULT '',
        emailjs_template_id TEXT DEFAULT '',
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS dividends (
        dividend_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        year INTEGER NOT NULL,
        description TEXT,
        paid_date TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(member_id) REFERENCES members(member_id)
    )''')

    conn.commit()

    # Seed default data
    c.execute("SELECT COUNT(*) FROM sacco_settings")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO sacco_settings DEFAULT VALUES")

    c.execute("SELECT COUNT(*) FROM loan_products")
    if c.fetchone()[0] == 0:
        products = [
            ('Emergency Loan', 1000, 50000, 15, 1, 6, 500, 3.0, 'Quick cash for urgent personal needs'),
            ('School Fees Loan', 5000, 200000, 12, 1, 24, 1000, 3.0, 'Cover tuition and education expenses'),
            ('Business Loan', 10000, 500000, 10, 6, 36, 2000, 3.0, 'Capital to start or expand your business'),
            ('Asset Financing', 20000, 1000000, 9, 12, 48, 5000, 3.0, 'Vehicles, equipment and asset acquisition'),
            ('Development Loan', 50000, 2000000, 8, 12, 60, 10000, 3.0, 'Building, land purchase & development'),
            ('Group Loan', 5000, 300000, 11, 3, 24, 1500, 3.0, 'For self-help groups and chamas'),
        ]
        for p in products:
            c.execute('''INSERT INTO loan_products (name,min_amount,max_amount,interest_rate,
                         min_term,max_term,processing_fee,max_multiplier,description)
                         VALUES (?,?,?,?,?,?,?,?,?)''', p)

    c.execute("SELECT COUNT(*) FROM members WHERE is_admin=1")
    if c.fetchone()[0] == 0:
        c.execute('''INSERT INTO members (member_no,national_id,full_name,email,phone,password_hash,
                     is_verified,is_active,is_admin)
                     VALUES (?,?,?,?,?,?,1,1,1)''',
                  ('ADMIN001','ADMIN000','System Administrator','admin@muss.co.ke',
                   '+254700000000', generate_password_hash('Admin@MUSS2024')))

    conn.commit()
    conn.close()
    logger.info("✅ MUSS SACCO DB initialized")

init_db()

# ==================== SMS ====================

class SMSManager:
    def format_phone(self, phone):
        phone = ''.join(filter(str.isdigit, str(phone)))
        if phone.startswith('0'): phone = '254' + phone[1:]
        elif not phone.startswith('254'): phone = '254' + phone
        return phone

    def send(self, phone, message, member_id=None):
        phone = self.format_phone(phone)
        conn = get_db()
        s = conn.execute("SELECT sms_enabled, sms_provider FROM sacco_settings LIMIT 1").fetchone()
        conn.close()
        if not s or not s['sms_enabled']:
            logger.info(f"[SMS-OFF] {phone}: {message[:40]}")
            self._log(phone, message, 'disabled', member_id)
            return True
        if s['sms_provider'] == 'africastalking' and AT_API_KEY:
            return self._send_at(phone, message, member_id)
        logger.info(f"[SMS-MOCK] {phone}: {message[:80]}")
        self._log(phone, message, 'mock_sent', member_id)
        return True

    def _send_at(self, phone, message, member_id=None):
        try:
            r = requests.post(
                "https://api.africastalking.com/version1/messaging",
                headers={"apiKey": AT_API_KEY, "Content-Type": "application/x-www-form-urlencoded"},
                data={"username": AT_USERNAME, "to": phone, "message": message[:160],
                      "from": AT_SHORTCODE or None},
                timeout=10
            )
            ok = r.status_code == 200 and r.json().get('SMSMessageData', {}).get('Recipients')
            self._log(phone, message, 'sent' if ok else 'failed', member_id,
                      None if ok else r.text[:200])
            return ok
        except Exception as e:
            self._log(phone, message, 'failed', member_id, str(e))
            return False

    def _log(self, phone, message, status, member_id=None, error=None):
        try:
            conn = get_db()
            conn.execute('''INSERT INTO sms_logs (member_id,phone_number,message,status,error_message)
                            VALUES (?,?,?,?,?)''', (member_id, phone, message, status, error))
            conn.commit(); conn.close()
        except: pass

sms = SMSManager()

# ==================== EMAIL ====================

class EmailManager:
    def send(self, to_email, subject, html_body, member_id=None):
        conn = get_db()
        s = conn.execute("SELECT email_enabled FROM sacco_settings LIMIT 1").fetchone()
        conn.close()
        if not s or not s['email_enabled']:
            self._log(to_email, subject, 'disabled', member_id)
            return True
        if not SMTP_EMAIL or not SMTP_PASSWORD:
            logger.info(f"[EMAIL-MOCK] To: {to_email}, Subject: {subject}")
            self._log(to_email, subject, 'mock_sent', member_id)
            return True
        try:
            msg = MIMEMultipart('alternative')
            msg['From'] = f"MUSS SACCO <{SMTP_EMAIL}>"
            msg['To'] = to_email
            msg['Subject'] = subject
            msg.attach(MIMEText(html_body, 'html'))
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as srv:
                srv.starttls()
                srv.login(SMTP_EMAIL, SMTP_PASSWORD)
                srv.send_message(msg)
            self._log(to_email, subject, 'sent', member_id)
            return True
        except Exception as e:
            self._log(to_email, subject, 'failed', member_id, str(e))
            return False

    def _log(self, recipient, subject, status, member_id=None, error=None):
        try:
            conn = get_db()
            conn.execute('''INSERT INTO email_logs (member_id,recipient,subject,status,error_message)
                            VALUES (?,?,?,?,?)''', (member_id, recipient, subject, status, error))
            conn.commit(); conn.close()
        except: pass

    def build_html(self, title, body_html, color='#1d4ed8'):
        return f"""
        <!DOCTYPE html><html><head><meta charset="UTF-8">
        <style>body{{font-family:Arial,sans-serif;margin:0;background:#f8fafc}}
        .wrap{{max-width:600px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,.08)}}
        .hdr{{background:linear-gradient(135deg,{color},{color}cc);padding:30px;text-align:center;color:#fff}}
        .hdr h1{{margin:0;font-size:22px;font-weight:800}}.hdr p{{margin:6px 0 0;opacity:.85;font-size:13px}}
        .body{{padding:30px}}.body h2{{color:#0a1628;font-size:18px}}
        .body p{{color:#374151;line-height:1.7;font-size:14px}}
        .highlight{{background:#eff6ff;border-left:4px solid {color};padding:16px;border-radius:6px;margin:16px 0}}
        .highlight strong{{color:{color};font-size:24px;display:block}}
        .btn{{display:inline-block;background:{color};color:#fff;padding:12px 28px;border-radius:8px;text-decoration:none;font-weight:700;font-size:14px;margin-top:16px}}
        .ftr{{background:#f1f5f9;padding:20px;text-align:center;font-size:12px;color:#94a3b8}}</style></head>
        <body><div class="wrap">
        <div class="hdr"><h1>🏦 MUSS SACCO</h1><p>Muchakos University Savings & Credit Cooperative</p></div>
        <div class="body">{body_html}</div>
        <div class="ftr">© {datetime.now().year} MUSS SACCO · Machakos University · <a href="mailto:info@muss.co.ke">info@muss.co.ke</a><br>
        This is an automated message. Do not reply directly.</div>
        </div></body></html>"""

email_mgr = EmailManager()

# ==================== M-PESA ====================

class MpesaManager:
    def get_token(self):
        if not MPESA_CONSUMER_KEY: return None
        try:
            r = requests.get(
                "https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials",
                auth=(MPESA_CONSUMER_KEY, MPESA_CONSUMER_SECRET), timeout=10
            )
            return r.json().get('access_token')
        except: return None

    def stk_push(self, phone, amount, account_ref, description, member_id=None):
        token = self.get_token()
        if not token:
            logger.info(f"[MPESA-MOCK] STK Push: {phone}, KES {amount}")
            return {'success': True, 'mock': True, 'CheckoutRequestID': f'MOCK_{secrets.token_hex(8)}'}
        try:
            timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
            password = __import__('base64').b64encode(
                f"{MPESA_SHORTCODE}{MPESA_PASSKEY}{timestamp}".encode()
            ).decode()
            phone_fmt = '254' + str(phone).lstrip('0').lstrip('+254')
            r = requests.post(
                "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={
                    "BusinessShortCode": MPESA_SHORTCODE,
                    "Password": password,
                    "Timestamp": timestamp,
                    "TransactionType": "CustomerPayBillOnline",
                    "Amount": int(amount),
                    "PartyA": phone_fmt,
                    "PartyB": MPESA_SHORTCODE,
                    "PhoneNumber": phone_fmt,
                    "CallBackURL": MPESA_CALLBACK_URL,
                    "AccountReference": account_ref,
                    "TransactionDesc": description
                },
                timeout=30
            )
            data = r.json()
            if data.get('ResponseCode') == '0':
                # Log pending transaction
                conn = get_db()
                conn.execute('''INSERT INTO mpesa_transactions
                    (checkout_request_id,merchant_request_id,member_id,phone,amount,account_ref,transaction_desc,status)
                    VALUES (?,?,?,?,?,?,?,?)''',
                    (data['CheckoutRequestID'], data['MerchantRequestID'], member_id,
                     phone, amount, account_ref, description, 'pending'))
                conn.commit(); conn.close()
                return {'success': True, **data}
            return {'success': False, 'error': data.get('errorMessage', 'STK Push failed')}
        except Exception as e:
            return {'success': False, 'error': str(e)}

mpesa = MpesaManager()

# ==================== NOTIFICATIONS ====================

def notify(member_id, notif_type, data={}):
    conn = get_db()
    m = conn.execute("SELECT full_name,email,phone,member_no FROM members WHERE member_id=?", (member_id,)).fetchone()
    conn.close()
    if not m: return

    name = m['full_name']
    sms_msg = None
    email_subj = None
    email_html = None

    if notif_type == 'welcome':
        sms_msg = f"MUSS SACCO: Welcome {name}! Account created. No: {m['member_no']}. Login: muss.co.ke"
        email_subj = "Welcome to MUSS SACCO!"
        email_html = email_mgr.build_html("Welcome!", f"""
        <h2>Welcome, {name}! 🎉</h2>
        <p>Your MUSS SACCO account has been successfully created.</p>
        <div class="highlight"><strong>{m['member_no']}</strong>Your Member Number</div>
        <p>Your account is pending admin verification. You will be notified once verified.</p>
        <a href="https://muss.co.ke/login" class="btn">Login to Dashboard</a>""")

    elif notif_type == 'verified':
        sms_msg = f"MUSS SACCO: {name}, your account is now VERIFIED! You can access all features. Login: muss.co.ke"
        email_subj = "Account Verified ✅"
        email_html = email_mgr.build_html("Account Verified", f"""
        <h2>Account Verified, {name}! ✅</h2>
        <p>Great news! Your MUSS SACCO account has been verified by our team.</p>
        <p>You can now start saving, apply for loans, and access all SACCO services.</p>
        <a href="https://muss.co.ke/dashboard" class="btn">Go to Dashboard</a>""", '#10b981')

    elif notif_type == 'deposit':
        amt = data.get('amount', 0)
        bal = data.get('balance', 0)
        ref = data.get('reference', '')
        sms_msg = f"MUSS SACCO: KES {amt:,.0f} deposited to your account. Balance: KES {bal:,.0f}. Ref: {ref}"
        email_subj = f"Deposit Confirmed - KES {amt:,.0f}"
        email_html = email_mgr.build_html("Deposit Confirmed", f"""
        <h2>Deposit Confirmed 💰</h2>
        <p>Dear {name},</p>
        <div class="highlight"><strong>KES {amt:,.2f}</strong>Amount Deposited</div>
        <p><strong>Reference:</strong> {ref}<br>
        <strong>New Balance:</strong> KES {bal:,.2f}<br>
        <strong>Date:</strong> {datetime.now().strftime('%d %b %Y, %H:%M')}</p>
        <a href="https://muss.co.ke/savings" class="btn">View Account</a>""")

    elif notif_type == 'loan_approved':
        amt = data.get('amount', 0)
        loan_id = data.get('loan_id', '')
        sms_msg = f"MUSS SACCO: LOAN APPROVED! KES {amt:,.0f} approved. Ref: {loan_id}. Funds disbursed to your M-Pesa. Welcome!"
        email_subj = f"🎉 Loan Approved - KES {amt:,.0f}"
        email_html = email_mgr.build_html("Loan Approved!", f"""
        <h2>Loan Approved, {name}! 🎉</h2>
        <div class="highlight"><strong>KES {amt:,.2f}</strong>Approved Amount</div>
        <p><strong>Loan Reference:</strong> {loan_id}<br>
        <strong>Status:</strong> Disbursed to your M-Pesa<br>
        <strong>Date:</strong> {datetime.now().strftime('%d %b %Y')}</p>
        <p>Please check your repayment schedule in your dashboard.</p>
        <a href="https://muss.co.ke/loans" class="btn">View Loan Details</a>""", '#10b981')

    elif notif_type == 'loan_rejected':
        amt = data.get('amount', 0)
        reason = data.get('reason', 'Does not meet requirements')
        sms_msg = f"MUSS SACCO: Loan application for KES {amt:,.0f} was DECLINED. Reason: {reason[:60]}. Contact us for assistance."
        email_subj = "Loan Application Update"
        email_html = email_mgr.build_html("Loan Application Update", f"""
        <h2>Loan Application Update</h2>
        <p>Dear {name},</p>
        <p>We regret to inform you that your loan application for <strong>KES {amt:,.0f}</strong> was not approved.</p>
        <div class="highlight" style="border-color:#ef4444"><strong style="color:#ef4444;font-size:14px">{reason}</strong>Reason</div>
        <p>You may reapply after 30 days or contact our office for guidance.</p>""", '#ef4444')

    elif notif_type == 'repayment':
        amt = data.get('amount', 0)
        bal = data.get('outstanding', 0)
        sms_msg = f"MUSS SACCO: Loan payment of KES {amt:,.0f} received. Outstanding: KES {bal:,.0f}. Thank you!"
        email_subj = f"Loan Repayment Confirmed - KES {amt:,.0f}"
        email_html = email_mgr.build_html("Repayment Confirmed", f"""
        <h2>Payment Received ✅</h2>
        <p>Dear {name},</p>
        <div class="highlight"><strong>KES {amt:,.2f}</strong>Payment Received</div>
        <p><strong>Remaining Balance:</strong> KES {bal:,.2f}<br>
        <strong>Date:</strong> {datetime.now().strftime('%d %b %Y, %H:%M')}</p>""")

    elif notif_type == 'otp':
        otp = data.get('otp', '')
        sms_msg = f"MUSS SACCO: Your verification code is {otp}. Valid 5 minutes. DO NOT share."
        email_subj = "MUSS SACCO - Verification Code"
        email_html = email_mgr.build_html("Verification Code", f"""
        <h2>Verification Code</h2>
        <p>Dear {name},</p>
        <p>Your one-time verification code is:</p>
        <div class="highlight" style="text-align:center"><strong style="font-size:40px;letter-spacing:8px">{otp}</strong></div>
        <p style="color:#ef4444;font-size:13px">⚠️ This code expires in 5 minutes. Do not share it with anyone.</p>""")

    if sms_msg and m['phone']:
        sms.send(m['phone'], sms_msg, member_id)
    if email_subj and m['email']:
        email_mgr.send(m['email'], email_subj, email_html, member_id)

    # In-app notification
    try:
        conn = get_db()
        titles = {'welcome':'Welcome!','verified':'Account Verified','deposit':'Deposit Confirmed',
                  'loan_approved':'Loan Approved','loan_rejected':'Loan Update','repayment':'Payment Received','otp':'Verification Code'}
        conn.execute('''INSERT INTO notifications (member_id,type,title,message)
                        VALUES (?,?,?,?)''',
                     (member_id, notif_type, titles.get(notif_type,'Notification'), sms_msg or email_subj or 'Update'))
        conn.commit(); conn.close()
    except: pass

# ==================== AUTH DECORATORS ====================

def login_required(f):
    @wraps(f)
    def decorated(*a, **kw):
        if 'member_id' not in session:
            flash('Please login to continue.', 'warning')
            return redirect(url_for('login'))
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

# ==================== HELPERS ====================

def gen_member_no():
    conn = get_db()
    r = conn.execute("SELECT member_no FROM members WHERE is_admin=0 ORDER BY member_id DESC LIMIT 1").fetchone()
    conn.close()
    n = 1
    if r:
        try: n = int(r['member_no'].replace('MUSS','')) + 1
        except: pass
    return f"MUSS{n:06d}"

def gen_ref(prefix='TXN'):
    return f"{prefix}{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(100,999)}"

def gen_otp():
    return ''.join([str(random.randint(0,9)) for _ in range(6)])

def store_otp(identifier, otp):
    conn = get_db()
    conn.execute("DELETE FROM password_resets WHERE identifier=?", (identifier,))
    conn.execute('''INSERT INTO password_resets (identifier,otp_code,expires_at)
                    VALUES (?,?,?)''',
                 (identifier, otp, (datetime.now()+timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit(); conn.close()

def verify_otp(identifier, otp):
    conn = get_db()
    r = conn.execute('''SELECT * FROM password_resets WHERE identifier=? AND otp_code=?
                        AND expires_at > datetime('now') AND used=0 LIMIT 1''',
                     (identifier, otp)).fetchone()
    conn.close()
    return r is not None

def calc_eligibility(member_id):
    conn = get_db()
    sav = conn.execute("SELECT SUM(balance) as t FROM savings_accounts WHERE member_id=? AND status='active'",
                       (member_id,)).fetchone()
    m = conn.execute("SELECT monthly_income FROM members WHERE member_id=?", (member_id,)).fetchone()
    s = conn.execute("SELECT max_loan_multiplier FROM sacco_settings LIMIT 1").fetchone()
    existing = conn.execute("SELECT SUM(outstanding) as t FROM loans WHERE member_id=? AND status='active'",
                            (member_id,)).fetchone()
    conn.close()
    total_sav = sav['t'] or 0
    income = m['monthly_income'] if m else 0
    mult = s['max_loan_multiplier'] if s else 3
    max_el = max(total_sav * mult, (income or 0) * 6)
    outstanding = existing['t'] or 0
    return {'total_savings': total_sav, 'max_eligible': max_el,
            'available': max(0, max_el - outstanding), 'outstanding': outstanding}

def calc_emi(principal, rate_pa, term_months):
    if rate_pa <= 0: return principal / term_months
    r = rate_pa / 100 / 12
    return principal * r * (1+r)**term_months / ((1+r)**term_months - 1)

def get_settings():
    conn = get_db()
    s = conn.execute("SELECT * FROM sacco_settings LIMIT 1").fetchone()
    conn.close()
    return s

def audit(member_id, action, entity_type=None, entity_id=None, details=None):
    try:
        conn = get_db()
        conn.execute('''INSERT INTO audit_logs (member_id,action,entity_type,entity_id,details,ip_address)
                        VALUES (?,?,?,?,?,?)''',
                     (member_id, action, entity_type, entity_id, details,
                      request.remote_addr if request else None))
        conn.commit(); conn.close()
    except: pass

# ==================== CONTEXT PROCESSORS ====================

@app.context_processor
def inject_globals():
    settings = get_settings()
    unread = 0
    if 'member_id' in session:
        conn = get_db()
        r = conn.execute("SELECT COUNT(*) FROM notifications WHERE member_id=? AND is_read=0",
                         (session['member_id'],)).fetchone()
        conn.close()
        unread = r[0] if r else 0
    return dict(settings=settings, unread_count=unread,
                current_year=datetime.now().year,
                today=datetime.now().strftime('%Y-%m-%d'),
                now=datetime.now(),
                emailjs_public_key=EMAILJS_PUBLIC_KEY,
                emailjs_service_id=EMAILJS_SERVICE_ID,
                emailjs_template_id=EMAILJS_TEMPLATE_ID)

# ==================== PUBLIC ROUTES ====================

@app.route('/')
def index():
    if 'member_id' in session:
        return redirect(url_for('admin_dashboard' if session.get('is_admin') else 'dashboard'))
    conn = get_db()
    settings = conn.execute("SELECT * FROM sacco_settings LIMIT 1").fetchone()
    total_members = conn.execute("SELECT COUNT(*) FROM members WHERE is_admin=0").fetchone()[0]
    total_savings = conn.execute("SELECT SUM(balance) FROM savings_accounts").fetchone()[0] or 0
    conn.close()
    return render_template('index.html', settings=settings,
                           total_members=total_members, total_savings=total_savings)

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        identifier = request.form.get('identifier','').strip()
        password = request.form.get('password','')

        conn = get_db()
        member = conn.execute('''SELECT * FROM members WHERE
            (member_no=? OR email=? OR national_id=? OR phone=?)''',
            (identifier,)*4).fetchone()
        conn.close()

        if member and check_password_hash(member['password_hash'], password):
            if not member['is_active']:
                flash('Account deactivated. Contact admin.', 'danger')
            elif not member['is_verified'] and not member['is_admin']:
                flash('Account pending verification. Please wait.', 'warning')
            else:
                # Check 2FA
                conn = get_db()
                s = conn.execute("SELECT two_fa_required FROM sacco_settings LIMIT 1").fetchone()
                conn.close()
                needs_2fa = member['two_fa_enabled'] or (s and s['two_fa_required'])

                if needs_2fa:
                    otp = gen_otp()
                    store_otp(f"2fa_{member['member_id']}", otp)
                    notify(member['member_id'], 'otp', {'otp': otp})
                    session['pending_2fa'] = member['member_id']
                    flash('Verification code sent to your phone/email.', 'info')
                    return redirect(url_for('verify_2fa'))
                else:
                    _do_login(member)
                    return redirect(url_for('admin_dashboard' if member['is_admin'] else 'dashboard'))
        else:
            flash('Invalid credentials. Please try again.', 'danger')
            audit(None, 'failed_login', details=f"identifier={identifier}")

    return render_template('login.html')

def _do_login(member):
    session.permanent = True
    session['member_id'] = member['member_id']
    session['full_name'] = member['full_name']
    session['member_no'] = member['member_no']
    session['is_admin'] = bool(member['is_admin'])
    session['email'] = member['email']
    session['phone'] = member['phone']
    conn = get_db()
    conn.execute("UPDATE members SET last_login=?,last_ip=? WHERE member_id=?",
                 (datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                  request.remote_addr, member['member_id']))
    conn.commit(); conn.close()
    flash(f"Welcome back, {member['full_name'].split()[0]}! 👋", 'success')
    audit(member['member_id'], 'login')

@app.route('/verify-2fa', methods=['GET','POST'])
def verify_2fa():
    if 'pending_2fa' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        otp = request.form.get('otp','').strip()
        member_id = session['pending_2fa']
        if verify_otp(f"2fa_{member_id}", otp):
            conn = get_db()
            member = conn.execute("SELECT * FROM members WHERE member_id=?", (member_id,)).fetchone()
            conn.close()
            session.pop('pending_2fa', None)
            _do_login(member)
            return redirect(url_for('admin_dashboard' if member['is_admin'] else 'dashboard'))
        else:
            flash('Invalid or expired code. Try again.', 'danger')
    return render_template('verify_2fa.html')

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        data = {k: request.form.get(k,'').strip() for k in [
            'full_name','national_id','email','phone','password','confirm_password',
            'date_of_birth','gender','address','county','occupation','employer',
            'monthly_income','google_email','beneficiary_name','beneficiary_phone',
            'beneficiary_relationship','beneficiary_id_no'
        ]}

        if data['password'] != data['confirm_password']:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html')
        if len(data['password']) < 8:
            flash('Password must be at least 8 characters.', 'danger')
            return render_template('register.html')
        if not data['national_id'].isdigit() or len(data['national_id']) != 8:
            flash('National ID must be 8 digits.', 'danger')
            return render_template('register.html')

        conn = get_db()
        exists = conn.execute("SELECT 1 FROM members WHERE national_id=? OR email=? OR phone=?",
                              (data['national_id'], data['email'], data['phone'])).fetchone()
        if exists:
            conn.close()
            flash('Member with this ID, email, or phone already exists.', 'danger')
            return render_template('register.html')

        member_no = gen_member_no()
        try:
            conn.execute('''INSERT INTO members (member_no,national_id,full_name,email,phone,
                password_hash,date_of_birth,gender,address,county,occupation,employer,
                monthly_income,google_email,beneficiary_name,beneficiary_phone,
                beneficiary_relationship,beneficiary_id_no)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (member_no, data['national_id'], data['full_name'], data['email'],
                 data['phone'], generate_password_hash(data['password']),
                 data['date_of_birth'], data['gender'], data['address'], data['county'],
                 data['occupation'], data['employer'],
                 float(data['monthly_income']) if data['monthly_income'] else 0,
                 data['google_email'], data['beneficiary_name'], data['beneficiary_phone'],
                 data['beneficiary_relationship'], data['beneficiary_id_no']))
            member_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute('''INSERT INTO savings_accounts (member_id,account_type,balance,interest_rate)
                            VALUES (?,?,?,?)''', (member_id,'regular',0,5.0))
            conn.execute('''INSERT INTO savings_accounts (member_id,account_type,balance,interest_rate)
                            VALUES (?,?,?,?)''', (member_id,'shares',0,8.0))
            conn.commit()
            notify(member_id, 'welcome')
            flash(f'Registration successful! Your member number is {member_no}. Await admin verification.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            flash(f'Registration error: {str(e)}', 'danger')
        finally:
            conn.close()
    return render_template('register.html')

@app.route('/forgot-password', methods=['GET','POST'])
def forgot_password():
    if request.method == 'POST':
        identifier = request.form.get('identifier','').strip()
        conn = get_db()
        member = conn.execute("SELECT * FROM members WHERE email=? OR phone=?",
                              (identifier, identifier)).fetchone()
        conn.close()
        if not member:
            flash('No account found with that email or phone.', 'danger')
            return render_template('forgot_password.html')
        otp = gen_otp()
        store_otp(identifier, otp)
        notify(member['member_id'], 'otp', {'otp': otp})
        session['reset_identifier'] = identifier
        session['reset_member_id'] = member['member_id']
        flash('Verification code sent to your phone and email.', 'success')
        return redirect(url_for('reset_password'))
    return render_template('forgot_password.html')

@app.route('/reset-password', methods=['GET','POST'])
def reset_password():
    if 'reset_identifier' not in session:
        return redirect(url_for('forgot_password'))
    if request.method == 'POST':
        otp = request.form.get('otp','').strip()
        new_pass = request.form.get('new_password','')
        identifier = session['reset_identifier']
        if not verify_otp(identifier, otp):
            flash('Invalid or expired code.', 'danger')
            return render_template('reset_password.html')
        conn = get_db()
        conn.execute("UPDATE members SET password_hash=? WHERE email=? OR phone=?",
                     (generate_password_hash(new_pass), identifier, identifier))
        conn.execute("UPDATE password_resets SET used=1 WHERE identifier=?", (identifier,))
        conn.commit(); conn.close()
        session.pop('reset_identifier', None)
        session.pop('reset_member_id', None)
        flash('Password reset successfully! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html')

@app.route('/logout')
def logout():
    if 'member_id' in session:
        audit(session['member_id'], 'logout')
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

# ==================== MEMBER ROUTES ====================

@app.route('/dashboard')
@login_required
def dashboard():
    mid = session['member_id']
    conn = get_db()
    member = conn.execute("SELECT * FROM members WHERE member_id=?", (mid,)).fetchone()
    accounts = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?", (mid,)).fetchall()
    total_savings = sum(a['balance'] for a in accounts)
    active_loans = conn.execute('''SELECT l.*,lp.name as product_name
                                   FROM loans l LEFT JOIN loan_products lp ON l.product_id=lp.product_id
                                   WHERE l.member_id=? AND l.status='active'
                                   ORDER BY l.next_payment_date ASC''', (mid,)).fetchall()
    total_loan = sum(l['outstanding'] for l in active_loans)
    recent_txns = conn.execute('''SELECT t.*,sa.account_type FROM transactions t
                                  JOIN savings_accounts sa ON t.account_id=sa.account_id
                                  WHERE t.member_id=? ORDER BY t.created_at DESC LIMIT 8''', (mid,)).fetchall()
    pending_apps = conn.execute('''SELECT la.*,lp.name as product_name
                                   FROM loan_applications la JOIN loan_products lp ON la.product_id=lp.product_id
                                   WHERE la.member_id=? AND la.status='pending'
                                   ORDER BY la.applied_date DESC''', (mid,)).fetchall()
    notifications = conn.execute('''SELECT * FROM notifications WHERE member_id=?
                                    ORDER BY created_at DESC LIMIT 10''', (mid,)).fetchall()
    conn.close()
    el = calc_eligibility(mid)
    return render_template('member/dashboard.html',
                           member=member, accounts=accounts,
                           total_savings=total_savings, active_loans=active_loans,
                           total_loan=total_loan, recent_txns=recent_txns,
                           pending_apps=pending_apps, notifications=notifications,
                           eligibility=el)

@app.route('/savings')
@login_required
def savings():
    mid = session['member_id']
    conn = get_db()
    accounts = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?", (mid,)).fetchall()
    filter_type = request.args.get('type','all')
    filter_date = request.args.get('date','')
    q = '''SELECT t.*,sa.account_type FROM transactions t
           JOIN savings_accounts sa ON t.account_id=sa.account_id WHERE t.member_id=?'''
    params = [mid]
    if filter_type != 'all':
        q += ' AND t.transaction_type=?'; params.append(filter_type)
    if filter_date:
        q += ' AND DATE(t.created_at)=?'; params.append(filter_date)
    q += ' ORDER BY t.created_at DESC LIMIT 100'
    transactions = conn.execute(q, params).fetchall()
    settings = conn.execute("SELECT * FROM sacco_settings LIMIT 1").fetchone()
    conn.close()
    return render_template('member/savings.html', accounts=accounts,
                           transactions=transactions, settings=settings,
                           filter_type=filter_type, filter_date=filter_date)

@app.route('/deposit', methods=['GET','POST'])
@login_required
def deposit():
    mid = session['member_id']
    if request.method == 'POST':
        amount = float(request.form.get('amount',0))
        account_id = int(request.form.get('account_id',0))
        method = request.form.get('payment_method','mpesa')
        mpesa_code = request.form.get('mpesa_code','').strip()
        desc = request.form.get('description','Savings Deposit')

        if amount <= 0:
            flash('Invalid amount.', 'danger')
            return redirect(url_for('savings'))

        conn = get_db()
        acc = conn.execute("SELECT * FROM savings_accounts WHERE account_id=? AND member_id=?",
                           (account_id, mid)).fetchone()
        if not acc:
            flash('Account not found.', 'danger')
            conn.close()
            return redirect(url_for('savings'))

        new_bal = acc['balance'] + amount
        ref = gen_ref('DEP')
        conn.execute('''INSERT INTO transactions (member_id,account_id,transaction_type,amount,
            balance_after,payment_method,mpesa_code,description,reference,status)
            VALUES (?,?,?,?,?,?,?,?,?,?)''',
            (mid,account_id,'deposit',amount,new_bal,method,mpesa_code,desc,ref,'completed'))
        conn.execute("UPDATE savings_accounts SET balance=? WHERE account_id=?", (new_bal,account_id))
        conn.commit(); conn.close()
        notify(mid,'deposit',{'amount':amount,'balance':new_bal,'reference':ref})
        audit(mid,'deposit',entity_type='transaction',details=f"KES {amount:,.0f} via {method}")
        flash(f'Deposit of KES {amount:,.2f} successful! Reference: {ref}', 'success')
        return redirect(url_for('savings'))

    conn = get_db()
    accounts = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?", (mid,)).fetchall()
    settings = conn.execute("SELECT * FROM sacco_settings LIMIT 1").fetchone()
    conn.close()
    return render_template('member/deposit.html', accounts=accounts, settings=settings)

@app.route('/api/mpesa/stk', methods=['POST'])
@login_required
def mpesa_stk():
    mid = session['member_id']
    data = request.get_json()
    phone = data.get('phone', session.get('phone',''))
    amount = float(data.get('amount', 0))
    account_id = data.get('account_id')
    if amount <= 0:
        return jsonify({'success':False,'error':'Invalid amount'})
    result = mpesa.stk_push(phone, amount, f"MUSS-{session['member_no']}", "MUSS SACCO Savings", mid)
    return jsonify(result)

@app.route('/api/mpesa/callback', methods=['POST'])
def mpesa_callback():
    data = request.get_json()
    callback = data.get('Body',{}).get('stkCallback',{})
    checkout_id = callback.get('CheckoutRequestID')
    result_code = callback.get('ResultCode')
    result_desc = callback.get('ResultDesc')
    receipt = None
    amount = None
    if result_code == 0:
        items = callback.get('CallbackMetadata',{}).get('Item',[])
        for item in items:
            if item['Name'] == 'MpesaReceiptNumber': receipt = item.get('Value')
            if item['Name'] == 'Amount': amount = item.get('Value')
    conn = get_db()
    txn = conn.execute("SELECT * FROM mpesa_transactions WHERE checkout_request_id=?",
                       (checkout_id,)).fetchone()
    if txn and result_code == 0 and txn['member_id']:
        # Auto-post deposit
        member_id = txn['member_id']
        acc = conn.execute("SELECT * FROM savings_accounts WHERE member_id=? AND account_type='regular'",
                           (member_id,)).fetchone()
        if acc:
            new_bal = acc['balance'] + (amount or txn['amount'])
            ref = gen_ref('MPE')
            conn.execute('''INSERT INTO transactions (member_id,account_id,transaction_type,amount,
                balance_after,payment_method,mpesa_code,description,reference,status)
                VALUES (?,?,?,?,?,?,?,?,?,?)''',
                (member_id,acc['account_id'],'deposit',amount or txn['amount'],
                 new_bal,'mpesa',receipt,f"M-Pesa Deposit",ref,'completed'))
            conn.execute("UPDATE savings_accounts SET balance=? WHERE account_id=?",
                         (new_bal,acc['account_id']))
            notify(member_id,'deposit',{'amount':amount or txn['amount'],'balance':new_bal,'reference':receipt or ref})
    conn.execute('''UPDATE mpesa_transactions SET mpesa_receipt=?,result_code=?,result_desc=?,
                    status=?,callback_at=? WHERE checkout_request_id=?''',
                 (receipt,str(result_code),result_desc,
                  'completed' if result_code==0 else 'failed',
                  datetime.now().strftime('%Y-%m-%d %H:%M:%S'),checkout_id))
    conn.commit(); conn.close()
    return jsonify({'ResultCode':0,'ResultDesc':'Accepted'})

@app.route('/loans')
@login_required
def loans():
    mid = session['member_id']
    conn = get_db()
    active_loans = conn.execute('''SELECT l.*,lp.name as product_name
                                   FROM loans l LEFT JOIN loan_products lp ON l.product_id=lp.product_id
                                   WHERE l.member_id=? ORDER BY l.status,l.next_payment_date''', (mid,)).fetchall()
    applications = conn.execute('''SELECT la.*,lp.name as product_name
                                   FROM loan_applications la JOIN loan_products lp ON la.product_id=lp.product_id
                                   WHERE la.member_id=? ORDER BY la.applied_date DESC''', (mid,)).fetchall()
    conn.close()
    el = calc_eligibility(mid)
    return render_template('member/loans.html', active_loans=active_loans,
                           applications=applications, eligibility=el)

@app.route('/apply-loan', methods=['GET','POST'])
@login_required
def apply_loan():
    mid = session['member_id']
    el = calc_eligibility(mid)
    conn = get_db()
    products = conn.execute("SELECT * FROM loan_products WHERE is_active=1").fetchall()

    if request.method == 'POST':
        product_id = int(request.form.get('product_id',0))
        amount = float(request.form.get('amount',0))
        term = int(request.form.get('term',12))
        purpose = request.form.get('purpose','')
        guarantor1 = request.form.get('guarantor1_id','')
        guarantor2 = request.form.get('guarantor2_id','')
        collateral = request.form.get('collateral','')

        product = conn.execute("SELECT * FROM loan_products WHERE product_id=?", (product_id,)).fetchone()
        if not product:
            flash('Invalid loan product.', 'danger')
        elif amount < product['min_amount'] or amount > product['max_amount']:
            flash(f"Amount must be between KES {product['min_amount']:,.0f} and KES {product['max_amount']:,.0f}", 'danger')
        elif amount > el['available']:
            flash(f"Amount exceeds your eligibility of KES {el['available']:,.0f}", 'danger')
        else:
            app_no = gen_ref('LN')
            conn.execute('''INSERT INTO loan_applications (application_no,member_id,product_id,
                amount_requested,term_months,purpose,guarantor1_id,guarantor2_id,collateral)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                (app_no,mid,product_id,amount,term,purpose,guarantor1,guarantor2,collateral))
            conn.commit()
            audit(mid,'loan_applied',entity_type='loan_application',details=f"KES {amount:,.0f} - {purpose}")
            flash(f'Application submitted! Reference: {app_no}. We will review within 24 hours.', 'success')
            conn.close()
            return redirect(url_for('loans'))

    conn.close()
    return render_template('member/apply_loan.html', products=products, eligibility=el)

@app.route('/api/loan-calculator', methods=['POST'])
def loan_calculator():
    data = request.get_json()
    principal = float(data.get('principal',0))
    rate = float(data.get('rate',12))
    term = int(data.get('term',12))
    if principal <= 0 or term <= 0:
        return jsonify({'error':'Invalid inputs'})
    emi = calc_emi(principal, rate, term)
    total = emi * term
    interest = total - principal
    schedule = []
    balance = principal
    for i in range(1, term+1):
        int_pay = balance * (rate/100/12)
        prin_pay = emi - int_pay
        balance -= prin_pay
        due = (datetime.now() + timedelta(days=30*i)).strftime('%b %Y')
        schedule.append({'month':i,'due_date':due,'payment':round(emi,2),
                         'principal':round(prin_pay,2),'interest':round(int_pay,2),
                         'balance':round(max(0,balance),2)})
    return jsonify({'emi':round(emi,2),'total':round(total,2),'interest':round(interest,2),
                    'schedule':schedule[:6]})

@app.route('/loan/<int:loan_id>/repay', methods=['POST'])
@login_required
def repay_loan(loan_id):
    mid = session['member_id']
    amount = float(request.form.get('amount',0))
    method = request.form.get('payment_method','mpesa')
    mpesa_code = request.form.get('mpesa_code','')
    conn = get_db()
    loan = conn.execute("SELECT * FROM loans WHERE loan_id=? AND member_id=?", (loan_id,mid)).fetchone()
    if not loan:
        flash('Loan not found.', 'danger')
        conn.close()
        return redirect(url_for('loans'))
    if amount > loan['outstanding']:
        amount = loan['outstanding']
    int_pay = (loan['outstanding'] * loan['interest_rate']/100/12)
    prin_pay = min(amount - int_pay, loan['outstanding'] - int_pay)
    new_outstanding = max(0, loan['outstanding'] - amount)
    new_paid = loan['amount_paid'] + amount
    new_status = 'completed' if new_outstanding <= 1 else 'active'
    ref = gen_ref('REP')
    conn.execute('''INSERT INTO loan_repayments (loan_id,member_id,amount,principal_paid,
        interest_paid,balance_after,payment_method,mpesa_code,reference)
        VALUES (?,?,?,?,?,?,?,?,?)''',
        (loan_id,mid,amount,max(0,prin_pay),int_pay,new_outstanding,method,mpesa_code,ref))
    conn.execute('''UPDATE loans SET amount_paid=?,outstanding=?,status=?,paid_months=paid_months+1,
        next_payment_date=? WHERE loan_id=?''',
        (new_paid,new_outstanding,new_status,
         (datetime.now()+timedelta(days=30)).strftime('%Y-%m-%d'),loan_id))
    conn.commit()
    notify(mid,'repayment',{'amount':amount,'outstanding':new_outstanding})
    audit(mid,'loan_repayment',entity_type='loan',entity_id=loan_id,details=f"KES {amount:,.0f}")
    msg = 'Loan fully repaid! Congratulations! 🎉' if new_status=='completed' else f'KES {amount:,.2f} repayment confirmed.'
    flash(msg, 'success')
    conn.close()
    return redirect(url_for('loans'))

@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    mid = session['member_id']
    conn = get_db()
    if request.method == 'POST':
        fields = ['full_name','phone','address','county','occupation','employer',
                  'monthly_income','google_email','date_of_birth','gender',
                  'beneficiary_name','beneficiary_phone','beneficiary_relationship','beneficiary_id_no']
        data = {f: request.form.get(f,'').strip() for f in fields}

        # Handle photo upload
        photo_path = None
        if 'profile_photo' in request.files:
            f = request.files['profile_photo']
            if f and f.filename:
                fname = secure_filename(f"{mid}_{secrets.token_hex(4)}.jpg")
                os.makedirs('static/uploads', exist_ok=True)
                f.save(f"static/uploads/{fname}")
                photo_path = fname

        # Handle password change
        cur_pass = request.form.get('current_password','')
        new_pass = request.form.get('new_password','')
        if cur_pass and new_pass:
            member = conn.execute("SELECT password_hash FROM members WHERE member_id=?", (mid,)).fetchone()
            if check_password_hash(member['password_hash'], cur_pass):
                conn.execute("UPDATE members SET password_hash=? WHERE member_id=?",
                             (generate_password_hash(new_pass), mid))
                flash('Password updated successfully!', 'success')
            else:
                flash('Current password is incorrect.', 'danger')

        update_q = '''UPDATE members SET full_name=?,phone=?,address=?,county=?,occupation=?,
            employer=?,monthly_income=?,google_email=?,date_of_birth=?,gender=?,
            beneficiary_name=?,beneficiary_phone=?,beneficiary_relationship=?,beneficiary_id_no=?'''
        params = [data['full_name'],data['phone'],data['address'],data['county'],
                  data['occupation'],data['employer'],
                  float(data['monthly_income']) if data['monthly_income'] else 0,
                  data['google_email'],data['date_of_birth'],data['gender'],
                  data['beneficiary_name'],data['beneficiary_phone'],
                  data['beneficiary_relationship'],data['beneficiary_id_no']]
        if photo_path:
            update_q += ',profile_photo=?'
            params.append(photo_path)
        update_q += ' WHERE member_id=?'
        params.append(mid)
        conn.execute(update_q, params)
        conn.commit()
        session['full_name'] = data['full_name']
        session['phone'] = data['phone']
        flash('Profile updated successfully!', 'success')
        audit(mid,'profile_updated')

    member = conn.execute("SELECT * FROM members WHERE member_id=?", (mid,)).fetchone()
    conn.close()
    return render_template('member/profile.html', member=member)

@app.route('/statements')
@login_required
def statements():
    mid = session['member_id']
    conn = get_db()
    from_date = request.args.get('from_date','')
    to_date = request.args.get('to_date','')
    txn_type = request.args.get('type','all')
    q = '''SELECT t.*,sa.account_type FROM transactions t
           JOIN savings_accounts sa ON t.account_id=sa.account_id WHERE t.member_id=?'''
    params = [mid]
    if from_date: q += ' AND DATE(t.created_at)>=?'; params.append(from_date)
    if to_date: q += ' AND DATE(t.created_at)<=?'; params.append(to_date)
    if txn_type != 'all': q += ' AND t.transaction_type=?'; params.append(txn_type)
    q += ' ORDER BY t.created_at DESC'
    transactions = conn.execute(q, params).fetchall()

    summary = conn.execute('''SELECT
        SUM(CASE WHEN transaction_type='deposit' THEN amount ELSE 0 END) as total_deposits,
        SUM(CASE WHEN transaction_type='withdrawal' THEN amount ELSE 0 END) as total_withdrawals,
        COUNT(*) as count FROM transactions WHERE member_id=?''', (mid,)).fetchone()

    loan_history = conn.execute('''SELECT lr.*,l.principal,l.interest_rate
                                   FROM loan_repayments lr JOIN loans l ON lr.loan_id=l.loan_id
                                   WHERE lr.member_id=? ORDER BY lr.payment_date DESC LIMIT 30''', (mid,)).fetchall()
    member = conn.execute("SELECT * FROM members WHERE member_id=?", (mid,)).fetchone()
    accounts = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?", (mid,)).fetchall()
    conn.close()
    return render_template('member/statements.html', transactions=transactions,
                           summary=summary, loan_history=loan_history,
                           member=member, accounts=accounts,
                           from_date=from_date, to_date=to_date, txn_type=txn_type)

@app.route('/statements/export')
@login_required
def export_statement():
    mid = session['member_id']
    conn = get_db()
    transactions = conn.execute('''SELECT t.*,sa.account_type FROM transactions t
                                   JOIN savings_accounts sa ON t.account_id=sa.account_id
                                   WHERE t.member_id=? ORDER BY t.created_at DESC''', (mid,)).fetchall()
    conn.close()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date','Type','Amount','Balance After','Method','Reference','Description'])
    for t in transactions:
        writer.writerow([t['created_at'],t['transaction_type'],t['amount'],
                         t['balance_after'],t['payment_method'],t['reference'],t['description']])
    output.seek(0)
    return make_response(output.getvalue(), 200,
                         {'Content-Type':'text/csv',
                          'Content-Disposition':f'attachment; filename=statement_{session["member_no"]}.csv'})

# ==================== ADMIN ROUTES ====================

@app.route('/admin')
@admin_required
def admin_dashboard():
    conn = get_db()
    stats = {
        'total_members': conn.execute("SELECT COUNT(*) FROM members WHERE is_admin=0").fetchone()[0],
        'pending_verification': conn.execute("SELECT COUNT(*) FROM members WHERE is_verified=0 AND is_admin=0").fetchone()[0],
        'total_savings': conn.execute("SELECT SUM(balance) FROM savings_accounts").fetchone()[0] or 0,
        'active_loans': conn.execute("SELECT COUNT(*) FROM loans WHERE status='active'").fetchone()[0],
        'total_outstanding': conn.execute("SELECT SUM(outstanding) FROM loans WHERE status='active'").fetchone()[0] or 0,
        'pending_loans': conn.execute("SELECT COUNT(*) FROM loan_applications WHERE status='pending'").fetchone()[0],
        'total_deposits': conn.execute("SELECT SUM(amount) FROM transactions WHERE transaction_type='deposit'").fetchone()[0] or 0,
        'sms_sent': conn.execute("SELECT COUNT(*) FROM sms_logs WHERE status IN ('sent','mock_sent')").fetchone()[0],
        'emails_sent': conn.execute("SELECT COUNT(*) FROM email_logs WHERE status IN ('sent','mock_sent')").fetchone()[0],
    }
    recent_members = conn.execute('''SELECT * FROM members WHERE is_admin=0
                                     ORDER BY created_at DESC LIMIT 5''').fetchall()
    recent_txns = conn.execute('''SELECT t.*,m.full_name,m.member_no FROM transactions t
                                  JOIN members m ON t.member_id=m.member_id
                                  ORDER BY t.created_at DESC LIMIT 8''').fetchall()
    pending_loans = conn.execute('''SELECT la.*,m.full_name,m.member_no,lp.name as product_name
                                    FROM loan_applications la JOIN members m ON la.member_id=m.member_id
                                    JOIN loan_products lp ON la.product_id=lp.product_id
                                    WHERE la.status='pending' ORDER BY la.applied_date ASC''').fetchall()
    monthly_deposits = conn.execute('''SELECT strftime('%Y-%m',created_at) as month,
                                       SUM(amount) as total FROM transactions
                                       WHERE transaction_type='deposit'
                                       GROUP BY month ORDER BY month DESC LIMIT 6''').fetchall()
    conn.close()
    return render_template('admin/dashboard.html', stats=stats,
                           recent_members=recent_members, recent_txns=recent_txns,
                           pending_loans=pending_loans, monthly_deposits=monthly_deposits)

@app.route('/admin/members')
@admin_required
def admin_members():
    conn = get_db()
    search = request.args.get('search','')
    status_filter = request.args.get('status','all')
    q = '''SELECT m.*,(SELECT SUM(balance) FROM savings_accounts WHERE member_id=m.member_id) as total_savings
           FROM members m WHERE m.is_admin=0'''
    params = []
    if search:
        q += ' AND (m.full_name LIKE ? OR m.member_no LIKE ? OR m.national_id LIKE ? OR m.email LIKE ?)'
        params += [f'%{search}%']*4
    if status_filter == 'pending': q += ' AND m.is_verified=0'
    elif status_filter == 'active': q += ' AND m.is_verified=1 AND m.is_active=1'
    elif status_filter == 'suspended': q += ' AND m.is_active=0'
    q += ' ORDER BY m.created_at DESC'
    members = conn.execute(q, params).fetchall()
    conn.close()
    return render_template('admin/members.html', members=members,
                           search=search, status_filter=status_filter)

@app.route('/admin/member/<int:mid>/detail')
@admin_required
def admin_member_detail(mid):
    conn = get_db()
    member = conn.execute("SELECT * FROM members WHERE member_id=?", (mid,)).fetchone()
    if not member:
        flash('Member not found.', 'danger')
        return redirect(url_for('admin_members'))
    accounts = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?", (mid,)).fetchall()
    transactions = conn.execute('''SELECT t.*,sa.account_type FROM transactions t
                                   JOIN savings_accounts sa ON t.account_id=sa.account_id
                                   WHERE t.member_id=? ORDER BY t.created_at DESC LIMIT 20''', (mid,)).fetchall()
    loans = conn.execute('''SELECT l.*,lp.name as product_name FROM loans l
                            LEFT JOIN loan_products lp ON l.product_id=lp.product_id
                            WHERE l.member_id=? ORDER BY l.created_at DESC''', (mid,)).fetchall()
    loan_apps = conn.execute('''SELECT la.*,lp.name as product_name FROM loan_applications la
                                JOIN loan_products lp ON la.product_id=lp.product_id
                                WHERE la.member_id=? ORDER BY la.applied_date DESC''', (mid,)).fetchall()
    conn.close()
    return render_template('admin/member_detail.html', member=member, accounts=accounts,
                           transactions=transactions, loans=loans, loan_apps=loan_apps)

@app.route('/admin/member/<int:mid>/verify', methods=['POST'])
@admin_required
def verify_member(mid):
    conn = get_db()
    conn.execute("UPDATE members SET is_verified=1 WHERE member_id=?", (mid,))
    conn.commit(); conn.close()
    notify(mid,'verified')
    audit(session['member_id'],'verified_member',entity_type='member',entity_id=mid)
    flash('Member verified successfully!', 'success')
    return redirect(request.referrer or url_for('admin_members'))

@app.route('/admin/member/<int:mid>/toggle', methods=['POST'])
@admin_required
def toggle_member(mid):
    conn = get_db()
    cur = conn.execute("SELECT is_active FROM members WHERE member_id=?", (mid,)).fetchone()
    new = 0 if cur['is_active'] else 1
    conn.execute("UPDATE members SET is_active=? WHERE member_id=?", (new, mid))
    conn.commit(); conn.close()
    audit(session['member_id'],'toggled_member',entity_type='member',entity_id=mid,details=f"is_active={new}")
    flash('Member status updated.', 'success')
    return redirect(request.referrer or url_for('admin_members'))

@app.route('/admin/member/<int:mid>/deposit', methods=['POST'])
@admin_required
def admin_post_deposit(mid):
    amount = float(request.form.get('amount',0))
    account_type = request.form.get('account_type','regular')
    desc = request.form.get('description','Admin Posted Deposit')
    conn = get_db()
    acc = conn.execute("SELECT * FROM savings_accounts WHERE member_id=? AND account_type=?",
                       (mid,account_type)).fetchone()
    if not acc:
        flash('Account not found.', 'danger')
        conn.close()
        return redirect(url_for('admin_member_detail', mid=mid))
    new_bal = acc['balance'] + amount
    ref = gen_ref('ADM')
    conn.execute('''INSERT INTO transactions (member_id,account_id,transaction_type,amount,
        balance_after,payment_method,description,reference,approved_by)
        VALUES (?,?,?,?,?,?,?,?,?)''',
        (mid,acc['account_id'],'deposit',amount,new_bal,'admin',desc,ref,session['member_id']))
    conn.execute("UPDATE savings_accounts SET balance=? WHERE account_id=?", (new_bal,acc['account_id']))
    conn.commit(); conn.close()
    notify(mid,'deposit',{'amount':amount,'balance':new_bal,'reference':ref})
    audit(session['member_id'],'admin_deposit',entity_type='member',entity_id=mid,details=f"KES {amount:,.0f}")
    flash(f'KES {amount:,.2f} posted to member account.', 'success')
    return redirect(url_for('admin_member_detail', mid=mid))

@app.route('/admin/loans')
@admin_required
def admin_loans():
    conn = get_db()
    status_filter = request.args.get('status','pending')
    q = '''SELECT la.*,m.full_name,m.member_no,m.email,m.phone,m.national_id,
           lp.name as product_name,
           (SELECT SUM(balance) FROM savings_accounts WHERE member_id=la.member_id) as total_savings
           FROM loan_applications la JOIN members m ON la.member_id=m.member_id
           JOIN loan_products lp ON la.product_id=lp.product_id'''
    if status_filter != 'all': q += f" WHERE la.status='{status_filter}'"
    q += ' ORDER BY la.applied_date DESC'
    applications = conn.execute(q).fetchall()
    active_loans = conn.execute('''SELECT l.*,m.full_name,m.member_no,lp.name as product_name
                                   FROM loans l JOIN members m ON l.member_id=m.member_id
                                   LEFT JOIN loan_products lp ON l.product_id=lp.product_id
                                   WHERE l.status='active' ORDER BY l.next_payment_date''').fetchall()
    conn.close()
    return render_template('admin/loans.html', applications=applications,
                           active_loans=active_loans, status_filter=status_filter)

@app.route('/admin/loan/<int:app_id>/review', methods=['POST'])
@admin_required
def review_loan(app_id):
    action = request.form.get('action')
    conn = get_db()
    app_data = conn.execute("SELECT * FROM loan_applications WHERE loan_id=?", (app_id,)).fetchone()
    if not app_data:
        flash('Application not found.', 'danger')
        conn.close()
        return redirect(url_for('admin_loans'))

    if action == 'approve':
        amount = float(request.form.get('amount_approved', app_data['amount_requested']))
        rate = float(request.form.get('interest_rate', 12))
        term = int(request.form.get('term_months', app_data['term_months']))
        notes = request.form.get('admin_notes','')
        emi = calc_emi(amount, rate, term)
        total = emi * term
        start = datetime.now().strftime('%Y-%m-%d')
        end = (datetime.now() + timedelta(days=30*term)).strftime('%Y-%m-%d')
        next_pay = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
        conn.execute('''UPDATE loan_applications SET status='approved',amount_approved=?,
            interest_rate=?,approved_date=?,approved_by=?,admin_notes=? WHERE loan_id=?''',
            (amount,rate,datetime.now().strftime('%Y-%m-%d %H:%M:%S'),session['member_id'],notes,app_id))
        conn.execute('''INSERT INTO loans (application_no,member_id,product_id,principal,interest_rate,
            monthly_payment,total_amount,outstanding,term_months,start_date,end_date,next_payment_date)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
            (app_data['application_no'],app_data['member_id'],app_data['product_id'],
             amount,rate,emi,total,total,term,start,end,next_pay))
        conn.commit()
        notify(app_data['member_id'],'loan_approved',{'amount':amount,'loan_id':app_data['application_no']})
        audit(session['member_id'],'loan_approved',entity_type='loan_application',entity_id=app_id)
        flash('Loan approved and disbursed!', 'success')

    elif action == 'reject':
        reason = request.form.get('reason','Does not meet requirements')
        conn.execute('''UPDATE loan_applications SET status='rejected',rejected_reason=?,
            reviewed_date=?,approved_by=? WHERE loan_id=?''',
            (reason,datetime.now().strftime('%Y-%m-%d %H:%M:%S'),session['member_id'],app_id))
        conn.commit()
        notify(app_data['member_id'],'loan_rejected',
               {'amount':app_data['amount_requested'],'reason':reason})
        audit(session['member_id'],'loan_rejected',entity_type='loan_application',entity_id=app_id)
        flash('Loan application rejected.', 'warning')

    conn.close()
    return redirect(url_for('admin_loans'))

@app.route('/admin/transactions')
@admin_required
def admin_transactions():
    conn = get_db()
    search = request.args.get('search','')
    txn_type = request.args.get('type','all')
    from_date = request.args.get('from_date','')
    to_date = request.args.get('to_date','')
    q = '''SELECT t.*,m.full_name,m.member_no,sa.account_type
           FROM transactions t JOIN members m ON t.member_id=m.member_id
           JOIN savings_accounts sa ON t.account_id=sa.account_id WHERE 1=1'''
    params = []
    if search:
        q += ' AND (m.full_name LIKE ? OR m.member_no LIKE ? OR t.reference LIKE ?)'
        params += [f'%{search}%']*3
    if txn_type != 'all': q += f' AND t.transaction_type=?'; params.append(txn_type)
    if from_date: q += ' AND DATE(t.created_at)>=?'; params.append(from_date)
    if to_date: q += ' AND DATE(t.created_at)<=?'; params.append(to_date)
    q += ' ORDER BY t.created_at DESC LIMIT 200'
    transactions = conn.execute(q, params).fetchall()
    totals = conn.execute('''SELECT
        SUM(CASE WHEN transaction_type='deposit' THEN amount ELSE 0 END) as deposits,
        SUM(CASE WHEN transaction_type='withdrawal' THEN amount ELSE 0 END) as withdrawals,
        COUNT(*) as count FROM transactions''').fetchone()
    conn.close()
    return render_template('admin/transactions.html', transactions=transactions, totals=totals,
                           search=search, txn_type=txn_type, from_date=from_date, to_date=to_date)

@app.route('/admin/reports')
@admin_required
def admin_reports():
    conn = get_db()
    report_type = request.args.get('report','summary')
    data = {}

    if report_type == 'summary':
        data['members'] = {
            'total': conn.execute("SELECT COUNT(*) FROM members WHERE is_admin=0").fetchone()[0],
            'verified': conn.execute("SELECT COUNT(*) FROM members WHERE is_admin=0 AND is_verified=1").fetchone()[0],
            'pending': conn.execute("SELECT COUNT(*) FROM members WHERE is_admin=0 AND is_verified=0").fetchone()[0],
        }
        data['savings'] = {
            'total': conn.execute("SELECT SUM(balance) FROM savings_accounts").fetchone()[0] or 0,
            'regular': conn.execute("SELECT SUM(balance) FROM savings_accounts WHERE account_type='regular'").fetchone()[0] or 0,
            'shares': conn.execute("SELECT SUM(balance) FROM savings_accounts WHERE account_type='shares'").fetchone()[0] or 0,
        }
        data['loans'] = {
            'active': conn.execute("SELECT COUNT(*) FROM loans WHERE status='active'").fetchone()[0],
            'outstanding': conn.execute("SELECT SUM(outstanding) FROM loans WHERE status='active'").fetchone()[0] or 0,
            'completed': conn.execute("SELECT COUNT(*) FROM loans WHERE status='completed'").fetchone()[0],
            'collected': conn.execute("SELECT SUM(amount_paid) FROM loans").fetchone()[0] or 0,
        }
        data['transactions'] = {
            'deposits': conn.execute("SELECT SUM(amount) FROM transactions WHERE transaction_type='deposit'").fetchone()[0] or 0,
            'withdrawals': conn.execute("SELECT SUM(amount) FROM transactions WHERE transaction_type='withdrawal'").fetchone()[0] or 0,
            'count': conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0],
        }
        data['monthly'] = conn.execute('''SELECT strftime('%Y-%m',created_at) as month,
            SUM(CASE WHEN transaction_type='deposit' THEN amount ELSE 0 END) as deposits,
            COUNT(*) as count FROM transactions GROUP BY month ORDER BY month DESC LIMIT 12''').fetchall()

    elif report_type == 'members':
        data['rows'] = conn.execute('''SELECT m.*,
            (SELECT SUM(balance) FROM savings_accounts WHERE member_id=m.member_id) as total_savings,
            (SELECT SUM(outstanding) FROM loans WHERE member_id=m.member_id AND status='active') as loan_balance,
            (SELECT COUNT(*) FROM transactions WHERE member_id=m.member_id) as txn_count
            FROM members m WHERE m.is_admin=0 ORDER BY total_savings DESC''').fetchall()

    elif report_type == 'loans':
        data['rows'] = conn.execute('''SELECT l.*,m.full_name,m.member_no,m.phone,lp.name as product_name,
            (SELECT SUM(amount) FROM loan_repayments WHERE loan_id=l.loan_id) as collected
            FROM loans l JOIN members m ON l.member_id=m.member_id
            LEFT JOIN loan_products lp ON l.product_id=lp.product_id
            ORDER BY l.status,l.next_payment_date''').fetchall()

    elif report_type == 'audit':
        data['rows'] = conn.execute('''SELECT al.*,m.full_name,m.member_no FROM audit_logs al
                                       LEFT JOIN members m ON al.member_id=m.member_id
                                       ORDER BY al.created_at DESC LIMIT 200''').fetchall()

    conn.close()
    return render_template('admin/reports.html', report_type=report_type, data=data)

@app.route('/admin/settings', methods=['GET','POST'])
@admin_required
def admin_settings():
    conn = get_db()
    if request.method == 'POST':
        fields = ['sacco_name','sacco_email','sacco_phone','sacco_address','paybill_number','till_number',
                  'loan_interest_rate','savings_interest_rate','shares_interest_rate',
                  'max_loan_multiplier','min_savings_for_loan','registration_fee','monthly_contribution',
                  'sms_enabled','email_enabled','mpesa_enabled','two_fa_required','sms_provider',
                  'emailjs_public_key','emailjs_service_id','emailjs_template_id']
        data = {f: request.form.get(f,'') for f in fields}
        conn.execute('''UPDATE sacco_settings SET sacco_name=?,sacco_email=?,sacco_phone=?,sacco_address=?,
            paybill_number=?,till_number=?,loan_interest_rate=?,savings_interest_rate=?,shares_interest_rate=?,
            max_loan_multiplier=?,min_savings_for_loan=?,registration_fee=?,monthly_contribution=?,
            sms_enabled=?,email_enabled=?,mpesa_enabled=?,two_fa_required=?,sms_provider=?,
            emailjs_public_key=?,emailjs_service_id=?,emailjs_template_id=?,updated_at=?''',
            (data['sacco_name'],data['sacco_email'],data['sacco_phone'],data['sacco_address'],
             data['paybill_number'],data['till_number'],
             float(data['loan_interest_rate'] or 12),float(data['savings_interest_rate'] or 5),
             float(data['shares_interest_rate'] or 8),float(data['max_loan_multiplier'] or 3),
             float(data['min_savings_for_loan'] or 1000),float(data['registration_fee'] or 500),
             float(data['monthly_contribution'] or 500),int(data.get('sms_enabled',1)),
             int(data.get('email_enabled',1)),int(data.get('mpesa_enabled',1)),
             int(data.get('two_fa_required',0)),data['sms_provider'],
             data['emailjs_public_key'],data['emailjs_service_id'],data['emailjs_template_id'],
             datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
        conn.commit()
        flash('Settings saved successfully!', 'success')
        audit(session['member_id'],'settings_updated')
    settings = conn.execute("SELECT * FROM sacco_settings LIMIT 1").fetchone()
    sms_stats = conn.execute("SELECT status,COUNT(*) as c FROM sms_logs GROUP BY status").fetchall()
    email_stats = conn.execute("SELECT status,COUNT(*) as c FROM email_logs GROUP BY status").fetchall()
    conn.close()
    return render_template('admin/settings.html', settings=settings,
                           sms_stats=sms_stats, email_stats=email_stats)

@app.route('/admin/bulk-sms', methods=['POST'])
@admin_required
def bulk_sms():
    data = request.get_json()
    message = data.get('message','')
    group = data.get('group','all')
    conn = get_db()
    if group == 'verified':
        members = conn.execute("SELECT phone,member_id FROM members WHERE is_verified=1 AND is_admin=0").fetchall()
    elif group == 'debtors':
        members = conn.execute('''SELECT DISTINCT m.phone,m.member_id FROM members m
                                  JOIN loans l ON m.member_id=l.member_id
                                  WHERE l.status='active' AND l.next_payment_date<=date('now','+3 days')''').fetchall()
    else:
        members = conn.execute("SELECT phone,member_id FROM members WHERE is_admin=0").fetchall()
    conn.close()
    sent = failed = 0
    for m in members:
        if sms.send(m['phone'], message, m['member_id']): sent += 1
        else: failed += 1
    audit(session['member_id'],'bulk_sms',details=f"sent={sent},failed={failed}")
    return jsonify({'sent':sent,'failed':failed})

# ==================== API ROUTES ====================

@app.route('/api/notifications/list')
@login_required
def notifications_list():
    conn = get_db()
    notes = conn.execute('''SELECT * FROM notifications WHERE member_id=?
                            ORDER BY created_at DESC LIMIT 20''', (session['member_id'],)).fetchall()
    conn.close()
    return jsonify([dict(n) for n in notes])

@app.route('/api/notifications/read', methods=['POST'])
@login_required
def mark_read():
    data = request.get_json()
    nid = data.get('id')
    conn = get_db()
    if nid:
        conn.execute("UPDATE notifications SET is_read=1 WHERE notification_id=? AND member_id=?",
                     (nid, session['member_id']))
    else:
        conn.execute("UPDATE notifications SET is_read=1 WHERE member_id=?", (session['member_id'],))
    conn.commit(); conn.close()
    return jsonify({'success':True})

@app.route('/api/savings/balance')
@login_required
def savings_balance():
    conn = get_db()
    accounts = conn.execute("SELECT * FROM savings_accounts WHERE member_id=?",
                            (session['member_id'],)).fetchall()
    conn.close()
    return jsonify([{'type':a['account_type'],'balance':a['balance']} for a in accounts])

# ==================== ERROR HANDLERS ====================

@app.errorhandler(404)
def not_found(e):
    return render_template('error.html', code=404, message="Page not found"), 404

@app.errorhandler(500)
def server_error(e):
    return render_template('error.html', code=500, message="Server error"), 500

# ==================== RUN ====================

if __name__ == '__main__':
    os.makedirs('instance', exist_ok=True)
    os.makedirs('static/uploads', exist_ok=True)
    os.makedirs('templates/admin', exist_ok=True)
    os.makedirs('templates/member', exist_ok=True)
    app.run(debug=True, host='0.0.0.0', port=5000)
