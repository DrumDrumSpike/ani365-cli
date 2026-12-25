import Foundation

struct PairResponse: Codable, Equatable {
    var token: String
    var userId: Int
    var deviceId: Int
    var deviceName: String

    enum CodingKeys: String, CodingKey {
        case token
        case userId = "user_id"
        case deviceId = "device_id"
        case deviceName = "device_name"
    }
}

struct Profile: Codable, Equatable {
    var userId: Int
    var anime365Connected: Bool
    var shikimoriUrl: String?

    enum CodingKeys: String, CodingKey {
        case userId = "user_id"
        case anime365Connected = "anime365_connected"
        case shikimoriUrl = "shikimori_url"
    }
}

struct Playback: Codable, Equatable {
    var episodeId: Int?
    var positionSeconds: Double?
    var durationSeconds: Double?
    var updatedAt: Double?
    var translationId: Int?
    var quality: Int?
    var preferenceKind: String?
    var preferenceLanguage: String?
    var preferenceStudio: String?
    var preferenceQuality: Int?

    enum CodingKeys: String, CodingKey {
        case episodeId = "episode_id"
        case positionSeconds = "position_seconds"
        case durationSeconds = "duration_seconds"
        case updatedAt = "updated_at"
        case translationId = "translation_id"
        case quality
        case preferenceKind = "preference_kind"
        case preferenceLanguage = "preference_language"
        case preferenceStudio = "preference_studio"
        case preferenceQuality = "preference_quality"
    }
}

struct LibraryItem: Codable, Equatable, Identifiable, Hashable {
    var seriesId: Int
    var title: String
    var year: Int?
    var seriesType: String?
    var posterUrl: String?
    var lastWatchedEpisodeId: Int?
    var lastWatchedEpisodeNumber: String?
    var lastAvailableEpisodeId: Int?
    var lastAvailableEpisodeNumber: String?
    var unseenRelease: Bool?
    var playback: Playback?

    var id: Int { seriesId }

    enum CodingKeys: String, CodingKey {
        case seriesId = "series_id"
        case title, year
        case seriesType = "series_type"
        case posterUrl = "poster_url"
        case lastWatchedEpisodeId = "last_watched_episode_id"
        case lastWatchedEpisodeNumber = "last_watched_episode_number"
        case lastAvailableEpisodeId = "last_available_episode_id"
        case lastAvailableEpisodeNumber = "last_available_episode_number"
        case unseenRelease = "unseen_release"
        case playback
    }

    func hash(into hasher: inout Hasher) { hasher.combine(seriesId) }
}

struct LibraryResponse: Codable, Equatable {
    var items: [LibraryItem]
    var continueWatching: [LibraryItem]
    var newEpisodes: [LibraryItem]
    var groups: [String: [LibraryItem]]?

    enum CodingKeys: String, CodingKey {
        case items
        case continueWatching = "continue"
        case newEpisodes = "new_episodes"
        case groups
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        items = try container.decodeIfPresent([LibraryItem].self, forKey: .items) ?? []
        continueWatching = try container.decodeIfPresent([LibraryItem].self, forKey: .continueWatching) ?? []
        newEpisodes = try container.decodeIfPresent([LibraryItem].self, forKey: .newEpisodes) ?? []
        groups = try container.decodeIfPresent([String: [LibraryItem]].self, forKey: .groups)
    }

    var allTitles: [LibraryItem] {
        if let groups, !groups.isEmpty {
            var seen = Set<Int>()
            var result: [LibraryItem] = []
            for key in ["watching", "rewatching", "planned", "on_hold", "completed", "dropped"] {
                for item in groups[key] ?? [] where seen.insert(item.seriesId).inserted {
                    result.append(item)
                }
            }
            for item in items where seen.insert(item.seriesId).inserted {
                result.append(item)
            }
            return result
        }
        return items
    }
}

struct Episode: Codable, Equatable, Identifiable, Hashable {
    var id: Int
    var number: String
    var title: String
    var type: String
    var extra: Bool
    var watched: Bool
}

