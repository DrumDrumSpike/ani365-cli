import Foundation
import Combine

@MainActor
final class DownloadManager: NSObject, ObservableObject {
    static let shared = DownloadManager()
    static let sessionIdentifier = "app.ani365.client.downloads"

    @Published private(set) var items: [LocalDownload] = []
    @Published private(set) var usedBytes: Int64 = 0

    private var api: APIClient?
    private var userId: Int = 0
    private var storeURL: URL
    private var filesDirectory: URL
    private var session: URLSession!
    private var tasks: [String: URLSessionDownloadTask] = [:]
    private var backgroundCompletion: (() -> Void)?
    private var pollTask: Task<Void, Never>?
    private let fileManager = FileManager.default

    override init() {
        let root = fileManager.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("ani365", isDirectory: true)
        storeURL = root.appendingPathComponent("downloads.json")
        filesDirectory = root.appendingPathComponent("files", isDirectory: true)
        super.init()
        try? fileManager.createDirectory(at: filesDirectory, withIntermediateDirectories: true)
        let config = URLSessionConfiguration.background(withIdentifier: Self.sessionIdentifier)
        config.sessionSendsLaunchEvents = true
        config.isDiscretionary = false
        config.waitsForConnectivity = true
        session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        load()
        refreshUsedBytes()
    }

    func configure(api: APIClient, userId: Int) {
        self.api = api
        self.userId = userId
        restoreAfterLaunch()
        startPolling()
    }

    func handleBackgroundEvents(identifier: String, completionHandler: @escaping () -> Void) {
        guard identifier == Self.sessionIdentifier else {
            completionHandler()
            return
        }
        backgroundCompletion = completionHandler
    }

    func items(for userId: Int) -> [LocalDownload] {
        items.filter { $0.userId == userId }
    }

    func completedFile(seriesId: Int, episodeId: Int, userId: Int) -> URL? {
        guard let item = items.first(where: {
            $0.userId == userId && $0.seriesId == seriesId && $0.episodeId == episodeId && $0.phase == .completed
        }), let name = item.localFileName else { return nil }
        let url = filesDirectory.appendingPathComponent(name)
        return fileManager.fileExists(atPath: url.path) ? url : nil
    }

    func enqueue(
        seriesId: Int,
        episodeId: Int,
        episodeNumber: String,
        seriesTitle: String,
        translationId: Int,
        quality: Int
    ) async {
        if items.contains(where: {
            $0.userId == userId && $0.seriesId == seriesId && $0.episodeId == episodeId
                && $0.translationId == translationId && $0.quality == quality
                && $0.phase != .cancelled && $0.phase != .failed
        }) {
            return
        }
        var record = LocalDownload(
            id: UUID().uuidString,
            userId: userId,
            seriesId: seriesId,
            episodeId: episodeId,
            episodeNumber: episodeNumber,
            seriesTitle: seriesTitle,
            translationId: translationId,
            quality: quality,
            jobId: nil,
            phase: .queued,
            ticketPath: nil,
            ticketExpiresAt: nil,
            bytesReceived: 0,
            totalBytes: 0,
            localFileName: nil,
            errorMessage: nil,
            createdAt: Date(),
            updatedAt: Date()
        )
        record = DownloadStateMachine.reduce(record, event: .enqueued)
        upsert(record)
        await startJob(record.id)
    }

    func cancel(_ id: String) async {
        guard var item = items.first(where: { $0.id == id }) else { return }
        tasks[id]?.cancel()
        tasks[id] = nil
        if let jobId = item.jobId {
            try? await api?.cancelDownload(id: jobId)
        }
        item = DownloadStateMachine.reduce(item, event: .cancel)
        upsert(item)
        removePartial(for: item)
    }

    func retry(_ id: String) async {
        guard var item = items.first(where: { $0.id == id }) else { return }
        item = DownloadStateMachine.reduce(item, event: .retry)
        upsert(item)
        await startJob(id)
    }

    func delete(_ id: String) {
        guard let item = items.first(where: { $0.id == id }) else { return }
        tasks[id]?.cancel()
        tasks[id] = nil
        if let name = item.localFileName {
            try? fileManager.removeItem(at: filesDirectory.appendingPathComponent(name))
        }
        removePartial(for: item)
        items.removeAll { $0.id == id }
        persist()
        refreshUsedBytes()
    }

    func fileURL(for item: LocalDownload) -> URL? {
        guard let name = item.localFileName else { return nil }
        let url = filesDirectory.appendingPathComponent(name)
        return fileManager.fileExists(atPath: url.path) ? url : nil
    }

