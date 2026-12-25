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

import XCTest
@testable import GCSApp

/// GCS 1.5.0, the owner's words (30.11.2026): "in app it will be said that rc controller is operating".
/// The same cases as RcControlTests.cs of the Windows app:
///   R1  the banner from the telemetry alone: armed in a manual mode -- at once, whatever the server says
///   R2  no banner: not armed, armed unknown (without the server's word), OFFBOARD, the program's own landing
///   R3  an automatic mode is "not the program" only on the mission server's FRESH word "pilot" for that mode
///   R4  the telemetry is lost: the server's fresh word alone makes the banner
///   R5  the words: the banner, the refusal of a takeoff, the note next to STOP FLIGHT
///   R6  the server's `control` is read strictly; a broken or older reply is "no word"
///   R7  the note next to STOP FLIGHT never covers a Stop or a takeoff message, and goes away with the RC
///   R8  the reply to a Stop: with the RC in control it says that only the program was stopped
///   R9  through the real telemetry store: a pilot's mode switch on an armed drone gives the banner
/// Mac only:
///   R10 «Take off?» is not asked while the RC is operating (TakeoffGate), after the older reasons
final class RcControlTests: XCTestCase {
    private let now = 1000.0
    private func server(_ who: String, _ mode: String, manual: Bool = false, age: Double = 1.0) -> ServerControl {
        ServerControl(who: who, mode: mode, manual: manual, at: now - age)
    }

    func testR1ArmedInAManualModeIsTheRcAtOnce() {
        for mode in ["POSCTL", "ALTCTL", "STABILIZED", "ACRO", "MANUAL", "RATTITUDE", " posctl "] {
            let servers: [ServerControl?] = [nil, server("program", "OFFBOARD"), server("nobody", ""), server("unknown", "")]
            for s in servers {
                let rc = RcControl.now(armed: true, mode: mode, server: s, now: now)
                XCTAssertNotNil(rc, mode)
                XCTAssertEqual(rc?.manual, true, mode)
                XCTAssertEqual(rc?.mode, mode.trimmingCharacters(in: .whitespaces).uppercased())
            }
        }
    }

    func testR2NoBannerWhenTheProgramOrNobodyFlies() {
        XCTAssertNil(RcControl.now(armed: false, mode: "POSCTL", server: nil, now: now))                       // not armed: nobody flies
        XCTAssertNil(RcControl.now(armed: false, mode: "POSCTL", server: server("pilot", "POSCTL", manual: true), now: now))   // the telemetry is fresher
        XCTAssertNil(RcControl.now(armed: nil, mode: "POSCTL", server: nil, now: now))                         // armed unknown, no word
        XCTAssertNil(RcControl.now(armed: true, mode: "OFFBOARD", server: nil, now: now))
        XCTAssertNil(RcControl.now(armed: true, mode: "OFFBOARD", server: server("pilot", "POSCTL", manual: true), now: now))  // an old word about another mode
        XCTAssertNil(RcControl.now(armed: true, mode: "OFFBOARD", server: server("pilot", "OFFBOARD"), now: now))      // a word that cannot be true
        XCTAssertNil(RcControl.now(armed: true, mode: "AUTO.LAND", server: nil, now: now))                     // an older server: cannot tell
        XCTAssertNil(RcControl.now(armed: true, mode: "AUTO.LAND", server: server("program", "AUTO.LAND"), now: now))  // the program's own landing
        XCTAssertNil(RcControl.now(armed: true, mode: "", server: server("pilot", "", manual: false), now: now))        // no mode at all
        XCTAssertNil(RcControl.now(armed: true, mode: nil, server: nil, now: now))
    }

    func testR3AnAutomaticModeNeedsTheServersFreshWord() {
        XCTAssertEqual(RcControl.now(armed: true, mode: "AUTO.LAND", server: server("pilot", "AUTO.LAND"), now: now),
                       RcOperating(mode: "AUTO.LAND", manual: false))
        XCTAssertEqual(RcControl.now(armed: true, mode: "AUTO.RTL", server: server("pilot", "AUTO.RTL"), now: now),
                       RcOperating(mode: "AUTO.RTL", manual: false))
        // the word is about another mode, too old, or from the future: not used
        XCTAssertNil(RcControl.now(armed: true, mode: "AUTO.LAND", server: server("pilot", "AUTO.RTL"), now: now))
        XCTAssertNil(RcControl.now(armed: true, mode: "AUTO.LAND",
                                   server: server("pilot", "AUTO.LAND", age: RcControl.serverFreshSeconds + 0.1), now: now))
        XCTAssertNotNil(RcControl.now(armed: true, mode: "AUTO.LAND",
                                      server: server("pilot", "AUTO.LAND", age: RcControl.serverFreshSeconds - 0.1), now: now))
        XCTAssertNil(RcControl.now(armed: true, mode: "AUTO.LAND", server: server("pilot", "AUTO.LAND", age: -5), now: now))
        XCTAssertEqual(RcControl.serverFreshSeconds, 8.0)
    }

