import Foundation

/// The origin of a store (`https://store.example.com`), from whatever the user typed or pasted.
struct StoreAddress: Hashable, Codable, Sendable {
    let url: URL

    init?(_ text: String) {
        var s = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if !s.contains("://") { s = "https://" + s }
        guard let c = URLComponents(string: s), let scheme = c.scheme?.lowercased(), let host = c.host?.lowercased(),
              !host.isEmpty, c.user == nil, c.password == nil else { return nil }
        let isLocal = host == "localhost" || host == "127.0.0.1" || host.hasSuffix(".local")
        // Installs need https anyway; plain http is only for a store under development on this network.
        guard scheme == "https" || (scheme == "http" && isLocal) else { return nil }
        guard isLocal || host.contains(".") || host.contains(":") else { return nil }
        var origin = URLComponents()
        origin.scheme = scheme
        origin.host = host
        let defaultPort = scheme == "https" ? 443 : 80
        origin.port = c.port == defaultPort ? nil : c.port
        guard let url = origin.url else { return nil }
        self.url = url
    }

    var origin: String { url.absoluteString }
    /// What people recognise: the host, with the port when there is one.
    var display: String { (url.host() ?? origin) + (url.port.map { ":\($0)" } ?? "") }

    func contains(_ other: URL) -> Bool {
        other.scheme?.lowercased() == url.scheme && other.host()?.lowercased() == url.host() && other.port == url.port
    }

    /// `ipa-store://connect?url=https://store.example.com`: a link on the web store that fills in the address.
    init?(connectLink link: URL) {
        guard link.scheme == WebLogin.callbackScheme, link.host() == "connect",
              let value = URLComponents(url: link, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "url" })?.value
        else { return nil }
        self.init(value)
    }
}
