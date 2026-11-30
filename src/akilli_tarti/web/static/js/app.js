import {
  $,
  api,
  confirmDialog,
  daysAgo,
  displayUnit,
  fmtDate,
  fmtDateTime,
  fmtDelta,
  fmtNumber,
  fmtWeight,
  h,
  isoDate,
  loadSettings,
  onLive,
  profileById,
  reloadProfiles,
  setActiveProfile,
  showError,
  startScan,
  state,
  stopScan,
  toDisplay,
  toKg,
  toast,
} from "./common.js";
import { renderChart } from "./charts.js";
import { GOAL_DIRECTION_LABELS, GOAL_STATUS_LABELS } from "./widgets.js";

const SUMMARY_RANGE_DAYS = 63;
const STALE_READING_MS = 10_000;
const SCAN_START_TIMEOUT_MS = 15_000;
const PERIODS_PREVIEW = 3;
const RECENT_PREVIEW = 5;
const SHOW_MORE_STEP = 10;
const RING_CIRCUMFERENCE = 2 * Math.PI * 86;
const PROFILE_COLORS = ["#127a66", "#c2410c", "#2563eb", "#9333ea", "#be185d", "#0e7490"];
const BMI_SCALE = { min: 15, max: 40 };
const SCAN_STAGES = [
  { label: "Bağlanıyor…", hint: "Tartı dinlenmeye başlanıyor.", ring: 0.08 },
  { label: "Tartıya çıkın", hint: "Çıplak ayakla, iki ayağınız da metal yüzeylere değecek şekilde çıkın.", ring: 0.25 },
  { label: "Sabit durun", hint: "Kilonuz okunuyor. Sayı sabitlenene kadar kıpırdamayın.", ring: 0.5 },
  { label: "Analiz ediliyor", hint: "Ölçüm kesinleşti, kaydediliyor.", ring: 0.92 },
];
const SCAN_FAILURES = {
  timeout: "Süre içinde kesin ölçüm alınamadı. Tartının yakınında olduğunuzdan emin olup tekrar deneyin.",
  error: "Tartı dinlenirken bir sorun oluştu.",
};
const PERIOD_MODES = {
  week: {
    label: "Haftalık",
    title: "Haftalar",
    chartTitle: "Haftalık ortalama",
    field: "weekly_averages",
    barLabel: (date) => dayMonth(date),
    rowLabel: (date) => weekRangeLabel(date),
    spanLabel: (count) => `${count} haftada`,
  },
  month: {
    label: "Aylık",
    title: "Aylar",
    chartTitle: "Aylık ortalama",
    field: "monthly_averages",
    barLabel: (date) => date.toLocaleDateString("tr-TR", { month: "short" }),
    rowLabel: (date) => date.toLocaleDateString("tr-TR", { month: "long", year: "numeric" }),
    spanLabel: (count) => `${count} ayda`,
  },
};

let scaleView = "idle";
let scanStage = 0;
let readingCount = 0;
let scanStartTimer = null;
let currentTab = "scale";
let historyPeriod = "week";
let editingProfile = null;
let selectedColor = PROFILE_COLORS[0];
let appStarted = false;

/* ---------- Yardımcılar ---------- */

const activeProfile = () => profileById(state.settings.active_profile_id);
const weightNumber = (kg) => fmtNumber(toDisplay(kg));
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const periodDate = (period) => new Date(`${period.period_start}T00:00:00`);
const dayMonth = (date) => date.toLocaleDateString("tr-TR", { day: "numeric", month: "short" });
const initial = (name) => (name ?? "?").trim().charAt(0).toLocaleUpperCase("tr-TR") || "?";

function weekRangeLabel(start) {
  const end = new Date(start);
  end.setDate(end.getDate() + 6);
  return `${dayMonth(start)} – ${dayMonth(end)}`;
}

function fmtRelative(value) {
  const date = new Date(value);
  const time = date.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
  if (isoDate(date) === isoDate(new Date())) return `Bugün ${time}`;
  if (isoDate(date) === isoDate(daysAgo(1))) return `Dün ${time}`;
  return fmtDateTime(date);
}

