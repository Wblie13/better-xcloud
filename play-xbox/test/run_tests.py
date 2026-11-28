#!/usr/bin/env python3
"""Integration tests for the play.xbox.com fork against a local stand-in of play.xbox.com.

Usage: python3 run_tests.py <fork.user.js> <mock_site_dir> <out_dir>
"""
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

FORK, MOCK_DIR, OUT_DIR = (Path(p) for p in sys.argv[1:4])
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Userscript managers (and Playwright's init scripts) run the script inside a function scope, so expose the
# internals the checks need on window. Only the test copy gets this footer.
EXPORTED = ["IS_PLAY_XBOX", "SCRIPT_VERSION", "STATES", "getGlobalPref", "SoundShortcut", "MicrophoneShortcut", "SettingsDialog",
            "NavigationDialogManager", "EmulatedMkbHandler", "StreamSettings", "Translations", "t", "getRealGamepads", "VIRTUAL_GAMEPAD_ID",
            "hasPlayXboxNativeMkbSupport"]
TEST_FORK = OUT_DIR / "fork.test.user.js"
# Playwright init scripts run before <html> exists; userscript managers' document-start runs right after it is
# created, so wait for the document element like they do.
TEST_FORK.write_text(
    "(() => {\nconst __bxRun = () => {\n"
    + FORK.read_text(encoding="utf-8")
    + "\r\n" + "".join(f"Object.defineProperty(window, {json.dumps(name)}, {{ get: () => {name} }});\r\n" for name in EXPORTED)
    + "};\nif (document.documentElement) __bxRun();\n"
    + "else new MutationObserver((records, observer) => { if (document.documentElement) { observer.disconnect(); __bxRun(); } }).observe(document, { childList: true });\n})();\n",
    encoding="utf-8",
)

CSP = (
    "default-src 'self'; connect-src 'self' *.gamepass.com *.microsoft.com *.xbox.com *.xboxlive.com *.xboxservices.com data: blob:; "
    "font-src 'self' https://*.s-microsoft.com data:; img-src 'self' data: https://*.xboxlive.com; media-src 'self' blob: data:; "
    "style-src 'self' 'unsafe-inline'; script-src 'self' 'nonce-mock'; worker-src 'self' blob: data:; object-src 'none'; base-uri 'self'"
)
REGIONS = [
    {"name": "WESTUS2", "baseUri": "https://wus2.core.gssv-play-prod.xboxlive.com", "isDefault": True, "networkTestHostname": "x"},
    {"name": "EASTUS", "baseUri": "https://eus.core.gssv-play-prod.xboxlive.com", "isDefault": False, "networkTestHostname": "x"},
    {"name": "MEXICOCENTRAL", "baseUri": "https://mxc.core.gssv-play-prod.xboxlive.com", "isDefault": False, "networkTestHostname": "x"},
]
ICE = [
    {"candidate": "a=candidate:1 1 UDP 100 20.1.2.3 1234 typ host", "messageType": "iceCandidate", "sdpMLineIndex": "0", "sdpMid": "0"},
    {"candidate": "a=candidate:2 1 UDP 100 2603:1030:abcd::1 1235 typ host", "messageType": "iceCandidate", "sdpMLineIndex": "0", "sdpMid": "0"},
    {"candidate": "a=end-of-candidates", "messageType": "iceCandidate", "sdpMLineIndex": "0", "sdpMid": "0"},
]

PRE_INIT = r"""
(() => {
  window.__cspViolations = [];
  document.addEventListener('securitypolicyviolation', (e) => window.__cspViolations.push(e.violatedDirective + ' ' + e.blockedURI));
  const prefs = __PREFS__;
  for (const key in prefs) localStorage.setItem(key, JSON.stringify(prefs[key]));
  if (__FAKE_PADS__) {
    const pads = [null, null, null, null];
    window.__fakePads = pads;
    window.__rumbles = [];
    const proto = window.GamepadHapticActuator && window.GamepadHapticActuator.prototype;
    if (proto) proto.playEffect = function (type, params) { window.__rumbles.push({ type, params }); return Promise.resolve('complete'); };
    window.__makeFakePad = (index, id) => {
      const actuator = proto ? Object.create(proto) : { playEffect() {} };
      const pad = { id, index, connected: true, mapping: 'standard', timestamp: performance.now(), axes: [0, 0, 0, 0],
        buttons: Array.from({ length: 17 }, () => ({ pressed: false, touched: false, value: 0 })), vibrationActuator: actuator };
      pads[index] = pad;
      return pad;
    };
    window.__setButton = (index, button, pressed) => { const p = pads[index]; p.buttons[button] = { pressed, touched: pressed, value: pressed ? 1 : 0 }; p.timestamp = performance.now(); };
    window.__setAxes = (index, axes) => { const p = pads[index]; p.axes = axes.slice(); p.timestamp = performance.now(); };
    Navigator.prototype.getGamepads = function () {
      return pads.map((p) => p ? Object.assign({}, p, { buttons: p.buttons.map((b) => Object.assign({}, b)), axes: p.axes.slice() }) : null);
    };
  }
})();
"""

results = []


def check(name, condition, detail=""):
    results.append((name, bool(condition), detail))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail and not condition else ""))


