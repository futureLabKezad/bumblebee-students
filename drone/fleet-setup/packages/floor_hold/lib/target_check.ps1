# target_check.ps1 (Claude, 23.11.2026, dron3 ЗАГОТОВКА) - ТОЛЬКО ПК, к дрону не подключается. Первый шаг каждого .cmd после проверки ПК: читает строку TARGET
# в target.conf (через lib\bb_common.ps1). Заготовка «bumblebee-XXXX», bumblebee-20ec, bumblebee-2503, их адреса или плохая строка - СТОП, код 4; иначе печатает цель, код 0.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'bb_common.ps1')
BB-AssertTarget
Write-Host ('Цель из target.conf: ' + $script:BB_DroneName + ' (' + $script:BB_DroneHost + '). Дальше проверяется, что на связи именно он.')
exit 0
