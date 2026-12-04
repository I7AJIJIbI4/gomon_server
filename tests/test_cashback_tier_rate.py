# -*- coding: utf-8 -*-
"""Кешбек за ставкою рівня і лише після візиту (02.12.2026).

1. Підтверджена лікаркою ціна (`appt_reminder._process_pending_cashback`) платила
   плоскі 3% замість ставки рівня: Глухова (Золото, 3,6%) за 6 500 грн 09.06
   отримала 195 замість 234 грн.
2. Обидва шляхи підтвердженої ціни перевіряли лише «минула доба від
   підтвердження», тож ціна, підтверджена наперед, платила до візиту.
3. Рівень рахувався з clients.visits_count — разом зі скасованими й майбутніми.
"""
import sqlite3
import sys
from datetime import datetime

from conftest import load_real
from test_cashback_reschedule import (  # noqa: F401  (фікстури)
    fb, confirmed, _set_services, _wl, _pending, _cashback, _accrued,
    PHONE, OLD_DAY, NEW_DAY)


def _rate(monkeypatch, rate):
    monkeypatch.setattr(sys.modules['loyalty'], 'get_cashback_rate', lambda phone: rate)


# ── 1. ставка рівня ───────────────────────────────────────────────────────────

def test_pending_cashback_uses_the_tier_rate(fb, monkeypatch):
    _rate(monkeypatch, 0.036)
    _set_services(fb._db_file, [_wl('v', OLD_DAY, 10)])
    _pending(fb._db_file)
    assert fb._process_pending_cashback() == 1
    assert [r[2] for r in _cashback(fb._db_file)] == [79.2]     # 2200 × 3,6%, не 66


def test_auto_and_pending_share_one_rate_helper(fb, monkeypatch):
    _rate(monkeypatch, 0.04)
    assert fb._cashback_rate(PHONE) == 0.04


def test_rate_falls_back_to_3_percent_when_loyalty_fails(fb, monkeypatch):
    def boom(phone):
        raise RuntimeError('db locked')
    monkeypatch.setattr(sys.modules['loyalty'], 'get_cashback_rate', boom)
    assert fb._cashback_rate(PHONE) == 0.03


# ── 2. лише після дати й часу візиту ─────────────────────────────────────────

def test_pending_for_a_future_visit_waits(fb):
    """Ціну підтвердили наперед (8.11), візит 17.11, сьогодні 10.11 — не платимо."""
    _set_services(fb._db_file, [_wl('v', NEW_DAY, 10, service='Ботулінотерапія')])
    _pending(fb._db_file, appt_date=NEW_DAY)
    assert fb._process_pending_cashback() == 0
    assert _cashback(fb._db_file) == []
    assert _accrued(fb._db_file) == 0          # не закрито — заплатимо після візиту

    fb._freeze('{} 12:00'.format(NEW_DAY))
    assert fb._process_pending_cashback() == 1


def _task_time(db, date, time):
    conn = sqlite3.connect(db)
    conn.execute(
        'INSERT INTO photo_tasks (client_phone, procedure_name, appt_date, appt_time)'
        " VALUES (?, 'Ботулінотерапія', ?, ?)", (PHONE, date, time))
    conn.commit()
    conn.close()


def test_pending_same_day_waits_for_the_visit_time(fb):
    """Сьогодні 20:00, візит о 21:00 — ще рано; о 21:30 — платимо."""
    _set_services(fb._db_file, [_wl('v', OLD_DAY, 21, service='Ботулінотерапія')])
    _task_time(fb._db_file, OLD_DAY, '21:00')
    _pending(fb._db_file)
    assert fb._process_pending_cashback() == 0
    assert _accrued(fb._db_file) == 0

    fb._freeze('{} 21:30'.format(OLD_DAY))
    assert fb._process_pending_cashback() == 1


def test_pending_same_day_without_known_time_pays_by_date(fb):
    _set_services(fb._db_file, [_wl('v', OLD_DAY, 10)])
    _pending(fb._db_file)
    assert fb._process_pending_cashback() == 1


