import Foundation

enum SessionState: Equatable {
    case signedOut
    case signedIn(userId: Int)
    case accessRemoved
}

@MainActor
final class SessionController {
    private let tokens: TokenStore
    private let api: APIClient
    private(set) var userId: Int?
    private(set) var state: SessionState = .signedOut

    init(tokens: TokenStore, api: APIClient) {
        self.tokens = tokens
        self.api = api
        if tokens.readToken() != nil {
            state = .signedIn(userId: UserDefaults.standard.integer(forKey: "ani365.userId"))
            userId = UserDefaults.standard.object(forKey: "ani365.userId") as? Int
        }
        api.tokenProvider = { [weak tokens] in tokens?.readToken() }
        api.onUnauthorized = { [weak self] in
            Task { @MainActor in self?.handleUnauthorized() }
        }
        api.onForbidden = { [weak self] in
            Task { @MainActor in self?.handleForbidden() }
        }
    }

    var token: String? { tokens.readToken() }

    func restore() async {
        guard tokens.readToken() != nil else {
            state = .signedOut
            return
        }
        do {
            let profile = try await api.profile()
            userId = profile.userId
            UserDefaults.standard.set(profile.userId, forKey: "ani365.userId")
            state = .signedIn(userId: profile.userId)
        } catch APIClientError.unauthorized {
            handleUnauthorized()
        } catch APIClientError.forbidden {
            handleForbidden()
        } catch {
            if let userId {
                state = .signedIn(userId: userId)
            } else {
                state = .signedIn(userId: 0)
            }
        }
    }

    func signIn(code: String, deviceName: String) async throws {
        let normalized = code.replacingOccurrences(of: " ", with: "").uppercased()
        let paired = try await api.pair(code: normalized, deviceName: deviceName)
        try tokens.saveToken(paired.token)
        userId = paired.userId
        UserDefaults.standard.set(paired.userId, forKey: "ani365.userId")
        state = .signedIn(userId: paired.userId)
    }

    func signOut() async {
        do {
            try await api.revokeSession()
        } catch {
            // Local sign-out still proceeds; downloads stay on disk.
        }
        tokens.deleteToken()
        userId = nil
        UserDefaults.standard.removeObject(forKey: "ani365.userId")
        state = .signedOut
    }

    func handleUnauthorized() {
        tokens.deleteToken()
        userId = nil
        UserDefaults.standard.removeObject(forKey: "ani365.userId")
        state = .signedOut
    }

    func handleForbidden() {
        state = .accessRemoved
    }
}