function arrow(kg) {
  if (kg == null || Math.abs(kg) < 0.05) return "→";
  return kg < 0 ? "↓" : "↑";
}

function avatar(profile) {
  return h("span", { class: "avatar", style: `--profile-color: ${profile?.color ?? cssVar("--primary")}` }, initial(profile?.nickname));
}

function setFormError(form, message) {
  const box = form.querySelector('[data-role="error"]');
  box.hidden = !message;
  box.textContent = message ?? "";
}

/* ---------- Giriş / kayıt ---------- */

async function boot() {
  const response = await fetch("/api/auth/me");
  if (response.ok) await startApp();
  else showAuth();
}

function showAuth() {
  $("#app-shell").hidden = true;
  $("#auth-screen").hidden = false;
  document.querySelectorAll("[data-auth]").forEach((button) =>
    button.addEventListener("click", () => {
      document.querySelectorAll("[data-auth]").forEach((b) => b.classList.toggle("active", b === button));
      $("#register-form").hidden = button.dataset.auth !== "register";
      $("#login-form").hidden = button.dataset.auth !== "login";
    }),
  );
  $("#register-form").addEventListener("submit", submitRegister);
  $("#login-form").addEventListener("submit", submitLogin);
}

async function submitRegister(event) {
  event.preventDefault();
  const form = event.currentTarget;
  setFormError(form, null);
  const body = {
    name: form.elements.name.value,
    birth_date: form.birth_date.value,
    weight_kg: Number(form.weight_kg.value),
    pin: form.pin.value,
    height_cm: form.height_cm.value ? Number(form.height_cm.value) : null,
    gender: form.gender.value || null,
  };
  try {
    await api("/api/auth/register", { method: "POST", body });
    await startApp();
  } catch (error) {
    setFormError(form, error.message);
  }
}

async function submitLogin(event) {
  event.preventDefault();
  const form = event.currentTarget;
  setFormError(form, null);
  try {
    await api("/api/auth/login", { method: "POST", body: { name: form.elements.name.value, pin: form.pin.value } });
    await startApp();
  } catch (error) {
    setFormError(form, error.message);
  }
}

async function startApp() {
  await loadSettings();
  await reloadProfiles();
  $("#auth-screen").hidden = true;
  $("#app-shell").hidden = false;
  if (!appStarted) {
    appStarted = true;
    setupTabs();
    setupScaleScreen();
    setupProfileScreens();
    onLive("scan_status", handleScanStatus);
    onLive("reading", handleReading);
    onLive("measurement_saved", (data) => handleSaved(data).catch(showError));
  }
  renderHeader();
  await renderIdle();
}

/* ---------- Sekmeler ve üst kısım ---------- */

function setupTabs() {
  document.querySelectorAll("[data-tab]").forEach((button) =>
    button.addEventListener("click", () => openTab(button.dataset.tab)),
  );
}

function openTab(name) {
  currentTab = name;
  document.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  for (const tab of ["scale", "history", "profile"]) $(`#tab-${tab}`).hidden = tab !== name;
  $(".m-main").scrollTop = 0;
  if (name === "history") renderHistory().catch(showError);
  if (name === "profile") renderProfileTab().catch(showError);
}

function renderHeader() {
  const profile = activeProfile();
  $("#chip-avatar").replaceWith(Object.assign(avatar(profile), { id: "chip-avatar" }));
  $("#chip-name").textContent = profile?.nickname ?? "Profil seç";
  const isFake = state.settingsView.scale_source === "fake";
  $("#scale-pill span").textContent = isFake ? "Simülasyon" : "Tartı hazır";
}

async function switchProfile(profileId) {
  await setActiveProfile(profileId);
  renderHeader();
  await renderIdle();
  if (currentTab === "history") await renderHistory();
  if (currentTab === "profile") await renderProfileTab();
}

/* ---------- Ana ekran ---------- */

