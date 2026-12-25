import SwiftUI
import UIKit

struct PosterView: View {
    @EnvironmentObject private var model: AppModel
    let urlString: String?
    var width: CGFloat = 72
    var height: CGFloat = 108

    @State private var image: UIImage?

    var body: some View {
        Group {
            if let image {
                Image(uiImage: image).resizable().scaledToFill()
            } else if let urlString, let url = URL(string: urlString),
                      !ServerSettings.isOurServer(url, base: model.api.baseURL) {
                AsyncImage(url: url) { phase in
                    switch phase {
                    case .success(let loaded):
                        loaded.resizable().scaledToFill()
                    default:
                        placeholder
                    }
                }
            } else {
                placeholder
            }
        }
        .frame(width: width, height: height)
        .clipped()
        .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
        .task(id: urlString) {
            await loadAuthenticatedPoster()
        }
    }

    private var placeholder: some View {
        ZStack {
            Color.secondary.opacity(0.2)
            Text("ani365").font(.caption2).foregroundStyle(.secondary)
        }
    }

    private func loadAuthenticatedPoster() async {
        image = nil
        guard let urlString, let url = URL(string: urlString),
              ServerSettings.isOurServer(url, base: model.api.baseURL) else { return }
        do {
            let data = try await model.api.fetchData(from: url)
            image = UIImage(data: data)
        } catch {
            image = nil
        }
    }
}
