import SwiftUI

struct AppDetailView: View {
    let appId: Int
    @Environment(AppModel.self) private var model
    @State private var reporting = false

    var body: some View {
        let app = model.apps?.first { $0.id == appId }
        ScrollView {
            if let app {
                VStack(alignment: .leading, spacing: 28) {
                    Header(app: app)
                    InstallAdvice(app: app)
                    if let notes = app.publishedVersion?.notes, !notes.isEmpty {
                        DetailSection("What’s New") { ExpandableText(notes) }
                    }
                    if let d = app.description, !d.isEmpty { DetailSection("Description") { ExpandableText(d) } }
                    Information(app: app)
                    ReviewsSection(app: app)
                    Problems(app: app, reporting: $reporting)
                }
                .padding()
                .frame(maxWidth: 760)
                .frame(maxWidth: .infinity)
            }
        }
        .overlay {
            if model.apps != nil, app == nil {
                ContentUnavailableView("App Not Available", systemImage: "questionmark.app", description: Text("It is no longer published."))
            }
        }
        .loadState(model.apps != nil, error: model.loadError) { await model.refresh() }
        .navigationTitle(app?.name ?? "")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await model.refresh() }
        .sheet(isPresented: $reporting) { if let app { ReportSheet(app: app) } }
    }
}

struct DetailSection<Content: View>: View {
    let title: String
    @ViewBuilder let content: Content

    init(_ title: String, @ViewBuilder content: () -> Content) { self.title = title; self.content = content() }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(.title3.bold()).accessibilityAddTraits(.isHeader)
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct ExpandableText: View {
    let text: String
    @State private var expanded = false

    init(_ text: String) { self.text = text }

    var body: some View {
        let long = text.count > 400 || text.count { $0.isNewline } > 6
        VStack(alignment: .leading, spacing: 6) {
            Text(text).lineLimit(long && !expanded ? 6 : nil).textSelection(.enabled)
            if long { Button(expanded ? "Show Less" : "Show More") { withAnimation { expanded.toggle() } }.font(.subheadline.weight(.medium)) }
        }
    }
}

private struct Header: View {
    let app: StoreApp
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL

    var body: some View {
        HStack(alignment: .top, spacing: 18) {
            AppIcon(name: app.name, path: app.iconUrl, size: 104)
            VStack(alignment: .leading, spacing: 6) {
                Text(app.name).font(.title2.bold())
                if let d = app.developer, !d.isEmpty { Text(d).foregroundStyle(.secondary) }
                if app.rating.count > 0 {
                    HStack(spacing: 6) {
                        Stars(value: app.rating.average)
                        Text("\(app.rating.average ?? 0, format: .number.precision(.fractionLength(1))) · \(app.rating.count) rating\(app.rating.count == 1 ? "" : "s")")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                if model.access == .approved {
                    AsyncButton {
                        await model.install(app) { url in await withCheckedContinuation { c in openURL(url) { c.resume(returning: $0) } } }
                    } label: {
                        Text(title).font(.headline).padding(.horizontal, 12)
                    }
                    .prominentButton().buttonBorderShape(.capsule)
                    .padding(.top, 4)
                    .accessibilityIdentifier("install")
                }
            }
        }
    }

    private var title: String {
        switch model.status(of: app) {
        case .notInstalled: "Install"
        case .installed, .resigned: "Install Again"
        case .update: "Update"
        }
    }
}

/// Everything worth knowing before tapping Install.
private struct InstallAdvice: View {
    let app: StoreApp
    @Environment(AppModel.self) private var model

    var body: some View {
        let status = model.status(of: app)
        let isSelf = RunningApp.current.isSame(as: app)
        // a Group, so nothing to say also takes no space
        Group {
            DeviceNotice()
            if case .update(let from) = status {
                Banner(.info, title: "Version \(app.publishedVersion?.version ?? "") is available",
                       isSelf ? "You have \(from ?? "an older version"). This app closes while it updates; open it again from the Home Screen."
                           : "This device has \(from ?? "an older version").")
            }
            if let other = app.replacesApp, !other.isEmpty, status == .notInstalled {
                Banner(.warning, title: "Delete the App Store version of \(other) first",
                       "This build uses the same identifier, so with both the install stays on “Waiting…” and holds up others. "
                        + "In Settings → General → iPhone or iPad Storage → \(other), choose Delete App, not Offload App.")
            }
            if status == .resigned {
                Banner(.warning, title: "Delete the app before installing again",
                       "\(app.name) was signed again on \(app.publishedVersion?.signedAt?.short ?? "a later date"), after you installed it. "
                        + "Installing over the old copy keeps the old one, which may not open."
                        + (isSelf ? " Since this is the app you’re using, delete it and install it again from the web store in Safari." : ""))
            }
            if !isSelf, model.thisDevice?.device != nil {
                HStack {
                    Text("On this device").font(.subheadline).foregroundStyle(.secondary)
                    Spacer()
                    if model.isSynced {
                        Text(model.installs[app.id].map { $0.version ?? "Older version" } ?? "Not installed").font(.subheadline)
                    } else {
                        InstalledMenu(app: app)
                    }
                }
            }
        }
    }
}

private struct Information: View {
    let app: StoreApp

    var body: some View {
        let v = app.publishedVersion
        DetailSection("Information") {
            VStack(spacing: 0) {
                row("Version", v.map { v in v.buildVersion.map { "\(v.version) (\($0))" } ?? v.version })
                row("Size", v?.size?.fileSize)
                row("Category", app.category?.label)
                row("Signed", v?.signedAt?.short)
                row("Released", v?.releasedAt?.short)
                row("Identifier", v?.signedBundleId ?? app.bundleId)
            }
        }
    }

    @ViewBuilder private func row(_ name: String, _ value: String?) -> some View {
        if let value {
            LabeledContent(name) { Text(value).multilineTextAlignment(.trailing).textSelection(.enabled) }
                .font(.subheadline).padding(.vertical, 10)
            Divider()
        }
    }
}

private struct Problems: View {
    let app: StoreApp
    @Binding var reporting: Bool
    @Environment(AppModel.self) private var model

    var body: some View {
        let mine = (model.reports ?? []).filter { $0.appId == app.id }
        DetailSection("Problems") {
            ForEach(mine) { r in
                ReportRow(report: r, showsApp: false).padding(14)
                    .background(Color(.secondarySystemBackground), in: .rect(cornerRadius: 14))
            }
            Button("Report a Problem", systemImage: "exclamationmark.bubble") { reporting = true }.buttonStyle(.bordered)
            Text("If an install is stuck on “Waiting…”, touch and hold its icon, tap Cancel Download, and restart the device.")
                .font(.footnote).foregroundStyle(.secondary)
        }
    }
}
