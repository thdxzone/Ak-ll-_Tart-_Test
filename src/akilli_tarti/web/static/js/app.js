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
  onLiveConnectionChange,
  profileById,
  profileLabel,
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
import { COLORS, renderChart } from "./charts.js";
import { GOAL_DIRECTION_LABELS, GOAL_STATUS_LABELS } from "./widgets.js";

const RESULT_RANGE_DAYS = 56;
const STALE_READING_MS = 10_000;
const PERIODS_PREVIEW = 3;
const RECENT_PREVIEW = 5;
const SHOW_MORE_STEP = 10;
const PROFILE_ICONS = ["👤", "👨", "👩", "🧑", "👴", "👵", "🧒"];
const PROFILE_COLORS = ["#2f6fe4", "#e0457b", "#1f9d61", "#f08c2e", "#8b5cf6", "#0ea5a4"];
const SCAN_FAILURES = {
  timeout: "Süre içinde kesin ölçüm alınamadı. Tartının açık olduğundan ve yakında olduğunuzdan emin olun.",
  error: "Tartı dinlenirken bir hata oluştu.",
};

let scaleView = "idle";
let currentTab = "scale";
let historyPeriod = "week";
let editingProfile = null;

async function boot() {
  try {
    await loadSettings();
    await reloadProfiles();
  } catch (error) {
    showError(error);
    return;
  }
  setupTabs();
  setupScaleScreen();
  setupProfileScreens();
  renderHeader();
  renderIdle();
  onLive("scan_status", handleScanStatus);
  onLive("reading", handleReading);
  onLive("measurement_saved", (data) => showResult(data).catch(showError));
  onLiveConnectionChange((connected) => ($("#offline-banner").hidden = connected));
}

const activeProfile = () => profileById(state.settings.active_profile_id);
const weightNumber = (kg) => fmtNumber(toDisplay(kg));

function fmtRelative(value) {
  const date = new Date(value);
  const time = date.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
  const today = isoDate(new Date());
  if (isoDate(date) === today) return `Bugün ${time}`;
  if (isoDate(date) === isoDate(daysAgo(1))) return `Dün ${time}`;
  return fmtDateTime(date);
}

function deltaClass(kg) {
  if (kg == null || Math.abs(kg) < 0.05) return "";
  return kg < 0 ? "down" : "up";
}

function arrow(kg) {
  if (kg == null || Math.abs(kg) < 0.05) return "→";
  return kg < 0 ? "↓" : "↑";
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
  if (name === "history") renderHistory().catch(showError);
  if (name === "profile") renderProfileTab();
}

function renderHeader() {
  const profile = activeProfile();
  const avatar = $("#chip-avatar");
  avatar.textContent = profile?.icon ?? "👤";
  avatar.style.setProperty("--profile-color", profile?.color ?? "");
  $("#chip-name").textContent = profile?.nickname ?? "Profil seç";
}

async function switchProfile(profileId) {
  await setActiveProfile(profileId);
  renderHeader();
  renderIdle();
  if (currentTab === "history") await renderHistory();
  if (currentTab === "profile") renderProfileTab();
}

/* ---------- Tartı ekranı ---------- */

function setupScaleScreen() {
  $("#start-button").addEventListener("click", beginScan);
  $("#retry-button").addEventListener("click", beginScan);
  $("#cancel-button").addEventListener("click", async () => {
    await stopScan().catch(showError);
    showView("idle");
  });
  $("#done-button").addEventListener("click", () => {
    renderIdle();
    showView("idle");
  });
  $("#failed-back").addEventListener("click", () => showView("idle"));
}

function showView(name) {
  scaleView = name;
  document.querySelectorAll("#tab-scale [data-view]").forEach((view) => (view.hidden = view.dataset.view !== name));
}

