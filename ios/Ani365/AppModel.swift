import Foundation
import Combine
import UIKit

@MainActor
final class AppModel: ObservableObject {
    @Published var sessionState: SessionState = .signedOut
    @Published var library: LibraryResponse?
    @Published var selectedTitle: TitleDetail?
    @Published var errorMessage: String?
    @Published var playerRequest: PlaybackRequest?
    @Published var serverURLText: String = ServerSettings.urlString

    let api = APIClient()
    let tokens: TokenStore = KeychainTokenStore()
    let downloads = DownloadManager.shared
    private(set) var session: SessionController!
    private var progressStore: OfflineProgressStore
    private var lastServerUpdatedAt: [Int: Double] = [:]
    private var progressPump: Task<Void, Never>?
    private var cancellables: Set<AnyCancellable> = []

    init() {
        let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("ani365", isDirectory: true)
        try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        progressStore = OfflineProgressStore(directory: root)
        session = SessionController(tokens: tokens, api: api)
        api.baseURL = ServerSettings.url
        sessionState = session.state
        downloads.objectWillChange.sink { [weak self] _ in
            self?.objectWillChange.send()
        }.store(in: &cancellables)
        NotificationCenter.default.publisher(for: UIApplication.willEnterForegroundNotification)
            .sink { [weak self] _ in
                Task { await self?.flushOfflineProgress() }
            }
            .store(in: &cancellables)
    }

    var userId: Int { session.userId ?? 0 }

    func bootstrap() async {
        api.baseURL = ServerSettings.url
        AuthProxy.shared.start(api: api)
        await session.restore()
        sessionState = session.state
        if case .signedIn = session.state {
            downloads.configure(api: api, userId: userId)
            await refreshLibrary()
            await flushOfflineProgress()
        }
    }

    func saveServerURL(_ text: String) {
        ServerSettings.urlString = text
        serverURLText = ServerSettings.urlString
        api.baseURL = ServerSettings.url
    }

    func signIn(code: String) async {
        errorMessage = nil
        api.baseURL = ServerSettings.url
        do {
            let device = UIDevice.current.userInterfaceIdiom == .pad ? "iPad" : "iPhone"
            try await session.signIn(code: code, deviceName: device)
            sessionState = session.state
            downloads.configure(api: api, userId: userId)
            await refreshLibrary()
        } catch let error as APIClientError {
            errorMessage = error.userMessage
            sessionState = session.state
        } catch TokenStoreError.unwritable {
            errorMessage = "Не удалось сохранить ключ устройства."
        } catch {
            errorMessage = "Не удалось войти."
        }
    }

    func signOut() async {
        await session.signOut()
        sessionState = session.state
        library = nil
        selectedTitle = nil
    }

    func refreshLibrary() async {
        do {
            let data = try await api.library()
            library = data
            cacheLibrary(data)
            for item in data.allTitles {
                if let updated = item.playback?.updatedAt {
                    lastServerUpdatedAt[item.seriesId] = updated
                }
            }
            sessionState = session.state
        } catch APIClientError.unauthorized {
            session.handleUnauthorized()
            sessionState = session.state
        } catch APIClientError.forbidden {
            session.handleForbidden()
            sessionState = session.state
        } catch {
            if library == nil, let cached = loadCachedLibrary() {
                library = cached
            } else if library == nil {
                errorMessage = (error as? APIClientError)?.userMessage ?? "Не удалось загрузить список."
            }
        }
    }

    func openTitle(_ seriesId: Int) async {
        do {
            selectedTitle = try await api.title(seriesId: seriesId)
            if let updated = selectedTitle?.playback?.updatedAt {
                lastServerUpdatedAt[seriesId] = updated
            }
        } catch APIClientError.unauthorized {
            session.handleUnauthorized()
            sessionState = session.state
        } catch APIClientError.forbidden {
            session.handleForbidden()
            sessionState = session.state
        } catch {
            errorMessage = (error as? APIClientError)?.userMessage ?? "Не удалось открыть тайтл."
        }
    }

