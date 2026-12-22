import SwiftUI

struct ReportRow: View {
    let report: Report
    var showsApp = true

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    if showsApp { Text(report.appName ?? "Removed app").font(.headline) }
                    Text(report.kind.label).font(showsApp ? .subheadline : .subheadline.weight(.semibold))
                }
                Spacer()
                StatusBadge(report.status)
            }
            Text(report.text).font(.subheadline).foregroundStyle(.secondary)
            if let note = report.adminNote, !note.isEmpty {
                Text("\(Text("Admin:").bold()) \(note)").font(.subheadline)
                    .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color(.tertiarySystemFill), in: .rect(cornerRadius: 10))
            }
            Text(["#\(report.id)", report.createdAt.short, report.version.map { "version \($0)" }, report.userEmail].compactMap { $0 }.joined(separator: " · "))
                .font(.caption).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }
}

struct ReportSheet: View {
    let app: StoreApp
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var kind = ReportKind.wontInstall
    @State private var text = ""
    @State private var error: String?

    private var length: Int { text.trimmingCharacters(in: .whitespacesAndNewlines).count }

    var body: some View {
        NavigationStack {
            Form {
                Picker("What’s wrong?", selection: $kind) { ForEach(ReportKind.known) { Text($0.label).tag($0) } }
                    .pickerStyle(.inline)
                Section {
                    TextField("What happened?", text: $text, axis: .vertical).lineLimit(5...12)
                } header: { Text("Details") } footer: {
                    Text(error ?? "At least 10 characters. Only the store’s admins see this.").foregroundStyle(error == nil ? Color.secondary : .red)
                }
            }
            .navigationTitle("Report a Problem").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    AsyncButton("Send") {
                        do { try await model.report(app, kind: kind, text: text); dismiss() } catch { self.error = error.localizedDescription }
                    }
                    .disabled(!(10...2000).contains(length))
                }
            }
        }
    }
}

struct MyReportsView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        List(model.reports ?? []) { r in
            if model.apps?.contains(where: { $0.id == r.appId }) == true {
                NavigationLink(value: Route.app(r.appId)) { ReportRow(report: r) }
            } else {
                ReportRow(report: r)
            }
        }
        .overlay {
            if model.reports?.isEmpty == true {
                ContentUnavailableView("No Reports", systemImage: "exclamationmark.bubble",
                                       description: Text("Report a problem from an app’s page. The admins’ answers show up here."))
            }
        }
        .loadState(model.reports != nil, error: model.loadError) { await model.refresh() }
        .navigationTitle("My Reports")
        .refreshable { await model.refresh() }
    }
}