function renderIdle() {
  const profile = activeProfile();
  const card = $("#last-card");
  if (!profile) {
    card.replaceChildren(h("p", { class: "muted" }, "Başlamak için Profil sekmesinden bir profil oluşturun."));
    return;
  }
  if (profile.last_weight_kg == null) {
    card.replaceChildren(h("p", { class: "muted" }, `${profile.nickname} için henüz ölçüm yok. İlk ölçümü alalım!`));
    return;
  }
  const trend = profile.trend;
  card.replaceChildren(
    h("span", { class: "label" }, `Son ölçüm · ${fmtRelative(profile.last_measured_at)}`),
    h("span", { class: "value" }, fmtWeight(profile.last_weight_kg)),
    trend
      ? h("span", { class: "muted small" }, `${trend.arrow} Haftada ${fmtDelta(trend.weekly_rate_kg)} (son 30 gün)`)
      : null,
  );
}

async function beginScan() {
  if (!activeProfile()) {
    toast("Önce kimin tartılacağını seçin.");
    openTab("profile");
    return;
  }
  $("#scan-weight").textContent = "--,-";
  $("#scan-unit").textContent = displayUnit();
  $("#scan-label").textContent = "Tartıya çıkın…";
  $("#scan-ring").classList.remove("locked");
  showView("scanning");
  try {
    await startScan();
  } catch (error) {
    showFailed("error", error.message);
  }
}

function handleScanStatus(status) {
  if (status.state === "scanning" && scaleView === "idle") showView("scanning");
  if (scaleView !== "scanning") return;
  if (status.state === "timeout" || status.state === "error") showFailed(status.state, status.message);
  if (status.state === "cancelled") showView("idle");
}

function showFailed(kind, message) {
  $("#failed-title").textContent = kind === "timeout" ? "Ölçüm alınamadı" : "Bir sorun oluştu";
  $("#failed-message").textContent = SCAN_FAILURES[kind] + (kind === "error" && message ? ` (${message})` : "");
  showView("failed");
}

function handleReading(reading) {
  if (scaleView !== "scanning") return;
  if (Date.now() - new Date(reading.received_at).getTime() > STALE_READING_MS) return;
  $("#scan-weight").textContent = weightNumber(reading.weight_kg);
  $("#scan-label").textContent = reading.is_locked ? "Kesinleşti ✓" : "Ölçülüyor…";
  $("#scan-ring").classList.toggle("locked", reading.is_locked);
}

/* ---------- Sonuç ekranı ---------- */

async function showResult(data) {
  showView("result");
  $("#result-weight").textContent = weightNumber(data.weight_kg);
  $("#result-unit").textContent = displayUnit();
  $("#result-time").textContent = fmtRelative(data.measured_at);
  $("#result-owner").textContent = data.assigned_profile ? profileLabel(data.assigned_profile) : "Profil atanmadı";
  renderSuggestion(data);
  await reloadProfiles();
  renderHeader();
  if (data.assigned_profile) await renderAnalysis(data.assigned_profile.id);
}

function renderSuggestion(data) {
  const box = $("#result-suggestion");
  const suggestion = data.suggested_profile;
  box.hidden = !suggestion;
  if (!suggestion) return;
  box.replaceChildren(
    h("p", {}, `Bu ölçüm ${profileLabel(suggestion)} profiline ait olabilir. Değiştirilsin mi?`),
    h(
      "div",
      { class: "row" },
      h(
        "button",
        {
          type: "button",
          class: "button primary small",
          onclick: () => reassign(data, suggestion).catch(showError),
        },
        `Evet, ${suggestion.nickname}`,
      ),
      h("button", { type: "button", class: "button small", onclick: () => (box.hidden = true) }, "Hayır"),
    ),
  );
}

async function reassign(data, profile) {
  await api(`/api/measurements/${data.measurement_id}`, { method: "PATCH", body: { profile_id: profile.id } });
  toast(`Ölçüm ${profileLabel(profile)} profiline taşındı`);
  await showResult({ ...data, assigned_profile: profile, suggested_profile: null });
}

