# -*- coding: utf-8 -*-
"""
«У додатку» в адмінці = жива сесія АБО активна push-підписка.

Раніше плитка рахувала лише живі сесії, а сесія видаляється через 30 днів без
входу, тоді як push-підписка лишається. Тож push-підписок виходило більше, ніж
«клієнтів у додатку» (28 проти 25 на проді 01.12.2026).
"""
import sqlite3

import pytest

from conftest import auth, _insert_session

ACTIVE = '380500000101'      # заходив за 30 днів, без push
PUSH_ONLY = '380500000102'   # push увімкнений, сесія вже прострочена
GONE = '380500000103'        # push вимкнув — у додатку не рахується


@pytest.fixture
def app_people(pwa):
    _insert_session(ACTIVE)
    conn = sqlite3.connect(pwa.DB_PATH)
    conn.execute("INSERT OR IGNORE INTO push_subscriptions (phone, endpoint, subscription, active)"
                 " VALUES (?, 'https://push/1', '{}', 1)", (PUSH_ONLY,))
    conn.execute("INSERT OR IGNORE INTO push_subscriptions (phone, endpoint, subscription, active)"
                 " VALUES (?, 'https://push/2', '{}', 0)", (GONE,))
    conn.commit()
    conn.close()
    yield
    conn = sqlite3.connect(pwa.DB_PATH)
    conn.execute('DELETE FROM push_subscriptions WHERE phone IN (?, ?)', (PUSH_ONLY, GONE))
    conn.commit()
    conn.close()
    conn = sqlite3.connect(pwa.OTP_DB)
    conn.execute('DELETE FROM sessions WHERE phone=?', (ACTIVE,))
    conn.commit()
    conn.close()


def test_app_users_include_push_only_people(pwa, app_people):
    active, everyone = pwa._app_user_phones()
    assert ACTIVE in active and PUSH_ONLY not in active
    assert ACTIVE in everyone and PUSH_ONLY in everyone and GONE not in everyone
    assert len(everyone) == len(set(everyone)), 'без дублів'


def test_stats_never_show_fewer_app_users_than_push(client, admin_token, app_people):
    data = client.get('/api/admin/stats', headers=auth(admin_token)).get_json()
    assert data['app_users'] >= data['push_subs']
    assert data['app_users'] >= data['pwa_users']


def test_users_list_marks_who_has_not_logged_in_lately(client, admin_token, app_people):
    rows = client.get('/api/admin/users-list', headers=auth(admin_token)).get_json()['clients']
    by_phone = {r['phone']: r for r in rows}
    assert by_phone[ACTIVE]['active'] is True
    assert by_phone[PUSH_ONLY]['active'] is False
    assert GONE not in by_phone


# ── вхід у додаток записується назавжди (app_logins) ───────────────────────────

LOYAL = '380500000104'   # колись входив, сесія вже прострочена, push не вмикав


def test_pin_login_is_recorded_for_good(client, pwa):
    phone, pin = next(iter(pwa.PIN_AUTH.items()))
    rv = client.post('/api/auth/verify', json={'phone': phone, 'code': pin})
    assert rv.status_code == 200
    conn = sqlite3.connect(pwa.OTP_DB)
    row = conn.execute('SELECT first_login, last_login FROM app_logins WHERE phone=?',
                       (phone,)).fetchone()
    conn.close()
    assert row and row[0] and row[1]


def test_otp_login_is_recorded_for_good(client, pwa):
    phone = '380500000105'
    conn = sqlite3.connect(pwa.OTP_DB)
    conn.execute("INSERT OR REPLACE INTO otp_codes (phone, code, expires_at, attempts)"
                 " VALUES (?, '4321', strftime('%s','now') + 300, 0)", (phone,))
    conn.commit()
    conn.close()
    rv = client.post('/api/auth/verify', json={'phone': phone, 'code': '4321'})
    assert rv.status_code == 200
    conn = sqlite3.connect(pwa.OTP_DB)
    assert conn.execute('SELECT 1 FROM app_logins WHERE phone=?', (phone,)).fetchone()
    conn.close()


@pytest.fixture
def loyal(pwa):
    from conftest import load_real
    au = load_real('app_users_real', 'app_users.py')
    conn = sqlite3.connect(pwa.OTP_DB)
    au.record_login(conn, LOYAL)
    conn.commit()
    conn.close()
    yield au
    conn = sqlite3.connect(pwa.OTP_DB)
    conn.execute('DELETE FROM app_logins WHERE phone=?', (LOYAL,))
    conn.commit()
    conn.close()


def test_once_logged_in_client_keeps_the_cashback_right(pwa, loyal):
    """Анна Глухова: 50 візитів, сесія прострочена, push немає — кешбек тихо зникав."""
    assert loyal.is_app_user(LOYAL, otp_db=pwa.OTP_DB, users_db=pwa.DB_PATH)
    assert not loyal.is_app_user('380500000199', otp_db=pwa.OTP_DB, users_db=pwa.DB_PATH)


def test_admin_tile_counts_once_logged_in_clients(pwa, loyal):
    active, everyone = pwa._app_user_phones()
    assert LOYAL in everyone and LOYAL not in active


def test_repeat_login_keeps_the_first_login_date(pwa, loyal):
    conn = sqlite3.connect(pwa.OTP_DB)
    conn.execute("UPDATE app_logins SET first_login='2026-01-01 10:00:00' WHERE phone=?", (LOYAL,))
    loyal.record_login(conn, LOYAL)
    conn.commit()
    first = conn.execute('SELECT first_login FROM app_logins WHERE phone=?', (LOYAL,)).fetchone()[0]
    conn.close()
    assert first == '2026-01-01 10:00:00'
