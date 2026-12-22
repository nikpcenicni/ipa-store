import SwiftUI

struct AdminDevicesView: View {
    enum Filter: String, CaseIterable, Identifiable {
        case all = "All", pending = "Pending", unassigned = "No Owner", approved = "Approved", disabled = "Disabled", rejected = "Rejected"
        var id: String { rawValue }

        func matches(_ d: Device) -> Bool {
            switch self {
            case .all: true
            case .pending: d.status == .pending
            case .unassigned: d.userId == nil
            case .approved: d.status == .approved
            case .disabled: d.status == .disabled
            case .rejected: d.status == .rejected
            }
        }
    }

    /// Only this person's devices.
    var userId: Int?
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var filter = Filter.all
    @State private var query = ""
    @State private var prompt: TextPrompt?
    @State private var confirming: Confirmation?

    private var shown: [Device] {
        (admin.devices ?? []).filter { d in
            (userId == nil || d.userId == userId) && filter.matches(d)
                && (query.isEmpty || [d.name, d.model, d.udid, d.userEmail ?? "", d.claimEmail ?? ""].contains { $0.localizedCaseInsensitiveContains(query) })
        }
    }

    var body: some View {
        let list = shown
        let pending = list.filter { $0.status == .pending }, others = list.filter { $0.status != .pending }
        List {
            if userId == nil, let q = admin.quota { Section { QuotaRow(quota: q) } }
            if !pending.isEmpty { Section("Waiting for Approval") { ForEach(pending, content: row) } }
            if !others.isEmpty { Section(pending.isEmpty ? "" : "Devices") { ForEach(others, content: row) } }
        }
        .overlay {
            if admin.devices != nil, list.isEmpty {
                if query.isEmpty { ContentUnavailableView("No Devices", systemImage: "ipad.and.iphone") } else { ContentUnavailableView.search(text: query) }
            }
        }
        .navigationTitle(title)
        .searchable(text: $query, prompt: "Name, model, UDID or owner")
        .toolbar {
            Menu("Filter", systemImage: filter == .all ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill") {
                Picker("Filter", selection: $filter) { ForEach(Filter.allCases) { Text($0.rawValue).tag($0) } }
            }
        }
        .adminLoading(admin.devices != nil) { try await admin.load({ try await $0.loadDevices() }, { try await $0.loadApple() }) }
        .textPrompt($prompt)
        .confirmation($confirming)
    }

    private var title: String {
        guard let userId else { return "Devices" }
        return admin.users?.first { $0.id == userId }?.displayName ?? "Devices"
    }

    private func row(_ d: Device) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            DeviceRow(device: d, owner: d.userEmail.flatMap { $0.isEmpty ? nil : $0 } ?? d.claimEmail.map { "Links to \($0) at sign-in" }
                ?? (d.userId == nil ? "No owner" : "User \(d.userId!)"))
            if d.udidVerified == false, d.status == .pending {
                Label("Not verified. Compare the UDID with the owner’s before you approve.", systemImage: "exclamationmark.shield")
                    .font(.caption).foregroundStyle(.orange)
            }
            if d.status == .pending {
                HStack {
                    AsyncButton("Approve") { await approve(d) }.buttonStyle(.borderedProminent).disabled(admin.quota?.blocked == true)
                    AsyncButton("Reject", role: .destructive) { await model.act { try await admin.reject(d); return nil } }.buttonStyle(.bordered)
                }
            }
        }
        .contextMenu { actions(d) }
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            Menu("More", systemImage: "ellipsis") { actions(d) }
        }
        .accessibilityIdentifier("device-\(d.udid)")
    }

    @ViewBuilder private func actions(_ d: Device) -> some View {
        if d.status == .rejected || d.status == .disabled {
            Button("Approve", systemImage: "checkmark.circle") { Task { await approve(d) } }
                .disabled(d.status == .rejected && admin.quota?.blocked == true)
        }
        Button(d.userId == nil && d.claimEmail == nil ? "Assign Owner" : "Change Owner", systemImage: "person.badge.plus") {
            prompt = TextPrompt(title: "Owner of \(d.displayName)",
                                message: "An email address, or empty for no owner. Someone who hasn’t signed in yet gets the device at their first sign-in.",
                                placeholder: "name@example.com", initial: d.userEmail ?? d.claimEmail ?? "", keyboard: .emailAddress) { email in
                await model.act { try await admin.assign(d, to: email) }
            }
        }
        Button("Rename", systemImage: "pencil") {
            prompt = TextPrompt(title: "Rename Device", message: "Doesn’t change the name in the Apple Developer account.", initial: d.name) { name in
                await model.act { try await admin.rename(d, to: name); return nil }
            }
        }
        Button("Copy UDID", systemImage: "doc.on.doc") { UIPasteboard.general.string = d.udid }
        if d.status == .approved {
            Button("Disable", systemImage: "nosign", role: .destructive) {
                confirming = Confirmation(title: "Disable \(d.displayName)?",
                                          message: "It still counts toward Apple’s yearly device limit.", action: "Disable") {
                    await model.act { try await admin.disable(d); return nil }
                }
            }
        }
    }

    private func approve(_ d: Device) async {
        await model.act { try await admin.approve(d) }
    }
}

private struct QuotaRow: View {
    let quota: Quota

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            LabeledContent("Device quota") { Text("\(quota.counted) of \(quota.limit)").monospacedDigit() }
            ProgressView(value: Double(min(quota.counted, quota.limit)), total: Double(max(quota.limit, 1)))
                .tint(quota.blocked ? .red : quota.warning ? .orange : .accentColor)
            Text(quota.blocked ? "The limit is reached, so no more devices can be approved this membership year."
                : "Approved and disabled devices count for the whole membership year.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct PeopleView: View {
    @Environment(AdminModel.self) private var admin
    @State private var query = ""

    var body: some View {
        let list = (admin.users ?? []).filter { u in query.isEmpty || [u.name, u.email].contains { $0.localizedCaseInsensitiveContains(query) } }
        List(list) { u in
            NavigationLink(value: Route.userDevices(u.id)) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack {
                        Text(u.displayName).font(.headline)
                        if u.isAdmin { StatusBadge("Admin", .accentColor) }
                    }
                    if u.email != u.displayName, !u.email.isEmpty { Text(u.email).font(.subheadline).foregroundStyle(.secondary) }
                    Text([devices(u), u.lastLoginAt.map { "last signed in \($0.short)" }].compactMap { $0 }.joined(separator: " · "))
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .navigationTitle("People")
        .searchable(text: $query, prompt: "Name or email")
        .adminLoading(admin.users != nil) { try await admin.loadUsers() }
    }

    private func devices(_ u: UserSummary) -> String {
        let total = u.devices.values.reduce(0, +), pending = u.devices["pending"] ?? 0
        return "\(total) device\(total == 1 ? "" : "s")" + (pending > 0 ? " (\(pending) pending)" : "")
    }
}
