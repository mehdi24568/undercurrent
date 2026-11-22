"use strict";
const wrap = document.getElementById("wrap");
const status = document.getElementById("status");
window.splash.onStatus((s) => {
  status.textContent = s.text + (s.secs && !s.error ? ` (${s.secs}s)` : "");
  wrap.classList.toggle("err", !!s.error);
});
document.getElementById("retry").addEventListener("click", () => { wrap.classList.remove("err"); status.textContent = "Starting the local service…"; window.splash.retry(); });
document.getElementById("logs").addEventListener("click", () => window.splash.openLogs());
