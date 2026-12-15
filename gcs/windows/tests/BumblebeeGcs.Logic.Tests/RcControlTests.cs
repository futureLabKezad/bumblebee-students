// Copyright 2026 FutureLab
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

using BumblebeeGcs.Logic;
using BumblebeeGcs.Models;
using Xunit;

namespace BumblebeeGcs.Logic.Tests;

/// <summary>
/// GCS 1.5.0, the owner's words (30.11.2026): "in app it will be said that rc controller is operating".
///   R1  the banner from the telemetry alone: armed in a manual mode -- at once, whatever the server says
///   R2  no banner: not armed, armed unknown (without the server's word), OFFBOARD, the program's own landing
///   R3  an automatic mode is "not the program" only on the mission server's FRESH word "pilot" for that mode
///   R4  the telemetry is lost: the server's fresh word alone makes the banner
///   R5  the words: the banner, the refusal of a takeoff, the note next to STOP FLIGHT
///   R6  the server's `control` is read strictly; a broken or older reply is "no word"
///   R7  the note next to STOP FLIGHT never covers a Stop or a takeoff message, and goes away with the RC
///   R8  the reply to a Stop: with the RC in control it says that only the program was stopped
///   R9  through the real telemetry store: a pilot's mode switch on an armed drone gives the banner
/// </summary>
public class RcControlTests
{
    private const double Now = 1000.0;
    private static ServerControl Server(string who, string mode, bool manual = false, double age = 1.0) =>
        new(who, mode, manual, Now - age);

    [Theory]
    [InlineData("POSCTL")]
    [InlineData("ALTCTL")]
    [InlineData("STABILIZED")]
    [InlineData("ACRO")]
    [InlineData("MANUAL")]
    [InlineData("RATTITUDE")]
    [InlineData(" posctl ")]
    public void R1_armed_in_a_manual_mode_is_the_rc_at_once(string mode)
    {
        foreach (var server in new[] { null, Server("program", "OFFBOARD"), Server("nobody", ""), Server("unknown", "") })
        {
            var rc = RcControl.Now(true, mode, server, Now);
            Assert.NotNull(rc);
            Assert.True(rc!.Manual);
            Assert.Equal(mode.Trim().ToUpperInvariant(), rc.Mode);
        }
    }

    [Fact]
    public void R2_no_banner_when_the_program_or_nobody_flies()
    {
        Assert.Null(RcControl.Now(false, "POSCTL", null, Now));                       // not armed: nobody flies
        Assert.Null(RcControl.Now(false, "POSCTL", Server("pilot", "POSCTL", true), Now));   // the telemetry is fresher
        Assert.Null(RcControl.Now(null, "POSCTL", null, Now));                        // armed unknown, no word
        Assert.Null(RcControl.Now(true, "OFFBOARD", null, Now));
        Assert.Null(RcControl.Now(true, "OFFBOARD", Server("pilot", "POSCTL", true), Now));  // an old word about another mode
        Assert.Null(RcControl.Now(true, "OFFBOARD", Server("pilot", "OFFBOARD"), Now));      // a word that cannot be true
        Assert.Null(RcControl.Now(true, "AUTO.LAND", null, Now));                     // an older server: cannot tell
        Assert.Null(RcControl.Now(true, "AUTO.LAND", Server("program", "AUTO.LAND"), Now));  // the program's own landing
        Assert.Null(RcControl.Now(true, "", Server("pilot", "", false), Now));        // no mode at all
        Assert.Null(RcControl.Now(true, null, null, Now));
    }

