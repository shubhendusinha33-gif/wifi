(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const video = $("video");
  const overlay = $("overlay");
  const ctx = overlay.getContext("2d");
  const placeholder = $("cameraPlaceholder");
  const stageHint = $("stageHint");
  const eventLog = $("eventLog");
  const alertBanner = $("alertBanner");
  const alertText = $("alertText");

  const state = {
    step: 1,
    running: false,
    paused: false,
    model: null,
    faceReady: false,
    stream: null,
    gateBox: null, // {x1,y1,x2,y2} in canvas coords 0..1
    closedSample: null, // ImageData-like average brightness signature
    lineX: null, // normalized 0..1
    leftMeans: "in",
    tracks: new Map(),
    nextId: 1,
    counts: {
      in: { total: 0, M: 0, F: 0, K: 0 },
      out: { total: 0, M: 0, F: 0, K: 0 },
    },
    gateOpen: null,
    openSince: null,
    alertActive: false,
    lastDetectAt: 0,
    clickMode: null, // 'gate1' | 'gate2' | 'line'
    gateClick: null,
  };

  function logEvent(message) {
    const li = document.createElement("li");
    const t = new Date().toLocaleTimeString();
    li.innerHTML = `<span class="time">${t}</span>${message}`;
    eventLog.prepend(li);
    while (eventLog.children.length > 40) eventLog.lastChild.remove();
  }

  function setStep(n) {
    state.step = n;
    for (let i = 1; i <= 4; i++) {
      const el = $(`step${i}`);
      if (el) el.hidden = i !== n;
    }
    const titles = {
      1: "Step 1 — Start camera",
      2: "Step 2 — Mark the gate",
      3: "Step 3 — Save “gate closed”",
      4: "Step 4 — Draw walk line",
    };
    const hints = {
      1: "Step 1 of 4 — turn on the camera",
      2: "Step 2 of 4 — click two corners of the gate",
      3: "Step 3 of 4 — save a closed-gate picture",
      4: "Step 4 of 4 — click once to place the walk line",
    };
    $("wizardTitle").textContent = titles[n];
    stageHint.textContent = hints[n];
    if (n === 2) {
      $("wizardText").textContent =
        "On the video, click the top-left of the gate, then the bottom-right.";
      state.clickMode = "gate1";
    } else if (n === 3) {
      $("wizardText").textContent =
        "Make sure the gate looks closed in the camera, then press the button.";
      state.clickMode = null;
    } else if (n === 4) {
      $("wizardText").textContent =
        "People crossing this line will be counted as IN or OUT.";
      state.clickMode = "line";
    }
  }

  function resizeOverlay() {
    const rect = video.getBoundingClientRect();
    const w = Math.max(1, Math.round(rect.width));
    const h = Math.max(1, Math.round(rect.height));
    if (overlay.width !== w || overlay.height !== h) {
      overlay.width = w;
      overlay.height = h;
    }
  }

  function toCanvasXY(evt) {
    const rect = overlay.getBoundingClientRect();
    return {
      x: (evt.clientX - rect.left) / rect.width,
      y: (evt.clientY - rect.top) / rect.height,
    };
  }

  function drawHud(people = []) {
    resizeOverlay();
    const w = overlay.width;
    const h = overlay.height;
    ctx.clearRect(0, 0, w, h);

    if (state.gateBox) {
      const { x1, y1, x2, y2 } = state.gateBox;
      ctx.strokeStyle = state.gateOpen ? "#e11d48" : "#16a34a";
      ctx.lineWidth = 3;
      ctx.strokeRect(x1 * w, y1 * h, (x2 - x1) * w, (y2 - y1) * h);
      ctx.fillStyle = state.gateOpen ? "rgba(225,29,72,0.12)" : "rgba(22,163,74,0.12)";
      ctx.fillRect(x1 * w, y1 * h, (x2 - x1) * w, (y2 - y1) * h);
    } else if (state.gateClick) {
      ctx.fillStyle = "#c45c26";
      ctx.beginPath();
      ctx.arc(state.gateClick.x * w, state.gateClick.y * h, 6, 0, Math.PI * 2);
      ctx.fill();
    }

    if (state.lineX != null) {
      ctx.strokeStyle = "#0f3d2e";
      ctx.lineWidth = 3;
      ctx.setLineDash([8, 6]);
      ctx.beginPath();
      ctx.moveTo(state.lineX * w, 0);
      ctx.lineTo(state.lineX * w, h);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#0f3d2e";
      ctx.font = "600 14px DM Sans, sans-serif";
      const leftLabel = state.leftMeans === "in" ? "IN" : "OUT";
      const rightLabel = state.leftMeans === "in" ? "OUT" : "IN";
      ctx.fillText(leftLabel, Math.max(8, state.lineX * w - 48), 22);
      ctx.fillText(rightLabel, Math.min(w - 40, state.lineX * w + 10), 22);
    }

    for (const p of people) {
      const [x, y, bw, bh] = p.bbox;
      ctx.strokeStyle = "#2563eb";
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, bw, bh);
      ctx.fillStyle = "rgba(37,99,235,0.85)";
      ctx.font = "600 12px IBM Plex Mono, monospace";
      ctx.fillText(`${p.kind} #${p.id}`, x, Math.max(14, y - 4));
    }
  }

  async function startCamera() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      state.stream = stream;
      video.srcObject = stream;
      await video.play();
      placeholder.hidden = true;
      logEvent("Camera started");
      $("btnStartCam").disabled = true;
      $("btnStartCam").textContent = "Loading people detector…";
      stageHint.textContent = "Loading the free people detector (one-time)…";

      state.model = await cocoSsd.load({ base: "lite_mobilenet_v2" });
      try {
        const modelUrl = "https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1.7.15/model";
        await faceapi.nets.tinyFaceDetector.loadFromUri(modelUrl);
        await faceapi.nets.ageGenderNet.loadFromUri(modelUrl);
        state.faceReady = true;
        logEvent("Face age/gender helper ready");
      } catch (faceErr) {
        console.warn(faceErr);
        state.faceReady = false;
        logEvent("Face helper skipped — still counting people");
      }
      $("btnStartCam").textContent = "Camera ready";
      setStep(2);
      requestAnimationFrame(loop);
    } catch (err) {
      console.error(err);
      alert(
        "Could not open the camera.\n\nUse Chrome or Edge, allow camera permission, and open this page from a local link (not always from a saved file)."
      );
      logEvent("Camera failed — allow permission and retry");
    }
  }

  function sampleGateSignature() {
    if (!state.gateBox || video.videoWidth === 0) return null;
    const { x1, y1, x2, y2 } = state.gateBox;
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    const sx = Math.floor(x1 * vw);
    const sy = Math.floor(y1 * vh);
    const sw = Math.max(2, Math.floor((x2 - x1) * vw));
    const sh = Math.max(2, Math.floor((y2 - y1) * vh));

    const tmp = document.createElement("canvas");
    tmp.width = 64;
    tmp.height = 64;
    const tctx = tmp.getContext("2d", { willReadFrequently: true });
    tctx.drawImage(video, sx, sy, sw, sh, 0, 0, 64, 64);
    const data = tctx.getImageData(0, 0, 64, 64).data;
    const hist = new Float32Array(32);
    for (let i = 0; i < data.length; i += 4) {
      const g = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      const bin = Math.min(31, (g / 256) * 32 | 0);
      hist[bin] += 1;
    }
    let sum = 0;
    for (let i = 0; i < hist.length; i++) sum += hist[i];
    for (let i = 0; i < hist.length; i++) hist[i] /= sum || 1;
    return hist;
  }

  function signatureDistance(a, b) {
    let d = 0;
    for (let i = 0; i < a.length; i++) {
      const diff = a[i] - b[i];
      d += diff * diff;
    }
    return Math.sqrt(d);
  }

  function updateGateStatus() {
    if (!state.closedSample || !state.gateBox) return;
    const now = sampleGateSignature();
    if (!now) return;
    const dist = signatureDistance(state.closedSample, now);
    // Empirically: closed ~0.02-0.08, open often >0.12. Threshold mid.
    const open = dist > 0.11;
    if (state.gateOpen !== open) {
      state.gateOpen = open;
      state.openSince = open ? Date.now() : null;
      const el = $("gateStatus");
      el.textContent = open ? "OPEN" : "CLOSED";
      el.className = `status ${open ? "status-open" : "status-closed"}`;
      logEvent(open ? "Gate looks OPEN" : "Gate looks CLOSED");
      if (!open) clearAlert();
    }
    maybeAlert();
  }

  function clearAlert() {
    state.alertActive = false;
    alertBanner.hidden = true;
  }

  function maybeAlert() {
    if (!state.gateOpen || !state.openSince || state.paused) return;
    const limit = Number($("openLimit").value) || 30;
    const openFor = (Date.now() - state.openSince) / 1000;
    if (openFor >= limit && !state.alertActive) {
      state.alertActive = true;
      alertText.textContent = `Gate has been open for about ${Math.round(openFor)} seconds`;
      alertBanner.hidden = false;
      logEvent("ALERT — gate open too long");
      if ($("soundAlert").checked) beep();
      if (Notification.permission === "granted") {
        new Notification("Gate Watch", { body: alertText.textContent });
      }
    }
  }

  function beep() {
    try {
      const ac = new (window.AudioContext || window.webkitAudioContext)();
      const o = ac.createOscillator();
      const g = ac.createGain();
      o.type = "square";
      o.frequency.value = 880;
      g.gain.value = 0.04;
      o.connect(g);
      g.connect(ac.destination);
      o.start();
      setTimeout(() => {
        o.stop();
        ac.close();
      }, 350);
    } catch (_) {
      /* ignore */
    }
  }

  function classifyPerson(bbox, videoHeight, faceHint) {
    if (faceHint) {
      if (faceHint.age != null && faceHint.age < 14) return "K";
      if (faceHint.gender === "male") return "M";
      if (faceHint.gender === "female") return "F";
    }
    // Fallback if no clear face: height in frame (kids often shorter in the picture)
    const heightRatio = bbox[3] / videoHeight;
    if (heightRatio < 0.38) return "K";
    // Weak body-shape fallback — still a guess
    const aspect = bbox[2] / Math.max(1, bbox[3]);
    return aspect > 0.48 ? "M" : "F";
  }

  async function faceHintForPerson(bbox) {
    if (!state.faceReady || typeof faceapi === "undefined") return null;
    try {
      const [x, y, w, h] = bbox;
      // Map overlay box back to video pixels
      const scaleX = video.videoWidth / overlay.width;
      const scaleY = video.videoHeight / overlay.height;
      const tmp = document.createElement("canvas");
      tmp.width = Math.max(32, Math.floor(w * scaleX));
      tmp.height = Math.max(32, Math.floor(h * scaleY));
      const tctx = tmp.getContext("2d");
      tctx.drawImage(
        video,
        Math.max(0, x * scaleX),
        Math.max(0, y * scaleY),
        Math.min(video.videoWidth, w * scaleX),
        Math.min(video.videoHeight, h * scaleY),
        0,
        0,
        tmp.width,
        tmp.height
      );
      const det = await faceapi
        .detectSingleFace(tmp, new faceapi.TinyFaceDetectorOptions({ scoreThreshold: 0.4 }))
        .withAgeAndGender();
      if (!det) return null;
      return { age: det.age, gender: det.gender, genderProb: det.genderProbability };
    } catch (_) {
      return null;
    }
  }

  function iou(a, b) {
    const ax2 = a[0] + a[2];
    const ay2 = a[1] + a[3];
    const bx2 = b[0] + b[2];
    const by2 = b[1] + b[3];
    const ix1 = Math.max(a[0], b[0]);
    const iy1 = Math.max(a[1], b[1]);
    const ix2 = Math.min(ax2, bx2);
    const iy2 = Math.min(ay2, by2);
    const iw = Math.max(0, ix2 - ix1);
    const ih = Math.max(0, iy2 - iy1);
    const inter = iw * ih;
    const uni = a[2] * a[3] + b[2] * b[3] - inter;
    return uni > 0 ? inter / uni : 0;
  }

  function matchTracks(detections) {
    const used = new Set();
    const assignments = [];
    const trackList = [...state.tracks.values()];

    for (const det of detections) {
      let best = null;
      let bestScore = 0.15;
      for (const tr of trackList) {
        if (used.has(tr.id)) continue;
        const score = iou(tr.bbox, det.bbox);
        if (score > bestScore) {
          bestScore = score;
          best = tr;
        }
      }
      if (best) {
        used.add(best.id);
        assignments.push({ track: best, det });
      } else {
        const id = state.nextId++;
        const tr = {
          id,
          bbox: det.bbox,
          cx: det.bbox[0] + det.bbox[2] / 2,
          cy: det.bbox[1] + det.bbox[3] / 2,
          kind: classifyPerson(det.bbox, overlay.height, null),
          lastSide: null,
          counted: false,
          missed: 0,
          faceCheckedAt: 0,
        };
        state.tracks.set(id, tr);
        assignments.push({ track: tr, det });
      }
    }

    for (const tr of trackList) {
      if (![...assignments].some((a) => a.track.id === tr.id)) {
        tr.missed += 1;
        if (tr.missed > 12) state.tracks.delete(tr.id);
      }
    }

    return assignments;
  }

  function handleCrossing(track, prevCx, nextCx) {
    if (state.lineX == null || state.paused) return;
    const line = state.lineX * overlay.width;
    const crossed = (prevCx - line) * (nextCx - line) < 0;
    if (!crossed) return;

    const goingRight = nextCx > prevCx;
    let dir;
    if (state.leftMeans === "in") {
      dir = goingRight ? "out" : "in";
    } else {
      dir = goingRight ? "in" : "out";
    }

    // Debounce: same track only once per 2s
    const now = Date.now();
    if (track.lastCountAt && now - track.lastCountAt < 2000) return;
    track.lastCountAt = now;

    const kind = track.kind || "M";
    state.counts[dir].total += 1;
    state.counts[dir][kind] += 1;
    refreshCounts();
    logEvent(`Person ${kind} went ${dir.toUpperCase()}`);
  }

  function refreshCounts() {
    $("inTotal").textContent = state.counts.in.total;
    $("outTotal").textContent = state.counts.out.total;
    $("inM").textContent = state.counts.in.M;
    $("inF").textContent = state.counts.in.F;
    $("inK").textContent = state.counts.in.K;
    $("outM").textContent = state.counts.out.M;
    $("outF").textContent = state.counts.out.F;
    $("outK").textContent = state.counts.out.K;
  }

  async function detectFrame() {
    if (!state.model || video.readyState < 2 || state.paused) {
      drawHud();
      return;
    }
    const now = performance.now();
    if (now - state.lastDetectAt < 180) {
      drawHud([...state.tracks.values()].map((t) => ({ id: t.id, bbox: t.bbox, kind: t.kind })));
      return;
    }
    state.lastDetectAt = now;

    const preds = await state.model.detect(video, 12, 0.45);
    const people = preds
      .filter((p) => p.class === "person")
      .map((p) => {
        // Map from video intrinsic size to overlay canvas size
        const scaleX = overlay.width / video.videoWidth;
        const scaleY = overlay.height / video.videoHeight;
        const [x, y, w, h] = p.bbox;
        return { bbox: [x * scaleX, y * scaleY, w * scaleX, h * scaleY], score: p.score };
      });

    const assignments = matchTracks(people);
    const drawn = [];
    for (const { track, det } of assignments) {
      const prevCx = track.cx;
      track.bbox = det.bbox;
      track.cx = det.bbox[0] + det.bbox[2] / 2;
      track.cy = det.bbox[1] + det.bbox[3] / 2;
      track.missed = 0;
      // Refresh face guess every few frames per track (keeps it light)
      if (!track.faceCheckedAt || now - track.faceCheckedAt > 900) {
        track.faceCheckedAt = now;
        // fire-and-forget; kind updates when ready
        faceHintForPerson(det.bbox).then((hint) => {
          if (hint) track.kind = classifyPerson(det.bbox, overlay.height, hint);
        });
      }
      if (!track.kind) track.kind = classifyPerson(det.bbox, overlay.height, null);
      if (state.running) handleCrossing(track, prevCx, track.cx);
      drawn.push({ id: track.id, bbox: track.bbox, kind: track.kind });
    }

    if (state.running) updateGateStatus();
    drawHud(drawn);
  }

  function loop() {
    detectFrame().catch((e) => console.warn(e));
    requestAnimationFrame(loop);
  }

  // Clicks on overlay for setup
  overlay.addEventListener("click", (evt) => {
    const pt = toCanvasXY(evt);
    if (state.clickMode === "gate1") {
      state.gateClick = pt;
      state.clickMode = "gate2";
      logEvent("First gate corner set — click opposite corner");
      drawHud();
      return;
    }
    if (state.clickMode === "gate2" && state.gateClick) {
      const x1 = Math.min(state.gateClick.x, pt.x);
      const y1 = Math.min(state.gateClick.y, pt.y);
      const x2 = Math.max(state.gateClick.x, pt.x);
      const y2 = Math.max(state.gateClick.y, pt.y);
      state.gateBox = { x1, y1, x2, y2 };
      state.gateClick = null;
      state.clickMode = null;
      $("btnGateNext").disabled = false;
      logEvent("Gate box saved");
      drawHud();
      return;
    }
    if (state.clickMode === "line") {
      state.lineX = pt.x;
      $("btnLineNext").disabled = false;
      logEvent("Walk line placed");
      drawHud();
    }
  });

  $("btnStartCam").addEventListener("click", () => {
    if (Notification.permission === "default") Notification.requestPermission();
    startCamera();
  });

  $("btnClearGate").addEventListener("click", () => {
    state.gateBox = null;
    state.gateClick = null;
    state.clickMode = "gate1";
    $("btnGateNext").disabled = true;
    drawHud();
  });

  $("btnGateNext").addEventListener("click", () => setStep(3));

  $("btnSaveClosed").addEventListener("click", () => {
    const sig = sampleGateSignature();
    if (!sig) {
      alert("Could not sample the gate. Make sure the camera is on and the gate box is set.");
      return;
    }
    state.closedSample = sig;
    state.gateOpen = false;
    logEvent("Closed-gate picture saved");
    setStep(4);
  });

  $("leftMeans").addEventListener("change", (e) => {
    state.leftMeans = e.target.value;
    drawHud();
  });

  $("btnLineNext").addEventListener("click", () => {
    state.leftMeans = $("leftMeans").value;
    state.running = true;
    state.clickMode = null;
    $("wizard").hidden = true;
    $("dashboard").hidden = false;
    stageHint.textContent = "Live watching — walk across the line to test counts";
    $("gateStatus").textContent = "CLOSED";
    $("gateStatus").className = "status status-closed";
    logEvent("Live watching started");
  });

  $("btnPause").addEventListener("click", () => {
    state.paused = !state.paused;
    $("btnPause").textContent = state.paused ? "Resume" : "Pause";
    $("watchStatus").textContent = state.paused ? "PAUSED" : "ON";
    logEvent(state.paused ? "Paused" : "Resumed");
  });

  $("btnZero").addEventListener("click", () => {
    state.counts = {
      in: { total: 0, M: 0, F: 0, K: 0 },
      out: { total: 0, M: 0, F: 0, K: 0 },
    };
    refreshCounts();
    logEvent("Counts reset");
  });

  $("dismissAlert").addEventListener("click", clearAlert);

  $("btnHelp").addEventListener("click", () => $("helpDialog").showModal());
  $("closeHelp").addEventListener("click", () => $("helpDialog").close());

  $("btnReset").addEventListener("click", () => {
    if (!confirm("Start setup over? Counts will reset.")) return;
    location.reload();
  });

  window.addEventListener("resize", () => {
    resizeOverlay();
    drawHud([...state.tracks.values()].map((t) => ({ id: t.id, bbox: t.bbox, kind: t.kind })));
  });

  // Friendly first-run copy for question about building cameras
  logEvent("Ready — press Start camera");
})();
