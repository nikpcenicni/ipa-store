import SwiftUI

struct AppsView: View {
    @Environment(AppModel.self) private var model
    @Environment(Navigator.self) private var navigator
    @Environment(\.horizontalSizeClass) private var width
    @State private var query = ""
    @State private var filter = InstallFilter.all
    @AppStorage("appSort") private var sort: AppSort = .name

    var body: some View {
        @Bindable var navigator = navigator
        let all = model.apps ?? []
        let categories = Catalog.categories(in: all)
        // without knowing the device, nothing could be told apart
        let canFilter = model.thisDevice?.device != nil
        let show = canFilter ? filter : .all
        let list = show.apply(Catalog.sort(Catalog.filter(all, query: query, category: navigator.category), by: sort), status: model.status)
        let grouped = navigator.category == .all && show == .all && query.isEmpty && sort == .name && categories.count > 1
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 20) {
                DeviceNotice()
                if model.apps != nil, let error = model.loadError { Banner(.error, title: "Couldn’t refresh", error) }
                if canFilter {
                    Picker("Show", selection: $filter) { ForEach(InstallFilter.allCases) { Text($0.rawValue).tag($0) } }
                        .pickerStyle(.segmented).frame(maxWidth: 480)
                }
                // the sidebar lists the categories on iPad
                if width != .regular, categories.count > 1 { CategoryChips(categories: categories, selection: $navigator.category) }
                if grouped {
                    ForEach(categories, id: \.self) { c in
                        VStack(alignment: .leading, spacing: 10) {
                            Text(c.label).font(.title2.bold()).accessibilityAddTraits(.isHeader)
                            AppGrid(apps: list.filter(c.matches))
                        }
                    }
                } else {
                    AppGrid(apps: list)
                }
            }
            .padding(.horizontal).padding(.top, 8).padding(.bottom, 24)
        }
        .background(Color(.systemGroupedBackground))
        .overlay {
            if model.apps != nil, list.isEmpty {
                if !query.isEmpty {
                    ContentUnavailableView.search(text: query)
                } else if all.isEmpty {
                    ContentUnavailableView("No Apps Yet", systemImage: "square.grid.2x2", description: Text("An admin hasn’t published any apps."))
                } else if show == .installed {
                    ContentUnavailableView("Nothing Installed", systemImage: "square.dashed",
                                           description: Text("No app from here is on this device. If one is missing, mark it under Updates."))
                } else if show == .notInstalled {
                    ContentUnavailableView("You Have Them All", systemImage: "checkmark.circle")
                } else {
                    ContentUnavailableView("Nothing in \(navigator.category.label)", systemImage: navigator.category.symbol)
                }
            }
        }
        .loadState(model.apps != nil, error: model.loadError) { await model.refresh() }
        .navigationTitle(width == .regular ? navigator.category.label : "Apps")
        .searchable(text: $query, prompt: "Search apps")
        .refreshable { await model.refresh() }
        .toolbar {
            Menu("Sort", systemImage: "arrow.up.arrow.down") {
                Picker("Sort", selection: $sort) { ForEach(AppSort.allCases) { Text($0.rawValue).tag($0) } }
            }
            Button("Refresh", systemImage: "arrow.clockwise") { Task { await model.refresh() } }.keyboardShortcut("r")
        }
    }
}

private struct CategoryChips: View {
    let categories: [CategoryFilter]
    @Binding var selection: CategoryFilter

    var body: some View {
        ScrollView(.horizontal) {
            GlassGroup {
                HStack(spacing: 8) {
                    ForEach([.all] + categories, id: \.self) { c in
                        let selected = c == selection
                        Button(c == .all ? "All" : c.label) { selection = c }
                            .font(.subheadline.weight(.medium))
                            .padding(.horizontal, 14).padding(.vertical, 8)
                            .chip(selected: selected)
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
            }
        }
        .scrollIndicators(.hidden)
        .scrollClipDisabled()  // chips scroll to the screen's edge, and keep their shadow
    }
}

/// One column on an iPhone, as many as fit on an iPad.
struct AppGrid: View {
    let apps: [StoreApp]

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 300), spacing: 12)], spacing: 12) {
            ForEach(apps) { AppCard(app: $0) }
        }
    }
}

