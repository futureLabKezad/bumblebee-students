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
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace BumblebeeGcs.Logic;

/// <summary>A reply that carries bytes: a manifest or a piece of a file. Code 0 = no answer.</summary>
public readonly record struct BytesReply(int Code, byte[] Data, long Total, string Error);

/// <summary>
/// The four flight-record requests of the drone's mission server (bb_mission 0.3.0, port 8766).
/// They only READ what the drone has recorded and tell it "this flight is in my archive":
/// nothing here arms, flies, changes a mode or a PX4 parameter.
/// </summary>
public interface IFlightsApi
{
    Task<MissionReply> ListAsync(string host, CancellationToken ct);
    Task<BytesReply> ManifestAsync(string host, string id, CancellationToken ct);
    Task<BytesReply> FileAsync(string host, string id, string name, long offset, int length, CancellationToken ct);
    Task<MissionReply> ReceivedAsync(string host, string id, string manifestSha, CancellationToken ct);
}

/// <summary>One flight as the drone lists it.</summary>
public sealed record FlightRow(string Id, string State, double? StartedWall, double? EndedWall, double? DurationS,
                               bool? Ok, string Reason, long TotalSize, int Files, bool Ulog, string ManifestSha, bool Recovered);

public sealed record FlightsListing(IReadOnlyList<FlightRow> Flights, long? FreeBytes, long? TotalBytes, string? Closing,
                                    string? Warning, int ChunkMax);

public sealed record ManifestFile(string Path, long Size, string Sha256);

public sealed record FlightManifest(string Id, double? StartedWall, double? EndedWall, double? DurationS, bool? Ok, string Reason,
                                    bool Ulog, string UlogReason, long TotalSize, IReadOnlyList<ManifestFile> Files);

public enum FlightStatus
{
    /// <summary>The run is on or its folder is being closed on the drone: nothing to take yet.</summary>
    NotReady,
    OnDrone,
    Transferring,
    /// <summary>Verified and in the archive, and the drone knows it.</summary>
    InArchive,
    /// <summary>Verified and in the archive; the drone has not been told yet (it is told at the next contact).</summary>
    InArchiveNotTold,
    /// <summary>What came from the drone did not match its manifest: not put into the archive.</summary>
    VerifyError,
    /// <summary>The drone itself says the folder is damaged.</summary>
    Damaged,
}

public sealed record FlightView(string Id, FlightStatus Status, bool OnDrone, bool InArchive, double? StartedWall, double? DurationS,
                                bool? Ok, string Reason, long TotalSize, bool Ulog, long PartBytes, string Note);

public enum PullResult { Archived, AlreadyArchived, Interrupted, VerifyError, NotReady, Refused, Deleted }

public sealed record PullOutcome(PullResult Result, string Note, bool DroneTold);

/// <summary>Sends a folder to the recycle bin (the real one is in Services; tests use their own).</summary>
public interface IRecycler
{
    void Recycle(string folder);
}

public static class FlightRecords
{
    public const int MaxChunk = 1024 * 1024;
    public const int MaxFiles = 500;
    public const long MaxTotalBytes = 4L * 1024 * 1024 * 1024;
    public const int MaxManifestBytes = 4 * 1024 * 1024;

    private static readonly Regex IdRe = new("^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$", RegexOptions.CultureInvariant);
    private static readonly Regex NameRe = new("^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$", RegexOptions.CultureInvariant);
    private static readonly Regex DeviceRe = new("^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(\\..*)?$", RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);
    private static readonly Regex ShaRe = new("^[0-9a-f]{64}$", RegexOptions.CultureInvariant);

    /// <summary>A flight ID is one folder name: letters, digits, '_' and '-' only, never a path or a device name.</summary>
    public static bool ValidId(string? id) => id is not null && IdRe.IsMatch(id) && !DeviceRe.IsMatch(id);