    private func restoreAfterLaunch() {
        let now = Date()
        items = items.map { item in
            let exists = item.localFileName.map { fileManager.fileExists(atPath: filesDirectory.appendingPathComponent($0).path) } ?? false
            return DownloadStateMachine.reduce(item, event: .appRestart(now: now, fileExists: exists))
        }
        persist()
        Task { await resumePending() }
    }

    private func resumePending() async {
        for item in items where item.userId == userId && item.isActive {
            await startJob(item.id)
        }
    }

    private func startPolling() {
        pollTask?.cancel()
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.pollServerJobs()
                try? await Task.sleep(nanoseconds: 2_000_000_000)
            }
        }
    }

    private func pollServerJobs() async {
        guard api != nil else { return }
        let waiting = items.filter { $0.userId == userId && ($0.phase == .waitingForServer || $0.phase == .queued) }
        for item in waiting {
            await startJob(item.id)
        }
        let needingTicket = items.filter { $0.userId == userId && $0.phase == .requestingTicket }
        for item in needingTicket {
            await beginDownload(item.id)
        }
    }

    private func startJob(_ id: String) async {
        guard var item = items.first(where: { $0.id == id }), let api else { return }
        do {
            if item.jobId == nil {
                let job = try await api.createDownload(
                    seriesId: item.seriesId,
                    episodeId: item.episodeId,
                    translationId: item.translationId,
                    quality: item.quality
                )
                item.jobId = job.id
                item = DownloadStateMachine.reduce(item, event: .serverStatus(job.status))
                upsert(item)
            }
            guard let jobId = item.jobId else { return }
            if item.phase == .waitingForServer || item.phase == .queued {
                let job = try await api.downloadJob(id: jobId)
                item = DownloadStateMachine.reduce(item, event: .serverStatus(job.status))
                upsert(item)
            }
            if items.first(where: { $0.id == id })?.phase == .requestingTicket {
                await beginDownload(id)
            }
        } catch APIClientError.unauthorized, APIClientError.forbidden {
            return
        } catch {
            if var current = items.first(where: { $0.id == id }) {
                current = DownloadStateMachine.reduce(current, event: .downloadFailed(APIClientError.transport.userMessage))
                upsert(current)
            }
        }
    }

    private func beginDownload(_ id: String) async {
        guard var item = items.first(where: { $0.id == id }), let api, let jobId = item.jobId else { return }
        let now = Date()
        if !DownloadStateMachine.ticketIsValid(item, now: now) {
            do {
                let ticket = try await api.downloadTicket(id: jobId)
                let expires = now.addingTimeInterval(TimeInterval(ticket.expiresIn))
                item = DownloadStateMachine.reduce(
                    item,
                    event: .ticketIssued(path: ticket.url, expiresAt: expires, now: now)
                )
                upsert(item)
            } catch {
                item = DownloadStateMachine.reduce(item, event: .downloadFailed("Не удалось получить ссылку на файл."))
                upsert(item)
                return
            }
        }
        guard let current = items.first(where: { $0.id == id }),
              DownloadStateMachine.ticketIsValid(current, now: Date()),
              let path = current.ticketPath,
              let base = api.baseURL,
              let url = ServerSettings.resolve(path, base: base) else {
            if var retry = items.first(where: { $0.id == id }) {
                retry = DownloadStateMachine.reduce(retry, event: .ticketRejected(now: Date()))
                upsert(retry)
            }
            return
        }
        if tasks[id] != nil { return }
        var request = api.authorizedRequest(for: url)
        let partial = partialURL(for: current)
        if let size = fileSize(partial), size > 0 {
            request.setValue("bytes=\(size)-", forHTTPHeaderField: "Range")
        }
        let task = session.downloadTask(with: request)
        task.taskDescription = id
        tasks[id] = task
        task.resume()
        var downloading = current
        downloading.phase = .downloading
        upsert(downloading)
    }

    private func finishDownload(id: String, tempURL: URL, response: URLResponse?) {
        tasks[id] = nil
        guard var item = items.first(where: { $0.id == id }) else { return }
        let http = response as? HTTPURLResponse
        if let status = http?.statusCode, status == 404 || status == 401 {
            item = DownloadStateMachine.reduce(item, event: .ticketRejected(now: Date()))
            upsert(item)
            Task { await beginDownload(id) }
            return
        }
        if let status = http?.statusCode, !(200...299).contains(status) && status != 206 {
            item = DownloadStateMachine.reduce(item, event: .downloadFailed("Сервер не отдал файл."))
            upsert(item)
            return
        }
        do {
            let partial = partialURL(for: item)
            if http?.statusCode == 206, fileManager.fileExists(atPath: partial.path) {
                let handle = try FileHandle(forWritingTo: partial)
                defer { try? handle.close() }
                try handle.seekToEnd()
                let extra = try Data(contentsOf: tempURL)
                try handle.write(contentsOf: extra)
            } else {
                if fileManager.fileExists(atPath: partial.path) {
                    try fileManager.removeItem(at: partial)
                }
                try fileManager.moveItem(at: tempURL, to: partial)
            }
            let fileName = "\(item.seriesId)-\(item.episodeId)-\(item.quality).mkv"
            let dest = filesDirectory.appendingPathComponent(fileName)
            if fileManager.fileExists(atPath: dest.path) {
                try fileManager.removeItem(at: dest)
            }
            try fileManager.moveItem(at: partial, to: dest)
            item = DownloadStateMachine.reduce(item, event: .downloadFinished(fileName: fileName))
            upsert(item)
            refreshUsedBytes()
        } catch {
            item = DownloadStateMachine.reduce(item, event: .downloadFailed("Не удалось сохранить файл."))
            upsert(item)
        }
    }

    private func upsert(_ item: LocalDownload) {
        if let index = items.firstIndex(where: { $0.id == item.id }) {
            items[index] = item
        } else {
            items.insert(item, at: 0)
        }
        persist()
    }

    private func persist() {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .secondsSince1970
        if let data = try? encoder.encode(items) {
            try? data.write(to: storeURL, options: .atomic)
        }
    }

    private func load() {
        guard let data = try? Data(contentsOf: storeURL) else { return }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .secondsSince1970
        if let decoded = try? decoder.decode([LocalDownload].self, from: data) {
            items = decoded
            return
        }
        decoder.dateDecodingStrategy = .iso8601
        if let decoded = try? decoder.decode([LocalDownload].self, from: data) {
            items = decoded
        }
    }

    private func refreshUsedBytes() {
        let urls = (try? fileManager.contentsOfDirectory(at: filesDirectory, includingPropertiesForKeys: [.fileSizeKey])) ?? []
        usedBytes = urls.reduce(0) { sum, url in
            let size = (try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
            return sum + Int64(size)
        }
    }

    private func partialURL(for item: LocalDownload) -> URL {
        filesDirectory.appendingPathComponent("\(item.id).partial")
    }

    private func removePartial(for item: LocalDownload) {
        try? fileManager.removeItem(at: partialURL(for: item))
    }

    private func fileSize(_ url: URL) -> Int64? {
        guard let values = try? url.resourceValues(forKeys: [.fileSizeKey]), let size = values.fileSize else { return nil }
        return Int64(size)
    }
}

