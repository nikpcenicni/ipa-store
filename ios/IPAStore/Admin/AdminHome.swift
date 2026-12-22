import SwiftUI

/// Asks to sign in again when admin access has ended (docs/api-contract.md › App sign-in).
private struct AdminGate: ViewModifier {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @Environment(\.webAuthenticationSession) private var webAuth

    func body(content: Content) -> some View {
        if admin.locked {
            ContentUnavailableView {
                Label("Sign In to Manage", systemImage: "lock")
            } description: {
                Text("For safety, admin access ends some hours after you sign in. The rest of the app stays signed in.")
            } actions: {
                AsyncButton("Sign In Again") {
                    await model.act { try await model.renewSignIn { try await webAuth($0, privately: $1) }; return nil }
                }
                .prominentButton()
            }
        } else {
            content
        }
    }
}

/// Loads a screen's data, reloads it on pull, and keeps it fresh while jobs run.
private struct AdminLoading: ViewModifier {
    let isLoaded: Bool
    let polls: Bool
    let load: () async throws -> Void
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin
    @State private var error: String?

    func body(content: Content) -> some View {
        content
            .loadState(isLoaded, error: error) { await run() }
            .safeAreaInset(edge: .top) {
                if isLoaded, let error { Banner(.error, title: "Couldn’t refresh", error).padding(.horizontal) }
            }
            .refreshable { await run() }
            .task { await run() }
            .task(id: polls && admin.hasActiveWork) {
                guard polls, admin.hasActiveWork else { return }
                while !Task.isCancelled {
                    try? await Task.sleep(for: .seconds(2.5))
                    if !Task.isCancelled { await run() }
                }
            }
    }

    private func run() async {
        do {
            try await load()
            error = nil
        } catch is CancellationError {
        } catch APIError.adminSignInExpired {
            admin.lock()
        } catch { self.error = error.localizedDescription }
    }
}

extension View {
    func adminGate() -> some View { modifier(AdminGate()) }
    func adminLoading(_ isLoaded: Bool, polls: Bool = false, _ load: @escaping () async throws -> Void) -> some View {
        modifier(AdminLoading(isLoaded: isLoaded, polls: polls, load: load))
    }
}

/// The Admin tab on iPhone. On iPad the sidebar takes its place.
struct AdminHomeView: View {
    @Environment(AppModel.self) private var model
    @Environment(AdminModel.self) private var admin

    var body: some View {
        List {
            if !admin.signingAlerts.isEmpty {
                Section { SigningAlertRows(alerts: admin.signingAlerts) }
            }
            Section {
                link(.adminDevices, admin.pendingDevices, "waiting")
                link(.adminApps, admin.appsToDo, "to do")
                link(.adminSources)
                link(.adminReports, admin.openReports, "open")
            }
            Section {
                link(.adminSigning)
                link(.adminJobs)
                link(.adminPeople)
                link(.adminAudit)
            }
        }
        .navigationTitle("Admin")
        .refreshable { await admin.refreshCounts() }
    }

    private func link(_ s: Screen, _ count: Int = 0, _ what: String = "") -> some View {
        NavigationLink(value: Route.screen(s)) {
            Label(s.title, systemImage: s.symbol).badge(count > 0 ? Text("\(count) \(what)") : nil)
        }
    }
}

struct SigningAlertRows: View {
    let alerts: [SigningAlert]

    var body: some View {
        ForEach(alerts) { a in
            Label {
                Text(a.text).font(.subheadline)
            } icon: {
                Image(systemName: a.level == .error ? "xmark.octagon.fill" : "exclamationmark.triangle.fill").foregroundStyle(a.level == .error ? .red : .orange)
            }
        }
    }
}
