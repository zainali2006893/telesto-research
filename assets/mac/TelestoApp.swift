import AppKit
import Foundation
import WebKit

class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var server: Process?
    var port: Int = 8765
    var podRoot: String = ""

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMenus()
        podRoot = resolvePodRoot()
        // If the app is already running (./pod in Terminal), show that one instead of starting a second server
        // on the same files: two servers would both refresh prices and run the same queue.
        if serverAnswers(port: 8765) {
            port = 8765
        } else {
            port = pickPort(start: 8765)
            startServer(podRoot: podRoot, port: port)
        }

        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1360, height: 880)
        let width = min(1440, max(1080, screen.width * 0.88))
        let height = min(960, max(720, screen.height * 0.90))
        let rect = NSRect(x: screen.midX - width / 2, y: screen.midY - height / 2, width: width, height: height)

        window = NSWindow(contentRect: rect,
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Telesto Research"
        window.delegate = self
        window.backgroundColor = NSColor.windowBackgroundColor   // follows the Mac's light or dark mode

        let config = WKWebViewConfiguration()
        webView = WKWebView(frame: window.contentView!.bounds, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.uiDelegate = self
        webView.setValue(false, forKey: "drawsBackground")
        window.contentView?.addSubview(webView)
        window.makeKeyAndOrderFront(nil)

        waitAndLoad(attempts: 100)   // up to 20 seconds: the first page reads every company
    }

    func resolvePodRoot() -> String {
        if let configured = Bundle.main.object(forInfoDictionaryKey: "PodRoot") as? String,
           FileManager.default.fileExists(atPath: configured + "/tools/pod_app.py") {
            return configured
        }
        return Bundle.main.bundleURL.deletingLastPathComponent().path
    }

    func serverAnswers(port: Int) -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/stamp") else { return false }
        var ok = false
        let done = DispatchSemaphore(value: 0)
        var req = URLRequest(url: url)
        req.timeoutInterval = 0.6
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 { ok = true }
            done.signal()
        }.resume()
        _ = done.wait(timeout: .now() + 1.0)
        return ok
    }

    func pickPort(start: Int) -> Int {
        for candidate in start..<(start + 20) {
            let sock = socket(AF_INET, SOCK_STREAM, 0)
            if sock < 0 { continue }
            var addr = sockaddr_in()
            addr.sin_family = sa_family_t(AF_INET)
            addr.sin_port = in_port_t(candidate).bigEndian
            addr.sin_addr.s_addr = inet_addr("127.0.0.1")
            let res = withUnsafePointer(to: &addr) {
                $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                    Darwin.bind(sock, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
                }
            }
            close(sock)
            if res == 0 { return candidate }
        }
        return start
    }

    func startServer(podRoot: String, port: Int) {
        let venvPy = podRoot + "/.venv/bin/python"
        let py = FileManager.default.isExecutableFile(atPath: venvPy) ? venvPy : "/usr/bin/python3"
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: py)
        proc.currentDirectoryURL = URL(fileURLWithPath: podRoot)
        proc.arguments = ["tools/pod_app.py", "--no-open", "--port", "\(port)", "--pod", podRoot]
        var env = ProcessInfo.processInfo.environment
        // Finder starts apps with a bare PATH: add the usual places the `claude` command lives, so agent runs work.
        let home = NSHomeDirectory()
        let extraPaths = "\(home)/.local/bin:\(home)/.claude/local:\(home)/.npm-global/bin:/opt/homebrew/bin:/usr/local/bin"
        env["PATH"] = extraPaths + ":" + (env["PATH"] ?? "/usr/bin:/bin")
        proc.environment = env
        // The server's messages go to runs/mac_app.log, so a blank window can be explained.
        let logDir = podRoot + "/runs"
        try? FileManager.default.createDirectory(atPath: logDir, withIntermediateDirectories: true)
        let logPath = logDir + "/mac_app.log"
        FileManager.default.createFile(atPath: logPath, contents: nil)
        if let log = FileHandle(forWritingAtPath: logPath) {
            proc.standardOutput = log
            proc.standardError = log
        }
        try? proc.run()
        server = proc
    }

    func waitAndLoad(attempts: Int) {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/stamp") else { return }
        let task = URLSession.shared.dataTask(with: url) { _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 {
                DispatchQueue.main.async {
                    if let home = URL(string: "http://127.0.0.1:\(self.port)/") {
                        self.webView.load(URLRequest(url: home))
                    }
                }
            } else if attempts > 0 {
                DispatchQueue.global().asyncAfter(deadline: .now() + 0.2) {
                    self.waitAndLoad(attempts: attempts - 1)
                }
            } else {
                DispatchQueue.main.async { self.showStartError() }
            }
        }
        task.resume()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = "Telesto Research"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    // File pickers (the app's "Add files" box) need this in a WKWebView, or nothing opens.
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.begin { result in completionHandler(result == .OK ? panel.urls : nil) }
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "Telesto Research"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        alert.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url { NSWorkspace.shared.open(url) }
        return nil
    }

    func showStartError() {
        let page = """
        <html><body style="font: 14px -apple-system, sans-serif; padding: 40px; max-width: 640px; color: #1C1B18">
        <h2>Telesto Research didn't start</h2>
        <p>The app server in <code>\(podRoot)</code> did not answer within 20 seconds.</p>
        <p>What it printed is in <code>\(podRoot)/runs/mac_app.log</code>.</p>
        <p>To see it working another way, open Terminal and run <code>cd ~/Documents/pod</code> then <code>./pod</code>.</p>
        </body></html>
        """
        webView.loadHTMLString(page, baseURL: nil)
    }

    @objc func reloadPage(_ sender: Any?) { webView?.reload() }

    @objc func openInBrowser(_ sender: Any?) {
        if let url = webView?.url, url.scheme == "http" { NSWorkspace.shared.open(url) }
    }

    func setupMenus() {
        let bar = NSMenu()
        let appItem = NSMenuItem()
        bar.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quit Telesto Research", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let editItem = NSMenuItem()
        bar.addItem(editItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        let viewItem = NSMenuItem()
        bar.addItem(viewItem)
        let viewMenu = NSMenu(title: "View")
        viewMenu.addItem(withTitle: "Reload", action: #selector(reloadPage(_:)), keyEquivalent: "r")
        viewMenu.addItem(withTitle: "Open in Browser", action: #selector(openInBrowser(_:)), keyEquivalent: "O")
        viewMenu.addItem(NSMenuItem.separator())
        viewMenu.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        viewItem.submenu = viewMenu

        NSApp.mainMenu = bar
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        if let s = server, s.isRunning { s.terminate() }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.activate(ignoringOtherApps: true)
app.run()
