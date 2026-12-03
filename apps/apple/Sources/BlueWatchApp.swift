import SwiftUI

@main
struct BlueWatchApp: App {
    @StateObject private var store = ServerStore()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(store)
        }
        #if os(macOS)
        .defaultSize(width: 1280, height: 860)
        #endif
    }
}

struct RootView: View {
    @EnvironmentObject private var store: ServerStore

    var body: some View {
        if let url = store.serverURL {
            DashboardView(serverURL: url)
        } else {
            SetupView()
        }
    }
}
