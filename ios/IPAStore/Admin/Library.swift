import SwiftUI
import UniformTypeIdentifiers

/// Every app the store has, published or not.
struct LibraryView: View {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var query = ""
    @State private var picking = false
    @State private var uploading = false
    @State private var confirming: Confirmation?

    var body: some View {
        let all = (admin.apps ?? []).filter { a in query.isEmpty || [a.name, a.bundleId].contains { $0.localizedCaseInsensitiveContains(query) } }
        let todo = all.filter { NextStep($0).isActionable }, rest = all.filter { !NextStep($0).isActionable }
        List {
            if uploading { HStack(spacing: 12) { ProgressView(); Text("Uploading. Keep the app open.") } }
            if !todo.isEmpty { Section("To Do") { ForEach(todo) { AdminAppRow(app: $0) } } }
            if !rest.isEmpty { Section(todo.isEmpty ? "" : "Everything Else") { ForEach(rest) { AdminAppRow(app: $0) } } }
        }
        .overlay {
            if admin.apps != nil, all.isEmpty, !uploading {
                if query.isEmpty {
                    ContentUnavailableView("No Apps", systemImage: "shippingbox", description: Text("Add a source, or upload an .ipa file."))
                } else { ContentUnavailableView.search(text: query) }
            }
        }
        .navigationTitle("Library")
        .searchable(text: $query, prompt: "Name or bundle ID")
        .toolbar {
            Menu("Actions", systemImage: "ellipsis.circle") {
                Button("Upload .ipa", systemImage: "square.and.arrow.up") { picking = true }.disabled(uploading)
                Button("Re-sign All Apps", systemImage: "signature") { confirming = .resignAll(model, admin) }
            }
        }
        .fileImporter(isPresented: $picking, allowedContentTypes: [UTType(filenameExtension: "ipa") ?? .data]) { result in
            Task {
                uploading = true
                await model.act { try await admin.upload(try result.get()) }
                uploading = false
            }
        }
        .adminLoading(admin.apps != nil, polls: true) { try await admin.load({ try await $0.loadApps() }, { try await $0.loadSources() }) }
        .confirmation($confirming)
    }
}

extension Confirmation {
    @MainActor static func resignAll(_ model: AppModel, _ admin: AdminModel) -> Confirmation {
        Confirmation(title: "Re-sign every published app?",
                     message: "Do this after the provisioning profile on the server was replaced. People have to delete and reinstall apps that no longer open.",
                     action: "Re-sign", destructive: false) { await model.act { try await admin.resignAll() } }
    }
}

struct AdminAppRow: View {
    let app: AdminApp

    var body: some View {
        let versions = VersionOrder.newestFirst(app.versions)
        let live = versions.first { $0.status == .published }
        HStack(spacing: 14) {
            NavigationLink(value: Route.adminApp(app.id)) {
                HStack(spacing: 14) {
                    AppIcon(name: app.name, path: app.iconUrl, size: 48)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(app.name).font(.headline).lineLimit(1)
                        Text([versions.first.map { "Newest \($0.version)" }, live.map { "live \($0.version)" } ?? "not published",
                              app.installs.flatMap { $0.devices > 0 ? "on \($0.devices) device\($0.devices == 1 ? "" : "s")" : nil }].compactMap { $0 }.joined(separator: " · "))
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                }
            }
            NextStepButton(app: app, short: true)
        }
        .accessibilityIdentifier("library-\(app.bundleId)")
    }
}

struct NextStepButton: View {
    let app: AdminApp
    var short = false
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin

    var body: some View {
        let step = NextStep(app)
        switch step {
        case .sign(let v): button("Sign", v, step)
        case .retry(let v): button("Retry", v, step)
        case .publish(let v): button("Publish", v, step)
        case .busy(let v): StatusBadge(v.status)
        case .live, .none: if !short, case .live(let v) = step { StatusBadge("\(v.version) is live", .green) }
        }
    }

