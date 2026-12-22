import AuthenticationServices
import SwiftUI

extension WebAuthenticationSession {
    /// The system sign-in sheet. It shares Safari's cookies, so someone already signed in at the identity provider only
    /// confirms; `privately` starts from nothing, to use another account.
    @MainActor
    func callAsFunction(_ url: URL, privately: Bool) async throws -> URL {
        do {
            return try await authenticate(using: url, callbackURLScheme: WebLogin.callbackScheme,
                                          preferredBrowserSession: privately ? .ephemeral : nil)
        } catch let e as ASWebAuthenticationSessionError where e.code == .canceledLogin {
            throw CancellationError()
        }
    }
}

/// The sign-in screen; also the sheet that adds another account.
struct ConnectView: View {
    var adding = false
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.webAuthenticationSession) private var webAuth
    @State private var error: String?
    @State private var working = false
    @FocusState private var focused: Bool

    var body: some View {
        @Bindable var model = model
        GeometryReader { screen in ScrollView {
            VStack(spacing: 24) {
                Image("Logo").resizable().frame(width: 88, height: 88).accessibilityHidden(true)
                VStack(spacing: 8) {
                    Text(adding ? "Add Account" : "IPA Store").font(.largeTitle.bold())
                    Text(adding ? "You can switch between accounts at any time, without signing in again." : "Sign in to the store you installed this app from.").foregroundStyle(.secondary).multilineTextAlignment(.center)
                }
                if !adding, !model.accounts.isEmpty { continueAs }
                if let reason = error ?? (adding ? nil : model.signedOutReason) {
                    Banner(error == nil ? .info : .error, reason)
                }
                VStack(alignment: .leading, spacing: 8) {
                    Text("Store address").font(.subheadline.weight(.medium))
                    TextField("store.example.com", text: $model.suggestedAddress)
                        .textContentType(.URL).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .submitLabel(.go).focused($focused).onSubmit { start(privately: adding) }
                        .padding(14)
                        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 12))
                        .accessibilityIdentifier("store-address")
                }
                VStack(spacing: 14) {
                    Button { start(privately: adding) } label: {
                        Group { if working { ProgressView() } else { Text("Sign In") } }.frame(maxWidth: .infinity, minHeight: 28)
                    }
                    .prominentButton().controlSize(.large)
                    Button(adding ? "Use Safari’s sign-in" : "Use a different account") { start(privately: !adding) }.font(.subheadline).quietButton()
                }
                .disabled(working || model.suggestedAddress.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .frame(maxWidth: 420)
            .padding(24)
            .frame(maxWidth: .infinity)
            .frame(minHeight: screen.size.height)
        }
        .scrollBounceBehavior(.basedOnSize) }
        .background(Color(.systemGroupedBackground))
    }

    /// The accounts still signed in, after signing out of the one in use.
    private var continueAs: some View {
        VStack(spacing: 0) {
            ForEach(model.accounts) { account in
                Button { model.switchTo(account) } label: {
                    HStack { AccountRow(account: account); Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.tertiary) }
                        .padding(14).contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Continue as \(account.me.displayName)")
            }
        }
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
    }

    private func start(privately: Bool) {
        guard !working else { return }
        focused = false
        error = nil
        working = true
        Task {
            defer { working = false }
            do {
                try await model.signIn(address: model.suggestedAddress, privately: privately) { try await webAuth($0, privately: $1) }
                if adding { dismiss() }
            } catch is CancellationError {
            } catch { self.error = error.localizedDescription }
        }
    }
}