struct AppCard: View {
    let app: StoreApp
    @Environment(AppModel.self) private var model

    var body: some View {
        let status = model.status(of: app)
        NavigationLink(value: Route.app(app.id)) {
            HStack(spacing: 14) {
                AppIcon(name: app.name, path: app.iconUrl)
                VStack(alignment: .leading, spacing: 3) {
                    Text(app.name).font(.headline).lineLimit(2)
                    Text(app.developer.flatMap { $0.isEmpty ? nil : $0 } ?? CategoryFilter(app.category).label)
                        .font(.subheadline).foregroundStyle(.secondary).lineLimit(1)
                    HStack(spacing: 6) {
                        if app.rating.count > 0 { Stars(value: app.rating.average, font: .caption2) }
                        if let v = app.publishedVersion { Text(v.version).lineLimit(1) }
                    }
                    .font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                Text(status.verb)
                    .font(.subheadline.weight(.semibold))
                    .padding(.horizontal, 14).padding(.vertical, 6)
                    .foregroundStyle(status.needsAttention ? Color(.systemBackground) : .accentColor)
                    .background(status.needsAttention ? Color.accentColor : Color(.tertiarySystemFill), in: .capsule)
                    .fixedSize()
            }
            .padding(12)
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
            .contentShape(.hoverEffect, .rect(cornerRadius: 16))
            .hoverEffect()
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("app-\(app.bundleId)")
    }
}

extension InstallStatus {
    var verb: String {
        switch self {
        case .notInstalled: "Get"
        case .installed: "View"
        case .update: "Update"
        case .resigned: "Reinstall"
        }
    }
}

/// Shown while the account has no approved device.
struct DeviceNotice: View {
    /// Also say so when this device isn't one of the account's: it only matters for updates.
    var mentionsUnlinked = false
    private var others: [SavedSession] { model.otherAccounts.filter { $0.store == model.session?.store } }
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL

    var body: some View {
        switch model.access {
        case .approved: ThisDeviceNotice(mentionsUnlinked: mentionsUnlinked)
        case nil: EmptyView()
        case .pending:
            Banner(.info, title: "Waiting for approval",
                   "Your device is registered. Once an admin approves it and the apps are signed for it, you can install them here.")
        case .unregistered where !others.isEmpty:
            VStack(alignment: .leading, spacing: 12) {
                Text("No device in this account").font(.headline)
                Text("Apps install with the account this device is registered to.").font(.subheadline).foregroundStyle(.secondary)
                ForEach(others) { a in Button("Switch to \(a.me.displayName)") { model.switchTo(a) }.prominentButton() }
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
        case .unregistered:
            VStack(alignment: .leading, spacing: 12) {
                Text("Register this device to install apps").font(.headline)
                Text("Your account has no registered device yet. Registration happens in Safari, and an already approved device is linked to you right away.")
                    .font(.subheadline).foregroundStyle(.secondary)
                Button("Register in Safari") { if let url = model.registerURL { openURL(url) } }.prominentButton()
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
        }
    }
}

extension AppModel {
    var registerURL: URL? { session?.store.url.appending(path: "register") }

    /// The web store, told which device it is opened on: Safari can't find out by itself.
    var webURL: URL? {
        guard let page = session?.store.url.appending(path: "apps") else { return nil }
        return thisDevice?.device.map { page.appending(queryItems: [URLQueryItem(name: "device", value: String($0.id))]) } ?? page
    }
}

/// Shown when the store can't tell which of the account's devices this is.
private struct ThisDeviceNotice: View {
    let mentionsUnlinked: Bool
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL

    var body: some View {
        switch model.thisDevice {
        case .ambiguous(let devices):
            card("Which device is this?", "You have more than one it could be. Installed apps and updates are tracked for each device separately.") {
                Menu("Choose Device") {
                    ForEach(devices) { d in Button("\(d.displayName) (…\(d.udid.suffix(4)))") { Task { await model.choose(d) } } }
                }
            }
        case .unlinked where mentionsUnlinked:
            card("This device isn’t in your account", "Without it, the store can’t tell which apps are installed here. Register it once in Safari to link it to you.") {
                Button("Register in Safari") { if let url = model.registerURL { openURL(url) } }
            }
        case .known, .unlinked, nil: EmptyView()
        }
    }

    private func card(_ title: String, _ text: String, @ViewBuilder action: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(.headline)
            Text(text).font(.subheadline).foregroundStyle(.secondary)
            action().prominentButton()
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
    }
}

struct UpdatesView: View {
    @Environment(AppModel.self) private var model
    @State private var marking = false

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 16) {
                DeviceNotice(mentionsUnlinked: true)
                AppGrid(apps: Catalog.sort(model.updates, by: .updated))
                if !model.updates.isEmpty { markButton }
            }
            .padding(.horizontal).padding(.bottom, 24)
        }
        .background(Color(.systemGroupedBackground))
        .overlay {
            if model.apps != nil, model.updates.isEmpty {
                ContentUnavailableView {
                    Label("Up to Date", systemImage: "checkmark.circle")
                } description: {
                    Text(model.isSynced ? "Updates for the store’s apps on this device appear here."
                        : "Updates for the apps this device got from the store appear here. Missing one you already had?")
                } actions: { markButton }
            }
        }
        .loadState(model.apps != nil, error: model.loadError) { await model.refresh() }
        .navigationTitle("Updates")
        .refreshable { await model.refresh() }
        .sheet(isPresented: $marking) { MarkInstalledSheet() }
    }

    @ViewBuilder private var markButton: some View {
        if model.isSynced {
            Label("Read from this device by app sync", systemImage: "checkmark.seal").font(.footnote).foregroundStyle(.secondary)
        } else if model.thisDevice?.device != nil { Button("Mark Installed Apps") { marking = true }.quietButton() }
    }
}

/// Tells the store about apps that were installed before it kept records.
private struct MarkInstalledSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(Catalog.sort((model.apps ?? []).filter { !RunningApp.current.isSame(as: $0) }, by: .name)) { app in
                        HStack(spacing: 14) {
                            AppIcon(name: app.name, path: app.iconUrl, size: 44)
                            Text(app.name).font(.headline)
                            Spacer()
                            InstalledMenu(app: app)
                        }
                    }
                } footer: {
                    Text("iOS doesn’t let apps see what else is installed, so say which of these are on \(model.thisDevice?.device?.displayName ?? "this device"). "
                        + "New installs are noticed automatically. You can look up an app’s version in Settings → General → iPhone or iPad Storage.")
                }
            }
            .navigationTitle("Installed Apps").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }
}

/// Corrects what the store thinks is installed on this device.
struct InstalledMenu: View {
    let app: StoreApp
    @Environment(AppModel.self) private var model

    var body: some View {
        let record = model.installs[app.id]
        Menu {
            if let v = app.publishedVersion {
                Button("Version \(v.version)") { Task { await model.markInstalled(app, versionId: v.id) } }
                Button("An Older Version") { Task { await model.markInstalled(app, versionId: nil) } }
            }
            if record != nil { Button("Not Installed", role: .destructive) { Task { await model.markNotInstalled(app) } } }
        } label: {
            HStack(spacing: 4) {
                Text(record.map { $0.version ?? "Older version" } ?? "Not installed")
                Image(systemName: "chevron.up.chevron.down").imageScale(.small)
            }
            .font(.subheadline)
        }
        .accessibilityLabel("Installed version of \(app.name)")
        .accessibilityValue(record.map { $0.version ?? "Older version" } ?? "Not installed")
    }
}
