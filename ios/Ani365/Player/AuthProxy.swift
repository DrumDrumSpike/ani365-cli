import Foundation
import Network

/// Local loopback proxy so VLC can read our authenticated stream and subtitle
/// URLs. The bearer token stays in this process and is added only when the
/// destination host is our own server. Bytes are forwarded as they arrive so a
/// long episode is not held in memory.
final class AuthProxy {
    static let shared = AuthProxy()

    private var listener: NWListener?
    private(set) var port: UInt16 = 0
    private var api: APIClient?
    private let queue = DispatchQueue(label: "app.ani365.auth-proxy")
    private var streams: [ObjectIdentifier: StreamPipe] = [:]

    func start(api: APIClient) {
        self.api = api
        guard listener == nil else { return }
        do {
            let listener = try NWListener(using: .tcp, on: .any)
            listener.newConnectionHandler = { [weak self] connection in
                self?.handle(connection)
            }
            listener.stateUpdateHandler = { [weak self] state in
                if case .ready = state, let port = listener.port?.rawValue {
                    self?.port = port
                }
            }
            listener.start(queue: queue)
            self.listener = listener
        } catch {
            listener = nil
        }
    }

    func proxiedURL(for serverURL: URL) -> URL? {
        guard port != 0 else { return nil }
        var components = URLComponents()
        components.scheme = "http"
        components.host = "127.0.0.1"
        components.port = Int(port)
        components.path = "/fetch"
        components.queryItems = [URLQueryItem(name: "u", value: serverURL.absoluteString)]
        return components.url
    }

    private func handle(_ connection: NWConnection) {
        connection.start(queue: queue)
        receive(connection, buffer: Data())
    }

    private func receive(_ connection: NWConnection, buffer: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 64 * 1024) { [weak self] data, _, isComplete, error in
            guard let self else { return }
            var next = buffer
            if let data { next.append(data) }
            if let range = next.range(of: Data("\r\n\r\n".utf8)) {
                let headerData = next.subdata(in: next.startIndex..<range.lowerBound)
                self.respond(connection, headerData: headerData)
                return
            }
            if isComplete || error != nil {
                connection.cancel()
                return
            }
            self.receive(connection, buffer: next)
        }
    }

    private func respond(_ connection: NWConnection, headerData: Data) {
        guard let header = String(data: headerData, encoding: .utf8) else {
            connection.cancel()
            return
        }
        let lines = header.split(separator: "\r\n", omittingEmptySubsequences: false)
        guard let requestLine = lines.first else {
            connection.cancel()
            return
        }
        let parts = requestLine.split(separator: " ")
        guard parts.count >= 2, let target = URL(string: String(parts[1]), relativeTo: URL(string: "http://127.0.0.1")) else {
            connection.cancel()
            return
        }
        let query = URLComponents(url: target, resolvingAgainstBaseURL: true)
        guard let encoded = query?.queryItems?.first(where: { $0.name == "u" })?.value,
              let remote = URL(string: encoded),
              let api,
              ServerSettings.isOurServer(remote, base: api.baseURL) else {
            sendStatus(connection, 403, body: "forbidden")
            return
        }
        var request = api.authorizedRequest(for: remote)
        if let range = lines.first(where: { $0.lowercased().hasPrefix("range:") }) {
            let value = range.split(separator: ":", maxSplits: 1).last?.trimmingCharacters(in: .whitespaces)
            if let value { request.setValue(value, forHTTPHeaderField: "Range") }
        }
        let pipe = StreamPipe(connection: connection, queue: queue) { [weak self] pipe in
            self?.queue.async {
                self?.streams[ObjectIdentifier(pipe)] = nil
            }
        }
        streams[ObjectIdentifier(pipe)] = pipe
        pipe.start(request)
    }

    private func sendStatus(_ connection: NWConnection, _ code: Int, body: String) {
        let text = "HTTP/1.1 \(code) ERR\r\nContent-Length: \(body.utf8.count)\r\nConnection: close\r\n\r\n\(body)"
        connection.send(content: Data(text.utf8), completion: .contentProcessed { _ in
            connection.cancel()
        })
    }
}

private final class StreamPipe: NSObject, URLSessionDataDelegate {
    private let connection: NWConnection
    private let queue: DispatchQueue
    private let onFinish: (StreamPipe) -> Void
    private var session: URLSession?
    private var headerSent = false
    private var finished = false

    init(connection: NWConnection, queue: DispatchQueue, onFinish: @escaping (StreamPipe) -> Void) {
        self.connection = connection
        self.queue = queue
        self.onFinish = onFinish
    }

    func start(_ request: URLRequest) {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 60
        config.timeoutIntervalForResource = 60 * 60
        let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        self.session = session
        session.dataTask(with: request).resume()
    }

    func urlSession(
        _ session: URLSession,
        dataTask: URLSessionDataTask,
        didReceive response: URLResponse,
        completionHandler: @escaping (URLSession.ResponseDisposition) -> Void
    ) {
        guard let http = response as? HTTPURLResponse else {
            fail(502, "bad gateway")
            completionHandler(.cancel)
            return
        }
        var header = "HTTP/1.1 \(http.statusCode) \(HTTPURLResponse.localizedString(forStatusCode: http.statusCode))\r\n"
        if let type = http.value(forHTTPHeaderField: "Content-Type") {
            header += "Content-Type: \(type)\r\n"
        }
        if let range = http.value(forHTTPHeaderField: "Content-Range") {
            header += "Content-Range: \(range)\r\n"
        }
        if let length = http.value(forHTTPHeaderField: "Content-Length") {
            header += "Content-Length: \(length)\r\n"
        }
        header += "Accept-Ranges: bytes\r\n"
        header += "Connection: close\r\n\r\n"
        headerSent = true
        connection.send(content: Data(header.utf8), completion: .contentProcessed { [weak self] error in
            if error != nil { self?.finish() }
        })
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        connection.send(content: data, completion: .contentProcessed { [weak self] error in
            if error != nil { self?.finish() }
        })
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if error != nil, !headerSent {
            fail(502, "bad gateway")
            return
        }
        finish()
    }

    private func fail(_ code: Int, _ body: String) {
        let text = "HTTP/1.1 \(code) ERR\r\nContent-Length: \(body.utf8.count)\r\nConnection: close\r\n\r\n\(body)"
        connection.send(content: Data(text.utf8), completion: .contentProcessed { [weak self] _ in
            self?.finish()
        })
    }

    private func finish() {
        queue.async { [weak self] in
            guard let self, !self.finished else { return }
            self.finished = true
            self.session?.finishTasksAndInvalidate()
            self.session = nil
            self.connection.cancel()
            self.onFinish(self)
        }
    }
}
