// Minimal stand-in for play.xbox.com: only the behaviours the fork hooks into.
const state = (window.__mockState = { log: [] });
const LOGIN_URL = "https://xgpuweb.gssv-play-prod.xboxlive.com/v2/login/user";

// Simulate React hydrating the server-rendered title bar a bit after load.
const hydrateDelay = Number(new URLSearchParams(location.search).get("hydrateDelay") || 800);
setTimeout(() => {
    document.querySelectorAll("[role=toolbar], [role=toolbar] *").forEach((el) => {
        el.__reactFiber$mock = {};
        el.__reactProps$mock = {};
    });
    state.hydratedAt = performance.now();
}, hydrateDelay);

async function login() {
    // play.xbox.com's auth service passes a Request object to globalThis.fetch.
    const request = new Request(LOGIN_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-gssv-client": "XboxComBrowser" },
        body: JSON.stringify({ offeringId: "xgpuweb", token: "mock-user-token" }),
    });
    const response = await globalThis.fetch(request);
    state.loginJson = await response.json();
    state.loginCloneJson = await response.clone().json();
    state.loginRequestReusable = !request.bodyUsed;
    return state.loginJson;
}

function deviceInfo() {
    return JSON.stringify({
        appInfo: { env: { clientAppId: "play.xbox.com", clientAppType: "browser", clientAppVersion: "1.0.2611.1623", clientSdkVersion: "11.0.0" } },
        dev: { os: { name: "android", ver: "1", platform: "web" }, hw: { make: "x", model: "y", sdktype: "web" }, browser: { browserName: "chrome", browserVersion: "142" }, displayInfo: { dimensions: { widthInPixels: 1366, heightInPixels: 768 } } },
    });
}

function createMediaElements() {
    const root = document.createElement("div");
    root.id = "game-stream";
    root.setAttribute("data-testid", "root-container");
    root.className = "relative w-full h-full";
    root.style.cssText = "position:relative;width:960px;height:540px;background:#000";
    const media = document.createElement("div");
    media.setAttribute("data-testid", "media-container");
    media.className = "w-full h-full";
    media.style.cssText = "width:100%;height:100%";
    root.appendChild(media);
    document.getElementById("app").appendChild(root);
    const video = document.createElement("video");
    video.style.width = "100%";
    video.style.height = "100%";
    video.style.objectFit = "contain";
    video.autoplay = true;
    video.playsInline = true;
    video.muted = true;
    media.appendChild(video);
    const audio = document.createElement("audio");
    audio.autoplay = true;
    media.appendChild(audio);
    return { video, audio };
}

async function setupWebRtc(withMic) {
    const canvas = document.createElement("canvas");
    canvas.width = 1280;
    canvas.height = 720;
    const ctx2d = canvas.getContext("2d");
    let frame = 0;
    state.drawTimer = setInterval(() => {
        ctx2d.fillStyle = `hsl(${(frame++ * 7) % 360},60%,35%)`;
        ctx2d.fillRect(0, 0, 1280, 720);
        ctx2d.fillStyle = "#fff";
        ctx2d.font = "64px sans-serif";
        ctx2d.fillText("Mock stream frame " + frame, 120, 380);
    }, 33);
    const videoTrack = canvas.captureStream(30).getVideoTracks()[0];
    const toneCtx = new AudioContext();
    const osc = toneCtx.createOscillator();
    const toneDest = toneCtx.createMediaStreamDestination();
    osc.connect(toneDest);
    osc.start();
    const audioTrack = toneDest.stream.getAudioTracks()[0];

    const server = new RTCPeerConnection();
    const client = new RTCPeerConnection({ bundlePolicy: "max-bundle" });
    state.client = client;
    state.server = server;
    client.createDataChannel("input");
    client.createDataChannel("message");
    client.createDataChannel("control");
    client.addTransceiver("video", { direction: "recvonly" });
    const audioTransceiver = client.addTransceiver("audio", { direction: withMic ? "sendrecv" : "recvonly" });
    if (withMic) {
        const micOsc = toneCtx.createOscillator();
        const micDest = toneCtx.createMediaStreamDestination();
        micOsc.connect(micDest);
        micOsc.start();
        await audioTransceiver.sender.replaceTrack(micDest.stream.getAudioTracks()[0]);
    }
    client.onicecandidate = (e) => e.candidate && server.addIceCandidate(e.candidate);
    server.onicecandidate = (e) => e.candidate && client.addIceCandidate(e.candidate);
    const { video, audio } = createMediaElements();
    state.video = video;
    state.audio = audio;
    client.ontrack = (e) => {
        if (e.track.kind === "video") {
            video.srcObject = new MediaStream([e.track]);
            video.play().catch((err) => state.log.push("video.play " + err));
        } else {
            audio.srcObject = new MediaStream([e.track]);
            audio.play().catch((err) => state.log.push("audio.play " + err));
        }
    };
    const offer = await client.createOffer();
    await client.setLocalDescription(offer);
    state.localSdp = client.localDescription.sdp;
    await server.setRemoteDescription(client.localDescription);
    const [videoTransceiver, serverAudio] = server.getTransceivers();
    videoTransceiver.direction = "sendonly";
    await videoTransceiver.sender.replaceTrack(videoTrack);
    serverAudio.direction = withMic ? "sendrecv" : "sendonly";
    await serverAudio.sender.replaceTrack(audioTrack);
    const answer = await server.createAnswer();
    await server.setLocalDescription(answer);
    await client.setRemoteDescription(server.localDescription);
}

async function startStream({ withMic = true, vanityUrl = true } = {}) {
    history.pushState({ key: "s1" }, "", "/stream/9NNFG8BQRCXL");
    await login();
    const regions = state.loginJson.offeringSettings.regions;
    const region = regions.find((r) => r.isDefault) || regions[0];
    const base = region.baseUri;
    state.playBase = base;
    state.inputConfigs = await (
        await globalThis.fetch(base + "/v2/titles/inputconfigs", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ titleIds: ["FORZAHORIZON5"], titleIdType: "XboxTitleId" }),
        })
    ).json();
    // PlayService style: globalThis.fetch(url, init)
    const playResponse = await globalThis.fetch(base + "/v5/sessions/cloud/play", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-ms-device-info": deviceInfo(), Authorization: "Bearer " + state.loginJson.gsToken },
        body: JSON.stringify({
            titleId: "FORZAHORIZON5",
            clientSessionId: "mock-session",
            settings: { nanoVersion: "V3;WebrtcTransport.dll", osName: "android", locale: "en-US", sdkType: "web", useIceConnection: !1, enableTextToSpeech: !1, highContrast: 0 },
            serverId: "",
            fallbackRegionNames: [],
        }),
    });
    const play = await playResponse.json();
    if (vanityUrl) history.replaceState({ key: "s2" }, "", "/stream/9NNFG8BQRCXL/forza-horizon-5");
    state.waitTime = await (await globalThis.fetch(base + "/v1/waittime/FORZAHORIZON5")).json();
    const configResponse = await globalThis.fetch(new Request(base + "/" + play.sessionPath + "/configuration"));
    state.configuration = await configResponse.json();
    const iceResponse = await globalThis.fetch(base + "/" + play.sessionPath + "/ice", { method: "GET" });
    state.ice = await iceResponse.json();
    await setupWebRtc(withMic);
    return play;
}

function leaveStream() {
    clearInterval(state.drawTimer);
    try {
        state.client.close();
        state.server.close();
    } catch (e) {}
    document.getElementById("game-stream")?.remove();
    history.pushState({ key: "home" }, "", "/");
}

window.__mock = { login, startStream, leaveStream };