    private func button(_ verb: String, _ v: AppVersion, _ step: NextStep) -> some View {
        AsyncButton(short ? verb : "\(verb) \(v.version)") { await model.act { try await admin.run(step, for: app) } }
            .buttonStyle(.borderedProminent).buttonBorderShape(.capsule).controlSize(short ? .small : .regular).fixedSize()
    }
}

struct AdminAppView: View {
    let appId: Int
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var prompt: TextPrompt?
    @State private var confirming: Confirmation?

    var body: some View {
        let app = admin.apps?.first { $0.id == appId }
        List {
            if let app {
                let versions = VersionOrder.newestFirst(app.versions)
                Section {
                    HStack(spacing: 16) {
                        AppIcon(name: app.name, path: app.iconUrl, size: 72)
                        VStack(alignment: .leading, spacing: 8) {
                            Text(app.name).font(.title3.bold())
                            NextStepButton(app: app)
                            if let hint = hint(app) { Text(hint).font(.caption).foregroundStyle(.secondary) }
                        }
                    }
                    .padding(.vertical, 6)
                    if let error = versions.first?.error { Label(error, systemImage: "xmark.octagon.fill").font(.subheadline).foregroundStyle(.red) }
                    if app.resignNeeded {
                        Label("A signed version still has the old bundle ID. Sign it again, or re-sign all apps.", systemImage: "exclamationmark.triangle.fill")
                            .font(.subheadline).foregroundStyle(.orange)
                    }
                }
                if let count = app.installs { InstalledOnSection(appId: app.id, count: count, live: versions.first { $0.status == .published }?.id) }
                settings(app)
                Section("Versions") {
                    ForEach(versions) { v in
                        VersionRow(version: v, publishAgain: v.id != versions.first?.id || v.status == .unpublished ? step(v) : nil,
                                   run: { step in await model.act { try await admin.run(step, for: app) } },
                                   unpublish: { confirming = unpublish(v, of: app) })
                    }
                }
            }
        }
        .overlay { if admin.apps != nil, app == nil { ContentUnavailableView("App Not Found", systemImage: "questionmark.app") } }
        .navigationTitle(app?.name ?? "").navigationBarTitleDisplayMode(.inline)
        .adminLoading(admin.apps != nil, polls: true) { try await admin.load({ try await $0.loadApps() }, { try await $0.loadSources() }) }
        .textPrompt($prompt)
        .confirmation($confirming)
    }

    /// Going back to an older version: sign one that was unpublished, then publish it.
    private func step(_ v: AppVersion) -> NextStep? {
        switch v.status {
        case .unpublished: .sign(v)
        case .signed: .publish(v)
        default: nil
        }
    }

    private func unpublish(_ v: AppVersion, of app: AdminApp) -> Confirmation {
        Confirmation(title: "Unpublish \(v.version)?",
                     message: (v.status == .published ? "\(app.name) leaves the store until you publish a version again. " : "Install links for it stop working. ")
                        + "Copies on devices stay. The signed file is deleted; you can sign it again later.",
                     action: "Unpublish") { await model.act { try await admin.unpublish(v, of: app) } }
    }

    private func hint(_ app: AdminApp) -> String? {
        switch NextStep(app) {
        case .sign: "Downloads it if needed and signs it for every approved device."
        case .retry: "The last attempt failed."
        case .publish: app.versions.first { $0.status == .published }.map { "Replaces \($0.version) for everyone." } ?? "Makes the app installable."
        case .busy, .live, .none: nil
        }
    }