async function renderAnalysis(profileId) {
  const dashboard = await api(`/api/analytics/${profileId}?start=${isoDate(daysAgo(RESULT_RANGE_DAYS))}`);
  const series = dashboard.series;
  const latest = series.at(-1);
  const previous = series.at(-2);
  $("#result-chips").replaceChildren(
    ...[
      previous ? deltaChip("Öncekine göre", latest.weight_kg - previous.weight_kg) : null,
      deltaChip("Geçen haftaya göre", dashboard.period_changes["7"]),
      latest?.bmi != null ? h("span", { class: "chip" }, "BMI ", h("strong", {}, fmtNumber(latest.bmi)), ` · ${dashboard.profile.bmi_label}`) : null,
      latest?.body_fat_percent != null
        ? h("span", { class: "chip" }, "Yağ ", h("strong", {}, `%${fmtNumber(latest.body_fat_percent)}`), " ", h("span", { class: "est" }, "tahmini"))
        : null,
    ].filter(Boolean),
  );
  renderChart("result-chart", averageBarsConfig(dashboard.weekly_averages, PERIOD_MODES.week.barLabel));
  renderGoal($("#result-goal"), dashboard.profile.goal);
  $("#result-analysis").replaceChildren(...analysisItems(dashboard));
}

function deltaChip(label, kg) {
  if (kg == null) return null;
  return h("span", { class: `chip ${deltaClass(kg)}` }, `${label} `, h("strong", {}, `${arrow(kg)} ${fmtDelta(kg)}`));
}

function averageBarsConfig(periods, labelOf) {
  const values = periods.map((period) => toDisplay(period.average_kg));
  const lastIndex = periods.length - 1;
  return {
    type: "bar",
    data: {
      labels: periods.map((period) => labelOf(periodDate(period))),
      datasets: [
        {
          data: values,
          backgroundColor: periods.map((_, i) => (i === lastIndex ? COLORS.weight : "rgba(47, 111, 228, 0.3)")),
          borderRadius: 8,
          maxBarThickness: 30,
        },
      ],
    },
    options: {
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: { label: (ctx) => `${fmtNumber(ctx.raw)} ${displayUnit()} · ${periods[ctx.dataIndex].count} ölçüm` },
        },
      },
      scales: {
        y: {
          beginAtZero: false,
          suggestedMin: Math.min(...values) - 1,
          suggestedMax: Math.max(...values) + 0.5,
          ticks: { maxTicksLimit: 4 },
        },
        x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true } },
      },
    },
  };
}

const periodDate = (period) => new Date(`${period.period_start}T00:00:00`);
const dayMonth = (date) => date.toLocaleDateString("tr-TR", { day: "numeric", month: "short" });

function weekRangeLabel(start) {
  const end = new Date(start);
  end.setDate(end.getDate() + 6);
  return `${dayMonth(start)} – ${dayMonth(end)}`;
}

const PERIOD_MODES = {
  week: {
    label: "Haftalık",
    title: "Haftalar",
    field: "weekly_averages",
    barLabel: dayMonth,
    rowLabel: weekRangeLabel,
    previousName: "geçen haftaya",
  },
  month: {
    label: "Aylık",
    title: "Aylar",
    field: "monthly_averages",
    barLabel: (date) => date.toLocaleDateString("tr-TR", { month: "short", year: "2-digit" }),
    rowLabel: (date) => date.toLocaleDateString("tr-TR", { month: "long", year: "numeric" }),
    previousName: "geçen aya",
  },
};

