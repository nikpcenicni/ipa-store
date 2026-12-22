import SwiftUI

/// Icons need the bearer token, so AsyncImage can't load them.
@MainActor
final class IconCache {
    static let shared = IconCache()
    private let images = NSCache<NSString, UIImage>()

    func cached(_ key: String) -> UIImage? { images.object(forKey: key as NSString) }

    func load(_ path: String, key: String, client: APIClient) async -> UIImage? {
        if let hit = cached(key) { return hit }
        guard let data = try? await client.data(path), let image = await UIImage(data: data)?.byPreparingForDisplay() else { return nil }
        images.setObject(image, forKey: key as NSString)
        return image
    }

    func clear() { images.removeAllObjects() }
}

struct AppIcon: View {
    let name: String
    let path: String?
    var size: CGFloat = 60
    @Environment(AppModel.self) private var model
    @State private var image: UIImage?

    private var key: String? { path.map { "\(model.session?.store.origin ?? "")\($0)" } }

    var body: some View {
        Group {
            if let image = image ?? key.flatMap(IconCache.shared.cached) {
                Image(uiImage: image).resizable().aspectRatio(contentMode: .fill)
            } else {
                LinearGradient(colors: [.accentColor.opacity(0.65), .accentColor], startPoint: .topLeading, endPoint: .bottomTrailing)
                    .overlay { Text(name.prefix(1).uppercased()).font(.system(size: size * 0.45, weight: .semibold, design: .rounded)).foregroundStyle(.white) }
            }
        }
        .frame(width: size, height: size)
        .clipShape(.rect(cornerRadius: size * 0.225, style: .continuous))
        .overlay { RoundedRectangle(cornerRadius: size * 0.225, style: .continuous).strokeBorder(.primary.opacity(0.1), lineWidth: 0.5) }
        .accessibilityHidden(true)
        .task(id: key) {
            image = nil
            guard let path, let key, let client = model.api else { return }
            image = await IconCache.shared.load(path, key: key, client: client)
        }
    }
}
