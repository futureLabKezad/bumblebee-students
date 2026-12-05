# -*- coding: utf-8 -*-
# run_flights_measure.py (Claude, чат GCS на Маке, 01.12.2026) - перенос run_flights_measure.ps1 (набор flights_measure_e6b1_20261130) на Мак.
# ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1: место на карте Pi, размер папок заданий, что MAVROS умеет для чтения журналов PX4, список журналов на
# карте полётника и скорость чтения одного старого журнала (не больше 256 КБ; только если дрон НЕ взведён). Шлёт zamer/pi/flights_measure.sh
# (копия ПК байт в байт) через stdin ssh «bash -s». Файлы и службы дрона не меняет, sudo нет, параметры PX4 не пишет.
# Запускается только через 80_zamer_poletov_e6b1.command. Журнал: out/flights_measure_<метка>.log (не перезаписывается).
# Коды: 0 замер дошёл до конца; 4 отказ / замер не дошёл до конца (на дроне ничего не менялось).
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True               # до импорта: в bb_mission/ не появится __pycache__ (лишний файл - отказ, С2)
sys.pycache_prefix = tempfile.mkdtemp(prefix='bbm_nopyc_')    # и чужой .pyc рядом не читается
sys.path.append(HERE)
import run_bb_mission as rbm  # noqa: E402   (он сверяет lib/bb_mac.py до загрузки - независимая проверка 01.12, С2)

bb = rbm.bb

ZAMER = os.path.join(HERE, 'zamer')
SCRIPT_REL = 'pi/flights_measure.sh'
PC_SHA = 'eb9978eb73163eb32f52eaa5a0d20db480d01a2b3d742dc25fb4daa001e11e63'      # pi/flights_measure.sh набора ПК 30.11 (его SHA256SUMS.txt)


class RealDrone:
    def __init__(self, ctx):
        self.ctx = ctx

    def connect(self, log, out, name):
        bb.ssh_ready(self.ctx, log)
        bb.test_drone(self.ctx, log, bb.new_out_file(out, name + '.host.txt'), bb.new_out_file(out, name + '.host.err.txt'))

    def run_script(self, gen, o, e, timeout_s):
        return bb.run_ssh(bb.ssh_opts() + [self.ctx.host, 'bash -s'], o, e, timeout_s, stdin_path=gen)


def main(argv, t=None, drone=None, kit=None):
    if argv:
        bb.stop('у замера нет режимов: «' + ' '.join(argv) + '». Ничего не сделано.', 4)
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    t = t or bb.now()
    name = 'flights_measure_' + bb.stamp_now(t)
    log = bb.Log(bb.new_out_file(out, name + '.log'))
    log.say(bb.iso(t) + ' ' + name + ' (ТОЛЬКО ЧТЕНИЕ; дрон ' + ctx.name + ' ' + ctx.host + ' из target.conf), Мак ' + bb.mac_name())

    # ---- код пускача Мака равен SHA256SUMS_ПУСКАЧИ.txt (как ПК сверял весь набор; независимая проверка 01.12, М1) ----
    lbad, launch_sha = rbm.launcher_sums(kit or rbm.KIT)
    if lbad:
        log.fail('код пускача Мака не равен bb_mission/' + rbm.LAUNCHER_SUMS + ': ' + '; '.join(lbad[:6]) + '. Ничего не сделано.', 4)
    log.say('Код пускача Мака равен bb_mission/' + rbm.LAUNCHER_SUMS + '. sha256 этого файла: ' + launch_sha)

    # ---- скрипт замера = копия ПК: строка списка сумм ПК и сумма в этом коде ----
    script = os.path.join(ZAMER, SCRIPT_REL)
    if not os.path.isfile(script):
        log.fail('нет файла zamer/' + SCRIPT_REL + '. Ничего не сделано.', 4)
    ok, g = bb.sums_ok(ZAMER, SCRIPT_REL)
    if not ok or g != PC_SHA:
        log.fail('скрипт замера zamer/' + SCRIPT_REL + ' не равен копии ПК (sha256 ' + g + ', нужен ' + PC_SHA + ' и строка в zamer/SHA256SUMS_ПК.txt). '
                 'Ничего не сделано.', 4)
    if b'\r' in open(script, 'rb').read():
        log.fail('в zamer/' + SCRIPT_REL + ' есть CR: файл испорчен. Ничего не сделано.', 4)
    log.say('Скрипт замера равен копии ПК (sha256 ' + g + ').')

    # ---- связь: именно bumblebee-e6b1 ----
    drone = drone or RealDrone(ctx)
    drone.connect(log, out, name)

    # ---- замер (только чтение) ----
    log.say('Замер (только чтение, до 3 минут) ...')
    o = bb.new_out_file(out, name + '.pi.txt')
    e = bb.new_out_file(out, name + '.pi.err.txt')
    rc = drone.run_script(script, o, e, 200)
    raw = bb.read_text(o) if os.path.exists(o) else ''
    log.add('--- замер, код ssh ' + str(rc) + ', вывод Pi: ' + o)
    lines = [l for l in re.split(r'\r?\n', raw) if l.startswith('FM_')]
    for l in lines:
        log.say('  ' + l)
    if rc != 0 or not any(l.casefold() == 'fm_done' for l in lines):          # как -contains ПК (без учёта регистра)
        log.add('# VERDICT MEASURE_FAILED')
        log.fail('замер не дошёл до конца (код ssh ' + str(rc) + '). Файлы и службы дрона не менялись. Скажите Claude.', 4)
    log.add('# VERDICT MEASURE_DONE')
    log.say('Готово (файлы и службы дрона не менялись). Журнал: ' + log.path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
