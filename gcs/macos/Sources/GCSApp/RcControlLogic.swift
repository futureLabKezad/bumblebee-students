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

/// What the drone's mission server says about who flies (`control` of its status, bb_mission 0.3.0):
/// who = "unknown" | "nobody" | "program" | "pilot". An older server has no such field (nil here).
/// `at`: the app's own monotonic clock when the word was read.
struct ServerControl: Equatable {
    var who: String
    var mode: String
    var manual: Bool
    var at: Double
}

/// The RC controller (the pilot) or a failsafe of the flight controller flies the armed drone -- not
/// the flight program. Shown as a banner over every section; the app then starts no takeoff, and its
/// STOP only ends the program on the drone (the drone's broker commands nothing either).
/// The same rules and the same words as RcControl.cs of the Windows app.
struct RcOperating: Equatable {
    var mode: String
    var manual: Bool

    /// The banner. The owner's words (30.11.2026): "RC controller is operating".
    var banner: String {
        manual
            ? "RC controller is operating — the pilot has control (mode \(mode)). The app and the flight program do not command the drone."
            : "The flight program is not in control (mode \(mode)): the RC controller or a failsafe of the flight controller. "
              + "The app and the flight program do not command the drone."
    }

    /// Why no takeoff can be asked for now (the Flight page shows these words).
    var takeoffRefusal: String {
        manual
            ? "the RC controller is operating — the pilot has control (mode \(mode)): no takeoff from the app"
            : "the flight controller is in \(mode), not started by the flight program (RC controller or failsafe): no takeoff from the app"
    }

    /// Next to STOP FLIGHT: what the button does now. It stays there -- a program may still run.
    var stopNote: String { "RC has control: STOP only ends the program, it does not land the drone" }
}

/// GCS 1.5.0: who flies -- from the telemetry (armed, PX4 mode) and the mission server's word.
enum RcControl {
    /// The mission server's word is used this long after it was read.
    static let serverFreshSeconds = 8.0

    private static func norm(_ mode: String?) -> String {
        (mode ?? "").trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
    }

    /// Only a switch of the RC gives these modes (the same list as bb_mission 0.3.0).
    static func isManual(_ mode: String?) -> Bool {
        ["MANUAL", "ACRO", "ALTCTL", "POSCTL", "STABILIZED", "RATTITUDE"].contains(norm(mode))
    }

    /// nil = no banner. From the telemetry alone: armed (a fresh state of a connected flight controller)
    /// in a manual mode -- at once, with no question to the drone. An automatic mode (AUTO.LAND, AUTO.RTL…)
    /// is the program's own landing or a failsafe: only the mission server can tell, and only its fresh
    /// word "pilot" makes the banner. With the armed state unknown here (the link to the telemetry is
    /// lost) the server's fresh word alone is enough.
    static func now(armed: Bool?, mode: String?, server: ServerControl?, now: Double) -> RcOperating? {
        var fresh: ServerControl?
        if let s = server, now - s.at >= 0, now - s.at <= serverFreshSeconds { fresh = s }
        let m = norm(mode)
        if armed == true {
            if isManual(m) { return RcOperating(mode: m, manual: true) }
            if m == "OFFBOARD" { return nil }
            // the server looked at the same flight controller: its word counts for the mode it names
            if let f = fresh, f.who == "pilot", norm(f.mode) == m, !m.isEmpty { return RcOperating(mode: m, manual: false) }
            return nil
        }
        if armed == nil, let f = fresh, f.who == "pilot", !norm(f.mode).isEmpty {
            return RcOperating(mode: norm(f.mode), manual: isManual(f.mode))
        }
        return nil
    }

    static let programRunningNote = "flight program running"

    /// The words next to STOP FLIGHT when who flies changes. While the RC is operating they say what the
    /// button does now -- but never over a message about a Stop or a takeoff that is on its way or was just
    /// answered. When the RC is no longer operating, its note goes away (back to "flight program running"
    /// if one is).
    static func stopNoteNow(current: String, rc: RcOperating?, missionActive: Bool) -> String {
        let mine = RcOperating(mode: "", manual: true).stopNote
        if let rc = rc { return current.isEmpty || current == programRunningNote ? rc.stopNote : current }
        return current == mine ? (missionActive ? programRunningNote : "") : current
    }

    /// `control` of a status reply of the mission server; nil for an older server or a broken reply.
    static func parseControl(_ statusJson: String?, now: Double) -> ServerControl? {
        guard let text = statusJson, !text.isEmpty,
              let root = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [String: Any],
              let c = root["control"] as? [String: Any],
              let who = c["who"] as? String,
              ["unknown", "nobody", "program", "pilot"].contains(who) else { return nil }
        let mode = c["mode"] as? String ?? ""
        if mode.utf16.count > 40 { return nil }
        return ServerControl(who: who, mode: mode, manual: JSONKind.isTrue(c["manual"]), at: now)
    }

    /// What to show next to STOP FLIGHT after the drone answered a Stop. The server of 0.3.0 names the
    /// pilot's mode when the Stop only ended the program; else the usual "STOP sent".
    static func stopResult(code: Int, json: String?, time: String) -> String {
        if code != 200 { return "STOP did not reach the drone: use the RC (CH8)" }
        var mode = ""
        if let root = (try? JSONSerialization.jsonObject(with: Data((json ?? "").utf8))) as? [String: Any],
           let p = root["pilot"] as? String {
            mode = p.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return !mode.isEmpty && mode.utf16.count <= 40
            ? "STOP sent \(time): RC has control (mode \(mode)) — the program is stopped, the drone is not commanded"
            : "STOP sent " + time
    }
}

/// Why «Take off?» cannot be asked now, or nil. The words go to the Flight page. The last line is
/// 1.5.0: the pilot (or a failsafe) flies the drone -- no takeoff is asked for, before and after the
/// question.
enum TakeoffGate {
    static func whyNot(connectedToThisDrone: Bool, sectionShown: Bool, identityQuestionOpen: Bool,
                       takeoffWindowOpen: Bool, rc: RcOperating?) -> String? {
        if !connectedToThisDrone { return "the app is no longer connected to this drone: no takeoff" }
        if !sectionShown { return "the Flight section is not shown now: open it and check the program again" }
        if identityQuestionOpen {
            return "the app is asking whether this is the right drone: answer in its window and check the program again"
        }
        if takeoffWindowOpen { return "the “Take off?” window is already open" }
        if let rc = rc { return rc.takeoffRefusal }
        return nil
    }
}

/// The app's own clock for "how old is the server's word": seconds since the Mac started, never set back.
enum MonoClock {
    static var now: Double { ProcessInfo.processInfo.systemUptime }
}

/// JSON values as JSONSerialization gives them: a Bool and a number are both NSNumber there.
enum JSONKind {
    static func isBool(_ v: Any?) -> Bool {
        guard let n = v as? NSNumber else { return false }
        return CFGetTypeID(n) == CFBooleanGetTypeID()
    }

    static func isTrue(_ v: Any?) -> Bool { isBool(v) && (v as? Bool) == true }

    /// A finite JSON number (never true/false).
    static func number(_ v: Any?) -> Double? {
        guard let n = v as? NSNumber, !isBool(n) else { return nil }
        let d = n.doubleValue
        return d.isFinite ? d : nil
    }

    static func string(_ v: Any?) -> String { v as? String ?? "" }
}
