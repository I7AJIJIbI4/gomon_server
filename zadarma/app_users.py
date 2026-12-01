# -*- coding: utf-8 -*-
"""
Хто «в додатку» — для правила «кешбек лише для клієнтів додатку».

У додатку = жива сесія (заходив за останні 30 днів; прострочені сесії щоночі
видаляє cron) АБО активна push-підписка (лишається, доки людина не вимкне
сповіщення). Лише сесії — замало: хто місяць не відкривав додаток, випадав.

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


def is_app_user(phone, otp_db=None, users_db=None):
    if not phone:
        return False
    return (_has(otp_db or OTP_DB_PATH,
                 'SELECT 1 FROM sessions WHERE phone=? LIMIT 1', phone)
            or _has(users_db or USERS_DB_PATH,
                    'SELECT 1 FROM push_subscriptions WHERE phone=? AND active=1 LIMIT 1', phone))