def make_context(browser, locale, prefs, fake_pads, captured):
    context = browser.new_context(locale=locale, viewport={"width": 1366, "height": 768}, accept_downloads=True)

    def handle(route):
        request = route.request
        url = urlparse(request.url)
        host, path = url.hostname or "", url.path
        if request.method == "OPTIONS":
            return route.fulfill(status=204, headers={"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*"})
        cors = {"access-control-allow-origin": "*", "content-type": "application/json"}
        if host == "play.xbox.com":
            if path == "/assets/app.js":
                return route.fulfill(status=200, body=(MOCK_DIR / "app.js").read_text(), headers={"content-type": "text/javascript"})
            return route.fulfill(status=200, body=(MOCK_DIR / "index.html").read_text(), headers={"content-type": "text/html", "content-security-policy": CSP})
        if "gssv-play-prod" in host:
            captured.setdefault("gssv", []).append({"method": request.method, "url": request.url, "headers": request.headers, "body": request.post_data})
            if path.endswith("/v2/login/user"):
                return route.fulfill(status=200, body=json.dumps({"offeringSettings": {"regions": REGIONS}, "gsToken": "mock-gs-token"}), headers=cors)
            if path.endswith("/v2/titles/inputconfigs"):
                return route.fulfill(status=200, body=json.dumps([{"titleId": "FORZAHORIZON5", "supportedInputTypes": ["Controller", "GenericTouch"], "supportedTabs": []}]), headers=cors)
            if path.endswith("/v5/sessions/cloud/play"):
                return route.fulfill(status=200, body=json.dumps({"sessionPath": "v5/sessions/cloud/MOCK1", "sessionId": "MOCK1", "state": "Provisioning"}), headers=cors)
            if "/v1/waittime/" in path:
                return route.fulfill(status=200, body=json.dumps({"estimatedAllocationTimeInSeconds": 30, "estimatedTotalWaitTimeInSeconds": 45}), headers=cors)
            if path.endswith("/configuration"):
                details = {"ipAddress": "192.168.1.50", "port": 9002, "ipV4Address": "192.168.1.50", "ipV4Port": 9002} if "xhome" in host else {}
                return route.fulfill(status=200, body=json.dumps({"clientStreamingConfigOverrides": "{}", "serverDetails": details}), headers=cors)
            if path.endswith("/sessions/home/play"):
                return route.fulfill(status=200, body=json.dumps({"sessionPath": "v5/sessions/home/HOME1", "sessionId": "HOME1"}), headers=cors)
            if path.endswith("/ice"):
                return route.fulfill(status=200, body=json.dumps({"exchangeResponse": json.dumps(ICE)}), headers=cors)
            return route.fulfill(status=404, body="{}", headers=cors)
        if "displaycatalog" in host:
            return route.fulfill(status=200, body=json.dumps({"Products": [{"LocalizedProperties": [{"ProductTitle": "Forza Horizon 5"}]}]}), headers=cors)
        captured.setdefault("other", []).append(request.url)
        return route.abort()

    context.route("**/*", handle)
    pre = PRE_INIT.replace("__PREFS__", json.dumps(prefs)).replace("__FAKE_PADS__", "true" if fake_pads else "false")
    context.add_init_script(script=pre)
    context.add_init_script(path=str(TEST_FORK))
    return context


