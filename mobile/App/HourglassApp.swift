import SwiftUI
import ReplayKit
import CryptoKit
import UIKit

struct BroadcastControl: UIViewRepresentable {
    func makeUIView(context: Context) -> RPSystemBroadcastPickerView {
        let picker = RPSystemBroadcastPickerView(frame: CGRect(x: 0, y: 0, width: 52, height: 52))
        picker.preferredExtension = (Bundle.main.bundleIdentifier ?? "") + ".broadcast"
        picker.showsMicrophoneButton = false
        return picker
    }
    func updateUIView(_ view: RPSystemBroadcastPickerView, context: Context) {}
}

struct Entry: Identifiable {
    let id: URL
    let time: Date
}

@main
struct HourglassApp: App {
    var body: some Scene { WindowGroup { JournalView() } }
}

struct JournalView: View {
    @Environment(\.scenePhase) private var phase
    @State private var access: ReviewGuard?
    @State private var key: Curve25519.KeyAgreement.PrivateKey?
    @State private var password = ""
    @State private var confirmation = ""
    @State private var existing = false
    @State private var message = ""
    @State private var entries: [Entry] = []
    @State private var takingPhoto = false
    @State private var selection: Entry?

    var body: some View {
        NavigationStack {
            List {
                if access == nil || phase != .active {
                    Text("Journal locked")
                } else if key == nil {
                    Section(existing ? "Unlock journal" : "Create your local journal") {
                        SecureField("Passphrase", text: $password)
                        if !existing { SecureField("Confirm passphrase", text: $confirmation) }
                        Button(existing ? "Unlock" : "Create journal", action: authenticate)
                    }
                } else {
                    Section("Screen journal") {
                        HStack { Text("Start or stop a system broadcast"); Spacer(); BroadcastControl().frame(width: 52,height: 52) }
                        Text("Switch to the app you want to journal. Hourglass samples the screen every five minutes, or ten in Low Power Mode.").font(.footnote)
                        if UIImagePickerController.isSourceTypeAvailable(.camera) {
                            Button("Add camera evidence") { takingPhoto = true }
                        }
                        Button("Refresh history", action: refresh)
                        Button("Lock journal", action: lock)
                    }
                    if entries.isEmpty { Text("Your first saved observation will appear here.") }
                    ForEach(hours, id: \.self) { hour in
                        Section(hour.formatted(date: .abbreviated, time: .shortened) + " · \(groups[hour]?.count ?? 0) observations") {
                            ForEach(groups[hour] ?? []) { entry in
                                Button(entry.time.formatted(date: .omitted,time: .standard)) { selection = entry }
                            }
                        }
                    }
                }
                if !message.isEmpty { Text(message).foregroundStyle(.secondary) }
            }
            .navigationTitle("Hourglass")
            .fullScreenCover(isPresented: $takingPhoto) {
                CameraPhoto { image in
                    takingPhoto = false
                    guard key != nil, phase == .active, let image else { return }
                    do {
                        guard let png = image.pngData() else { throw JournalError.invalid }
                        let recipient = try Curve25519.KeyAgreement.PublicKey(rawRepresentation: Journal.header().recipient)
                        try Journal.append(Observation(time: Date(), png: png, source: "Camera"), recipient: recipient)
                        refresh()
                    } catch { message = "Camera photo could not be saved." }
                }
            }
            .sheet(item: $selection) { entry in
                if let key, phase == .active { Evidence(entry: entry, key: key) }
            }
        }
        .onAppear { activate() }
        .onChange(of: phase) { _, value in
            if value == .active { activate() } else { lock(); if value == .background { access = nil } }
        }
    }
    private var groups: [Date:[Entry]] {
        Dictionary(grouping: entries) { Calendar.current.dateInterval(of: .hour, for: $0.time)?.start ?? $0.time }
    }
    private var hours: [Date] { groups.keys.sorted(by: >) }

    private func activate() {
        guard phase == .active else { return }
        if access == nil { access = ReviewGuard(exclusive: true) }
        if access == nil { message = "Waiting for the current frame to finish."; DispatchQueue.main.asyncAfter(deadline: .now()+0.5) { activate() }; return }
        do { existing = try FileManager.default.fileExists(atPath: Journal.headerURL().path); message = "" }
        catch { message = "Local storage unavailable. Check App Group signing." }
    }
    private func lock() { takingPhoto = false; key = nil; entries = []; selection = nil; password = ""; confirmation = ""; message = "" }
    private func authenticate() {
        guard access != nil, phase == .active else { return }
        if !existing && (password.count < 12 || password != confirmation) {
            message = "Enter a matching passphrase of at least 12 characters."; return
        }
        do {
            key = try existing ? Journal.unlock(password) : Journal.create(password)
            existing = true; password = ""; confirmation = ""; refresh()
        } catch { password = ""; confirmation = ""; message = "Could not unlock or create this journal." }
    }
    private func refresh() {
        do {
            let urls = try FileManager.default.contentsOfDirectory(at: Journal.directory(),
                          includingPropertiesForKeys: [.creationDateKey])
            entries = try urls.filter { $0.pathExtension == "entry" }.map { url in
                guard let time = try url.resourceValues(forKeys: [.creationDateKey]).creationDate else { throw JournalError.invalid }
                return Entry(id: url,time: time)
            }.sorted { $0.time > $1.time }
            message = ""
        } catch { message = "Could not load the journal." }
    }
}

struct Evidence: View {
    let entry: Entry
    let key: Curve25519.KeyAgreement.PrivateKey
    @State private var photo: UIImage?
    @State private var time: Date?
    @State private var source = "Screen"
    @State private var actual = false
    @State private var error = false
    var body: some View {
        VStack {
            if let time { Text(source + " · " + time.formatted(date: .complete, time: .standard)) }
            if let photo {
                Toggle("Full resolution", isOn: $actual).padding(.horizontal)
                if actual {
                    ScrollView([.horizontal,.vertical]) { Image(uiImage: photo).fixedSize() }
                } else { Image(uiImage: photo).resizable().scaledToFit() }
            } else { Text(error ? "Unable to authenticate or decode this entry." : "Opening…") }
        }.padding().onAppear {
            do {
                let event = try Journal.read(entry.id,key: key)
                guard let image = UIImage(data: event.png) else { throw JournalError.invalid }
                photo = image; time = event.time; source = event.source ?? "Screen"
            } catch { self.error = true }
        }
    }
}
