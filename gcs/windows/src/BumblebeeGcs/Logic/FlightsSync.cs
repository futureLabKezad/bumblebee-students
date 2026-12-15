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

namespace BumblebeeGcs.Logic;

/// <summary>
/// Takes the flight records of the connected drone into the archive, by itself: asked every
/// few seconds, it lists the drone's flights and takes those that are closed and not in the
/// archive yet, one after another, oldest first. During a flight it writes nothing: the drone
/// gives no record while a mission is on, and this only waits for the next tick.
/// </summary>
public sealed class FlightsSync
{
    private readonly IFlightsApi _api;
    private readonly FlightArchive _archive;
    private int _busy;

    public FlightArchive Archive => _archive;
    public FlightsListing? Listing { get; private set; }
    public IReadOnlyList<FlightView> Views { get; private set; } = Array.Empty<FlightView>();
    /// <summary>Why there is no list of the drone (empty when there is one).</summary>
    public string DroneNote { get; private set; } = "";
    /// <summary>What went wrong with the last flight taken (empty when nothing did).</summary>
    public string LastProblem { get; private set; } = "";
    public (string Id, long Done, long Total)? Progress { get; private set; }

    /// <summary>Raised from the thread the tick runs on (not the UI thread).</summary>
    public event Action? Changed;

    public FlightsSync(IFlightsApi api, FlightArchive archive)
    {
        _api = api;
        _archive = archive;
    }

    /// <summary>The archive alone, without asking a drone (the page shows it at once).</summary>
    public void ShowArchive()
    {
        try { Views = _archive.Merge(Listing); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        Changed?.Invoke();
    }

    public async Task TickAsync(string host, bool connected, CancellationToken ct)
    {
        if (Interlocked.Exchange(ref _busy, 1) == 1) return;          // one at a time: a slow transfer is not started twice
        try
        {
            FlightsListing? listing = null;
            var note = "not connected to a drone";
            if (connected && !string.IsNullOrEmpty(host))
            {
                var r = await _api.ListAsync(host, ct);
                if (r.Code == 200) listing = FlightRecords.ParseListing(r.Json);
                note = r.Code switch
                {
                    200 => listing is null ? "the drone's list of flights could not be read" : "",
                    404 => "this drone keeps no flight records (its mission server is older than 0.3.0)",
                    0 => "the drone's mission server does not answer",
                    _ => "the drone refused the list of flights (" + r.Code + ")",
                };
            }
            Listing = listing;
            DroneNote = note;
            Views = _archive.Merge(listing);
            Changed?.Invoke();
            if (listing is null) return;

            var rows = listing.Flights.ToList();
            for (var i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                if (row.State is not ("closed" or "received")) continue;
                if (row.State == "received" && _archive.Has(row.Id) && _archive.DroneTold(row.Id)) continue;
                if (row.State == "received" && _archive.IsDeleted(row.Id) && !_archive.Has(row.Id)) continue;
                long shown = -1;
                var outcome = await _archive.PullAsync(_api, host, row, listing.ChunkMax, (done, total) =>
                {
                    Progress = (row.Id, done, total);
                    if (done - shown < 262144 && done != total) return;   // not for every piece
                    shown = done;
                    Changed?.Invoke();
                }, ct);
                Progress = null;
                LastProblem = outcome.Result is PullResult.VerifyError ? row.Id + ": " + outcome.Note : "";
                if (outcome.DroneTold) rows[i] = row with { State = "received" };
                Listing = listing with { Flights = rows.ToList() };
                Views = _archive.Merge(Listing);
                Changed?.Invoke();
                if (outcome.Result is PullResult.Interrupted or PullResult.Refused) break;   // away or busy: the next tick goes on
            }
        }
        catch (OperationCanceledException) { }
        catch (IOException e) { LastProblem = "the archive on this PC: " + e.Message; Progress = null; Changed?.Invoke(); }
        catch (UnauthorizedAccessException e) { LastProblem = "the archive on this PC: " + e.Message; Progress = null; Changed?.Invoke(); }
        finally { Interlocked.Exchange(ref _busy, 0); }
    }
}