async function renderIdle() {
  const profile = activeProfile();
  const card = $("#last-card");
  if (!profile) {
    card.replaceChildren(h("span", { class: "label" }, "Başlamak için Profil sekmesinden bir profil seçin."));
    return;
  }
  if (profile.last_weight_kg == null) {
    card.replaceChildren(h("span", { class: "label" }, `${profile.nickname} için henüz ölçüm yok. İlk ölçümü alalım!`));
    return;
  }
  const dashboard = await api(`/api/analytics/${profile.id}?start=${isoDate(daysAgo(SUMMARY_RANGE_DAYS))}`);
  const summary = dashboard.summary;
  const weeks = dashboard.weekly_averages.length;
  card.replaceChildren(
    ...[
      h("span", { class: "label" }, `Son ölçüm · ${fmtRelative(profile.last_measured_at)}`),
      h("span", { class: "value" }, weightNumber(profile.last_weight_kg), h("small", {}, displayUnit())),
      sparkline(dashboard.series.slice(-20).map((point) => point.weight_kg)),
      summary && summary.count > 1
        ? h("span", { class: "trend" }, `${arrow(summary.change_from_start_kg)} ${weeks} haftada ${fmtDelta(summary.change_from_start_kg)}`)
        : null,
    ].filter(Boolean),
  );
}

function sparkline(values) {
  const svgNs = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNs, "svg");
  svg.setAttribute("class", "sparkline");
  svg.setAttribute("viewBox", "0 0 110 40");
  if (values.length < 2) return svg;
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  const points = values.map((value, i) => [4 + (i / (values.length - 1)) * 102, 36 - ((value - min) / span) * 32]);
  const path = document.createElementNS(svgNs, "path");
  path.setAttribute("d", points.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" "));
  const dot = document.createElementNS(svgNs, "circle");
  const [lastX, lastY] = points.at(-1);
  Object.entries({ cx: lastX, cy: lastY, r: 3 }).forEach(([key, value]) => dot.setAttribute(key, value));
  svg.append(path, dot);
  return svg;
}

/* ---------- Ölçüm akışı ---------- */

function setupScaleScreen() {
  $("#start-button").addEventListener("click", beginScan);
  $("#retry-button").addEventListener("click", beginScan);
  $("#cancel-button").addEventListener("click", async () => {
    await stopScan().catch(showError);
    showView("idle");
  });
  const backHome = () => {
    renderIdle().catch(showError);
    showView("idle");
  };
  $("#done-button").addEventListener("click", backHome);
  $("#result-back").addEventListener("click", backHome);
  $("#failed-back").addEventListener("click", () => showView("idle"));
}

function showView(name) {
  scaleView = name;
  document.querySelectorAll("#tab-scale [data-view]").forEach((view) => (view.hidden = view.dataset.view !== name));
  $(".m-main").scrollTop = 0;
}

async function beginScan() {
  const profile = activeProfile();
  if (!profile) {
    toast("Önce kimin tartılacağını seçin.");
    openTab("profile");
    return;
  }
  readingCount = 0;
  $("#scan-title").textContent = `Ölçüm · ${profile.nickname}`;
  $("#scan-weight").textContent = "--,-";
  $("#scan-unit").textContent = displayUnit();
  setStage(0);
  showView("scanning");
  clearTimeout(scanStartTimer);
  scanStartTimer = setTimeout(() => {
    if (scaleView === "scanning" && scanStage === 0) {
      showFailed("error", "Sunucudan tarama durumu alınamadı");
    }
  }, SCAN_START_TIMEOUT_MS);
  try {
    await startScan();
  } catch (error) {
    showFailed("error", error.message);
  }
}

function setStage(stage, ringOverride = null) {
  scanStage = stage;
  const config = SCAN_STAGES[stage];
  $("#scan-label").textContent = config.label;
  $("#scan-hint").textContent = config.hint;
  document.querySelectorAll("#scan-steps li").forEach((li) => {
    const index = Number(li.dataset.step);
    li.classList.toggle("done", index < stage);
    li.classList.toggle("current", index === stage);
  });
  setRing(ringOverride ?? config.ring);
}

function setRing(fraction) {
  $("#ring-progress").style.strokeDashoffset = String(RING_CIRCUMFERENCE * (1 - fraction));
}

function handleScanStatus(status) {
  if (status.state === "scanning") {
    if (scaleView === "idle") showView("scanning");
    if (scaleView === "scanning" && scanStage === 0) setStage(1);
    return;
  }
  if (scaleView !== "scanning") return;
  if (status.state === "timeout" || status.state === "error") showFailed(status.state, status.message);
  if (status.state === "cancelled") showView("idle");
}

