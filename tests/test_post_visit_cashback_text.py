# -*- coding: utf-8 -*-
"""
Подяка після візиту (TG / SMS) і правило «в додатку».

Кешбек нараховується тим, хто колись входив у додаток, має живу сесію або push
(app_users.py, з 01.12.2026). Текст подяки вирішував за самою лише сесією, тож
клієнт із нарахованим кешбеком, але простроченою сесією, читав
«Кешбек 3% в нашому додатку: flyl.link/app» — наче кешбеку в нього немає.
"""
import sqlite3

import pytest

from conftest import load_real

PHONE = '380500000201'
APPT = {'client_phone': PHONE, 'client_name': 'Анна Тест', 'procedure_name': 'WOW-чистка «Сяяння»',
        'date': '2026-12-02', 'time': '12:00', 'specialist': 'victoria'}


@pytest.fixture
def nt(tmp_path):
    users = str(tmp_path / 'users.db')
    c = sqlite3.connect(users)
    c.executescript(
        'CREATE TABLE cashback (id INTEGER PRIMARY KEY, phone TEXT, amount REAL, procedure_name TEXT,'
        ' appt_date TEXT, created_at TEXT);'
        'CREATE TABLE deposits (phone TEXT, amount_uah REAL, status TEXT);'
        'CREATE TABLE deposit_deductions (phone TEXT, amount REAL, reason TEXT);'
        'CREATE TABLE push_subscriptions (phone TEXT, active INTEGER);')
    c.execute("INSERT INTO cashback (phone, amount, procedure_name, appt_date, created_at)"
              " VALUES (?, 88, 'WOW-чистка «Сяяння»', '2026-12-02', '2026-12-02 15:00:00')", (PHONE,))
    c.commit()
    c.close()
    otp = str(tmp_path / 'otp.db')
    c = sqlite3.connect(otp)
    c.execute('CREATE TABLE sessions (token TEXT, phone TEXT, created_at INT, expires_at INT)')
    c.commit()
    c.close()
    mod = load_real('notifier_post_visit_real', 'notifier.py', db_path=users)
    mod.OTP_DB_PATH = otp
    mod._otp = otp
    return mod


def _login_once(otp):
    au = load_real('app_users_for_notifier', 'app_users.py')
    c = sqlite3.connect(otp)
    au.record_login(c, PHONE)
    c.commit()
    c.close()


def test_once_logged_in_client_reads_the_cashback_not_the_app_ad(nt):
    _login_once(nt._otp)
    tg, sms, _, push_body = nt.fmt_post_visit(dict(APPT))
    assert 'Кешбек +88' in sms and 'flyl.link/app' not in sms
    assert '88' in tg and 'Не втрачайте кешбек' not in tg
    assert 'Кешбек нараховано' in push_body


def test_client_outside_the_app_still_gets_the_app_invite(nt):
    _, sms, _, _ = nt.fmt_post_visit(dict(APPT, client_phone='380500000299'))
    assert 'Кешбек 3% в нашому додатку: flyl.link/app' in sms
