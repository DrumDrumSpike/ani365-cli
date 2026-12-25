import SwiftUI

struct SettingsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var server = ServerSettings.urlString

    var body: some View {
        NavigationStack {
            Form {
                Section("Сервер") {
                    TextField("https://…", text: $server)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                    Button("Сохранить адрес") {
                        model.saveServerURL(server)
                    }
                }
                Section {
                    Button("Выйти", role: .destructive) {
                        Task { await model.signOut() }
                    }
                    .accessibilityIdentifier("sign-out")
                }
            }
            .navigationTitle("Настройки")
        }
    }
}