def _move_task(db, date, time):
    conn = sqlite3.connect(db)
    conn.execute('UPDATE photo_tasks SET appt_date=?, appt_time=?', (date, time))
    conn.commit()
    conn.close()


def test_confirmed_task_for_a_future_visit_waits(confirmed, frozen_kyiv):
    """photo_reminder: ціну підтвердили 10.11, візит 12.11 о 10:00, сьогодні 11.11."""
    _set_services(confirmed._db_file, [_wl('v', '2026-11-12', 10, service='Ботулінотерапія')])
    _move_task(confirmed._db_file, '2026-11-12', '10:00')
    confirmed.check_pending_cashback_reminders()
    assert _cashback(confirmed._db_file) == []
    assert confirmed._sent == []

    frozen_kyiv(datetime(2026, 11, 12, 10, 30))
    confirmed.check_pending_cashback_reminders()
    assert len(_cashback(confirmed._db_file)) == 1


# ── 3. рівень — лише за візитами, що відбулися ───────────────────────────────

NOW = datetime(2026, 12, 2, 12, 0)


def _lv():
    import json
    return load_real('loyalty_tier_real', 'loyalty.py', db_path=':memory:'), json


def test_cancelled_and_future_visits_do_not_count():
    lv, json = _lv()
    entries = [
        {'date': '2026-11-01', 'hour': 10, 'status': 'CONFIRMED_BY_CLIENT'},
        {'date': '2026-11-02', 'hour': 10, 'status': 'CANCELLED'},
        {'date': '2026-11-03', 'hour': 10, 'status': 'NO_SHOW'},
        {'date': '2026-12-02', 'hour': 11, 'status': 'CONFIRMED'},     # сьогодні, вже було
        {'date': '2026-12-02', 'hour': 15, 'status': 'CONFIRMED'},     # сьогодні, ще буде
        {'date': '2026-12-20', 'hour': 10, 'status': 'CONFIRMED_BY_CLIENT'},
    ]
    assert lv.completed_visits(json.dumps(entries), visits_count=6, now=NOW) == 2


def test_visits_beyond_the_50_cap_still_count():
    """services_json урізаний до 50 — старіші візити беремо з visits_count."""
    lv, json = _lv()
    entries = [{'date': '2026-0{}-{:02d}'.format(m, d), 'hour': 10, 'status': 'CONFIRMED'}
               for m in range(1, 3) for d in range(1, 26)]
    assert len(entries) == 50
    assert lv.completed_visits(json.dumps(entries), visits_count=70, now=NOW) == 70


def test_short_history_ignores_an_inflated_visits_count():
    lv, json = _lv()
    entries = [{'date': '2026-11-01', 'hour': 10, 'status': 'CANCELLED'}]
    assert lv.completed_visits(json.dumps(entries), visits_count=12, now=NOW) == 0


def _tier_db(tmp_path, entries, visits_count, first_login):
    """users.db з одним клієнтом + otp_sessions.db з app_logins (або без входу)."""
    import json
    db = str(tmp_path / 'users.db')
    conn = sqlite3.connect(db)
    conn.execute('CREATE TABLE clients (phone TEXT, visits_count INT, services_json TEXT)')
    conn.execute('INSERT INTO clients VALUES (?, ?, ?)', (PHONE, visits_count, json.dumps(entries)))
    conn.commit()
    conn.close()
    otp = str(tmp_path / 'otp_sessions.db')
    conn = sqlite3.connect(otp)
    conn.execute('CREATE TABLE app_logins (phone TEXT PRIMARY KEY, first_login TEXT, last_login TEXT)')
    if first_login:
        conn.execute('INSERT INTO app_logins VALUES (?, ?, ?)', (PHONE, first_login, first_login))
    conn.commit()
    conn.close()
    lv = load_real('loyalty_tier_db', 'loyalty.py', db_path=db)
    lv.OTP_DB_PATH = otp
    return lv