    func resolvePlayback(_ request: PlaybackRequest) async throws -> ResolvedPlayback {
        if let path = request.offlinePath {
            return ResolvedPlayback(url: URL(fileURLWithPath: path), startAt: request.startAt, subtitleFile: nil)
        }
        if let local = downloads.completedFile(seriesId: request.seriesId, episodeId: request.episodeId, userId: userId) {
            return ResolvedPlayback(url: local, startAt: request.startAt, subtitleFile: nil)
        }
        guard let translationId = request.translationId, let quality = request.quality else {
            throw APIClientError.http(422, "Сначала выберите перевод и качество.")
        }
        let play = try await api.play(
            seriesId: request.seriesId,
            episodeId: request.episodeId,
            translationId: translationId,
            quality: quality
        )
        var subtitleFile: URL?
        if let subtitle = play.subtitleUrl, let base = api.baseURL, let remote = ServerSettings.resolve(subtitle, base: base) {
            let data = try await api.fetchData(from: remote)
            let file = FileManager.default.temporaryDirectory.appendingPathComponent("ani365-\(request.episodeId).ass")
            try data.write(to: file, options: .atomic)
            subtitleFile = file
        }
        if let media = URL(string: play.mediaUrl), media.scheme != nil {
            if ServerSettings.isOurServer(media, base: api.baseURL), let proxied = AuthProxy.shared.proxiedURL(for: media) {
                return ResolvedPlayback(url: proxied, startAt: request.startAt, subtitleFile: subtitleFile)
            }
            return ResolvedPlayback(url: media, startAt: request.startAt, subtitleFile: subtitleFile)
        }
        if let proxy = play.proxyUrl, let base = api.baseURL, let remote = ServerSettings.resolve(proxy, base: base),
           let proxied = AuthProxy.shared.proxiedURL(for: remote) {
            return ResolvedPlayback(url: proxied, startAt: request.startAt, subtitleFile: subtitleFile)
        }
        throw APIClientError.http(502, "Нет ссылки на видео.")
    }