struct TitleDetail: Codable, Equatable {
    var item: LibraryItem
    var playback: Playback?
    var episodes: [Episode]
    var nextEpisodeId: Int?
    var storyCount: Int?

    enum CodingKeys: String, CodingKey {
        case item, playback, episodes
        case nextEpisodeId = "next_episode_id"
        case storyCount = "story_count"
    }
}

struct TranslationItem: Codable, Equatable, Identifiable, Hashable {
    var id: Int
    var title: String?
    var type: String?
    var authorsSummary: String?

    enum CodingKeys: String, CodingKey {
        case id, title, type
        case authorsSummary = "authorsSummary"
    }

    var label: String {
        let studio = (authorsSummary ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if !studio.isEmpty { return studio }
        if let title, !title.isEmpty { return title }
        return "Перевод \(id)"
    }
}

struct TranslationGroup: Codable, Equatable, Identifiable {
    var kind: String
    var language: String
    var label: String
    var items: [TranslationItem]
    var id: String { "\(kind)-\(language)-\(label)" }
}

struct TranslationsResponse: Codable, Equatable {
    var groups: [TranslationGroup]
}

struct QualitiesResponse: Codable, Equatable {
    var items: [Int]
}

struct ContinuationResponse: Codable, Equatable {
    var matched: Bool
    var translationId: Int?
    var quality: Int?
    var savedQuality: Int?
    var kind: String?
    var studio: String?
    var label: String?
    var steppedDown: Bool?
    var reason: String?

    enum CodingKeys: String, CodingKey {
        case matched
        case translationId = "translation_id"
        case quality
        case savedQuality = "saved_quality"
        case kind, studio, label
        case steppedDown = "stepped_down"
        case reason
    }
}

struct PlayResponse: Codable, Equatable {
    var mediaUrl: String
    var subtitleUrl: String?
    var proxyUrl: String?
    var episodeNumber: String?

    enum CodingKeys: String, CodingKey {
        case mediaUrl = "media_url"
        case subtitleUrl = "subtitle_url"
        case proxyUrl = "proxy_url"
        case episodeNumber = "episode_number"
    }
}

struct ProgressResponse: Codable, Equatable {
    var episodeId: Int?
    var positionSeconds: Double?
    var durationSeconds: Double?
    var updatedAt: Double?
    var completed: Bool?

    enum CodingKeys: String, CodingKey {
        case episodeId = "episode_id"
        case positionSeconds = "position_seconds"
        case durationSeconds = "duration_seconds"
        case updatedAt = "updated_at"
        case completed
    }
}

struct DownloadJob: Codable, Equatable, Identifiable {
    var id: String
    var seriesId: Int
    var episodeId: Int
    var episodeNumber: String
    var translationId: Int
    var quality: Int
    var status: String
    var filename: String?
    var seriesTitle: String?

    enum CodingKeys: String, CodingKey {
        case id
        case seriesId = "series_id"
        case episodeId = "episode_id"
        case episodeNumber = "episode_number"
        case translationId = "translation_id"
        case quality, status, filename
        case seriesTitle = "series_title"
    }
}

struct DownloadListResponse: Codable, Equatable {
    var items: [DownloadJob]
}

struct DownloadTicket: Codable, Equatable {
    var url: String
    var expiresIn: Int

    enum CodingKeys: String, CodingKey {
        case url
        case expiresIn = "expires_in"
    }
}

struct APIErrorBody: Codable {
    var detail: DetailValue?

    enum DetailValue: Codable {
        case text(String)
        case other

        init(from decoder: Decoder) throws {
            let container = try decoder.singleValueContainer()
            if let text = try? container.decode(String.self) {
                self = .text(text)
            } else {
                self = .other
            }
        }

        func encode(to encoder: Encoder) throws {
            var container = encoder.singleValueContainer()
            switch self {
            case .text(let text): try container.encode(text)
            case .other: try container.encode("error")
            }
        }

        var message: String? {
            if case .text(let text) = self { return text }
            return nil
        }
    }
}
