# -*- coding: utf-8 -*-
"""
Хто «в додатку» — для правила «кешбек лише для клієнтів додатку».

У додатку = хоч раз входив (`app_logins`, записується при кожному вході й не
очищується) АБО жива сесія АБО активна push-підписка. Сесія живе 30 днів від
останнього відкриття і щоночі видаляється cron-ом, тож лише за сесіями
лояльний клієнт, що місяць не відкривав додаток, тихо втрачав кешбек
(Анна Глухова, 50 візитів, — 01.12.2026). `app_logins` введено 01.12.2026 і
заповнено доказами з бази (сесії, push, онлайн-поповнення, кешбек, що пройшов
перевірку сесії); входи до того, яких доказів не лишилось, втрачено.

До 01.12.2026 кешбек, підтверджений лікаркою в боті / IG
(`appt_reminder._process_pending_cashback`), цю перевірку не проходив зовсім:
139 людей поза додатком отримали 23 426 грн.

Збій бази = «не в додатку»: гроші не нараховуємо навздогад.
"""
import sqlite3

OTP_DB_PATH = '/home/gomoncli/zadarma/otp_sessions.db'
USERS_DB_PATH = '/home/gomoncli/zadarma/users.db'


def _has(db_path, query, phone):
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=5)
        return conn.execute(query, (phone,)).fetchone() is not None
    except Exception:
        return False
    finally:
        if conn is not None:
            conn.close()


LOGINS_DDL = ('CREATE TABLE IF NOT EXISTS app_logins ('
              'phone TEXT PRIMARY KEY, first_login TEXT NOT NULL, last_login TEXT NOT NULL)')


def record_login(conn, phone):
    """Записати вхід у додаток (conn — з'єднання з otp_sessions.db; не комітить)."""
    conn.execute(LOGINS_DDL)
    conn.execute("INSERT INTO app_logins (phone, first_login, last_login) "
                 "VALUES (?, datetime('now'), datetime('now')) "
                 "ON CONFLICT(phone) DO UPDATE SET last_login=excluded.last_login", (phone,))


def is_app_user(phone, otp_db=None, users_db=None):
    if not phone:
        return False
    otp_db = otp_db or OTP_DB_PATH
    return (_has(otp_db, 'SELECT 1 FROM app_logins WHERE phone=? LIMIT 1', phone)
            or _has(otp_db, 'SELECT 1 FROM sessions WHERE phone=? LIMIT 1', phone)
            or _has(users_db or USERS_DB_PATH,
                    'SELECT 1 FROM push_subscriptions WHERE phone=? AND active=1 LIMIT 1', phone))
