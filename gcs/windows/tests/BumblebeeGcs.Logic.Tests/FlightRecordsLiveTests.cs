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

using System.Security.Cryptography;
using BumblebeeGcs.Logic;
using BumblebeeGcs.Services;
using Xunit;

namespace BumblebeeGcs.Logic.Tests;

/// <summary>Runs only when BB_FLIGHTS_LIVE names a running mission server: "host:port|folder of its runs".</summary>
public sealed class LiveFactAttribute : FactAttribute
{
    public LiveFactAttribute()
    {
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BB_FLIGHTS_LIVE")))
            Skip = "needs a running bb_mission 0.3.0 with flights: set BB_FLIGHTS_LIVE=host:port|runs folder (see FlightRecordsLiveTests.cs)";
    }
}

/// <summary>
/// The real thing end to end, without a drone: the app's own code (FlightsApi, FlightsSync,
/// FlightArchive) against the REAL mission server 0.3.0 running with its fake drone (WSL), over
/// HTTP. The files in the archive are compared with the files in the server's own run folders,
/// read straight from its disk -- not through the code under test.
/// </summary>
public class FlightRecordsLiveTests
{
    private static string Sha(string path)
    {
        using var f = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant();
    }

    [LiveFact]
    public async Task L1_The_app_takes_the_flights_of_a_real_mission_server_and_they_match_its_disk()
    {
        var parts = Environment.GetEnvironmentVariable("BB_FLIGHTS_LIVE")!.Split('|');
        var hostPort = parts[0].Split(':');
        var (host, port, droneRuns) = (hostPort[0], int.Parse(hostPort[1]), parts[1]);
        var root = Path.Combine(Path.GetTempPath(), "bbgcs_live_" + Guid.NewGuid().ToString("N"));
        try
        {
            var api = new FlightsApi(port);
            var sync = new FlightsSync(api, new FlightArchive(root));
            await sync.TickAsync(host, true, default);
            Assert.Equal("", sync.DroneNote);
            Assert.Equal("", sync.LastProblem);
            var listing = sync.Listing!;
            Assert.True(listing.Flights.Count >= 3, "the server has fewer than 3 flights");
            Assert.All(sync.Views, v => Assert.Equal(FlightStatus.InArchive, v.Status));
            var bytes = 0L;
            foreach (var row in listing.Flights)
            {
                var mine = Path.Combine(root, row.Id);
                var theirs = Path.Combine(droneRuns, row.Id);
                Assert.Equal(File.ReadAllBytes(Path.Combine(theirs, "manifest.json")), File.ReadAllBytes(Path.Combine(mine, "manifest.json")));
                var names = Directory.GetFiles(mine).Select(Path.GetFileName).Where(n => n != "manifest.json").OrderBy(n => n, StringComparer.Ordinal).ToArray();
                var drone = Directory.GetFiles(theirs).Select(Path.GetFileName)
                                     .Where(n => n is not ("manifest.json" or "manifest.sha256" or "STATE" or "received.json")).OrderBy(n => n, StringComparer.Ordinal).ToArray();
                Assert.Equal(drone, names);
                foreach (var n in names)
                {
                    Assert.Equal(Sha(Path.Combine(theirs, n!)), Sha(Path.Combine(mine, n!)));
                    bytes += new FileInfo(Path.Combine(mine, n!)).Length;
                }
                // the drone was told, and it wrote that down
                Assert.Equal("received", File.ReadAllText(Path.Combine(theirs, "STATE")).Trim());
                Assert.True(File.Exists(Path.Combine(theirs, "received.json")));
            }
            Assert.True(bytes > 3_000_000, "the PX4 log of the fake card was not among the files");
            Assert.Contains(listing.Flights, r => r.Ulog);
            // again: the list only
            await sync.TickAsync(host, true, default);
            Assert.All(sync.Views, v => Assert.Equal(FlightStatus.InArchive, v.Status));
            Assert.All(sync.Listing!.Flights, r => Assert.Equal("received", r.State));
            // a zip of the flight with the log
            var big = listing.Flights.First(r => r.Ulog).Id;
            var zip = Path.Combine(root, "one.zip");
            sync.Archive.ExportZip(big, zip);
            using var z = System.IO.Compression.ZipFile.OpenRead(zip);
            Assert.Contains(z.Entries, e => e.FullName == big + "/flight.ulg" && e.Length == 3_000_000);
        }
        finally
        {
            try { if (Directory.Exists(root)) Directory.Delete(root, true); } catch (IOException) { }
        }
    }
}
