import Foundation

enum ServerSettings {
    static let defaultsKey = "ani365.serverURL"

    static var urlString: String {
        get {
            if let override = launchOverride { return override }
            return UserDefaults.standard.string(forKey: defaultsKey) ?? ""
        }
        set {
            UserDefaults.standard.set(newValue.trimmingCharacters(in: .whitespacesAndNewlines), forKey: defaultsKey)
        }
    }

    static var url: URL? {
        normalized(urlString)
    }

    static func normalized(_ raw: String) -> URL? {
        var text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        while text.hasSuffix("/") { text.removeLast() }
        guard let url = URL(string: text), let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https", url.host != nil else {
            return nil
        }
        return url
    }

    static func isOurServer(_ url: URL, base: URL?) -> Bool {
        guard let base else { return false }
        guard let host = url.host?.lowercased(), let baseHost = base.host?.lowercased() else { return false }
        let urlPort = url.port ?? defaultPort(url)
        let basePort = base.port ?? defaultPort(base)
        return host == baseHost && urlPort == basePort && (url.scheme?.lowercased() == base.scheme?.lowercased())
    }

    static func resolve(_ pathOrURL: String, base: URL) -> URL? {
        if let absolute = URL(string: pathOrURL), absolute.scheme != nil {
            return absolute
        }
        return URL(string: pathOrURL, relativeTo: base)?.absoluteURL
    }

    private static var launchOverride: String? {
        let args = ProcessInfo.processInfo.arguments
        if let index = args.firstIndex(of: "-serverURL"), args.indices.contains(index + 1) {
            return args[index + 1]
        }
        return ProcessInfo.processInfo.environment["ANI365_SERVER_URL"]
    }

    private static func defaultPort(_ url: URL) -> Int {
        url.scheme?.lowercased() == "https" ? 443 : 80
    }
}