function handleReading(reading) {
  if (scaleView !== "scanning") return;
  if (Date.now() - new Date(reading.received_at).getTime() > STALE_READING_MS) return;
  readingCount += 1;
  $("#scan-weight").textContent = weightNumber(reading.weight_kg);
  if (reading.is_locked) setStage(3);
  else setStage(2, Math.min(0.5 + readingCount * 0.04, 0.85));
}

function showFailed(kind, message) {
  $("#failed-title").textContent = kind === "timeout" ? "Ölçüm alınamadı" : "Bir sorun oluştu";
  $("#failed-message").textContent = SCAN_FAILURES[kind] + (kind === "error" && message ? ` (${message})` : "");
  showView("failed");
}

async function handleSaved(data) {
  if (scaleView === "scanning") {
    setStage(3, 1);
    await new Promise((resolve) => setTimeout(resolve, 600));
  }
  await showResult(data);
}

/* ---------- Sonuç ekranı ---------- */

async function showResult(data) {
  showView("result");
  $("#result-weight").textContent = weightNumber(data.weight_kg);
  $("#result-unit").textContent = displayUnit();
  $("#result-time").textContent = new Date(data.measured_at).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
  renderSavedBanner(data);
  await reloadProfiles();
  renderHeader();
  const profile = data.assigned_profile ? profileById(data.assigned_profile.id) : null;
  if (!profile) {
    $("#result-chips").replaceChildren();
    $("#body-grid").replaceChildren();
    return;
  }
  const dashboard = await api(`/api/analytics/${profile.id}?start=${isoDate(daysAgo(SUMMARY_RANGE_DAYS))}`);
  const point = dashboard.series.find((p) => p.measurement_id === data.measurement_id) ?? dashboard.series.at(-1);
  const index = dashboard.series.indexOf(point);
  const previous = index > 0 ? dashboard.series[index - 1] : null;
  renderResultChips(point, previous, dashboard.profile);
  renderBodyGrid(point, profile);
  renderChart("result-chart", averageBarsConfig(dashboard.weekly_averages, PERIOD_MODES.week.barLabel));
  renderGoal($("#result-goal"), dashboard.profile.goal);
  $("#result-analysis").replaceChildren(...analysisItems(dashboard));
}

function renderSavedBanner(data) {
  const banner = $("#result-saved");
  const suggestion = data.suggested_profile;
  const assigned = data.assigned_profile;
  const tick = h("span", { class: "tick" });
  tick.innerHTML = '<svg><use href="#i-check"/></svg>';
  if (suggestion) {
    banner.className = "saved-banner warn";
    banner.replaceChildren(
      tick,
      h("div", {}, h("strong", {}, `${suggestion.nickname} olabilir mi?`), h("span", {}, `Kilo ${suggestion.nickname} profiline daha yakın.`)),
      h("button", { type: "button", class: "button small soft", onclick: () => reassign(data, suggestion) }, "Taşı"),
    );
    return;
  }
  banner.className = "saved-banner";
  banner.replaceChildren(
    tick,
    h(
      "div",
      {},
      h("strong", {}, assigned ? `${assigned.nickname} profiline kaydedildi` : "Profil atanmadı"),
      h("span", {}, assigned ? "Aktif profile kaydedildi. Yanlışsa değiştirin." : "Bu ölçümün kime ait olduğunu seçin."),
    ),
    h(
      "button",
      {
        type: "button",
        class: "button small soft",
        onclick: () => openPicker("Ölçüm kime ait?", (profile) => reassign(data, profile)),
      },
      assigned ? "Değiştir" : "Seç",
    ),
  );
}

async function reassign(data, profile) {
  try {
    await api(`/api/measurements/${data.measurement_id}`, { method: "PATCH", body: { profile_id: profile.id } });
    toast(`Ölçüm ${profile.nickname} profiline taşındı`);
    await showResult({ ...data, assigned_profile: profile, suggested_profile: null });
  } catch (error) {
    showError(error);
  }
}

