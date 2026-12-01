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
