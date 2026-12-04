"""
Loyalty Tier System for Dr. Gomon Cosmetology.

Tier is determined by completed visits only (see completed_visits).
Each tier increases cashback rate by ~10% from previous.

Tiers:
  Start    — 0 visits   → 3.0%
  Silver   — 20 visits  → 3.3%
  Gold     — 60 visits  → 3.6%
  Platinum — 100 visits → 4.0%
02.12.2026: visit thresholds doubled (were 10 / 30 / 50) and cashback redeems
no longer raise the tier (were 1 / 3 / 7 redeems).
"""

import json
import sqlite3

DB_PATH = '/home/gomoncli/zadarma/users.db'
OTP_DB_PATH = '/home/gomoncli/zadarma/otp_sessions.db'   # app_logins

TIERS = [
    {'name': 'Старт',   'key': 'start',    'min_visits': 0,   'rate': 0.030,
     # 'bonus_cosmetics_discount': 0, 'bonus_free_consult': False, 'bonus_priority_booking': False
    },
    {'name': 'Срібло',  'key': 'silver',   'min_visits': 20,  'rate': 0.033,
     # 'bonus_cosmetics_discount': 5, 'bonus_free_consult': False, 'bonus_priority_booking': False
    },
    {'name': 'Золото',  'key': 'gold',     'min_visits': 60,  'rate': 0.036,
     # 'bonus_cosmetics_discount': 10, 'bonus_free_consult': True, 'bonus_priority_booking': False
    },
    {'name': 'Платина', 'key': 'platinum', 'min_visits': 100, 'rate': 0.040,
     # 'bonus_cosmetics_discount': 15, 'bonus_free_consult': True, 'bonus_priority_booking': True
    },
]


def _normalize_phone(phone):
    """Normalize phone to digits only."""
    return ''.join(c for c in (phone or '') if c.isdigit())


DEAD_STATUSES = ('CANCELLED', 'CANCELED', 'CANCEL', 'ANNULLED', 'REJECTED', 'NO_SHOW')
SERVICES_CAP = 50   # sync_appointments зберігає лише 50 найновіших записів


def completed_visits(services_json, visits_count=0, now=None, since=None):
    """Візити, що вже відбулися: без скасованих і без майбутніх (01.12.2026).
    Раніше рівень брав clients.visits_count, а той рахує й скасовані, й ще не
    настали записи. Якщо services_json урізаний до 50, старіші візити поза ним
    беремо з visits_count (їхнього статусу ми вже не знаємо).

    since='YYYY-MM-DD' — лише візити з цієї дати (включно); тоді старіші за
    урізаний services_json не додаються: вони точно раніші."""
    try:
        entries = json.loads(services_json or '[]')
    except (ValueError, TypeError):
        entries = []
    if now is None:
        from tz_utils import kyiv_now
        now = kyiv_now()
    now_key = now.strftime('%Y-%m-%d %H:%M')
    done = 0
    for e in entries:
        if not isinstance(e, dict) or (e.get('status') or '').upper() in DEAD_STATUSES:
            continue
        try:
            key = '{} {:02d}:{:02d}'.format(e.get('date') or '', int(e.get('hour') or 0),
                                            int(e.get('minute') or 0))
        except (ValueError, TypeError):
            key = '{} 00:00'.format(e.get('date') or '')
        if since and (e.get('date') or '') < since:
            continue
        if e.get('date') and key <= now_key:
            done += 1
    older = 0
    if not since and len(entries) >= SERVICES_CAP:
        older = max((visits_count or 0) - len(entries), 0)
    return done + older


def tier_for_visits(visits):
    """Найвищий рівень, якого досягає ця кількість візитів."""
    current = TIERS[0]
    for tier in TIERS:
        if visits >= tier['min_visits']:
            current = tier
    return current


def app_first_login(phone):
    """Дата першого входу в додаток ('YYYY-MM-DD') з app_logins, інакше None.
    first_login записаний у різних форматах (з 'T' і без), тож беремо лише дату."""
    conn = None
    try:
        conn = sqlite3.connect(OTP_DB_PATH, timeout=5)
        row = conn.execute('SELECT first_login FROM app_logins WHERE phone=?', (phone,)).fetchone()
    except sqlite3.Error:
        row = None
    finally:
        if conn is not None:
            conn.close()
    if not row or not row[0]:
        return None
    return row[0][:10]


def get_client_tier(phone):
    """Determine client loyalty tier.
    Returns dict: name, key, rate, next_name, next_visits, visits

    Рівень — лише клієнтам додатку і лише за візитами від дня першого входу
    (02.12.2026). Хто не входив — Старт, 0 візитів. Візит у день першого входу
    рахується: клієнти часто встановлюють додаток просто на візиті.
    """
    phone = _normalize_phone(phone)
    visits = 0
    since = app_first_login(phone) if phone else None
    if since:
        conn = sqlite3.connect(DB_PATH, timeout=5)
        try:
            row = conn.execute("SELECT visits_count, services_json FROM clients WHERE phone=?",
                               (phone,)).fetchone()
            visits = completed_visits(row[1], row[0], since=since) if row else 0
        finally:
            conn.close()

    current = tier_for_visits(visits)
    idx = TIERS.index(current)
    nxt = TIERS[idx + 1] if idx < len(TIERS) - 1 else None
    return {
        'name': current['name'], 'key': current['key'], 'rate': current['rate'],
        'next_name': nxt['name'] if nxt else None,
        'next_visits': nxt['min_visits'] if nxt else None,
        'visits': visits,
    }


