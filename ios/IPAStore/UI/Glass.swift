import SwiftUI

// Liquid Glass on iOS and iPadOS 26, the standard look before. System bars, the sidebar, sheets and menus get it by
// themselves; these cover the app's own floating controls. Content (cards, rows, banners) stays solid on purpose.

extension View {
    @ViewBuilder func prominentButton() -> some View {
        if #available(iOS 26, *) { buttonStyle(.glassProminent) } else { buttonStyle(.borderedProminent) }
    }

    @ViewBuilder func quietButton() -> some View {
        if #available(iOS 26, *) { buttonStyle(.glass) } else { buttonStyle(.borderless) }
    }

    /// The background of something floating over content.
    @ViewBuilder func floatingSurface(in shape: some Shape) -> some View {
        if #available(iOS 26, *) {
            glassEffect(.regular, in: shape)
        } else {
            background(.regularMaterial, in: shape).shadow(color: .black.opacity(0.15), radius: 12, y: 4)
        }
    }

    @ViewBuilder func chip(selected: Bool) -> some View {
        if #available(iOS 26, *) {
            foregroundStyle(selected ? Color.white : .primary)
                .glassEffect(selected ? .regular.tint(.chipSelection).interactive() : .regular.interactive(), in: .capsule)
        } else {
            foregroundStyle(selected ? Color(.systemBackground) : .primary)
                .background(selected ? Color.primary : Color(.secondarySystemGroupedBackground), in: .capsule)
        }
    }

    @ViewBuilder func minimizingTabBar() -> some View {
        if #available(iOS 26, *) { tabBarMinimizeBehavior(.onScrollDown) } else { self }
    }
}

private extension Color {
    /// The web store's light accent in both appearances: white text stays readable on it.
    static let chipSelection = Color(red: 0x2F / 255, green: 0x5B / 255, blue: 0xEA / 255)
}

/// Lets neighbouring glass shapes blend and render together.
struct GlassGroup<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        if #available(iOS 26, *) { GlassEffectContainer { content } } else { content }
    }
}
