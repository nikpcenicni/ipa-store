import Foundation
import Security

/// What the app keeps between launches to stay signed in to one account.
struct SavedSession: Codable, Equatable, Identifiable, Sendable {
    let store: StoreAddress
    let token: String
    var me: Me
    /// Signed in apart from Safari, so signing in again has to be too: Safari may be signed in as someone else.
    var privately: Bool? = nil

    /// The same person at the same store, however often they sign in.
    var id: String { "\(store.origin)#\(me.id)" }
}

/// Every account the app is signed in to.
struct SavedAccounts: Codable, Equatable, Sendable {
    var accounts: [SavedSession] = []
    var active: SavedSession.ID?

    /// Adds the account or replaces its session; returns the session it replaced.
    @discardableResult
    mutating func put(_ s: SavedSession) -> SavedSession? {
        guard let i = accounts.firstIndex(where: { $0.id == s.id }) else { accounts.append(s); return nil }
        defer { accounts[i] = s }
        return accounts[i]
    }

    mutating func remove(_ id: SavedSession.ID) {
        accounts.removeAll { $0.id == id }
        if active == id { active = nil }
    }
}

/// The signed-in accounts as a single Keychain item, readable only on this device while it is unlocked.
struct Keychain: Sendable {
    var service = "app.ipa-store.session"

    private var query: [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: service, kSecAttrAccount: "session"]
    }

    func load() -> SavedAccounts {
        var result: CFTypeRef?
        let q = query.merging([kSecReturnData: true, kSecMatchLimit: kSecMatchLimitOne]) { $1 }
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return SavedAccounts() }
        return Self.decode(data)
    }

    static func decode(_ data: Data) -> SavedAccounts {
        if let saved = try? JSONDecoder().decode(SavedAccounts.self, from: data) { return saved }
        // up to 0.5.0-rc.2 there was one account
        guard let only = try? JSONDecoder().decode(SavedSession.self, from: data) else { return SavedAccounts() }
        return SavedAccounts(accounts: [only], active: only.id)
    }

    @discardableResult
    func save(_ saved: SavedAccounts) -> Bool {
        clear()
        guard !saved.accounts.isEmpty else { return true }
        guard let data = try? JSONEncoder().encode(saved) else { return false }
        let item = query.merging([kSecValueData: data, kSecAttrAccessible: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]) { $1 }
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
    }

    func clear() { SecItemDelete(query as CFDictionary) }
}
