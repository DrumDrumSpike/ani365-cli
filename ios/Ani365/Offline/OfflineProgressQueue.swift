import Foundation

struct PendingProgress: Codable, Equatable, Identifiable {
    var seriesId: Int
    var episodeId: Int
    var positionSeconds: Double
    var durationSeconds: Double
    var ended: Bool
    var recordedAt: Date
    var lastKnownServerUpdatedAt: Double?

    var id: String { "\(seriesId)" }
}

enum OfflineProgressDecision: Equatable {
    case send
    case discardBecauseServerIsNewer
}

enum OfflineProgressQueue {
    static func upsert(_ items: [PendingProgress], incoming: PendingProgress) -> [PendingProgress] {
        var next = items.filter { $0.seriesId != incoming.seriesId }
        next.append(incoming)
        return next.sorted { $0.seriesId < $1.seriesId }
    }

    /// Keep a newer position from another device. Send only when our offline
    /// sample is still the latest known change for this title.
    static func decide(pending: PendingProgress, server: Playback?) -> OfflineProgressDecision {
        guard let server else { return .send }
        let serverUpdated = server.updatedAt ?? 0
        if let known = pending.lastKnownServerUpdatedAt, serverUpdated > known + 0.001 {
            return .discardBecauseServerIsNewer
        }
        if pending.lastKnownServerUpdatedAt == nil, serverUpdated > pending.recordedAt.timeIntervalSince1970 + 0.001 {
            return .discardBecauseServerIsNewer
        }
        return .send
    }

    static func applying(
        queue: [PendingProgress],
        serverBySeries: [Int: Playback?]
    ) -> (send: [PendingProgress], keep: [PendingProgress]) {
        var send: [PendingProgress] = []
        var keep: [PendingProgress] = []
        for item in queue {
            switch decide(pending: item, server: serverBySeries[item.seriesId] ?? nil) {
            case .send:
                send.append(item)
            case .discardBecauseServerIsNewer:
                break
            }
        }
        return (send, keep)
    }
}

final class OfflineProgressStore {
    private let url: URL
    private let encoder = JSONEncoder()
    private let decoder = JSONDecoder()

    init(directory: URL) {
        self.url = directory.appendingPathComponent("offline-progress.json")
        encoder.dateEncodingStrategy = .secondsSince1970
        decoder.dateDecodingStrategy = .secondsSince1970
    }

    func load() -> [PendingProgress] {
        guard let data = try? Data(contentsOf: url) else { return [] }
        return (try? decoder.decode([PendingProgress].self, from: data)) ?? []
    }

    func save(_ items: [PendingProgress]) {
        let data = (try? encoder.encode(items)) ?? Data("[]".utf8)
        try? data.write(to: url, options: .atomic)
    }
}
