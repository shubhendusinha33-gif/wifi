async function refresh() {
  const res = await fetch("/api/status");
  if (res.status === 401) {
    location.href = "/login";
    return;
  }
  const data = await res.json();
  const gate = document.getElementById("gate");
  if (data.gate_open === true) {
    gate.textContent = "OPEN";
    gate.className = "status open";
  } else if (data.gate_open === false) {
    gate.textContent = "CLOSED";
    gate.className = "status closed";
  } else {
    gate.textContent = "…";
    gate.className = "status";
  }

  document.getElementById("openFor").textContent =
    data.opened_for_seconds != null ? `${data.opened_for_seconds}s` : "—";

  document.getElementById("inTotal").textContent = data.counts.in.total;
  document.getElementById("outTotal").textContent = data.counts.out.total;
  document.getElementById("inM").textContent = data.counts.in.M;
  document.getElementById("inF").textContent = data.counts.in.F;
  document.getElementById("inK").textContent = data.counts.in.K;
  document.getElementById("outM").textContent = data.counts.out.M;
  document.getElementById("outF").textContent = data.counts.out.F;
  document.getElementById("outK").textContent = data.counts.out.K;

  const mode = data.mode === "demo" ? "Demo mode (no camera yet)" : data.camera_ok ? "Live CP Plus camera" : "Camera not connected";
  document.getElementById("modeLine").textContent = mode;

  const log = document.getElementById("log");
  log.innerHTML = "";
  for (const ev of data.events || []) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="t">${ev.t}</span>${ev.msg}`;
    log.appendChild(li);
  }

  const banner = document.getElementById("alertBanner");
  const limit = data.open_alert_seconds || 30;
  if (data.gate_open && data.opened_for_seconds != null && data.opened_for_seconds >= limit) {
    banner.hidden = false;
    document.getElementById("alertText").textContent =
      `Gate has been open about ${data.opened_for_seconds} seconds`;
  } else {
    banner.hidden = true;
  }
}

document.getElementById("reset").addEventListener("click", async () => {
  await fetch("/api/reset-counts", { method: "POST" });
  refresh();
});

document.getElementById("setClosed").addEventListener("click", async () => {
  await fetch("/api/set-closed", { method: "POST" });
  refresh();
});

document.getElementById("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  location.href = "/login";
});

refresh();
setInterval(refresh, 1500);