def _visits(n, start_month=1):
    return [{'date': '2026-{:02d}-{:02d}'.format(start_month + i // 28, 1 + i % 28), 'hour': 10,
             'status': 'CONFIRMED_BY_CLIENT'} for i in range(n)]


def test_tier_uses_completed_visits(tmp_path, frozen_kyiv):
    """Глухова: 50 записів, з них 2 скасовані й 1 завтрашній — 47 візитів."""
    entries = _visits(47) + [
        {'date': '2026-11-20', 'hour': 10, 'status': 'CANCELLED'},
        {'date': '2026-11-21', 'hour': 10, 'status': 'CANCELLED'},
        {'date': '2026-12-03', 'hour': 10, 'status': 'CONFIRMED_BY_CLIENT'}]
    frozen_kyiv('2026-12-02 12:00')
    lv = _tier_db(tmp_path, entries, 50, '2025-12-31 09:00:00')
    tier = lv.get_client_tier(PHONE)
    assert tier['visits'] == 47
    assert tier['key'] == 'silver'      # Золото — з 60 візитів (з 02.12.2026)


# ── 4. рівень — лише клієнтам додатку, з дня першого входу (02.12.2026) ──────

def test_client_who_never_logged_in_stays_on_start(tmp_path, frozen_kyiv):
    frozen_kyiv('2026-12-02 12:00')
    lv = _tier_db(tmp_path, _visits(47), 47, None)
    tier = lv.get_client_tier(PHONE)
    assert (tier['key'], tier['visits']) == ('start', 0)


def test_visits_before_the_first_login_do_not_count(tmp_path, frozen_kyiv):
    """28 візитів у січні, 25 від лютого; додаток — з 1 лютого: рахуємо 25."""
    frozen_kyiv('2026-12-02 12:00')
    lv = _tier_db(tmp_path, _visits(53), 53, '2026-02-01 18:30:00')
    tier = lv.get_client_tier(PHONE)
    assert tier['visits'] == 25
    assert tier['key'] == 'silver'


def test_visit_on_the_day_of_the_first_login_counts(tmp_path, frozen_kyiv):
    """Встановила додаток на візиті: вхід о 10:40, візит о 10:00 того ж дня."""
    frozen_kyiv('2026-12-02 12:00')
    entries = [{'date': '2026-11-10', 'hour': 10, 'status': 'CONFIRMED_BY_CLIENT'},
               {'date': '2026-11-09', 'hour': 10, 'status': 'CONFIRMED_BY_CLIENT'}]
    lv = _tier_db(tmp_path, entries, 2, '2026-11-10T10:40:00')     # формат з 'T' теж є
    assert lv.get_client_tier(PHONE)['visits'] == 1


def test_old_visits_beyond_the_cap_do_not_count_after_login(tmp_path, frozen_kyiv):
    """services_json урізаний до 50, visits_count=80: 30 старіших — до входу, не рахуємо."""
    frozen_kyiv('2026-12-02 12:00')
    lv = _tier_db(tmp_path, _visits(50), 80, '2025-06-01 10:00:00')
    assert lv.get_client_tier(PHONE)['visits'] == 50


def test_missing_app_logins_table_means_start(tmp_path, frozen_kyiv):
    frozen_kyiv('2026-12-02 12:00')
    lv = _tier_db(tmp_path, _visits(30), 30, None)
    lv.OTP_DB_PATH = str(tmp_path / 'no_such_dir' / 'otp.db')
    assert lv.get_client_tier(PHONE)['key'] == 'start'


def test_visit_thresholds_doubled_and_app_table_matches():
    """02.12.2026: пороги візитів 10/30/50 → 20/60/100; виведення без змін.
    Таблиця «Програма лояльності» в додатку — та сама, що в loyalty.TIERS."""
    import os
    import re
    lv = load_real('loyalty_thresholds', 'loyalty.py', db_path=':memory:')
    assert [(t['key'], t['min_visits']) for t in lv.TIERS] == [
        ('start', 0), ('silver', 20), ('gold', 60), ('platinum', 100)]
    assert not any('min_redeems' in t for t in lv.TIERS)
    html = open(os.path.join(os.path.dirname(__file__), '..', 'public_html', 'app', 'index.html'),
                encoding='utf-8').read()
    shown = dict(re.findall(r"key:'(\w+)', rate:'[\d.]+%', visits:'(\d+)'", html))
    assert shown == {t['key']: str(t['min_visits']) for t in lv.TIERS if t['min_visits']}
