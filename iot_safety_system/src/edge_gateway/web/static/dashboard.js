/**
 * dashboard.js — Xử lý toàn bộ logic giao diện Dashboard.
 *
 * Kiến trúc:
 * - Polling /api/data   mỗi 2s  → cập nhật sensor cards
 * - Polling /api/status mỗi 5s  → cập nhật status bar
 * - Polling /api/history mỗi 30s → vẽ lại chart
 * - Mọi lời gọi fetch đều non-blocking (async/await)
 */

"use strict";

// ===== Chart instances (giữ để update thay vì destroy/recreate) =====
let chartTemp = null;
let chartCo2  = null;

// ===== Chart.js defaults — IoT neon dark theme =====
Chart.defaults.color          = "#8B90A8";
Chart.defaults.borderColor    = "#252836";
Chart.defaults.backgroundColor = "transparent";

const CHART_OPTIONS = {
  responsive: true,
  maintainAspectRatio: false,
  animation: { duration: 300 },
  interaction: { mode: "index", intersect: false },
  plugins: {
    legend: {
      labels: {
        boxWidth: 10,
        font: { size: 11 },
        color: "#C9CCD8",
        padding: 16,
      },
    },
    tooltip: {
      backgroundColor: "#1C1F2E",
      borderColor: "#252836",
      borderWidth: 1,
      titleColor: "#F3F4F6",
      bodyColor: "#C9CCD8",
      bodyFont: { size: 11 },
    },
  },
  scales: {
    x: {
      ticks: { maxTicksLimit: 8, font: { size: 10 }, color: "#8B90A8" },
      grid:  { color: "#1C1F2E" },
      border: { color: "#252836" },
    },
    y: {
      grid:  { color: "#1C1F2E" },
      ticks: { font: { size: 11 }, color: "#8B90A8" },
      border: { color: "#252836" },
    },
  },
};

// ===== Utility =====

function showToast(message, type = "success") {
  const toastEl = document.getElementById("toast-msg");
  const bodyEl  = document.getElementById("toast-body");
  toastEl.className = `toast align-items-center text-white border-0 bg-${type}`;
  bodyEl.textContent = message;
  bootstrap.Toast.getOrCreateInstance(toastEl, { delay: 3000 }).show();
}

function setText(id, value) {
  const el = document.getElementById(id);
  if (el) el.textContent = value;
}

function fmtTS(ts) {
  if (!ts) return "--";
  // ts: "2026-03-25T10:00:00" → "10:00:00"
  const parts = ts.split("T");
  return parts.length > 1 ? parts[1].slice(0, 8) : ts;
}

function fmtUptime(seconds) {
  if (seconds == null) return "--";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return `${String(h).padStart(2,"0")}:${String(m).padStart(2,"0")}:${String(s).padStart(2,"0")}`;
}

// ===== Fetch /api/data =====

