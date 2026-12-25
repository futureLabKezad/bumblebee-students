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

import Foundation

/// HTTP client of the flight records on the drone (bb_mission 0.3.0, :8766). Exactly the four
/// paths below (gcs/tools/check_watch_only.py lists them). They read what the drone recorded
/// and tell it that a flight is in this Mac's archive; the drone gives nothing while a mission
/// is on or the vehicle is armed. A missing answer is code 0, never an error thrown.
/// As FlightsApi.cs of the Windows app: a redirection is never followed (a 3xx is the answer, and
/// an answer that is not 200 is a refusal), a reply is cut at `maxReplyBytes` while it comes, and
/// one request has `timeout` seconds in all, not between two bytes.
final class FlightsAPI: FlightsCommands, @unchecked Sendable {
    private let port: Int
    /// Past the system proxy, like MissionAPI. Two connections at most: taking the records never
    /// crowds out the «Flight» section.
    private let session: URLSession
    private let loader: ReplyLoader
    private let timeout: TimeInterval

    static let defaultTimeout: TimeInterval = 15
    static let defaultMaxReplyBytes = FlightRecords.maxManifestBytes + 64 * 1024
    /// As Uri.EscapeDataString of the Windows app: everything but letters, digits and -._~ is escaped,
    /// so an ID or a name is always data of the request, never a part of its path.
    private static let unreserved = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")

    /// 8766: the mission server (MissionAPI.port).
    /// `timeout` and `maxReplyBytes` are parameters for the tests only.
    init(port: Int = 8766, timeout: TimeInterval = FlightsAPI.defaultTimeout, maxReplyBytes: Int = FlightsAPI.defaultMaxReplyBytes) {
        self.port = port
        self.timeout = timeout
        let config = URLSessionConfiguration.drone
        config.httpMaximumConnectionsPerHost = 2
        config.timeoutIntervalForResource = timeout          // the whole request, however slowly the bytes come
        // every answer is the drone's own, now: nothing is kept and nothing is answered from a store
        // (a stored 301 would be "followed" without a request; a stored list would hide a new flight)
        config.urlCache = nil
        config.requestCachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        loader = ReplyLoader(maxBytes: maxReplyBytes)
        session = URLSession(configuration: config, delegate: loader, delegateQueue: nil)
    }

    private static func escape(_ s: String) -> String {
        s.addingPercentEncoding(withAllowedCharacters: unreserved) ?? ""
    }

    func list(host: String) async -> MissionReply {
        let r = await send(host, "GET", "/api/flights")
        return MissionReply(code: r.code, json: r.code == 0 ? r.error : String(decoding: r.data, as: UTF8.self))
    }

    func manifest(host: String, id: String) async -> BytesReply {
        await send(host, "GET", "/api/flights/manifest", query: "?id=" + Self.escape(id))
    }

    func file(host: String, id: String, name: String, offset: Int64, length: Int) async -> BytesReply {
        await send(host, "GET", "/api/flights/file",
                   query: "?id=" + Self.escape(id) + "&name=" + Self.escape(name) + "&offset=" + String(offset) + "&length=" + String(length))
    }

    func received(host: String, id: String, manifestSha: String) async -> MissionReply {
        let r = await send(host, "POST", "/api/flights/received", json: ["id": id, "manifest_sha256": manifestSha])
        return MissionReply(code: r.code, json: r.code == 0 ? r.error : String(decoding: r.data, as: UTF8.self))
    }

    /// `again`: one more try when the connection was dropped under the request (the small server on
    /// the drone closes idle connections). All four requests may be repeated without harm.
    private func send(_ host: String, _ method: String, _ path: String, query: String = "",
                      json: [String: String]? = nil, again: Bool = true) async -> BytesReply {
        if host.isEmpty { return BytesReply(code: 0, data: Data(), total: 0, error: "the app is not connected to a drone") }
        guard let url = URL(string: "http://" + host + ":" + String(port) + path + query) else {
            return BytesReply(code: 0, data: Data(), total: 0, error: "the drone does not answer: wrong drone address")
        }
        var request = URLRequest(url: url, timeoutInterval: timeout)
        request.httpMethod = method
        if let json = json {
            guard let body = try? JSONSerialization.data(withJSONObject: json, options: [.sortedKeys, .withoutEscapingSlashes]) else {
                return BytesReply(code: 0, data: Data(), total: 0, error: "the request cannot be written as JSON")
            }
            request.httpBody = body
            request.setValue("application/json; charset=utf-8", forHTTPHeaderField: "Content-Type")
        }
        let loaded = await loader.load(request, in: session)
        if loaded.tooLarge {
            return BytesReply(code: 0, data: Data(), total: 0, error: "the drone does not answer: its answer is too large")
        }
        if let error = loaded.error {
            if (error as? URLError)?.code == .networkConnectionLost && again {
                return await send(host, method, path, query: query, json: json, again: false)
            }
            return BytesReply(code: 0, data: Data(), total: 0, error: "the drone does not answer: " + error.localizedDescription)
        }
        let code = loaded.response?.statusCode ?? 0
        let total = Int64(loaded.response?.value(forHTTPHeaderField: "X-BB-File-Size") ?? "") ?? 0
        return BytesReply(code: code, data: loaded.data, total: total, error: code == 200 ? "" : Self.errorOf(loaded.data))
    }

    private static func errorOf(_ data: Data) -> String {
        ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["error"] as? String ?? ""
    }
}

/// Loads the replies of one URLSession piece by piece: a redirection is not followed, and a reply
/// that grows past `maxBytes` is cut there (the rest is never read into memory).
final class ReplyLoader: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    struct Loaded {
        var data = Data()
        var response: HTTPURLResponse?
        var error: Error?
        var tooLarge = false
    }

    private struct Running {
        var loaded = Loaded()
        var done: CheckedContinuation<Loaded, Never>
    }

    private let maxBytes: Int
    private let lock = NSLock()
    private var running: [Int: Running] = [:]

    init(maxBytes: Int) {
        self.maxBytes = maxBytes
    }

    func load(_ request: URLRequest, in session: URLSession) async -> Loaded {
        let task = session.dataTask(with: request)
        return await withTaskCancellationHandler {
            await withCheckedContinuation { (done: CheckedContinuation<Loaded, Never>) in
                lock.lock()
                running[task.taskIdentifier] = Running(done: done)
                lock.unlock()
                task.resume()
            }
        } onCancel: {
            task.cancel()
        }
    }

    /// As AllowAutoRedirect = false of the Windows app: the 3xx itself is the answer; nothing is sent
    /// to the address it names.
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        lock.lock()
        var over = false
        if var r = running[dataTask.taskIdentifier], !r.loaded.tooLarge {
            if r.loaded.data.count + data.count > maxBytes {
                r.loaded.tooLarge = true
                r.loaded.data = Data()
                over = true
            } else {
                r.loaded.data.append(data)
            }
            running[dataTask.taskIdentifier] = r
        }
        lock.unlock()
        if over { dataTask.cancel() }                        // the rest of the answer is not read
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        lock.lock()
        let r = running.removeValue(forKey: task.taskIdentifier)
        lock.unlock()
        guard var r = r else { return }
        r.loaded.response = task.response as? HTTPURLResponse
        r.loaded.error = error
        r.done.resume(returning: r.loaded)
    }
}

/// The Trash of macOS: a flight removed from the archive can be put back from there.
struct TrashBin: FlightRecycler {
    func recycle(folder: String) throws {
        try FileManager.default.trashItem(at: URL(fileURLWithPath: folder), resultingItemURL: nil)
    }
}
