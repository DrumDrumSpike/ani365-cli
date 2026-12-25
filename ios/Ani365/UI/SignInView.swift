import SwiftUI

struct SignInView: View {
    @EnvironmentObject private var model: AppModel
    @State private var code = ""
    @State private var server = ServerSettings.urlString
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Сервер") {
                    TextField("https://…", text: $server)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                        .accessibilityIdentifier("server-url")
                }
                Section("Код из бота") {
                    TextField("8 символов", text: $code)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                        .accessibilityIdentifier("pairing-code")
                    Text("Отправьте боту команду /app и введите полученный код. Он действует 10 минут.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                if let error = model.errorMessage {
                    Section {
                        Text(error).foregroundStyle(.red)
                    }
                }
                Section {
                    Button(busy ? "Входим…" : "Войти") {
                        busy = true
                        model.saveServerURL(server)
                        Task {
                            await model.signIn(code: code)
                            busy = false
                        }
                    }
                    .disabled(busy || code.trimmingCharacters(in: .whitespaces).count < 8 || ServerSettings.normalized(server) == nil)
                    .accessibilityIdentifier("sign-in")
                }
            }
            .navigationTitle("Вход")
        }
    }
}