def attach_logs(page, sink):
    page.on("pageerror", lambda err: sink.setdefault("pageerrors", []).append(str(err)))
    page.on("console", lambda msg: sink.setdefault("console", []).append(f"{msg.type}: {msg.text}") if msg.type in ("error", "warning") else None)


def wait_for(page, expression, timeout=8000):
    deadline = time.time() + timeout / 1000
    while time.time() < deadline:
        if page.evaluate(expression):
            return True
        time.sleep(0.1)
    return False


def scenario_main(browser):
    print("\n=== Scenario A: en-US, stream flow, network/WebRTC/video features ===")
    captured = {}
    prefs = {
        "BetterXcloud": {
            "server.region": "EASTUS",
            "stream.video.resolution": "1080p",
            "stream.locale": "es-MX",
            "server.ipv6.prefer": True,
            "stream.video.maxBitrate": 5120000,
            "audio.volume.booster.enabled": True,
            "audio.mic.onPlaying": True,
            "ui.layout": "tv",
        },
        "BetterXcloud.Stream": {"video.player.type": "webgl2", "video.processing.sharpness": 4, "stats.showWhenPlaying": True},
    }
    context = make_context(browser, "en-US", prefs, False, captured)
    page = context.new_page()
    attach_logs(page, captured)
    page.goto("https://play.xbox.com/?hydrateDelay=1500")
    time.sleep(0.7)
    check("header button waits for hydration", page.evaluate("!document.querySelector('.bx-play-header-button')"))
    check("header button injected after hydration", wait_for(page, "!!document.querySelector('.bx-play-header-button')", 5000))
    check("header button sits before notifications", page.evaluate("document.querySelector('.bx-play-header-wrapper').nextElementSibling?.contains(document.getElementById('title-bar-notifications'))"))
    check("fork flag + version", page.evaluate("IS_PLAY_XBOX === true && SCRIPT_VERSION === '6.7.13-play.1'"))
    check("unsupported setting falls back", page.evaluate("getGlobalPref('ui.layout') === 'default'"))
    page.screenshot(path=str(OUT_DIR / "a_home.png"))

    play = page.evaluate("window.__mock.startStream({ withMic: true }).then((r) => r)")
    check("login regions narrowed to preferred server", page.evaluate("(() => { const r = __mockState.loginJson.offeringSettings.regions; return r.length === 1 && r[0].name === 'EASTUS' && r[0].isDefault; })()"))
    check("login response clone also modified", page.evaluate("__mockState.loginCloneJson.offeringSettings.regions.length === 1"))
    check("server list cached for next visit", page.evaluate("Object.keys(JSON.parse(localStorage.getItem('BetterXcloud.PlayXbox.ServerRegions'))).length === 3"))
    plays = [r for r in captured.get("gssv", []) if r["url"].endswith("/v5/sessions/cloud/play")]
    check("play request sent to preferred server", plays and plays[-1]["url"].startswith("https://eus.core."), plays[-1]["url"] if plays else "none")
    if plays:
        body = json.loads(plays[-1]["body"])
        info = json.loads(plays[-1]["headers"].get("x-ms-device-info", "{}"))
        check("play body osName=windows (1080p)", body["settings"]["osName"] == "windows", body["settings"])
        check("play body locale=es-MX", body["settings"]["locale"] == "es-MX")
        check("device info keeps site's appInfo", info.get("appInfo", {}).get("env", {}).get("clientAppVersion") == "1.0.2611.1623", info)
        check("device info os=windows + 4K display", info["dev"]["os"]["name"] == "windows" and info["dev"]["displayInfo"]["dimensions"]["widthInPixels"] == 4096)
        check("play body other fields untouched", body["titleId"] == "FORZAHORIZON5" and body["settings"]["nanoVersion"].startswith("V3"))
    overrides = page.evaluate("JSON.parse(__mockState.configuration.clientStreamingConfigOverrides)")
    check("configuration: vibration + mic overrides", overrides.get("inputConfiguration", {}).get("enableVibration") is True and overrides.get("audioConfiguration", {}).get("enableMicrophone") is True, overrides)
    ice = page.evaluate("JSON.parse(__mockState.ice.exchangeResponse)")
    check("ICE: IPv6 candidate first", ":" in ice[0]["candidate"].split(" ")[4], ice[0]["candidate"])
    check("SDP: bitrate cap applied", "b=AS:5120" in page.evaluate("__mockState.localSdp"))
    check("RTCPeerConnection keeps config + instanceof", page.evaluate("__mockState.client instanceof RTCPeerConnection && __mockState.client.getConfiguration().bundlePolicy === 'max-bundle'"))
    check("input configs captured (no native MKB)", page.evaluate("!!STATES.inputConfigs?.FORZAHORIZON5 && hasPlayXboxNativeMkbSupport() === false"))
    check("stream peer connection tracked", page.evaluate("STATES.currentStream.peerConnection === __mockState.client"))
    check("wait time box shown", wait_for(page, "!!document.querySelector('.bx-wait-time-box')", 3000))

    check("stream reaches playing state", wait_for(page, "STATES.isPlaying === true", 15000))
    time.sleep(2.0)
    check("game bar enabled", page.evaluate("!document.getElementById('bx-game-bar').classList.contains('bx-gone')"))
    check("game bar has settings + stats buttons", page.evaluate("document.querySelectorAll('#bx-game-bar .bx-game-bar-container > *').length >= 7"))
    check("microphone button visible (mic track)", wait_for(page, "!document.querySelector('#bx-game-bar .bx-game-bar-container > div[data-activated]')?.classList.contains('bx-gone') && [...document.querySelectorAll('#bx-game-bar .bx-game-bar-container > div')].some((d) => d.dataset.activated === 'true')", 6000))
    check("WebGL2 clarity boost canvas", page.evaluate("!!document.querySelector('#game-stream canvas')"))
    check("stats bar visible", page.evaluate("!document.querySelector('.bx-stats-bar').classList.contains('bx-gone')"))
    check("volume booster gain node", page.evaluate("!!STATES.currentStream.audioGainNode && __mockState.audio.muted === true"))
    check("volume up shortcut", page.evaluate("SoundShortcut.adjustGainNodeVolume(10) === 110 && Math.abs(STATES.currentStream.audioGainNode.gain.value - 1.1) < 0.001"))
    check("title slug from URL", page.evaluate("STATES.currentStream.titleSlug === 'forza-horizon-5'"), page.evaluate("STATES.currentStream.titleSlug"))
    page.evaluate("history.replaceState({}, '', '/stream/9NNFG8BQRCXL/forza-horizon-5?from=test')")
    time.sleep(0.3)
    check("same-stream URL change keeps the stream", page.evaluate("STATES.isPlaying === true && !document.getElementById('bx-game-bar').classList.contains('bx-gone')"))
    with page.expect_download(timeout=5000) as download_info:
        page.keyboard.press("Slash")
    download = download_info.value
    check("keyboard screenshot shortcut", re.match(r"forza-horizon-5-\d+\.png", download.suggested_filename or ""), download.suggested_filename)
    check("microphone toggle via sender track", page.evaluate("MicrophoneShortcut.toggle() === false && __mockState.client.getSenders().find((s) => s.track && s.track.kind === 'audio').track.enabled === false"))
    page.screenshot(path=str(OUT_DIR / "a_stream.png"))
    page.evaluate("window.__mock.leaveStream()")
    time.sleep(0.5)
    check("leaving the stream stops it", page.evaluate("STATES.isPlaying === false && document.getElementById('bx-game-bar').classList.contains('bx-gone')"))

    page.click(".bx-play-header-button")
    check("settings dialog opens", wait_for(page, "!!document.querySelector('.bx-settings-dialog') && !document.querySelector('.bx-navigation-dialog').classList.contains('bx-gone')", 3000))
    check("server list populated", page.evaluate("document.querySelectorAll('#bx_setting_server-region option').length === 3"), page.evaluate("document.querySelectorAll('#bx_setting_server-region option').length"))
    check("unsupported features flagged", page.evaluate("document.querySelector('.bx-settings-dialog').innerText.includes('Not available on play.xbox.com yet')"))
    check("footer shows play.xbox.com version", page.evaluate("document.querySelector('.bx-settings-app-version')?.textContent.includes('play.xbox.com version main-1.0.2611.1623')"))
    page.screenshot(path=str(OUT_DIR / "a_settings.png"))
    for tab in ["stream", "controller", "mkb", "stats"]:
        page.evaluate(f"SettingsDialog.getInstance().focusTab('{tab}')")
        page.screenshot(path=str(OUT_DIR / f"a_settings_{tab}.png"))

    check("no page errors", not captured.get("pageerrors"), captured.get("pageerrors"))
    check("no CSP violations", not page.evaluate("window.__cspViolations"), page.evaluate("window.__cspViolations"))
    check("no requests outside mocked hosts", not captured.get("other"), captured.get("other"))
    (OUT_DIR / "a_console.txt").write_text("\n".join(captured.get("console", [])))
    context.close()


