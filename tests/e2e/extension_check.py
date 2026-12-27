"""End-to-end check of the browser extension against a real local server.

Not collected by pytest. Run with a Python that has playwright and numpy (a scratch
venv, not the project one):

    python tests/e2e/extension_check.py [--headless] [--chromium PATH]

It uses a throwaway browser profile, a fake recorder and pages served from 127.0.0.1.
The browser window is visible by default: headless Chromium never moves focus off an
incognito window, so "returning to a normal window" always fails with --headless.
Exit code 0 means every check passed.
"""
import argparse
import json
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from playwright.sync_api import sync_playwright  # noqa: E402

from rewind import config, server  # noqa: E402

EXTENSION = ROOT / "extension"
results = []


class FakeRecorder:
    paused, error, tabs, private_tab = False, "", None, False


class Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = f"<title>Test {self.path.strip('/')}</title>ok".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  [{detail}]"), flush=True)


def wait(condition, timeout=8):
    """Poll while letting Playwright process browser events."""
    end = time.time() + timeout
    while True:
        if condition():
            return True
        if time.time() > end:
            return False
        time.sleep(0.1)


def serve(httpd):
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def run(args, tmp):
    recorder = FakeRecorder()
    bodies = []  # every report body that passed the token check, as sent
    real_clean = server.clean_report

    def spy(body):
        bodies.append(body)
        return real_clean(body)

    server.clean_report = spy
    store = type("Store", (), {"dir": tmp / "data"})()
    app = serve(server.make_server(store, recorder, dict(config.DEFAULTS), port=0))
    token = server.token_for(store.dir)
    pages = serve(ThreadingHTTPServer(("127.0.0.1", 0), Page))
    base = f"http://127.0.0.1:{pages.server_port}"

    def urls():
        return [t["url"] for t in (recorder.tabs or {}).get("urls", [])]

    def active():
        return [t["url"] for t in (recorder.tabs or {}).get("urls", []) if t["active"]]

    def state():
        last = bodies[-1] if bodies else None
        return (f"private={recorder.private_tab} error={recorder.error!r} "
                f"urls={urls()} last_body={json.dumps(last)}")

    try:
        with sync_playwright() as p:
            options = {"executable_path": args.chromium} if args.chromium else {"channel": "chromium"}
            context = p.chromium.launch_persistent_context(
                str(tmp / "profile"), headless=args.headless, **options,
                args=[f"--disable-extensions-except={EXTENSION}",
                      f"--load-extension={EXTENSION}",
                      # nothing but the local test servers can be reached
                      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])

            def pause(ms=200):
                context.pages[0].wait_for_timeout(ms)

            def until(condition, timeout=8):
                return wait(lambda: (pause(), condition())[1], timeout)

            worker = (context.service_workers[0] if context.service_workers
                      else context.wait_for_event("serviceworker", timeout=15000))
            ident = worker.url.split("/")[2]
            check("extension loads unpacked and starts its service worker", ident)

            first = context.pages[0]
            first.goto(f"{base}/alpha")
            pause(1500)
            check("nothing is sent before a token is set", not bodies, state())

            opts = context.new_page()
            opts.goto(f"chrome-extension://{ident}/options.html")
            check("options page warns while incognito is not allowed",
                  until(lambda: opts.locator("#warn").is_visible()))
            opts.fill("#token", "wrong-token")
            opts.fill("#port", str(app.server_port))
            opts.click("#save")
            pause(1500)
            check("a wrong token delivers nothing", not bodies and recorder.tabs is None, state())
            opts.fill("#token", token)
            opts.click("#save")
            check("saving the right token sends a report at once",
                  until(lambda: f"{base}/alpha" in urls()), state())
            check("options page confirms the save", opts.inner_text("#done") == "Saved.")
            opts.reload()
            check("token and port persist in the options page",
                  until(lambda: opts.input_value("#token") == token
                        and opts.input_value("#port") == str(app.server_port)))

            second = context.new_page()
            second.goto(f"{base}/beta")
            check("a new tab arrives", until(lambda: f"{base}/beta" in urls()), state())
            titles = {t["url"]: t["title"] for t in recorder.tabs["urls"]}
            check("titles arrive", titles.get(f"{base}/beta") == "Test beta", titles)
            check("only web pages are sent (no extension or about: tabs)",
                  all(u.startswith(base) for u in urls()), urls())
            second.bring_to_front()
            check("the front tab is marked active",
                  until(lambda: active() == [f"{base}/beta"]), state())
            first.bring_to_front()
            check("switching tabs moves the active mark",
                  until(lambda: active() == [f"{base}/alpha"]), state())
            second.close()
            check("a closed tab is removed",
                  until(lambda: f"{base}/beta" not in urls()), state())

            check("without incognito access, recording is held back with an explanation",
                  recorder.private_tab and recorder.error == server.NO_INCOGNITO
                  and bodies[-1]["incognito_allowed"] is False, state())

            # Turn on "Allow in Incognito" the way a person would, in this throwaway profile.
            manage = context.new_page()
            manage.goto(f"chrome://extensions/?id={ident}")
            # An unpacked extension is disabled on reload unless developer mode is on.
            manage.locator("#devMode").click()
            pause(500)
            manage.locator("#allow-incognito #crToggle").click()
            pause(2000)  # the browser reloads the extension
            manage.close()
            opts = context.new_page()
            opts.goto(f"chrome-extension://{ident}/options.html")
            allowed = opts.evaluate("chrome.extension.isAllowedIncognitoAccess()")
            check("Allow in Incognito can be turned on", allowed)
            pause(500)
            check("options warning is hidden once allowed", opts.locator("#warn").is_hidden())
            first.bring_to_front()
            first.goto(f"{base}/gamma")
            check("reports resume after the extension reloads, and the block lifts",
                  until(lambda: f"{base}/gamma" in urls() and not recorder.private_tab
                        and recorder.error == ""), state())

            secret = f"{base}/incognito-secret"
            mark = len(bodies)
            private_id = opts.evaluate(
                """async url => {
                    const w = await chrome.windows.create({incognito: true, url, focused: true});
                    return w.id;
                }""", secret)
            check("an incognito window pauses recording",
                  until(lambda: recorder.private_tab), state())
            pause(1500)  # let the page finish loading and report again
            private = [b for b in bodies[mark:] if b["private"]]
            check("private reports carry no tabs at all",
                  private and all(b["tabs"] == [] for b in private), private)
            check("recorder has no tabs while private", urls() == [], urls())
            check("no error message for an ordinary private pause", recorder.error == "",
                  recorder.error)

            normal_id = opts.evaluate(
                """async () => {
                    const all = await chrome.windows.getAll();
                    const w = all.find(w => !w.incognito);
                    await chrome.windows.update(w.id, {focused: true});
                    return w.id;
                }""")
            first.bring_to_front()
            first.goto(f"{base}/delta")
            mark = len(bodies)
            until(lambda: len(bodies) > mark)
            pause(1500)
            check("recording stays paused while the private window is still open",
                  recorder.private_tab, state() + f" normal_window={normal_id}")
            check("the open incognito tab is not listed from a normal window",
                  secret not in urls(), urls())

            opts.evaluate("id => chrome.windows.remove(id)", private_id)
            first.goto(f"{base}/epsilon")
            check("closing the incognito window leaves recording on",
                  until(lambda: f"{base}/epsilon" in urls() and not recorder.private_tab), state())
            check("the incognito URL never left the browser, in any report",
                  "incognito-secret" not in json.dumps(bodies))
            check("every report carries the same install id",
                  len({b["id"] for b in bodies}) == 1, {b["id"] for b in bodies})
            context.close()
    finally:
        server.clean_report = real_clean
        for httpd in (app, pages):
            httpd.shutdown()
            httpd.server_close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--chromium", help="browser binary, if playwright's own is not installed")
    args = parser.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="rewind-e2e-"))
    try:
        run(args, tmp)
    except Exception as exc:
        check("script ran to the end", False, f"{type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
    sys.exit(0 if results and all(results) else 1)


if __name__ == "__main__":
    main()
