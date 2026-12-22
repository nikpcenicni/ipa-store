import CryptoKit
import Foundation

/// One sign-in attempt: a PKCE code exchange with the store (docs/api-contract.md › App sign-in).
struct WebLogin: Sendable {
    static let callbackScheme = "ipa-store"

    enum Failure: LocalizedError, Equatable {
        case refused, unexpectedAnswer
        var errorDescription: String? {
            switch self {
            case .refused: "The sign-in didn’t complete. Try again."
            case .unexpectedAnswer: "The sign-in answer didn’t match this attempt. Try again."
            }
        }
    }

    let verifier = WebLogin.random()
    let state = WebLogin.random()

    var challenge: String { Self.base64URL(Data(SHA256.hash(data: Data(verifier.utf8)))) }

    func url(for store: StoreAddress, extra: [String: String] = [:]) -> URL {
        store.url.appending(path: "auth/app/login")
            .appending(queryItems: [URLQueryItem(name: "code_challenge", value: challenge), URLQueryItem(name: "state", value: state)]
                + extra.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) })
    }

    /// The one-time code in the callback, once it is certain the callback answers this attempt.
    func code(from callback: URL) throws -> String {
        let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ name: String) -> String? { items.first { $0.name == name }?.value }
        guard callback.scheme == Self.callbackScheme, callback.host() == "auth", value("state") == state else { throw Failure.unexpectedAnswer }
        guard value("error") == nil, let code = value("code"), !code.isEmpty else { throw Failure.refused }
        return code
    }

    private static func random() -> String { base64URL(SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }) }

    static func base64URL(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}
