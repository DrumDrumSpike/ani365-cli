import SwiftUI

struct RootView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Group {
            switch model.sessionState {
            case .signedOut:
                SignInView()
            case .accessRemoved:
                AccessRemovedView()
            case .signedIn:
                MainTabView()
            }
        }
        .task { await model.bootstrap() }
        .fullScreenCover(item: $model.playerRequest) { request in
            PlayerScreen(request: request)
                .environmentObject(model)
        }
    }
}

struct AccessRemovedView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        NavigationStack {
            VStack(spacing: 16) {
                Text("Доступ снят")
                    .font(.title.bold())
                Text("Этот аккаунт больше не может пользоваться сервисом. Скачанные серии остались на устройстве.")
                    .multilineTextAlignment(.center)
                    .foregroundStyle(.secondary)
                NavigationLink("Открыть загрузки") {
                    DownloadsView()
                }
                Button("Выйти", role: .destructive) {
                    Task { await model.signOut() }
                }
            }
            .padding()
            .navigationTitle("ani365")
        }
    }
}

struct MainTabView: View {
    var body: some View {
        TabView {
            LibraryView()
                .tabItem { Label("Моё", systemImage: "rectangle.stack") }
            DownloadsView()
                .tabItem { Label("Загрузки", systemImage: "arrow.down.circle") }
            SettingsView()
                .tabItem { Label("Настройки", systemImage: "gearshape") }
        }
    }
}
