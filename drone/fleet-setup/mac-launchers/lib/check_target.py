# -*- coding: utf-8 -*-
# check_target.py (Claude, 30.11.2026) - как lib\target_check.ps1: только Мак, к дрону не подключается. Первый шаг каждого .command после проверки Мака:
# строка TARGET в target.conf. Заготовка, bumblebee-20ec, bumblebee-2503, их адреса или плохая строка - СТОП, код 4; иначе печатает цель, код 0.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bb_mac as bb  # noqa: E402

if __name__ == '__main__':
    ctx = bb.Ctx()
    ctx.assert_target()
    print('Цель из target.conf: ' + ctx.name + ' (' + ctx.host + '). Дальше проверяется, что на связи именно он.')
    sys.exit(0)
