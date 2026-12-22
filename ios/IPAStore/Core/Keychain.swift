import Foundation
import Security

/// What the app keeps between launches to stay signed in.
struct SavedSession: Codable, Equatable, Sendable {
    let store: StoreAddress
    let token: String
    var me: Me
}

/// The signed-in session as a single Keychain item, readable only on this device while it is unlocked.
struct Keychain: Sendable {
    var service = "app.ipa-store.session"

    private var query: [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: service, kSecAttrAccount: "session"]
    }

    func load() -> SavedSession? {
        var result: CFTypeRef?
        let q = query.merging([kSecReturnData: true, kSecMatchLimit: kSecMatchLimitOne]) { $1 }
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return nil }
        return try? JSONDecoder().decode(SavedSession.self, from: data)
    }

    @discardableResult
    func save(_ session: SavedSession) -> Bool {
        guard let data = try? JSONEncoder().encode(session) else { return false }
        clear()
        let item = query.merging([kSecValueData: data, kSecAttrAccessible: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]) { $1 }
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
    }

    func clear() { SecItemDelete(query as CFDictionary) }
}
