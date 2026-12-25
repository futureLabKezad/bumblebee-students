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

import CryptoKit
import Foundation

// Flight records (GCS 1.5.0, bb_mission 0.3.0). The same rules as FlightRecords.cs and
// FlightsSync.cs of the Windows app: the drone records, the app takes the folder after the
// flight, checks every sha256, keeps its own archive and tells the drone. No UI here.

/// A reply that carries bytes: a manifest or a piece of a file. Code 0 = no answer.
struct BytesReply {
    var code: Int
    var data: Data
    var total: Int64
    var error: String
}

/// The four flight-record requests of the drone's mission server (bb_mission 0.3.0, port 8766).
/// They only READ what the drone has recorded and tell it "this flight is in my archive":
/// nothing here arms, flies, changes a mode or a PX4 parameter.
protocol FlightsCommands: AnyObject {
    func list(host: String) async -> MissionReply
    func manifest(host: String, id: String) async -> BytesReply
    func file(host: String, id: String, name: String, offset: Int64, length: Int) async -> BytesReply
    func received(host: String, id: String, manifestSha: String) async -> MissionReply
}

/// One flight as the drone lists it.
struct FlightRow: Equatable {
    var id: String
    var state: String
    var startedWall: Double?
    var endedWall: Double?
    var durationS: Double?
    var ok: Bool?
    var reason: String
    var totalSize: Int64
    var files: Int
    var ulog: Bool
    var manifestSha: String
    var recovered: Bool
}

struct FlightsListing: Equatable {
    var flights: [FlightRow]
    var freeBytes: Int64?
    var totalBytes: Int64?
    var closing: String?
    var warning: String?
    var chunkMax: Int
}

struct ManifestFile: Equatable {
    var path: String
    var size: Int64
    var sha256: String
}

struct FlightManifest: Equatable {
    var id: String
    var startedWall: Double?
    var endedWall: Double?
    var durationS: Double?
    var ok: Bool?
    var reason: String
    var ulog: Bool
    var ulogReason: String
    var totalSize: Int64
    var files: [ManifestFile]
}

enum FlightStatus: Equatable {
    /// The run is on or its folder is being closed on the drone: nothing to take yet.
    case notReady
    case onDrone
    case transferring
    /// Verified and in the archive, and the drone knows it.
    case inArchive
    /// Verified and in the archive; the drone has not been told yet (it is told at the next contact).
    case inArchiveNotTold
    /// What came from the drone did not match its manifest: not put into the archive.
    case verifyError
    /// The drone itself says the folder is damaged.
    case damaged
}

struct FlightRecordView: Equatable, Identifiable {
    var id: String
    var status: FlightStatus
    var onDrone: Bool
    var inArchive: Bool
    var startedWall: Double?
    var durationS: Double?
    var ok: Bool?
    var reason: String
    var totalSize: Int64
    var ulog: Bool
    var partBytes: Int64
    var note: String
}

enum PullResult: Equatable { case archived, alreadyArchived, interrupted, verifyError, notReady, refused, deleted }

struct PullOutcome: Equatable {
    var result: PullResult
    var note: String
    var droneTold: Bool
}

/// Sends a folder to the Trash (the real one is in FlightsAPI.swift; tests use their own).
protocol FlightRecycler {
    func recycle(folder: String) throws
}

enum FlightArchiveError: Error, LocalizedError, Equatable {
    case notAFlightID
    case leavesItsFolder
    case notInArchive
    case zipFailed(String)

    var errorDescription: String? {
        switch self {
        case .notAFlightID: return "not a flight ID"
        case .leavesItsFolder: return "a name that leaves its folder"
        case .notInArchive: return "this flight is not in the archive"
        case .zipFailed(let why): return "the zip could not be made: " + why
        }
    }
}

/// A flight is on: a mission of this app runs, or the vehicle is armed. The app then takes no
/// record (the drone refuses too; this is the app's own rule on top of that).
enum FlightGate {
    /// The mission server's own word "a program runs" is used this long after it was read.
    static let runningFreshSeconds = 8.0

    /// `missionActive`: what the «Flight» page of this app last saw. It is set back only when that page asks
    /// the drone again, so it can stay on after the flight (the page sleeps or was reloaded).
    /// `serverRunning`: `running` of the mission server's status as this section read it itself, nil when
    /// unknown. A fresh "false" of the drone ends a stuck `missionActive`; an armed vehicle is a flight
    /// whatever anybody says. With everything unknown the app does not hold itself back: the drone decides
    /// (it gives no record while a mission is on or the vehicle is armed).
    static func flying(armed: Bool?, missionActive: Bool, serverRunning: Bool? = nil) -> Bool {
        armed == true || serverRunning == true || (missionActive && serverRunning != false)
    }