def get_cashback_rate(phone):
    """Get cashback rate for client based on loyalty tier + temporary modifiers."""
    base_rate = get_client_tier(phone)['rate']
    modifier = get_rate_modifier(phone)
    final_rate = base_rate + modifier['delta']
    return max(final_rate, 0)  # Never negative


# ── Temporary Rate Modifiers ─────────────────────────────────────────────────
# Stored in DB table `cashback_modifiers`:
#   id, scope (all|group|phone), target (NULL|group_name|phone),
#   delta (+0.02 = +2%), reason, start_date, end_date, created_by, active
#
# Priority: phone-specific > group > all (highest applicable wins)
# Multiple modifiers of same scope stack additively
#
# Examples:
#   Birthday:  scope=phone, target=380..., delta=+0.03, start=birthday-7d, end=birthday+7d
#   Holiday:   scope=all, target=NULL, delta=+0.02, start=dec-20, end=jan-05
#   Sale prep: scope=all, target=NULL, delta=-0.01, start=before-sale, end=sale-start
#   VIP:       scope=group, target=vip, delta=+0.02, start=..., end=...

def _ensure_modifiers_table():
    """Create cashback_modifiers table if not exists."""
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        conn.execute('''CREATE TABLE IF NOT EXISTS cashback_modifiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT NOT NULL DEFAULT 'all',
            target TEXT,
            delta REAL NOT NULL DEFAULT 0.0,
            reason TEXT,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            created_by TEXT,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')
        conn.commit()
    finally:
        conn.close()


def get_rate_modifier(phone):
    """Get active cashback rate modifier for a phone number.
    Returns {'delta': float, 'reasons': [str]}
    Priority: phone > group > all. Same-scope modifiers stack."""
    phone = _normalize_phone(phone)
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        from datetime import date
        today = date.today().isoformat()
        rows = conn.execute(
            "SELECT scope, target, delta, reason FROM cashback_modifiers "
            "WHERE active=1 AND start_date <= ? AND end_date >= ? "
            "ORDER BY scope DESC",  # phone > group > all (alphabetical DESC)
            (today, today)).fetchall()
    except Exception:
        return {'delta': 0.0, 'reasons': []}
    finally:
        conn.close()

    delta = 0.0
    reasons = []

    # Collect applicable modifiers
    for scope, target, d, reason in rows:
        if scope == 'phone' and target == phone:
            delta += d
            if reason:
                reasons.append(reason)
        elif scope == 'group':
            # Check if phone belongs to group (stored in client tags or separate table)
            # For now: group membership checked via simple lookup
            if _phone_in_group(phone, target):
                delta += d
                if reason:
                    reasons.append(reason)
        elif scope == 'all':
            delta += d
            if reason:
                reasons.append(reason)

    return {'delta': delta, 'reasons': reasons}


def _phone_in_group(phone, group_name):
    """Check if phone belongs to a group. Groups can be defined by tags or lists."""
    # TODO: implement group membership (e.g. 'vip', 'new_clients', 'birthday_week')
    # For now, 'birthday_week' is handled automatically via birthday check
    if group_name == 'birthday_week':
        return _is_birthday_week(phone)
    return False


def _is_birthday_week(phone):
    """Check if client's birthday is within ±7 days of today."""
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        # birth_date stored in clients table (if available from WLaunch)
        row = conn.execute(
            "SELECT birth_date FROM clients WHERE phone=?", (phone,)).fetchone()
        if not row or not row[0]:
            return False
        from datetime import date, timedelta
        today = date.today()
        try:
            birth = date.fromisoformat(row[0])
        except (ValueError, TypeError):
            return False
        # This year's birthday
        this_year_bday = birth.replace(year=today.year)
        diff = abs((today - this_year_bday).days)
        return diff <= 7
    except Exception:
        return False
    finally:
        conn.close()


# ── Admin API helpers ────────────────────────────────────────────────────────

def add_modifier(scope, target, delta, reason, start_date, end_date, created_by='system'):
    """Add a temporary cashback modifier.
    scope: 'all' | 'group' | 'phone'
    target: None (all) | group_name | phone number
    delta: float (e.g. 0.02 for +2%, -0.01 for -1%)
    """
    _ensure_modifiers_table()
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        conn.execute(
            "INSERT INTO cashback_modifiers (scope, target, delta, reason, start_date, end_date, created_by) "
            "VALUES (?,?,?,?,?,?,?)",
            (scope, target, delta, reason, start_date, end_date, created_by))
        conn.commit()
    finally:
        conn.close()


def list_active_modifiers():
    """List all currently active modifiers."""
    _ensure_modifiers_table()
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        from datetime import date
        today = date.today().isoformat()
        rows = conn.execute(
            "SELECT id, scope, target, delta, reason, start_date, end_date, created_by "
            "FROM cashback_modifiers WHERE active=1 AND end_date >= ? ORDER BY start_date",
            (today,)).fetchall()
        return [{'id': r[0], 'scope': r[1], 'target': r[2], 'delta': r[3], 'reason': r[4],
                 'start_date': r[5], 'end_date': r[6], 'created_by': r[7]} for r in rows]
    finally:
        conn.close()


def deactivate_modifier(modifier_id):
    """Deactivate a modifier by ID."""
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        conn.execute("UPDATE cashback_modifiers SET active=0 WHERE id=?", (modifier_id,))
        conn.commit()
    finally:
        conn.close()