function analysisItems(dashboard) {
  const items = [];
  const trend = dashboard.profile.trend;
  if (trend) {
    const pace = trend.direction === "stable" ? "Kilon dengede" : `Haftada ortalama ${fmtDelta(trend.weekly_rate_kg)}`;
    const icon = { up: "📈", down: "📉", stable: "➖" }[trend.direction];
    items.push([icon, `${trend.arrow} ${pace} (son 30 gün eğilimi).`]);
  }
  const month = dashboard.period_changes["30"];
  if (month != null) items.push(["📅", `Son 30 günde ${fmtDelta(month)} değişim.`]);
  const summary = dashboard.summary;
  if (summary?.count > 1) {
    items.push([
      "📊",
      `Son 8 haftada ${fmtDelta(summary.change_from_start_kg)} · en düşük ${fmtWeight(summary.min_kg)}, en yüksek ${fmtWeight(summary.max_kg)}.`,
    ]);
  }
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
    h("h3", {}, `🎯 Hedef: ${GOAL_DIRECTION_LABELS[goal.direction]} · ${fmtWeight(goal.target_kg)}`),
    goal.progress_percent != null
      ? h("div", { class: "progress" }, h("span", { style: `width: ${goal.progress_percent}%` }))
      : null,
    h(
      "p",
      { class: "muted small" },
      (goal.progress_percent != null ? `%${fmtNumber(goal.progress_percent, 0)} · ` : "") + details.join(" · "),
    ),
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
  const profile = activeProfile();
  const hasData = Boolean(profile?.measurement_count);
  $("#history-empty").hidden = hasData;
  for (const id of ["#history-summary", "#history-periods", "#history-recent"]) $(id).replaceChildren();
  if (!hasData) return;
  const dashboard = await api(`/api/analytics/${profile.id}`);
  const summary = dashboard.summary;
  if (summary) {
    $("#history-summary").replaceChildren(
      summaryCard("Başlangıç", fmtWeight(summary.first_kg)),
      summaryCard("Şimdi", fmtWeight(summary.current_kg)),
      summaryCard("Değişim", `${arrow(summary.change_from_start_kg)} ${fmtDelta(summary.change_from_start_kg)}`),
    );
  }
  const periods = dashboard[mode.field];
  renderChart("history-chart", averageBarsConfig(periods, mode.barLabel));
  renderExpandableList($("#history-periods"), $("#periods-more"), periodRows(periods, mode), PERIODS_PREVIEW);
  const recentRows = [...dashboard.series].reverse().map((point) =>
    h(
      "li",
      {},
      h("div", { class: "grow" }, h("div", { class: "title" }, fmtRelative(point.measured_at))),
      point.body_fat_percent != null ? h("span", { class: "sub" }, `yağ %${fmtNumber(point.body_fat_percent)}`) : null,
      h("span", { class: "num" }, fmtWeight(point.weight_kg)),
    ),
  );
  renderExpandableList($("#history-recent"), $("#recent-more"), recentRows, RECENT_PREVIEW);
}

function renderExpandableList(list, moreButton, rows, initialCount) {
  let visibleCount = initialCount;
  const update = () => {
    list.replaceChildren(...rows.slice(0, visibleCount));
    const remaining = rows.length - visibleCount;
    moreButton.hidden = remaining <= 0;
    moreButton.textContent = `Daha fazla göster (${remaining}) ▾`;
  };
  moreButton.onclick = () => {
    visibleCount += SHOW_MORE_STEP;
    update();
  };
  update();
}

function summaryCard(label, value) {
  return h("div", { class: "card" }, h("div", { class: "label" }, label), h("div", { class: "value" }, value));
}

function periodRows(periods, mode) {
  return [...periods].reverse().map((period, index, reversed) => {
    const previous = reversed[index + 1];
    const change = previous ? period.average_kg - previous.average_kg : null;
    return h(
      "li",
      {},
      h(
        "div",
        { class: "grow" },
        h("div", { class: "title" }, mode.rowLabel(periodDate(period))),
        h("div", { class: "sub" }, `${period.count} ölçüm`),
      ),
      change != null
        ? h("span", { class: `sub delta-${deltaClass(change)}`, title: `${mode.previousName} göre` }, `${arrow(change)} ${fmtDelta(change)}`)
        : null,
      h("span", { class: "num" }, fmtWeight(period.average_kg)),
    );
  });
}

/* ---------- Profiller ---------- */

function setupProfileScreens() {
  $("#profile-chip").addEventListener("click", openPicker);
  $("#add-profile").addEventListener("click", () => openProfileForm(null));
  document.querySelectorAll("[data-unit]").forEach((button) =>
    button.addEventListener("click", () => changeUnit(button.dataset.unit).catch(showError)),
  );
  const form = $("#profile-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    saveProfile().catch((error) => setFormError(error.message));
  });
  form.querySelector('[data-role="cancel"]').addEventListener("click", () => $("#profile-sheet").close());
  form.querySelector('[data-role="delete"]').addEventListener("click", () => deleteProfile().catch(showError));
}

