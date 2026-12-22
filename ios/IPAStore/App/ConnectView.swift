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

struct ConnectView: View {
    @Environment(AppModel.self) private var model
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
                    Text("IPA Store").font(.largeTitle.bold())
                    Text("Sign in to the store you installed this app from.").foregroundStyle(.secondary).multilineTextAlignment(.center)
                }
                if let reason = error ?? model.signedOutReason {
                    Banner(error == nil ? .info : .error, reason)
                }
                VStack(alignment: .leading, spacing: 8) {
                    Text("Store address").font(.subheadline.weight(.medium))
                    TextField("store.example.com", text: $model.suggestedAddress)
                        .textContentType(.URL).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .submitLabel(.go).focused($focused).onSubmit { start(privately: false) }
                        .padding(14)
                        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 12))
                        .accessibilityIdentifier("store-address")
                }
                VStack(spacing: 14) {
                    Button { start(privately: false) } label: {
                        Group { if working { ProgressView() } else { Text("Sign In") } }.frame(maxWidth: .infinity, minHeight: 28)
                    }
                    .prominentButton().controlSize(.large)
                    Button("Use a different account") { start(privately: true) }.font(.subheadline).quietButton()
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

    private func start(privately: Bool) {
        guard !working else { return }
        focused = false
        error = nil
        working = true
        Task {
            defer { working = false }
            do {
                try await model.signIn(address: model.suggestedAddress, privately: privately) { try await webAuth($0, privately: $1) }
            } catch is CancellationError {
            } catch { self.error = error.localizedDescription }
        }
    }
}