    /// `running` as read at `at`, or nil when it is too old (or from the future) to be used.
    static func freshRunning(_ running: Bool?, at: Double?, now: Double) -> Bool? {
        guard let running = running, let at = at, now - at >= 0, now - at <= runningFreshSeconds else { return nil }
        return running
    }

    /// `running` of a status reply of the mission server: the JSON true or false, else nil.
    static func parseRunning(_ statusJson: String?) -> Bool? {
        guard let text = statusJson, !text.isEmpty,
              let root = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [String: Any],
              JSONKind.isBool(root["running"]) else { return nil }
        return root["running"] as? Bool
    }
}

enum FlightRecords {
    static let maxChunk = 1024 * 1024
    static let maxFiles = 500
    static let maxTotalBytes: Int64 = 4 * 1024 * 1024 * 1024
    static let maxManifestBytes = 4 * 1024 * 1024

    private static func alnum(_ c: UInt8) -> Bool {
        (c >= 48 && c <= 57) || (c >= 65 && c <= 90) || (c >= 97 && c <= 122)
    }

    /// One plain name: an ASCII letter or digit first, then letters, digits and `extra`; 1...80 bytes.
    private static func plain(_ s: String, extra: [UInt8]) -> Bool {
        let b = Array(s.utf8)
        guard b.count >= 1, b.count <= 80, alnum(b[0]) else { return false }
        return b.dropFirst().allSatisfy { alnum($0) || extra.contains($0) }
    }