    /// <summary>A file of a flight is one plain file name of the manifest.</summary>
    public static bool ValidName(string? name) =>
        name is not null && NameRe.IsMatch(name) && !DeviceRe.IsMatch(name) && !name.EndsWith('.') && !name.Contains("..", StringComparison.Ordinal)
        && !name.EndsWith(".part", StringComparison.OrdinalIgnoreCase) && !name.Equals("manifest.json", StringComparison.OrdinalIgnoreCase);

    public static bool ValidSha(string? sha) => sha is not null && ShaRe.IsMatch(sha);

    public static string Sha256Hex(ReadOnlySpan<byte> data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();

    public static string Sha256OfFile(string path)
    {
        using var f = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant();
    }

    public static FlightsListing? ParseListing(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("flights", out var arr) || arr.ValueKind != JsonValueKind.Array) return null;
            var rows = new List<FlightRow>();
            foreach (var e in arr.EnumerateArray())
            {
                if (e.ValueKind != JsonValueKind.Object) continue;
                var id = Str(e, "id");
                if (!ValidId(id)) continue;                       // a name that could be a path is not shown and never asked for
                bool? ok = null;
                var reason = "";
                if (e.TryGetProperty("end", out var end) && end.ValueKind == JsonValueKind.Object)
                {
                    if (end.TryGetProperty("ok", out var o) && o.ValueKind is JsonValueKind.True or JsonValueKind.False) ok = o.GetBoolean();
                    reason = Str(end, "reason");
                }
                var sha = Str(e, "manifest_sha256");
                rows.Add(new FlightRow(id, Str(e, "state"), Num(e, "started_wall"), Num(e, "ended_wall"), Num(e, "duration_s"), ok, reason,
                                       (long)(Num(e, "total_size") ?? 0), (int)(Num(e, "files") ?? 0), Flag(e, "ulog"),
                                       ValidSha(sha) ? sha : "", Flag(e, "recovered")));
            }
            var chunk = MaxChunk;
            if (root.TryGetProperty("limits", out var lim) && lim.ValueKind == JsonValueKind.Object && Num(lim, "chunk_max") is { } c)
                chunk = (int)Math.Clamp(c, 1024, MaxChunk);
            var free = Num(root, "free_bytes");
            var total = Num(root, "total_bytes");
            var closing = Str(root, "closing");
            var warning = Str(root, "warning");
            return new FlightsListing(rows, free is null ? null : (long)free, total is null ? null : (long)total,
                                      closing.Length > 0 ? closing : null, warning.Length > 0 ? warning : null, chunk);
        }
        catch (JsonException) { return null; }
    }

    /// <summary>The manifest of a flight, or null with the reason: every name must be a plain file name,
    /// every size sane, the sums must add up. Nothing of a manifest that fails here is written anywhere.</summary>
    public static FlightManifest? ParseManifest(ReadOnlySpan<byte> bytes, string expectId, out string why)
    {
        why = "";
        if (bytes.Length == 0 || bytes.Length > MaxManifestBytes) { why = "the manifest is empty or too big"; return null; }
        try
        {
            var reader = new Utf8JsonReader(bytes);
            using var doc = JsonDocument.ParseValue(ref reader);
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Object) { why = "the manifest is not an object"; return null; }
            if (Str(root, "id") != expectId) { why = "the manifest is of another flight"; return null; }
            if (!root.TryGetProperty("files", out var arr) || arr.ValueKind != JsonValueKind.Array) { why = "the manifest lists no files"; return null; }
            var files = new List<ManifestFile>();
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            long sum = 0;
            foreach (var e in arr.EnumerateArray())
            {
                if (e.ValueKind != JsonValueKind.Object) { why = "a file entry is not an object"; return null; }
                var path = Str(e, "path");
                var sha = Str(e, "sha256");
                var size = Num(e, "size");
                if (!ValidName(path)) { why = "a file name of the manifest is not a plain file name"; return null; }
                if (!seen.Add(path)) { why = "a file name is in the manifest twice"; return null; }
                if (!ValidSha(sha)) { why = "a sha256 of the manifest is not a sha256"; return null; }
                if (size is null || size < 0 || size > MaxTotalBytes || size != Math.Floor(size.Value)) { why = "a file size of the manifest is not a size"; return null; }
                sum += (long)size;
                if (files.Count >= MaxFiles || sum > MaxTotalBytes) { why = "the manifest lists too much"; return null; }
                files.Add(new ManifestFile(path, (long)size, sha));
            }
            if (Num(root, "total_size") is not { } total || (long)total != sum) { why = "the sizes of the manifest do not add up"; return null; }
            bool? ok = null;
            var reason = "";
            if (root.TryGetProperty("end", out var end) && end.ValueKind == JsonValueKind.Object)
            {
                if (end.TryGetProperty("ok", out var o) && o.ValueKind is JsonValueKind.True or JsonValueKind.False) ok = o.GetBoolean();
                reason = Str(end, "reason");
            }
            var ulog = false;
            var ulogReason = "";
            if (root.TryGetProperty("ulog", out var u) && u.ValueKind == JsonValueKind.Object)
            {
                ulog = Flag(u, "present");
                ulogReason = Str(u, "reason");
            }
            return new FlightManifest(expectId, Num(root, "started_wall"), Num(root, "ended_wall"), Num(root, "duration_s"), ok, reason,
                                      ulog, ulogReason, sum, files);
        }
        catch (JsonException) { why = "the manifest is not JSON"; return null; }
    }

    private static string Str(JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";

    private static double? Num(JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetDouble(out var d) && double.IsFinite(d) ? d : null;

    private static bool Flag(JsonElement e, string name) => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.True;
}

/// <summary>
/// The archive of flights on this PC: one folder per flight, the same files and the same
/// manifest.json as on the drone. A flight gets into it only when EVERY file matched the sha256
/// of the manifest and the manifest matched the sha256 the drone listed. What is being taken
/// lies apart (".part"); an interrupted transfer goes on from the byte it stopped at.
/// </summary>
public sealed class FlightArchive
{
    private readonly string _root;
    private readonly HashSet<string> _verifyErrors = new(StringComparer.Ordinal);

    public string Root => _root;

    public FlightArchive(string root)
    {
        _root = Path.GetFullPath(root);
    }

    private string PartRoot => Path.Combine(_root, ".part");
    private string StateRoot => Path.Combine(_root, ".state");

    /// <summary>The folder of a flight inside the archive; throws for anything that is not a plain ID.</summary>
    public string FolderOf(string id)
    {
        if (!FlightRecords.ValidId(id)) throw new ArgumentException("not a flight ID", nameof(id));
        return Inside(_root, id);
    }

    private static string Inside(string root, string name)
    {
        var full = Path.GetFullPath(Path.Combine(root, name));
        if (!full.StartsWith(root.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)
            || Path.GetFileName(full) != name)
            throw new ArgumentException("a name that leaves its folder");
        return full;
    }

    public bool Has(string id) => FlightRecords.ValidId(id) && File.Exists(Path.Combine(FolderOf(id), "manifest.json"));

    public bool DroneTold(string id) => FlightRecords.ValidId(id) && File.Exists(Inside(StateRoot, id + ".told"));

    /// <summary>The person removed this flight from the archive: it is not taken from the drone again.</summary>
    public bool IsDeleted(string id) => FlightRecords.ValidId(id) && File.Exists(Inside(StateRoot, id + ".deleted"));

    public long PartBytes(string id)
    {
        if (!FlightRecords.ValidId(id)) return 0;
        var dir = Inside(PartRoot, id);
        if (!Directory.Exists(dir)) return 0;
        long n = 0;
        foreach (var f in Directory.EnumerateFiles(dir))
            if (Path.GetFileName(f) != "manifest.json") n += new FileInfo(f).Length;
        return n;
    }

    public IReadOnlyList<string> Ids()
    {
        if (!Directory.Exists(_root)) return Array.Empty<string>();
        return Directory.EnumerateDirectories(_root).Select(Path.GetFileName).Where(n => n is not null && FlightRecords.ValidId(n) && Has(n!))
                        .Select(n => n!).OrderBy(n => n, StringComparer.Ordinal).ToList();
    }

    public FlightManifest? ManifestOf(string id)
    {
        if (!Has(id)) return null;
        try { return FlightRecords.ParseManifest(File.ReadAllBytes(Path.Combine(FolderOf(id), "manifest.json")), id, out _); }
        catch (IOException) { return null; }
    }

    /// <summary>Takes one flight from the drone into the archive (or goes on taking it).</summary>
    public async Task<PullOutcome> PullAsync(IFlightsApi api, string host, FlightRow row, int chunkMax, Action<long, long>? progress, CancellationToken ct)
    {
        if (!FlightRecords.ValidId(row.Id)) return new PullOutcome(PullResult.Refused, "not a flight ID", false);
        if (IsDeleted(row.Id) && !Has(row.Id))
        {
            // it WAS verified and in the archive; the person removed it. The drone is still told that it was taken
            // (with the sha256 of the manifest that was verified), so that it can clean its own copy when it needs to.
            var known = row.State == "received";
            if (!known && row.State == "closed")
            {
                var sha = File.ReadAllText(Inside(StateRoot, row.Id + ".deleted")).Trim();
                known = FlightRecords.ValidSha(sha) && (await api.ReceivedAsync(host, row.Id, sha, ct)).Code == 200;
            }
            return new PullOutcome(PullResult.Deleted, "", known);
        }
        if (Has(row.Id))
        {
            var told = DroneTold(row.Id) && row.State == "received";
            if (!told) told = await TellAsync(api, host, row.Id, ct);
            return new PullOutcome(PullResult.AlreadyArchived, "", told);
        }
        if (row.State is not ("closed" or "received")) return new PullOutcome(PullResult.NotReady, "the drone has not closed this flight yet", false);
        if (!FlightRecords.ValidSha(row.ManifestSha)) return new PullOutcome(PullResult.Refused, "the drone listed no sha256 of the manifest", false);

        var man = await api.ManifestAsync(host, row.Id, ct);
        if (man.Code != 200) return new PullOutcome(man.Code == 0 ? PullResult.Interrupted : PullResult.Refused, Short(man.Error, man.Code), false);
        if (FlightRecords.Sha256Hex(man.Data) != row.ManifestSha) return Bad(row.Id, "the manifest does not match the sha256 the drone listed");
        var manifest = FlightRecords.ParseManifest(man.Data, row.Id, out var why);
        if (manifest is null) return Bad(row.Id, why);

        var part = Inside(PartRoot, row.Id);
        var partManifest = Path.Combine(part, "manifest.json");
        if (Directory.Exists(part) && !(File.Exists(partManifest) && File.ReadAllBytes(partManifest).AsSpan().SequenceEqual(man.Data)))
            Directory.Delete(part, true);                   // pieces of another manifest: not ours to go on with
        Directory.CreateDirectory(part);
        File.WriteAllBytes(partManifest, man.Data);

        var chunk = Math.Clamp(chunkMax, 1024, FlightRecords.MaxChunk);
        long done = 0;
        foreach (var f in manifest.Files)
        {
            var path = Inside(part, f.Path);
            long have = File.Exists(path) ? new FileInfo(path).Length : 0;
            if (have > f.Size) { File.Delete(path); have = 0; }
            if (have == 0 && f.Size == 0) File.WriteAllBytes(path, Array.Empty<byte>());
            while (have < f.Size)
            {
                ct.ThrowIfCancellationRequested();
                var want = (int)Math.Min(chunk, f.Size - have);
                var piece = await api.FileAsync(host, row.Id, f.Path, have, want, ct);
                if (piece.Code != 200)
                    return new PullOutcome(piece.Code == 0 ? PullResult.Interrupted : PullResult.Refused, Short(piece.Error, piece.Code), false);
                if (piece.Total != f.Size || piece.Data.Length == 0 || piece.Data.Length > want)
                {
                    File.Delete(path);
                    return Bad(row.Id, "the drone sent a piece of " + f.Path + " that does not fit its manifest");
                }
                using (var s = new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.None))
                {
                    if (s.Position != have) { s.Close(); File.Delete(path); return Bad(row.Id, "a piece file changed under the transfer"); }
                    s.Write(piece.Data);
                    s.Flush(true);
                }
                have += piece.Data.Length;
                progress?.Invoke(done + have, manifest.TotalSize);
            }
            done += f.Size;
        }
        // every file against the manifest; a file that does not match is thrown away and taken again next time
        var wrong = new List<string>();
        foreach (var f in manifest.Files)
        {
            var path = Inside(part, f.Path);
            if (new FileInfo(path).Length != f.Size || FlightRecords.Sha256OfFile(path) != f.Sha256) { wrong.Add(f.Path); File.Delete(path); }
        }
        if (wrong.Count > 0) return Bad(row.Id, "sha256 differs: " + string.Join(", ", wrong));
        foreach (var extra in Directory.EnumerateFileSystemEntries(part))
        {
            var n = Path.GetFileName(extra);
            if (n != "manifest.json" && !manifest.Files.Any(f => f.Path == n)) return Bad(row.Id, "a file that is not in the manifest lies among the pieces");
        }
        Directory.CreateDirectory(_root);
        Directory.Move(part, FolderOf(row.Id));              // one step: the archive never holds half a flight
        lock (_verifyErrors) _verifyErrors.Remove(row.Id);
        var toldNow = await TellAsync(api, host, row.Id, ct);
        return new PullOutcome(PullResult.Archived, "", toldNow);
    }

    private PullOutcome Bad(string id, string why)
    {
        lock (_verifyErrors) _verifyErrors.Add(id);
        return new PullOutcome(PullResult.VerifyError, why, false);
    }

    /// <summary>Tells the drone that this flight is in the archive; only with the sha256 of the manifest that lies there.</summary>
    private async Task<bool> TellAsync(IFlightsApi api, string host, string id, CancellationToken ct)
    {
        try
        {
            var sha = FlightRecords.Sha256OfFile(Path.Combine(FolderOf(id), "manifest.json"));
            var reply = await api.ReceivedAsync(host, id, sha, ct);
            if (reply.Code != 200) return false;
            Directory.CreateDirectory(StateRoot);
            File.WriteAllText(Inside(StateRoot, id + ".told"), sha);
            return true;
        }
        catch (IOException) { return false; }
    }

    private static string Short(string error, int code) => code == 0 ? "the drone did not answer" : (error.Length > 200 ? error[..200] : error);

    /// <summary>What the «Flights» page shows: the drone's list and the archive together, newest first.</summary>
    public IReadOnlyList<FlightView> Merge(FlightsListing? drone)
    {
        var views = new Dictionary<string, FlightView>(StringComparer.Ordinal);
        foreach (var id in Ids())
        {
            var m = ManifestOf(id);
            views[id] = new FlightView(id, DroneTold(id) ? FlightStatus.InArchive : FlightStatus.InArchiveNotTold, false, true,
                                       m?.StartedWall, m?.DurationS, m?.Ok, m?.Reason ?? "", m?.TotalSize ?? 0, m?.Ulog ?? false, 0, "");
        }
        foreach (var r in drone?.Flights ?? Array.Empty<FlightRow>())
        {
            if (IsDeleted(r.Id) && !views.ContainsKey(r.Id)) continue;      // removed by the person: not shown, not taken again
            if (views.TryGetValue(r.Id, out var a))
            {
                views[r.Id] = a with { OnDrone = true, Status = r.State == "received" && DroneTold(r.Id) ? FlightStatus.InArchive : FlightStatus.InArchiveNotTold };
                continue;
            }
            var part = PartBytes(r.Id);
            bool bad;
            lock (_verifyErrors) bad = _verifyErrors.Contains(r.Id);
            var status = r.State switch
            {
                "damaged" => FlightStatus.Damaged,
                "closed" or "received" => bad ? FlightStatus.VerifyError : part > 0 ? FlightStatus.Transferring : FlightStatus.OnDrone,
                _ => FlightStatus.NotReady,
            };
            views[r.Id] = new FlightView(r.Id, status, true, false, r.StartedWall, r.DurationS, r.Ok, r.Reason, r.TotalSize, r.Ulog, part, "");
        }
        return views.Values.OrderByDescending(v => v.StartedWall ?? 0).ThenByDescending(v => v.Id, StringComparer.Ordinal).ToList();
    }

    /// <summary>A zip of one archived flight: the files of its manifest and the manifest, nothing else.</summary>
    public void ExportZip(string id, string zipPath)
    {
        var m = ManifestOf(id) ?? throw new InvalidOperationException("this flight is not in the archive");
        var folder = FolderOf(id);
        var tmp = zipPath + ".tmp";
        if (File.Exists(tmp)) File.Delete(tmp);
        using (var zip = ZipFile.Open(tmp, ZipArchiveMode.Create))
        {
            zip.CreateEntryFromFile(Path.Combine(folder, "manifest.json"), id + "/manifest.json", CompressionLevel.Optimal);
            foreach (var f in m.Files)
                zip.CreateEntryFromFile(Inside(folder, f.Path), id + "/" + f.Path, CompressionLevel.Optimal);
        }
        File.Move(tmp, zipPath, true);
    }

    /// <summary>Removes one flight from the archive on this PC: its folder goes to the recycle bin. The drone is not asked.</summary>
    public void Delete(string id, IRecycler recycler)
    {
        if (!Has(id)) throw new InvalidOperationException("this flight is not in the archive");
        var sha = FlightRecords.Sha256OfFile(Path.Combine(FolderOf(id), "manifest.json"));
        recycler.Recycle(FolderOf(id));
        if (Directory.Exists(FolderOf(id))) return;             // the bin did not take it: nothing is forgotten
        Directory.CreateDirectory(StateRoot);
        File.WriteAllText(Inside(StateRoot, id + ".deleted"), sha);
        var told = Inside(StateRoot, id + ".told");
        if (File.Exists(told)) File.Delete(told);
    }

    /// <summary>How the flight is named for a person: date and time of its start, or the ID.</summary>
    public static string When(double? startedWall, string id)
    {
        if (startedWall is { } w && w > 0)
            return DateTimeOffset.FromUnixTimeMilliseconds((long)(w * 1000)).ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss", System.Globalization.CultureInfo.InvariantCulture);
        return id;
    }

    public static string Size(long bytes) =>
        bytes >= 1024L * 1024 * 1024 ? (bytes / 1073741824.0).ToString("0.0", System.Globalization.CultureInfo.InvariantCulture) + " GB"
        : bytes >= 1024 * 1024 ? (bytes / 1048576.0).ToString("0.0", System.Globalization.CultureInfo.InvariantCulture) + " MB"
        : bytes >= 1024 ? (bytes / 1024.0).ToString("0", System.Globalization.CultureInfo.InvariantCulture) + " KB" : bytes + " B";

    public static string StatusText(FlightStatus s) => s switch
    {
        FlightStatus.NotReady => "being recorded",
        FlightStatus.OnDrone => "on the drone",
        FlightStatus.Transferring => "transferring",
        FlightStatus.InArchive => "in the archive",
        FlightStatus.InArchiveNotTold => "in the archive (drone not told yet)",
        FlightStatus.VerifyError => "verify error",
        FlightStatus.Damaged => "damaged on the drone",
        _ => "",
    };
}