function renderResultChips(point, previous, profileCard) {
  const chips = [];
  if (previous) {
    const change = point.weight_kg - previous.weight_kg;
    chips.push(h("span", { class: "chip good" }, `${fmtDelta(change)} son ölçüme göre`));
  }
  if (point.bmi != null) {
    const isNormal = profileCard.bmi_category === "normal";
    chips.push(h("span", { class: `chip ${isNormal ? "" : "warn"}` }, "VKİ ", h("strong", {}, fmtNumber(point.bmi)), ` ${profileCard.bmi_label ?? ""}`));
  }
  $("#result-chips").replaceChildren(...chips);
}

function metricTile(label, value, unit, caption, captionClass = "", rangePercent = null) {
  return h(
    "div",
    { class: "metric" },
    h("span", { class: "label" }, label),
    h("span", { class: "value" }, value, unit ? h("small", {}, unit) : null),
    rangePercent != null ? h("div", { class: "range" }, h("i", { style: `left: ${rangePercent}%` })) : null,
    h("span", { class: `caption ${captionClass}` }, caption),
  );
}

function renderBodyGrid(point, profile) {
  const tiles = [];
  const notes = [];
  if (point.bmi != null) {
    const percent = Math.min(Math.max((point.bmi - BMI_SCALE.min) / (BMI_SCALE.max - BMI_SCALE.min), 0), 1) * 100;
    const isNormal = point.bmi >= 18.5 && point.bmi < 25;
    tiles.push(metricTile("VKİ", fmtNumber(point.bmi), "", isNormal ? "Normal aralıkta" : profile.bmi_label ?? "", isNormal ? "good" : "warn", percent));
  }
  if (point.body_fat_percent != null) tiles.push(metricTile("Vücut yağı", fmtNumber(point.body_fat_percent), "%", "tahmini"));
  if (point.skeletal_muscle_kg != null) tiles.push(metricTile("Kas kütlesi", fmtNumber(point.skeletal_muscle_kg), "kg", "iskelet kası · tahmini"));
  if (point.body_water_percent != null) tiles.push(metricTile("Vücut suyu", fmtNumber(point.body_water_percent), "%", "tahmini"));
  if (point.bmr_kcal != null) tiles.push(metricTile("Bazal metabolizma", point.bmr_kcal.toLocaleString("tr-TR"), "kcal", "Dinlenirken günlük harcama"));
  if (profile.height_cm == null || profile.gender == null) {
    notes.push("VKİ ve vücut analizi için profilinize boy ve cinsiyet ekleyin.");
  } else if (point.body_fat_percent == null) {
    notes.push("Yağ, kas ve su değerleri için çıplak ayakla, iki ayağınız da metal yüzeylere değecek şekilde tartılın.");
  }
  if (point.body_fat_percent != null) notes.push("Yağ, kas ve su tek frekanslı BIA ile hesaplanan tahminlerdir; tıbbi tanı için kullanılmaz.");
  $("#body-grid").replaceChildren(...tiles);
  $("#body-note").textContent = notes.join(" ");
}

function averageBarsConfig(periods, labelOf) {
  const values = periods.map((period) => toDisplay(period.average_kg));
  const lastIndex = periods.length - 1;
  const primary = cssVar("--primary");
  const faint = cssVar("--primary-faint");
  return {
    type: "bar",
    data: {
      labels: periods.map((period) => labelOf(periodDate(period))),
      datasets: [
        {
          data: values,
          backgroundColor: periods.map((_, i) => (i === lastIndex ? primary : faint)),
          borderRadius: 4,
          maxBarThickness: 26,
        },
      ],
    },
    options: {
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (ctx) => `${fmtNumber(ctx.raw)} ${displayUnit()} · ${periods[ctx.dataIndex].count} ölçüm` } },
      },
      scales: {
        y: { beginAtZero: false, suggestedMin: Math.min(...values) - 1, suggestedMax: Math.max(...values) + 0.5, ticks: { maxTicksLimit: 4 }, grid: { color: cssVar("--border") } },
        x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true } },
      },
    },
  };
}