    func beginProgressPump(controller: VLCPlayerController, request: PlaybackRequest) {
        progressPump?.cancel()
        progressPump = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 10_000_000_000)
                await self?.saveProgress(from: controller, request: request, ended: false)
            }
        }
    }

    func saveProgress(from controller: VLCPlayerController, request: PlaybackRequest, ended: Bool) async {
        let position = controller.position
        let duration = controller.duration
        guard duration > 0 || position > 0 else { return }
        let pending = PendingProgress(
            seriesId: request.seriesId,
            episodeId: request.episodeId,
            positionSeconds: position,
            durationSeconds: duration,
            ended: ended,
            recordedAt: Date(),
            lastKnownServerUpdatedAt: lastServerUpdatedAt[request.seriesId]
        )
        var queue = progressStore.load()
        queue = OfflineProgressQueue.upsert(queue, incoming: pending)
        progressStore.save(queue)
        await flushOfflineProgress()
    }

    func flushOfflineProgress() async {
        let queue = progressStore.load()
        guard !queue.isEmpty else { return }
        var remaining: [PendingProgress] = []
        for item in queue {
            do {
                let detail = try await api.title(seriesId: item.seriesId)
                switch OfflineProgressQueue.decide(pending: item, server: detail.playback) {
                case .discardBecauseServerIsNewer:
                    continue
                case .send:
                    let result = try await api.reportProgress(
                        seriesId: item.seriesId,
                        episodeId: item.episodeId,
                        position: item.positionSeconds,
                        duration: item.durationSeconds,
                        ended: item.ended
                    )
                    if let updated = result.updatedAt {
                        lastServerUpdatedAt[item.seriesId] = updated
                    }
                }
            } catch APIClientError.transport {
                remaining.append(item)
            } catch APIClientError.unauthorized {
                remaining.append(item)
                session.handleUnauthorized()
                sessionState = .signedOut
            } catch APIClientError.forbidden {
                remaining.append(item)
                session.handleForbidden()
                sessionState = .accessRemoved
            } catch {
                remaining.append(item)
            }
        }
        progressStore.save(remaining)
    }

    func playNext(after request: PlaybackRequest) async {
        guard let nextId = request.nextEpisodeId else { return }
        playerRequest = nil
        await openTitle(request.seriesId)
        if let episode = selectedTitle?.episodes.first(where: { $0.id == nextId }) {
            await playEpisode(episode, preferOffline: request.offlinePath != nil)
        }
    }

    func playEpisode(_ episode: Episode, translationId: Int?, quality: Int?, startAt: Double, offline: Bool) {
        let next = nextStoryEpisode(after: episode)
        let path = offline ? downloads.completedFile(seriesId: selectedTitle?.item.seriesId ?? 0, episodeId: episode.id, userId: userId)?.path : nil
        playerRequest = PlaybackRequest(
            seriesId: selectedTitle?.item.seriesId ?? 0,
            episodeId: episode.id,
            translationId: translationId,
            quality: quality,
            title: "\(selectedTitle?.item.title ?? "") · серия \(episode.number)",
            startAt: startAt,
            nextEpisodeId: next?.id,
            offlinePath: path
        )
    }

    func playEpisode(_ episode: Episode, preferOffline: Bool) async {
        guard let title = selectedTitle else { return }
        if preferOffline, downloads.completedFile(seriesId: title.item.seriesId, episodeId: episode.id, userId: userId) != nil {
            let start = resumePosition(for: episode, playback: title.playback)
            playEpisode(episode, translationId: nil, quality: nil, startAt: start, offline: true)
            return
        }
        do {
            let continuation = try await api.continuation(seriesId: title.item.seriesId, episodeId: episode.id)
            if continuation.matched, let translationId = continuation.translationId, let quality = continuation.quality {
                let start = resumePosition(for: episode, playback: title.playback)
                playEpisode(episode, translationId: translationId, quality: quality, startAt: start, offline: false)
                return
            }
        } catch {
            // Fall through to the downloaded file if the network is gone.
        }
        if downloads.completedFile(seriesId: title.item.seriesId, episodeId: episode.id, userId: userId) != nil {
            playEpisode(episode, translationId: nil, quality: nil, startAt: resumePosition(for: episode, playback: title.playback), offline: true)
        }
    }

    func resumePosition(for episode: Episode, playback: Playback?) -> Double {
        if let pending = progressStore.load().first(where: {
            $0.seriesId == (selectedTitle?.item.seriesId ?? 0) && $0.episodeId == episode.id && !$0.ended
        }), pending.positionSeconds > 1 {
            return pending.positionSeconds
        }
        guard let playback, playback.episodeId == episode.id, !episode.watched else { return 0 }
        return playback.positionSeconds ?? 0
    }

    func localResume(seriesId: Int, episodeId: Int) -> Double {
        if let pending = progressStore.load().first(where: {
            $0.seriesId == seriesId && $0.episodeId == episodeId && !$0.ended
        }), pending.positionSeconds > 1 {
            return pending.positionSeconds
        }
        let playback = selectedTitle?.item.seriesId == seriesId
            ? selectedTitle?.playback
            : library?.allTitles.first(where: { $0.seriesId == seriesId })?.playback
        guard let playback, playback.episodeId == episodeId else { return 0 }
        return playback.positionSeconds ?? 0
    }

    func nextStoryEpisode(after episode: Episode) -> Episode? {
        guard let episodes = selectedTitle?.episodes else { return nil }
        let story = episodes.filter { !$0.extra }
        guard let index = story.firstIndex(where: { $0.id == episode.id }) else { return nil }
        return story.indices.contains(index + 1) ? story[index + 1] : nil
    }

    func resolvedPoster(_ raw: String?) -> String? {
        guard let raw, !raw.isEmpty else { return nil }
        if let absolute = URL(string: raw), absolute.scheme != nil {
            return raw
        }
        guard let base = api.baseURL else { return raw }
        return ServerSettings.resolve(raw, base: base)?.absoluteString
    }

    private func cacheLibrary(_ data: LibraryResponse) {
        let url = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("ani365/library.json")
        if let encoded = try? JSONEncoder().encode(data) {
            try? encoded.write(to: url, options: .atomic)
        }
    }

    private func loadCachedLibrary() -> LibraryResponse? {
        let url = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("ani365/library.json")
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(LibraryResponse.self, from: data)
    }
}