    [Fact]
    public void R3_an_automatic_mode_needs_the_servers_fresh_word()
    {
        var rc = RcControl.Now(true, "AUTO.LAND", Server("pilot", "AUTO.LAND"), Now);
        Assert.Equal(new RcOperating("AUTO.LAND", false), rc);
        Assert.Equal(new RcOperating("AUTO.RTL", false), RcControl.Now(true, "AUTO.RTL", Server("pilot", "AUTO.RTL"), Now));
        // the word is about another mode, too old, or from the future: not used
        Assert.Null(RcControl.Now(true, "AUTO.LAND", Server("pilot", "AUTO.RTL"), Now));
        Assert.Null(RcControl.Now(true, "AUTO.LAND", Server("pilot", "AUTO.LAND", age: RcControl.ServerFreshSeconds + 0.1), Now));
        Assert.NotNull(RcControl.Now(true, "AUTO.LAND", Server("pilot", "AUTO.LAND", age: RcControl.ServerFreshSeconds - 0.1), Now));
        Assert.Null(RcControl.Now(true, "AUTO.LAND", Server("pilot", "AUTO.LAND", age: -5), Now));
    }

    [Fact]
    public void R4_without_telemetry_the_servers_fresh_word_is_enough()
    {
        Assert.Equal(new RcOperating("POSCTL", true), RcControl.Now(null, null, Server("pilot", "POSCTL", true), Now));
        Assert.Equal(new RcOperating("POSCTL", true), RcControl.Now(null, "OFFBOARD", Server("pilot", "posctl"), Now));
        Assert.Equal(new RcOperating("AUTO.LAND", false), RcControl.Now(null, null, Server("pilot", "AUTO.LAND"), Now));
        Assert.Null(RcControl.Now(null, null, Server("pilot", "POSCTL", true, age: 60), Now));
        Assert.Null(RcControl.Now(null, null, Server("program", "OFFBOARD"), Now));
        Assert.Null(RcControl.Now(null, null, Server("pilot", ""), Now));
    }

    [Fact]
    public void R5_the_words()
    {
        var pilot = new RcOperating("POSCTL", true);
        Assert.StartsWith("RC controller is operating — the pilot has control (mode POSCTL).", pilot.Banner);
        Assert.Contains("do not command the drone", pilot.Banner);
        Assert.Equal("the RC controller is operating — the pilot has control (mode POSCTL): no takeoff from the app", pilot.TakeoffRefusal);
        var failsafe = new RcOperating("AUTO.RTL", false);
        Assert.StartsWith("The flight program is not in control (mode AUTO.RTL): the RC controller or a failsafe", failsafe.Banner);
        Assert.Contains("do not command the drone", failsafe.Banner);
        Assert.Contains("AUTO.RTL", failsafe.TakeoffRefusal);
        Assert.Contains("no takeoff from the app", failsafe.TakeoffRefusal);
        Assert.Contains("STOP only ends the program", pilot.StopNote);
        Assert.Contains("does not land the drone", pilot.StopNote);
    }

    [Fact]
    public void R6_the_servers_control_is_read_strictly()
    {
        var c = RcControl.ParseControl("{\"running\":false,\"control\":{\"who\":\"pilot\",\"mode\":\"POSCTL\",\"manual\":true}}", Now);
        Assert.Equal(new ServerControl("pilot", "POSCTL", true, Now), c);
        Assert.Equal(new ServerControl("program", "AUTO.LAND", false, Now),
            RcControl.ParseControl("{\"control\":{\"who\":\"program\",\"mode\":\"AUTO.LAND\",\"landing\":true}}", Now));
        Assert.Equal(new ServerControl("unknown", "", false, Now), RcControl.ParseControl("{\"control\":{\"who\":\"unknown\",\"mode\":\"\"}}", Now));
        foreach (var bad in new[]
                 {
                     null, "", "not json", "[]", "{}", "{\"control\":null}", "{\"control\":\"pilot\"}", "{\"control\":{}}",
                     "{\"control\":{\"who\":7}}", "{\"control\":{\"who\":\"somebody\",\"mode\":\"POSCTL\"}}",
                     "{\"control\":{\"who\":\"pilot\",\"mode\":\"" + new string('X', 41) + "\"}}",
                 })
            Assert.Null(RcControl.ParseControl(bad, Now));
        // "manual" must be the JSON true; anything else is not manual
        Assert.False(RcControl.ParseControl("{\"control\":{\"who\":\"pilot\",\"mode\":\"POSCTL\",\"manual\":\"true\"}}", Now)!.Manual);
        // a server older than 0.3.0 (bb_mission 0.2.0 has `fcu` but no `control`)
        Assert.Null(RcControl.ParseControl("{\"running\":false,\"fcu\":{\"armed\":true,\"mode\":\"POSCTL\"}}", Now));
    }