    private func settings(_ app: AdminApp) -> some View {
        Section {
            Picker("Category", selection: Binding { app.categoryOverride ? app.category : nil } set: { c in
                save(app, ["category": c.map { .string($0.rawValue) } ?? .null])
            }) {
                Text(app.sourceCategory.map { "From source (\($0.label))" } ?? "None").tag(Category?.none)
                ForEach(Category.known) { Text($0.label).tag(Category?.some($0)) }
            }
            field("App Store conflict", app.replacesApp ?? "None") {
                prompt = TextPrompt(title: "App Store Conflict", message: "The App Store app with the same bundle ID. People are told to delete it before installing.",
                                    placeholder: "App name", initial: app.replacesApp ?? "") { save(app, ["replaces_app": JSONValue(orNull: $0)]) }
            }
            field("Sign as", app.signingBundleId ?? app.bundleId) {
                prompt = TextPrompt(title: "Bundle ID Override", message: "Signs the app under its own ID, so it installs next to the App Store version. "
                    + "Sign-in links, push and iCloud tied to the original ID stop working. Empty uses \(app.bundleId).",
                                    placeholder: app.bundleId, initial: app.signingBundleId ?? "", keyboard: .URL) { text in
                    if let problem = BundleID.problem(text) { model.show(APIError.offline(problem)); return }
                    save(app, ["signing_bundle_id": JSONValue(orNull: text)])
                }
            }
        } header: { Text("Settings") } footer: {
            Text("From \(sources(app)).")
        }
    }

    private func field(_ name: String, _ value: String, edit: @escaping () -> Void) -> some View {
        Button(action: edit) { LabeledContent(name, value: value).contentShape(.rect) }.buttonStyle(.plain).accessibilityHint("Edits this setting")
    }

    private func save(_ app: AdminApp, _ changes: [String: JSONValue]) {
        Task { await model.act { try await admin.update(app, changes); return nil } }
    }

    private func sources(_ app: AdminApp) -> String {
        app.sourceIds.map { id in id.map { i in admin.sources?.first { $0.id == i }?.name ?? "source \(i)" } ?? "manual uploads" }.joined(separator: ", ")
    }
}

/// How many devices have the app, and which of those with app sync. The others are only counted: the store goes by what it
/// delivered to them.
private struct InstalledOnSection: View {
    let appId: Int
    let count: InstallCount
    let live: Int?
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var installs: AppInstalls?

    var body: some View {
        let rest = count.devices - count.synced
        Section {
            LabeledContent("Devices", value: "\(count.devices)")
            ForEach(installs?.on ?? []) { d in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(d.deviceName.isEmpty ? "Unnamed device" : d.deviceName).font(.headline)
                        Text("\(d.owner) · synced \(d.lastSyncAt.full)").font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    StatusBadge(d.version ?? "Older version", d.isLive ? .green : .orange)
                        .accessibilityLabel("\(d.version ?? "Older version"), \(d.isLive ? "current" : "not current")")
                }
            }
        } header: { Text("Installed On") } footer: {
            if rest > 0 {
                Text("\(rest) \(rest == 1 ? "device has" : "devices have") no app sync and \(rest == 1 ? "is" : "are") only counted, going by what the store delivered.")
            }
        }
        .task(id: "\(count.devices)/\(count.synced)/\(live ?? 0)") {
            guard count.synced > 0 else { installs = nil; return }
            do { installs = try await admin.installs(of: appId) } catch { model.show(error) }
        }
    }
}

private struct VersionRow: View {
    let version: AppVersion
    let publishAgain: NextStep?
    let run: (NextStep) async -> Void
    let unpublish: () -> Void

    var body: some View {
        DisclosureGroup {
            VStack(alignment: .leading, spacing: 8) {
                if let e = version.error { Text(e).foregroundStyle(.red) }
                Text(version.notes.flatMap { $0.isEmpty ? nil : $0 } ?? "No release notes.")
                if let s = version.signedAt { Text("Signed \(s.full)").foregroundStyle(.secondary) }
                if let step = publishAgain {
                    AsyncButton(step == .sign(version) ? "Sign Again" : "Publish") { await run(step) }.buttonStyle(.bordered)
                }
                if version.status == .published || version.status == .superseded {
                    Button("Unpublish", role: .destructive, action: unpublish).buttonStyle(.bordered)
                }
            }
            .font(.subheadline).textSelection(.enabled)
        } label: {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(version.buildVersion.map { "\(version.version) (\($0))" } ?? version.version).font(.headline)
                    Text([(version.releasedAt ?? version.createdAt)?.short, version.size?.fileSize].compactMap { $0 }.joined(separator: " · "))
                        .font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                if version.uploaded == true { StatusBadge("Uploaded", .gray) }
                StatusBadge(version.status)
            }
        }
    }
}
