// ===== play.xbox.com fork: adapters that replace the old webpack patches =====
function applyPlayXboxSettingOverrides() {
    let unsupportedNote = "⚠️ " + t("play-xbox-unsupported"),
        markUnsupported = (definitions, values) => {
            for (let key in values) {
                let definition = definitions[key];
                if (!definition) continue;
                definition.unsupported = !0;
                definition.unsupportedValue = values[key];
                definition.unsupportedNote = unsupportedNote;
            }
        };
    // These features depend on rewriting the old xbox.com/play code (or its DOM), which isn't possible on play.xbox.com.
    markUnsupported(GlobalSettingsStorage.DEFINITIONS, {
        "ui.layout": "default",
        "ui.theme": "default",
        "ui.imageQuality": 90,
        "ui.gameCard.waitTime.show": !1,
        "ui.streamMenu.simplify": !1,
        "ui.splashVideo.skip": !1,
        "ui.systemMenu.hideHandle": !1,
        "ui.feedbackDialog.disabled": !1,
        "ui.reduceAnimations": !1,
        "ui.hideSections": [],
        "loadingScreen.gameArt.show": !1,
        "loadingScreen.rocket": "show",
        "stream.video.preventResolutionDrops": !1,
        "stream.video.combineAudio": !1,
        "game.fortnite.forceConsole": !1,
        "nativeMkb.forcedGames": [],
        "touchController.mode": "default",
        "touchController.autoOff": !1,
        "touchController.opacity.default": 100,
        "touchController.style.standard": "default",
        "touchController.style.custom": "default",
    });
    markUnsupported(StreamSettingsStorage.DEFINITIONS, {
        "localCoOp.enabled": !1,
        "controller.pollingRate": 4,
        // "Quick glance" follows the old stream HUD; without it the stats bar would never hide again.
        "stats.quickGlance.enabled": !1,
    });
    let definitions = GlobalSettingsStorage.DEFINITIONS;
    // The Remote Play popup is replaced by play.xbox.com's own Remote Play page, so expose its settings here.
    definitions["xhome.video.resolution"].label = t("remote-play") + " ❯ " + t("target-resolution");
    definitions["xhome.ipv6.prefer"].label = t("remote-play") + " ❯ " + t("prefer-ipv6-server");
    definitions["audio.volume.booster.enabled"].experimental = !0;
    if (!definitions["mkb.enabled"].unsupported) definitions["mkb.enabled"].experimental = !0;
    let serverNote = definitions["server.region"].note;
    definitions["server.region"].note = () => (Object.keys(STATES.serverRegions).length ? serverNote : CE("div", !1, serverNote, CE("br"), "ⓘ " + t("play-xbox-servers-hint")));
}
function savePlayXboxServerRegions() {
    try {
        let regions = {};
        for (let name in STATES.serverRegions) {
            let region = STATES.serverRegions[name];
            regions[name] = {
                name: region.name,
                baseUri: region.baseUri,
                isDefault: region.isDefault,
                shortName: region.shortName,
                displayName: region.displayName,
                contintent: region.contintent,
            };
        }
        window.localStorage.setItem("BetterXcloud.PlayXbox.ServerRegions", JSON.stringify(regions));
    } catch (e) {}
}
function loadPlayXboxServerRegions() {
    // play.xbox.com only logs in to the streaming service when a game starts, so remember the last server list.
    if (Object.keys(STATES.serverRegions).length) return;
    try {
        let regions = JSON.parse(window.localStorage.getItem("BetterXcloud.PlayXbox.ServerRegions") || "{}");
        if (regions && typeof regions === "object") STATES.serverRegions = regions;
    } catch (e) {}
}
function hasPlayXboxNativeMkbSupport() {
    if (!IS_PLAY_XBOX) return !1;
    let titleId = STATES.currentStream.xcloudTitleId,
        configs = STATES.inputConfigs || {},
        config = (titleId && configs[titleId]) || STATES.lastInputConfig,
        types = config?.supportedInputTypes;
    return Array.isArray(types) && types.some((type) => typeof type === "string" && type.toUpperCase() === "MKB");
}
function mapLegacyPathToPlayXbox(path) {
    let match;
    if ((match = /^\/consoles\/launch\/([^\/?#]+)/.exec(path))) return "/remoteplay/" + match[1];
    if ((match = /^\/launch\/(?:[^\/?#]+\/)?([A-Z0-9]{12})(?:[\/?#]|$)/i.exec(path))) return "/stream/" + match[1];
    if (path.startsWith("/login/deviceCode")) return "/auth/device-code";
    if (path === "/play" || path === "/play/") return "/";
    return path;
}
function getPlayXboxTitleSlug(path) {
    path = path || window.location.pathname;
    let match = PLAY_XBOX_ROUTES.stream.exec(path);
    if (match) {
        let name = match[2] || match[1];
        try {
            name = decodeURIComponent(name);
        } catch (e) {}
        return productTitleToSlug(name.replace(/-/g, " ")) || "xcloud";
    }
    if (PLAY_XBOX_ROUTES.remotePlay.test(path)) return "remote-play";
    return "xcloud";
}
function isSameStreamNavigation(e) {
    // play.xbox.com rewrites the stream URL (e.g. adds the game's name), which isn't leaving the stream.
    try {
        let targetUrl = e?.arguments?.[2],
            targetPath = targetUrl ? new URL(targetUrl, window.location.href).pathname : window.location.pathname,
            targetKey = getStreamRouteKey(targetPath),
            currentKey = STATES.currentStream.routeKey || getStreamRouteKey(window.location.pathname);
        if (!targetKey || targetKey !== currentKey) return !1;
        // Keep the screenshot file name in sync with the game's name in the URL.
        if (STATES.currentStream.inStream && targetKey.startsWith("stream:")) STATES.currentStream.titleSlug = getPlayXboxTitleSlug(targetPath);
        return !0;
    } catch (ex) {
        return !1;
    }
}
class PlayXboxGamepadBridge {
    // Replaces the old "patchPollGamepads" code patch: controller shortcuts, controller customization,
    // vibration intensity and "pause input while a Better xCloud dialog is open" are applied to what
    // navigator.getGamepads() returns, which is what play.xbox.com's stream client polls.
    static nativeGetGamepads = null;
    static states = {};
    static actuatorOwners = new WeakMap();
    static forceNexusUntil = 0;
    static BUTTON_KEYS = ["A", "B", "X", "Y", "LeftShoulder", "RightShoulder", "LeftTrigger", "RightTrigger", "View", "Menu", "LeftThumb", "RightThumb", "DPadUp", "DPadDown", "DPadLeft", "DPadRight", "Nexus", "Share"];
    static install() {
        let navigator = window.navigator;
        if (PlayXboxGamepadBridge.nativeGetGamepads || typeof navigator.getGamepads !== "function") return;
        let nativeGetGamepads = navigator.getGamepads.bind(navigator);
        PlayXboxGamepadBridge.nativeGetGamepads = nativeGetGamepads;
        window.BX_NATIVE_GET_GAMEPADS = nativeGetGamepads;
        navigator.getGamepads = function () {
            return PlayXboxGamepadBridge.getGamepads();
        };
        let HapticActuator = window.GamepadHapticActuator;
        if (HapticActuator?.prototype?.playEffect) {
            let nativePlayEffect = HapticActuator.prototype.playEffect;
            HapticActuator.prototype.playEffect = function (type, params) {
                let intensity = PlayXboxGamepadBridge.getVibrationIntensity(this);
                if (intensity <= 0) return Promise.resolve("complete");
                if (intensity < 1 && params) {
                    params = Object.assign({}, params);
                    for (let key of ["strongMagnitude", "weakMagnitude", "leftTrigger", "rightTrigger"]) if (typeof params[key] === "number") params[key] *= intensity;
                }
                return nativePlayEffect.call(this, type, params);
            };
        }
    }
    static pressNexus() {
        PlayXboxGamepadBridge.forceNexusUntil = performance.now() + 150;
    }
    static getVibrationIntensity(actuator) {
        let gamepadId = PlayXboxGamepadBridge.actuatorOwners.get(actuator),
            customization = gamepadId && window.BX_STREAM_SETTINGS?.controllers?.[gamepadId]?.customization;
        return customization && typeof customization.vibrationIntensity === "number" ? customization.vibrationIntensity : 1;
    }
    static getGamepads() {
        let gamepads = PlayXboxGamepadBridge.nativeGetGamepads();
        if (!gamepads) return gamepads;
        for (let gamepad of gamepads) gamepad?.vibrationActuator && PlayXboxGamepadBridge.actuatorOwners.set(gamepad.vibrationActuator, gamepad.id);
        let paused = !!window.BX_EXPOSED?.disableGamepadPolling;
        if (!paused && !STATES.isPlaying) return gamepads;
        let result = Array.from(gamepads);
        for (let i = 0; i < result.length; i++) {
            let gamepad = result[i];
            if (!gamepad || !gamepad.connected || gamepad.id === VIRTUAL_GAMEPAD_ID) continue;
            try {
                result[i] = paused ? PlayXboxGamepadBridge.neutralize(gamepad) : PlayXboxGamepadBridge.transform(gamepad);
            } catch (e) {
                BxLogger.error("PlayXboxGamepadBridge", e);
            }
        }
        return result;
    }
    static getState(gamepad) {
        let state = PlayXboxGamepadBridge.states[gamepad.index];
        if (!state || state.id !== gamepad.id)
            state = PlayXboxGamepadBridge.states[gamepad.index] = { id: gamepad.id, homeHeld: !1, homeStart: 0, shortcutPressed: 0, releaseUntil: 0, sharePressed: !1, signature: "", timestamp: gamepad.timestamp };
        return state;
    }
    static toXcloud(gamepad) {
        let data = {},
            keys = PlayXboxGamepadBridge.BUTTON_KEYS,
            axes = gamepad.axes;
        for (let i = 0; i < keys.length; i++) {
            let button = gamepad.buttons[i];
            data[keys[i]] = !button ? 0 : i === 6 || i === 7 ? button.value : button.pressed ? button.value || 1 : 0;
        }
        data.LeftThumbXAxis = axes[0] || 0;
        data.LeftThumbYAxis = -(axes[1] || 0);
        data.RightThumbXAxis = axes[2] || 0;
        data.RightThumbYAxis = -(axes[3] || 0);
        return data;
    }
    static createSnapshot(gamepad, data, state) {
        let keys = PlayXboxGamepadBridge.BUTTON_KEYS,
            buttons = [],
            buttonCount = Math.max(gamepad.buttons.length, 17);
        for (let i = 0; i < buttonCount; i++) {
            let value = i < keys.length ? data[keys[i]] || 0 : gamepad.buttons[i]?.value || 0,
                pressed = i === 6 || i === 7 ? value >= 0.1 : value > 0;
            buttons.push({ pressed, touched: pressed, value });
        }
        let axes = Array.from(gamepad.axes);
        axes[0] = data.LeftThumbXAxis;
        axes[1] = -data.LeftThumbYAxis;
        axes[2] = data.RightThumbXAxis;
        axes[3] = -data.RightThumbYAxis;
        let signature = buttons.map((button) => button.value.toFixed(3)).join(",") + "|" + axes.map((axis) => (axis || 0).toFixed(3)).join(",");
        if (signature !== state.signature) {
            state.signature = signature;
            state.timestamp = Math.max(performance.now(), gamepad.timestamp);
        }
        return {
            id: gamepad.id,
            index: gamepad.index,
            connected: gamepad.connected,
            mapping: gamepad.mapping,
            timestamp: state.timestamp,
            axes,
            buttons,
            vibrationActuator: gamepad.vibrationActuator,
            hapticActuators: gamepad.hapticActuators,
        };
    }
    static neutralize(gamepad) {
        let data = { LeftThumbXAxis: 0, LeftThumbYAxis: 0, RightThumbXAxis: 0, RightThumbYAxis: 0 };
        for (let key of PlayXboxGamepadBridge.BUTTON_KEYS) data[key] = 0;
        return PlayXboxGamepadBridge.createSnapshot(gamepad, data, PlayXboxGamepadBridge.getState(gamepad));
    }
    static transform(gamepad) {
        let state = PlayXboxGamepadBridge.getState(gamepad),
            controller = window.BX_STREAM_SETTINGS?.controllers?.[gamepad.id],
            customization = controller?.customization,
            btnHome = gamepad.buttons[16],
            now = performance.now();
        // Xbox button + another button = shortcut. The Xbox button press is only forwarded when no shortcut was used.
        if (controller?.shortcuts && btnHome) {
            if (btnHome.pressed) {
                if (!state.homeHeld) {
                    state.homeHeld = !0;
                    state.homeStart = now;
                    state.shortcutPressed = 0;
                    state.releaseUntil = 0;
                    ControllerShortcut.reset(gamepad.index);
                }
                if (ControllerShortcut.handle(gamepad)) state.shortcutPressed += 1;
                return PlayXboxGamepadBridge.neutralize(gamepad);
            }
            if (state.homeHeld) {
                state.homeHeld = !1;
                if (state.shortcutPressed === 0) state.releaseUntil = now + (now - state.homeStart >= 500 ? 500 : 100);
            }
        }
        let sharePressed = !!gamepad.buttons[17]?.pressed,
            shareJustPressed = sharePressed && !state.sharePressed,
            pressNexus = state.releaseUntil > now || PlayXboxGamepadBridge.forceNexusUntil > now;
        state.sharePressed = sharePressed;
        if (!customization && !pressNexus && !shareJustPressed) return gamepad;
        let data = PlayXboxGamepadBridge.toXcloud(gamepad),
            shareHandled = customization ? PlayXboxGamepadBridge.applyCustomization(data, customization, sharePressed) : !1;
        if (shareJustPressed && !shareHandled) window.dispatchEvent(new Event(BxEvent.CAPTURE_SCREENSHOT));
        if (pressNexus) data.Nexus = 1;
        else if (!customization) return gamepad;
        return PlayXboxGamepadBridge.createSnapshot(gamepad, data, state);
    }
    static applyCustomization(gamepad, customization, sharePressed) {
        // Same logic as the original "controller_customization" code patch, applied to standard gamepads.
        let { mapping, ranges } = customization,
            pressedButtons = {},
            releasedButtons = {},
            isModified = !1,
            shareHandled = !1;
        for (let trigger of ["LeftTrigger", "RightTrigger"]) {
            if (!ranges[trigger]) continue;
            let [from, to] = ranges[trigger];
            gamepad[trigger] = gamepad[trigger] > to ? 1 : gamepad[trigger];
            gamepad[trigger] = gamepad[trigger] < from ? 0 : gamepad[trigger];
        }
        for (let stick of ["Left", "Right"]) {
            let range = ranges[stick + "Thumb"];
            if (!range) continue;
            let [from, to] = range,
                xKey = stick + "ThumbXAxis",
                yKey = stick + "ThumbYAxis",
                x = gamepad[xKey],
                y = gamepad[yKey],
                length = Math.abs(Math.sqrt(x * x + y * y)),
                newLength = length > to ? 1 : length;
            newLength = newLength < from ? 0 : newLength;
            if (newLength !== length && length > 0) {
                gamepad[xKey] = x * (newLength / length);
                gamepad[yKey] = y * (newLength / length);
            }
        }
        if (sharePressed && "Share" in mapping) {
            let targetButton = mapping.Share;
            if (typeof targetButton === "string") pressedButtons[targetButton] = 1;
            releasedButtons.Share = 0;
            shareHandled = isModified = !0;
        }
        for (let key in mapping) {
            if (key === "Share") continue;
            let mappedKey = mapping[key];
            if (key === "LeftStickAxes" || key === "RightStickAxes") {
                let [sourceX, sourceY, targetX, targetY] = key === "LeftStickAxes" ? ["LeftThumbXAxis", "LeftThumbYAxis", "RightThumbXAxis", "RightThumbYAxis"] : ["RightThumbXAxis", "RightThumbYAxis", "LeftThumbXAxis", "LeftThumbYAxis"];
                if (typeof mappedKey === "string") {
                    let rangeX = gamepad[sourceX],
                        rangeY = gamepad[sourceY];
                    if (Math.abs(Math.sqrt(rangeX * rangeX + rangeY * rangeY)) >= 0.1) {
                        pressedButtons[targetX] = rangeX;
                        pressedButtons[targetY] = rangeY;
                    }
                }
                releasedButtons[sourceX] = 0;
                releasedButtons[sourceY] = 0;
                isModified = !0;
            } else if (typeof mappedKey === "string") {
                let pressed = !1,
                    value = 0;
                if (key === "LeftTrigger" || key === "RightTrigger") {
                    let currentRange = gamepad[key];
                    if (mappedKey === "LeftTrigger" || mappedKey === "RightTrigger") {
                        pressed = currentRange >= 0.1;
                        value = currentRange;
                    } else {
                        pressed = !0;
                        value = currentRange >= 0.9 ? 1 : 0;
                    }
                } else if (gamepad[key]) {
                    pressed = !0;
                    value = gamepad[key];
                }
                if (pressed) {
                    pressedButtons[mappedKey] = value;
                    releasedButtons[key] = 0;
                    isModified = !0;
                }
            } else if (mappedKey === !1) {
                pressedButtons[key] = 0;
                isModified = !0;
            }
        }
        isModified && Object.assign(gamepad, releasedButtons, pressedButtons);
        return shareHandled;
    }
}
class PlayXboxMedia {
    // Replaces the old "patchAudioMediaStream" code patch (volume booster) and remembers the stream's <audio>.
    static install() {
        let prototype = HTMLMediaElement.prototype,
            descriptor = Object.getOwnPropertyDescriptor(prototype, "srcObject");
        if (!descriptor || !descriptor.get || !descriptor.set) return;
        Object.defineProperty(prototype, "srcObject", {
            configurable: !0,
            enumerable: descriptor.enumerable,
            get() {
                return descriptor.get.call(this);
            },
            set(value) {
                descriptor.set.call(this, value);
                try {
                    PlayXboxMedia.onSrcObjectChanged(this, value);
                } catch (e) {
                    BxLogger.error("PlayXboxMedia", e);
                }
            },
        });
    }
    static isStreamAudio(stream) {
        let pc = STATES.currentStream.peerConnection;
        if (!pc || !(stream instanceof MediaStream)) return !1;
        let tracks = stream.getAudioTracks();
        if (!tracks.length) return !1;
        try {
            let receiverTracks = pc.getReceivers().map((receiver) => receiver.track);
            return tracks.some((track) => receiverTracks.includes(track));
        } catch (e) {
            return !1;
        }
    }
    static onSrcObjectChanged($media, stream) {
        // play.xbox.com detaches the stream from its <video> when the session ends, even if it stays on the same page.
        // Wait a moment so a quick re-attach (reconnect) doesn't count as the end of the session.
        if (!stream && STATES.isPlaying && $media === STATES.currentStream.streamPlayerManager?.$video) {
            window.setTimeout(() => {
                if (STATES.isPlaying && !$media.srcObject && $media === STATES.currentStream.streamPlayerManager?.$video) BxEventBus.Stream.emit("state.stopped", {});
            }, 1500);
            return;
        }
        if (!($media instanceof HTMLAudioElement) || !stream || !PlayXboxMedia.isStreamAudio(stream)) return;
        STATES.currentStream.audioElement = $media;
        if (!getGlobalPref("audio.volume.booster.enabled") || STATES.currentStream.audioGainNode) return;
        if (!STATES.currentStream.audioContext)
            try {
                new AudioContext();
            } catch (e) {
                BxLogger.error("PlayXboxMedia", e);
                return;
            }
        BxExposed.setupGainNode($media, stream);
    }
}
class PlayXboxHeader {
    // Better xCloud button in play.xbox.com's title bar (replaces the old header injection).
    static instance;
    static getInstance = () => PlayXboxHeader.instance ?? (PlayXboxHeader.instance = new PlayXboxHeader());
    LOG_TAG = "PlayXboxHeader";
    $wrapper;
    $btnSettings;
    observer = null;
    scheduled = !1;
    retryTimeoutId = null;
    constructor() {
        BxLogger.info(this.LOG_TAG, "constructor()");
        this.$btnSettings = createButton({
            classes: ["bx-header-settings-button", "bx-play-header-button"],
            icon: BxIcon.BETTER_XCLOUD,
            label: t("better-xcloud"),
            title: t("better-xcloud"),
            style: 16 | 64,
            onClick: (e) => {
                e.preventDefault();
                SettingsDialog.getInstance().show();
            },
        });
        this.$wrapper = CE("div", { class: "no-drag-region pointer-events-auto shrink-0 bx-play-header-wrapper" }, this.$btnSettings);
        BxEventBus.Script.on("xcloud.server", ({ status }) => {
            if (status === "ready") {
                STATES.isSignedIn = !0;
                this.updateLabel();
            } else if (status === "error") Toast.show(t("server-list-error"), "❌", { instant: !0 });
            else if (status === "unavailable") STATES.supportedRegion = !1;
        });
        this.updateLabel();
    }
    updateLabel() {
        let $label = this.$btnSettings.querySelector("span");
        $label && ($label.textContent = getPreferredServerRegion(!0) || t("better-xcloud"));
    }
    static isHydrated($elm) {
        // Don't touch server-rendered markup before React has hydrated it (that would cause a hydration mismatch).
        return Object.keys($elm).some((key) => key.startsWith("__reactFiber") || key.startsWith("__reactProps"));
    }
    inject = () => {
        this.scheduled = !1;
        if (this.$wrapper.isConnected) return;
        let $anchor = document.getElementById("title-bar-notifications")?.closest("div.no-drag-region");
        if (!$anchor) {
            let $right = document.querySelector("div[role=toolbar]")?.lastElementChild;
            $anchor = $right?.lastElementChild;
        }
        if (!$anchor?.parentElement) return;
        if (!PlayXboxHeader.isHydrated($anchor)) {
            this.retryTimeoutId && window.clearTimeout(this.retryTimeoutId);
            this.retryTimeoutId = window.setTimeout(this.inject, 500);
            return;
        }
        $anchor.parentElement.insertBefore(this.$wrapper, $anchor);
    };
    start() {
        let begin = () => {
            this.inject();
            this.observer = new MutationObserver(() => {
                if (!this.scheduled && !this.$wrapper.isConnected) {
                    this.scheduled = !0;
                    window.requestAnimationFrame(this.inject);
                }
            });
            this.observer.observe(document.body, { childList: !0, subtree: !0 });
        };
        if (document.body) begin();
        else document.addEventListener("DOMContentLoaded", begin, { once: !0 });
    }
}
function setupPlayXbox() {
    BxLogger.info("PlayXbox", "setup");
    loadPlayXboxServerRegions();
    PlayXboxGamepadBridge.install();
    PlayXboxMedia.install();
    PlayXboxHeader.getInstance().start();
    BxEventBus.Stream.on("state.playing", () => {
        // Shows the microphone button in the game bar when the stream has a microphone track.
        window.setTimeout(MicrophoneShortcut.emitCurrentState, 1500);
        window.setTimeout(MicrophoneShortcut.emitCurrentState, 6000);
    });
    return !0;
}
var PLAY_XBOX_CSS =
    ".bx-play-header-wrapper{display:flex;align-items:center;height:100%}.bx-play-header-wrapper .bx-button.bx-play-header-button{display:inline-flex;align-items:center;gap:8px;height:38px;padding:0 14px;border-radius:19px;font-size:13px;white-space:nowrap}.bx-play-header-wrapper .bx-button.bx-play-header-button svg{width:16px;height:16px;flex-shrink:0}.bx-play-header-wrapper .bx-button.bx-play-header-button span{line-height:normal;margin:0}@media screen and (max-width:640px){.bx-play-header-wrapper .bx-button.bx-play-header-button{padding:0 11px}.bx-play-header-wrapper .bx-button.bx-play-header-button span{display:none}}";
// ===== end of play.xbox.com adapters =====
