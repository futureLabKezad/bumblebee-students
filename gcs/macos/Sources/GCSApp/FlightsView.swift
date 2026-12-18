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

import AppKit
import SwiftUI

/// «Flights» of one connection: FlightsSync (the logic, FlightRecordsLogic.swift) and what the page
/// shows of it. The look every few seconds also reads the mission server's word on who flies
/// (`control` of its status) for the "RC controller is operating" banner. Nothing here changes the drone.
@MainActor
final class FlightRecordsModel: ObservableObject {
    /// ~/Documents/BumblebeeGCS/Flights/<flight ID>
    static var archiveRoot: String {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Documents")
        return docs.appendingPathComponent("BumblebeeGCS").appendingPathComponent("Flights").path
    }

    let sync = FlightsSync(api: FlightsAPI(), archive: FlightArchive(root: FlightRecordsModel.archiveRoot))
    @Published private(set) var shown = FlightsSync.Shown()
    /// The mission server's word on who flies; nil for a server older than 0.3.0 or no answer.
    @Published private(set) var serverControl: ServerControl?
    /// The page's own line: a zip was saved, a flight went to the Trash, something failed. It goes away by itself.
    @Published private(set) var message: (text: String, kind: StatusBanner.Kind)?
    private var messageNo = 0
    private static let messageSeconds: UInt64 = 10

    /// `running` of the mission server's status and when it was read (MonoClock); nil: unknown.
    private var serverRunning: Bool?
    private var serverRunningAt: Double?

    /// A flight is on, as far as the app knows (FlightGate): nothing is taken then.
    func flying(armed: Bool?, missionActive: Bool) -> Bool {
        FlightGate.flying(armed: armed, missionActive: missionActive,
                          serverRunning: FlightGate.freshRunning(serverRunning, at: serverRunningAt, now: MonoClock.now))
    }

    private func say(_ text: String, _ kind: StatusBanner.Kind) {
        messageNo += 1
        let no = messageNo
        message = (text, kind)
        Task { [weak self] in
            try? await Task.sleep(nanoseconds: Self.messageSeconds * 1_000_000_000)
            if let self = self, self.messageNo == no { self.message = nil }
        }
    }

    private let mission = MissionAPI()
    private let bin = TrashBin()
    private var host = ""
    private var looking: Task<Void, Never>?
    private var lookingNow = false
    private var askingWhoFlies = false
    private var stopped = false

    init() {
        sync.onChanged = { [weak self] in
            Task { @MainActor in self?.refresh() }
        }
    }

    private func refresh() {
        let now = sync.shown
        if now != shown { shown = now }
    }

    /// One look at the drone's flight records, off the main thread (files are written and hashed there).
    /// `flying`: a mission is on or the vehicle is armed -- nothing is taken, and a transfer that is
    /// on its way stops at its next piece (it goes on after the flight from that byte).
    func look(host: String, connected: Bool, flying: Bool) {
        stopped = false
        if host != self.host { self.host = host; serverControl = nil; serverRunning = nil; serverRunningAt = nil }
        if flying { looking?.cancel() }
        if !lookingNow {
            lookingNow = true
            let sync = self.sync
            let done: @MainActor @Sendable () -> Void = { [weak self] in self?.lookingNow = false }
            looking = Task.detached {
                await sync.tick(host: host, connected: connected, flying: flying)
                await done()
            }
        }
        if connected { Task { await askWhoFlies(host) } }
    }

    /// The shell is gone (Disconnect): a transfer on its way stops at its next piece.
    func stop() {
        stopped = true
        looking?.cancel()
        serverControl = nil
        serverRunning = nil
        serverRunningAt = nil
    }

    /// The mission server's word on who flies (`control` of its status; a server older than 0.3.0 has
    /// none). Events are not asked for (since = max): a small reply.
    private func askWhoFlies(_ host: String) async {
        if askingWhoFlies { return }             // one at a time: a drone that does not answer must not fill the connections
        askingWhoFlies = true
        defer { askingWhoFlies = false }
        let reply = await mission.status(host: host, since: Int64(Int32.max))
        if stopped || host != self.host { return }
        serverControl = reply.code == 200 ? RcControl.parseControl(reply.json, now: MonoClock.now) : nil
        serverRunning = reply.code == 200 ? FlightGate.parseRunning(reply.json) : nil
        serverRunningAt = serverRunning == nil ? nil : MonoClock.now
    }

    func showArchive() {
        let sync = self.sync
        Task.detached { sync.showArchive() }
    }

    func openArchive() {
        let url = URL(fileURLWithPath: sync.archive.root)
        do {
            try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
            NSWorkspace.shared.open(url)
        } catch {
            say("The archive folder cannot be opened: " + error.localizedDescription, .error)
        }
    }

