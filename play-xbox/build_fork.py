#!/usr/bin/env python3
"""Build "Better xCloud (play.xbox.com fork)" from the original Better xCloud 6.7.13 userscript.

Every change is an exact string replacement on the original file, asserted to match the expected
number of times, so the fork is reproducible and easy to rebase on a newer upstream release.

Usage (from the repository root):
    python3 play-xbox/build_fork.py
        reads dist/better-xcloud-6.7.13-base.user.js (official 6.7.13 build) and writes
        dist/better-xcloud-play.user.js + dist/better-xcloud-play.meta.js
    python3 play-xbox/build_fork.py <original.user.js> <es-ES.json> <promptfont-subset.otf> <output.user.js>
"""
import base64
import json
import os
import sys

# Where this fork is published (used for @homepageURL, @supportURL, @updateURL and @downloadURL).
FORK_REPO = "Wblie13/better-xcloud"
FORK_BRANCH = "play-xbox-desktop-port"
FORK_URL = f"https://github.com/{FORK_REPO}"
FORK_RAW = f"https://raw.githubusercontent.com/{FORK_REPO}/{FORK_BRANCH}/dist"

HERE = os.path.dirname(os.path.abspath(sys.argv[0]))
ROOT = os.path.dirname(HERE)
if len(sys.argv) >= 5:
    ORIGINAL, ES_JSON, FONT, OUTPUT = sys.argv[1:5]
else:
    ORIGINAL = os.path.join(ROOT, "dist", "better-xcloud-6.7.13-base.user.js")
    ES_JSON = os.path.join(HERE, "es-ES.json")
    FONT = os.path.join(HERE, "promptfont-subset.otf")
    OUTPUT = os.path.join(ROOT, "dist", "better-xcloud-play.user.js")

# The anchors below use CRLF (the line endings of the released file). The copy in the repository's
# dist/ folder uses LF, so normalise here and write the output with the input's line endings.
raw = open(ORIGINAL, encoding="utf-8", newline="").read()
INPUT_CRLF = "\r\n" in raw
src = raw.replace("\r\n", "\n").replace("\n", "\r\n")


