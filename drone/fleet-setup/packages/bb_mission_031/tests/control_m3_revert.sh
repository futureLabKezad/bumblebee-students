#!/bin/bash
# PC only. CONTROL of the m3 tests (rule 10), the whole fix taken back at once: the m3 tests run
# against mission_runner.py as it was BEFORE the fix (package drone_pkg_bb_mission_e6b1_20261124,
# sha256 96776afd...). They must FAIL there. Nothing is changed: the old file is copied into a temp
# folder together with the rest of this package's server code (BBM_CONTROL_PAYLOAD, see common.py).
#   bash control_m3_revert.sh [folder of the package before the fix]
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
OLD_PKG=${1:-../../drone_pkg_bb_mission_e6b1_20261124}
OLD="$OLD_PKG/payload/opt/bb_mission/bb_mission/mission_runner.py"
WANT=96776afda03eb0b6a40e16dfdc43b76c121e66e33c49c56c790aeaf776d609be
[ -f "$OLD" ] || { echo "FAIL  no file $OLD"; exit 2; }
HAVE=$(sha256sum < "$OLD" | cut -d' ' -f1)
[ "$HAVE" = "$WANT" ] || { echo "FAIL  $OLD is not the file before the fix (sha256 $HAVE)"; exit 2; }
TMP=$(mktemp -d /tmp/bbm_m3_revert_XXXXXX)
cp -r ../payload/opt/bb_mission "$TMP/bb_mission_pkg"
cp "$OLD" "$TMP/bb_mission_pkg/bb_mission/mission_runner.py"
echo "the code before the fix: $TMP/bb_mission_pkg (mission_runner.py sha256 $HAVE)"
fail=0
must_fail() {       # must_fail <test>
    out=$(BBM_CONTROL_PAYLOAD="$TMP/bb_mission_pkg" python3 -B -m unittest "$1" 2>&1)
    last=$(echo "$out" | grep -E '^(OK|FAILED)' | tail -1)     # unittest's verdict line (a server thread may write after it)
    echo "$out" | grep -E '^(AssertionError|AttributeError|FAIL:|ERROR:)' | head -4 | sed 's/^/      /'
    # a failed assertion only: an error (a name the old code does not have) would prove nothing
    if echo "$last" | grep -q '^FAILED (failures=1)$'; then echo "PASS  before the fix $1 fails as it must: $last"
    else echo "FAIL  before the fix $1 did not fail by an assertion: $last"; fail=1; fi
}
must_fail test_journal_order.StopOrder.test_D1_the_end_waits_for_the_stop_record
must_fail test_journal_order.StopOrder.test_D3_a_stop_record_that_hangs_does_not_lose_the_end
must_fail test_journal_order.StopOrder.test_D4_nothing_is_recorded_after_the_end
must_fail test_journal_order.StopOrder.test_D5_two_writers_at_once_the_file_keeps_the_order_of_seq
must_fail test_journal_order.MoreOfTheSameRun.test_D1b_the_end_the_runner_writes_itself_waits_for_the_stop_record_too
must_fail test_journal_order.MoreOfTheSameRun.test_W1_the_wall_clock_signals_first_and_records_after
must_fail test_journal_order.MoreOfTheSameRun.test_C1_the_end_is_written_past_the_size_limit_of_the_file
must_fail test_journal_order.TwoRuns.test_D6_no_new_start_until_the_record_of_the_last_run_is_finished
must_fail test_journal_order.TwoRuns.test_D7_a_stop_thread_of_an_earlier_run_cannot_write_into_the_next_run
must_fail test_journal_order.TwoRuns.test_D8_a_reader_of_an_earlier_run_can_neither_write_into_the_next_run_nor_end_it
must_fail test_journal_order.EarlyStops.test_E1_a_stop_in_the_first_50_ms_is_never_lost
# for the record only (it is luck there: the end overtook "STOP: landing" in about 1 Stop of 10)
last=$(BBM_CONTROL_PAYLOAD="$TMP/bb_mission_pkg" python3 -B -m unittest test_journal_order.RealStops 2>&1 | grep -E '^(AssertionError|OK|FAILED)' | head -2 | paste -sd' ')
echo "INFO  before the fix the 40 real Stops: $last"
bad=0
for i in $(seq 1 20); do
    BBM_CONTROL_PAYLOAD="$TMP/bb_mission_pkg" python3 -B -m unittest test_sandbox.Journals > /dev/null 2>&1 || bad=$((bad + 1))
done
echo "INFO  before the fix test_sandbox.Journals (strict again) failed in $bad of 20 runs"
# and the same tests on the code of this package
for t in test_journal_order test_sandbox.Journals; do
    out=$(python3 -B -m unittest "$t" 2>&1); code=$?
    last=$(echo "$out" | grep -E '^(Ran |OK|FAILED|AssertionError|[0-9]+ Stops)' | paste -sd' ')
    if [ $code = 0 ]; then echo "PASS  with the fix $t: $last"; else echo "FAIL  with the fix $t: $last"; fail=1; fi
done
[ $fail = 0 ] && echo 'ALL PASS' || echo 'SOME FAILED'
exit $fail
