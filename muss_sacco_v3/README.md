# 🏦 MUSS SACCO – Muchakos University Savings & Credit Cooperative
### Full-Stack Banking System | Flask + SQLite | v2.0

---

## ✨ Features

### 👤 Member Portal
- **Secure Registration** – Full KYC: National ID, phone, email, Google email, next of kin, employment, county
- **2FA Login** – Two-factor authentication via SMS + email OTP
- **Real-Time Dashboard** – Live savings balance, loan eligibility, transactions
- **M-Pesa Integration** – STK Push, Paybill, Till Number deposits
- **Multiple Savings Accounts** – Regular, Fixed Deposit, Shares, Holiday
- **Loan Management** – Apply online, live EMI calculator, repayment schedules
- **Mini Statements** – Filter by date/type, download as CSV
- **SMS & Email Alerts** – Every transaction, approval, OTP confirmed instantly
- **Beneficiary Management** – Add multiple beneficiaries with % allocation
- **Profile Management** – Full personal info, employment, security settings

### 🛠️ Admin Panel
- **Member Management** – Verify, activate/deactivate, view full profiles
- **Loan Processing** – Approve/reject with instant SMS+email notification
- **Transaction Monitor** – View, filter, export all transactions
- **Bulk SMS Center** – Send to all members, verified-only, or borrowers
- **Financial Reports** – Monthly trends, loan breakdown, top savers, CSV export
- **Audit Logs** – Full action trail for SASRA compliance
- **System Settings** – M-Pesa config, interest rates, 2FA policy, notifications

### 💳 Payment Integration
- **M-Pesa STK Push** – Customer-initiated from dashboard
- **Paybill** – Manual entry with code verification
- **Till Number** – Buy Goods M-Pesa flow
- **Auto-reconciliation** – Transactions recorded in real-time via callback

### 🔐 Security
- Password hashing (Werkzeug PBKDF2)
- Account lockout after 5 failed attempts
- Session management with 8-hour expiry
- SASRA & Kenya Data Protection Act compliance
- Role-based access (member/admin/superadmin)

---

## 🚀 Quick Start

### 1. Clone & Setup

```bash
cd muss_sacco
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your SMTP, M-Pesa, Africa's Talking credentials
```

### 3. Run

```bash
python app.py
```

Visit: **http://localhost:5000**

### 4. Default Admin Login

| Field | Value |
|---|---|
| Email | `admin@muss.co.ke` |
| Password | `Admin@MUSS2025` |
| Member No | `MUSS000000` |

> ⚠️ **Change the admin password immediately after first login!**

---

## 📁 Project Structure

```
muss_sacco/
├── app.py                    # Main Flask application (all routes & logic)
├── requirements.txt          # Python dependencies
├── .env.example              # Environment variable template
├── instance/
│   └── muss_sacco.db         # SQLite database (auto-created)
├── static/
│   └── uploads/              # Profile photos & ID uploads
└── templates/
    ├── index.html             # Public landing page
    ├── login.html             # Login with 2FA
    ├── register.html          # Full KYC registration
    ├── verify_2fa.html        # OTP verification
    ├── forgot_password.html   # Password reset
    ├── base.html              # Sidebar layout base
    ├── member/
    │   ├── dashboard.html     # Member home
    │   ├── savings.html       # Savings + M-Pesa deposits
    │   ├── loans.html         # Active loans + calculator
    │   ├── apply_loan.html    # Loan application form
    │   ├── statements.html    # Transaction history
    │   ├── profile.html       # Full profile management
    │   └── notifications.html # All notifications
    ├── admin/
    │   ├── dashboard.html     # Admin overview
    │   ├── members.html       # Member management
    │   ├── member_detail.html # Individual member view
    │   ├── loans.html         # Loan processing
    │   ├── transactions.html  # Transaction monitor
    │   ├── reports.html       # Analytics & reports
    │   ├── sms.html           # SMS center
    │   ├── audit.html         # Audit logs
    │   └── settings.html      # System configuration
    └── errors/
        ├── 404.html
        ├── 403.html
        └── 500.html
```

---

## 🏗️ Database Schema

| Table | Purpose |
|---|---|
| `members` | Full member profiles with KYC |
| `savings_accounts` | Multiple account types per member |
| `transactions` | All financial transactions |
| `loan_products` | 6 configurable loan products |
| `loan_applications` | Loan requests with status tracking |
| `loans` | Active loan records |
| `loan_repayments` | Repayment history |
| `guarantors` | Loan guarantor relationships |
| `mpesa_requests` | STK Push tracking |
| `otp_codes` | 2FA & password reset codes |
| `beneficiaries` | Member beneficiaries |
| `notifications` | In-app notification feed |
| `sms_logs` | SMS delivery log |
| `email_logs` | Email delivery log |
| `audit_logs` | Full action audit trail |
| `settings` | SACCO configuration |
| `dividends` | Annual dividend records |

---

## 📱 M-Pesa Setup (Production)

1. Register at [developer.safaricom.co.ke](https://developer.safaricom.co.ke)
2. Create an app and get **Consumer Key** and **Consumer Secret**
3. Set your **Callback URL** to your server: `https://yourdomain.co.ke/mpesa/callback`
4. Switch from `sandbox.safaricom.co.ke` to `api.safaricom.co.ke` in `app.py`
5. Update your `.env` with production Shortcode and Passkey

---

## 📧 Email Setup (Gmail)

1. Enable 2-Step Verification on your Google account
2. Go to: `myaccount.google.com → Security → 2-Step Verification → App Passwords`
3. Generate password for "Mail" → "Other (MUSS SACCO)"
4. Add to `.env` as `SMTP_PASSWORD`

---

## 💬 SMS Setup (Africa's Talking)

1. Register at [africastalking.com](https://africastalking.com)
2. Create an app in sandbox
3. Add API key and username to `.env`
4. For production, fund your account and use production keys

---

## 🌐 Deployment (Production)

### Using Gunicorn + Nginx

```bash
pip install gunicorn
gunicorn -w 4 -b 127.0.0.1:5000 app:app
```

### Nginx Config
```nginx
server {
    listen 80;
    server_name muss.co.ke;
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

### SSL (Let's Encrypt)
```bash
certbot --nginx -d muss.co.ke
```

---

## 🔒 Security Checklist (Before Go-Live)

- [ ] Change default admin password
- [ ] Set strong `SECRET_KEY` in `.env`
- [ ] Enable HTTPS/SSL
- [ ] Set `FLASK_DEBUG=0`
- [ ] Configure proper SMTP credentials
- [ ] Configure M-Pesa production keys
- [ ] Set up regular database backups
- [ ] Enable firewall on server
- [ ] Review SASRA compliance requirements

---

## 📞 Support

**MUSS SACCO** | Machakos University, Kenya  
📧 info@muss.co.ke | 📞 +254 700 000 000

---

*Built with Flask, SQLite, Africa's Talking, Safaricom M-Pesa Daraja API*  
*Compliant with SASRA regulations & Kenya Data Protection Act 2019*
