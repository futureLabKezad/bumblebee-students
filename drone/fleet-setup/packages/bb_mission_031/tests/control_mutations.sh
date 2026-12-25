#!/bin/bash
# PC only. CONTROL of test_pi_scripts.py (rule 10): spoil a copy of the generated Pi scripts on
# purpose and make sure the tests notice. Works in work/gen_pi_zz_control_<n> (sorted last, so
# the tests pick it up) and moves each such folder aside when done. The package is not touched.
cd "$(dirname "$0")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
SRC=$(ls -d work/gen_pi_2* | sort | tail -1)
fail=0
n=0
mutate() {      # mutate <what> <file suffix> <sed program> <test that must fail>
    n=$((n + 1))
    D="work/gen_pi_zz_control_$n"
    [ ! -e "$D" ] || { mkdir -p work/_aside_controls; mv "$D" "work/_aside_controls/leftover_${n}_$(date +%H%M%S)"; }
    mkdir -p "$D"; cp "$SRC"/*.sh "$D"/
    for f in "$D"/*"$2"; do
        before=$(sha256sum < "$f")
        sed -i -E "$3" "$f"
        [ "$(sha256sum < "$f")" != "$before" ] || { echo "FAIL  control $n ($1): the spoiling did not change $f"; fail=1; }
    done
    out=$(cd tests && python3 -B -m unittest "test_pi_scripts.PiScripts.$4" 2>&1 | tail -3)
    if echo "$out" | grep -q '^FAILED'; then echo "PASS  control $n: spoiled ($1) -> $4 fails as it must"
    else echo "FAIL  control $n: spoiled ($1) but $4 still passes: $out"; fail=1; fi
    mkdir -p work/_aside_controls; mv "$D" "work/_aside_controls/control_${n}_$(date +%H%M%S)"
}
mutate "rollback: no host check" ".rollback.sh" 's/^\[ "\$HN" = bumblebee-e6b1 \].*$/true/' test_another_drone_is_refused_by_every_script
mutate "rollback: goes on whatever armed says (both reads)" ".rollback.sh" 's/^    \[ "\$a" = false \] \|\| \{ echo "BBM_STOP not_disarmed armed=\$a \(read again.*$/    true/; s/^if \[ "\$a" != false \]; then$/if false; then/' test_armed_or_unknown_is_refused
mutate "rollback: armed is not read again after the password" ".rollback.sh" 's/^    \[ "\$a" = false \] \|\| \{ echo "BBM_STOP not_disarmed armed=\$a \(read again.*$/    true/' test_armed_or_unknown_is_refused
mutate "rollback: does not move /opt" ".rollback.sh" 's/^\[ -e "\$OPT" \] && mv .*$/true/' test_check_stage_install_check_rollback_check
mutate "check: always says not installed" ".check.generated.sh" 's/^    state=installed_same$/    state=not_installed/' test_check_stage_install_check_rollback_check
mutate "stage: no armed check" ".stage.generated.sh" 's/^\[ "\$a" = false \] \|\| .*$/true/' test_armed_or_unknown_is_refused
mutate "stage: no 'already there' check" ".stage.generated.sh" 's/^\[ "\$n" = 0 \] \|\| .*$/true/' test_no_overwrite
# the clean copy must pass again
out=$(cd tests && python3 -B -m unittest test_pi_scripts 2>&1 | tail -3)
if echo "$out" | grep -q '^OK'; then echo "PASS  the unspoiled scripts pass again"; else echo "FAIL  the unspoiled scripts: $out"; fail=1; fi
if [ $fail = 0 ]; then echo "ALL CONTROLS PASS"; else echo "SOME CONTROLS FAILED"; fi
exit $fail