    func saveZip(_ v: FlightRecordView) {
        let archive = sync.archive
        let folder = archive.root + "/_zip"
        let path = folder + "/" + v.id + ".zip"
        Task {
            let failure: String? = await Task.detached {
                do {
                    try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
                    try archive.exportZip(v.id, to: path)
                    return nil
                } catch { return error.localizedDescription }
            }.value
            if let failure = failure {
                say("The zip was not saved: " + failure, .error)
            } else {
                say("Saved: " + path, .success)
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
            }
        }
    }

    /// After the person said «Delete»: the flight's folder on this Mac goes to the Trash.
    func delete(_ v: FlightRecordView) {
        do {
            try sync.archive.delete(v.id, recycler: bin)
            say("Moved to the Trash: " + v.id, .info)
        } catch {
            say("The flight was not deleted: " + error.localizedDescription, .error)
        }
        showArchive()
    }
}

/// «Flights»: the records of the flights. The drone records every flight by itself; the app takes
/// each record after the flight, checks it and keeps it in the archive on this Mac. Here: the list,
/// where each flight is (on the drone / transferring / in the archive), a zip of a flight, and
/// removing a flight from the archive (to the Trash, after a question). Nothing here changes the drone.
struct FlightsView: View {
    @ObservedObject var model: FlightRecordsModel
    @State private var asking: FlightRecordView?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.s4) {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: Theme.s1) {
                        Text("Flights").font(Theme.title).foregroundStyle(Theme.text)
                        Text(FlightsPageText.droneLine(listing: model.shown.listing, note: model.shown.droneNote))
                            .font(Theme.body).foregroundStyle(Theme.muted)
                        Text(FlightsPageText.archiveLine(root: model.sync.archive.root))
                            .font(Theme.label).foregroundStyle(Theme.muted).textSelection(.enabled)
                    }
                    Spacer(minLength: Theme.s3)
                    Button("Open the archive folder") { model.openArchive() }.buttonStyle(GhostButtonStyle())
                }
                if let warning = model.shown.listing?.warning {
                    StatusBanner(text: warning, kind: .caution)
                } else if !model.shown.lastProblem.isEmpty {
                    StatusBanner(text: model.shown.lastProblem, kind: .error)
                } else if let m = model.message {
                    StatusBanner(text: m.text, kind: m.kind)
                }
                Panel(title: "Flight records", icon: Section.flights.icon) {
                    if model.shown.views.isEmpty {
                        Text(FlightsPageText.empty).font(Theme.body).foregroundStyle(Theme.muted)
                    } else {
                        VStack(spacing: 0) {
                            ForEach(model.shown.views) { v in row(v) }
                        }
                    }
                }
            }
            .padding(Theme.s5)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onAppear { model.showArchive() }
        .alert(FlightsPageText.deleteTitle, isPresented: Binding(get: { asking != nil }, set: { if !$0 { asking = nil } }),
               presenting: asking) { v in
            Button("Cancel", role: .cancel) {}                // the default: Return does not delete
            Button("Delete", role: .destructive) { model.delete(v) }
        } message: { v in
            Text(FlightsPageText.deleteQuestion(v))
        }
    }

    private func statusColor(_ s: FlightStatus) -> Color {
        switch s {
        case .inArchive, .inArchiveNotTold: return Theme.ok
        case .transferring: return Theme.accent2
        case .verifyError, .damaged: return Theme.danger
        default: return Theme.muted
        }
    }

    private func row(_ v: FlightRecordView) -> some View {
        VStack(spacing: 0) {
            HStack(alignment: .center, spacing: Theme.s3) {
                VStack(alignment: .leading, spacing: Theme.s0) {
                    Text(FlightArchive.when(v.startedWall, id: v.id)).font(Theme.bodyStrong).foregroundStyle(Theme.text)
                    Text(FlightsPageText.facts(v)).font(Theme.label).foregroundStyle(v.ok == false ? Theme.warn : Theme.muted)
                    Text(v.id).font(Theme.monoSmall).foregroundStyle(Theme.muted).textSelection(.enabled)
                }
                Spacer(minLength: Theme.s3)
                Text(FlightsPageText.status(v, progress: model.shown.progress))
                    .font(Theme.bodyMed).foregroundStyle(statusColor(v.status))
                Button("Save zip") { model.saveZip(v) }.buttonStyle(GhostButtonStyle()).disabled(!v.inArchive)
                Button("Delete…") { asking = v }.buttonStyle(GhostButtonStyle()).disabled(!v.inArchive)
            }
            .padding(.vertical, Theme.s2)
            Rectangle().fill(Theme.hairline).frame(height: 1)
        }
    }
}