    func testR4WithoutTelemetryTheServersFreshWordIsEnough() {
        XCTAssertEqual(RcControl.now(armed: nil, mode: nil, server: server("pilot", "POSCTL", manual: true), now: now),
                       RcOperating(mode: "POSCTL", manual: true))
        XCTAssertEqual(RcControl.now(armed: nil, mode: "OFFBOARD", server: server("pilot", "posctl"), now: now),
                       RcOperating(mode: "POSCTL", manual: true))
        XCTAssertEqual(RcControl.now(armed: nil, mode: nil, server: server("pilot", "AUTO.LAND"), now: now),
                       RcOperating(mode: "AUTO.LAND", manual: false))
        XCTAssertNil(RcControl.now(armed: nil, mode: nil, server: server("pilot", "POSCTL", manual: true, age: 60), now: now))
        XCTAssertNil(RcControl.now(armed: nil, mode: nil, server: server("program", "OFFBOARD"), now: now))
        XCTAssertNil(RcControl.now(armed: nil, mode: nil, server: server("pilot", ""), now: now))
    }

    func testR5TheWords() {
        let pilot = RcOperating(mode: "POSCTL", manual: true)
        XCTAssertTrue(pilot.banner.hasPrefix("RC controller is operating — the pilot has control (mode POSCTL)."))
        XCTAssertTrue(pilot.banner.contains("do not command the drone"))
        XCTAssertEqual(pilot.takeoffRefusal, "the RC controller is operating — the pilot has control (mode POSCTL): no takeoff from the app")
        let failsafe = RcOperating(mode: "AUTO.RTL", manual: false)
        XCTAssertTrue(failsafe.banner.hasPrefix("The flight program is not in control (mode AUTO.RTL): the RC controller or a failsafe"))
        XCTAssertTrue(failsafe.banner.contains("do not command the drone"))
        XCTAssertTrue(failsafe.takeoffRefusal.contains("AUTO.RTL"))
        XCTAssertTrue(failsafe.takeoffRefusal.contains("no takeoff from the app"))
        XCTAssertTrue(pilot.stopNote.contains("STOP only ends the program"))
        XCTAssertTrue(pilot.stopNote.contains("does not land the drone"))
    }