function openPicker() {
  $("#picker-list").replaceChildren(
    ...state.profiles.map((profile) =>
      profileRow(profile, async () => {
        $("#profile-picker").close();
        await switchProfile(profile.id).catch(showError);
      }),
    ),
    state.profiles.length ? null : h("li", {}, h("span", { class: "muted" }, "Henüz profil yok.")),
  );
  $("#profile-picker").showModal();
}

function profileRow(profile, onSelect, withEdit = false) {
  const isActive = profile.id === state.settings.active_profile_id;
  return h(
    "li",
    {},
    h(
      "button",
      { type: "button", class: "item", onclick: onSelect },
      h("span", { class: "avatar", style: `--profile-color: ${profile.color}` }, profile.icon),
      h(
        "span",
        { class: "grow" },
        h("div", { class: "title" }, profile.nickname),
        h("div", { class: "sub" }, profile.last_weight_kg != null ? `${fmtWeight(profile.last_weight_kg)} · ${fmtRelative(profile.last_measured_at)}` : "Ölçüm yok"),
      ),
      h("span", { class: `radio${isActive ? " on" : ""}` }),
    ),
    withEdit ? h("button", { type: "button", class: "icon-button", "aria-label": "Düzenle", onclick: () => openProfileForm(profile) }, "✎") : null,
  );
}

function renderProfileTab() {
  $("#profile-list").replaceChildren(
    ...state.profiles.map((profile) => profileRow(profile, () => switchProfile(profile.id).catch(showError), true)),
  );
  document.querySelectorAll("[data-unit]").forEach((b) => b.classList.toggle("active", b.dataset.unit === displayUnit()));
}

async function changeUnit(unit) {
  await api("/api/settings", { method: "PATCH", body: { display_unit: unit } });
  await loadSettings();
  renderProfileTab();
  renderIdle();
}

function openProfileForm(profile) {
  editingProfile = profile;
  const form = $("#profile-form");
  form.reset();
  setFormError(null);
  form.querySelector('[data-role="title"]').textContent = profile ? "Profili düzenle" : "Yeni profil";
  form.querySelector('[data-role="unit"]').textContent = displayUnit();
  form.querySelector('[data-role="delete"]').hidden = !profile;
  renderIconChoices(profile?.icon ?? PROFILE_ICONS[0]);
  if (profile) {
    form.nickname.value = profile.nickname;
    form.gender.value = profile.gender;
    form.birth_date.value = profile.birth_date;
    form.height_cm.value = profile.height_cm;
    form.goal_direction.value = profile.goal?.direction ?? "";
    form.goal_target.value = profile.goal ? Math.round(toDisplay(profile.goal.target_kg) * 10) / 10 : "";
  }
  $("#profile-sheet").showModal();
}

function renderIconChoices(selected) {
  const box = $("#icon-choices");
  box.dataset.selected = selected;
  box.replaceChildren(
    ...PROFILE_ICONS.map((icon) =>
      h(
        "button",
        {
          type: "button",
          class: icon === selected ? "selected" : "",
          onclick: () => renderIconChoices(icon),
        },
        icon,
      ),
    ),
  );
}

function setFormError(message) {
  const box = $("#profile-form").querySelector('[data-role="error"]');
  box.hidden = !message;
  box.textContent = message ?? "";
}

async function saveProfile() {
  const form = $("#profile-form");
  const goalDirection = form.goal_direction.value;
  const goalTarget = Number(form.goal_target.value);
  if (goalDirection && !goalTarget) {
    setFormError("Hedef kiloyu girin.");
    return;
  }
  const payload = {
    nickname: form.nickname.value,
    full_name: editingProfile?.full_name ?? form.nickname.value,
    gender: form.gender.value,
    birth_date: form.birth_date.value,
    height_cm: Number(form.height_cm.value),
    color: editingProfile?.color ?? PROFILE_COLORS[state.profiles.length % PROFILE_COLORS.length],
    icon: $("#icon-choices").dataset.selected,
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
  await loadSettings();
  await reloadProfiles();
  renderHeader();
  renderIdle();
  renderProfileTab();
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
  await loadSettings();
  await reloadProfiles();
  renderHeader();
  renderIdle();
  renderProfileTab();
  toast("Profil silindi");
}

await boot();
