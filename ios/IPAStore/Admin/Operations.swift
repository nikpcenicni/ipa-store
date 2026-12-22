import SwiftUI

struct AdminReportsView: View {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var showResolved = false
    @State private var prompt: TextPrompt?

    var body: some View {
        let list = (admin.reports ?? []).filter { showResolved || $0.status == .open }
        List(list) { r in
            VStack(alignment: .leading, spacing: 10) {
                ReportRow(report: r)
                if r.status == .open {
                    Button("Resolve") {
                        prompt = TextPrompt(title: "Resolve Report #\(r.id)", message: "The reporter sees your note.", placeholder: "Note (optional)", action: "Resolve") { note in
                            await model.act { try await admin.resolve(r, note: note); return nil }
                        }
                    }
                    .buttonStyle(.bordered)
                } else {
                    AsyncButton("Reopen") { await model.act { try await admin.reopen(r); return nil } }.buttonStyle(.bordered)
                }
            }
            .padding(.vertical, 4)
        }
        .overlay {
            if admin.reports != nil, list.isEmpty {
                ContentUnavailableView(showResolved ? "No Reports" : "No Open Reports", systemImage: "checkmark.bubble")
            }
        }
        .navigationTitle("Reports")
        .toolbar { Toggle("Show Resolved", systemImage: "archivebox", isOn: $showResolved) }
        .adminLoading(admin.reports != nil) { try await admin.loadReports() }
        .textPrompt($prompt)
    }
}

struct SigningView: View {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var confirming: Confirmation?
    @State private var editing = false

    var body: some View {
        List {
            if let s = admin.signing {
                if !admin.signingAlerts.isEmpty { Section { SigningAlertRows(alerts: admin.signingAlerts) } }
                Section {
                    expiry("Certificate", s.certificate)
                    expiry("Profile", s.profile)
                    if let push = s.pushCertificate { expiry("Push certificate", push) }
                    Button("Edit Expiry Dates") { editing = true }
                } header: { Text("Expiry") } footer: {
                    Text("Admins are warned \(s.warnDays) days ahead. The store never reads the files, so without App Store Connect automation the dates are entered by hand.")
                }
                Section {
                    LabeledContent("Last re-sign", value: s.lastResignAt?.full ?? "Never")
                    Button("Re-sign All Apps") { confirming = .resignAll(model, admin) }
                }
                .sheet(isPresented: $editing) { ExpirySheet(status: s) }
            }
            if let a = admin.apple {
                Section {
                    if a.enabled {
                        LabeledContent("Automation", value: a.isAutomatic ? "On" : a.configured ? "Manual sync only" : "Needs setup")
                        LabeledContent("Last sync", value: a.lastSyncAt?.full ?? "Never")
                        ForEach(a.issues, id: \.self) { Label($0, systemImage: "exclamationmark.triangle.fill").font(.subheadline).foregroundStyle(.orange) }
                        if let e = a.lastError { Label(e, systemImage: "xmark.octagon.fill").font(.subheadline).foregroundStyle(.red) }
                        AsyncButton("Sync with Apple") { await model.act { try await admin.syncApple() } }.disabled(!a.configured)
                    } else {
                        LabeledContent("Automation", value: "Off")
                    }
                } header: { Text("App Store Connect") } footer: {
                    Text(a.enabled ? "Registers approved devices, makes a new profile, then re-signs every app. Certificates are generated on the web."
                        : "After approving devices, add them in the Apple Developer Portal, replace the profile on the server, and re-sign all apps.")
                }
            }
        }
        .navigationTitle("Signing")
        .adminLoading(admin.signing != nil) { try await admin.load({ try await $0.loadSigning() }, { try await $0.loadApple() }) }
        .confirmation($confirming)
    }

    private func expiry(_ name: String, _ e: SigningExpiry) -> some View {
        LabeledContent(name) {
            VStack(alignment: .trailing) {
                Text(e.expiresAt?.short ?? "Unknown").foregroundStyle(e.expired ? .red : e.warning ? .orange : .primary)
                if e.source == "apple" { Text("from Apple").font(.caption).foregroundStyle(.secondary) }
            }
        }
    }
}

private struct ExpirySheet: View {
    let status: SigningStatus
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @Environment(\.dismiss) private var dismiss
    @State private var certificate: Date?
    @State private var profile: Date?
    @State private var push: Date?

    var body: some View {
        NavigationStack {
            Form {
                field("Certificate expires", $certificate)
                field("Profile expires", $profile)
                if status.pushCertificate != nil { field("Push certificate expires", $push) }
                Text("Copy the dates from Certificates and Profiles in the Apple Developer Portal. Dates that Apple reports take precedence.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            // the store works with UTC days
            .environment(\.timeZone, .gmt)
            .navigationTitle("Expiry Dates").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    AsyncButton("Save") {
                        await model.act { try await admin.setExpiry(certificate: certificate, profile: profile, pushCertificate: push); return nil }
                        dismiss()
                    }
                }
            }
        }
        .onAppear { certificate = status.certificate.manualExpiresAt; profile = status.profile.manualExpiresAt
            push = status.pushCertificate?.manualExpiresAt }
    }

