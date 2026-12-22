import SwiftUI

struct AppsView: View {
    @Environment(AppModel.self) private var model
    @Environment(Navigator.self) private var navigator
    @Environment(\.horizontalSizeClass) private var width
    @State private var query = ""
    @AppStorage("appSort") private var sort: AppSort = .name

    var body: some View {
        @Bindable var navigator = navigator
        let all = model.apps ?? []
        let categories = Catalog.categories(in: all)
        let list = Catalog.sort(Catalog.filter(all, query: query, category: navigator.category), by: sort)
        let grouped = navigator.category == .all && query.isEmpty && sort == .name && categories.count > 1
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 20) {
                DeviceNotice()
                if model.apps != nil, let error = model.loadError { Banner(.error, title: "Couldn’t refresh", error) }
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
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL

    var body: some View {
        switch model.access {
        case .approved, nil: EmptyView()
        case .pending:
            Banner(.info, title: "Waiting for approval",
                   "Your device is registered. Once an admin approves it and the apps are signed for it, you can install them here.")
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
}

struct UpdatesView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 16) {
                AppGrid(apps: Catalog.sort(model.updates, by: .updated))
                if !model.updates.isEmpty {
                    Text("Updates are found for this app and for apps you installed with it. iOS doesn’t show it apps installed another way.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal).padding(.bottom, 24)
        }
        .background(Color(.systemGroupedBackground))
        .overlay {
            if model.apps != nil, model.updates.isEmpty {
                ContentUnavailableView("Up to Date", systemImage: "checkmark.circle",
                                       description: Text("Updates appear here for apps you install with this app. iOS doesn’t show it apps installed another way."))
            }
        }
        .loadState(model.apps != nil, error: model.loadError) { await model.refresh() }
        .navigationTitle("Updates")
        .refreshable { await model.refresh() }
    }
}
