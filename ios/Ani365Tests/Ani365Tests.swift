import XCTest
@testable import Ani365

final class SignInTests: XCTestCase {
    func testPairingStoresTokenAndUsesBearerHeader() async throws {
        let tokens = MemoryTokenStore()
        let session = MockURLSession { request in
            XCTAssertEqual(request.url?.path, "/api/app/pair")
            XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
            XCTAssertFalse(request.url?.absoluteString.contains("token") ?? true)
            let body = """
            {"token":"secret-token-value","user_id":42,"device_id":3,"device_name":"iPhone"}
            """.data(using: .utf8)!
            return (200, body)
        }
        let api = APIClient(baseURL: URL(string: "http://127.0.0.1:8765"), tokenProvider: { tokens.readToken() }, session: session.session)
        let controller = await SessionController(tokens: tokens, api: api)
        try await controller.signIn(code: "abcd2345", deviceName: "iPhone")
        XCTAssertEqual(tokens.readToken(), "secret-token-value")
        let state = await controller.state
        XCTAssertEqual(state, .signedIn(userId: 42))
    }

    func testInvalidCodeDoesNotStoreToken() async {
        let tokens = MemoryTokenStore()
        let session = MockURLSession { _ in
            (401, #"{"detail":"Код недействителен."}"#.data(using: .utf8)!)
        }
        let api = APIClient(baseURL: URL(string: "http://127.0.0.1:8765"), tokenProvider: { tokens.readToken() }, session: session.session)
        let controller = await SessionController(tokens: tokens, api: api)
        do {
            try await controller.signIn(code: "ABCD2345", deviceName: "iPhone")
            XCTFail("expected failure")
        } catch {
            XCTAssertNil(tokens.readToken())
        }
    }

    func testUnauthorizedClearsTokenAndKeepsGoing() async {
        let tokens = MemoryTokenStore()
        try? tokens.saveToken("old-token")
        let session = MockURLSession { request in
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer old-token")
            return (401, #"{"detail":"Нужна авторизация."}"#.data(using: .utf8)!)
        }
        let api = APIClient(baseURL: URL(string: "http://127.0.0.1:8765"), tokenProvider: { tokens.readToken() }, session: session.session)
        let controller = await SessionController(tokens: tokens, api: api)
        await controller.restore()
        XCTAssertNil(tokens.readToken())
        let state = await controller.state
        XCTAssertEqual(state, .signedOut)
    }

    func testForbiddenKeepsToken() async {
        let tokens = MemoryTokenStore()
        try? tokens.saveToken("kept-token")
        let session = MockURLSession { _ in
            (403, #"{"detail":"Mini App access is not allowed."}"#.data(using: .utf8)!)
        }
        let api = APIClient(baseURL: URL(string: "http://127.0.0.1:8765"), tokenProvider: { tokens.readToken() }, session: session.session)
        let controller = await SessionController(tokens: tokens, api: api)
        await controller.restore()
        XCTAssertEqual(tokens.readToken(), "kept-token")
        let state = await controller.state
        XCTAssertEqual(state, .accessRemoved)
    }
}

final class APIClientTests: XCTestCase {
    func testBearerIsSentOnlyToOurServer() {
        let api = APIClient(baseURL: URL(string: "https://anime.example.test"), tokenProvider: { "secret-token-value" })
        let ours = api.authorizedRequest(for: URL(string: "https://anime.example.test/api/stream/abc")!)
        XCTAssertEqual(ours.value(forHTTPHeaderField: "Authorization"), "Bearer secret-token-value")
        XCTAssertFalse(ours.url?.absoluteString.contains("secret-token-value") ?? true)

        let cdn = api.authorizedRequest(for: URL(string: "https://cdn.example/video.mkv")!)
        XCTAssertNil(cdn.value(forHTTPHeaderField: "Authorization"))
    }

    func testLibraryDecoding() async throws {
        let payload = """
        {"items":[{"series_id":55,"title":"Тестовое аниме","poster_url":"http://127.0.0.1:8765/poster.png"}],
         "continue":[{"series_id":55,"title":"Тестовое аниме","playback":{"episode_id":700,"position_seconds":12,"duration_seconds":24,"updated_at":100}}],
         "new_episodes":[],
         "groups":{"watching":[{"series_id":55,"title":"Тестовое аниме"}]}}
        """.data(using: .utf8)!
        let session = MockURLSession { request in
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer tok")
            return (200, payload)
        }
        let api = APIClient(baseURL: URL(string: "http://127.0.0.1:8765"), tokenProvider: { "tok" }, session: session.session)
        let library = try await api.library()
        XCTAssertEqual(library.items.first?.seriesId, 55)
        XCTAssertEqual(library.continueWatching.first?.playback?.positionSeconds, 12)
        XCTAssertEqual(library.allTitles.count, 1)
    }
}

final class DownloadStateMachineTests: XCTestCase {
    func testExpiredTicketRequestsAFreshOneAfterRestart() {
        let now = Date(timeIntervalSince1970: 1_000)
        var item = sample(phase: .downloading)
        item.jobId = "job-1"
        item.ticketPath = "/api/download/old"
        item.ticketExpiresAt = now.addingTimeInterval(-1)
        let restarted = DownloadStateMachine.reduce(item, event: .appRestart(now: now, fileExists: false))
        XCTAssertEqual(restarted.phase, .requestingTicket)
        XCTAssertNil(restarted.ticketPath)
    }

    func testValidTicketSurvivesRestart() {
        let now = Date(timeIntervalSince1970: 1_000)
        var item = sample(phase: .downloading)
        item.jobId = "job-1"
        item.ticketPath = "/api/download/live"
        item.ticketExpiresAt = now.addingTimeInterval(120)
        let restarted = DownloadStateMachine.reduce(item, event: .appRestart(now: now, fileExists: false))
        XCTAssertEqual(restarted.phase, .downloading)
        XCTAssertEqual(restarted.ticketPath, "/api/download/live")
    }

    func testCompletedFileSurvivesRestart() {
        var item = sample(phase: .completed)
        item.localFileName = "55-700-1080.mkv"
        let restarted = DownloadStateMachine.reduce(item, event: .appRestart(now: Date(), fileExists: true))
        XCTAssertEqual(restarted.phase, .completed)
    }

    func testReadyServerStatusAsksForTicket() {
        var item = sample(phase: .waitingForServer)
        item.jobId = "job-1"
        let next = DownloadStateMachine.reduce(item, event: .serverStatus("ready"))
        XCTAssertEqual(next.phase, .requestingTicket)
    }

    private func sample(phase: LocalDownloadPhase) -> LocalDownload {
        LocalDownload(
            id: "1", userId: 42, seriesId: 55, episodeId: 700, episodeNumber: "1",
            seriesTitle: "Тест", translationId: 800, quality: 1080, jobId: nil, phase: phase,
            ticketPath: nil, ticketExpiresAt: nil, bytesReceived: 0, totalBytes: 0,
            localFileName: nil, errorMessage: nil, createdAt: Date(), updatedAt: Date()
        )
    }
}

final class OfflineProgressQueueTests: XCTestCase {
    func testSendsWhenServerHasNotMoved() {
        let pending = PendingProgress(
            seriesId: 55, episodeId: 700, positionSeconds: 18, durationSeconds: 24,
            ended: false, recordedAt: Date(timeIntervalSince1970: 200), lastKnownServerUpdatedAt: 100
        )
        let server = Playback(episodeId: 700, positionSeconds: 5, durationSeconds: 24, updatedAt: 100,
                              translationId: nil, quality: nil, preferenceKind: nil, preferenceLanguage: nil,
                              preferenceStudio: nil, preferenceQuality: nil)
        XCTAssertEqual(OfflineProgressQueue.decide(pending: pending, server: server), .send)
    }

    func testDoesNotOverwriteNewerProgressFromAnotherDevice() {
        let pending = PendingProgress(
            seriesId: 55, episodeId: 700, positionSeconds: 8, durationSeconds: 24,
            ended: false, recordedAt: Date(timeIntervalSince1970: 200), lastKnownServerUpdatedAt: 100
        )
        let server = Playback(episodeId: 700, positionSeconds: 20, durationSeconds: 24, updatedAt: 150,
                              translationId: nil, quality: nil, preferenceKind: nil, preferenceLanguage: nil,
                              preferenceStudio: nil, preferenceQuality: nil)
        XCTAssertEqual(OfflineProgressQueue.decide(pending: pending, server: server), .discardBecauseServerIsNewer)
    }

    func testQueueKeepsLatestSamplePerTitle() {
        let first = PendingProgress(seriesId: 55, episodeId: 700, positionSeconds: 3, durationSeconds: 24, ended: false, recordedAt: Date(), lastKnownServerUpdatedAt: 1)
        let second = PendingProgress(seriesId: 55, episodeId: 700, positionSeconds: 9, durationSeconds: 24, ended: false, recordedAt: Date(), lastKnownServerUpdatedAt: 1)
        let queue = OfflineProgressQueue.upsert([first], incoming: second)
        XCTAssertEqual(queue.count, 1)
        XCTAssertEqual(queue[0].positionSeconds, 9)
    }
}

final class MockURLSession {
    let session: URLSession

    init(handler: @escaping (URLRequest) -> (Int, Data)) {
        MockURLProtocol.handler = handler
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [MockURLProtocol.self]
        session = URLSession(configuration: config)
    }
}

final class MockURLProtocol: URLProtocol {
    static var handler: ((URLRequest) -> (Int, Data))?

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let result = MockURLProtocol.handler?(request) ?? (500, Data())
        let response = HTTPURLResponse(url: request.url!, statusCode: result.0, httpVersion: nil, headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: result.1)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}
