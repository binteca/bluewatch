import SwiftUI
import WebKit

/// Shared state between the toolbar and the web view.
@MainActor
final class DashboardModel: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate {
    let serverURL: URL
    let webView: WKWebView

    @Published var loading = false
    @Published var canGoBack = false
    @Published var failure: String?

    init(serverURL: URL) {
        self.serverURL = serverURL
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()  // keeps the dashboard session cookie
        webView = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        home()
    }

    func home() {
        failure = nil
        webView.load(URLRequest(url: serverURL))
    }

    func reload() {
        failure = nil
        if webView.url == nil { home() } else { webView.reload() }
    }

    func back() { webView.goBack() }

    // Keep the dashboard in the app; anything pointing elsewhere (vendor
    // look-ups, map links) opens in the system browser.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = action.request.url, let scheme = url.scheme?.lowercased() else { return .cancel }
        if ["about", "blob", "data"].contains(scheme) { return .allow }
        let sameServer = url.host == serverURL.host && (url.port ?? -1) == (serverURL.port ?? -1)
        if sameServer || action.targetFrame?.isMainFrame == false { return .allow }
        openExternally(url)
        return .cancel
    }

    // target="_blank" links: load same-server pages in place.
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url {
            if url.host == serverURL.host { webView.load(action.request) } else { openExternally(url) }
        }
        return nil
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        loading = true
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loading = false
        failure = nil
        canGoBack = webView.canGoBack
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        finish(with: error)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finish(with: error)
    }

    private func finish(with error: Error) {
        loading = false
        canGoBack = webView.canGoBack
        if (error as NSError).code == NSURLErrorCancelled { return }
        failure = error.localizedDescription
    }

    private func openExternally(_ url: URL) {
        #if os(iOS)
        UIApplication.shared.open(url)
        #else
        NSWorkspace.shared.open(url)
        #endif
    }
}

struct DashboardView: View {
    @EnvironmentObject private var store: ServerStore
    @StateObject private var model: DashboardModel
    @State private var confirmChange = false

    init(serverURL: URL) {
        _model = StateObject(wrappedValue: DashboardModel(serverURL: serverURL))
    }

    var body: some View {
        NavigationStack {
            ZStack {
                WebViewHost(webView: model.webView)
                    .ignoresSafeArea(edges: .bottom)
                if let failure = model.failure {
                    FailureView(server: serverLabel, message: failure, retry: model.reload) {
                        confirmChange = true
                    }
                }
            }
            .navigationTitle("BlueWatch")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItemGroup(placement: .navigation) {
                    Button(action: model.back) { Label("Back", systemImage: "chevron.backward") }
                        .disabled(!model.canGoBack)
                }
                ToolbarItemGroup(placement: .primaryAction) {
                    if model.loading { ProgressView().controlSize(.small) }
                    Button(action: model.home) { Label("Dashboard", systemImage: "house") }
                    Button(action: model.reload) { Label("Reload", systemImage: "arrow.clockwise") }
                    Button { confirmChange = true } label: { Label("Change server", systemImage: "server.rack") }
                }
            }
            .confirmationDialog("Connected to \(serverLabel)", isPresented: $confirmChange, titleVisibility: .visible) {
                Button("Change server", role: .destructive) { store.forget() }
                Button("Cancel", role: .cancel) {}
            }
        }
    }

    private var serverLabel: String {
        let host = model.serverURL.host ?? model.serverURL.absoluteString
        if let port = model.serverURL.port { return "\(host):\(port)" }
        return host
    }
}

private struct FailureView: View {
    let server: String
    let message: String
    let retry: () -> Void
    let change: () -> Void

    var body: some View {
        VStack(spacing: 14) {
            Image(systemName: "wifi.exclamationmark")
                .font(.system(size: 40))
                .foregroundStyle(.secondary)
            Text("Cannot reach \(server)")
                .font(.title3.bold())
                .multilineTextAlignment(.center)
            Text(message)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 12) {
                Button("Try again", action: retry).buttonStyle(.borderedProminent)
                Button("Change server", action: change).buttonStyle(.bordered)
            }
        }
        .padding(24)
        .frame(maxWidth: 420)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(.background)
    }
}

#if os(iOS)
private struct WebViewHost: UIViewRepresentable {
    let webView: WKWebView
    func makeUIView(context: Context) -> WKWebView { webView }
    func updateUIView(_ view: WKWebView, context: Context) {}
}
#else
private struct WebViewHost: NSViewRepresentable {
    let webView: WKWebView
    func makeNSView(context: Context) -> WKWebView { webView }
    func updateNSView(_ view: WKWebView, context: Context) {}
}
#endif