extension DownloadManager: URLSessionDownloadDelegate {
    nonisolated func urlSession(
        _ session: URLSession,
        downloadTask: URLSessionDownloadTask,
        didFinishDownloadingTo location: URL
    ) {
        let id = downloadTask.taskDescription ?? ""
        let destination = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try? FileManager.default.copyItem(at: location, to: destination)
        Task { @MainActor in
            self.finishDownload(id: id, tempURL: destination, response: downloadTask.response)
        }
    }

    nonisolated func urlSession(
        _ session: URLSession,
        downloadTask: URLSessionDownloadTask,
        didWriteData bytesWritten: Int64,
        totalBytesWritten: Int64,
        totalBytesExpectedToWrite: Int64
    ) {
        let id = downloadTask.taskDescription ?? ""
        Task { @MainActor in
            guard var item = self.items.first(where: { $0.id == id }) else { return }
            let received = totalBytesWritten
            let total = totalBytesExpectedToWrite > 0 ? totalBytesExpectedToWrite : item.totalBytes
            item = DownloadStateMachine.reduce(item, event: .downloadProgress(received: received, total: total))
            self.upsert(item)
        }
    }

    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let error, let id = task.taskDescription else { return }
        let ns = error as NSError
        if ns.domain == NSURLErrorDomain && ns.code == NSURLErrorCancelled { return }
        Task { @MainActor in
            guard var item = self.items.first(where: { $0.id == id }), item.phase != .cancelled else { return }
            self.tasks[id] = nil
            if let http = task.response as? HTTPURLResponse, http.statusCode == 404 {
                item = DownloadStateMachine.reduce(item, event: .ticketRejected(now: Date()))
                self.upsert(item)
                await self.beginDownload(id)
                return
            }
            item = DownloadStateMachine.reduce(item, event: .downloadFailed("Загрузка прервалась."))
            self.upsert(item)
        }
    }

    nonisolated func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        Task { @MainActor in
            self.backgroundCompletion?()
            self.backgroundCompletion = nil
        }
    }
}
