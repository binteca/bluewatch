import Foundation

/// Remembers which BlueWatch server this app shows, and checks that an
/// address really is a BlueWatch server before it is saved.
@MainActor
final class ServerStore: ObservableObject {
    private static let key = "serverURL"

    @Published private(set) var serverURL: URL?

    init() {
        if let saved = UserDefaults.standard.string(forKey: Self.key) {
            serverURL = URL(string: saved)
        }
    }

    func save(_ url: URL) {
        UserDefaults.standard.set(url.absoluteString, forKey: Self.key)
        serverURL = url
    }

    func forget() {
        UserDefaults.standard.removeObject(forKey: Self.key)
        serverURL = nil
    }

    /// Turns what a person typed ("192.168.1.20", "pi.local:8080",
    /// "https://watch.example") into a base URL. The default is plain HTTP on
    /// BlueWatch's default port, which is what a fresh install serves.
    static func normalise(_ input: String) -> URL? {
        var text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return nil }
        if !text.contains("://") { text = "http://" + text }
        guard var parts = URLComponents(string: text),
              let scheme = parts.scheme?.lowercased(), ["http", "https"].contains(scheme),
              let host = parts.host, !host.isEmpty else { return nil }
        if parts.port == nil && scheme == "http" { parts.port = 8080 }
        parts.path = ""
        parts.query = nil
        parts.fragment = nil
        return parts.url
    }

    enum ProbeError: LocalizedError {
        case unreachable(String)
        case notBlueWatch

        var errorDescription: String? {
            switch self {
            case .unreachable(let why): return "Could not reach the server. \(why)"
            case .notBlueWatch: return "Something answered at that address, but it is not a BlueWatch server."
            }
        }
    }

    /// `/api/auth/status` is public on every BlueWatch server, with or without
    /// a dashboard password, and always reports `auth_enabled`.
    static func probe(_ base: URL) async throws {
        var request = URLRequest(url: base.appendingPathComponent("api/auth/status"))
        request.timeoutInterval = 8
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await URLSession.shared.data(for: request)
        } catch {
            throw ProbeError.unreachable(error.localizedDescription)
        }
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              object["auth_enabled"] != nil else {
            throw ProbeError.notBlueWatch
        }
    }
}