function analysisItems(dashboard) {
  const items = [];
  const trend = dashboard.profile.trend;
  if (trend) {
    const pace = trend.direction === "stable" ? "Kilon dengede" : `Haftada ortalama ${fmtDelta(trend.weekly_rate_kg)}`;
    items.push([trend.arrow, `${pace} (son 30 gün eğilimi).`]);
  }
  const month = dashboard.period_changes["30"];
  if (month != null) items.push(["📅", `Son 30 günde ${fmtDelta(month)} değişim.`]);
  const weeks = dashboard.weekly_averages;
  if (weeks.length >= 2) {
    const change = weeks.at(-1).average_kg - weeks.at(-2).average_kg;
    items.push([arrow(change), `Bu haftanın ortalaması geçen haftaya göre ${fmtDelta(change)}.`]);
  }
  for (const alert of dashboard.alerts) items.push(["⚠️", `${alert.title}: ${alert.message}`, "warning"]);
  if (!items.length) items.push(["ℹ️", "Analiz için birkaç gün daha ölçüm yapın."]);
  return items.map(([icon, text, kind]) => h("li", { class: kind ?? "" }, h("span", { class: "icon" }, icon), h("span", {}, text)));
}

function renderGoal(container, goal) {
  container.hidden = !goal;
  if (!goal) return;
  const details = [GOAL_STATUS_LABELS[goal.status]];
  if (goal.remaining_kg != null && goal.status !== "achieved") details.push(`kalan ${fmtWeight(Math.abs(goal.remaining_kg))}`);
  if (goal.estimated_date) details.push(`tahmini ${fmtDate(goal.estimated_date)}`);
  container.replaceChildren(
    ...[
      h("h3", {}, `Hedef: ${GOAL_DIRECTION_LABELS[goal.direction]} · ${fmtWeight(goal.target_kg)}`),
      goal.progress_percent != null ? h("div", { class: "progress" }, h("span", { style: `width: ${goal.progress_percent}%` })) : null,
      h("p", { class: "muted small" }, (goal.progress_percent != null ? `%${fmtNumber(goal.progress_percent, 0)} · ` : "") + details.join(" · ")),
    ].filter(Boolean),
  );
}

/* ---------- Geçmiş ---------- */

function renderPeriodButtons() {
  $("#history-ranges").replaceChildren(
    ...Object.entries(PERIOD_MODES).map(([key, mode]) =>
      h(
        "button",
        {
          type: "button",
          class: key === historyPeriod ? "active" : "",
          onclick: () => {
            historyPeriod = key;
            renderHistory().catch(showError);
          },
        },
        mode.label,
      ),
    ),
  );
}

async function renderHistory() {
  renderPeriodButtons();
  const mode = PERIOD_MODES[historyPeriod];
  $("#periods-title").textContent = mode.title;
  $("#chart-title").textContent = mode.chartTitle;
  const profile = activeProfile();
  const hasData = Boolean(profile?.measurement_count);
  $("#history-empty").hidden = hasData;
  for (const id of ["#history-summary", "#history-periods", "#history-recent"]) $(id).replaceChildren();
  if (!hasData) return;
  const dashboard = await api(`/api/analytics/${profile.id}`);
  const periods = dashboard[mode.field];
  const series = dashboard.series;
  const summary = dashboard.summary;
  if (summary) {
    const change = summary.change_from_start_kg;
    $("#history-summary").replaceChildren(
      summaryCard("Başlangıç", fmtWeight(summary.first_kg), fmtDate(series[0].measured_at)),
      summaryCard("Şimdi", fmtWeight(summary.current_kg), fmtRelative(series.at(-1).measured_at)),
      summaryCard("Değişim", fmtDelta(change), mode.spanLabel(periods.length), change < 0 ? "good" : ""),
    );
  }
  renderChart("history-chart", averageBarsConfig(periods, mode.barLabel));
  renderExpandableList($("#history-periods"), $("#periods-more"), periodRows(periods, mode), PERIODS_PREVIEW);
  const recentRows = [...series].reverse().map((point) =>
    h(
      "li",
      {},
      h("div", { class: "grow" }, h("div", { class: "title" }, fmtRelative(point.measured_at))),
      point.body_fat_percent != null ? h("span", { class: "delta" }, `yağ %${fmtNumber(point.body_fat_percent)}`) : null,
      h("span", { class: "num" }, fmtWeight(point.weight_kg)),
    ),
  );
  renderExpandableList($("#history-recent"), $("#recent-more"), recentRows, RECENT_PREVIEW);
}