async function refreshData() {
  try {
    const res  = await fetch("/api/data");
    const json = await res.json();

    if (!res.ok) {
      // 503 — sensor not ready
      setText("val-temp",  "--");
      setText("val-hum",   "--");
      setText("val-co2",   "--");
      setText("val-light", "--");
      return;
    }

    const sd = json.sensor_data        || {};
    const ac = json.current_actuators  || {};
    const ai = json.ai_prediction;

    // Sensor values
    setText("val-temp",  sd.temperature != null ? sd.temperature.toFixed(1) : "--");
    setText("val-hum",   sd.humidity    != null ? sd.humidity.toFixed(1)    : "--");
    setText("val-co2",   sd.co2_ppm     != null ? sd.co2_ppm                : "--");
    setText("val-light", sd.light_raw   != null ? sd.light_raw              : "--");
    setText("sys-ts",    fmtTS(json.timestamp));

    // Auto-status panel sync
    setText("auto-temp", sd.temperature != null ? sd.temperature.toFixed(1) + " °C" : "--");
    setText("auto-co2",  sd.co2_ppm     != null ? sd.co2_ppm + " ppm"               : "--");

    // CO2 color adaptive
    const co2El = document.getElementById("val-co2");
    if (co2El && sd.co2_ppm != null) {
      co2El.className = sd.co2_ppm > 1000 ? "sensor-value sv-co2" :
                        sd.co2_ppm > 700  ? "sensor-value sv-co2-warn" :
                                            "sensor-value sv-co2-ok";
    }

    // Actuators
    const fan = ac.fan_duty != null ? ac.fan_duty : 0;
    setText("act-fan",  fan + " %");
    setText("auto-fan", fan + " %");
    document.getElementById("fan-bar").style.width = fan + "%";

    const ledBadge = document.getElementById("act-led");
    if (ledBadge) {
      const isOn = ac.light_status === "ON" || ac.light_status === 1;
      ledBadge.textContent = isOn ? "ON" : "OFF";
      ledBadge.className   = "badge fs-6 px-3 " + (isOn ? "bg-warning text-dark" : "bg-secondary");
    }

    const buzzerBadge = document.getElementById("act-buzzer");
    const autoBuzzer = document.getElementById("auto-buzzer");
    if (buzzerBadge && autoBuzzer) {
      const isOn = ac.buzzer_status === "ON" || ac.buzzer_status === 1;
      const text = isOn ? "ON" : "OFF";
      buzzerBadge.textContent = text;
      autoBuzzer.textContent = text;
      buzzerBadge.className = "badge fs-6 px-3 " + (isOn ? "bg-danger" : "bg-secondary");
      autoBuzzer.style.color = isOn ? "var(--color-danger)" : "var(--text-tertiary)";
    }

    const mistBadge = document.getElementById("act-mist");
    const autoMist = document.getElementById("auto-mist");
    if (mistBadge && autoMist) {
      const isOn = ac.mist_status === "ON" || ac.mist_status === 1;
      const text = isOn ? "ON" : "OFF";
      mistBadge.textContent = text;
      autoMist.textContent = text;
      mistBadge.className = "badge fs-6 px-3 " + (isOn ? "bg-info" : "bg-secondary");
      autoMist.style.color = isOn ? "var(--neon-cyan)" : "var(--text-tertiary)";
    }

    // AI Prediction
    if (ai) {
      setText("pred-temp",   ai.predicted_temp_10m != null ? ai.predicted_temp_10m.toFixed(1) + " °C" : "--");
      setText("pred-co2",    ai.predicted_co2_10m  != null ? ai.predicted_co2_10m + " ppm"            : "--");
      setText("pred-action", ai.suggested_action   || "NONE");
      document.getElementById("dot-ai").className    = "status-dot dot-green me-1";
      setText("ai-status-txt", "AI đang hoạt động");
    } else {
      document.getElementById("dot-ai").className = "status-dot dot-gray me-1";
      setText("ai-status-txt", "Window chưa đủ mẫu");
    }

    // Mode UI
    updateModeUI(json.system_mode);

  } catch (err) {
    // Network error — không cần alert, chờ lần sau
    console.warn("refreshData error:", err.message);
  }
}

// ===== Fetch /api/status =====

async function refreshStatus() {
  try {
    const res  = await fetch("/api/status");
    if (!res.ok) return;
    const json = await res.json();

    // UART dot
    const dotUart = document.getElementById("dot-uart");
    const txtUart = document.getElementById("txt-uart");
    if (json.uart_connected) {
      dotUart.className = "status-dot dot-green";
      txtUart.textContent = `UART OK (~${json.last_uart_rx_seconds_ago}s)`;
    } else {
      dotUart.className = "status-dot dot-red";
      txtUart.textContent = "UART mất kết nối";
    }

    setText("sys-window", `${json.ai_sliding_window_size}/10`);
    setText("sys-db",     `${json.db_size_mb} MB`);
    setText("sys-uptime", fmtUptime(json.uptime_seconds));
    setText("uptime-txt", fmtUptime(json.uptime_seconds));

  } catch (err) {
    console.warn("refreshStatus error:", err.message);
  }
}

// ===== Fetch /api/history + Vẽ chart =====

