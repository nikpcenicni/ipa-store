import SwiftUI

struct Avatar: View {
    let account: SavedSession
    var size: CGFloat = 36

    private var initials: String {
        let words = account.me.displayName.split { " ._-@".contains($0) }
        return words.prefix(2).compactMap(\.first).map { String($0).uppercased() }.joined()
    }

    /// Always the same for an account. The golden angle keeps neighbouring user ids far apart in colour.
    static func hue(_ account: SavedSession) -> Double {
        let store = account.store.origin.utf8.reduce(0) { ($0 &* 31 &+ Int($1)) & 0xFFFF }
        return (Double(account.me.id) * 0.381966 + Double(store % 97) / 97).truncatingRemainder(dividingBy: 1)
    }

    var body: some View {
        Text(initials.isEmpty ? "?" : initials)
            .font(.system(size: size * 0.4, weight: .semibold, design: .rounded)).foregroundStyle(.white)
            .frame(width: size, height: size)
            .background(Color(hue: Self.hue(account), saturation: 0.6, brightness: 0.6), in: .circle)
            .accessibilityHidden(true)
    }
}

struct AccountRow: View {
    let account: SavedSession
    @Environment(AppModel.self) private var model

    /// What tells it apart: the email, whether it is an admin, and the store when there are several.
    private var detail: String {
        let email = account.me.email == account.me.displayName ? "" : account.me.email
        let stores = Set(model.accounts.map(\.store))
        return [email, account.me.isAdmin ? "Admin" : "", stores.count > 1 ? account.store.display : ""].filter { !$0.isEmpty }.joined(separator: " · ")
    }

    var body: some View {
        HStack(spacing: 12) {
            Avatar(account: account)
            VStack(alignment: .leading, spacing: 2) {
                Text(account.me.displayName).font(.headline)
                if !detail.isEmpty { Text(detail).font(.subheadline).foregroundStyle(.secondary) }
            }
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .combine)
    }
}