function summaryCard(label, value, sub, valueClass = "") {
  return h(
    "div",
    { class: "card" },
    h("span", { class: "label" }, label),
    h("span", { class: `value ${valueClass}` }, value),
    h("span", { class: "sub" }, sub),
  );
}

function renderExpandableList(list, moreButton, rows, initialCount) {
  let visibleCount = initialCount;
  const update = () => {
    list.replaceChildren(...rows.slice(0, visibleCount));
    const remaining = rows.length - visibleCount;
    moreButton.hidden = remaining <= 0;
    moreButton.textContent = `Daha fazla göster (${remaining})`;
  };
  moreButton.onclick = () => {
    visibleCount += SHOW_MORE_STEP;
    update();
  };
  update();
}

function periodRows(periods, mode) {
  return [...periods].reverse().map((period, index, reversed) => {
    const previous = reversed[index + 1];
    const change = previous ? period.average_kg - previous.average_kg : null;
    return h(
      "li",
      {},
      h("div", { class: "grow" }, h("div", { class: "title" }, mode.rowLabel(periodDate(period))), h("div", { class: "sub" }, `${period.count} ölçüm`)),
      change != null ? h("span", { class: `delta ${change < 0 ? "down" : ""}` }, `${arrow(change)} ${fmtDelta(change)}`) : null,
      h("span", { class: "num" }, fmtWeight(period.average_kg)),
    );
  });
}

/* ---------- Profil ---------- */

function setupProfileScreens() {
  $("#profile-chip").addEventListener("click", () => openPicker("Kim tartılıyor?", (profile) => switchProfile(profile.id)));
  $("#add-profile").addEventListener("click", () => openProfileForm(null));
  $("#logout-button").addEventListener("click", logout);
  document.querySelectorAll("[data-unit]").forEach((button) =>
    button.addEventListener("click", () => changeUnit(button.dataset.unit).catch(showError)),
  );
  const form = $("#profile-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    saveProfile().catch((error) => setFormError(form, error.message));
  });
  form.querySelector('[data-role="cancel"]').addEventListener("click", () => $("#profile-sheet").close());
  form.querySelector('[data-role="delete"]').addEventListener("click", () => deleteProfile().catch(showError));
}

function openPicker(title, onPick) {
  $("#picker-title").textContent = title;
  $("#picker-list").replaceChildren(
    ...state.profiles.map((profile) =>
      profileRow(profile, async () => {
        $("#profile-picker").close();
        await Promise.resolve(onPick(profile)).catch(showError);
      }),
    ),
  );
  $("#profile-picker").showModal();
}

function profileRow(profile, onSelect, withEdit = false) {
  const isActive = profile.id === state.settings.active_profile_id;
  const editButton = h("button", { type: "button", class: "icon-button", "aria-label": "Düzenle", onclick: () => openProfileForm(profile) });
  editButton.innerHTML = '<svg><use href="#i-edit"/></svg>';
  return h(
    "li",
    {},
    h(
      "button",
      { type: "button", class: "item", onclick: onSelect },
      avatar(profile),
      h(
        "span",
        { class: "grow" },
        h("div", { class: "title" }, profile.nickname),
        h("div", { class: "sub" }, profile.last_weight_kg != null ? `${fmtWeight(profile.last_weight_kg)} · ${fmtRelative(profile.last_measured_at)}` : "Ölçüm yok"),
      ),
      h("span", { class: `radio${isActive ? " on" : ""}` }),
    ),
    withEdit ? editButton : null,
  );
}

async function renderProfileTab() {
  $("#profile-list").replaceChildren(
    ...state.profiles.map((profile) => profileRow(profile, () => switchProfile(profile.id).catch(showError), true)),
  );
  document.querySelectorAll("[data-unit]").forEach((b) => b.classList.toggle("active", b.dataset.unit === displayUnit()));
  $("#scale-info").textContent = await scaleInfo();
}