async function refreshCharts() {
  try {
    const res  = await fetch("/api/history?minutes=60&limit=600");
    if (!res.ok) return;
    const json = await res.json();
    const data = json.data || [];

    if (data.length === 0) return;

    // Lấy tối đa 120 điểm để chart không bị quá dày
    const step   = Math.max(1, Math.floor(data.length / 120));
    const sample = data.filter((_, i) => i % step === 0);

    const labels   = sample.map(r => fmtTS(r.ts));
    const temps    = sample.map(r => r.temperature);
    const hums     = sample.map(r => r.humidity);
    const co2s     = sample.map(r => r.co2_ppm);
    const fans     = sample.map(r => r.fan_duty);

    // ----- Chart Temperature -----
    if (!chartTemp) {
      chartTemp = new Chart(document.getElementById("chart-temp"), {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "Nhiệt độ (°C)",
              data: temps,
              borderColor: "#FFD60A",
              backgroundColor: "rgba(255,214,10,0.06)",
              borderWidth: 2.5,
              pointRadius: 0,
              tension: 0.4,
              yAxisID: "y",
            },
            {
              label: "Độ ẩm (%RH)",
              data: hums,
              borderColor: "#00E5FF",
              backgroundColor: "rgba(0,229,255,0.06)",
              borderWidth: 2.5,
              pointRadius: 0,
              tension: 0.4,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          ...CHART_OPTIONS,
          scales: {
            ...CHART_OPTIONS.scales,
            y:  { ...CHART_OPTIONS.scales.y, position: "left" },
            y1: { ...CHART_OPTIONS.scales.y, position: "right", grid: { drawOnChartArea: false } },
          },
        },
      });
    } else {
      chartTemp.data.labels           = labels;
      chartTemp.data.datasets[0].data = temps;
      chartTemp.data.datasets[1].data = hums;
      chartTemp.update("none");
    }

    // ----- Chart CO2 + Fan -----
    if (!chartCo2) {
      chartCo2 = new Chart(document.getElementById("chart-co2"), {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "CO₂ (ppm)",
              data: co2s,
              borderColor: "#FF4757",
              backgroundColor: "rgba(255,71,87,0.06)",
              borderWidth: 2.5,
              pointRadius: 0,
              tension: 0.4,
              yAxisID: "y",
            },
            {
              label: "Quạt (%)",
              data: fans,
              borderColor: "#2979FF",
              backgroundColor: "rgba(41,121,255,0.06)",
              borderWidth: 2,
              pointRadius: 0,
              tension: 0.4,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          ...CHART_OPTIONS,
          scales: {
            ...CHART_OPTIONS.scales,
            y:  { ...CHART_OPTIONS.scales.y, position: "left" },
            y1: { ...CHART_OPTIONS.scales.y, position: "right", min: 0, max: 100, grid: { drawOnChartArea: false } },
          },
        },
      });
    } else {
      chartCo2.data.labels           = labels;
      chartCo2.data.datasets[0].data = co2s;
      chartCo2.data.datasets[1].data = fans;
      chartCo2.update("none");
    }

  } catch (err) {
    console.warn("refreshCharts error:", err.message);
  }
}

// ===== Mode Control =====

function updateModeUI(mode) {
  const badgeEl    = document.getElementById("mode-badge");
  const descEl     = document.getElementById("mode-desc");
  const btnAuto    = document.getElementById("btn-auto");
  const btnManual  = document.getElementById("btn-manual");
  const manualCtrl = document.getElementById("manual-controls");
  const autoHold   = document.getElementById("auto-placeholder");

  if (mode === "MANUAL") {
    badgeEl.className   = "badge rounded-pill px-3 py-1 badge-manual";
    badgeEl.textContent = "MANUAL";
    descEl.textContent  = "Chế độ thủ công — AI bị tắt";
    btnAuto.className   = "btn btn-outline-success flex-fill";
    btnManual.className = "btn btn-danger flex-fill";
    manualCtrl.style.display = "";
    autoHold.style.display   = "none";
  } else {
    badgeEl.className   = "badge rounded-pill px-3 py-1 badge-auto";
    badgeEl.textContent = "AUTO";
    descEl.textContent  = "AI đang nắm quyền điều khiển";
    btnAuto.className   = "btn btn-success flex-fill";
    btnManual.className = "btn btn-outline-danger flex-fill";
    manualCtrl.style.display = "none";
    autoHold.style.display   = "";
  }
}

async function setMode(mode) {
  try {
    const res = await fetch("/api/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    });
    const json = await res.json();
    if (res.ok) {
      updateModeUI(mode);
      showToast(json.message || `Chuyển sang ${mode}`, "success");
    } else {
      showToast(json.message || "Lỗi chuyển mode", "danger");
    }
  } catch (err) {
    showToast("Không kết nối được server", "danger");
  }
}

// ===== Send Command =====

async function sendCmd(action, value) {
  const feedbackEl = document.getElementById("cmd-feedback");
  try {
    const res  = await fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, value }),
    });
    const json = await res.json();
    if (res.ok) {
      if (feedbackEl) {
        feedbackEl.innerHTML = `<span class="text-success">✓ Đã gửi: ${action}=${value}</span>`;
      }
      showToast(`${action} = ${value} → ESP32`, "success");
    } else {
      const msg = json.message || "Lỗi";
      if (feedbackEl) {
        feedbackEl.innerHTML = `<span class="text-danger">✗ ${msg}</span>`;
      }
      showToast(msg, "danger");
    }
  } catch (err) {
    showToast("Không kết nối được server", "danger");
  }
}

// ===== Boot =====

(function init() {
  // Lần đầu load
  refreshData();
  refreshStatus();
  refreshCharts();

  // Polling intervals
  setInterval(refreshData,   2000);
  setInterval(refreshStatus, 5000);
  setInterval(refreshCharts, 30000);
})();
