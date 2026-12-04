# -*- coding: utf-8 -*-
"""Запит лікарці «підтвердьте ціну для кешбеку» — лише для клієнтів додатку (04.12.2026).

Раніше `photo_reminder._send_drug_buttons` слав кнопки (TG) і текст (IG) для кожного
запису з препаратом чи ручною ціною. Для клієнта поза додатком лікарка підтверджувала
ціну даремно: нарахування потім однаково пропускалось."""
import sys
import types

import pytest

from conftest import load_real

APP, NOT_APP = '380501111111', '380502222222'
PROC = 'Ботулінотерапія, Біоревіталізація шкіри'      # комбінований → сума вручну


@pytest.fixture
def pr(tmp_path, monkeypatch):
    mod = load_real('photo_reminder_buttons', 'photo_reminder.py', str(tmp_path / 'users.db'))
    tg, ig = [], []
    requests = types.ModuleType('requests')
    requests.post = lambda url, json=None, timeout=None: tg.append(json)
    monkeypatch.setitem(sys.modules, 'requests', requests)
    notifier = types.ModuleType('notifier')
    notifier.SPECIALIST_INFO = {'victoria': {'ig_user_id': 'ig-1'}}
    notifier._send_ig = lambda uid, text: ig.append(text)
    monkeypatch.setitem(sys.modules, 'notifier', notifier)
    app_users = types.ModuleType('app_users')
    app_users.is_app_user = lambda phone, **kw: phone == APP
    monkeypatch.setitem(sys.modules, 'app_users', app_users)
    mod._tg, mod._ig = tg, ig
    return mod


def _appt(phone, name):
    return {'client_phone': phone, 'client_name': name, 'procedure': PROC, 'specialist': 'victoria'}


def test_combined_visit_needs_a_manual_price(pr):
    assert pr.cashback_classify(PROC) == 'needs_price'


def test_doctor_is_asked_only_about_app_users(pr):
    pr._send_drug_buttons('tg-doc', [_appt(NOT_APP, 'Поза Додатком'), _appt(APP, 'У Додатку')],
                          '2026-12-04')
    assert [m['text'].split('\n')[0] for m in pr._tg] == ['💰 Кешбек для У Додатку ({})'.format(PROC)]
    assert len(pr._ig) == 1 and 'У Додатку' in pr._ig[0]


def test_nobody_in_the_app_means_no_requests(pr):
    pr._send_drug_buttons('tg-doc', [_appt(NOT_APP, 'Поза Додатком')], '2026-12-04')
    assert pr._tg == [] and pr._ig == []
