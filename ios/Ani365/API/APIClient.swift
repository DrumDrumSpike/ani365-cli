import Foundation

enum APIClientError: Error, Equatable {
    case missingServer
    case unauthorized
    case forbidden
    case invalidCode
    case http(Int, String)
    case decoding
    case transport
}

final class APIClient {
    var baseURL: URL?
    var tokenProvider: () -> String?
    var session: URLSession
    var onUnauthorized: (() -> Void)?
    var onForbidden: (() -> Void)?

    init(
        baseURL: URL? = ServerSettings.url,
        tokenProvider: @escaping () -> String? = { nil },
        session: URLSession = .shared
    ) {
        self.baseURL = baseURL
        self.tokenProvider = tokenProvider
        self.session = session
    }

    func pair(code: String, deviceName: String) async throws -> PairResponse {
        try await send(
            path: "/api/app/pair",
            method: "POST",
            body: ["code": code, "device_name": deviceName],
            authorized: false
        )
    }

    func revokeSession() async throws {
        try await sendEmpty(path: "/api/app/session", method: "DELETE", authorized: true)
    }

    func profile() async throws -> Profile {
        try await send(path: "/api/me", method: "GET", authorized: true)
    }

    func library() async throws -> LibraryResponse {
        try await send(path: "/api/library", method: "GET", authorized: true)
    }

    func title(seriesId: Int) async throws -> TitleDetail {
        try await send(path: "/api/library/\(seriesId)", method: "GET", authorized: true)
    }

    func translations(episodeId: Int, seriesId: Int) async throws -> TranslationsResponse {
        try await send(
            path: "/api/episodes/\(episodeId)/translations?series_id=\(seriesId)",
            method: "GET",
            authorized: true
        )
    }

    func qualities(translationId: Int, seriesId: Int) async throws -> QualitiesResponse {
        try await send(
            path: "/api/translations/\(translationId)/qualities?series_id=\(seriesId)",
            method: "GET",
            authorized: true
        )
    }

    func continuation(seriesId: Int, episodeId: Int) async throws -> ContinuationResponse {
        try await send(
            path: "/api/library/\(seriesId)/episodes/\(episodeId)/continuation",
            method: "GET",
            authorized: true
        )
    }

    func play(seriesId: Int, episodeId: Int, translationId: Int, quality: Int) async throws -> PlayResponse {
        try await send(
            path: "/api/play",
            method: "POST",
            body: [
                "series_id": seriesId,
                "episode_id": episodeId,
                "translation_id": translationId,
                "quality": quality,
            ],
            authorized: true
        )
    }

    func reportProgress(
        seriesId: Int,
        episodeId: Int,
        position: Double,
        duration: Double,
        ended: Bool
    ) async throws -> ProgressResponse {
        try await send(
            path: "/api/progress",
            method: "POST",
            body: [
                "series_id": seriesId,
                "episode_id": episodeId,
                "position_seconds": position,
                "duration_seconds": duration,
                "ended": ended,
            ],
            authorized: true
        )
    }

    func createDownload(
        seriesId: Int,
        episodeId: Int,
        translationId: Int,
        quality: Int
    ) async throws -> DownloadJob {
        try await send(
            path: "/api/downloads",
            method: "POST",
            body: [
                "series_id": seriesId,
                "episode_id": episodeId,
                "translation_id": translationId,
                "quality": quality,
                "delivery": "browser",
            ],
            authorized: true
        )
    }

    func downloadJob(id: String) async throws -> DownloadJob {
        try await send(path: "/api/downloads/\(id)", method: "GET", authorized: true)
    }

    func cancelDownload(id: String) async throws {
        try await sendEmpty(path: "/api/downloads/\(id)", method: "DELETE", authorized: true)
    }

    func downloadTicket(id: String) async throws -> DownloadTicket {
        try await send(path: "/api/downloads/\(id)/ticket", method: "POST", authorized: true)
    }

    func authorizedRequest(for url: URL) -> URLRequest {
        var request = URLRequest(url: url)
        if ServerSettings.isOurServer(url, base: baseURL), let token = tokenProvider(), !token.isEmpty {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        return request
    }

    func fetchData(from url: URL) async throws -> Data {
        let request = authorizedRequest(for: url)
        let (data, response) = try await session.data(for: request)
        try validate(response: response, data: data, authorized: ServerSettings.isOurServer(url, base: baseURL))
        return data
    }

    private func send<T: Decodable>(
        path: String,
        method: String,
        body: [String: Any]? = nil,
        authorized: Bool
    ) async throws -> T {
        let (data, _) = try await perform(path: path, method: method, body: body, authorized: authorized)
        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch {
            throw APIClientError.decoding
        }
    }

    private func sendEmpty(path: String, method: String, authorized: Bool) async throws {
        _ = try await perform(path: path, method: method, body: nil, authorized: authorized)
    }

    private func perform(
        path: String,
        method: String,
        body: [String: Any]?,
        authorized: Bool
    ) async throws -> (Data, HTTPURLResponse) {
        guard let baseURL else { throw APIClientError.missingServer }
        guard let url = URL(string: path, relativeTo: baseURL)?.absoluteURL else {
            throw APIClientError.missingServer
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if authorized, let token = tokenProvider(), !token.isEmpty {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch {
            throw APIClientError.transport
        }
        let http = try validate(response: response, data: data, authorized: authorized)
        return (data, http)
    }

    @discardableResult
    private func validate(response: URLResponse, data: Data, authorized: Bool) throws -> HTTPURLResponse {
        guard let http = response as? HTTPURLResponse else { throw APIClientError.transport }
        if (200..<300).contains(http.statusCode) { return http }
        let detail = (try? JSONDecoder().decode(APIErrorBody.self, from: data))?.detail?.message
        if http.statusCode == 401 {
            if authorized {
                onUnauthorized?()
                throw APIClientError.unauthorized
            }
            throw APIClientError.invalidCode
        }
        if http.statusCode == 403 {
            onForbidden?()
            throw APIClientError.forbidden
        }
        throw APIClientError.http(http.statusCode, detail ?? "Не удалось выполнить запрос.")
    }
}

extension APIClientError {
    var userMessage: String {
        switch self {
        case .missingServer: return "Укажите адрес сервера."
        case .unauthorized: return "Нужно войти снова."
        case .forbidden: return "Доступ к сервису снят. Скачанные серии сохранены."
        case .invalidCode: return "Код недействителен."
        case .http(_, let message): return message
        case .decoding: return "Сервер вернул неожиданный ответ."
        case .transport: return "Нет связи с сервером."
        }
    }
}