def crlf(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def R(old, new, count=1):
    """Replace `old` with `new`, asserting it occurs exactly `count` times."""
    global src
    found = src.count(old)
    if found != count:
        raise SystemExit(f"Anchor matched {found} times (expected {count}):\n{old[:200]}")
    src = src.replace(old, crlf(new))


# ---------------------------------------------------------------------------
# 1. Metadata block
# ---------------------------------------------------------------------------
R(
    """// ==UserScript==\r
// @name         Better xCloud\r
// @namespace    https://github.com/redphx\r
// @version      6.7.13\r
// @description  Improve Xbox Cloud Gaming (xCloud) experience\r
// @author       redphx\r
// @license      MIT\r
// @match        https://www.xbox.com/*/play*\r
// @match        https://www.xbox.com/*/auth/msa?*loggedIn*\r
// @exclude      https://www.xbox.com/*/xbox-game-pass/play-day-one\r
// @run-at       document-start\r
// @grant        none\r
// @updateURL    https://raw.githubusercontent.com/redphx/better-xcloud/typescript/dist/better-xcloud.meta.js\r
// @downloadURL  https://github.com/redphx/better-xcloud/releases/latest/download/better-xcloud.user.js\r
// ==/UserScript==\r
""",
    """// ==UserScript==
// @name         Better xCloud (play.xbox.com fork)
// @namespace    better-xcloud-play-xbox-fork
// @version      6.7.13-play.1
// @description  Unofficial fork of Better xCloud 6.7.13 by redphx, adapted to the new play.xbox.com website
// @author       redphx (original), VincentCardenas (play.xbox.com port), Wblie13 (integration)
// @license      MIT
// @homepageURL  {FORK_URL}
// @supportURL   {FORK_URL}/issues
// @match        https://play.xbox.com/*
// @run-at       document-start
// @noframes
// @grant        none
// @updateURL    {FORK_RAW}/better-xcloud-play.meta.js
// @downloadURL  {FORK_RAW}/better-xcloud-play.user.js
// ==/UserScript==
// --- play.xbox.com fork notes -------------------------------------------------------------
// Based on Better xCloud 6.7.13 (MIT License, https://github.com/redphx/better-xcloud).
// Fork repository: {FORK_URL} (report problems with this fork there, not to the original project).
// play.xbox.com is a different web app than xbox.com/play (React Router + Vite ES modules, and a
// Content-Security-Policy without 'unsafe-eval'), so the original webpack "Patcher" can't run there.
// This fork keeps every feature that works at the network / WebRTC / <video> / Gamepad API level,
// re-implements a few of them without code patching, and marks the rest as
// "Not available on play.xbox.com yet" in the settings.
// Updates come only from the fork repository, so this fork and the official script never replace each other.
// ------------------------------------------------------------------------------------------
""".replace("{FORK_URL}", FORK_URL).replace("{FORK_RAW}", FORK_RAW),
)

# The in-page update check reads the official releases through the GitHub API (also blocked by
# play.xbox.com's CSP); the userscript manager updates the fork through @updateURL instead.
R(
    "var DEFAULT_FLAGS = {Debug: !1,CheckForUpdate: !0,",
    "var DEFAULT_FLAGS = {Debug: !1,CheckForUpdate: !1,",
)

# ---------------------------------------------------------------------------
# 2. Global helpers for play.xbox.com (must exist before anything else uses them)
# ---------------------------------------------------------------------------
R(
    "var NATIVE_FETCH = window.fetch;\r\n",
    r'''var NATIVE_FETCH = window.fetch;
var IS_PLAY_XBOX = window.location.hostname === "play.xbox.com";
var PLAY_XBOX_ROUTES = {stream: /^\/stream\/([^\/?#]+)(?:\/([^\/?#]+))?/, remotePlay: /^\/remoteplay\/([^\/?#]+)/};
function getStreamRouteKey(path) {
    path = path || window.location.pathname;
    let match = PLAY_XBOX_ROUTES.stream.exec(path);
    if (match) return "stream:" + match[1].toLowerCase();
    match = PLAY_XBOX_ROUTES.remotePlay.exec(path);
    if (match) return "remoteplay:" + match[1].toLowerCase();
    match = /\/play\/(?:consoles\/)?launch\/([^\/?#]+)/.exec(path);
    if (match) return "launch:" + match[1].toLowerCase();
    return null;
}
function isRemotePlayPath(path) {
    path = path || window.location.pathname;
    return path.includes("/play/consoles/launch/") || PLAY_XBOX_ROUTES.remotePlay.test(path);
}
function getXcloudHomeUrl() {
    return IS_PLAY_XBOX ? window.location.origin + "/" : window.location.href.substring(0, 31);
}
function getRequestUrl(request) {
    if (typeof request === "string") return request;
    if (request instanceof URL) return request.href;
    return (request && request.url) || "";
}
function getRequestMethod(request, init) {
    return ((init && init.method) || (request instanceof Request ? request.method : "GET") || "GET").toUpperCase();
}
function toRequest(request, init) {
    // Never consume the caller's Request: play.xbox.com retries the same Request object after an XShield challenge.
    if (request instanceof Request) return init ? new Request(request.clone(), init) : request.clone();
    return new Request(request, init);
}
function headersToObject(headers) {
    let obj = {};
    for (let [key, value] of headers.entries()) obj[key] = value;
    return obj;
}
function overrideResponseJson(response, obj) {
    let text = JSON.stringify(obj), orgClone = response.clone.bind(response);
    response.json = () => Promise.resolve(obj);
    response.text = () => Promise.resolve(text);
    response.clone = () => overrideResponseJson(orgClone(), obj);
    return response;
}
function mergeMsDeviceInfo(orgValue, osName) {
    let info = null;
    try {info = orgValue ? JSON.parse(orgValue) : null;} catch (e) {}
    if (!info || typeof info !== "object" || !info.dev) return generateMsDeviceInfo(osName);
    info.dev.os = Object.assign({}, info.dev.os, {name: osName, platform: "desktop"});
    info.dev.displayInfo = Object.assign({}, info.dev.displayInfo, {dimensions: {widthInPixels: 4096, heightInPixels: 2160}, pixelDensity: {dpiX: 1, dpiY: 1}});
    return info;
}
function getRealGamepads() {
    let nativeGetGamepads = window.BX_NATIVE_GET_GAMEPADS;
    return nativeGetGamepads ? nativeGetGamepads() : window.navigator.getGamepads();
}
''',
)

# ---------------------------------------------------------------------------
# 3. GitHub-hosted data can't be fetched on play.xbox.com (CSP connect-src)
# ---------------------------------------------------------------------------
R(
    "class GhPagesUtils {static fetchLatestCommit() {NATIVE_FETCH(",
    "class GhPagesUtils {static fetchLatestCommit() {if (IS_PLAY_XBOX) return;NATIVE_FETCH(",
)
R(
    'update && NATIVE_FETCH(GhPagesUtils.getUrl("native-mkb/ids.json"))',
    'update && !IS_PLAY_XBOX && NATIVE_FETCH(GhPagesUtils.getUrl("native-mkb/ids.json"))',
)
R(
    'static getTouchControlCustomList() {let key = "BetterXcloud.GhPages.CustomTouchLayouts";return NATIVE_FETCH(',
    'static getTouchControlCustomList() {let key = "BetterXcloud.GhPages.CustomTouchLayouts";return !IS_PLAY_XBOX && NATIVE_FETCH(',
)
R(
    'static getLocalCoOpList() {let key = "BetterXcloud.GhPages.LocalCoOp";NATIVE_FETCH(',
    'static getLocalCoOpList() {let key = "BetterXcloud.GhPages.LocalCoOp";!IS_PLAY_XBOX && NATIVE_FETCH(',
)

# ---------------------------------------------------------------------------
# 4. Version + new UI strings + bundled Spanish translation
# ---------------------------------------------------------------------------
R('var SCRIPT_VERSION = "6.7.13",', 'var SCRIPT_VERSION = "6.7.13-play.1",')
# The version button in the settings points to the fork, not to the official releases.
R(
    'label = createButton({label,url: "https://github.com/redphx/better-xcloud/releases",style: 4096 | 16 | 64});',
    'label = createButton({label,url: IS_PLAY_XBOX ? "' + FORK_URL + '" : "https://github.com/redphx/better-xcloud/releases",style: 4096 | 16 | 64});',
)

NEW_TEXTS = {
    "play-xbox-unsupported": "Not available on play.xbox.com yet",
    "play-xbox-servers-hint": "Start a game once to load the server list",
}
NEW_TEXTS_ES = {
    "play-xbox-unsupported": "Aún no disponible en play.xbox.com",
    "play-xbox-servers-hint": "Inicia un juego una vez para cargar la lista de servidores",
}
es = json.load(open(ES_JSON, encoding="utf-8"))
es.update(NEW_TEXTS_ES)
new_texts_js = "".join(f",{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in NEW_TEXTS.items())
R(
    '"xbox-apps": "Xbox apps"};\r\nclass Translations {',
    '"xbox-apps": "Xbox apps"'
    + new_texts_js
    + "};\r\n"
    + "// Translations are normally downloaded from GitHub, which play.xbox.com's CSP blocks, so Spanish is bundled.\r\n"
    + "var BUNDLED_TRANSLATIONS = {\"es-ES\": "
    + json.dumps(es, ensure_ascii=False, separators=(",", ":"))
    + "};\r\nclass Translations {",
)
# Pick a supported locale with the same language (e.g. es-MX -> es-ES) on first run.
R(
    "if (locale = window.navigator.language || Translations.EN_US, supportedLocales.indexOf(locale) === -1) locale = Translations.EN_US;",
    'if (locale = window.navigator.language || Translations.EN_US, supportedLocales.indexOf(locale) === -1) {let lang = locale.split("-")[0].toLowerCase();locale = supportedLocales.find((item) => item.split("-")[0].toLowerCase() === lang) || Translations.EN_US;}',
)
R(
    "if (!Translations.foreignTranslations) await this.downloadTranslations(Translations.selectedLocale);}",
    "if (!Translations.foreignTranslations && BUNDLED_TRANSLATIONS[Translations.selectedLocale]) Translations.foreignTranslations = BUNDLED_TRANSLATIONS[Translations.selectedLocale];if (!Translations.foreignTranslations) await this.downloadTranslations(Translations.selectedLocale);}",
)
R(
    "static async downloadTranslations(locale) {try {",
    "static useBundledTranslations(locale) {let translations = BUNDLED_TRANSLATIONS[locale] || null;if (translations) window.localStorage.setItem(Translations.KEY_TRANSLATIONS, JSON.stringify(translations));else window.localStorage.removeItem(Translations.KEY_TRANSLATIONS);return Translations.foreignTranslations = translations, !!translations;}static async downloadTranslations(locale) {if (IS_PLAY_XBOX) return Translations.useBundledTranslations(locale);try {",
)
R(
    "static downloadTranslationsAsync(locale) {NATIVE_FETCH(",
    "static downloadTranslationsAsync(locale) {if (IS_PLAY_XBOX) return void Translations.useBundledTranslations(locale);NATIVE_FETCH(",
)

# ---------------------------------------------------------------------------
# 5. Microphone toggle without the (unavailable) exposed stream session
# ---------------------------------------------------------------------------
R(
    'class MicrophoneShortcut {static toggle(showToast = !0) {if (!window.BX_EXPOSED.streamSession) return !1;',
    'class MicrophoneShortcut {static getAudioSenderTracks() {let pc = STATES.currentStream.peerConnection;if (!pc) return [];try {return pc.getSenders().map((sender) => sender.track).filter((track) => track && track.kind === "audio" && track.readyState !== "ended");} catch (e) {return [];}}'
    'static toggleSenderTracks(showToast = !0) {let tracks = MicrophoneShortcut.getAudioSenderTracks();if (!tracks.length) return showToast && Toast.show(t("microphone"), "❌", { instant: !0 }), !1;let enableMic = !tracks[0].enabled;for (let track of tracks) track.enabled = enableMic;return showToast && Toast.show(t("microphone"), t(enableMic ? "unmuted" : "muted"), { instant: !0 }), BxEventBus.Stream.emit("microphone.state.changed", { state: enableMic ? "Enabled" : "Disabled" }), enableMic;}'
    'static emitCurrentState() {if (window.BX_EXPOSED.streamSession || !STATES.isPlaying) return;let tracks = MicrophoneShortcut.getAudioSenderTracks();tracks.length && BxEventBus.Stream.emit("microphone.state.changed", { state: tracks[0].enabled ? "Enabled" : "Disabled" });}'
    'static toggle(showToast = !0) {if (!window.BX_EXPOSED.streamSession) return MicrophoneShortcut.toggleSenderTracks(showToast);',
)

# ---------------------------------------------------------------------------
# 6. Settings: mark what can't work on play.xbox.com (applied before the storages are created)
# ---------------------------------------------------------------------------
R(
    "migrateStreamSettings();\r\nvar STORAGE = {Global: new GlobalSettingsStorage,",
    "migrateStreamSettings();\r\nIS_PLAY_XBOX && applyPlayXboxSettingOverrides();\r\nvar STORAGE = {Global: new GlobalSettingsStorage,",
)
R(
    "this.renderFullSettings = STATES.supportedRegion && STATES.isSignedIn,",
    "this.renderFullSettings = STATES.supportedRegion && (STATES.isSignedIn || IS_PLAY_XBOX),",
)
R(
    'let appVersion = document.querySelector("meta[name=gamepass-app-version]").content, appDate = new Date(document.querySelector("meta[name=gamepass-app-date]").content).toISOString().substring(0, 10);$parent.appendChild(CE("div", {class: "bx-settings-app-version"}, `xCloud website version ${appVersion} (${appDate})`));',
    'let appVersion = (document.querySelector("meta[name=gamepass-app-version]") || document.querySelector("meta[name=web-app-version]")).content, appDate = new Date((document.querySelector("meta[name=gamepass-app-date]") || document.querySelector("meta[name=web-app-build-time]")).content).toISOString().substring(0, 10);$parent.appendChild(CE("div", {class: "bx-settings-app-version"}, `${IS_PLAY_XBOX ? "play.xbox.com" : "xCloud website"} version ${appVersion} (${appDate})`));',
)
R(
    'group: "server",label: t("server"),items: [{pref: "server.region",multiLines: !0},{pref: "stream.locale",multiLines: !0},"server.ipv6.prefer"]}',
    'group: "server",label: t("server"),items: [{pref: "server.region",multiLines: !0},{pref: "stream.locale",multiLines: !0},"server.ipv6.prefer",...IS_PLAY_XBOX ? ["xhome.video.resolution", "xhome.ipv6.prefer"] : []]}',
)

# ---------------------------------------------------------------------------
# 7. Virtual controller (Mouse & Keyboard): feed it through navigator.getGamepads()
# ---------------------------------------------------------------------------
R(
    "else gamepad.RightThumbXAxis = x, gamepad.RightThumbYAxis = -y;window.BX_EXPOSED.inputChannel?.sendGamepadInput(performance.now(), [this.xCloudGamepad]);}",
    "else gamepad.RightThumbXAxis = x, gamepad.RightThumbYAxis = -y;this.sendVirtualInput();}",
)
R(
    "this.VIRTUAL_GAMEPAD.index = index;}pressButton(buttonIndex, pressed) {",
    'this.VIRTUAL_GAMEPAD.index = index, this.syncVirtualGamepad();}'
    'sendVirtualInput() {let inputChannel = window.BX_EXPOSED.inputChannel;if (inputChannel) inputChannel.sendGamepadInput(performance.now(), [this.xCloudGamepad]);else this.syncVirtualGamepad();}'
    'syncVirtualGamepad() {let gamepad = this.xCloudGamepad, virtualGamepad = this.VIRTUAL_GAMEPAD, keys = ["A", "B", "X", "Y", "LeftShoulder", "RightShoulder", "LeftTrigger", "RightTrigger", "View", "Menu", "LeftThumb", "RightThumb", "DPadUp", "DPadDown", "DPadLeft", "DPadRight", "Nexus"];'
    'virtualGamepad.buttons = keys.map((key) => {let value = gamepad[key] || 0;return { pressed: value > 0, touched: value > 0, value };}), virtualGamepad.axes = [gamepad.LeftThumbXAxis || 0, -(gamepad.LeftThumbYAxis || 0), gamepad.RightThumbXAxis || 0, -(gamepad.RightThumbYAxis || 0)], virtualGamepad.timestamp = performance.now();}'
    "pressButton(buttonIndex, pressed) {",
)
R(
    "} else this.xCloudGamepad[xCloudKey] = pressed ? 1 : 0;window.BX_EXPOSED.inputChannel?.sendGamepadInput(performance.now(), [this.xCloudGamepad]);}",
    "} else this.xCloudGamepad[xCloudKey] = pressed ? 1 : 0;this.sendVirtualInput();}",
)
R(
    'if (STATES.currentStream.titleInfo?.details.hasMkbSupport) NativeMkbHandler.getInstance()?.init();else EmulatedMkbHandler.getInstance()?.init();',
    'if (STATES.currentStream.titleInfo?.details.hasMkbSupport || hasPlayXboxNativeMkbSupport()) NativeMkbHandler.getInstance()?.init();else EmulatedMkbHandler.getInstance()?.init();',
)
R(
    'case "mkb.toggle":if (STATES.currentStream.titleInfo?.details.hasMkbSupport) NativeMkbHandler',
    'case "mkb.toggle":if (STATES.currentStream.titleInfo?.details.hasMkbSupport || hasPlayXboxNativeMkbSupport()) NativeMkbHandler',
)
# The old site broadcast its UI polling mode through a code patch; on play.xbox.com assume the game has the input.
R(
    'static settings = {settings: {},xCloudPollingMode: "all",',
    'static settings = {settings: {},xCloudPollingMode: IS_PLAY_XBOX ? "none" : "all",',
)
# Our own dialogs must read the real controllers (the site gets neutral input while a dialog is open).
R(
    "pollGamepad = () => {let gamepads = window.navigator.getGamepads();",
    "pollGamepad = () => {let gamepads = getRealGamepads();",
)
R(
    "static pressXboxButton() {let streamSession = window.BX_EXPOSED.streamSession;if (!streamSession) return;",
    "static pressXboxButton() {let streamSession = window.BX_EXPOSED.streamSession;if (!streamSession) return void (IS_PLAY_XBOX && PlayXboxGamepadBridge.pressNexus());",
)

# ---------------------------------------------------------------------------
# 8. Game bar: settings + stats buttons (the old stream HUD can't be patched on play.xbox.com)
# ---------------------------------------------------------------------------
R(
    "class ScreenshotAction extends BaseGameBarAction {",
    'class SettingsGameBarAction extends BaseGameBarAction {$content;constructor() {super();this.$content = createButton({style: 8,icon: BxIcon.BETTER_XCLOUD,title: t("better-xcloud"),onClick: this.onClick});}onClick = (e) => {super.onClick(e), SettingsDialog.getInstance().show();};}\r\n'
    'class StatsGameBarAction extends BaseGameBarAction {$content;constructor() {super();this.$content = createButton({style: 8,icon: BxIcon.STREAM_STATS,title: t("stream-stats"),onClick: this.onClick});}onClick = (e) => {super.onClick(e), StreamStats.getInstance().toggle();};}\r\n'
    "class ScreenshotAction extends BaseGameBarAction {",
)
R(
    "this.actions = [new ScreenshotAction,...STATES.userAgent.capabilities.touch && getGlobalPref",
    "this.actions = [...IS_PLAY_XBOX ? [new SettingsGameBarAction, new StatsGameBarAction] : [],new ScreenshotAction,...!IS_PLAY_XBOX && STATES.userAgent.capabilities.touch && getGlobalPref",
)

# ---------------------------------------------------------------------------
# 9. Old-site-only features: Remote Play popup, redirects, home URL
# ---------------------------------------------------------------------------
R(
    'if (!getGlobalPref("block.features").includes("remote-play")) RemotePlayManager.instance = new RemotePlayManager;',
    'if (!IS_PLAY_XBOX && !getGlobalPref("block.features").includes("remote-play")) RemotePlayManager.instance = new RemotePlayManager;',
)
R(
    "function localRedirect(path) {let url = window.location.href.substring(0, 31) + path,",
    "function localRedirect(path) {if (IS_PLAY_XBOX) return void (window.location.href = window.location.origin + mapLegacyPathToPlayXbox(path));let url = window.location.href.substring(0, 31) + path,",
)
R(
    "window.location.href = window.location.href.substring(0, 31)",
    "window.location.href = getXcloudHomeUrl()",
    count=2,
)

# ---------------------------------------------------------------------------
# 10. Network interceptors (xCloud)
# ---------------------------------------------------------------------------
R(
    'static async handleLogin(request, init) {let bypassServer = getGlobalPref("server.bypassRestriction");if (bypassServer !== "off") {let ip = BypassServerIps[bypassServer];ip && request.headers.set("X-Forwarded-For", ip);}',
    'static async handleLogin(request, init) {let bypassServer = getGlobalPref("server.bypassRestriction");if (bypassServer !== "off") {let ip = BypassServerIps[bypassServer];if (ip) request = toRequest(request, init), init = void 0, request.headers.set("X-Forwarded-For", ip);}',
)
R(
    "RemotePlayManager.getInstance()?.setXcloudToken(obj.gsToken);let serverRegex = /\\/\\/(\\w+)\\./,",
    "RemotePlayManager.getInstance()?.setXcloudToken(obj.gsToken);IS_PLAY_XBOX && (STATES.serverRegions = {});let serverRegex = /\\/\\/(\\w+)\\./,",
)
R(
    'return STATES.gsToken = obj.gsToken, BxEventBus.Script.emit("xcloud.server", { status: "ready" }), response.json = () => Promise.resolve(obj), response;}',
    'return STATES.gsToken = obj.gsToken, IS_PLAY_XBOX && savePlayXboxServerRegions(), BxEventBus.Script.emit("xcloud.server", { status: "ready" }), overrideResponseJson(response, obj);}',
)
R(
    'url = typeof request === "string" ? request : request.url, parsedUrl',
    "url = getRequestUrl(request), parsedUrl",
)
R(
    'let clone = request.clone(), body = await clone.json(), headers = {};for (let pair of clone.headers.entries())headers[pair[0]] = pair[1];if (PREF_STREAM_TARGET_RESOLUTION !== "auto") {let osName = getOsNameFromResolution(PREF_STREAM_TARGET_RESOLUTION);headers["x-ms-device-info"] = JSON.stringify(generateMsDeviceInfo(osName)), body.settings.osName = osName;}if (PREF_STREAM_PREFERRED_LOCALE !== "default") body.settings.locale = PREF_STREAM_PREFERRED_LOCALE;let newRequest = new Request(request, {body: JSON.stringify(body),headers});return NATIVE_FETCH(newRequest);}',
    'let baseRequest = toRequest(request, init), clone = baseRequest.clone(), body = null, headers = {};try {body = await clone.json();} catch (e) {return NATIVE_FETCH(request, init);}for (let pair of clone.headers.entries())headers[pair[0]] = pair[1];if (body && body.settings) {if (PREF_STREAM_TARGET_RESOLUTION !== "auto") {let osName = getOsNameFromResolution(PREF_STREAM_TARGET_RESOLUTION);headers["x-ms-device-info"] = JSON.stringify(IS_PLAY_XBOX ? mergeMsDeviceInfo(headers["x-ms-device-info"], osName) : generateMsDeviceInfo(osName)), body.settings.osName = osName;}if (PREF_STREAM_PREFERRED_LOCALE !== "default") body.settings.locale = PREF_STREAM_PREFERRED_LOCALE;}if (body && body.titleId) STATES.currentStream.xcloudTitleId = body.titleId;let newRequest = new Request(baseRequest, {body: JSON.stringify(body),headers});return NATIVE_FETCH(newRequest);}',
)
R(
    'static async handleConfiguration(request, init) {if (request.method !== "GET") return NATIVE_FETCH(request, init);',
    'static async handleConfiguration(request, init) {if (getRequestMethod(request, init) !== "GET") return NATIVE_FETCH(request, init);',
)
R(
    "return obj.clientStreamingConfigOverrides = JSON.stringify(overrides), response.json = () => Promise.resolve(obj), response.text = () => Promise.resolve(JSON.stringify(obj)), response;}",
    "return obj.clientStreamingConfigOverrides = JSON.stringify(overrides), overrideResponseJson(response, obj);}",
)
R(
    'static async handle(request, init) {let url = typeof request === "string" ? request : request.url;if (url.endsWith("/v2/login/user"))',
    'static async handle(request, init) {let url = getRequestUrl(request);if (url.endsWith("/v2/login/user"))',
)
R(
    'else if (url && url.endsWith("/ice") && url.includes("/sessions/") && request.method === "GET") return patchIceCandidates(request);return NATIVE_FETCH(request, init);}}',
    'else if (url && url.endsWith("/ice") && url.includes("/sessions/") && getRequestMethod(request, init) === "GET") return patchIceCandidates(toRequest(request, init));else if (IS_PLAY_XBOX && url.endsWith("/inputconfigs")) return XcloudInterceptor.handleInputConfigs(request, init);return NATIVE_FETCH(request, init);}'
    'static async handleInputConfigs(request, init) {let response = await NATIVE_FETCH(request, init);try {let obj = await response.clone().json(), items = Array.isArray(obj) ? obj : obj?.results || obj?.inputConfigurations || [];STATES.inputConfigs = STATES.inputConfigs || {};for (let item of items) {let id = item?.titleId || item?.id;if (id) STATES.inputConfigs[id] = item;}STATES.lastInputConfig = items.length === 1 ? items[0] : null, BxLogger.info("inputconfigs", items);} catch (e) {}return response;}}',
)

# ---------------------------------------------------------------------------
# 11. Network interceptors (Remote Play) - only the low-risk parts on play.xbox.com
# ---------------------------------------------------------------------------
R(
    "static async handle(request) {TouchController.disable();let clone = request.clone()",
    'static async handlePlayXbox(request, init) {let url = getRequestUrl(request), method = getRequestMethod(request, init);if (url.endsWith("/sessions/home/play")) {BxEventBus.Stream.emit("state.loading", {});let baseRequest = toRequest(request, init), headers = headersToObject(baseRequest.headers), osName = getOsNameFromResolution(getGlobalPref("xhome.video.resolution"));headers["x-ms-device-info"] = JSON.stringify(mergeMsDeviceInfo(headers["x-ms-device-info"], osName));let body = await baseRequest.clone().text();return NATIVE_FETCH(new Request(baseRequest, {headers,body}));}if (url.includes("/configuration") && method === "GET") return XhomeInterceptor.handleConfiguration(toRequest(request, init));if (url.endsWith("/ice") && url.includes("/sessions/") && method === "GET") return patchIceCandidates(toRequest(request, init), XhomeInterceptor.consoleAddrs);return NATIVE_FETCH(request, init);}'
    "static async handle(request, init) {if (TouchController.disable(), IS_PLAY_XBOX) return XhomeInterceptor.handlePlayXbox(request, init);let clone = request.clone()",
)
R(
    "xhrPrototype.open = function(method, url) {return this._url = url, nativeXhrOpen.apply(this, arguments);}",
    "xhrPrototype.open = function(method, url) {return this._url = String(url), nativeXhrOpen.apply(this, arguments);}",
)
R(
    'window.BX_FETCH = window.fetch = async (request, init) => {let url = typeof request === "string" ? request : request.url;',
    "window.BX_FETCH = window.fetch = async (request, init) => {let url = getRequestUrl(request);",
)
R(
    'window.location.pathname.includes("/play/consoles/launch/") && url.endsWith("/inputconfigs")) requestType = "xhome";',
    'isRemotePlayPath() && url.endsWith("/inputconfigs")) requestType = "xhome";',
)
R(
    'if (requestType === "xhome") return XhomeInterceptor.handle(request);',
    'if (requestType === "xhome") return XhomeInterceptor.handle(request, init);',
)

# ---------------------------------------------------------------------------
# 12. WebRTC + Web Audio patches that keep the original constructors' behaviour
# ---------------------------------------------------------------------------
R(
    'RTCPeerConnection.prototype.createDataChannel = function() {let dataChannel = nativeCreateDataChannel.apply(this, arguments);return BxEventBus.Stream.emit',
    'RTCPeerConnection.prototype.createDataChannel = function() {let dataChannel = nativeCreateDataChannel.apply(this, arguments);if (["input", "message", "control", "chat"].includes(dataChannel?.label)) STATES.currentStream.peerConnection = this;return BxEventBus.Stream.emit',
)
R(
    'let OrgRTCPeerConnection = window.RTCPeerConnection;window.RTCPeerConnection = function() {let conn = new OrgRTCPeerConnection;return STATES.currentStream.peerConnection = conn, conn.addEventListener("connectionstatechange", (e) => {BxLogger.info("connectionstatechange", conn.connectionState);}), conn;};}',
    'let OrgRTCPeerConnection = window.RTCPeerConnection;class BxRTCPeerConnection extends OrgRTCPeerConnection {constructor(...args) {super(...args);let conn = this, current = STATES.currentStream.peerConnection;if (!current || current.connectionState === "closed") STATES.currentStream.peerConnection = conn;conn.addEventListener("connectionstatechange", (e) => {BxLogger.info("connectionstatechange", conn.connectionState);});}}window.RTCPeerConnection = BxRTCPeerConnection;}',
)
R(
    'window.AudioContext = function(options) {if (options && options.latencyHint) options.latencyHint = 0;let ctx = new OrgAudioContext(options);return BxLogger.info("patchAudioContext", ctx, options), ctx.createGain = function() {let gainNode = nativeCreateGain.apply(this);return gainNode.gain.value = getStreamPref("audio.volume") / 100, STATES.currentStream.audioGainNode = gainNode, gainNode;}, STATES.currentStream.audioContext = ctx, ctx;};}',
    'class BxAudioContext extends OrgAudioContext {constructor(options) {if (options && options.latencyHint) options.latencyHint = 0;super(options);let ctx = this;BxLogger.info("patchAudioContext", ctx, options), ctx.createGain = function() {let gainNode = nativeCreateGain.apply(this, arguments);if (!IS_PLAY_XBOX || STATES.currentStream.inStream && !STATES.currentStream.audioGainNode) gainNode.gain.value = getStreamPref("audio.volume") / 100, STATES.currentStream.audioGainNode = gainNode;return gainNode;}, STATES.currentStream.audioContext = ctx;}}window.AudioContext = BxAudioContext;}',
)
R(
    'let $media = document.querySelector("div[data-testid=media-container] audio") ?? document.querySelector("div[data-testid=media-container] video");',
    'let $media = (IS_PLAY_XBOX ? STATES.currentStream.audioElement : null) ?? document.querySelector("div[data-testid=media-container] audio") ?? document.querySelector("#game-stream audio") ?? document.querySelector("div[data-testid=media-container] video");',
)

# ---------------------------------------------------------------------------
# 13. History / routes / page gates
# ---------------------------------------------------------------------------
R(
    'function onHistoryChanged(e) {if (e && e.arguments && e.arguments[0] && e.arguments[0].origin === "better-xcloud") return;NavigationDialogManager',
    'function onHistoryChanged(e) {if (e && e.arguments && e.arguments[0] && e.arguments[0].origin === "better-xcloud") return;if (IS_PLAY_XBOX && isSameStreamNavigation(e)) return;NavigationDialogManager',
)
R(
    'BxEventBus.Stream.on("state.loading", () => {if (window.location.pathname.includes("/launch/") && STATES.currentStream.titleInfo)',
    'BxEventBus.Stream.on("state.loading", () => {if (IS_PLAY_XBOX) return void (STATES.currentStream.routeKey = getStreamRouteKey(window.location.pathname), STATES.currentStream.inStream = !0, STATES.currentStream.titleSlug = getPlayXboxTitleSlug());if (window.location.pathname.includes("/launch/") && STATES.currentStream.titleInfo)',
)
R(
    'if (window.location.pathname.includes("/play/consoles/launch/")) if (currentStream.titleSlug = "remote-play", json.focus',
    'if (isRemotePlayPath()) if (currentStream.titleSlug = "remote-play", json.focus',
)
R(
    'if (window.location.pathname.includes("/auth/msa")) {',
    'if (!IS_PLAY_XBOX && window.location.pathname.includes("/auth/msa")) {',
)
R(
    'if (!window.location.pathname.match(/^\\/[a-zA-Z]{2}-[a-zA-Z]{2}\\/play/)) throw Error("[Better xCloud] Not xCloud page");',
    'if (!IS_PLAY_XBOX && !window.location.pathname.match(/^\\/[a-zA-Z]{2}-[a-zA-Z]{2}\\/play/)) throw Error("[Better xCloud] Not xCloud page");',
)
R(
    "if (STATES.isSignedIn = !!window.xbcUser?.isSignedIn, STATES.isSignedIn) RemotePlayManager.getInstance()?.initialize();",
    "if (!IS_PLAY_XBOX && (STATES.isSignedIn = !!window.xbcUser?.isSignedIn, STATES.isSignedIn)) RemotePlayManager.getInstance()?.initialize();",
)

# ---------------------------------------------------------------------------
# 14. CSS: embedded icon font (CSP blocks github.io), extra styles
# ---------------------------------------------------------------------------
font_b64 = base64.b64encode(open(FONT, "rb").read()).decode("ascii")
R(
    'src:url("https://redphx.github.io/better-xcloud/fonts/promptfont.otf");',
    'src:url("data:font/otf;base64,' + font_b64 + '");',
)
R(
    "function preloadFonts() {let $link",
    "function preloadFonts() {if (IS_PLAY_XBOX) return;let $link",
)
R(
    'let $style = CE("style", !1, css);document.documentElement.appendChild($style);}',
    'if (IS_PLAY_XBOX) css += PLAY_XBOX_CSS;let $style = CE("style", !1, css);document.documentElement.appendChild($style);}',
)

# ---------------------------------------------------------------------------
# 15. main(): no webpack patcher / old-site tracking patches; start the play.xbox.com adapters
# ---------------------------------------------------------------------------
R(
    "function main() {if (GhPagesUtils.fetchLatestCommit(),",
    "function main() {if (IS_PLAY_XBOX && setupPlayXbox(), GhPagesUtils.fetchLatestCommit(),",
)
R(
    "BX_FLAGS.CheckForUpdate && checkForUpdate(), Patcher.init(), disablePwa(),",
    "BX_FLAGS.CheckForUpdate && checkForUpdate(), !IS_PLAY_XBOX && Patcher.init(), disablePwa(),",
)
R(
    'patchAudioContext(), getGlobalPref("block.tracking")) patchMeControl(), disableAdobeAudienceManager();',
    'patchAudioContext(), !IS_PLAY_XBOX && getGlobalPref("block.tracking")) patchMeControl(), disableAdobeAudienceManager();',
)

PLAY_XBOX_BLOCK = open(os.path.join(HERE, "play_xbox_block.js"), encoding="utf-8").read()
R("function main() {", PLAY_XBOX_BLOCK + "function main() {")

out = src if INPUT_CRLF else src.replace("\r\n", "\n")
open(OUTPUT, "w", encoding="utf-8", newline="").write(out)
print("OK", OUTPUT, len(out.encode("utf-8")), "bytes")

# Metadata-only file for the userscript manager's update checks (@updateURL).
if OUTPUT.endswith(".user.js"):
    end = out.index("// ==/UserScript==") + len("// ==/UserScript==")
    meta_path = OUTPUT[: -len(".user.js")] + ".meta.js"
    open(meta_path, "w", encoding="utf-8", newline="").write(out[:end] + ("\r\n" if INPUT_CRLF else "\n"))
    print("OK", meta_path)