    func testR6TheServersControlIsReadStrictly() {
        XCTAssertEqual(RcControl.parseControl(#"{"running":false,"control":{"who":"pilot","mode":"POSCTL","manual":true}}"#, now: now),
                       ServerControl(who: "pilot", mode: "POSCTL", manual: true, at: now))
        XCTAssertEqual(RcControl.parseControl(#"{"control":{"who":"program","mode":"AUTO.LAND","landing":true}}"#, now: now),
                       ServerControl(who: "program", mode: "AUTO.LAND", manual: false, at: now))
        XCTAssertEqual(RcControl.parseControl(#"{"control":{"who":"unknown","mode":""}}"#, now: now),
                       ServerControl(who: "unknown", mode: "", manual: false, at: now))
        let bad: [String?] = [
            nil, "", "not json", "[]", "{}", #"{"control":null}"#, #"{"control":"pilot"}"#, #"{"control":{}}"#,
            #"{"control":{"who":7}}"#, #"{"control":{"who":"somebody","mode":"POSCTL"}}"#,
            #"{"control":{"who":"pilot","mode":""# + String(repeating: "X", count: 41) + #""}}"#,
        ]
        for b in bad { XCTAssertNil(RcControl.parseControl(b, now: now), b ?? "nil") }
        // 40 letters is still a mode
        XCTAssertNotNil(RcControl.parseControl(#"{"control":{"who":"pilot","mode":""# + String(repeating: "X", count: 40) + #""}}"#, now: now))
        // "manual" must be the JSON true; anything else is not manual
        XCTAssertEqual(RcControl.parseControl(#"{"control":{"who":"pilot","mode":"POSCTL","manual":"true"}}"#, now: now)?.manual, false)
        XCTAssertEqual(RcControl.parseControl(#"{"control":{"who":"pilot","mode":"POSCTL","manual":1}}"#, now: now)?.manual, false)
        // a server older than 0.3.0 (bb_mission 0.2.0 has `fcu` but no `control`)
        XCTAssertNil(RcControl.parseControl(#"{"running":false,"fcu":{"armed":true,"mode":"POSCTL"}}"#, now: now))
    }

    func testR7TheNoteNextToStopFlight() {
        let rc = RcOperating(mode: "POSCTL", manual: true)
        XCTAssertEqual(RcControl.stopNoteNow(current: "", rc: rc, missionActive: false), rc.stopNote)
        XCTAssertEqual(RcControl.stopNoteNow(current: RcControl.programRunningNote, rc: rc, missionActive: true), rc.stopNote)
        XCTAssertEqual(RcControl.stopNoteNow(current: rc.stopNote, rc: rc, missionActive: true), rc.stopNote)
        // a message about a Stop or a takeoff stays
        for busy in ["sending STOP…", "STOP sent 10:00:00", "takeoff sent, waiting for the drone…",
                     "STOP did not reach the drone: use the RC (CH8)"] {
            XCTAssertEqual(RcControl.stopNoteNow(current: busy, rc: rc, missionActive: true), busy)
            XCTAssertEqual(RcControl.stopNoteNow(current: busy, rc: nil, missionActive: true), busy)
        }
        // the RC is no longer operating: its note goes, nothing else is touched
        XCTAssertEqual(RcControl.stopNoteNow(current: rc.stopNote, rc: nil, missionActive: false), "")
        XCTAssertEqual(RcControl.stopNoteNow(current: rc.stopNote, rc: nil, missionActive: true), RcControl.programRunningNote)
        XCTAssertEqual(RcControl.stopNoteNow(current: "", rc: nil, missionActive: true), "")
        XCTAssertEqual(RcOperating(mode: "AUTO.RTL", manual: false).stopNote, rc.stopNote)    // one note for both kinds
        XCTAssertEqual(RcControl.programRunningNote, "flight program running")               // the words FlightView.swift puts there
    }

    func testR8TheReplyToAStop() {
        XCTAssertEqual(RcControl.stopResult(code: 200, json: #"{"result":"stopping: landing"}"#, time: "10:00:00"), "STOP sent 10:00:00")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: #"{"result":"nothing to stop"}"#, time: "10:00:00"), "STOP sent 10:00:00")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: #"{"result":"stopping the program: …","pilot":"POSCTL"}"#, time: "10:00:00"),
                       "STOP sent 10:00:00: RC has control (mode POSCTL) — the program is stopped, the drone is not commanded")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: #"{"pilot":7}"#, time: "10:00:00"), "STOP sent 10:00:00")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: #"{"pilot":""}"#, time: "10:00:00"), "STOP sent 10:00:00")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: #"{"pilot":""# + String(repeating: "X", count: 41) + #""}"#, time: "10:00:00"),
                       "STOP sent 10:00:00")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: "not json", time: "10:00:00"), "STOP sent 10:00:00")
        XCTAssertEqual(RcControl.stopResult(code: 200, json: nil, time: "10:00:00"), "STOP sent 10:00:00")
        for code in [0, 403, 500] {
            XCTAssertEqual(RcControl.stopResult(code: code, json: #"{"pilot":"POSCTL"}"#, time: "10:00:00"),
                           "STOP did not reach the drone: use the RC (CH8)")
        }
    }

    func testR9ThroughTheTelemetryStore() {
        let t0 = Date(timeIntervalSince1970: 3_000_000)
        func at(_ s: Double) -> Date { t0.addingTimeInterval(s) }
        let t = TelemetryStore()
        t.playAlert = {}
        func state(armed: Bool, mode: String, _ time: Double) {
            t.ingest(topic: "/mavros/state", msg: ["connected": true, "armed": armed, "mode": mode], now: at(time))
        }
        t.socketOpened(host: "10.0.0.7", now: at(100.0))
        state(armed: true, mode: "OFFBOARD", 100.5)
        XCTAssertNil(RcControl.now(armed: t.armed, mode: t.mode, server: nil, now: 100.5))
        state(armed: true, mode: "POSCTL", 101.5)             // the pilot moved the mode switch
        XCTAssertEqual(RcControl.now(armed: t.armed, mode: t.mode, server: nil, now: 101.5), RcOperating(mode: "POSCTL", manual: true))
        XCTAssertEqual(t.owner, .pilot)
        state(armed: false, mode: "POSCTL", 102.5)            // landed and disarmed
        XCTAssertNil(RcControl.now(armed: t.armed, mode: t.mode, server: nil, now: 102.5))
        state(armed: true, mode: "POSCTL", 103.0)
        t.refreshLink(now: at(120.0))                          // the state went stale: armed is unknown
        XCTAssertNil(t.armed)
        XCTAssertNil(RcControl.now(armed: t.armed, mode: t.mode, server: nil, now: 120.0))
        XCTAssertNotNil(RcControl.now(armed: t.armed, mode: t.mode,
                                      server: ServerControl(who: "pilot", mode: "POSCTL", manual: true, at: 119.0), now: 120.0))
    }

    func testR10NoTakeoffIsAskedWhileTheRcIsOperating() {
        func why(connected: Bool = true, shown: Bool = true, identity: Bool = false, window: Bool = false, rc: RcOperating? = nil) -> String? {
            TakeoffGate.whyNot(connectedToThisDrone: connected, sectionShown: shown, identityQuestionOpen: identity,
                               takeoffWindowOpen: window, rc: rc)
        }
        XCTAssertNil(why())
        let pilot = RcOperating(mode: "POSCTL", manual: true)
        let failsafe = RcOperating(mode: "AUTO.RTL", manual: false)
        XCTAssertEqual(why(rc: pilot), pilot.takeoffRefusal)
        XCTAssertEqual(why(rc: failsafe), failsafe.takeoffRefusal)
        // through the telemetry rule: armed in POSCTL -> refused; the program's OFFBOARD -> asked
        XCTAssertNotNil(why(rc: RcControl.now(armed: true, mode: "POSCTL", server: nil, now: now)))
        XCTAssertNil(why(rc: RcControl.now(armed: true, mode: "OFFBOARD", server: nil, now: now)))
        XCTAssertNil(why(rc: RcControl.now(armed: false, mode: "POSCTL", server: nil, now: now)))
        // the older reasons of 1.4.2 come first, with their words
        XCTAssertEqual(why(connected: false, rc: pilot), "the app is no longer connected to this drone: no takeoff")
        XCTAssertEqual(why(shown: false, rc: pilot), "the Flight section is not shown now: open it and check the program again")
        XCTAssertEqual(why(identity: true, rc: pilot),
                       "the app is asking whether this is the right drone: answer in its window and check the program again")
        XCTAssertEqual(why(window: true, rc: pilot), "the “Take off?” window is already open")
    }
}

/// The two sides together, without a drone: the app's own code (MissionAPI, RcControl) against the REAL
/// mission server 0.3.0 (`work/live_server.py PORT DIR rc`: its fake flight controller is armed in
/// POSCTL -- a pilot flies by the RC). Runs only when BB_RC_LIVE=host:port names such a server.
final class RcControlLiveTests: XCTestCase {
    @MainActor
    func testL2TheAppReadsWhoFliesFromARealMissionServerAndItsStopReply() async throws {
        guard let live = ProcessInfo.processInfo.environment["BB_RC_LIVE"], !live.isEmpty else {
            throw XCTSkip("needs a running bb_mission 0.3.0 with a pilot at the RC: set BB_RC_LIVE=host:port")
        }
        let parts = live.split(separator: ":").map(String.init)
        let (host, port) = (parts[0], try XCTUnwrap(Int(parts[1])))
        let api = MissionAPI(port: port)
        let status = await api.status(host: host, since: Int64(Int32.max))
        XCTAssertEqual(status.code, 200)
        let word = RcControl.parseControl(status.json, now: 50.0)
        XCTAssertEqual(word, ServerControl(who: "pilot", mode: "POSCTL", manual: true, at: 50.0))
        // the app has no telemetry here (no rosbridge): the server's word alone makes the banner
        let rc = RcControl.now(armed: nil, mode: nil, server: word, now: 51.0)
        XCTAssertEqual(rc, RcOperating(mode: "POSCTL", manual: true))
        XCTAssertEqual(rc?.banner.hasPrefix("RC controller is operating — the pilot has control (mode POSCTL)."), true)
        // STOP FLIGHT: the server answers that the pilot has control; the note next to the button says so
        let stop = await api.stop(host: host)
        XCTAssertEqual(stop.code, 200)
        XCTAssertEqual(RcControl.stopResult(code: stop.code, json: stop.json, time: "10:00:00"),
                       "STOP sent 10:00:00: RC has control (mode POSCTL) — the program is stopped, the drone is not commanded")
    }
}
