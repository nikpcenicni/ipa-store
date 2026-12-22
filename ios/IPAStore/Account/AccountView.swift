import SwiftUI

struct AccountView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var confirming: Confirmation?

    var body: some View {
        List {
            if let me = model.me {
                Section {
                    HStack(spacing: 14) {
                        Image(systemName: "person.crop.circle.fill").font(.system(size: 44)).foregroundStyle(.tint).accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(me.displayName).font(.headline)
                            if !me.email.isEmpty, me.email != me.displayName { Text(me.email).font(.subheadline).foregroundStyle(.secondary) }
                            if me.isAdmin { Text("Store admin").font(.caption).foregroundStyle(.secondary) }
                        }
                    }
                    .padding(.vertical, 4)
                }
            }
            Section {
                NavigationLink(value: Route.screen(.myDevices)) { Label("My Devices", systemImage: Screen.myDevices.symbol).badge(model.devices?.count ?? 0) }
                NavigationLink(value: Route.screen(.myReports)) { Label("My Reports", systemImage: Screen.myReports.symbol).badge(model.reports?.count ?? 0) }
            }
            Section("Store") {
                LabeledContent("Address", value: model.session?.store.display ?? "")
                Button("Open in Safari", systemImage: "safari") { if let url = model.session?.store.url { openURL(url) } }
                LabeledContent("App version", value: "\(RunningApp.current.version) (\(RunningApp.current.build))")
            }
            Section {
                Button("Sign Out", role: .destructive) {
                    confirming = Confirmation(title: "Sign out of \(model.session?.store.display ?? "the store")?",
                                              message: "Your installed apps stay on this device.", action: "Sign Out") { await model.signOut() }
                }
            }
        }
        .navigationTitle("Account")
        .refreshable { await model.refresh() }
        .confirmation($confirming)
    }
}

struct MyDevicesView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var prompt: TextPrompt?

    var body: some View {
        List {
            Section {
                ForEach(model.devices ?? []) { d in
                    Button {
                        prompt = TextPrompt(title: "Rename Device", message: "Only changes the name shown in this store.", initial: d.name) {
                            await model.rename(d, to: $0)
                        }
                    } label: { DeviceRow(device: d, owner: d == model.thisDevice?.device ? "This device" : nil) }
                    .buttonStyle(.plain)
                    .contextMenu {
                        if d.status == .approved, d != model.thisDevice?.device {
                            Button("This Is the Device I’m Using", systemImage: "checkmark") { Task { await model.choose(d) } }
                        }
                    }
                    .accessibilityHint("Renames the device")
                }
                if model.devices?.isEmpty == true { Text("No devices registered yet.").foregroundStyle(.secondary) }
            }
            Section {
                Button("Register a Device in Safari", systemImage: "safari") { if let url = model.registerURL { openURL(url) } }
            } footer: {
                Text("Do this on the device you want to register. Safari downloads a profile that reports the device’s identifier to your store, "
                    + "and an admin then approves it. iOS doesn’t let apps do this themselves.")
            }
        }
        .loadState(model.devices != nil, error: model.loadError) { await model.refresh() }
        .navigationTitle("My Devices")
        .refreshable { await model.refresh() }
        .textPrompt($prompt)
    }
}

struct DeviceRow: View {
    let device: Device
    var owner: String?

    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: device.model.hasPrefix("iPad") ? "ipad" : "iphone").font(.title2).foregroundStyle(.secondary).frame(width: 30)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(device.displayName).font(.headline)
                Text([device.model, device.osLabel].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.subheadline).foregroundStyle(.secondary)
                if let owner { Text(owner).font(.subheadline).foregroundStyle(.secondary) }
                Text(device.udid).font(.caption2.monospaced()).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
            }
            Spacer(minLength: 0)
            StatusBadge(device.status)
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}
