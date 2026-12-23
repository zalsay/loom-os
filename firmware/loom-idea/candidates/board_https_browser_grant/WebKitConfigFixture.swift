import AppKit
import Foundation
import Security
import WebKit

// Test-only: an isolated standard WebKit data store and a disposable TLS
// trust anchor in memory. Nothing is installed into user/system keychains.
@MainActor
final class Fixture: NSObject, WKNavigationDelegate {
    private let site: URL
    private let ca: SecCertificate?
    private let mode: String
    private var step = 0
    private let view: WKWebView

    init(site: URL, ca: SecCertificate?, mode: String) {
        self.site = site
        self.ca = ca
        self.mode = mode
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: NSRect(x: 0, y: 0, width: 900, height: 720), configuration: configuration)
        super.init()
        view.navigationDelegate = self
    }

    func start() {
        let path = (mode == "save" || mode == "keep" || mode == "revoked") ? "/fixture-enroll" : "/loom/config"
        guard let url = URL(string: path, relativeTo: site) else { finish(false, "invalid fixture URL") }
        view.load(URLRequest(url: url))
    }

    private func finish(_ ok: Bool, _ label: String) -> Never {
        print(label)
        fflush(stdout)
        exit(ok ? 0 : 1)
    }

    func webView(_ view: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              challenge.protectionSpace.host == site.host, challenge.protectionSpace.port == site.port,
              let anchor = ca, let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        // Hostname and validity stay checked by the SSL policy from WebKit.
        // The test substitutes a disposable CA for the default system roots.
        guard SecTrustSetAnchorCertificates(trust,[anchor] as CFArray) == errSecSuccess,
              SecTrustSetAnchorCertificatesOnly(trust,true) == errSecSuccess,
              SecTrustEvaluateWithError(trust,nil) else {
            completionHandler(.cancelAuthenticationChallenge,nil)
            return
        }
        completionHandler(.useCredential,URLCredential(trust:trust))
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let actual=error as NSError
        if mode == "untrusted" && actual.domain == NSURLErrorDomain &&
            (actual.code == NSURLErrorServerCertificateUntrusted ||
             actual.code == NSURLErrorServerCertificateHasUnknownRoot ||
             actual.code == NSURLErrorSecureConnectionFailed) {
            finish(true,"WebKit denied untrusted test server")
        }
        finish(false,"Unexpected browser load failure \(actual.domain) \(actual.code)")
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        if mode == "untrusted" { finish(false,"Untrusted certificate was accepted") }
        guard view.url?.path == "/loom/config" else { finish(false,"Outside fixture path") }
        if mode == "no-grant" || mode == "revoked" {
            view.evaluateJavaScript("document.body.innerText.includes('Configuration access not granted')") { value,_ in
                self.finish((value as? Bool)==true,"WebKit configuration grant required")
            }
            return
        }
        if step == 0 {
            step = 1
            let action = mode == "save" ? "1" : "0"
            let name = mode == "save" ? "o3" : "o3-mini"
            let key = mode == "save" ? "test-only-WebKit-fixture-key" : ""
            let depth = mode == "save" ? "2" : "3"
            view.evaluateJavaScript("""
              (() => {
                const form = document.querySelector('form[action="/loom/config"]');
                if (!form || form.elements.k.value !== '') return false;
                if (document.cookie.includes('__Host-LoomModelConfig=')) return false;
                form.elements.u.value='https://models.invalid/v1';
                form.elements.m.value='\(name)';
                form.elements.e.value='\(depth)';
                form.elements.r.value='\(action)';
                form.elements.k.value='\(key)';
                form.requestSubmit();
                return true;
              })();
            """) { value, _ in
                if (value as? Bool) != true { self.finish(false,"Native form did not submit") }
            }
            return
        }
        view.evaluateJavaScript("document.body.innerText.includes('Saved.') && !document.body.innerText.includes('test-only-WebKit-fixture-key')") { value,_ in
            self.finish((value as? Bool)==true,"WebKit form returned Saved without echoing key")
        }
    }
}

@main
struct Main {
    @MainActor static func main() {
        let args=CommandLine.arguments
        guard args.count==4, let url=URL(string:args[1]), url.host=="127.0.0.1", url.scheme=="https", url.port != nil else { exit(2) }
        let mode=args[2]
        guard ["untrusted","no-grant","revoked","save","keep"].contains(mode) else { exit(2) }
        let ca:SecCertificate?
        if mode == "untrusted" { ca=nil }
        else {
            guard let data=try? Data(contentsOf:URL(fileURLWithPath:args[3])),
                  let cert=SecCertificateCreateWithData(nil,data as CFData) else { exit(2) }
            ca=cert
        }
        let app=NSApplication.shared
        _ = app.setActivationPolicy(.prohibited)
        let fixture=Fixture(site:url,ca:ca,mode:mode)
        DispatchQueue.main.async{ fixture.start() }
        DispatchQueue.main.asyncAfter(deadline:.now()+10) { print("WebKit fixture timed out"); exit(3) }
        app.run()
    }
}
