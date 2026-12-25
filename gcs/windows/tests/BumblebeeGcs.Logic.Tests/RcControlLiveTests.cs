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
using BumblebeeGcs.Services;
using Xunit;

namespace BumblebeeGcs.Logic.Tests;

/// <summary>Runs only when BB_RC_LIVE names a running mission server whose flight controller is "armed, POSCTL".</summary>
public sealed class RcLiveFactAttribute : FactAttribute
{
    public RcLiveFactAttribute()
    {
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BB_RC_LIVE")))
            Skip = "needs a running bb_mission 0.3.0 with a pilot at the RC: set BB_RC_LIVE=host:port (see RcControlLiveTests.cs)";
    }
}

/// <summary>
/// The two sides together, without a drone: the app's own code (MissionApi, RcControl) against the REAL
/// mission server 0.3.0 (WSL, `work/live_server.py PORT DIR rc`: its fake flight controller is armed in
/// POSCTL -- a pilot flies by the RC). What the server really sends is what the app really reads.
/// </summary>
public class RcControlLiveTests
{
    [RcLiveFact]
    public async Task L2_The_app_reads_who_flies_from_a_real_mission_server_and_its_stop_reply()
    {
        var hostPort = Environment.GetEnvironmentVariable("BB_RC_LIVE")!.Split(':');
        var (host, port) = (hostPort[0], int.Parse(hostPort[1]));
        var api = new MissionApi(port);
        var status = await api.StatusAsync(host, int.MaxValue);
        Assert.Equal(200, status.Code);
        var word = RcControl.ParseControl(status.Json, 50.0);
        Assert.Equal(new ServerControl("pilot", "POSCTL", true, 50.0), word);
        // the app has no telemetry here (no rosbridge): the server's word alone makes the banner
        var rc = RcControl.Now(null, null, word, 51.0);
        Assert.Equal(new RcOperating("POSCTL", true), rc);
        Assert.StartsWith("RC controller is operating — the pilot has control (mode POSCTL).", rc!.Banner);
        // STOP FLIGHT: the server answers that the pilot has control; the note next to the button says so
        var stop = await api.StopAsync(host);
        Assert.Equal(200, stop.Code);
        Assert.Equal("STOP sent 10:00:00: RC has control (mode POSCTL) — the program is stopped, the drone is not commanded",
            RcControl.StopResult(stop.Code, stop.Json, "10:00:00"));
    }
}