    [Fact]
    public void R7_the_note_next_to_stop_flight()
    {
        var rc = new RcOperating("POSCTL", true);
        Assert.Equal(rc.StopNote, RcControl.StopNoteNow("", rc, false));
        Assert.Equal(rc.StopNote, RcControl.StopNoteNow(RcControl.ProgramRunningNote, rc, true));
        Assert.Equal(rc.StopNote, RcControl.StopNoteNow(rc.StopNote, rc, true));
        // a message about a Stop or a takeoff stays
        foreach (var busy in new[] { "sending STOP…", "STOP sent 10:00:00", "takeoff sent, waiting for the drone…",
                                     "STOP did not reach the drone: use the RC (CH8)" })
        {
            Assert.Equal(busy, RcControl.StopNoteNow(busy, rc, true));
            Assert.Equal(busy, RcControl.StopNoteNow(busy, null, true));
        }
        // the RC is no longer operating: its note goes, nothing else is touched
        Assert.Equal("", RcControl.StopNoteNow(rc.StopNote, null, false));
        Assert.Equal(RcControl.ProgramRunningNote, RcControl.StopNoteNow(rc.StopNote, null, true));
        Assert.Equal("", RcControl.StopNoteNow("", null, true));
        Assert.Equal(new RcOperating("AUTO.RTL", false).StopNote, rc.StopNote);    // one note for both kinds
    }

    [Fact]
    public void R8_the_reply_to_a_stop()
    {
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, "{\"result\":\"stopping: landing\"}", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, "{\"result\":\"nothing to stop\"}", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00: RC has control (mode POSCTL) — the program is stopped, the drone is not commanded",
            RcControl.StopResult(200, "{\"result\":\"stopping the program: …\",\"pilot\":\"POSCTL\"}", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, "{\"pilot\":7}", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, "{\"pilot\":\"\"}", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, "{\"pilot\":\"" + new string('X', 41) + "\"}", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, "not json", "10:00:00"));
        Assert.Equal("STOP sent 10:00:00", RcControl.StopResult(200, null, "10:00:00"));
        foreach (var code in new[] { 0, 403, 500 })
            Assert.Equal("STOP did not reach the drone: use the RC (CH8)",
                RcControl.StopResult(code, "{\"pilot\":\"POSCTL\"}", "10:00:00"));
    }

    [Fact]
    public void R9_through_the_telemetry_store()
    {
        var t = new TelemetryStore();
        t.SocketOpened("10.0.0.7", 100.0);
        t.ApplyState(true, true, "OFFBOARD", 100.5);
        Assert.Null(RcControl.Now(t.Armed, t.Mode, null, 100.5));
        t.ApplyState(true, true, "POSCTL", 101.5);            // the pilot moved the mode switch
        Assert.Equal(new RcOperating("POSCTL", true), RcControl.Now(t.Armed, t.Mode, null, 101.5));
        Assert.Equal(Controller.Pilot, t.InControl);
        t.ApplyState(true, false, "POSCTL", 102.5);           // landed and disarmed
        Assert.Null(RcControl.Now(t.Armed, t.Mode, null, 102.5));
        t.ApplyState(true, true, "POSCTL", 103.0);
        t.Evaluate(120.0);                                                          // the state went stale: armed is unknown
        Assert.Null(t.Armed);
        Assert.Null(RcControl.Now(t.Armed, t.Mode, null, 120.0));
        Assert.NotNull(RcControl.Now(t.Armed, t.Mode, new ServerControl("pilot", "POSCTL", true, 119.0), 120.0));
    }
}
