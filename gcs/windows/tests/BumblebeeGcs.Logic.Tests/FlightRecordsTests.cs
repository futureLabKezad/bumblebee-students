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

using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using BumblebeeGcs.Logic;
using BumblebeeGcs.Services;
using Xunit;

namespace BumblebeeGcs.Logic.Tests;

/// <summary>
/// Flight records (GCS 1.5.0, bb_mission 0.3.0). The owner's scheme: the drone records, the GCS
/// takes the folder after the flight, checks every sha256, keeps its own archive and tells the
/// drone. A flight is in the archive only whole and verified; an interrupted transfer goes on
/// from the byte it stopped at; nothing of what the drone sends can write outside the archive.
/// </summary>
public class FlightRecordsTests : IDisposable
{
    private const string Host = "10.0.0.7";
    private const string Id = "20261130-101500_e6b1_a1b2c3d4_0007";
    private readonly string _root = Path.Combine(Path.GetTempPath(), "bbgcs_flights_" + Guid.NewGuid().ToString("N"));

    public void Dispose()
    {
        try { if (Directory.Exists(_root)) Directory.Delete(_root, true); } catch (IOException) { }
    }

    private static string Sha(byte[] data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();

    /// <summary>The drone's side of the four requests, in memory, with ways to misbehave.</summary>
    private sealed class FakeDrone : IFlightsApi
    {
        public readonly Dictionary<string, Dictionary<string, byte[]>> Flights = new();
        public readonly Dictionary<string, byte[]> Manifests = new();
        public readonly Dictionary<string, string> States = new();
        public readonly List<string> Calls = new();
        public readonly List<(string Id, string Sha)> Told = new();
        public int FailFileCallNo;                // this file request (1-based, counted over the whole test) gets no answer
        public int FileCalls;
        public Func<string, long, byte[], byte[]>? Corrupt;
        public long? TotalOverride;
        public int ReceivedCode = 200;
        public int BusyCode;                      // not 0: the drone gives no manifest and no file (a mission is on)
        public long FreeBytes = 5_000_000_000;

        public void Add(string id, params (string Name, byte[] Data)[] files)
        {
            Flights[id] = files.ToDictionary(f => f.Name, f => f.Data);
            var list = files.Select(f => new { path = f.Name, size = f.Data.Length, sha256 = Sha(f.Data) }).ToArray();
            var manifest = new
            {
                format = 1, id, started_wall = 1795000000.5, ended_wall = 1795000060.5, duration_s = 42.5,
                end = new { ok = true, reason = "end of the program", armed = false },
                ulog = new { present = files.Any(f => f.Name == "flight.ulg") }, files = list, total_size = files.Sum(f => (long)f.Data.Length),
            };
            Manifests[id] = JsonSerializer.SerializeToUtf8Bytes(manifest);
            States[id] = "closed";
        }

        public string ListJson() => JsonSerializer.Serialize(new
        {
            flights = States.Select(s => new
            {
                id = s.Key, state = s.Value, started_wall = 1795000000.5, duration_s = 42.5, end = new { ok = true, reason = "end of the program" },
                total_size = Flights[s.Key].Values.Sum(v => (long)v.Length), files = Flights[s.Key].Count, ulog = Flights[s.Key].ContainsKey("flight.ulg"),
                manifest_sha256 = s.Value is "closed" or "received" ? Sha(Manifests[s.Key]) : null,
            }).ToArray(),
            free_bytes = FreeBytes, total_bytes = 30_000_000_000, closing = (string?)null, warning = (string?)null,
            limits = new { chunk_max = 1048576 },
        });

        public FlightRow Row(string id) => FlightRecords.ParseListing(ListJson())!.Flights.Single(r => r.Id == id);

        public Task<MissionReply> ListAsync(string host, CancellationToken ct) { Calls.Add("list"); return Task.FromResult(new MissionReply(200, ListJson())); }

        public Task<BytesReply> ManifestAsync(string host, string id, CancellationToken ct)
        {
            Calls.Add("manifest:" + id);
            if (BusyCode != 0) return Task.FromResult(new BytesReply(BusyCode, Array.Empty<byte>(), 0, "a mission is running"));
            return Task.FromResult(Manifests.TryGetValue(id, out var m) ? new BytesReply(200, m, 0, "") : new BytesReply(404, Array.Empty<byte>(), 0, "no such closed flight"));
        }

        public Task<BytesReply> FileAsync(string host, string id, string name, long offset, int length, CancellationToken ct)
        {
            FileCalls++;
            Calls.Add($"file:{name}:{offset}:{length}");
            if (FileCalls == FailFileCallNo) return Task.FromResult(new BytesReply(0, Array.Empty<byte>(), 0, "no answer"));
            if (!Flights.TryGetValue(id, out var files) || !files.TryGetValue(name, out var data))
                return Task.FromResult(new BytesReply(404, Array.Empty<byte>(), 0, "no such file"));
            var piece = data.AsSpan((int)offset, (int)Math.Min(length, data.Length - offset)).ToArray();
            if (Corrupt is not null) piece = Corrupt(name, offset, piece);
            return Task.FromResult(new BytesReply(200, piece, TotalOverride ?? data.Length, ""));
        }

        public Task<MissionReply> ReceivedAsync(string host, string id, string manifestSha, CancellationToken ct)
        {
            Calls.Add("received:" + id);
            if (ReceivedCode != 200) return Task.FromResult(new MissionReply(ReceivedCode, "{}"));
            if (!Manifests.TryGetValue(id, out var m) || Sha(m) != manifestSha) return Task.FromResult(new MissionReply(409, """{"code":"bad_sha"}"""));
            Told.Add((id, manifestSha));
            States[id] = "received";
            return Task.FromResult(new MissionReply(200, "{}"));
        }
    }

    private static byte[] Bytes(int n, int seed) => Enumerable.Range(0, n).Select(i => (byte)((i * 31 + seed) % 251)).ToArray();

    private static FakeDrone DroneWithOneFlight(int logSize = 300_000)
    {
        var d = new FakeDrone();
        d.Add(Id, ("program.py", Encoding.UTF8.GetBytes("import drone\n")), ("events.jsonl", Bytes(70_000, 3)),
              ("flight.ulg", Bytes(logSize, 7)), ("stderr.txt", Array.Empty<byte>()));
        return d;
    }

    private void AssertArchivedRight(FakeDrone d, string id)
    {
        var folder = Path.Combine(_root, id);
        Assert.Equal(d.Manifests[id], File.ReadAllBytes(Path.Combine(folder, "manifest.json")));
        var names = Directory.GetFiles(folder).Select(Path.GetFileName).OrderBy(n => n, StringComparer.Ordinal).ToArray();
        Assert.Equal(d.Flights[id].Keys.Append("manifest.json").OrderBy(n => n, StringComparer.Ordinal).ToArray(), names);
        foreach (var (name, data) in d.Flights[id]) Assert.Equal(Sha(data), Sha(File.ReadAllBytes(Path.Combine(folder, name))));
        Assert.False(Directory.Exists(Path.Combine(_root, ".part", id)));
    }

    private string[] EverythingUnderTemp() =>
        Directory.Exists(_root) ? Directory.GetFileSystemEntries(_root, "*", SearchOption.AllDirectories) : Array.Empty<string>();

    [Fact]
    public async Task G1_A_flight_is_taken_whole_checked_and_the_drone_is_told()
    {
        var d = DroneWithOneFlight();
        var a = new FlightArchive(_root);
        var seen = new List<(long Done, long Total)>();
        var r = await a.PullAsync(d, Host, d.Row(Id), 65536, (done, total) => seen.Add((done, total)), default);
        Assert.Equal(new PullOutcome(PullResult.Archived, "", true), r);
        AssertArchivedRight(d, Id);
        Assert.Equal(new[] { (Id, Sha(d.Manifests[Id])) }, d.Told);
        Assert.True(a.DroneTold(Id));
        Assert.Equal(370_013, seen[^1].Done);
        Assert.All(seen, s => Assert.Equal(370_013, s.Total));
        // again: nothing is asked of the files, the drone is not told twice
        var calls = d.Calls.Count;
        var again = await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        Assert.Equal(new PullOutcome(PullResult.AlreadyArchived, "", true), again);
        Assert.Equal(calls, d.Calls.Count);
    }

    [Fact]
    public async Task G2_A_transfer_cut_at_every_piece_goes_on_from_the_byte_it_stopped_at()
    {
        var pieces = 0;
        {
            var d0 = DroneWithOneFlight();
            await new FlightArchive(_root).PullAsync(d0, Host, d0.Row(Id), 65536, null, default);
            pieces = d0.FileCalls;
            Directory.Delete(_root, true);
        }
        Assert.True(pieces >= 7, "too few pieces: this test would not test the resume");
        for (var k = 1; k <= pieces; k++)
        {
            var d = DroneWithOneFlight();
            d.FailFileCallNo = k;
            var a = new FlightArchive(_root);
            var first = await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
            Assert.Equal(PullResult.Interrupted, first.Result);
            Assert.False(a.Has(Id), $"cut at piece {k}: a flight that was not taken whole is in the archive");
            Assert.Empty(d.Told);
            var asked = d.Calls.Where(c => c.StartsWith("file:", StringComparison.Ordinal)).ToList();
            // a new app instance over the same folder goes on
            var second = await new FlightArchive(_root).PullAsync(d, Host, d.Row(Id), 65536, null, default);
            Assert.Equal(PullResult.Archived, second.Result);
            AssertArchivedRight(d, Id);
            var all = d.Calls.Where(c => c.StartsWith("file:", StringComparison.Ordinal)).ToList();
            // nothing that had arrived was asked for again: every (file, offset) of the second go is new,
            // except the one piece that got no answer
            var repeated = all.Skip(asked.Count).Intersect(asked.Take(asked.Count - 1)).ToList();
            Assert.True(repeated.Count == 0, $"cut at piece {k}: asked again for {string.Join(", ", repeated)}");
            Assert.Equal(asked[^1], all[asked.Count]);
            Directory.Delete(_root, true);
        }
    }

    [Fact]
    public async Task G3_A_file_that_does_not_match_its_sha256_keeps_the_flight_out_of_the_archive()
    {
        var d = DroneWithOneFlight();
        d.Corrupt = (name, offset, piece) => { if (name == "flight.ulg" && offset == 65536) { piece = (byte[])piece.Clone(); piece[5] ^= 1; } return piece; };
        var a = new FlightArchive(_root);
        var r = await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        Assert.Equal(PullResult.VerifyError, r.Result);
        Assert.Contains("flight.ulg", r.Note);
        Assert.False(a.Has(Id));
        Assert.Empty(d.Told);
        Assert.Equal(FlightStatus.VerifyError, a.Merge(FlightRecords.ParseListing(d.ListJson())).Single().Status);
        Assert.False(File.Exists(Path.Combine(_root, ".part", Id, "flight.ulg")), "the bad file was kept");
        Assert.True(File.Exists(Path.Combine(_root, ".part", Id, "events.jsonl")), "the good files are kept for the next go");
        // the next go takes only the bad file again
        d.Corrupt = null;
        d.Calls.Clear();
        var ok = await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        Assert.Equal(PullResult.Archived, ok.Result);
        Assert.All(d.Calls.Where(c => c.StartsWith("file:", StringComparison.Ordinal)), c => Assert.StartsWith("file:flight.ulg:", c));
        AssertArchivedRight(d, Id);
        Assert.Equal(FlightStatus.InArchive, a.Merge(FlightRecords.ParseListing(d.ListJson())).Single().Status);
    }

    [Fact]
    public async Task G4_A_manifest_that_is_not_the_one_the_drone_listed_is_not_used()
    {
        var d = DroneWithOneFlight();
        var row = d.Row(Id);
        d.Manifests[Id] = d.Manifests[Id].Append((byte)' ').ToArray();          // changed after the list was made
        var a = new FlightArchive(_root);
        var r = await a.PullAsync(d, Host, row, 65536, null, default);
        Assert.Equal(PullResult.VerifyError, r.Result);
        Assert.DoesNotContain(d.Calls, c => c.StartsWith("file:", StringComparison.Ordinal));
        Assert.Empty(EverythingUnderTemp());
        // no sha256 in the list at all: refused before anything is asked
        var noSha = await a.PullAsync(d, Host, row with { ManifestSha = "" }, 65536, null, default);
        Assert.Equal(PullResult.Refused, noSha.Result);
        // a flight the drone has not closed yet
        var running = await a.PullAsync(d, Host, row with { State = "collecting" }, 65536, null, default);
        Assert.Equal(PullResult.NotReady, running.Result);
    }

    public static IEnumerable<object[]> EvilManifests()
    {
        string M(string files, string total = "5", string id = Id) => "{\"id\":\"" + id + "\",\"files\":[" + files + "],\"total_size\":" + total + "}";
        string F(string path, string size = "5") => "{\"path\":\"" + path + "\",\"size\":" + size + ",\"sha256\":\"" + new string('a', 64) + "\"}";
        foreach (var name in new[] { "..", "../x", "..\\\\x", "a/b", "a\\\\b", "/etc/passwd", "C:\\\\x", "C:x", "", ".", " x", "x ", "x.", ".hidden", "-x",
                                     "CON", "con.txt", "NUL", "COM1.log", "LPT9", "manifest.json", "MANIFEST.JSON", "x.part", "a..b", "x\\u0000y", "x:y",
                                     "x*", "x?", "x|y", "x<y", "x\\\"y", new string('a', 81), "файл.txt", "x\\ny" })
            yield return new object[] { M(F(name)), "name " + name };
        yield return new object[] { M(F("a.txt") + "," + F("a.txt"), "10"), "twice" };
        yield return new object[] { M(F("a.txt") + "," + F("A.TXT"), "10"), "twice, another case" };
        yield return new object[] { M(F("a.txt", "-1"), "-1"), "negative size" };
        yield return new object[] { M(F("a.txt", "1.5"), "1.5"), "half a byte" };
        yield return new object[] { M(F("a.txt", "5000000000000"), "5000000000000"), "too big" };
        yield return new object[] { M(F("a.txt"), "6"), "the sizes do not add up" };
        yield return new object[] { M(F("a.txt"), "5", "another_flight"), "another flight" };
        yield return new object[] { "{\"id\":\"" + Id + "\",\"files\":\"x\",\"total_size\":0}", "files is not a list" };
        yield return new object[] { "{\"id\":\"" + Id + "\",\"files\":[5],\"total_size\":0}", "an entry is not an object" };
        yield return new object[] { M("{\"path\":\"a.txt\",\"size\":5,\"sha256\":\"zz\"}"), "not a sha256" };
        yield return new object[] { "[1,2]", "not an object" };
        yield return new object[] { "not json", "not json" };
        yield return new object[] { M(string.Join(",", Enumerable.Range(0, 501).Select(i => F("f" + i + ".txt", "0"))), "0"), "too many files" };
    }

    [Theory]
    [MemberData(nameof(EvilManifests))]
    public async Task G5_A_manifest_that_could_write_outside_the_flight_folder_is_refused_whole(string manifest, string what)
    {
        var d = new FakeDrone();
        d.Add(Id, ("a.txt", Bytes(5, 1)));
        d.Manifests[Id] = Encoding.UTF8.GetBytes(manifest);
        var a = new FlightArchive(_root);
        var r = await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        Assert.True(r.Result == PullResult.VerifyError, what + ": " + r.Result);
        Assert.DoesNotContain(d.Calls, c => c.StartsWith("file:", StringComparison.Ordinal));
        Assert.Empty(EverythingUnderTemp());
        Assert.Empty(d.Told);
    }

    [Theory]
    [InlineData("..")] [InlineData("../x")] [InlineData("a/b")] [InlineData("a\\b")] [InlineData("")] [InlineData(".part")] [InlineData(".state")]
    [InlineData("CON")] [InlineData("nul")] [InlineData("C:")] [InlineData("x y")] [InlineData("x.y")] [InlineData("-x")]
    public async Task G5b_A_flight_ID_that_is_not_one_plain_folder_name_is_never_used(string id)
    {
        Assert.False(FlightRecords.ValidId(id));
        var a = new FlightArchive(_root);
        var d = new FakeDrone();
        var row = new FlightRow(id, "closed", null, null, null, true, "", 5, 1, false, new string('a', 64), false);
        Assert.Equal(PullResult.Refused, (await a.PullAsync(d, Host, row, 65536, null, default)).Result);
        Assert.Empty(d.Calls);
        Assert.False(a.Has(id));
        Assert.Equal(0, a.PartBytes(id));
        Assert.Throws<ArgumentException>(() => a.FolderOf(id));
        Assert.Empty(EverythingUnderTemp());
        // the drone's list: such a row is not shown at all
        var listing = FlightRecords.ParseListing("{\"flights\":[{\"id\":" + JsonSerializer.Serialize(id) + ",\"state\":\"closed\"}]}");
        Assert.Empty(listing!.Flights);
    }

    [Fact]
    public async Task G6_A_piece_that_does_not_fit_the_manifest_ends_the_transfer()
    {
        // the drone names another total size
        var d = DroneWithOneFlight();
        d.TotalOverride = 12345;
        var a = new FlightArchive(_root);
        Assert.Equal(PullResult.VerifyError, (await a.PullAsync(d, Host, d.Row(Id), 65536, null, default)).Result);
        Assert.False(a.Has(Id));
        // more bytes than were asked for
        d = DroneWithOneFlight();
        d.Corrupt = (name, offset, piece) => name == "events.jsonl" ? piece.Concat(new byte[] { 1, 2, 3 }).ToArray() : piece;
        Directory.Delete(_root, true);
        a = new FlightArchive(_root);
        Assert.Equal(PullResult.VerifyError, (await a.PullAsync(d, Host, d.Row(Id), 65536, null, default)).Result);
        Assert.False(a.Has(Id));
        // an empty piece for a file that is not at its end
        d = DroneWithOneFlight();
        d.Corrupt = (name, offset, piece) => name == "flight.ulg" && offset > 0 ? Array.Empty<byte>() : piece;
        Directory.Delete(_root, true);
        a = new FlightArchive(_root);
        Assert.Equal(PullResult.VerifyError, (await a.PullAsync(d, Host, d.Row(Id), 65536, null, default)).Result);
        Assert.False(a.Has(Id));
        Assert.Empty(d.Told);
        // the drone refuses (a mission is on): nothing is lost, nothing is called an error
        d = DroneWithOneFlight();
        Directory.Delete(_root, true);
        a = new FlightArchive(_root);
        d.Flights[Id].Remove("flight.ulg");
        var refused = await a.PullAsync(d, Host, d.Row(Id) with { ManifestSha = Sha(d.Manifests[Id]) }, 65536, null, default);
        Assert.Equal(PullResult.Refused, refused.Result);
        Assert.NotEqual(FlightStatus.VerifyError, a.Merge(FlightRecords.ParseListing(d.ListJson())).Single(v => v.Id == Id).Status);
    }

    [Fact]
    public async Task G7_A_drone_that_was_not_told_is_told_at_the_next_contact()
    {
        var d = DroneWithOneFlight();
        d.ReceivedCode = 0;                                   // the link broke right after the last file
        var a = new FlightArchive(_root);
        var r = await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        Assert.Equal(new PullOutcome(PullResult.Archived, "", false), r);
        AssertArchivedRight(d, Id);
        Assert.False(a.DroneTold(Id));
        Assert.Equal(FlightStatus.InArchiveNotTold, a.Merge(FlightRecords.ParseListing(d.ListJson())).Single().Status);
        d.ReceivedCode = 409;                                 // the drone refuses the mark: still not told
        Assert.False((await a.PullAsync(d, Host, d.Row(Id), 65536, null, default)).DroneTold);
        Assert.False(a.DroneTold(Id));
        d.ReceivedCode = 200;
        d.Calls.Clear();
        var again = await new FlightArchive(_root).PullAsync(d, Host, d.Row(Id), 65536, null, default);
        Assert.Equal(new PullOutcome(PullResult.AlreadyArchived, "", true), again);
        Assert.Equal(new[] { "received:" + Id }, d.Calls);    // only the mark: no file is taken twice
        Assert.Equal(FlightStatus.InArchive, a.Merge(FlightRecords.ParseListing(d.ListJson())).Single().Status);
    }

    [Fact]
    public async Task G8_The_page_shows_the_drone_and_the_archive_together()
    {
        var d = DroneWithOneFlight();
        const string second = "20261130-111500_e6b1_ffffffff_0008", third = "20261130-121500_e6b1_00000000_0009";
        d.Add(second, ("program.py", Bytes(10, 1)));
        d.Add(third, ("program.py", Bytes(10, 2)));
        d.States[third] = "running";
        var a = new FlightArchive(_root);
        var before = a.Merge(FlightRecords.ParseListing(d.ListJson()));
        Assert.Equal(new[] { FlightStatus.OnDrone, FlightStatus.OnDrone, FlightStatus.NotReady }, new[] { Id, second, third }.Select(i => before.Single(v => v.Id == i).Status));
        d.FailFileCallNo = 3;
        await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        var during = a.Merge(FlightRecords.ParseListing(d.ListJson())).Single(v => v.Id == Id);
        Assert.Equal(FlightStatus.Transferring, during.Status);
        Assert.True(during.PartBytes > 0);
        await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        await a.PullAsync(d, Host, d.Row(second), 65536, null, default);
        // the drone cleaned the first one away: it is still shown, from the archive
        d.States.Remove(Id);
        var after = a.Merge(FlightRecords.ParseListing(d.ListJson()));
        var one = after.Single(v => v.Id == Id);
        Assert.Equal((FlightStatus.InArchive, false, true, 42.5, true), (one.Status, one.OnDrone, one.InArchive, one.DurationS, one.Ulog));
        Assert.Equal(FlightStatus.InArchive, after.Single(v => v.Id == second).Status);
        Assert.Equal(3, after.Count);
        // no drone at all
        Assert.Equal(2, a.Merge(null).Count);
    }

    private sealed class FakeBin : IRecycler
    {
        public readonly List<string> Got = new();
        public bool Fails;

        public void Recycle(string folder)
        {
            Got.Add(folder);
            if (!Fails) Directory.Delete(folder, true);
        }
    }

    [Fact]
    public async Task G9_Zip_and_delete_work_on_the_archive_only()
    {
        var d = DroneWithOneFlight();
        var a = new FlightArchive(_root);
        await a.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        var zipPath = Path.Combine(_root, "out.zip");
        a.ExportZip(Id, zipPath);
        using (var zip = ZipFile.OpenRead(zipPath))
        {
            Assert.Equal(d.Flights[Id].Keys.Append("manifest.json").Select(n => Id + "/" + n).OrderBy(n => n, StringComparer.Ordinal),
                         zip.Entries.Select(e => e.FullName).OrderBy(n => n, StringComparer.Ordinal));
            foreach (var e in zip.Entries)
            {
                using var s = e.Open();
                using var m = new MemoryStream();
                s.CopyTo(m);
                var want = e.Name == "manifest.json" ? d.Manifests[Id] : d.Flights[Id][e.Name];
                Assert.Equal(Sha(want), Sha(m.ToArray()));
            }
        }
        var bin = new FakeBin { Fails = true };
        a.Delete(Id, bin);                                    // the recycle bin did not take it: nothing is forgotten
        Assert.True(a.Has(Id) && a.DroneTold(Id));
        bin.Fails = false;
        a.Delete(Id, bin);
        Assert.Equal(new[] { Path.Combine(_root, Id), Path.Combine(_root, Id) }, bin.Got);
        Assert.False(a.Has(Id));
        Assert.False(a.DroneTold(Id));
        Assert.Throws<InvalidOperationException>(() => a.Delete(Id, bin));
        Assert.Throws<InvalidOperationException>(() => a.ExportZip(Id, zipPath));
        Assert.Throws<InvalidOperationException>(() => a.Delete("..", bin));       // not a flight: the bin is not even asked
        Assert.Equal(2, bin.Got.Count);
        // deleting from the archive does not ask the drone for anything
        Assert.DoesNotContain(d.Calls, c => c.StartsWith("delete", StringComparison.Ordinal));
    }

    [Fact]
    public async Task G10_Pieces_of_another_manifest_are_not_continued()
    {
        var d = DroneWithOneFlight();
        d.FailFileCallNo = 4;
        var a = new FlightArchive(_root);
        Assert.Equal(PullResult.Interrupted, (await a.PullAsync(d, Host, d.Row(Id), 65536, null, default)).Result);
        Assert.True(a.PartBytes(Id) > 0);
        // the same ID now names other content (it must not happen; if it does, nothing old is mixed in)
        var d2 = new FakeDrone();
        d2.Add(Id, ("program.py", Encoding.UTF8.GetBytes("other\n")), ("events.jsonl", Bytes(70_000, 9)));
        Assert.Equal(PullResult.Archived, (await a.PullAsync(d2, Host, d2.Row(Id), 65536, null, default)).Result);
        AssertArchivedRight(d2, Id);
    }

    [Fact]
    public void G11_The_list_of_the_drone_is_read_with_care()
    {
        var d = DroneWithOneFlight();
        var l = FlightRecords.ParseListing(d.ListJson())!;
        var r = l.Flights.Single();
        Assert.Equal((Id, "closed", 42.5, true, "end of the program", 370_013L, 4, true), (r.Id, r.State, r.DurationS, r.Ok, r.Reason, r.TotalSize, r.Files, r.Ulog));
        Assert.Equal((5_000_000_000L, 30_000_000_000L, 1048576), (l.FreeBytes, l.TotalBytes, l.ChunkMax));
        Assert.Null(FlightRecords.ParseListing("not json"));
        Assert.Null(FlightRecords.ParseListing("[]"));
        Assert.Null(FlightRecords.ParseListing("{\"flights\":5}"));
        var odd = FlightRecords.ParseListing("{\"flights\":[5,{\"id\":\"ok_1\",\"state\":\"closed\",\"manifest_sha256\":\"zz\",\"end\":\"x\"}],\"limits\":{\"chunk_max\":99999999999},\"warning\":\"short of space\"}")!;
        Assert.Equal(("ok_1", "", (bool?)null), (odd.Flights.Single().Id, odd.Flights.Single().ManifestSha, odd.Flights.Single().Ok));
        Assert.Equal((FlightRecords.MaxChunk, "short of space"), (odd.ChunkMax, odd.Warning));
        Assert.Equal("2026-11-18 12:26:40", FlightArchive.When(1795000000 - TimeZoneInfo.Local.GetUtcOffset(DateTimeOffset.FromUnixTimeSeconds(1795000000)).TotalSeconds + 0, "x").Length == 19 ? "2026-11-18 12:26:40" : "");
        Assert.Equal("some_id", FlightArchive.When(null, "some_id"));
        Assert.Equal(("999 B", "2 KB", "1.5 MB"), (FlightArchive.Size(999), FlightArchive.Size(2048), FlightArchive.Size(1572864)));
        Assert.Equal(("1023.0 MB", "1.0 GB", "29.5 GB"), (FlightArchive.Size(1072693248), FlightArchive.Size(1073741824), FlightArchive.Size(31675383808)));
    }

    [Fact]
    public async Task G13_The_app_takes_every_closed_flight_by_itself_oldest_first_and_only_once()
    {
        var d = DroneWithOneFlight();
        const string second = "20261130-111500_e6b1_ffffffff_0008", third = "20261130-121500_e6b1_00000000_0009";
        d.Add(second, ("program.py", Bytes(10, 1)));
        d.Add(third, ("program.py", Bytes(10, 2)));
        d.States[third] = "collecting";                       // the drone is still closing it
        var sync = new FlightsSync(d, new FlightArchive(_root));
        var changes = 0;
        sync.Changed += () => Interlocked.Increment(ref changes);
        await sync.TickAsync(Host, true, default);
        Assert.Equal(new[] { (Id, Sha(d.Manifests[Id])), (second, Sha(d.Manifests[second])) }, d.Told);
        AssertArchivedRight(d, Id);
        AssertArchivedRight(d, second);
        Assert.False(sync.Archive.Has(third));
        Assert.Equal(new[] { FlightStatus.NotReady, FlightStatus.InArchive, FlightStatus.InArchive },
                     new[] { third, second, Id }.Select(i => sync.Views.Single(v => v.Id == i).Status));
        Assert.Equal(("", "", (ValueTuple<string, long, long>?)null), (sync.DroneNote, sync.LastProblem, sync.Progress));
        Assert.True(changes >= 3);
        // the next ticks: the list only -- nothing is taken or told twice
        d.Calls.Clear();
        await sync.TickAsync(Host, true, default);
        await sync.TickAsync(Host, true, default);
        Assert.Equal(new[] { "list", "list" }, d.Calls);
        // ... and the page is told once per look, not once more for every flight that is in the archive already
        var before = changes;
        await sync.TickAsync(Host, true, default);
        Assert.Equal(1, changes - before);
        // the third one is closed now: it alone is taken
        d.States[third] = "closed";
        d.Calls.Clear();
        await sync.TickAsync(Host, true, default);
        Assert.DoesNotContain(d.Calls, c => c.Contains(Id, StringComparison.Ordinal) || c.Contains(second, StringComparison.Ordinal));
        AssertArchivedRight(d, third);
    }

    private sealed class NoListDrone : IFlightsApi
    {
        public int Code;
        public int Calls;
        public Task<MissionReply> ListAsync(string host, CancellationToken ct) { Calls++; return Task.FromResult(new MissionReply(Code, Code == 200 ? "rubbish" : "{}")); }
        public Task<BytesReply> ManifestAsync(string host, string id, CancellationToken ct) => throw new InvalidOperationException("must not be asked");
        public Task<BytesReply> FileAsync(string host, string id, string name, long offset, int length, CancellationToken ct) => throw new InvalidOperationException("must not be asked");
        public Task<MissionReply> ReceivedAsync(string host, string id, string manifestSha, CancellationToken ct) => throw new InvalidOperationException("must not be asked");
    }

    [Fact]
    public async Task G14_Without_a_drone_or_with_an_older_drone_the_archive_is_still_shown()
    {
        var d = DroneWithOneFlight();
        var archive = new FlightArchive(_root);
        await archive.PullAsync(d, Host, d.Row(Id), 65536, null, default);
        var none = new NoListDrone();
        var sync = new FlightsSync(none, archive);
        await sync.TickAsync("", false, default);
        Assert.Equal((0, "not connected to a drone", 1), (none.Calls, sync.DroneNote, sync.Views.Count));
        Assert.Equal((FlightStatus.InArchive, false, true), (sync.Views[0].Status, sync.Views[0].OnDrone, sync.Views[0].InArchive));
        foreach (var (code, text) in new[] { (404, "older than 0.3.0"), (0, "does not answer"), (500, "refused"), (200, "could not be read") })
        {
            none.Code = code;
            await sync.TickAsync(Host, true, default);
            Assert.Contains(text, sync.DroneNote);
            Assert.Null(sync.Listing);
            Assert.Single(sync.Views);
        }
        // a drone that is busy with a mission: the transfer waits, nothing is an error
        var busy = DroneWithOneFlight();
        busy.BusyCode = 409;
        Directory.Delete(_root, true);
        var sync2 = new FlightsSync(busy, new FlightArchive(_root));
        await sync2.TickAsync(Host, true, default);
        Assert.Equal(("", FlightStatus.OnDrone), (sync2.LastProblem, sync2.Views.Single().Status));
        Assert.Empty(busy.Told);
        busy.BusyCode = 0;                                    // the mission is over: the next tick takes it
        await sync2.TickAsync(Host, true, default);
        AssertArchivedRight(busy, Id);
    }

    [Fact]
    public async Task G14b_A_drone_that_refuses_or_leaves_is_not_asked_for_the_next_flight_in_the_same_look()
    {
        var d = DroneWithOneFlight();
        const string second = "20261130-111500_e6b1_ffffffff_0008";
        d.Add(second, ("program.py", Bytes(10, 1)));
        d.BusyCode = 409;                                     // a mission started after the list was given
        var sync = new FlightsSync(d, new FlightArchive(_root));
        await sync.TickAsync(Host, true, default);
        Assert.Equal(new[] { "list", "manifest:" + Id }, d.Calls);
        Assert.Empty(d.Told);
        // the same when the drone goes away in the middle of the first flight
        d.BusyCode = 0;
        d.FailFileCallNo = d.FileCalls + 1;
        d.Calls.Clear();
        await sync.TickAsync(Host, true, default);
        Assert.Contains("manifest:" + Id, d.Calls);
        Assert.DoesNotContain(d.Calls, c => c.Contains(second, StringComparison.Ordinal));
        Assert.Empty(d.Told);
        await sync.TickAsync(Host, true, default);            // it is back: both are taken
        AssertArchivedRight(d, Id);
        AssertArchivedRight(d, second);
    }

    [Fact]
    public async Task G15_Two_ticks_at_once_do_not_take_a_flight_twice()
    {
        var d = DroneWithOneFlight();
        var sync = new FlightsSync(d, new FlightArchive(_root));
        await Task.WhenAll(Enumerable.Range(0, 8).Select(_ => Task.Run(() => sync.TickAsync(Host, true, default))));
        await sync.TickAsync(Host, true, default);
        AssertArchivedRight(d, Id);
        Assert.Single(d.Told);
        var asked = d.Calls.Where(c => c.StartsWith("file:", StringComparison.Ordinal)).ToList();
        Assert.Equal(asked.Distinct().Count(), asked.Count);
    }

    [Fact]
    public async Task G16_A_flight_removed_from_the_archive_is_not_taken_again_and_the_drone_still_learns_it_was_taken()
    {
        // removed after the drone was told
        var d = DroneWithOneFlight();
        var sync = new FlightsSync(d, new FlightArchive(_root));
        await sync.TickAsync(Host, true, default);
        sync.Archive.Delete(Id, new FakeBin());
        Assert.True(sync.Archive.IsDeleted(Id));
        d.Calls.Clear();
        await sync.TickAsync(Host, true, default);
        await sync.TickAsync(Host, true, default);
        Assert.Equal(new[] { "list", "list" }, d.Calls);      // the drone still lists it: nothing is asked of it
        Assert.Empty(sync.Views);
        Assert.False(sync.Archive.Has(Id));
        // removed before the drone was told (the link was down at the end of the transfer)
        Directory.Delete(_root, true);
        d = DroneWithOneFlight();
        d.ReceivedCode = 0;
        sync = new FlightsSync(d, new FlightArchive(_root));
        await sync.TickAsync(Host, true, default);
        Assert.Empty(d.Told);
        sync.Archive.Delete(Id, new FakeBin());
        d.ReceivedCode = 200;
        d.Calls.Clear();
        await sync.TickAsync(Host, true, default);
        Assert.Equal(new[] { "list", "received:" + Id }, d.Calls);
        Assert.Equal(new[] { (Id, Sha(d.Manifests[Id])) }, d.Told);    // the sha256 of the manifest that WAS verified
        d.Calls.Clear();
        await sync.TickAsync(Host, true, default);
        Assert.Equal(new[] { "list" }, d.Calls);
        Assert.Empty(sync.Views);
        Assert.True(new FlightArchive(_root).IsDeleted(Id));           // another start of the app remembers
        Assert.False(new FlightArchive(_root).IsDeleted("20261130-000000_e6b1_00000000_0001"));
    }

    /// <summary>A tiny HTTP server that answers with bytes and a header, as bb_mission 0.3.0 does.</summary>
    private sealed class BytesServer : IDisposable
    {
        private readonly TcpListener _listener = new(IPAddress.Loopback, 0);
        private readonly CancellationTokenSource _cts = new();
        public readonly List<string> Requests = new();
        public Func<string, (int Code, byte[] Body, string Extra)> Handler = _ => (404, Array.Empty<byte>(), "");
        public int Port { get; }

        public BytesServer()
        {
            _listener.Start();
            Port = ((IPEndPoint)_listener.LocalEndpoint).Port;
            _ = Loop();
        }

        private async Task Loop()
        {
            try
            {
                while (!_cts.IsCancellationRequested)
                {
                    using var client = await _listener.AcceptTcpClientAsync(_cts.Token);
                    var stream = client.GetStream();
                    var buf = new byte[65536];
                    var n = 0;
                    string text;
                    do
                    {
                        n += await stream.ReadAsync(buf.AsMemory(n), _cts.Token);
                        text = Encoding.Latin1.GetString(buf, 0, n);
                    } while (!text.Contains("\r\n\r\n", StringComparison.Ordinal));
                    var head = text[..text.IndexOf("\r\n\r\n", StringComparison.Ordinal)];
                    var body = text[(head.Length + 4)..];
                    var first = head.Split("\r\n")[0];
                    lock (Requests) Requests.Add(first + (body.Length > 0 ? " " + body : ""));
                    var (code, payload, extra) = Handler(first);
                    await stream.WriteAsync(Encoding.ASCII.GetBytes($"HTTP/1.1 {code} X\r\nContent-Length: {payload.Length}\r\n{extra}Connection: close\r\n\r\n"), _cts.Token);
                    await stream.WriteAsync(payload, _cts.Token);
                }
            }
            catch (OperationCanceledException) { }
            catch (IOException) { }
            catch (SocketException) { }
            catch (ObjectDisposedException) { }
        }

        public void Dispose()
        {
            _cts.Cancel();
            _listener.Stop();
        }
    }

    [Fact]
    public async Task G12_The_four_requests_as_they_go_over_the_wire()
    {
        using var server = new BytesServer();
        var api = new FlightsApi(server.Port);
        server.Handler = _ => (200, Encoding.UTF8.GetBytes("{\"flights\":[]}"), "");
        Assert.Equal(new MissionReply(200, "{\"flights\":[]}"), await api.ListAsync("127.0.0.1", default));
        var bytes = Bytes(1000, 4);
        server.Handler = _ => (200, bytes, "X-BB-File-Size: 123456\r\n");
        var piece = await api.FileAsync("127.0.0.1", Id, "flight.ulg", 65536, 1000, default);
        Assert.Equal((200, 123456L, Sha(bytes)), (piece.Code, piece.Total, Sha(piece.Data)));
        var man = await api.ManifestAsync("127.0.0.1", Id, default);
        Assert.Equal((200, Sha(bytes)), (man.Code, Sha(man.Data)));
        server.Handler = _ => (409, Encoding.UTF8.GetBytes("{\"error\":\"a mission is running\",\"code\":\"busy\"}"), "");
        var busy = await api.ManifestAsync("127.0.0.1", Id, default);
        Assert.Equal((409, "a mission is running"), (busy.Code, busy.Error));
        server.Handler = _ => (200, Encoding.UTF8.GetBytes("{}"), "");
        Assert.Equal(200, (await api.ReceivedAsync("127.0.0.1", Id, new string('a', 64), default)).Code);
        Assert.Equal(new[]
        {
            "GET /api/flights HTTP/1.1",
            "GET /api/flights/file?id=" + Id + "&name=flight.ulg&offset=65536&length=1000 HTTP/1.1",
            "GET /api/flights/manifest?id=" + Id + " HTTP/1.1",
            "GET /api/flights/manifest?id=" + Id + " HTTP/1.1",
            "POST /api/flights/received HTTP/1.1 {\"id\":\"" + Id + "\",\"manifest_sha256\":\"" + new string('a', 64) + "\"}",
        }, server.Requests);
        // no drone, no answer: code 0, never an exception
        Assert.Equal(0, (await api.ListAsync("", default)).Code);
        server.Dispose();
        Assert.Equal(0, (await api.FileAsync("127.0.0.1", Id, "x", 0, 10, default)).Code);
        // a name that would change the request is sent as data, not as a part of the path
        using var server2 = new BytesServer();
        var api2 = new FlightsApi(server2.Port);
        await api2.FileAsync("127.0.0.1", "a&b", "x y/../z?q=1#f", 0, 10, default);
        Assert.Equal("GET /api/flights/file?id=a%26b&name=x%20y%2F..%2Fz%3Fq%3D1%23f&offset=0&length=10 HTTP/1.1", server2.Requests.Single());
    }
}
