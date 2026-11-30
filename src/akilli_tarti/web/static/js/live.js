import {
  $,
  fmtDateTime,
  fmtNumber,
  fmtWeight,
  h,
  initShell,
  moveMeasurement,
  onLive,
  onLiveConnectionChange,
  profileLabel,
  SCAN_STATE_LABELS,
  showError,
  startScan,
  stopScan,
} from "./common.js";

const WAITING_AFTER_MS = 5000;
const STATES = {
  waiting: { label: "Bekleniyor", className: "state-waiting" },
  measuring: { label: "Ölçülüyor…", className: "state-measuring" },
  locked: { label: "Kesinleşti", className: "state-locked" },
};
const SOURCE_NAMES = { fake: "Simülasyon (fake)", ble: "Bluetooth (BLE)" };

let lastReadingAt = 0;
let isScanning = false;

await initShell();
$("#scan-toggle").addEventListener("click", () => (isScanning ? stopScan() : startScan()).catch(showError));
onLive("reading", renderReading);
onLive("scan_status", renderScanStatus);
onLive("measurement_saved", renderLastSaved);
onLiveConnectionChange((connected) => {
  if (!connected) setSourcePill("Sunucu bağlantısı yok, yeniden deneniyor…", "error");
});
setInterval(markStaleReading, 1000);

function renderReading(reading) {
  lastReadingAt = new Date(reading.received_at).getTime();
  const isStLb = reading.unit === "st:lb";
  const digits = Number.isInteger(Math.round(reading.value * 100) / 10) ? 1 : 2;
  $("#live-weight").textContent = isStLb ? reading.display : fmtNumber(reading.value, digits);
  $("#live-unit").textContent = isStLb ? "" : reading.unit;
  $("#live-resistance").textContent = reading.resistance_ohm ? `${reading.resistance_ohm} Ω` : "—";
  $("#live-mac").textContent = reading.mac;
  $("#live-rssi").textContent = reading.rssi != null ? `${reading.rssi} dBm` : "—";
  $("#live-seq").textContent = reading.sequence_no;
  $("#live-type").textContent = reading.is_fat_scale ? "Yağ ölçer tartı" : "Tartı";
  setState(reading.is_locked ? "locked" : "measuring");
  markStaleReading();
}

function setState(name) {
  const pill = $("#live-state");
  pill.textContent = STATES[name].label;
  pill.className = `state-pill ${STATES[name].className}`;
  const box = $("#live-weight-box");
  box.classList.toggle("measuring", name === "measuring");
  $("#live-hint").textContent =
    name === "locked"
      ? "Ölçüm kesinleşti ve kaydedildi."
      : name === "measuring"
        ? "Ölçüm sürüyor, lütfen kıpırdamayın…"
        : "Tartıya çıkın; ölçüm kesinleşince otomatik kaydedilir.";
}

function markStaleReading() {
  const isStale = Date.now() - lastReadingAt > WAITING_AFTER_MS;
  $("#live-weight-box").classList.toggle("stale", isStale && lastReadingAt > 0);
  if (isStale) setState("waiting");
}

function renderScanStatus(status) {
  isScanning = status.state === "scanning";
  $("#scan-toggle").textContent = isScanning ? "Durdur" : "Tartıyı başlat";
  const source = SOURCE_NAMES[status.source] ?? status.source;
  const detail = status.message ? `: ${status.message}` : "";
  const kind = status.state === "error" || status.state === "timeout" ? "error" : isScanning ? "ok" : "";
  setSourcePill(`${source} · ${SCAN_STATE_LABELS[status.state]}${detail}`, kind);
}

function setSourcePill(text, kind) {
  const pill = $("#source-status");
  pill.textContent = text;
  pill.className = `pill ${kind}`;
}

function renderLastSaved(data) {
  const suggestion = data.suggested_profile;
  $("#last-saved").hidden = false;
  const summary = h(
    "p",
    {},
    h("strong", {}, fmtWeight(data.weight_kg, 2)),
    ` · ${fmtDateTime(data.measured_at)} · `,
    data.assigned_profile ? profileLabel(data.assigned_profile) : "Atanmamış (aktif profil seçili değil)",
  );
  const suggestionLine = suggestion
    ? h(
        "p",
        {},
        `Bu ölçüm ${profileLabel(suggestion)} profiline ait olabilir. `,
        h(
          "button",
          { type: "button", class: "button small", onclick: () => moveMeasurement(data.measurement_id, suggestion) },
          "Değiştir",
        ),
      )
    : null;
  const historyLink = h("a", { href: "/panel/history" }, "Geçmişte görüntüle →");
  $("#last-saved-body").replaceChildren(...[summary, suggestionLine, historyLink].filter(Boolean));
}