    /// A device name of Windows (CON, NUL, COM1.log...): refused here too, so that an archive made
    /// on a Mac can be copied to a PC, and both apps refuse the same manifests.
    private static func device(_ s: String) -> Bool {
        let base = s.uppercased().split(separator: ".", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? ""
        if ["CON", "PRN", "AUX", "NUL"].contains(base) { return true }
        guard base.utf8.count == 4, base.hasPrefix("COM") || base.hasPrefix("LPT"), let last = base.utf8.last else { return false }
        return last >= 48 && last <= 57
    }

    /// A flight ID is one folder name: letters, digits, '_' and '-' only, never a path or a device name.
    static func validId(_ id: String?) -> Bool {
        guard let id = id else { return false }
        return plain(id, extra: [95, 45]) && !device(id)
    }

    /// A file of a flight is one plain file name of the manifest.
    static func validName(_ name: String?) -> Bool {
        guard let name = name else { return false }
        let lower = name.lowercased()
        return plain(name, extra: [95, 46, 45]) && !device(name) && !name.hasSuffix(".") && !name.contains("..")
            && !lower.hasSuffix(".part") && lower != "manifest.json"
    }

    static func validSha(_ sha: String?) -> Bool {
        guard let sha = sha else { return false }
        let b = Array(sha.utf8)
        return b.count == 64 && b.allSatisfy { ($0 >= 48 && $0 <= 57) || ($0 >= 97 && $0 <= 102) }
    }

    static func sha256Hex(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    static func sha256OfFile(_ path: String) throws -> String {
        let h = try FileHandle(forReadingFrom: URL(fileURLWithPath: path))
        defer { try? h.close() }
        var sha = SHA256()
        while let piece = try h.read(upToCount: 1024 * 1024), !piece.isEmpty { sha.update(data: piece) }
        return sha.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// A JSON number as a whole count; huge values are cut to the ends of Int64, never a crash.
    static func whole(_ d: Double) -> Int64 {
        if d >= 9.2e18 { return Int64.max }
        if d <= -9.2e18 { return Int64.min }
        return Int64(d.rounded(.towardZero))
    }

    private static func end(_ e: [String: Any]) -> (ok: Bool?, reason: String) {
        guard let end = e["end"] as? [String: Any] else { return (nil, "") }
        let ok: Bool? = JSONKind.isBool(end["ok"]) ? (end["ok"] as? Bool) : nil
        return (ok, JSONKind.string(end["reason"]))
    }

    static func parseListing(_ json: String) -> FlightsListing? {
        guard let root = (try? JSONSerialization.jsonObject(with: Data(json.utf8))) as? [String: Any],
              let arr = root["flights"] as? [Any] else { return nil }
        var rows: [FlightRow] = []
        for item in arr {
            guard let e = item as? [String: Any] else { continue }
            let id = JSONKind.string(e["id"])
            if !validId(id) { continue }                 // a name that could be a path is not shown and never asked for
            let (ok, reason) = end(e)
            let sha = JSONKind.string(e["manifest_sha256"])
            rows.append(FlightRow(
                id: id, state: JSONKind.string(e["state"]), startedWall: JSONKind.number(e["started_wall"]),
                endedWall: JSONKind.number(e["ended_wall"]), durationS: JSONKind.number(e["duration_s"]), ok: ok, reason: reason,
                totalSize: whole(JSONKind.number(e["total_size"]) ?? 0),
                files: Int(max(-2_000_000_000, min(2_000_000_000, whole(JSONKind.number(e["files"]) ?? 0)))),
                ulog: JSONKind.isTrue(e["ulog"]), manifestSha: validSha(sha) ? sha : "", recovered: JSONKind.isTrue(e["recovered"])))
        }
        var chunk = maxChunk
        if let lim = root["limits"] as? [String: Any], let c = JSONKind.number(lim["chunk_max"]) {
            chunk = Int(max(1024, min(Double(maxChunk), c)))
        }
        let closing = JSONKind.string(root["closing"])
        let warning = JSONKind.string(root["warning"])
        return FlightsListing(flights: rows, freeBytes: JSONKind.number(root["free_bytes"]).map(whole),
                              totalBytes: JSONKind.number(root["total_bytes"]).map(whole),
                              closing: closing.isEmpty ? nil : closing, warning: warning.isEmpty ? nil : warning, chunkMax: chunk)
    }

    /// The manifest of a flight, or nil with the reason: every name must be a plain file name,
    /// every size sane, the sums must add up. Nothing of a manifest that fails here is written anywhere.
    static func parseManifest(_ bytes: Data, expectId: String) -> (manifest: FlightManifest?, why: String) {
        if bytes.isEmpty || bytes.count > maxManifestBytes { return (nil, "the manifest is empty or too big") }
        guard let parsed = try? JSONSerialization.jsonObject(with: bytes) else { return (nil, "the manifest is not JSON") }
        guard let root = parsed as? [String: Any] else { return (nil, "the manifest is not an object") }
        if JSONKind.string(root["id"]) != expectId { return (nil, "the manifest is of another flight") }
        guard let arr = root["files"] as? [Any] else { return (nil, "the manifest lists no files") }
        var files: [ManifestFile] = []
        var seen = Set<String>()
        var sum: Int64 = 0
        for item in arr {
            guard let e = item as? [String: Any] else { return (nil, "a file entry is not an object") }
            let path = JSONKind.string(e["path"])
            let sha = JSONKind.string(e["sha256"])
            if !validName(path) { return (nil, "a file name of the manifest is not a plain file name") }
            // the same name in another case is the same file on a Mac disk (and on a PC)
            if !seen.insert(path.lowercased()).inserted { return (nil, "a file name is in the manifest twice") }
            if !validSha(sha) { return (nil, "a sha256 of the manifest is not a sha256") }
            guard let size = JSONKind.number(e["size"]), size >= 0, size <= Double(maxTotalBytes), size == size.rounded(.down) else {
                return (nil, "a file size of the manifest is not a size")
            }
            sum += Int64(size)
            if files.count >= maxFiles || sum > maxTotalBytes { return (nil, "the manifest lists too much") }
            files.append(ManifestFile(path: path, size: Int64(size), sha256: sha))
        }
        guard let total = JSONKind.number(root["total_size"]), whole(total) == sum else {
            return (nil, "the sizes of the manifest do not add up")
        }
        let (ok, reason) = end(root)
        var ulog = false
        var ulogReason = ""
        if let u = root["ulog"] as? [String: Any] {
            ulog = JSONKind.isTrue(u["present"])
            ulogReason = JSONKind.string(u["reason"])
        }
        return (FlightManifest(id: expectId, startedWall: JSONKind.number(root["started_wall"]), endedWall: JSONKind.number(root["ended_wall"]),
                               durationS: JSONKind.number(root["duration_s"]), ok: ok, reason: reason, ulog: ulog, ulogReason: ulogReason,
                               totalSize: sum, files: files), "")
    }
}

/// The archive of flights on this Mac: one folder per flight, the same files and the same
/// manifest.json as on the drone. A flight gets into it only when EVERY file matched the sha256
/// of the manifest and the manifest matched the sha256 the drone listed. What is being taken
/// lies apart (".part"); an interrupted transfer goes on from the byte it stopped at.
final class FlightArchive: @unchecked Sendable {
    let root: String
    private let fm = FileManager.default
    private let lock = NSLock()
    private var verifyErrors = Set<String>()

    init(root: String) {
        self.root = URL(fileURLWithPath: root).standardizedFileURL.path
    }

    private var partRoot: String { root + "/.part" }
    private var stateRoot: String { root + "/.state" }

    /// The folder of a flight inside the archive; throws for anything that is not a plain ID.
    func folderOf(_ id: String) throws -> String {
        guard FlightRecords.validId(id) else { throw FlightArchiveError.notAFlightID }
        return try Self.inside(root, id)
    }

    /// `name` as one entry of `root`, or an error: nothing is ever written outside the archive.
    static func inside(_ root: String, _ name: String) throws -> String {
        guard !name.isEmpty, !name.contains("/"), name != ".", name != ".." else { throw FlightArchiveError.leavesItsFolder }
        let full = URL(fileURLWithPath: root).appendingPathComponent(name).standardizedFileURL.path
        guard full.hasPrefix(root + "/"), (full as NSString).lastPathComponent == name, full == root + "/" + name else {
            throw FlightArchiveError.leavesItsFolder
        }
        return full
    }

    private func exists(_ path: String) -> Bool { fm.fileExists(atPath: path) }

    private func isFolder(_ path: String) -> Bool {
        var dir: ObjCBool = false
        return fm.fileExists(atPath: path, isDirectory: &dir) && dir.boolValue
    }

    private func length(_ path: String) -> Int64? {
        ((try? fm.attributesOfItem(atPath: path))?[.size] as? NSNumber)?.int64Value
    }

    private func state(_ id: String, _ suffix: String) -> String? {
        guard FlightRecords.validId(id) else { return nil }
        return try? Self.inside(stateRoot, id + suffix)
    }

    func has(_ id: String) -> Bool {
        guard let folder = try? folderOf(id) else { return false }
        return exists(folder + "/manifest.json")
    }

    func droneTold(_ id: String) -> Bool { state(id, ".told").map(exists) ?? false }

    /// The person removed this flight from the archive: it is not taken from the drone again.
    func isDeleted(_ id: String) -> Bool { state(id, ".deleted").map(exists) ?? false }

    func partBytes(_ id: String) -> Int64 {
        guard FlightRecords.validId(id), let dir = try? Self.inside(partRoot, id), isFolder(dir),
              let names = try? fm.contentsOfDirectory(atPath: dir) else { return 0 }
        var n: Int64 = 0
        for name in names where name != "manifest.json" { n += length(dir + "/" + name) ?? 0 }
        return n
    }

    func ids() -> [String] {
        guard let names = try? fm.contentsOfDirectory(atPath: root) else { return [] }
        return names.filter { FlightRecords.validId($0) && isFolder(root + "/" + $0) && has($0) }.sorted()
    }

    func manifestOf(_ id: String) -> FlightManifest? {
        guard has(id), let folder = try? folderOf(id), let bytes = fm.contents(atPath: folder + "/manifest.json") else { return nil }
        return FlightRecords.parseManifest(bytes, expectId: id).manifest
    }

    /// Takes one flight from the drone into the archive (or goes on taking it).
    func pull(api: FlightsCommands, host: String, row: FlightRow, chunkMax: Int,
              progress: ((Int64, Int64) -> Void)?) async throws -> PullOutcome {
        guard FlightRecords.validId(row.id) else { return PullOutcome(result: .refused, note: "not a flight ID", droneTold: false) }
        if isDeleted(row.id) && !has(row.id) {
            // it WAS verified and in the archive; the person removed it. The drone is still told that it was taken
            // (with the sha256 of the manifest that was verified), so that it can clean its own copy when it needs to.
            var known = row.state == "received"
            if !known && row.state == "closed" {
                let text = try String(contentsOfFile: Self.inside(stateRoot, row.id + ".deleted"), encoding: .utf8)
                let sha = text.trimmingCharacters(in: .whitespacesAndNewlines)
                if FlightRecords.validSha(sha) {
                    known = await api.received(host: host, id: row.id, manifestSha: sha).code == 200
                }
            }
            return PullOutcome(result: .deleted, note: "", droneTold: known)
        }
        if has(row.id) {
            var told = droneTold(row.id) && row.state == "received"
            if !told { told = await tell(api, host, row.id) }
            return PullOutcome(result: .alreadyArchived, note: "", droneTold: told)
        }
        guard row.state == "closed" || row.state == "received" else {
            return PullOutcome(result: .notReady, note: "the drone has not closed this flight yet", droneTold: false)
        }
        guard FlightRecords.validSha(row.manifestSha) else {
            return PullOutcome(result: .refused, note: "the drone listed no sha256 of the manifest", droneTold: false)
        }

        let man = await api.manifest(host: host, id: row.id)
        if man.code != 200 {
            return PullOutcome(result: man.code == 0 ? .interrupted : .refused, note: Self.short(man.error, man.code), droneTold: false)
        }
        if FlightRecords.sha256Hex(man.data) != row.manifestSha {
            return bad(row.id, "the manifest does not match the sha256 the drone listed")
        }
        let parsed = FlightRecords.parseManifest(man.data, expectId: row.id)
        guard let manifest = parsed.manifest else { return bad(row.id, parsed.why) }

        let part = try Self.inside(partRoot, row.id)
        let partManifest = part + "/manifest.json"
        if exists(part) && fm.contents(atPath: partManifest) != man.data {
            try fm.removeItem(atPath: part)                  // pieces of another manifest: not ours to go on with
        }
        try fm.createDirectory(atPath: part, withIntermediateDirectories: true)
        try man.data.write(to: URL(fileURLWithPath: partManifest))

        let chunk = max(1024, min(FlightRecords.maxChunk, chunkMax))
        var done: Int64 = 0
        for f in manifest.files {
            let path = try Self.inside(part, f.path)
            var have = length(path) ?? 0
            if have > f.size { try fm.removeItem(atPath: path); have = 0 }
            if have == 0 && f.size == 0 { try Data().write(to: URL(fileURLWithPath: path)) }
            while have < f.size {
                try Task.checkCancellation()
                let want = Int(min(Int64(chunk), f.size - have))
                let piece = await api.file(host: host, id: row.id, name: f.path, offset: have, length: want)
                if piece.code != 200 {
                    return PullOutcome(result: piece.code == 0 ? .interrupted : .refused, note: Self.short(piece.error, piece.code),
                                       droneTold: false)
                }
                if piece.total != f.size || piece.data.isEmpty || piece.data.count > want {
                    if exists(path) { try fm.removeItem(atPath: path) }
                    return bad(row.id, "the drone sent a piece of " + f.path + " that does not fit its manifest")
                }
                if !exists(path) { try Data().write(to: URL(fileURLWithPath: path)) }
                let h = try FileHandle(forWritingTo: URL(fileURLWithPath: path))
                let end = try h.seekToEnd()
                if end != UInt64(have) {
                    try? h.close()
                    try fm.removeItem(atPath: path)
                    return bad(row.id, "a piece file changed under the transfer")
                }
                do {
                    try h.write(contentsOf: piece.data)
                    try h.synchronize()
                    try h.close()
                } catch {
                    try? h.close()
                    throw error
                }
                have += Int64(piece.data.count)
                progress?(done + have, manifest.totalSize)
            }
            done += f.size
        }
        // every file against the manifest; a file that does not match is thrown away and taken again next time
        var wrong: [String] = []
        for f in manifest.files {
            let path = try Self.inside(part, f.path)
            let good = length(path) == f.size && (try? FlightRecords.sha256OfFile(path)) == f.sha256
            if !good {
                wrong.append(f.path)
                if exists(path) { try fm.removeItem(atPath: path) }
            }
        }
        if !wrong.isEmpty { return bad(row.id, "sha256 differs: " + wrong.joined(separator: ", ")) }
        let listed = Set(manifest.files.map(\.path))
        for name in try fm.contentsOfDirectory(atPath: part) where name != "manifest.json" && !listed.contains(name) {
            // Finder leaves this file in a folder a person opened: it is not a file of the drone, and it is not kept
            if name == ".DS_Store" { try fm.removeItem(atPath: part + "/" + name); continue }
            return bad(row.id, "a file that is not in the manifest lies among the pieces")
        }
        try fm.createDirectory(atPath: root, withIntermediateDirectories: true)
        if exists(try folderOf(row.id)) {                    // not has(): a folder without a manifest lies in the way
            return bad(row.id, "a folder of this flight without a manifest is already in the archive")
        }
        try fm.moveItem(atPath: part, toPath: folderOf(row.id))      // one step: the archive never holds half a flight
        setBad(row.id, false)
        let toldNow = await tell(api, host, row.id)
        return PullOutcome(result: .archived, note: "", droneTold: toldNow)
    }

    private func setBad(_ id: String, _ bad: Bool) {
        lock.lock(); defer { lock.unlock() }
        if bad { verifyErrors.insert(id) } else { verifyErrors.remove(id) }
    }

    private func isBad(_ id: String) -> Bool {
        lock.lock(); defer { lock.unlock() }
        return verifyErrors.contains(id)
    }

    private func bad(_ id: String, _ why: String) -> PullOutcome {
        setBad(id, true)
        return PullOutcome(result: .verifyError, note: why, droneTold: false)
    }

    /// Tells the drone that this flight is in the archive; only with the sha256 of the manifest that lies there.
    private func tell(_ api: FlightsCommands, _ host: String, _ id: String) async -> Bool {
        guard let folder = try? folderOf(id), let sha = try? FlightRecords.sha256OfFile(folder + "/manifest.json") else { return false }
        let reply = await api.received(host: host, id: id, manifestSha: sha)
        if reply.code != 200 { return false }
        do {
            try fm.createDirectory(atPath: stateRoot, withIntermediateDirectories: true)
            try sha.write(toFile: Self.inside(stateRoot, id + ".told"), atomically: true, encoding: .utf8)
            return true
        } catch { return false }
    }

    private static func short(_ error: String, _ code: Int) -> String {
        code == 0 ? "the drone did not answer" : String(error.prefix(200))
    }

    /// What the «Flights» page shows: the drone's list and the archive together, newest first.
    func merge(_ drone: FlightsListing?) -> [FlightRecordView] {
        var views: [String: FlightRecordView] = [:]
        for id in ids() {
            let m = manifestOf(id)
            views[id] = FlightRecordView(id: id, status: droneTold(id) ? .inArchive : .inArchiveNotTold, onDrone: false, inArchive: true,
                                         startedWall: m?.startedWall, durationS: m?.durationS, ok: m?.ok, reason: m?.reason ?? "",
                                         totalSize: m?.totalSize ?? 0, ulog: m?.ulog ?? false, partBytes: 0, note: "")
        }
        for r in drone?.flights ?? [] {
            if isDeleted(r.id) && views[r.id] == nil { continue }      // removed by the person: not shown, not taken again
            if var a = views[r.id] {
                a.onDrone = true
                a.status = r.state == "received" && droneTold(r.id) ? .inArchive : .inArchiveNotTold
                views[r.id] = a
                continue
            }
            let part = partBytes(r.id)
            let isBad = self.isBad(r.id)
            let status: FlightStatus
            switch r.state {
            case "damaged": status = .damaged
            case "closed", "received": status = isBad ? .verifyError : part > 0 ? .transferring : .onDrone
            default: status = .notReady
            }
            views[r.id] = FlightRecordView(id: r.id, status: status, onDrone: true, inArchive: false, startedWall: r.startedWall,
                                           durationS: r.durationS, ok: r.ok, reason: r.reason, totalSize: r.totalSize, ulog: r.ulog,
                                           partBytes: part, note: "")
        }
        return views.values.sorted {
            let (a, b) = ($0.startedWall ?? 0, $1.startedWall ?? 0)
            return a != b ? a > b : $0.id > $1.id
        }
    }

    /// A zip of one archived flight: the files of its manifest and the manifest, nothing else.
    /// Made by the system's own /usr/bin/zip (no library is added to the app for it).
    func exportZip(_ id: String, to zipPath: String) throws {
        guard let m = manifestOf(id) else { throw FlightArchiveError.notInArchive }
        let folder = try folderOf(id)
        var entries = [id + "/manifest.json"]
        for f in m.files {
            let path = try Self.inside(folder, f.path)
            // a plain file only: a link put there later would take a file from elsewhere into the zip
            guard (try? fm.attributesOfItem(atPath: path))?[.type] as? FileAttributeType == .typeRegular else {
                throw FlightArchiveError.zipFailed(f.path + " is not a file of this flight")
            }
            entries.append(id + "/" + f.path)
        }
        for own in [folder, folder + "/manifest.json"] {
            let want: FileAttributeType = own == folder ? .typeDirectory : .typeRegular
            guard (try? fm.attributesOfItem(atPath: own))?[.type] as? FileAttributeType == want else {
                throw FlightArchiveError.zipFailed("the folder of this flight or its manifest is a link")
            }
        }
        let tmp = zipPath + ".tmp.zip"
        if exists(tmp) { try fm.removeItem(atPath: tmp) }
        let zip = Process()
        zip.executableURL = URL(fileURLWithPath: "/usr/bin/zip")
        zip.currentDirectoryURL = URL(fileURLWithPath: root)
        zip.arguments = ["-q", "-X", tmp, "--"] + entries
        zip.standardOutput = FileHandle.nullDevice
        zip.standardError = FileHandle.nullDevice
        zip.standardInput = FileHandle.nullDevice
        try zip.run()
        zip.waitUntilExit()
        guard zip.terminationStatus == 0, exists(tmp) else {
            if exists(tmp) { try? fm.removeItem(atPath: tmp) }
            throw FlightArchiveError.zipFailed("zip ended with code \(zip.terminationStatus)")
        }
        if exists(zipPath) { try fm.removeItem(atPath: zipPath) }
        try fm.moveItem(atPath: tmp, toPath: zipPath)
    }

    /// Removes one flight from the archive on this Mac: its folder goes to the Trash. The drone is not asked.
    func delete(_ id: String, recycler: FlightRecycler) throws {
        guard has(id) else { throw FlightArchiveError.notInArchive }
        let folder = try folderOf(id)
        let sha = try FlightRecords.sha256OfFile(folder + "/manifest.json")
        try recycler.recycle(folder: folder)
        if exists(folder) { return }                         // the Trash did not take it: nothing is forgotten
        try fm.createDirectory(atPath: stateRoot, withIntermediateDirectories: true)
        try sha.write(toFile: Self.inside(stateRoot, id + ".deleted"), atomically: true, encoding: .utf8)
        let told = try Self.inside(stateRoot, id + ".told")
        if exists(told) { try fm.removeItem(atPath: told) }
    }

    /// How the flight is named for a person: date and time of its start, or the ID.
    static func when(_ startedWall: Double?, id: String) -> String {
        guard let w = startedWall, w > 0, w < 1e11 else { return id }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return f.string(from: Date(timeIntervalSince1970: (w * 1000).rounded(.towardZero) / 1000))
    }

    static func size(_ bytes: Int64) -> String {
        func one(_ x: Double) -> String { String(format: "%.1f", (x * 10).rounded(.toNearestOrAwayFromZero) / 10) }
        if bytes >= 1024 * 1024 * 1024 { return one(Double(bytes) / 1_073_741_824.0) + " GB" }
        if bytes >= 1024 * 1024 { return one(Double(bytes) / 1_048_576.0) + " MB" }
        if bytes >= 1024 { return String(Int64((Double(bytes) / 1024.0).rounded(.toNearestOrAwayFromZero))) + " KB" }
        return String(bytes) + " B"
    }

    static func statusText(_ s: FlightStatus) -> String {
        switch s {
        case .notReady: return "being recorded"
        case .onDrone: return "on the drone"
        case .transferring: return "transferring"
        case .inArchive: return "in the archive"
        case .inArchiveNotTold: return "in the archive (drone not told yet)"
        case .verifyError: return "verify error"
        case .damaged: return "damaged on the drone"
        }
    }
}

/// The words of the «Flights» page (the same as FlightsPage.cs of the Windows app; "this Mac" for "this PC").
enum FlightsPageText {
    static let empty = "No flights yet. A flight started from «Flight» is recorded by the drone and taken here after it ends."
    static let deleteTitle = "Delete this flight from the archive?"

    static func droneLine(listing: FlightsListing?, note: String) -> String {
        guard let l = listing else { return "Drone: " + note }
        return "Drone storage: " + (l.freeBytes.map { FlightArchive.size($0) + " free" } ?? "free space unknown")
            + (l.totalBytes.map { " of " + FlightArchive.size($0) } ?? "")
            + (l.closing != nil ? " · the last flight is being closed" : "")
    }

    static func archiveLine(root: String) -> String { "Archive on this Mac: " + root }

    /// "in the archive", "transferring 42 %"...
    static func status(_ v: FlightRecordView, progress: FlightsSync.Progress?) -> String {
        var percent = ""
        if let p = progress, p.id == v.id, p.total > 0 { percent = " \(Int(100.0 * Double(p.done) / Double(p.total))) %" }
        switch v.status {
        case .inArchive, .inArchiveNotTold, .verifyError, .damaged: return FlightArchive.statusText(v.status)
        default: return FlightArchive.statusText(v.status) + percent
        }
    }

    static func result(_ v: FlightRecordView) -> String {
        switch v.ok {
        case true?: return v.reason.isEmpty ? "ok" : v.reason
        case false?: return v.reason.isEmpty ? "not ok" : v.reason
        case nil: return v.status == .notReady ? "…" : v.reason
        }
    }

    static func facts(_ v: FlightRecordView) -> String {
        let time = v.durationS.map { "flight " + String(Int64(max(-9e15, min(9e15, $0)).rounded(.toNearestOrAwayFromZero))) + " s" } ?? "no flight time"
        return time + " · " + FlightArchive.size(v.totalSize) + " · PX4 log " + (v.ulog ? "yes" : "no") + " · " + result(v)
    }

    static func deleteQuestion(_ v: FlightRecordView) -> String {
        FlightArchive.when(v.startedWall, id: v.id) + " · " + FlightArchive.size(v.totalSize) + "\n" + v.id + "\n\n"
            + "Its folder on this Mac goes to the Trash, and the app will not take this flight again. "
            + "The drone is not changed now; it knows the flight was taken and removes its own copy later, when it needs the space."
    }
}

/// Takes the flight records of the connected drone into the archive, by itself: asked every
/// few seconds, it lists the drone's flights and takes those that are closed and not in the
/// archive yet, one after another, oldest first. During a flight it writes nothing: the drone
/// gives no record while a mission is on, and the app does not ask for one while it knows that
/// a mission is on or the vehicle is armed (`flying`); it only waits for the next tick.
final class FlightsSync: @unchecked Sendable {
    struct Progress: Equatable {
        var id: String
        var done: Int64
        var total: Int64
    }

    /// Everything the page shows, read in one piece.
    struct Shown: Equatable {
        var listing: FlightsListing?
        var views: [FlightRecordView] = []
        /// Why there is no list of the drone (empty when there is one).
        var droneNote = ""
        /// What went wrong with the last flight taken (empty when nothing did).
        var lastProblem = ""
        var progress: Progress?
    }

    private let api: FlightsCommands
    let archive: FlightArchive
    private let lock = NSLock()
    private var busy = false
    private var state = Shown()

    /// Raised from the task the tick runs on (not the main thread).
    var onChanged: (() -> Void)?

    var shown: Shown { lock.lock(); defer { lock.unlock() }; return state }
    var listing: FlightsListing? { shown.listing }
    var views: [FlightRecordView] { shown.views }
    var droneNote: String { shown.droneNote }
    var lastProblem: String { shown.lastProblem }
    var progress: Progress? { shown.progress }

    init(api: FlightsCommands, archive: FlightArchive) {
        self.api = api
        self.archive = archive
    }

    private func set(_ change: (inout Shown) -> Void) {
        lock.lock(); change(&state); lock.unlock()
    }

    /// The archive alone, without asking a drone (the page shows it at once).
    func showArchive() {
        let views = archive.merge(listing)
        set { $0.views = views }
        onChanged?()
    }

    private func begin() -> Bool {
        lock.lock(); defer { lock.unlock() }
        if busy { return false }
        busy = true
        return true
    }

    private func end() {
        lock.lock(); defer { lock.unlock() }
        busy = false
    }

    func tick(host: String, connected: Bool, flying: Bool = false) async {
        guard begin() else { return }                        // one at a time: a slow transfer is not started twice
        defer { end() }
        do {
            var listing: FlightsListing?
            var note = "not connected to a drone"
            if connected && !host.isEmpty {
                let r = await api.list(host: host)
                if r.code == 200 { listing = FlightRecords.parseListing(r.json) }
                switch r.code {
                case 200: note = listing == nil ? "the drone's list of flights could not be read" : ""
                case 404: note = "this drone keeps no flight records (its mission server is older than 0.3.0)"
                case 0: note = "the drone's mission server does not answer"
                default: note = "the drone refused the list of flights (\(r.code))"
                }
            }
            let merged = archive.merge(listing)
            set { $0.listing = listing; $0.droneNote = note; $0.views = merged }
            onChanged?()
            guard var current = listing else { return }
            if flying { return }                             // a flight is on: nothing is taken, nothing is written

            var rows = current.flights
            for i in rows.indices {
                let row = rows[i]
                guard row.state == "closed" || row.state == "received" else { continue }
                if row.state == "received" && archive.has(row.id) && archive.droneTold(row.id) { continue }
                if row.state == "received" && archive.isDeleted(row.id) && !archive.has(row.id) { continue }
                var last: Int64 = -1
                let outcome = try await archive.pull(api: api, host: host, row: row, chunkMax: current.chunkMax) { done, total in
                    self.set { $0.progress = Progress(id: row.id, done: done, total: total) }
                    if done - last < 262_144 && done != total { return }     // not for every piece
                    last = done
                    self.onChanged?()
                }
                if outcome.droneTold { rows[i].state = "received" }
                current.flights = rows
                let now = archive.merge(current)
                let listed = current
                set {
                    $0.progress = nil
                    $0.lastProblem = outcome.result == .verifyError ? row.id + ": " + outcome.note : ""
                    $0.listing = listed
                    $0.views = now
                }
                onChanged?()
                if outcome.result == .interrupted || outcome.result == .refused { break }   // away or busy: the next tick goes on
            }
        } catch is CancellationError {
            set { $0.progress = nil }                        // stopped (a takeoff, Disconnect): no old percent stays on the page
            onChanged?()
        } catch {
            set { $0.lastProblem = "the archive on this Mac: " + error.localizedDescription; $0.progress = nil }
            onChanged?()
        }
    }
}