async function scaleInfo() {
  if (state.settingsView.scale_source === "fake") return "Simülasyon modu (gerçek tartı bağlı değil)";
  const scales = await api("/api/scales/seen");
  const filter = state.settings.mac_filter;
  if (scales.length) return `${scales[0].mac} · son görülme ${fmtRelative(scales[0].last_seen_at)}`;
  if (filter.length) return `${filter[0]} · bu oturumda henüz görülmedi`;
  return "Bluetooth · henüz tartı görülmedi";
}

async function changeUnit(unit) {
  await api("/api/settings", { method: "PATCH", body: { display_unit: unit } });
  await loadSettings();
  await renderProfileTab();
  await renderIdle();
}

function renderColorChoices(selected) {
  selectedColor = selected;
  $("#color-choices").replaceChildren(
    ...PROFILE_COLORS.map((color) =>
      h("button", {
        type: "button",
        class: color === selected ? "selected" : "",
        style: `background: ${color}`,
        "aria-label": `Renk ${color}`,
        onclick: () => renderColorChoices(color),
      }),
    ),
  );
}

function openProfileForm(profile) {
  editingProfile = profile;
  const form = $("#profile-form");
  form.reset();
  setFormError(form, null);
  form.querySelector('[data-role="title"]').textContent = profile ? "Profili düzenle" : "Yeni profil";
  form.querySelector('[data-role="unit"]').textContent = displayUnit();
  form.querySelector('[data-role="delete"]').hidden = !profile;
  renderColorChoices(profile?.color ?? PROFILE_COLORS[state.profiles.length % PROFILE_COLORS.length]);
  if (profile) {
    form.nickname.value = profile.nickname;
    form.gender.value = profile.gender ?? "";
    form.birth_date.value = profile.birth_date;
    form.height_cm.value = profile.height_cm ?? "";
    form.goal_direction.value = profile.goal?.direction ?? "";
    form.goal_target.value = profile.goal ? Math.round(toDisplay(profile.goal.target_kg) * 10) / 10 : "";
  }
  $("#profile-sheet").showModal();
}

async function saveProfile() {
  const form = $("#profile-form");
  const goalDirection = form.goal_direction.value;
  const goalTarget = Number(form.goal_target.value);
  if (goalDirection && !goalTarget) {
    setFormError(form, "Hedef kiloyu girin.");
    return;
  }
  const payload = {
    nickname: form.nickname.value,
    full_name: editingProfile?.full_name ?? form.nickname.value,
    gender: form.gender.value || null,
    birth_date: form.birth_date.value,
    height_cm: form.height_cm.value ? Number(form.height_cm.value) : null,
    color: selectedColor,
    icon: editingProfile?.icon ?? "👤",
  };
  const saved = editingProfile
    ? await api(`/api/profiles/${editingProfile.id}`, { method: "PUT", body: payload })
    : await api("/api/profiles", { method: "POST", body: payload });
  if (goalDirection) {
    const body = { direction: goalDirection, target_kg: Math.round(toKg(goalTarget) * 100) / 100 };
    await api(`/api/profiles/${saved.id}/goal`, { method: "PUT", body });
  } else if (editingProfile?.goal) {
    await api(`/api/profiles/${saved.id}/goal`, { method: "DELETE" });
  }
  $("#profile-sheet").close();
  await refreshAfterProfileChange();
  toast("Profil kaydedildi");
}

async function deleteProfile() {
  const profile = editingProfile;
  $("#profile-sheet").close();
  const { confirmed, checked } = await confirmDialog({
    title: `${profile.nickname} silinsin mi?`,
    message: "Bu işlem geri alınamaz.",
    confirmLabel: "Sil",
    checkboxLabel: `Ölçümlerini de sil (${profile.measurement_count} ölçüm)`,
  });
  if (!confirmed) return;
  await api(`/api/profiles/${profile.id}?delete_measurements=${checked}`, { method: "DELETE" });
  await refreshAfterProfileChange();
  toast("Profil silindi");
}

async function refreshAfterProfileChange() {
  await loadSettings();
  await reloadProfiles();
  renderHeader();
  await renderIdle();
  await renderProfileTab();
}

async function logout() {
  await stopScan().catch(() => {});
  await api("/api/auth/logout", { method: "POST" });
  location.reload();
}

await boot();