    @ViewBuilder private func field(_ name: String, _ date: Binding<Date?>) -> some View {
        Section {
            Toggle(name, isOn: Binding { date.wrappedValue != nil } set: { date.wrappedValue = $0 ? .now.addingTimeInterval(365 * 86400) : nil })
            if let d = date.wrappedValue {
                DatePicker("Date", selection: Binding { d } set: { date.wrappedValue = $0 }, displayedComponents: .date)
            }
        }
    }
}

struct JobsView: View {
    @Environment(AdminModel.self) private var admin

    var body: some View {
        List(admin.jobs ?? []) { j in
            NavigationLink(value: Route.job(j.id)) {
                HStack {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(j.kind.label).font(.headline)
                        if let v = target(j) { Text(v).font(.subheadline).foregroundStyle(.secondary) }
                        Text("#\(j.id) · \(j.createdAt.full)" + (j.auto == nil ? "" : " · automatic")).font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    StatusBadge(j.status)
                }
            }
        }
        .overlay { if admin.jobs?.isEmpty == true { ContentUnavailableView("No Jobs", systemImage: "clock.arrow.2.circlepath") } }
        .navigationTitle("Jobs")
        .adminLoading(admin.jobs != nil, polls: true) { try await admin.load({ try await $0.loadJobs() }, { try await $0.loadApps() }) }
    }

    private func target(_ j: Job) -> String? {
        guard let id = j.targetVersionId, let app = admin.apps?.first(where: { $0.versions.contains { $0.id == id } }) else { return nil }
        return "\(app.name) \(app.versions.first { $0.id == id }?.version ?? "")"
    }
}

struct JobView: View {
    let jobId: Int
    @Environment(AdminModel.self) private var admin
    @State private var job: Job?

    var body: some View {
        List {
            if let j = job {
                Section {
                    LabeledContent("Status") { StatusBadge(j.status) }
                    LabeledContent("Queued", value: j.createdAt.full)
                    if let d = j.finishedAt { LabeledContent("Finished", value: d.full) }
                    if let e = j.error { Text(e).foregroundStyle(.red).textSelection(.enabled) }
                }
                if let log = j.log, !log.isEmpty {
                    Section("Log") {
                        ScrollView(.horizontal) { Text(log).font(.caption.monospaced()).textSelection(.enabled).fixedSize() }
                    }
                }
            }
        }
        .navigationTitle(job.map { "\($0.kind.label) #\(jobId)" } ?? "Job #\(jobId)").navigationBarTitleDisplayMode(.inline)
        .adminLoading(job != nil) { job = try await admin.job(jobId) }
        .task(id: job?.status) {
            while job?.status.isActive == true, !Task.isCancelled {
                try? await Task.sleep(for: .seconds(2))
                if let next = try? await admin.job(jobId) { job = next }
            }
        }
    }
}

struct AuditView: View {
    private static let actions = [("Everything", ""), ("Devices", "device."), ("Versions", "version."), ("Apps", "app."), ("Sources", "source."),
                                  ("Reports", "report."), ("Reviews", "review."), ("Signing", "signing."), ("Re-sign all", "resign_all")]

    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var entries: [AuditEntry]?
    @State private var next: Int?
    @State private var query = ""
    @State private var action = ""

    var body: some View {
        List {
            ForEach(entries ?? []) { e in
                VStack(alignment: .leading, spacing: 3) {
                    Text(e.action).font(.subheadline.weight(.semibold).monospaced())
                    if let t = e.target { Text(t).font(.subheadline).lineLimit(2) }
                    if let d = e.detail, !d.isEmpty { Text(d).font(.caption).foregroundStyle(.secondary) }
                    Text([e.actorName.flatMap { $0.isEmpty ? nil : $0 } ?? e.actorEmail ?? "Automatic", e.createdAt?.full].compactMap { $0 }.joined(separator: " · "))
                        .font(.caption).foregroundStyle(.secondary)
                }
                .textSelection(.enabled)
            }
            if let next {
                AsyncButton("Load More") {
                    await model.act {
                        let page = try await admin.audit(query: query, action: action, before: next)
                        entries = (entries ?? []) + page.items
                        self.next = page.nextBefore
                        return nil
                    }
                }
            }
        }
        .overlay { if entries?.isEmpty == true { ContentUnavailableView("No Entries", systemImage: "list.bullet.clipboard") } }
        .navigationTitle("Audit Log")
        .searchable(text: $query, prompt: "Target or detail")
        .toolbar {
            Menu("Filter", systemImage: action.isEmpty ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill") {
                Picker("Filter", selection: $action) { ForEach(Self.actions, id: \.1) { Text($0.0).tag($0.1) } }
            }
        }
        .adminLoading(entries != nil) { try await load() }
        .task(id: query + "|" + action) {
            guard entries != nil else { return }
            try? await Task.sleep(for: .milliseconds(300))
            if !Task.isCancelled { await model.act { try await load(); return nil } }
        }
    }

    private func load() async throws {
        let page = try await admin.audit(query: query, action: action, before: nil)
        (entries, next) = (page.items, page.nextBefore)
    }
}
