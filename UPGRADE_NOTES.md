# MUSS SACCO v2.1 — Upgrade Notes

## ✅ Feature 1: Collapsible Sidebar (Icon-Only Mini Mode)

### How it works
- A **3-bar hamburger button** sits in the topbar (left side).  
- **Desktop (≥1024 px)**: clicking toggles between:
  - **Full** (268 px) — text labels + icons visible  
  - **Mini** (68 px) — icons only; hovering a link shows a tooltip
- **Mobile (<1024 px)**: the sidebar is hidden off-screen; the button slides it in/out as a full overlay.
- The chosen state is **persisted in `localStorage`** (`muss_sb_v2`) and restored on every page load — so the sidebar remembers its position across navigation.
- The topbar and main content area **animate in sync** via CSS transitions.

### CSS classes
| Class | Effect |
|-------|--------|
| `.sidebar.mini` | 68 px icon-only rail |
| `.topbar.tb-mini` | left offset = 68 px |
| `.topbar.tb-full` | left offset = 0 (mobile/fullscreen) |
| `.main-content.mc-mini` | margin-left = 68 px |
| `.main-content.mc-full` | margin-left = 0 |
| `.sidebar.mob-open` | mobile: slide sidebar in |

---

## ✅ Feature 2: Chama Module — Complete Implementation

### New Routes
| Method | URL | Description |
|--------|-----|-------------|
| GET | `/chama` | Member: list all my chamas |
| GET/POST | `/chama/create` | Create a new chama (becomes admin) |
| GET | `/chama/<id>` | Chama dashboard (overview, members, loans, ledger) |
| POST | `/chama/<id>/contribute` | Record a contribution for current cycle |
| POST | `/chama/<id>/loan/apply` | Apply for a group loan |
| POST | `/chama/<id>/loan/<id>/approve` | Admin/Treasurer: approve or reject |
| GET | `/chama/contributions` | All my contributions across all chamas |
| GET | `/chama/loans` | All my chama loans |
| GET | `/chama/merry-go-round` | All payout cycles |
| GET | `/chama/<id>/join/<token>` | Join via invite link |
| GET | `/admin/chamas` | Admin: all chamas overview |
| GET | `/admin/chamas/<id>` | Admin: full chama detail |
| POST | `/admin/chamas/<id>/status` | Admin: change chama status |
| GET | `/admin/chamas/loans` | Admin: all group loans |
| GET | `/admin/chamas/payouts` | Admin: all payouts |
| GET | `/api/chama/<id>/stats` | JSON stats endpoint |
| GET | `/api/notifications/count` | JSON notification badge count |

### New DB Tables
- `chamas` — group definition, wallet balance, settings
- `chama_members` — membership with role & payout order
- `chama_contributions` — per-cycle payment records
- `chama_loans` — table banking loans
- `chama_loan_repayments` — repayment history
- `chama_payouts` — merry-go-round cycle records
- `chama_wallet_ledger` — double-entry accounting ledger
- `chama_votes` — democratic governance votes
- `chama_vote_responses` — individual vote records
- `chama_meetings` — meeting records

---

## ✅ Feature 3: Africa's Talking SMS — Production Fix

### Problems fixed
| Issue | Fix |
|-------|-----|
| Missing `Accept: application/json` header | Added — AT returns XML without it |
| `UPDATE ... ORDER BY id DESC LIMIT 1` race condition | Log uses `lastrowid`; update by precise `id` |
| No sandbox/live URL routing | `AT_USERNAME=sandbox` → sandbox URL automatically |
| 15-second timeout too short | Raised to 20 s |
| No distinction between connection error and timeout | Separate `except` clauses with different log messages |
| `message[:160]` truncates multi-part SMS | Raised to `[:918]` (6 × 153 chars for concatenated SMS) |
| Generic error swallowed | Full `exc_info=True` logging |

### Environment variables
```
AT_API_KEY=your_live_key_here
AT_USERNAME=your_username          # use 'sandbox' for testing
AT_SHORT_CODE=                     # optional, e.g. 'MUSSSACCO'
```

---

## ✅ Feature 4: EAT (East Africa Time) Clock

The topbar clock uses `Intl.DateTimeFormat` with `timeZone: 'Africa/Nairobi'` as primary,  
with a UTC+3 manual fallback for browsers that don't support the Intl API.

---

## Deployment

```bash
# Install dependencies (if not already)
pip install -r requirements.txt

# Run DB migrations (tables are auto-created on first run)
python app.py

# Production: use gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```
