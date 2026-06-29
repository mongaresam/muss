# 🏦 MUSS SACCO – Machakos University Savings & Credit Cooperative

A complete, production-ready SACCO management system built with Python Flask.

## ✅ Features

### Member Portal
- 🔐 Secure registration with National ID, phone, Google email, KYC
- 📱 M-Pesa STK Push & Paybill/Till deposits
- 💰 Real-time savings balance (Regular + Shares accounts)
- 🏦 6 loan products with live EMI calculator + amortization schedule
- 📊 Mini-statements with CSV export & print
- 🔔 SMS (Africa's Talking) + Email notifications on every transaction
- 🛡️ 2FA login with 6-digit OTP
- 👤 Full profile management (photo, beneficiary, KYC details)

### Admin Panel
- 👥 Member verification, suspension, deposit posting
- 💳 Loan approval/rejection with interest rate & term controls
- 📋 Bulk SMS to all/verified/debtor members
- 📈 Financial reports: summary, members, loans, audit log
- ⚙️ System settings: rates, M-Pesa numbers, SMS/email toggle
- 🔍 Audit log of all admin actions

### Integrations
- M-Pesa Daraja API (STK Push + Callback)
- Africa's Talking SMS
- SMTP Email (Gmail/any SMTP)
- EmailJS (client-side fallback)

## 🚀 Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Copy and configure environment
cp .env.example .env
# Edit .env with your credentials

# 3. Run the application
python app.py
```

## 🔑 Default Admin Login
- **Email:** `admin@muss.co.ke`
- **Password:** `Admin@MUSS2024`

> **⚠️ Change the admin password immediately after first login!**

## 📁 Project Structure

```
MUSS/
├── app.py                    # Main Flask application
├── requirements.txt
├── .env.example
├── instance/
│   └── muss_sacco.db        # SQLite database (auto-created)
├── static/
│   └── uploads/             # Profile photos
└── templates/
    ├── index.html           # Landing page
    ├── login.html
    ├── register.html
    ├── forgot_password.html
    ├── reset_password.html
    ├── verify_2fa.html
    ├── error.html
    ├── base.html            # Dashboard base layout
    ├── member/
    │   ├── dashboard.html
    │   ├── savings.html
    │   ├── deposit.html
    │   ├── loans.html
    │   ├── apply_loan.html
    │   ├── statements.html
    │   └── profile.html
    └── admin/
        ├── dashboard.html
        ├── members.html
        ├── member_detail.html
        ├── loans.html
        ├── transactions.html
        ├── reports.html
        └── settings.html
```

## 🌐 Production Deployment

```bash
# Use Gunicorn for production
gunicorn -w 4 -b 0.0.0.0:5000 app:app

# With SSL (required for M-Pesa callback)
# Use Nginx as reverse proxy + Let's Encrypt SSL
```

## 📞 Support
- Email: info@muss.co.ke
- Phone: +254 700 000 000
- Regulated by SASRA, Kenya
