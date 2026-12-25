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

using System.Text;
using System.Text.Json;
using BumblebeeGcs.Logic;

namespace BumblebeeGcs.Services;

/// <summary>
/// HTTP client of the flight records on the drone (bb_mission 0.3.0, :8766). Exactly the four
/// paths below (gcs/tools/check_watch_only.py lists them). They read what the drone recorded
/// and tell it that a flight is in this PC's archive; the drone gives nothing while a mission
/// is on or the vehicle is armed. A missing answer is code 0.
/// </summary>
public sealed class FlightsApi : IFlightsApi
{
    private readonly int _port;

    /// <summary>Two connections at most: taking the records never crowds out the «Flight» section.</summary>
    private static readonly HttpClient Http = new(
        new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false, MaxConnectionsPerServer = 2 })
    {
        Timeout = Timeout.InfiniteTimeSpan,
        MaxResponseContentBufferSize = FlightRecords.MaxManifestBytes + 64 * 1024,
    };

    private const int TimeoutMs = 15_000;

    public FlightsApi(int port = MissionApi.Port)
    {
        _port = port;
    }

    public async Task<MissionReply> ListAsync(string host, CancellationToken ct)
    {
        var r = await SendAsync(host, HttpMethod.Get, "/api/flights", "", null, ct);
        return new MissionReply(r.Code, r.Code == 0 ? r.Error : Encoding.UTF8.GetString(r.Data));
    }

    public Task<BytesReply> ManifestAsync(string host, string id, CancellationToken ct) =>
        SendAsync(host, HttpMethod.Get, "/api/flights/manifest", "?id=" + Uri.EscapeDataString(id), null, ct);

    public Task<BytesReply> FileAsync(string host, string id, string name, long offset, int length, CancellationToken ct) =>
        SendAsync(host, HttpMethod.Get, "/api/flights/file",
                  "?id=" + Uri.EscapeDataString(id) + "&name=" + Uri.EscapeDataString(name) + "&offset=" + offset + "&length=" + length, null, ct);

    public async Task<MissionReply> ReceivedAsync(string host, string id, string manifestSha, CancellationToken ct)
    {
        var r = await SendAsync(host, HttpMethod.Post, "/api/flights/received", "", new { id, manifest_sha256 = manifestSha }, ct);
        return new MissionReply(r.Code, r.Code == 0 ? r.Error : Encoding.UTF8.GetString(r.Data));
    }

    private async Task<BytesReply> SendAsync(string host, HttpMethod method, string path, string query, object? json, CancellationToken ct)
    {
        if (string.IsNullOrEmpty(host)) return new BytesReply(0, Array.Empty<byte>(), 0, "the app is not connected to a drone");
        try
        {
            using var req = new HttpRequestMessage(method, "http://" + host + ":" + _port + path + query);
            req.Headers.ConnectionClose = true;             // as MissionApi: the small server closes idle connections
            if (json is not null)
                req.Content = new StringContent(JsonSerializer.Serialize(json), Encoding.UTF8, "application/json");
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(ct);
            deadline.CancelAfter(TimeoutMs);
            using var resp = await Http.SendAsync(req, deadline.Token);
            var data = await resp.Content.ReadAsByteArrayAsync(deadline.Token);
            long total = 0;
            if (resp.Headers.TryGetValues("X-BB-File-Size", out var values))
                _ = long.TryParse(values.FirstOrDefault(), out total);
            var code = (int)resp.StatusCode;
            return new BytesReply(code, data, total, code == 200 ? "" : ErrorOf(data));
        }
        catch (Exception ex) when (ex is HttpRequestException or OperationCanceledException or IOException or UriFormatException)
        {
            if (ct.IsCancellationRequested) throw new OperationCanceledException(ct);
            return new BytesReply(0, Array.Empty<byte>(), 0, "the drone does not answer: " + ex.Message);
        }
    }

    private static string ErrorOf(byte[] data)
    {
        try
        {
            using var doc = JsonDocument.Parse(data);
            if (doc.RootElement.ValueKind == JsonValueKind.Object && doc.RootElement.TryGetProperty("error", out var e) && e.ValueKind == JsonValueKind.String)
                return e.GetString() ?? "";
        }
        catch (JsonException) { }
        return "";
    }
}