def scenario_controller(browser):
    print("\n=== Scenario B: es-MX, controllers, virtual controller (MKB) ===")
    captured = {}
    pad_id = "Xbox Wireless Controller (STANDARD GAMEPAD Vendor: 045e Product: 0b13)"
    prefs = {"BetterXcloud": {"mkb.enabled": True, "server.bypassRestriction": "us"}, "BetterXcloud.Stream": {}}
    context = make_context(browser, "es-MX", prefs, True, captured)
    page = context.new_page()
    attach_logs(page, captured)
    page.goto("https://play.xbox.com/?hydrateDelay=300")
    check("es-MX maps to bundled es-ES", page.evaluate("Translations.selectedLocale === 'es-ES' && t('settings') === 'Configuraciones'"))
    wait_for(page, "!!document.querySelector('.bx-play-header-button')", 4000)
    page.click(".bx-play-header-button")
    wait_for(page, "!!document.querySelector('.bx-settings-dialog')", 3000)
    check("Spanish 'not available' note", page.evaluate("document.querySelector('.bx-settings-dialog').innerText.includes('Aún no disponible en play.xbox.com')"))
    check("server hint when no list cached", page.evaluate("document.querySelector('.bx-settings-dialog').innerText.includes('Inicia un juego una vez')"))
    page.screenshot(path=str(OUT_DIR / "b_settings_es.png"))
    page.evaluate("NavigationDialogManager.getInstance().hide()")

    page.evaluate(f"(() => {{ const pad = window.__makeFakePad(1, {json.dumps(pad_id)}); const e = new Event('gamepadconnected'); e.gamepad = pad; window.dispatchEvent(e); }})()")
    page.evaluate("window.__mock.startStream({ withMic: false })")
    check("stream reaches playing state", wait_for(page, "STATES.isPlaying === true", 15000))
    logins = [r for r in captured.get("gssv", []) if r["url"].endswith("/v2/login/user")]
    check("bypass region restriction header", logins and logins[-1]["headers"].get("x-forwarded-for") == "143.244.47.65", logins[-1]["headers"] if logins else None)
    check("virtual controller popup shown", wait_for(page, "!document.querySelector('.bx-mkb-pointer-lock-msg').classList.contains('bx-gone')", 4000))
    page.evaluate("EmulatedMkbHandler.getInstance().start()")
    check("virtual controller exposed via getGamepads", page.evaluate("navigator.getGamepads()[0]?.id === VIRTUAL_GAMEPAD_ID && navigator.getGamepads()[1]?.id.startsWith('Xbox')"))
    page.keyboard.down("KeyW")
    check("W -> left stick up", page.evaluate("navigator.getGamepads()[0].axes[1] === -1"), page.evaluate("navigator.getGamepads()[0].axes"))
    page.keyboard.up("KeyW")
    page.keyboard.down("Space")
    check("Space -> A pressed", page.evaluate("navigator.getGamepads()[0].buttons[0].pressed === true"))
    page.keyboard.up("Space")
    check("A released", page.evaluate("navigator.getGamepads()[0].buttons[0].pressed === false && navigator.getGamepads()[0].axes[1] === 0"))
    page.evaluate("EmulatedMkbHandler.getInstance().stop()")
    check("virtual controller removed on stop", page.evaluate("navigator.getGamepads()[0] === null"))

    pad = json.dumps(pad_id)
    check("stats bar hidden by default (no quick glance)", page.evaluate("document.querySelector('.bx-stats-bar').classList.contains('bx-gone')"))
    check("controller shortcuts loaded", wait_for(page, f"!!window.BX_STREAM_SETTINGS?.controllers?.[{pad}]?.shortcuts", 5000))
    page.evaluate("__setButton(1, 16, true)")
    check("Xbox button hidden while held", page.evaluate("navigator.getGamepads()[1].buttons[16].pressed === false"))
    page.evaluate("__setButton(1, 2, true)")
    page.evaluate("navigator.getGamepads()")
    check("Xbox + X toggles stats", wait_for(page, "!document.querySelector('.bx-stats-bar').classList.contains('bx-gone')", 2000))
    page.evaluate("__setButton(1, 2, false); __setButton(1, 16, false)")
    check("no Xbox press after a shortcut", page.evaluate("navigator.getGamepads()[1].buttons[16].pressed === false"))
    page.evaluate("__setButton(1, 16, true); navigator.getGamepads(); __setButton(1, 16, false)")
    check("Xbox tap forwarded on release", page.evaluate("navigator.getGamepads()[1].buttons[16].pressed === true"))
    time.sleep(0.25)
    check("forwarded Xbox press ends", page.evaluate("navigator.getGamepads()[1].buttons[16].pressed === false"))

    page.evaluate(
        f"window.BX_STREAM_SETTINGS.controllers[{pad}].customization = StreamSettings.convertControllerCustomization("
        "{mapping: {0: 1, 1: 0, 104: 204}, settings: {leftTriggerRange: [0, 100], rightTriggerRange: [0, 100], leftStickDeadzone: [20, 100], rightStickDeadzone: [0, 100], vibrationIntensity: 50}})"
    )
    page.evaluate("__setButton(1, 0, true)")
    check("remap A -> B", page.evaluate("(() => { const p = navigator.getGamepads()[1]; return p.buttons[1].pressed && !p.buttons[0].pressed; })()"))
    page.evaluate("__setButton(1, 0, false); __setAxes(1, [0.5, 0, 0, 0])")
    check("remap left stick -> right stick", page.evaluate("(() => { const a = navigator.getGamepads()[1].axes; return Math.abs(a[2] - 0.5) < 1e-6 && a[0] === 0; })()"), page.evaluate("navigator.getGamepads()[1].axes"))
    page.evaluate("__setAxes(1, [0.1, 0, 0, 0])")
    check("left stick deadzone 20%", page.evaluate("(() => { const a = navigator.getGamepads()[1].axes; return a[0] === 0 && a[2] === 0; })()"), page.evaluate("navigator.getGamepads()[1].axes"))
    page.evaluate("__setAxes(1, [0, 0, 0, 0]); navigator.getGamepads()[1].vibrationActuator.playEffect('dual-rumble', {strongMagnitude: 1, weakMagnitude: 0.5, duration: 100})")
    check("vibration intensity 50%", page.evaluate("(() => { const p = window.__rumbles.at(-1).params; return p.strongMagnitude === 0.5 && p.weakMagnitude === 0.25; })()"), page.evaluate("window.__rumbles"))

    page.evaluate("SettingsDialog.getInstance().show(); __setButton(1, 0, true)")
    check("game gets neutral input while a dialog is open", page.evaluate("navigator.getGamepads()[1].buttons[0].pressed === false && navigator.getGamepads()[1].buttons[1].pressed === false"))
    check("our dialog still reads the real controller", page.evaluate("getRealGamepads()[1].buttons[0].pressed === true"))
    page.evaluate("NavigationDialogManager.getInstance().hide(); __setButton(1, 0, false)")
    page.screenshot(path=str(OUT_DIR / "b_stream.png"))
    page.evaluate("(() => { const s = __mockState.video.srcObject; __mockState.video.srcObject = null; setTimeout(() => { __mockState.video.srcObject = s; }, 200); })()")
    time.sleep(2.5)
    check("quick re-attach of the stream keeps it running", page.evaluate("STATES.isPlaying === true && !document.getElementById('bx-game-bar').classList.contains('bx-gone')"))
    page.evaluate("__mockState.video.srcObject = null")
    check("stream teardown on the same page stops it", wait_for(page, "STATES.isPlaying === false && document.getElementById('bx-game-bar').classList.contains('bx-gone')", 5000))
    check("controllers untouched after the stream", page.evaluate("__setButton(1, 0, true), navigator.getGamepads()[1].buttons[0].pressed === true && navigator.getGamepads()[1].buttons[1].pressed === false"))

    check("no page errors", not captured.get("pageerrors"), captured.get("pageerrors"))
    check("no CSP violations", not page.evaluate("window.__cspViolations"), page.evaluate("window.__cspViolations"))
    check("no requests outside mocked hosts", not captured.get("other"), captured.get("other"))
    (OUT_DIR / "b_console.txt").write_text("\n".join(captured.get("console", [])))
    context.close()


