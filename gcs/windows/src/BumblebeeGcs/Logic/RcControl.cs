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

using System.Text.Json;

namespace BumblebeeGcs.Logic;

/// <summary>
/// What the drone's mission server says about who flies (`control` of its status, bb_mission 0.3.0):
/// who = "unknown" | "nobody" | "program" | "pilot". An older server has no such field (null here).
/// </summary>
public sealed record ServerControl(string Who, string Mode, bool Manual, double At);

/// <summary>
/// The RC controller (the pilot) or a failsafe of the flight controller flies the armed drone -- not
/// the flight program. Shown as a banner over every section; the app then starts no takeoff, and its
/// STOP only ends the program on the drone (the drone's broker commands nothing either).
/// </summary>
public sealed record RcOperating(string Mode, bool Manual)
{
    /// <summary>The banner. The owner's words (30.11.2026): "RC controller is operating".</summary>
    public string Banner => Manual
        ? $"RC controller is operating — the pilot has control (mode {Mode}). The app and the flight program do not command the drone."
        : $"The flight program is not in control (mode {Mode}): the RC controller or a failsafe of the flight controller. "
          + "The app and the flight program do not command the drone.";

    /// <summary>Why no takeoff can be asked for now (the Flight page shows these words).</summary>
    public string TakeoffRefusal => Manual
        ? $"the RC controller is operating — the pilot has control (mode {Mode}): no takeoff from the app"
        : $"the flight controller is in {Mode}, not started by the flight program (RC controller or failsafe): no takeoff from the app";

    /// <summary>Next to STOP FLIGHT: what the button does now. It stays there -- a program may still run.</summary>
    public string StopNote => "RC has control: STOP only ends the program, it does not land the drone";
}

/// <summary>GCS 1.5.0: who flies -- from the telemetry (armed, PX4 mode) and the mission server's word.</summary>
public static class RcControl
{
    /// <summary>The mission server's word is used this long after it was read.</summary>
    public const double ServerFreshSeconds = 8.0;

    static string Norm(string? mode) => (mode ?? "").Trim().ToUpperInvariant();

    /// <summary>Only a switch of the RC gives these modes (the same list as bb_mission 0.3.0).</summary>
    public static bool IsManual(string? mode) =>
        Norm(mode) is "MANUAL" or "ACRO" or "ALTCTL" or "POSCTL" or "STABILIZED" or "RATTITUDE";

    /// <summary>
    /// Null = no banner. From the telemetry alone: armed (a fresh state of a connected flight controller)
    /// in a manual mode -- at once, with no question to the drone. An automatic mode (AUTO.LAND, AUTO.RTL…)
    /// is the program's own landing or a failsafe: only the mission server can tell, and only its fresh
    /// word "pilot" makes the banner. With the armed state unknown here (the link to the telemetry is
    /// lost) the server's fresh word alone is enough.
    /// </summary>
    public static RcOperating? Now(bool? armed, string? mode, ServerControl? server, double now)
    {
        var fresh = server is not null && now - server.At >= 0 && now - server.At <= ServerFreshSeconds ? server : null;
        var m = Norm(mode);
        if (armed == true)
        {
            if (IsManual(m)) return new RcOperating(m, true);
            if (m == "OFFBOARD") return null;
            // the server looked at the same flight controller: its word counts for the mode it names
            if (fresh is { Who: "pilot" } && Norm(fresh.Mode) == m && m.Length > 0) return new RcOperating(m, false);
            return null;
        }
        if (armed is null && fresh is { Who: "pilot" } && Norm(fresh.Mode).Length > 0)
            return new RcOperating(Norm(fresh.Mode), IsManual(fresh.Mode));
        return null;
    }

    public const string ProgramRunningNote = "flight program running";

    /// <summary>
    /// The words next to STOP FLIGHT when who flies changes. While the RC is operating they say what the
    /// button does now -- but never over a message about a Stop or a takeoff that is on its way or was just
    /// answered. When the RC is no longer operating, its note goes away (back to "flight program running"
    /// if one is).
    /// </summary>
    public static string StopNoteNow(string current, RcOperating? rc, bool missionActive)
    {
        var mine = new RcOperating("", true).StopNote;
        if (rc is not null) return current is "" or ProgramRunningNote ? rc.StopNote : current;
        return current == mine ? (missionActive ? ProgramRunningNote : "") : current;
    }

    /// <summary>`control` of a status reply of the mission server; null for an older server or a broken reply.</summary>
    public static ServerControl? ParseControl(string? statusJson, double now)
    {
        if (string.IsNullOrEmpty(statusJson)) return null;
        try
        {
            using var doc = JsonDocument.Parse(statusJson);
            if (doc.RootElement.ValueKind != JsonValueKind.Object
                || !doc.RootElement.TryGetProperty("control", out var c) || c.ValueKind != JsonValueKind.Object) return null;
            if (!c.TryGetProperty("who", out var who) || who.ValueKind != JsonValueKind.String) return null;
            var w = who.GetString() ?? "";
            if (w is not ("unknown" or "nobody" or "program" or "pilot")) return null;
            var mode = c.TryGetProperty("mode", out var md) && md.ValueKind == JsonValueKind.String ? md.GetString() ?? "" : "";
            if (mode.Length > 40) return null;
            var manual = c.TryGetProperty("manual", out var mn) && mn.ValueKind == JsonValueKind.True;
            return new ServerControl(w, mode, manual, now);
        }
        catch (JsonException) { return null; }
    }

    /// <summary>
    /// What to show next to STOP FLIGHT after the drone answered a Stop. The server of 0.3.0 names the
    /// pilot's mode when the Stop only ended the program; else the usual "STOP sent".
    /// </summary>
    public static string StopResult(int code, string? json, string time)
    {
        if (code != 200) return "STOP did not reach the drone: use the RC (CH8)";
        var mode = "";
        try
        {
            using var doc = JsonDocument.Parse(json ?? "");
            if (doc.RootElement.ValueKind == JsonValueKind.Object
                && doc.RootElement.TryGetProperty("pilot", out var p) && p.ValueKind == JsonValueKind.String)
                mode = (p.GetString() ?? "").Trim();
        }
        catch (JsonException) { }
        return mode.Length is > 0 and <= 40
            ? $"STOP sent {time}: RC has control (mode {mode}) — the program is stopped, the drone is not commanded"
            : "STOP sent " + time;
    }
}
