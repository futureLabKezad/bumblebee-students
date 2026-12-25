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
import Network
import XCTest
@testable import GCSApp

private func sha(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

private func bytes(_ n: Int, _ seed: Int) -> Data {
    Data((0..<n).map { UInt8(($0 * 31 + seed) % 251) })
}

/// The drone's side of the four requests, in memory, with ways to misbehave.
private final class FakeDrone: FlightsCommands {
    var flights: [String: [String: Data]] = [:]
    var manifests: [String: Data] = [:]
    var states: [(id: String, state: String)] = []          // in the order the flights were added
    var calls: [String] = []
    var told: [String] = []                                 // "id sha"
    var failFileCallNo = 0                // this file request (1-based, counted over the whole test) gets no answer
    var fileCalls = 0
    var corrupt: ((String, Int64, Data) -> Data)?
    var totalOverride: Int64?
    var receivedCode = 200
    var busyCode = 0                      // not 0: the drone gives no manifest and no file (a mission is on)
    var freeBytes: Int64 = 5_000_000_000
    var onFile: ((String, Int64, Int) -> Void)?             // (name, offset, number of this file request) before it is answered

    func setState(_ id: String, _ state: String?) {
        states.removeAll { $0.id == id }
        if let state = state { states.append((id, state)) }
    }

    func state(_ id: String) -> String? { states.first { $0.id == id }?.state }

    func add(_ id: String, _ files: [(String, Data)]) {
        flights[id] = Dictionary(uniqueKeysWithValues: files)
        let list: [[String: Any]] = files.map { ["path": $0.0, "size": $0.1.count, "sha256": sha($0.1)] }
        let manifest: [String: Any] = [
            "format": 1, "id": id, "started_wall": 1795000000.5, "ended_wall": 1795000060.5, "duration_s": 42.5,
            "end": ["ok": true, "reason": "end of the program", "armed": false] as [String: Any],
            "ulog": ["present": files.contains { $0.0 == "flight.ulg" }], "files": list,
            "total_size": files.reduce(0) { $0 + $1.1.count },
        ]
        manifests[id] = try! JSONSerialization.data(withJSONObject: manifest)
        setState(id, "closed")
    }

    func listJson() -> String {
        let rows: [[String: Any]] = states.map { s in
            ["id": s.id, "state": s.state, "started_wall": 1795000000.5, "duration_s": 42.5,
             "end": ["ok": true, "reason": "end of the program"] as [String: Any],
             "total_size": flights[s.id]!.values.reduce(0) { $0 + $1.count }, "files": flights[s.id]!.count,
             "ulog": flights[s.id]!["flight.ulg"] != nil,
             "manifest_sha256": s.state == "closed" || s.state == "received" ? sha(manifests[s.id]!) as Any : NSNull()]
        }
        let root: [String: Any] = ["flights": rows, "free_bytes": freeBytes, "total_bytes": 30_000_000_000, "closing": NSNull(),
                                   "warning": NSNull(), "limits": ["chunk_max": 1_048_576]]
        return String(decoding: try! JSONSerialization.data(withJSONObject: root), as: UTF8.self)
    }

    func row(_ id: String) -> FlightRow { FlightRecords.parseListing(listJson())!.flights.first { $0.id == id }! }

    func list(host: String) async -> MissionReply {
        calls.append("list")
        return MissionReply(code: 200, json: listJson())
    }

    func manifest(host: String, id: String) async -> BytesReply {
        calls.append("manifest:" + id)
        if busyCode != 0 { return BytesReply(code: busyCode, data: Data(), total: 0, error: "a mission is running") }
        if let m = manifests[id] { return BytesReply(code: 200, data: m, total: 0, error: "") }
        return BytesReply(code: 404, data: Data(), total: 0, error: "no such closed flight")
    }

    func file(host: String, id: String, name: String, offset: Int64, length: Int) async -> BytesReply {
        fileCalls += 1
        calls.append("file:\(name):\(offset):\(length)")
        onFile?(name, offset, fileCalls)
        if fileCalls == failFileCallNo { return BytesReply(code: 0, data: Data(), total: 0, error: "no answer") }
        guard let data = flights[id]?[name] else { return BytesReply(code: 404, data: Data(), total: 0, error: "no such file") }
        let from = Int(offset)
        var piece = Data(data[from..<(from + min(length, data.count - from))])
        if let corrupt = corrupt { piece = corrupt(name, offset, piece) }
        return BytesReply(code: 200, data: piece, total: totalOverride ?? Int64(data.count), error: "")
    }

    func received(host: String, id: String, manifestSha: String) async -> MissionReply {
        calls.append("received:" + id)
        if receivedCode != 200 { return MissionReply(code: receivedCode, json: "{}") }
        guard let m = manifests[id], sha(m) == manifestSha else { return MissionReply(code: 409, json: #"{"code":"bad_sha"}"#) }
        told.append(id + " " + manifestSha)
        setState(id, "received")
        return MissionReply(code: 200, json: "{}")
    }
}

private final class NoListDrone: FlightsCommands {
    var code = 0
    var calls = 0
    func list(host: String) async -> MissionReply {
        calls += 1
        return MissionReply(code: code, json: code == 200 ? "rubbish" : "{}")
    }
    func manifest(host: String, id: String) async -> BytesReply {
        XCTFail("must not be asked")
        return BytesReply(code: 0, data: Data(), total: 0, error: "")
    }
    func file(host: String, id: String, name: String, offset: Int64, length: Int) async -> BytesReply {
        XCTFail("must not be asked")
        return BytesReply(code: 0, data: Data(), total: 0, error: "")
    }
    func received(host: String, id: String, manifestSha: String) async -> MissionReply {
        XCTFail("must not be asked")
        return MissionReply(code: 0, json: "")
    }
}

private final class FakeBin: FlightRecycler {
    var got: [String] = []
    var fails = false

    func recycle(folder: String) throws {
        got.append(folder)
        if !fails { try FileManager.default.removeItem(atPath: folder) }
    }
}

private final class Counter: @unchecked Sendable {
    private let lock = NSLock()
    private var n = 0
    func add() { lock.lock(); n += 1; lock.unlock() }
    var value: Int { lock.lock(); defer { lock.unlock() }; return n }
}

/// Flight records (GCS 1.5.0, bb_mission 0.3.0). The owner's scheme: the drone records, the GCS
/// takes the folder after the flight, checks every sha256, keeps its own archive and tells the
/// drone. A flight is in the archive only whole and verified; an interrupted transfer goes on
/// from the byte it stopped at; nothing of what the drone sends can write outside the archive.
/// The same cases as FlightRecordsTests.cs of the Windows app (G1...G16), then the Mac's own (M1...).
final class FlightRecordsTests: XCTestCase {
    private let host = "10.0.0.7"                     // never asked: every drone here is in memory or on 127.0.0.1
    private static let id = "20261130-101500_e6b1_a1b2c3d4_0007"
    private let id = FlightRecordsTests.id
    private var root = ""
    private let fm = FileManager.default

    override func setUp() {
        root = NSTemporaryDirectory() + "bbgcs_flights_" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
    }

    override func tearDown() {
        wipe()
    }

    /// The test's own temporary folder is taken away between the parts of a test.
    private func wipe() {
        if fm.fileExists(atPath: root) { try? fm.removeItem(atPath: root) }
    }

    private func droneWithOneFlight(logSize: Int = 300_000) -> FakeDrone {
        let d = FakeDrone()
        d.add(id, [("program.py", Data("import drone\n".utf8)), ("events.jsonl", bytes(70_000, 3)),
                   ("flight.ulg", bytes(logSize, 7)), ("stderr.txt", Data())])
        return d
    }

    private func assertArchivedRight(_ d: FakeDrone, _ id: String, file: StaticString = #filePath, line: UInt = #line) {
        let folder = root + "/" + id
        XCTAssertEqual(fm.contents(atPath: folder + "/manifest.json"), d.manifests[id], file: file, line: line)
        let names = ((try? fm.contentsOfDirectory(atPath: folder)) ?? []).sorted()
        XCTAssertEqual(names, (Array(d.flights[id]!.keys) + ["manifest.json"]).sorted(), file: file, line: line)
        for (name, data) in d.flights[id]! {
            XCTAssertEqual(fm.contents(atPath: folder + "/" + name).map(sha), sha(data), name, file: file, line: line)
        }
        XCTAssertFalse(fm.fileExists(atPath: root + "/.part/" + id), file: file, line: line)
    }

    private func everythingUnderTemp() -> [String] {
        (try? fm.subpathsOfDirectory(atPath: root)) ?? []
    }

    private func pull(_ a: FlightArchive, _ d: FlightsCommands, _ row: FlightRow,
                      progress: ((Int64, Int64) -> Void)? = nil) async throws -> PullOutcome {
        try await a.pull(api: d, host: host, row: row, chunkMax: 65536, progress: progress)
    }

    private func fileCalls(_ d: FakeDrone) -> [String] { d.calls.filter { $0.hasPrefix("file:") } }

    private func status(_ a: FlightArchive, _ d: FakeDrone, _ id: String) -> FlightStatus? {
        a.merge(FlightRecords.parseListing(d.listJson())).first { $0.id == id }?.status
    }

    func testG1AFlightIsTakenWholeCheckedAndTheDroneIsTold() async throws {
        let d = droneWithOneFlight()
        let a = FlightArchive(root: root)
        var seen: [(Int64, Int64)] = []
        let r = try await pull(a, d, d.row(id)) { done, total in seen.append((done, total)) }
        XCTAssertEqual(r, PullOutcome(result: .archived, note: "", droneTold: true))
        assertArchivedRight(d, id)
        XCTAssertEqual(d.told, [id + " " + sha(d.manifests[id]!)])
        XCTAssertTrue(a.droneTold(id))
        XCTAssertEqual(seen.last?.0, 370_013)
        XCTAssertTrue(seen.allSatisfy { $0.1 == 370_013 })
        // again: nothing is asked of the files, the drone is not told twice
        let calls = d.calls.count
        let again = try await pull(a, d, d.row(id))
        XCTAssertEqual(again, PullOutcome(result: .alreadyArchived, note: "", droneTold: true))
        XCTAssertEqual(d.calls.count, calls)
    }

    func testG2ATransferCutAtEveryPieceGoesOnFromTheByteItStoppedAt() async throws {
        var pieces = 0
        do {
            let d0 = droneWithOneFlight()
            _ = try await pull(FlightArchive(root: root), d0, d0.row(id))
            pieces = d0.fileCalls
            wipe()
        }
        XCTAssertGreaterThanOrEqual(pieces, 7, "too few pieces: this test would not test the resume")
        for k in 1...max(pieces, 1) {
            let d = droneWithOneFlight()
            d.failFileCallNo = k
            let a = FlightArchive(root: root)
            let first = try await pull(a, d, d.row(id))
            XCTAssertEqual(first.result, .interrupted)
            XCTAssertFalse(a.has(id), "cut at piece \(k): a flight that was not taken whole is in the archive")
            XCTAssertTrue(d.told.isEmpty)
            let asked = fileCalls(d)
            // a new app instance over the same folder goes on
            let second = try await pull(FlightArchive(root: root), d, d.row(id))
            XCTAssertEqual(second.result, .archived)
            assertArchivedRight(d, id)
            let all = fileCalls(d)
            // nothing that had arrived was asked for again: every (file, offset) of the second go is new,
            // except the one piece that got no answer
            let repeated = all.dropFirst(asked.count).filter { asked.dropLast().contains($0) }
            XCTAssertTrue(repeated.isEmpty, "cut at piece \(k): asked again for \(repeated)")
            XCTAssertEqual(all.count > asked.count ? all[asked.count] : nil, asked.last)
            wipe()
        }
    }

    func testG3AFileThatDoesNotMatchItsSha256KeepsTheFlightOutOfTheArchive() async throws {
        let d = droneWithOneFlight()
        d.corrupt = { name, offset, piece in
            guard name == "flight.ulg", offset == 65536 else { return piece }
            var p = piece
            p[p.startIndex + 5] ^= 1
            return p
        }
        let a = FlightArchive(root: root)
        let r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertTrue(r.note.contains("flight.ulg"))
        XCTAssertFalse(a.has(id))
        XCTAssertTrue(d.told.isEmpty)
        XCTAssertEqual(status(a, d, id), .verifyError)
        XCTAssertFalse(fm.fileExists(atPath: root + "/.part/" + id + "/flight.ulg"), "the bad file was kept")
        XCTAssertTrue(fm.fileExists(atPath: root + "/.part/" + id + "/events.jsonl"), "the good files are kept for the next go")
        // the next go takes only the bad file again
        d.corrupt = nil
        d.calls.removeAll()
        let ok = try await pull(a, d, d.row(id))
        XCTAssertEqual(ok.result, .archived)
        XCTAssertFalse(fileCalls(d).isEmpty)
        XCTAssertTrue(fileCalls(d).allSatisfy { $0.hasPrefix("file:flight.ulg:") })
        assertArchivedRight(d, id)
        XCTAssertEqual(status(a, d, id), .inArchive)
    }

    func testG4AManifestThatIsNotTheOneTheDroneListedIsNotUsed() async throws {
        let d = droneWithOneFlight()
        let row = d.row(id)
        d.manifests[id]!.append(UInt8(ascii: " "))            // changed after the list was made
        let a = FlightArchive(root: root)
        let r = try await pull(a, d, row)
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertTrue(fileCalls(d).isEmpty)
        XCTAssertEqual(everythingUnderTemp(), [])
        // no sha256 in the list at all: refused before anything is asked
        var noSha = row
        noSha.manifestSha = ""
        let refused = try await pull(a, d, noSha)
        XCTAssertEqual(refused.result, .refused)
        // a flight the drone has not closed yet
        var running = row
        running.state = "collecting"
        let notReady = try await pull(a, d, running)
        XCTAssertEqual(notReady.result, .notReady)
    }

    private static func evilManifests() -> [(manifest: String, what: String)] {
        func m(_ files: String, _ total: String = "5", _ id: String = FlightRecordsTests.id) -> String {
            "{\"id\":\"" + id + "\",\"files\":[" + files + "],\"total_size\":" + total + "}"
        }
        func f(_ path: String, _ size: String = "5") -> String {
            "{\"path\":\"" + path + "\",\"size\":" + size + ",\"sha256\":\"" + String(repeating: "a", count: 64) + "\"}"
        }
        var out: [(String, String)] = []
        for name in ["..", "../x", "..\\\\x", "a/b", "a\\\\b", "/etc/passwd", "C:\\\\x", "C:x", "", ".", " x", "x ", "x.", ".hidden", "-x",
                     "CON", "con.txt", "NUL", "COM1.log", "LPT9", "manifest.json", "MANIFEST.JSON", "x.part", "a..b", "x\\u0000y", "x:y",
                     "x*", "x?", "x|y", "x<y", "x\\\"y", String(repeating: "a", count: 81), "файл.txt", "x\\ny"] {
            out.append((m(f(name)), "name " + name))
        }
        out.append((m(f("a.txt") + "," + f("a.txt"), "10"), "twice"))
        out.append((m(f("a.txt") + "," + f("A.TXT"), "10"), "twice, another case"))
        out.append((m(f("a.txt", "-1"), "-1"), "negative size"))
        out.append((m(f("a.txt", "1.5"), "1.5"), "half a byte"))
        out.append((m(f("a.txt", "5000000000000"), "5000000000000"), "too big"))
        out.append((m(f("a.txt"), "6"), "the sizes do not add up"))
        out.append((m(f("a.txt"), "5", "another_flight"), "another flight"))
        out.append(("{\"id\":\"" + id + "\",\"files\":\"x\",\"total_size\":0}", "files is not a list"))
        out.append(("{\"id\":\"" + id + "\",\"files\":[5],\"total_size\":0}", "an entry is not an object"))
        out.append((m("{\"path\":\"a.txt\",\"size\":5,\"sha256\":\"zz\"}"), "not a sha256"))
        out.append(("[1,2]", "not an object"))
        out.append(("not json", "not json"))
        out.append((m((0..<501).map { f("f\($0).txt", "0") }.joined(separator: ","), "0"), "too many files"))
        return out
    }

    func testG5AManifestThatCouldWriteOutsideTheFlightFolderIsRefusedWhole() async throws {
        let cases = Self.evilManifests()
        XCTAssertEqual(cases.count, 47)
        for (manifest, what) in cases {
            let d = FakeDrone()
            d.add(id, [("a.txt", bytes(5, 1))])
            d.manifests[id] = Data(manifest.utf8)
            let a = FlightArchive(root: root)
            let r = try await pull(a, d, d.row(id))
            XCTAssertEqual(r.result, .verifyError, what)
            XCTAssertTrue(fileCalls(d).isEmpty, what)
            XCTAssertEqual(everythingUnderTemp(), [], what)
            XCTAssertTrue(d.told.isEmpty, what)
        }
        // the control: the same shape with an honest name IS taken (the cases above are refused for their fault)
        let good = FakeDrone()
        good.add(id, [("a.txt", bytes(5, 1))])
        let taken = try await pull(FlightArchive(root: root), good, good.row(id))
        XCTAssertEqual(taken.result, .archived)
    }

    func testG5bAFlightIDThatIsNotOnePlainFolderNameIsNeverUsed() async throws {
        for bad in ["..", "../x", "a/b", "a\\b", "", ".part", ".state", "CON", "nul", "C:", "x y", "x.y", "-x"] {
            XCTAssertFalse(FlightRecords.validId(bad), bad)
            let a = FlightArchive(root: root)
            let d = FakeDrone()
            let row = FlightRow(id: bad, state: "closed", startedWall: nil, endedWall: nil, durationS: nil, ok: true, reason: "",
                                totalSize: 5, files: 1, ulog: false, manifestSha: String(repeating: "a", count: 64), recovered: false)
            let r = try await pull(a, d, row)
            XCTAssertEqual(r.result, .refused, bad)
            XCTAssertEqual(d.calls, [], bad)
            XCTAssertFalse(a.has(bad), bad)
            XCTAssertEqual(a.partBytes(bad), 0, bad)
            XCTAssertThrowsError(try a.folderOf(bad), bad)
            XCTAssertEqual(everythingUnderTemp(), [], bad)
            // the drone's list: such a row is not shown at all
            let json = String(decoding: try JSONSerialization.data(withJSONObject: ["flights": [["id": bad, "state": "closed"]]]), as: UTF8.self)
            XCTAssertEqual(FlightRecords.parseListing(json)?.flights, [], bad)
        }
    }

    func testG6APieceThatDoesNotFitTheManifestEndsTheTransfer() async throws {
        // the drone names another total size
        var d = droneWithOneFlight()
        d.totalOverride = 12345
        var a = FlightArchive(root: root)
        var r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertFalse(a.has(id))
        // more bytes than were asked for
        d = droneWithOneFlight()
        d.corrupt = { name, _, piece in name == "events.jsonl" ? piece + Data([1, 2, 3]) : piece }
        wipe()
        a = FlightArchive(root: root)
        r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertFalse(a.has(id))
        // an empty piece for a file that is not at its end
        d = droneWithOneFlight()
        d.corrupt = { name, offset, piece in name == "flight.ulg" && offset > 0 ? Data() : piece }
        wipe()
        a = FlightArchive(root: root)
        r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertFalse(a.has(id))
        XCTAssertTrue(d.told.isEmpty)
        // the drone refuses (a mission is on): nothing is lost, nothing is called an error
        d = droneWithOneFlight()
        wipe()
        a = FlightArchive(root: root)
        d.flights[id]!["flight.ulg"] = nil
        var row = d.row(id)
        row.manifestSha = sha(d.manifests[id]!)
        let refused = try await pull(a, d, row)
        XCTAssertEqual(refused.result, .refused)
        XCTAssertNotEqual(status(a, d, id), .verifyError)
        XCTAssertNotNil(status(a, d, id))
    }

    func testG7ADroneThatWasNotToldIsToldAtTheNextContact() async throws {
        let d = droneWithOneFlight()
        d.receivedCode = 0                                    // the link broke right after the last file
        let a = FlightArchive(root: root)
        let r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r, PullOutcome(result: .archived, note: "", droneTold: false))
        assertArchivedRight(d, id)
        XCTAssertFalse(a.droneTold(id))
        XCTAssertEqual(status(a, d, id), .inArchiveNotTold)
        d.receivedCode = 409                                  // the drone refuses the mark: still not told
        let refused = try await pull(a, d, d.row(id))
        XCTAssertFalse(refused.droneTold)
        XCTAssertFalse(a.droneTold(id))
        d.receivedCode = 200
        d.calls.removeAll()
        let again = try await pull(FlightArchive(root: root), d, d.row(id))
        XCTAssertEqual(again, PullOutcome(result: .alreadyArchived, note: "", droneTold: true))
        XCTAssertEqual(d.calls, ["received:" + id])           // only the mark: no file is taken twice
        XCTAssertEqual(status(a, d, id), .inArchive)
    }

    func testG8ThePageShowsTheDroneAndTheArchiveTogether() async throws {
        let d = droneWithOneFlight()
        let second = "20261130-111500_e6b1_ffffffff_0008", third = "20261130-121500_e6b1_00000000_0009"
        d.add(second, [("program.py", bytes(10, 1))])
        d.add(third, [("program.py", bytes(10, 2))])
        d.setState(third, "running")
        let a = FlightArchive(root: root)
        XCTAssertEqual([id, second, third].map { status(a, d, $0) }, [.onDrone, .onDrone, .notReady])
        d.failFileCallNo = 3
        _ = try await pull(a, d, d.row(id))
        let during = try XCTUnwrap(a.merge(FlightRecords.parseListing(d.listJson())).first { $0.id == id })
        XCTAssertEqual(during.status, .transferring)
        XCTAssertGreaterThan(during.partBytes, 0)
        _ = try await pull(a, d, d.row(id))
        _ = try await pull(a, d, d.row(second))
        // the drone cleaned the first one away: it is still shown, from the archive
        d.setState(id, nil)
        let after = a.merge(FlightRecords.parseListing(d.listJson()))
        let one = try XCTUnwrap(after.first { $0.id == id })
        XCTAssertEqual(one.status, .inArchive)
        XCTAssertEqual(one.onDrone, false)
        XCTAssertEqual(one.inArchive, true)
        XCTAssertEqual(one.durationS, 42.5)
        XCTAssertEqual(one.ulog, true)
        XCTAssertEqual(after.first { $0.id == second }?.status, .inArchive)
        XCTAssertEqual(after.count, 3)
        // no drone at all
        XCTAssertEqual(a.merge(nil).count, 2)
    }

    private func run(_ tool: String, _ args: [String]) throws -> String {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = args
        let out = Pipe()
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        try p.run()
        let data = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        XCTAssertEqual(p.terminationStatus, 0, tool)
        return String(decoding: data, as: UTF8.self)
    }

    func testG9ZipAndDeleteWorkOnTheArchiveOnly() async throws {
        let d = droneWithOneFlight()
        let a = FlightArchive(root: root)
        _ = try await pull(a, d, d.row(id))
        let zipPath = root + "/out.zip"
        try a.exportZip(id, to: zipPath)
        // read back by the system's unzip, not by the code under test
        let entries = try run("/usr/bin/unzip", ["-Z1", zipPath]).split(separator: "\n").map(String.init).sorted()
        XCTAssertEqual(entries, (Array(d.flights[id]!.keys) + ["manifest.json"]).map { id + "/" + $0 }.sorted())
        let out = root + "/unzipped"
        _ = try run("/usr/bin/unzip", ["-q", zipPath, "-d", out])
        for entry in entries {
            let name = String(entry.dropFirst(id.count + 1))
            let want = name == "manifest.json" ? d.manifests[id]! : d.flights[id]![name]!
            XCTAssertEqual(fm.contents(atPath: out + "/" + entry).map(sha), sha(want), entry)
        }
        XCTAssertFalse(fm.fileExists(atPath: zipPath + ".tmp.zip"))
        try a.exportZip(id, to: zipPath)                       // again over the old zip: replaced, not added to
        XCTAssertEqual(try run("/usr/bin/unzip", ["-Z1", zipPath]).split(separator: "\n").count, entries.count)

        let bin = FakeBin()
        bin.fails = true
        try a.delete(id, recycler: bin)                        // the Trash did not take it: nothing is forgotten
        XCTAssertTrue(a.has(id) && a.droneTold(id))
        bin.fails = false
        try a.delete(id, recycler: bin)
        XCTAssertEqual(bin.got, [a.root + "/" + id, a.root + "/" + id])
        XCTAssertFalse(a.has(id))
        XCTAssertFalse(a.droneTold(id))
        XCTAssertThrowsError(try a.delete(id, recycler: bin)) { XCTAssertEqual($0 as? FlightArchiveError, .notInArchive) }
        XCTAssertThrowsError(try a.exportZip(id, to: zipPath)) { XCTAssertEqual($0 as? FlightArchiveError, .notInArchive) }
        XCTAssertThrowsError(try a.delete("..", recycler: bin))    // not a flight: the bin is not even asked
        XCTAssertEqual(bin.got.count, 2)
        // deleting from the archive does not ask the drone for anything
        XCTAssertFalse(d.calls.contains { $0.hasPrefix("delete") })
        XCTAssertEqual(d.calls.filter { !$0.hasPrefix("file:") }, ["manifest:" + id, "received:" + id])
    }

    func testG10PiecesOfAnotherManifestAreNotContinued() async throws {
        let d = droneWithOneFlight()
        d.failFileCallNo = 4
        let a = FlightArchive(root: root)
        let cut = try await pull(a, d, d.row(id))
        XCTAssertEqual(cut.result, .interrupted)
        XCTAssertGreaterThan(a.partBytes(id), 0)
        // the same ID now names other content (it must not happen; if it does, nothing old is mixed in)
        let d2 = FakeDrone()
        d2.add(id, [("program.py", Data("other\n".utf8)), ("events.jsonl", bytes(70_000, 9))])
        let taken = try await pull(a, d2, d2.row(id))
        XCTAssertEqual(taken.result, .archived)
        assertArchivedRight(d2, id)
    }

    func testG11TheListOfTheDroneIsReadWithCare() throws {
        let d = droneWithOneFlight()
        let l = try XCTUnwrap(FlightRecords.parseListing(d.listJson()))
        XCTAssertEqual(l.flights.count, 1)
        let r = try XCTUnwrap(l.flights.first)
        XCTAssertEqual(r.id, id); XCTAssertEqual(r.state, "closed"); XCTAssertEqual(r.durationS, 42.5); XCTAssertEqual(r.ok, true)
        XCTAssertEqual(r.reason, "end of the program"); XCTAssertEqual(r.totalSize, 370_013); XCTAssertEqual(r.files, 4)
        XCTAssertEqual(r.ulog, true); XCTAssertEqual(r.manifestSha, sha(d.manifests[id]!))
        XCTAssertEqual(l.freeBytes, 5_000_000_000); XCTAssertEqual(l.totalBytes, 30_000_000_000); XCTAssertEqual(l.chunkMax, 1_048_576)
        XCTAssertNil(FlightRecords.parseListing("not json"))
        XCTAssertNil(FlightRecords.parseListing("[]"))
        XCTAssertNil(FlightRecords.parseListing("{\"flights\":5}"))
        let odd = try XCTUnwrap(FlightRecords.parseListing(
            "{\"flights\":[5,{\"id\":\"ok_1\",\"state\":\"closed\",\"manifest_sha256\":\"zz\",\"end\":\"x\"}],\"limits\":{\"chunk_max\":99999999999},\"warning\":\"short of space\"}"))
        XCTAssertEqual(odd.flights.count, 1)
        XCTAssertEqual(odd.flights.first?.id, "ok_1"); XCTAssertEqual(odd.flights.first?.manifestSha, ""); XCTAssertNil(odd.flights.first?.ok)
        XCTAssertEqual(odd.chunkMax, FlightRecords.maxChunk); XCTAssertEqual(odd.warning, "short of space")
        // numbers that are not sane counts do not crash the app
        XCTAssertNotNil(FlightRecords.parseListing("{\"flights\":[{\"id\":\"ok_1\",\"total_size\":1e300,\"files\":-1e300}],\"free_bytes\":1e300,\"limits\":{\"chunk_max\":-5}}"))
        // the name of a flight for a person: local date and time of its start (worked out here by the calendar)
        let c = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: Date(timeIntervalSince1970: 1_795_000_000))
        XCTAssertEqual(FlightArchive.when(1_795_000_000.5, id: "x"),
                       String(format: "%04d-%02d-%02d %02d:%02d:%02d", c.year!, c.month!, c.day!, c.hour!, c.minute!, c.second!))
        XCTAssertEqual(FlightArchive.when(nil, id: "some_id"), "some_id")
        XCTAssertEqual(FlightArchive.when(0, id: "some_id"), "some_id")
        XCTAssertEqual([FlightArchive.size(999), FlightArchive.size(2048), FlightArchive.size(1_572_864)], ["999 B", "2 KB", "1.5 MB"])
        XCTAssertEqual([FlightArchive.size(1_072_693_248), FlightArchive.size(1_073_741_824), FlightArchive.size(31_675_383_808)],
                       ["1023.0 MB", "1.0 GB", "29.5 GB"])
    }

    func testG13TheAppTakesEveryClosedFlightByItselfOldestFirstAndOnlyOnce() async throws {
        let d = droneWithOneFlight()
        let second = "20261130-111500_e6b1_ffffffff_0008", third = "20261130-121500_e6b1_00000000_0009"
        d.add(second, [("program.py", bytes(10, 1))])
        d.add(third, [("program.py", bytes(10, 2))])
        d.setState(third, "collecting")                       // the drone is still closing it
        let sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        let changes = Counter()
        sync.onChanged = { changes.add() }
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(d.told, [id + " " + sha(d.manifests[id]!), second + " " + sha(d.manifests[second]!)])
        assertArchivedRight(d, id)
        assertArchivedRight(d, second)
        XCTAssertFalse(sync.archive.has(third))
        XCTAssertEqual([third, second, id].map { i in sync.views.first { $0.id == i }?.status }, [.notReady, .inArchive, .inArchive])
        XCTAssertEqual(sync.droneNote, ""); XCTAssertEqual(sync.lastProblem, ""); XCTAssertNil(sync.progress)
        XCTAssertGreaterThanOrEqual(changes.value, 3)
        // the next ticks: the list only -- nothing is taken or told twice
        d.calls.removeAll()
        await sync.tick(host: host, connected: true)
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(d.calls, ["list", "list"])
        // ... and the page is told once per look, not once more for every flight that is in the archive already
        let before = changes.value
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(changes.value - before, 1)
        // the third one is closed now: it alone is taken
        d.setState(third, "closed")
        d.calls.removeAll()
        await sync.tick(host: host, connected: true)
        XCTAssertFalse(d.calls.contains { $0.contains(id) || $0.contains(second) })
        assertArchivedRight(d, third)
    }

    func testG14WithoutADroneOrWithAnOlderDroneTheArchiveIsStillShown() async throws {
        let d = droneWithOneFlight()
        let archive = FlightArchive(root: root)
        _ = try await pull(archive, d, d.row(id))
        let none = NoListDrone()
        let sync = FlightsSync(api: none, archive: archive)
        await sync.tick(host: "", connected: false)
        XCTAssertEqual(none.calls, 0); XCTAssertEqual(sync.droneNote, "not connected to a drone"); XCTAssertEqual(sync.views.count, 1)
        XCTAssertEqual(sync.views.first?.status, .inArchive)
        XCTAssertEqual(sync.views.first?.onDrone, false)
        XCTAssertEqual(sync.views.first?.inArchive, true)
        for (code, text) in [(404, "older than 0.3.0"), (0, "does not answer"), (500, "refused"), (200, "could not be read")] {
            none.code = code
            await sync.tick(host: host, connected: true)
            XCTAssertTrue(sync.droneNote.contains(text), sync.droneNote)
            XCTAssertNil(sync.listing)
            XCTAssertEqual(sync.views.count, 1)
        }
        XCTAssertEqual(none.calls, 4)
        // a drone that is busy with a mission: the transfer waits, nothing is an error
        let busy = droneWithOneFlight()
        busy.busyCode = 409
        wipe()
        let sync2 = FlightsSync(api: busy, archive: FlightArchive(root: root))
        await sync2.tick(host: host, connected: true)
        XCTAssertEqual(sync2.lastProblem, "")
        XCTAssertEqual(sync2.views.map(\.status), [.onDrone])
        XCTAssertTrue(busy.told.isEmpty)
        busy.busyCode = 0                                     // the mission is over: the next tick takes it
        await sync2.tick(host: host, connected: true)
        assertArchivedRight(busy, id)
    }

    func testG14bADroneThatRefusesOrLeavesIsNotAskedForTheNextFlightInTheSameLook() async throws {
        let d = droneWithOneFlight()
        let second = "20261130-111500_e6b1_ffffffff_0008"
        d.add(second, [("program.py", bytes(10, 1))])
        d.busyCode = 409                                      // a mission started after the list was given
        let sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(d.calls, ["list", "manifest:" + id])
        XCTAssertTrue(d.told.isEmpty)
        // the same when the drone goes away in the middle of the first flight
        d.busyCode = 0
        d.failFileCallNo = d.fileCalls + 1
        d.calls.removeAll()
        await sync.tick(host: host, connected: true)
        XCTAssertTrue(d.calls.contains("manifest:" + id))
        XCTAssertFalse(d.calls.contains { $0.contains(second) })
        XCTAssertTrue(d.told.isEmpty)
        await sync.tick(host: host, connected: true)          // it is back: both are taken
        assertArchivedRight(d, id)
        assertArchivedRight(d, second)
    }

    func testG15TwoTicksAtOnceDoNotTakeAFlightTwice() async throws {
        let d = droneWithOneFlight()
        let sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        let host = self.host
        await withTaskGroup(of: Void.self) { group in
            for _ in 0..<8 { group.addTask { await sync.tick(host: host, connected: true) } }
        }
        await sync.tick(host: host, connected: true)
        assertArchivedRight(d, id)
        XCTAssertEqual(d.told.count, 1)
        let asked = fileCalls(d)
        XCTAssertEqual(Set(asked).count, asked.count)
    }

    func testG16AFlightRemovedFromTheArchiveIsNotTakenAgainAndTheDroneStillLearnsItWasTaken() async throws {
        // removed after the drone was told
        var d = droneWithOneFlight()
        var sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        await sync.tick(host: host, connected: true)
        try sync.archive.delete(id, recycler: FakeBin())
        XCTAssertTrue(sync.archive.isDeleted(id))
        d.calls.removeAll()
        await sync.tick(host: host, connected: true)
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(d.calls, ["list", "list"])             // the drone still lists it: nothing is asked of it
        XCTAssertEqual(sync.views, [])
        XCTAssertFalse(sync.archive.has(id))
        // removed before the drone was told (the link was down at the end of the transfer)
        wipe()
        d = droneWithOneFlight()
        d.receivedCode = 0
        sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        await sync.tick(host: host, connected: true)
        XCTAssertTrue(d.told.isEmpty)
        try sync.archive.delete(id, recycler: FakeBin())
        d.receivedCode = 200
        d.calls.removeAll()
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(d.calls, ["list", "received:" + id])
        XCTAssertEqual(d.told, [id + " " + sha(d.manifests[id]!)])     // the sha256 of the manifest that WAS verified
        d.calls.removeAll()
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(d.calls, ["list"])
        XCTAssertEqual(sync.views, [])
        XCTAssertTrue(FlightArchive(root: root).isDeleted(id))         // another start of the app remembers
        XCTAssertFalse(FlightArchive(root: root).isDeleted("20261130-000000_e6b1_00000000_0001"))
    }

    func testG12TheFourRequestsAsTheyGoOverTheWire() async throws {
        let local = "127.0.0.1"
        let server = try FakeBytesServer()
        let api = FlightsAPI(port: Int(server.port))
        server.handler = { _ in (200, Data("{\"flights\":[]}".utf8), "") }
        let listed = await api.list(host: local)
        XCTAssertEqual(listed, MissionReply(code: 200, json: "{\"flights\":[]}"))
        let payload = bytes(1000, 4)
        server.handler = { _ in (200, payload, "X-BB-File-Size: 123456\r\n") }
        let piece = await api.file(host: local, id: id, name: "flight.ulg", offset: 65536, length: 1000)
        XCTAssertEqual(piece.code, 200); XCTAssertEqual(piece.total, 123_456); XCTAssertEqual(sha(piece.data), sha(payload))
        let man = await api.manifest(host: local, id: id)
        XCTAssertEqual(man.code, 200); XCTAssertEqual(sha(man.data), sha(payload))
        server.handler = { _ in (409, Data("{\"error\":\"a mission is running\",\"code\":\"busy\"}".utf8), "") }
        let busy = await api.manifest(host: local, id: id)
        XCTAssertEqual(busy.code, 409); XCTAssertEqual(busy.error, "a mission is running")
        server.handler = { _ in (200, Data("{}".utf8), "") }
        let marked = await api.received(host: local, id: id, manifestSha: String(repeating: "a", count: 64))
        XCTAssertEqual(marked.code, 200)
        XCTAssertEqual(server.requests, [
            "GET /api/flights HTTP/1.1",
            "GET /api/flights/file?id=" + id + "&name=flight.ulg&offset=65536&length=1000 HTTP/1.1",
            "GET /api/flights/manifest?id=" + id + " HTTP/1.1",
            "GET /api/flights/manifest?id=" + id + " HTTP/1.1",
            "POST /api/flights/received HTTP/1.1 {\"id\":\"" + id + "\",\"manifest_sha256\":\"" + String(repeating: "a", count: 64) + "\"}",
        ])
        // no drone, no answer: code 0, never an error thrown
        let none = await api.list(host: "")
        XCTAssertEqual(none.code, 0)
        server.stop()
        let silent = await api.file(host: local, id: id, name: "x", offset: 0, length: 10)
        XCTAssertEqual(silent.code, 0)
        // a name that would change the request is sent as data, not as a part of the path
        let server2 = try FakeBytesServer()
        defer { server2.stop() }
        let api2 = FlightsAPI(port: Int(server2.port))
        _ = await api2.file(host: local, id: "a&b", name: "x y/../z?q=1#f", offset: 0, length: 10)
        XCTAssertEqual(server2.requests, ["GET /api/flights/file?id=a%26b&name=x%20y%2F..%2Fz%3Fq%3D1%23f&offset=0&length=10 HTTP/1.1"])
    }

    // MARK: - The Mac's own cases

    /// M1: during a flight (a mission of this app runs, or the vehicle is armed) the app takes nothing:
    /// it only looks at the list. After the flight the next look takes the record.
    func testM1DuringAFlightNothingIsTakenAndNothingIsWritten() async throws {
        XCTAssertTrue(FlightGate.flying(armed: true, missionActive: false))
        XCTAssertTrue(FlightGate.flying(armed: false, missionActive: true))
        XCTAssertTrue(FlightGate.flying(armed: nil, missionActive: true))
        XCTAssertTrue(FlightGate.flying(armed: true, missionActive: true))
        XCTAssertFalse(FlightGate.flying(armed: false, missionActive: false))
        XCTAssertFalse(FlightGate.flying(armed: nil, missionActive: false))     // unknown: the drone itself decides (it refuses when armed)

        let d = droneWithOneFlight()
        let sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        for (armed, mission) in [(true as Bool?, false), (false, true), (nil, true)] {
            await sync.tick(host: host, connected: true, flying: FlightGate.flying(armed: armed, missionActive: mission))
        }
        XCTAssertEqual(d.calls, ["list", "list", "list"])
        XCTAssertEqual(everythingUnderTemp(), [])
        XCTAssertTrue(d.told.isEmpty)
        XCTAssertEqual(sync.views.map(\.status), [.onDrone])
        XCTAssertEqual(sync.lastProblem, "")
        // a flight that is in the archive but not told yet: the drone is not told during a flight either
        d.receivedCode = 0
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(sync.views.map(\.status), [.inArchiveNotTold])
        d.receivedCode = 200
        d.calls.removeAll()
        await sync.tick(host: host, connected: true, flying: true)
        XCTAssertEqual(d.calls, ["list"])
        await sync.tick(host: host, connected: true, flying: FlightGate.flying(armed: false, missionActive: false))
        XCTAssertEqual(sync.views.map(\.status), [.inArchive])
        assertArchivedRight(d, id)
    }

    /// M2: the rules of a plain name, one by one (what G5 and G5b check through a whole transfer).
    func testM2PlainNames() {
        for good in ["a", "program.py", "events.jsonl", "flight.ulg", "a-b_c.d", "0", String(repeating: "a", count: 80), "COM10", "CONSOLE.txt"] {
            XCTAssertTrue(FlightRecords.validName(good), good)
        }
        for bad in ["", ".", "..", "a/b", "a\\b", "../x", "/x", ".x", "-x", "_x", "x.", "a..b", "x.part", "X.PART", "manifest.json",
                    "Manifest.Json", "CON", "con", "nul.txt", "COM1", "lpt9.log", "x y", "x:y", "x\ny", "x\0y", "é.txt",
                    String(repeating: "a", count: 81)] {
            XCTAssertFalse(FlightRecords.validName(bad), bad)
        }
        XCTAssertFalse(FlightRecords.validName(nil))
        for good in ["a", id, "A-b_9", String(repeating: "9", count: 80)] { XCTAssertTrue(FlightRecords.validId(good), good) }
        for bad in ["", "a.b", "a/b", "_a", "-a", "a b", "PRN", "aux", "COM7", String(repeating: "9", count: 81), "ä"] {
            XCTAssertFalse(FlightRecords.validId(bad), bad)
        }
        XCTAssertFalse(FlightRecords.validId(nil))
        XCTAssertTrue(FlightRecords.validSha(String(repeating: "0", count: 64)))
        for bad in [String(repeating: "0", count: 63), String(repeating: "0", count: 65), String(repeating: "A", count: 64),
                    String(repeating: "g", count: 64), ""] {
            XCTAssertFalse(FlightRecords.validSha(bad), bad)
        }
        XCTAssertEqual(FlightRecords.sha256Hex(Data("abc".utf8)), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    }

    /// M3: the words of the page.
    func testM3TheWordsOfThePage() {
        func view(_ status: FlightStatus, ok: Bool? = true, reason: String = "", duration: Double? = 42.5) -> FlightRecordView {
            FlightRecordView(id: id, status: status, onDrone: true, inArchive: false, startedWall: nil, durationS: duration, ok: ok,
                             reason: reason, totalSize: 1_572_864, ulog: true, partBytes: 0, note: "")
        }
        XCTAssertEqual([FlightStatus.notReady, .onDrone, .transferring, .inArchive, .inArchiveNotTold, .verifyError, .damaged]
                        .map(FlightArchive.statusText),
                       ["being recorded", "on the drone", "transferring", "in the archive", "in the archive (drone not told yet)",
                        "verify error", "damaged on the drone"])
        let half = FlightsSync.Progress(id: id, done: 1, total: 2)
        XCTAssertEqual(FlightsPageText.status(view(.transferring), progress: half), "transferring 50 %")
        XCTAssertEqual(FlightsPageText.status(view(.onDrone), progress: half), "on the drone 50 %")
        XCTAssertEqual(FlightsPageText.status(view(.inArchive), progress: half), "in the archive")
        XCTAssertEqual(FlightsPageText.status(view(.transferring), progress: FlightsSync.Progress(id: "other", done: 1, total: 2)), "transferring")
        XCTAssertEqual(FlightsPageText.status(view(.transferring), progress: nil), "transferring")
        XCTAssertEqual(FlightsPageText.facts(view(.inArchive)), "flight 43 s · 1.5 MB · PX4 log yes · ok")
        XCTAssertEqual(FlightsPageText.facts(view(.inArchive, ok: false, duration: nil)), "no flight time · 1.5 MB · PX4 log yes · not ok")
        XCTAssertEqual(FlightsPageText.result(view(.inArchive, ok: false, reason: "stopped by the RC")), "stopped by the RC")
        XCTAssertEqual(FlightsPageText.result(view(.notReady, ok: nil)), "…")
        XCTAssertEqual(FlightsPageText.result(view(.onDrone, ok: nil, reason: "x")), "x")
        XCTAssertEqual(FlightsPageText.droneLine(listing: nil, note: "this drone keeps no flight records (its mission server is older than 0.3.0)"),
                       "Drone: this drone keeps no flight records (its mission server is older than 0.3.0)")
        let l = FlightsListing(flights: [], freeBytes: 31_675_383_808, totalBytes: 63_350_767_616, closing: "x", warning: nil, chunkMax: 1024)
        XCTAssertEqual(FlightsPageText.droneLine(listing: l, note: ""), "Drone storage: 29.5 GB free of 59.0 GB · the last flight is being closed")
        XCTAssertEqual(FlightsPageText.droneLine(listing: FlightsListing(flights: [], freeBytes: nil, totalBytes: nil, closing: nil, warning: nil, chunkMax: 1024), note: ""),
                       "Drone storage: free space unknown")
        XCTAssertTrue(FlightsPageText.deleteQuestion(view(.inArchive)).contains("goes to the Trash"))
        XCTAssertTrue(FlightsPageText.deleteQuestion(view(.inArchive)).contains("The drone is not changed now"))
        XCTAssertTrue(FlightsPageText.deleteQuestion(view(.inArchive)).contains(id))
    }

    /// M4: a link put into the archive later does not take a file from elsewhere into the zip.
    func testM4AZipTakesOnlyPlainFilesOfTheFlight() async throws {
        let d = droneWithOneFlight()
        let a = FlightArchive(root: root)
        _ = try await pull(a, d, d.row(id))
        let outside = root + "/outside.txt"
        try Data("secret".utf8).write(to: URL(fileURLWithPath: outside))
        try fm.removeItem(atPath: root + "/" + id + "/program.py")
        try fm.createSymbolicLink(atPath: root + "/" + id + "/program.py", withDestinationPath: outside)
        XCTAssertThrowsError(try a.exportZip(id, to: root + "/out.zip"))
        XCTAssertFalse(fm.fileExists(atPath: root + "/out.zip"))
    }

    // MARK: - After the independent review of 18.12.2026 (ПРОВЕРКА_MAC_FLIGHTS.md)

    /// N1 (С1): a redirection of the drone is never followed -- nothing goes to the address it names,
    /// neither a GET nor the POST of «received»; the 3xx is a refusal, as on Windows.
    func testN1ARedirectionIsNeverFollowed() async throws {
        let local = "127.0.0.1"
        let elsewhere = try FakeBytesServer()
        defer { elsewhere.stop() }
        elsewhere.handler = { _ in (200, Data("{\"flights\":[]}".utf8), "") }
        let server = try FakeBytesServer()
        defer { server.stop() }
        let target = "Location: http://127.0.0.1:\(elsewhere.port)/api/elsewhere\r\n"
        let api = FlightsAPI(port: Int(server.port))
        for code in [301, 302, 303, 307, 308] {
            server.handler = { _ in (code, Data("{\"error\":\"moved\"}".utf8), target) }
            let listed = await api.list(host: local)
            let man = await api.manifest(host: local, id: id)
            let piece = await api.file(host: local, id: id, name: "flight.ulg", offset: 0, length: 10)
            let marked = await api.received(host: local, id: id, manifestSha: String(repeating: "a", count: 64))
            XCTAssertEqual([listed.code, man.code, piece.code, marked.code], [code, code, code, code])
        }
        XCTAssertEqual(server.requests.count, 20)
        XCTAssertEqual(elsewhere.requests, [], "a request went where the redirection pointed")
        // through the whole transfer: a refusal, nothing is written, the drone is not "told"
        server.handler = { _ in (307, Data(), target) }
        let row = FlightRow(id: id, state: "closed", startedWall: nil, endedWall: nil, durationS: nil, ok: true, reason: "",
                            totalSize: 5, files: 1, ulog: false, manifestSha: String(repeating: "a", count: 64), recovered: false)
        let a = FlightArchive(root: root)
        let r = try await a.pull(api: api, host: local, row: row, chunkMax: 65536, progress: nil)
        XCTAssertEqual(r.result, .refused)
        XCTAssertEqual(everythingUnderTemp(), [])
        let sync = FlightsSync(api: api, archive: a)
        await sync.tick(host: local, connected: true)
        XCTAssertTrue(sync.droneNote.contains("refused"), sync.droneNote)
        XCTAssertEqual(elsewhere.requests, [])
    }

    /// N2 (С2): an answer that is larger than the limit is cut where it passes the limit; the rest is not read.
    func testN2AnAnswerOverTheLimitIsCutNotReadToItsEnd() async throws {
        let local = "127.0.0.1"
        let server = try FakeBytesServer()
        defer { server.stop() }
        let api = FlightsAPI(port: Int(server.port), timeout: 30, maxReplyBytes: 1000)
        // exactly the limit is an answer; one byte more is not
        server.handler = { _ in (200, bytes(1000, 1), "") }
        let whole = await api.manifest(host: local, id: id)
        XCTAssertEqual(whole.code, 200); XCTAssertEqual(whole.data.count, 1000)
        server.handler = { _ in (200, bytes(1001, 1), "") }
        let over = await api.manifest(host: local, id: id)
        XCTAssertEqual(over.code, 0); XCTAssertTrue(over.error.contains("too large"), over.error); XCTAssertEqual(over.data.count, 0)
        // 5000 bytes at once, then 45 000 more at one byte in 0.2 s (2.5 hours): the app must not wait for them
        server.handler = { _ in (200, bytes(50_000, 2), "") }
        server.drip = (5000, 0.2)
        let started = Date()
        let cut = await api.file(host: local, id: id, name: "flight.ulg", offset: 0, length: 10)
        XCTAssertEqual(cut.code, 0)
        XCTAssertTrue(cut.error.contains("too large"), cut.error)
        XCTAssertLessThan(Date().timeIntervalSince(started), 5)
        XCTAssertEqual(FlightsAPI.defaultMaxReplyBytes, 4 * 1024 * 1024 + 64 * 1024)
    }

    /// N3 (С2): one request has its seconds IN ALL: an answer that comes by the drop is given up.
    func testN3ASlowAnswerIsGivenUpAfterTheWholeTime() async throws {
        let local = "127.0.0.1"
        let server = try FakeBytesServer()
        defer { server.stop() }
        server.handler = { _ in (200, bytes(200, 3), "") }
        server.drip = (10, 0.2)                               // 38 s for the whole answer; never 1 s without a byte
        let api = FlightsAPI(port: Int(server.port), timeout: 1.0)
        let started = Date()
        let slow = await api.manifest(host: local, id: id)
        let took = Date().timeIntervalSince(started)
        XCTAssertEqual(slow.code, 0)
        XCTAssertFalse(slow.error.contains("too large"), slow.error)
        XCTAssertGreaterThan(took, 0.8)
        XCTAssertLessThan(took, 6)
        XCTAssertEqual(FlightsAPI.defaultTimeout, 15)
        // the control: the same drops inside the time are an answer
        server.handler = { _ in (200, bytes(12, 3), "") }
        let ok = await FlightsAPI(port: Int(server.port), timeout: 10).manifest(host: local, id: id)
        XCTAssertEqual(ok.code, 200); XCTAssertEqual(ok.data, bytes(12, 3))
    }

    /// N4: a request whose connection was dropped is sent once more, exactly once; an answered one is never repeated.
    func testN4ADroppedRequestIsRepeatedExactlyOnce() async throws {
        let local = "127.0.0.1"
        let mark = String(repeating: "a", count: 64)
        // the first «received» is answered: it goes once
        let answered = try FakeBytesServer()
        defer { answered.stop() }
        answered.handler = { _ in (200, Data("{}".utf8), "") }
        let once = await FlightsAPI(port: Int(answered.port)).received(host: local, id: id, manifestSha: mark)
        XCTAssertEqual(once.code, 200)
        XCTAssertEqual(answered.requests.count, 1)
        // a refusal is an answer too: not repeated
        answered.handler = { _ in (409, Data("{}".utf8), "") }
        let refused = await FlightsAPI(port: Int(answered.port)).received(host: local, id: id, manifestSha: mark)
        XCTAssertEqual(refused.code, 409)
        XCTAssertEqual(answered.requests.count, 2)
        // the first one is dropped, the second answered
        let flaky = try FakeBytesServer()
        defer { flaky.stop() }
        let n = Counter()
        flaky.handler = { _ in n.add(); return n.value % 2 == 1 ? nil : (200, Data("{}".utf8), "") }
        let second = await FlightsAPI(port: Int(flaky.port)).received(host: local, id: id, manifestSha: mark)
        XCTAssertEqual(second.code, 200)
        XCTAssertEqual(flaky.requests.count, 2)
        // every one is dropped: two tries, then "no answer"
        let dead = try FakeBytesServer()
        defer { dead.stop() }
        dead.handler = { _ in nil }
        let none = await FlightsAPI(port: Int(dead.port)).received(host: local, id: id, manifestSha: mark)
        XCTAssertEqual(none.code, 0)
        XCTAssertEqual(dead.requests.count, 2)
    }

    /// N5: Finder's .DS_Store among the pieces is not "a file that is not in the manifest"; any other file still is.
    func testN5FindersFileAmongThePiecesDoesNotStopTheTransfer() async throws {
        let d = droneWithOneFlight()
        d.failFileCallNo = 3
        let a = FlightArchive(root: root)
        let cut = try await pull(a, d, d.row(id))
        XCTAssertEqual(cut.result, .interrupted)
        try Data("Bud1".utf8).write(to: URL(fileURLWithPath: root + "/.part/" + id + "/.DS_Store"))
        let taken = try await pull(a, d, d.row(id))
        XCTAssertEqual(taken, PullOutcome(result: .archived, note: "", droneTold: true))
        assertArchivedRight(d, id)                             // and the archive holds the files of the manifest only
        // another file among the pieces: the flight is not put into the archive
        wipe()
        let d2 = droneWithOneFlight()
        d2.failFileCallNo = 3
        let a2 = FlightArchive(root: root)
        _ = try await pull(a2, d2, d2.row(id))
        try Data("x".utf8).write(to: URL(fileURLWithPath: root + "/.part/" + id + "/stranger.txt"))
        let refused = try await pull(a2, d2, d2.row(id))
        XCTAssertEqual(refused.result, .verifyError)
        XCTAssertTrue(refused.note.contains("not in the manifest"), refused.note)
        XCTAssertFalse(a2.has(id))
    }

    /// N6: a «mission is on» of the Flight page that stayed on does not keep the records away for ever:
    /// the mission server's own fresh word ends it. Armed is a flight whatever anybody says.
    func testN6AStuckMissionFlagIsEndedByTheServersWord() {
        // (armed, missionActive, serverRunning) -> flying
        let table: [(Bool?, Bool, Bool?, Bool)] = [
            (false, true, nil, true), (false, true, true, true), (false, true, false, false),      // the stuck flag
            (nil, true, false, false), (nil, true, nil, true),
            (false, false, true, true), (nil, false, true, true),                                  // a program this app did not start
            (false, false, false, false), (false, false, nil, false), (nil, false, nil, false),   // unknown: the drone decides
            (true, false, false, true), (true, true, false, true), (true, false, nil, true),      // armed
        ]
        for (armed, mission, running, want) in table {
            XCTAssertEqual(FlightGate.flying(armed: armed, missionActive: mission, serverRunning: running), want,
                           "\(String(describing: armed)) \(mission) \(String(describing: running))")
        }
        // the word is used only while it is fresh
        XCTAssertEqual(FlightGate.runningFreshSeconds, 8.0)
        XCTAssertEqual(FlightGate.freshRunning(false, at: 100, now: 107.9), false)
        XCTAssertEqual(FlightGate.freshRunning(true, at: 100, now: 100), true)
        XCTAssertNil(FlightGate.freshRunning(false, at: 100, now: 108.1))
        XCTAssertNil(FlightGate.freshRunning(false, at: 100, now: 99))
        XCTAssertNil(FlightGate.freshRunning(nil, at: 100, now: 101))
        XCTAssertNil(FlightGate.freshRunning(false, at: nil, now: 101))
        // an old "not running" does not end the flag
        XCTAssertTrue(FlightGate.flying(armed: false, missionActive: true, serverRunning: FlightGate.freshRunning(false, at: 100, now: 120)))
        // `running` of the status: the JSON true or false only
        XCTAssertEqual(FlightGate.parseRunning(#"{"running":false,"control":{"who":"nobody","mode":""}}"#), false)
        XCTAssertEqual(FlightGate.parseRunning(#"{"running":true}"#), true)
        for bad in [nil, "", "not json", "[]", "{}", #"{"running":0}"#, #"{"running":"false"}"#, #"{"running":null}"#] as [String?] {
            XCTAssertNil(FlightGate.parseRunning(bad), bad ?? "nil")
        }
    }

    /// N7: the second line of the transfer, each rule by its own words (the sha256 check behind them is G3).
    func testN7APieceThatIsBiggerThanAskedIsRefusedAtOnce() async throws {
        let d = droneWithOneFlight()
        d.corrupt = { name, _, piece in name == "events.jsonl" ? piece + Data([1, 2, 3]) : piece }
        let a = FlightArchive(root: root)
        let r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertEqual(r.note, "the drone sent a piece of events.jsonl that does not fit its manifest")
        XCTAssertEqual(fileCalls(d).last, "file:events.jsonl:0:65536", "the transfer went on after the piece that does not fit")
        XCTAssertFalse(fm.fileExists(atPath: root + "/.part/" + id + "/events.jsonl"))
        // another total size than the manifest names
        wipe()
        let d2 = droneWithOneFlight()
        d2.totalOverride = 12345
        let r2 = try await pull(FlightArchive(root: root), d2, d2.row(id))
        XCTAssertEqual(r2.note, "the drone sent a piece of program.py that does not fit its manifest")
        XCTAssertEqual(fileCalls(d2).count, 1)
    }

    func testN8APieceFileLongerThanTheManifestIsTakenAnew() async throws {
        let d = droneWithOneFlight()
        d.failFileCallNo = 3                                   // program.py and the first piece of events.jsonl are there
        let a = FlightArchive(root: root)
        _ = try await pull(a, d, d.row(id))
        let path = root + "/.part/" + id + "/program.py"
        try (fm.contents(atPath: path)! + Data("garbage that makes the file longer than the manifest says".utf8)).write(to: URL(fileURLWithPath: path))
        d.calls.removeAll()
        let r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .archived, r.note)            // in this same go, not after a verify error
        XCTAssertTrue(d.calls.contains("file:program.py:0:13"))
        assertArchivedRight(d, id)
    }

    func testN9APieceFileThatChangedUnderTheTransferEndsIt() async throws {
        let d = droneWithOneFlight()
        let path = root + "/.part/" + id + "/flight.ulg"
        d.onFile = { name, offset, _ in
            guard name == "flight.ulg", offset == 65536, let h = FileHandle(forWritingAtPath: path) else { return }
            h.seekToEndOfFile()
            h.write(Data([9, 9, 9]))                           // somebody else writes into the piece file
            h.closeFile()
        }
        let a = FlightArchive(root: root)
        let r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertEqual(r.note, "a piece file changed under the transfer")
        XCTAssertFalse(fm.fileExists(atPath: path))
        XCTAssertFalse(a.has(id))
        XCTAssertEqual(fileCalls(d).last, "file:flight.ulg:65536:65536")
        d.onFile = nil
        let again = try await pull(a, d, d.row(id))
        XCTAssertEqual(again.result, .archived)
        assertArchivedRight(d, id)
    }

    func testN10ANameThatLeavesItsFolderIsNeverAPath() throws {
        let base = "/tmp/bb_archive"
        XCTAssertEqual(try FlightArchive.inside(base, "program.py"), base + "/program.py")
        XCTAssertEqual(try FlightArchive.inside(base, id + ".told"), base + "/" + id + ".told")
        for bad in ["", ".", "..", "../x", "a/b", "/etc/passwd", "a/../../x", "x/", "/"] {
            XCTAssertThrowsError(try FlightArchive.inside(base, bad), bad) { XCTAssertEqual($0 as? FlightArchiveError, .leavesItsFolder) }
        }
    }

    /// N11: a folder with the flight's name but without a manifest lies in the archive: said in words,
    /// and what lies there is left alone.
    func testN11AFolderWithoutAManifestInTheWay() async throws {
        let d = droneWithOneFlight()
        try fm.createDirectory(atPath: root + "/" + id, withIntermediateDirectories: true)
        try Data("mine".utf8).write(to: URL(fileURLWithPath: root + "/" + id + "/notes.txt"))
        let a = FlightArchive(root: root)
        let r = try await pull(a, d, d.row(id))
        XCTAssertEqual(r.result, .verifyError)
        XCTAssertEqual(r.note, "a folder of this flight without a manifest is already in the archive")
        XCTAssertFalse(a.has(id))
        XCTAssertTrue(d.told.isEmpty)
        XCTAssertEqual(fm.contents(atPath: root + "/" + id + "/notes.txt"), Data("mine".utf8))
        XCTAssertEqual(try fm.contentsOfDirectory(atPath: root + "/" + id), ["notes.txt"])
    }

    /// N12: a transfer that was stopped (a takeoff, Disconnect) leaves no old percent on the page and goes on later.
    func testN12AStoppedTransferLeavesNoPercentAndGoesOnLater() async throws {
        let d = droneWithOneFlight()
        d.onFile = { _, _, number in
            if number == 2 { withUnsafeCurrentTask { $0?.cancel() } }      // in the middle: one file is still to come
        }
        let sync = FlightsSync(api: d, archive: FlightArchive(root: root))
        let changes = Counter()
        sync.onChanged = { changes.add() }
        let host = self.host
        await Task { await sync.tick(host: host, connected: true) }.value
        XCTAssertEqual(d.fileCalls, 2)
        XCTAssertNil(sync.progress)
        XCTAssertEqual(sync.lastProblem, "")
        XCTAssertFalse(sync.archive.has(id))
        XCTAssertGreaterThan(sync.archive.partBytes(id), 0)
        XCTAssertGreaterThanOrEqual(changes.value, 2)
        d.onFile = nil
        await sync.tick(host: host, connected: true)
        assertArchivedRight(d, id)
        XCTAssertEqual(Set(fileCalls(d)).count, fileCalls(d).count, "a piece that had arrived was asked for again")
    }

    /// N13: the zip takes the manifest and the folder of the flight only when they are a plain file and a plain folder.
    func testN13AZipDoesNotFollowALinkedManifestOrFolder() async throws {
        let d = droneWithOneFlight()
        let a = FlightArchive(root: root)
        _ = try await pull(a, d, d.row(id))
        let folder = root + "/" + id
        try fm.moveItem(atPath: folder + "/manifest.json", toPath: root + "/manifest_elsewhere.json")
        try fm.createSymbolicLink(atPath: folder + "/manifest.json", withDestinationPath: root + "/manifest_elsewhere.json")
        XCTAssertThrowsError(try a.exportZip(id, to: root + "/out.zip"))
        XCTAssertFalse(fm.fileExists(atPath: root + "/out.zip"))
        try fm.removeItem(atPath: folder + "/manifest.json")
        try fm.moveItem(atPath: root + "/manifest_elsewhere.json", toPath: folder + "/manifest.json")
        try a.exportZip(id, to: root + "/out.zip")             // the control: put back, the zip is made
        try fm.removeItem(atPath: root + "/out.zip")
        try fm.moveItem(atPath: folder, toPath: root + "/folder_elsewhere")
        try fm.createSymbolicLink(atPath: folder, withDestinationPath: root + "/folder_elsewhere")
        XCTAssertThrowsError(try a.exportZip(id, to: root + "/out.zip"))
        XCTAssertFalse(fm.fileExists(atPath: root + "/out.zip"))
    }
}

/// The real thing end to end, without a drone: the app's own code (FlightsAPI, FlightsSync,
/// FlightArchive) against the REAL mission server 0.3.0 running with its fake drone, over HTTP.
/// The files in the archive are compared with the files in the server's own run folders, read
/// straight from its disk -- not through the code under test. Runs only when
/// BB_FLIGHTS_LIVE="host:port|folder of its runs" names such a server.
final class FlightRecordsLiveTests: XCTestCase {
    func testL1TheAppTakesTheFlightsOfARealMissionServerAndTheyMatchItsDisk() async throws {
        guard let live = ProcessInfo.processInfo.environment["BB_FLIGHTS_LIVE"], !live.isEmpty else {
            throw XCTSkip("needs a running bb_mission 0.3.0 with flights: set BB_FLIGHTS_LIVE=host:port|runs folder")
        }
        let parts = live.split(separator: "|", maxSplits: 1).map(String.init)
        let hostPort = parts[0].split(separator: ":").map(String.init)
        let (host, port, droneRuns) = (hostPort[0], try XCTUnwrap(Int(hostPort[1])), parts[1])
        let fm = FileManager.default
        let root = NSTemporaryDirectory() + "bbgcs_live_" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
        defer { try? fm.removeItem(atPath: root) }
        let sync = FlightsSync(api: FlightsAPI(port: port), archive: FlightArchive(root: root))
        await sync.tick(host: host, connected: true)
        XCTAssertEqual(sync.droneNote, "")
        XCTAssertEqual(sync.lastProblem, "")
        let listing = try XCTUnwrap(sync.listing)
        XCTAssertGreaterThanOrEqual(listing.flights.count, 3, "the server has fewer than 3 flights")
        XCTAssertTrue(sync.views.allSatisfy { $0.status == .inArchive })
        var total: Int64 = 0
        for row in listing.flights {
            let mine = root + "/" + row.id, theirs = droneRuns + "/" + row.id
            XCTAssertEqual(fm.contents(atPath: mine + "/manifest.json"), fm.contents(atPath: theirs + "/manifest.json"))
            let names = try fm.contentsOfDirectory(atPath: mine).filter { $0 != "manifest.json" }.sorted()
            let drone = try fm.contentsOfDirectory(atPath: theirs)
                .filter { !["manifest.json", "manifest.sha256", "STATE", "received.json"].contains($0) }.sorted()
            XCTAssertEqual(names, drone)
            for n in names {
                let a = try XCTUnwrap(fm.contents(atPath: mine + "/" + n)), b = try XCTUnwrap(fm.contents(atPath: theirs + "/" + n))
                XCTAssertEqual(sha(a), sha(b), n)
                total += Int64(a.count)
            }
            // the drone was told, and it wrote that down
            XCTAssertEqual(try String(contentsOfFile: theirs + "/STATE", encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines), "received")
            XCTAssertTrue(fm.fileExists(atPath: theirs + "/received.json"))
        }
        XCTAssertGreaterThan(total, 3_000_000, "the PX4 log of the fake card was not among the files")
        XCTAssertTrue(listing.flights.contains { $0.ulog })
        // again: the list only
        await sync.tick(host: host, connected: true)
        XCTAssertTrue(sync.views.allSatisfy { $0.status == .inArchive })
        XCTAssertEqual(sync.listing?.flights.allSatisfy { $0.state == "received" }, true)
        // a zip of the flight with the log
        let big = try XCTUnwrap(listing.flights.first { $0.ulog }).id
        try sync.archive.exportZip(big, to: root + "/one.zip")
        XCTAssertTrue(fm.fileExists(atPath: root + "/one.zip"))
    }
}

/// A tiny HTTP server on 127.0.0.1 that answers with bytes and a header, as bb_mission 0.3.0 does:
/// one request per connection. `requests`: the first line of each, and its body after a space.
private final class FakeBytesServer {
    private let queue = DispatchQueue(label: "fake.flights")
    private let listener: NWListener
    private var _requests: [String] = []
    private var _handler: (String) -> (Int, Data, String)? = { _ in (404, Data(), "") }
    private var _drip: (first: Int, interval: TimeInterval)?
    private(set) var port: UInt16 = 0

    var requests: [String] { queue.sync { _requests } }
    /// nil: the connection is dropped without an answer.
    var handler: (String) -> (Int, Data, String)? {
        get { queue.sync { _handler } }
        set { queue.sync { _handler = newValue } }
    }
    /// The body comes slowly: `first` bytes with the head, then one byte every `interval` seconds.
    var drip: (first: Int, interval: TimeInterval)? {
        get { queue.sync { _drip } }
        set { queue.sync { _drip = newValue } }
    }

    init() throws {
        let params = NWParameters.tcp
        params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any)
        listener = try NWListener(using: params)
        let ready = DispatchSemaphore(value: 0)
        listener.stateUpdateHandler = { if case .ready = $0 { ready.signal() } }
        listener.newConnectionHandler = { [weak self] connection in
            guard let self = self else { connection.cancel(); return }
            connection.start(queue: self.queue)
            self.read(connection, Data())
        }
        listener.start(queue: queue)
        guard ready.wait(timeout: .now() + 3) == .success, let p = listener.port?.rawValue else {
            throw NSError(domain: "FakeBytesServer", code: 1)
        }
        port = p
    }

    func stop() { listener.cancel() }

    private func read(_ connection: NWConnection, _ soFar: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, error in
            guard let self = self else { connection.cancel(); return }
            var buffer = soFar
            if let data = data { buffer.append(data) }
            if let (first, body) = Self.parse(buffer) {
                self._requests.append(first + (body.isEmpty ? "" : " " + body))
                guard let (code, payload, extra) = self._handler(first) else { connection.cancel(); return }
                var reply = Data("HTTP/1.1 \(code) X\r\nContent-Length: \(payload.count)\r\n\(extra)Connection: close\r\n\r\n".utf8)
                if let drip = self._drip {
                    reply.append(payload.prefix(drip.first))
                    connection.send(content: reply, completion: .contentProcessed { _ in })
                    self.dripOut(connection, Data(payload.dropFirst(drip.first)), drip.interval)
                    return
                }
                reply.append(payload)
                connection.send(content: reply, completion: .contentProcessed { _ in connection.cancel() })
            } else if isComplete || error != nil {
                connection.cancel()
            } else {
                self.read(connection, buffer)
            }
        }
    }

    private func dripOut(_ connection: NWConnection, _ rest: Data, _ interval: TimeInterval) {
        guard let byte = rest.first else { connection.cancel(); return }
        queue.asyncAfter(deadline: .now() + interval) { [weak self] in
            connection.send(content: Data([byte]), completion: .contentProcessed { error in
                if error != nil { connection.cancel(); return }
                self?.dripOut(connection, Data(rest.dropFirst()), interval)
            })
        }
    }

    /// The first line and the whole body (Content-Length) once both are in the buffer.
    private static func parse(_ buffer: Data) -> (String, String)? {
        guard let split = buffer.range(of: Data("\r\n\r\n".utf8)) else { return nil }
        let lines = String(decoding: buffer[buffer.startIndex..<split.lowerBound], as: UTF8.self).components(separatedBy: "\r\n")
        var length = 0
        for line in lines.dropFirst() {
            let parts = line.split(separator: ":", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
            if parts.count == 2, parts[0].lowercased() == "content-length" { length = Int(parts[1]) ?? 0 }
        }
        guard buffer.endIndex - split.upperBound >= length else { return nil }
        return (lines.first ?? "", String(decoding: buffer[split.upperBound..<(split.upperBound + length)], as: UTF8.self))
    }
}
