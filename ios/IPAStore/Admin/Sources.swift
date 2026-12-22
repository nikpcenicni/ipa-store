import SwiftUI

struct SourcesView: View {
    @Environment(AdminModel.self) private var admin
    @State private var adding = false

    var body: some View {
        List(admin.sources ?? []) { s in
            NavigationLink(value: Route.source(s.id)) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(s.name).font(.headline)
                    Text(s.kind == .github ? "GitHub releases" : "AltStore source").font(.subheadline).foregroundStyle(.secondary)
                    if s.syncError != nil {
                        Label("The last sync failed", systemImage: "exclamationmark.triangle.fill").font(.caption).foregroundStyle(.red)
                    } else {
                        Text(s.lastSyncedAt.map { "Synced \($0.full)" } ?? "Never synced").font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .overlay {
            if admin.sources?.isEmpty == true {
                ContentUnavailableView("No Sources", systemImage: "folder", description: Text("Add an AltStore source or a GitHub repository."))
            }
        }
        .navigationTitle("Sources")
        .toolbar { Button("Add Source", systemImage: "plus") { adding = true } }
        .adminLoading(admin.sources != nil) { try await admin.load({ try await $0.loadSources() }, { try await $0.loadApps() }) }
        .sheet(isPresented: $adding) { AddSourceSheet() }
    }
}

struct SourceView: View {
    let sourceId: Int
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @Environment(\.dismiss) private var dismiss
    @State private var confirming: Confirmation?
    @State private var saving = false

    var body: some View {
        let source = admin.sources?.first { $0.id == sourceId }
        List {
            if let s = source {
                Section {
                    LabeledContent("Address") { Text(s.url).font(.subheadline).textSelection(.enabled).multilineTextAlignment(.trailing) }
                    if let p = s.assetPattern { LabeledContent("Files", value: p + (s.includePrereleases ? ", with pre-releases" : "")) }
                    LabeledContent("Last sync", value: s.lastSyncedAt?.full ?? "Never")
                    if let next = s.nextAutoSyncAt { LabeledContent("Next automatic sync", value: next.full) }
                    if let e = s.syncError { Label(e, systemImage: "xmark.octagon.fill").font(.subheadline).foregroundStyle(.red) }
                    AsyncButton("Sync Now") { await model.act { try await admin.sync(s) } }
                }
                Section {
                    Toggle("Sign new versions", isOn: toggle(s, "auto_sign", s.autoSign))
                    Toggle("Publish them once signed", isOn: toggle(s, "auto_publish", s.autoPublish)).disabled(!s.autoSign)
                } header: { Text("Automation") } footer: {
                    Text("After each sync, the newest new version of each app is signed. With publishing on, it goes live for everyone. Only do this for sources you trust.")
                }
                .disabled(saving)
                let apps = (admin.apps ?? []).filter { $0.sourceIds.contains(s.id) || $0.id == s.appId }
                Section("Apps") {
                    ForEach(apps) { AdminAppRow(app: $0) }
                    if apps.isEmpty { Text("No apps yet. Sync to fetch them.").foregroundStyle(.secondary) }
                }
                Section {
                    Button("Delete Source", role: .destructive) {
                        confirming = Confirmation(title: "Delete \(s.name)?", message: "Its apps and versions stay in the library.", action: "Delete") {
                            if await model.act({ try await admin.delete(s); return nil }) { dismiss() }
                        }
                    }
                }
            }
        }
        .overlay { if admin.sources != nil, source == nil { ContentUnavailableView("Source Not Found", systemImage: "folder.badge.questionmark") } }
        .navigationTitle(source?.name ?? "").navigationBarTitleDisplayMode(.inline)
        .adminLoading(admin.sources != nil, polls: true) { try await admin.load({ try await $0.loadSources() }, { try await $0.loadApps() }) }
        .confirmation($confirming)
    }

    private func toggle(_ s: Source, _ key: String, _ value: Bool) -> Binding<Bool> {
        Binding { value } set: { on in
            saving = true
            Task {
                await model.act { try await admin.update(s, [key: .bool(on)]); return nil }
                saving = false
            }
        }
    }
}

private struct AddSourceSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @Environment(\.dismiss) private var dismiss
    @State private var kind = SourceKind.altstore
    @State private var url = ""
    @State private var name = ""
    @State private var pattern = "*.ipa"
    @State private var prereleases = false
    @State private var autoSign = false
    @State private var autoPublish = false
    @State private var preview: GithubPreview?
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("Kind", selection: $kind) {
                        Text("AltStore").tag(SourceKind.altstore)
                        Text("GitHub").tag(SourceKind.github)
                    }
                    .pickerStyle(.segmented)
                    TextField(kind == .github ? "owner/repo" : "https://example.com/source.json", text: $url)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Name (optional)", text: $name)
                } footer: {
                    Text(error ?? "The server only fetches from hosts in SOURCE_ALLOWED_HOSTS. Only add apps you may redistribute.")
                        .foregroundStyle(error == nil ? Color.secondary : .red)
                }
                if kind == .github {
                    Section {
                        LabeledContent("Files") {
                            TextField("*.ipa", text: $pattern).multilineTextAlignment(.trailing).textInputAutocapitalization(.never).autocorrectionDisabled()
                        }
                        Toggle("Include pre-releases", isOn: $prereleases)
                        AsyncButton("Check Releases") {
                            await run { preview = try await admin.preview(url, pattern: pattern, prereleases: prereleases) }
                        }
                        .disabled(blank)
                        if let p = preview {
                            Text("\(p.matching) of \(p.releases) releases have a matching file.").foregroundStyle(p.matching == 0 ? .red : .secondary)
                            ForEach(p.items) { LabeledContent($0.version, value: $0.asset).font(.subheadline) }
                        }
                    }
                }
                Section("Automation") {
                    Toggle("Sign new versions", isOn: $autoSign)
                    Toggle("Publish them once signed", isOn: $autoPublish).disabled(!autoSign)
                }
            }
            .onChange(of: autoSign) { if !autoSign { autoPublish = false } }
            .onChange(of: url + pattern + "\(prereleases)") { preview = nil }
            .navigationTitle("Add Source").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { AsyncButton("Add") { await add() }.disabled(blank) }
            }
        }
    }

    private var blank: Bool { url.trimmingCharacters(in: .whitespaces).isEmpty }

    private func run(_ work: () async throws -> Void) async {
        do { try await work(); error = nil } catch is CancellationError {
        } catch APIError.adminSignInExpired { dismiss(); admin.lock()
        } catch { self.error = error.localizedDescription }
    }

    private func add() async {
        await run {
            var body: [String: JSONValue] = ["kind": .string(kind.rawValue), "url": .string(url.trimmingCharacters(in: .whitespaces)),
                                             "name": .string(name.trimmingCharacters(in: .whitespaces)), "auto_sign": .bool(autoSign), "auto_publish": .bool(autoPublish)]
            if kind == .github {
                body["asset_pattern"] = .string(pattern)
                body["include_prereleases"] = .bool(prereleases)
            }
            let s = try await admin.add(body)
            dismiss()
            await model.act { try await admin.sync(s) }
        }
    }
}
