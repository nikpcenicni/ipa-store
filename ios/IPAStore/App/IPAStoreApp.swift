import SwiftUI

@main
struct IPAStoreApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
                .environment(model.admin)
                .environment(model.navigator)
        }
    }
}
