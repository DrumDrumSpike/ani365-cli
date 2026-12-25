import Foundation

enum LocalDownloadPhase: String, Codable, Equatable {
    case queued
    case waitingForServer
    case requestingTicket
    case downloading
    case paused
    case completed
    case failed
    case cancelled
}

struct LocalDownload: Codable, Equatable, Identifiable {
    var id: String
    var userId: Int
    var seriesId: Int
    var episodeId: Int
    var episodeNumber: String
    var seriesTitle: String
    var translationId: Int
    var quality: Int
    var jobId: String?
    var phase: LocalDownloadPhase
    var ticketPath: String?
    var ticketExpiresAt: Date?
    var bytesReceived: Int64
    var totalBytes: Int64
    var localFileName: String?
    var errorMessage: String?
    var createdAt: Date
    var updatedAt: Date

    var progress: Double {
        guard totalBytes > 0 else { return 0 }
        return min(1, Double(bytesReceived) / Double(totalBytes))
    }

    var isActive: Bool {
        switch phase {
        case .queued, .waitingForServer, .requestingTicket, .downloading:
            return true
        default:
            return false
        }
    }
}

enum DownloadEvent: Equatable {
    case enqueued
    case serverStatus(String)
    case ticketIssued(path: String, expiresAt: Date, now: Date)
    case ticketRejected(now: Date)
    case downloadProgress(received: Int64, total: Int64)
    case downloadFinished(fileName: String)
    case downloadFailed(String)
    case cancel
    case retry
    case appRestart(now: Date, fileExists: Bool)
}

enum DownloadStateMachine {
    static func reduce(_ item: LocalDownload, event: DownloadEvent, now: Date = Date()) -> LocalDownload {
        var next = item
        next.updatedAt = now
        switch event {
        case .enqueued:
            next.phase = .queued
            next.errorMessage = nil
        case .serverStatus(let status):
            switch status {
            case "queued", "preparing":
                next.phase = .waitingForServer
            case "ready":
                next.phase = .requestingTicket
            case "failed", "cancelled", "expired":
                next.phase = .failed
                next.errorMessage = serverFailure(status)
            default:
                next.phase = .waitingForServer
            }
        case .ticketIssued(let path, let expiresAt, let issuedAt):
            next.ticketPath = path
            next.ticketExpiresAt = expiresAt
            if expiresAt <= issuedAt {
                next.phase = .requestingTicket
                next.ticketPath = nil
            } else {
                next.phase = .downloading
            }
        case .ticketRejected:
            next.ticketPath = nil
            next.ticketExpiresAt = nil
            next.phase = .requestingTicket
        case .downloadProgress(let received, let total):
            next.phase = .downloading
            next.bytesReceived = received
            if total > 0 { next.totalBytes = total }
        case .downloadFinished(let fileName):
            next.phase = .completed
            next.localFileName = fileName
            next.ticketPath = nil
            next.ticketExpiresAt = nil
            next.errorMessage = nil
            if next.totalBytes > 0 { next.bytesReceived = next.totalBytes }
        case .downloadFailed(let message):
            next.phase = .failed
            next.errorMessage = message
        case .cancel:
            next.phase = .cancelled
            next.ticketPath = nil
            next.ticketExpiresAt = nil
        case .retry:
            next.errorMessage = nil
            next.ticketPath = nil
            next.ticketExpiresAt = nil
            if next.jobId == nil {
                next.phase = .queued
            } else if next.localFileName != nil {
                next.phase = .completed
            } else {
                next.phase = .waitingForServer
            }
        case .appRestart(let restartAt, let fileExists):
            if next.phase == .completed {
                if !fileExists {
                    next.phase = .failed
                    next.localFileName = nil
                    next.errorMessage = "Файл не найден. Скачайте серию снова."
                }
            } else if next.phase == .cancelled {
                break
            } else if next.phase == .failed {
                break
            } else if fileExists, next.localFileName != nil {
                next.phase = .completed
            } else if next.phase == .downloading || next.phase == .requestingTicket || next.phase == .paused {
                if let expires = next.ticketExpiresAt, expires > restartAt, next.ticketPath != nil {
                    next.phase = .downloading
                } else {
                    next.ticketPath = nil
                    next.ticketExpiresAt = nil
                    next.phase = next.jobId == nil ? .queued : .requestingTicket
                }
            } else if next.phase == .waitingForServer || next.phase == .queued {
                next.phase = next.jobId == nil ? .queued : .waitingForServer
            }
        }
        return next
    }

    static func ticketIsValid(_ item: LocalDownload, now: Date) -> Bool {
        guard let path = item.ticketPath, !path.isEmpty, let expires = item.ticketExpiresAt else { return false }
        return expires > now
    }

    private static func serverFailure(_ status: String) -> String {
        switch status {
        case "failed": return "Сервер не смог подготовить файл."
        case "cancelled": return "Подготовка на сервере отменена."
        case "expired": return "Срок хранения файла на сервере истёк."
        default: return "Загрузка не удалась."
        }
    }
}