def scenario_remote_play(browser):
    print("\n=== Scenario C: Remote Play requests on play.xbox.com ===")
    captured = {}
    context = make_context(browser, "en-US", {"BetterXcloud": {"xhome.video.resolution": "1080p-hq", "xhome.ipv6.prefer": False}}, False, captured)
    page = context.new_page()
    attach_logs(page, captured)
    page.goto("https://play.xbox.com/remoteplay")
    page.evaluate("history.pushState({}, '', '/remoteplay/F4000ABC123')")
    base = "https://uks.gssv-play-prodxhome.xboxlive.com"
    page.evaluate(f"""(async () => {{
        const info = JSON.stringify({{ appInfo: {{ env: {{ clientAppId: 'play.xbox.com', clientAppVersion: '1.0.2611.1623' }} }}, dev: {{ os: {{ name: 'android' }}, displayInfo: {{}} }} }});
        const play = await (await fetch('{base}/v5/sessions/home/play', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json', 'x-ms-device-info': info }}, body: JSON.stringify({{ titleIds: [], serverId: 'F4000ABC123', settings: {{ osName: 'android' }} }}) }})).json();
        window.__homeConfig = await (await fetch(new Request('{base}/' + play.sessionPath + '/configuration'))).json();
        window.__homeIce = await (await fetch('{base}/' + play.sessionPath + '/ice')).json();
    }})()""")
    plays = [r for r in captured.get("gssv", []) if r["url"].endswith("/sessions/home/play")]
    info = json.loads(plays[-1]["headers"].get("x-ms-device-info", "{}")) if plays else {}
    check("remote play: resolution via device info (1080p HQ = tizen)", info.get("dev", {}).get("os", {}).get("name") == "tizen", info)
    check("remote play: site's appInfo kept", info.get("appInfo", {}).get("env", {}).get("clientAppVersion") == "1.0.2611.1623")
    check("remote play: route tracked", page.evaluate("STATES.currentStream.routeKey === 'remoteplay:f4000abc123' && STATES.currentStream.titleSlug === 'remote-play'"))
    ice = page.evaluate("JSON.parse(window.__homeIce.exchangeResponse).map((c) => c.candidate)")
    check("remote play: console address added to ICE", any("192.168.1.50 9002 typ host" in c for c in ice), ice)
    check("no page errors", not captured.get("pageerrors"), captured.get("pageerrors"))
    check("no requests outside mocked hosts", not captured.get("other"), captured.get("other"))
    context.close()


with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("CHROME_PATH", "/usr/bin/google-chrome"),
        headless=True,
        args=["--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream", "--disable-web-security", "--enable-unsafe-swiftshader"],
    )
    try:
        scenario_main(browser)
        scenario_controller(browser)
        scenario_remote_play(browser)
    finally:
        browser.close()

failed = [r for r in results if not r[1]]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
