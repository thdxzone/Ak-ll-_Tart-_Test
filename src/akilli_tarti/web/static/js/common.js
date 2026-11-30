export const state = {
  settings: null,
  settingsView: null,
  kgFactors: { kg: 1 },
  profiles: [],
};

export const $ = (selector, root = document) => root.querySelector(selector);

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === "class") element.className = value;
    else if (key === "text") element.textContent = value;
    else if (key === "style") element.style.cssText = value;
    else if (key === "dataset") Object.assign(element.dataset, value);
    else if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (value === true) element.setAttribute(key, "");
    else element.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    element.append(child instanceof Node ? child : String(child));
  }
  return element;
}

export async function api(path, { method = "GET", body } = {}) {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.status === 204 ? null : response.json();
}

async function errorMessage(response) {
  try {
    const data = await response.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail.map((item) => item.msg.replace(/^Value error, /, "")).join("; ");
    }
  } catch {
    /* gövde JSON değil */
  }
  return `İstek başarısız (${response.status})`;
}

/* ---------- Biçimlendirme ---------- */

export const displayUnit = () => state.settings?.display_unit ?? "kg";
export const toDisplay = (kg) => (kg == null ? null : kg / state.kgFactors[displayUnit()]);
export const toKg = (value) => value * state.kgFactors[displayUnit()];

export function fmtNumber(value, digits = 1) {
  if (value == null || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString("tr-TR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtWeight(kg, digits = 1) {
  return kg == null ? "—" : `${fmtNumber(toDisplay(kg), digits)} ${displayUnit()}`;
}

export function fmtDelta(kg) {
  if (kg == null) return "—";
  const value = toDisplay(kg);
  const sign = value > 0.005 ? "+" : value < -0.005 ? "−" : "±";
  return `${sign}${fmtNumber(Math.abs(value))} ${displayUnit()}`;
}

function toDate(value) {
  if (value instanceof Date) return value;
  return typeof value === "string" && value.length === 10 ? new Date(`${value}T00:00:00`) : new Date(value);
}

export const fmtDate = (value) => (value ? toDate(value).toLocaleDateString("tr-TR") : "—");

export function fmtDateTime(value) {
  if (!value) return "—";
  return toDate(value).toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "short" });
}

export function isoDate(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function daysAgo(days) {
  const date = new Date();
  date.setDate(date.getDate() - days);
  return date;
}

/* ---------- Bildirim kutuları ve onay ---------- */

export function toast(message, { type = "info", actions = [], timeout = 6000 } = {}) {
  const box = h("div", { class: `toast ${type}`, role: "status" }, h("div", { text: message }));
  if (actions.length) {
    box.append(
      h(
        "div",
        { class: "toast-actions" },
        actions.map((action) =>
          h(
            "button",
            {
              type: "button",
              class: `button small${action.secondary ? " secondary" : ""}`,
              onclick: async () => {
                box.remove();
                await action.onClick?.();
              },
            },
            action.label,
          ),
        ),
      ),
    );
  }
  $("#toasts").append(box);
  if (timeout) setTimeout(() => box.remove(), timeout);
}

export function showError(error) {
  toast(error.message ?? String(error), { type: "error", timeout: 8000 });
}

export function confirmDialog({ title, message, confirmLabel = "Onayla", checkboxLabel = null }) {
  const dialog = $("#confirm-dialog");
  const part = (role) => dialog.querySelector(`[data-role="${role}"]`);
  part("title").textContent = title;
  part("message").textContent = message;
  part("confirm").textContent = confirmLabel;
  part("checkbox-row").hidden = !checkboxLabel;
  part("checkbox-label").textContent = checkboxLabel ?? "";
  part("checkbox").checked = false;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener(
      "close",
      () => resolve({ confirmed: dialog.returnValue === "confirm", checked: part("checkbox").checked }),
      { once: true },
    );
  });
}

/* ---------- Canlı olaylar (SSE) ---------- */

let eventSource = null;
const liveHandlers = new Map();

function liveSource() {
  if (!eventSource) {
    eventSource = new EventSource("/api/live");
    window.addEventListener("pagehide", () => eventSource.close());
  }
  return eventSource;
}

export function onLive(type, handler) {
  if (!liveHandlers.has(type)) {
    liveHandlers.set(type, []);
    liveSource().addEventListener(type, (event) => {
      const data = JSON.parse(event.data);
      liveHandlers.get(type).forEach((fn) => fn(data));
    });
  }
  liveHandlers.get(type).push(handler);
}

export function onLiveConnectionChange(handler) {
  const source = liveSource();
  source.addEventListener("open", () => handler(true));
  source.addEventListener("error", () => handler(false));
}

/* ---------- Tartı oturumu ---------- */

export const SCAN_STATE_LABELS = {
  idle: "Hazır",
  scanning: "Tartı dinleniyor",
  done: "Ölçüm alındı",
  timeout: "Süre doldu",
  cancelled: "Durduruldu",
  error: "Hata",
};

export const startScan = () => api("/api/scan/start", { method: "POST" });
export const stopScan = () => api("/api/scan/stop", { method: "POST" });

/* ---------- Ortak kabuk: aktif profil, bildirimler, akıllı öneri ---------- */

export async function loadSettings() {
  const view = await api("/api/settings");
  state.settingsView = view;
  state.settings = view.settings;
  state.kgFactors = view.kg_per_display_unit;
  return view;
}

export async function reloadProfiles() {
  state.profiles = await api("/api/profiles");
  renderActiveProfileSelect();
  return state.profiles;
}

export const profileById = (id) => state.profiles.find((profile) => profile.id === id);
export const profileLabel = (profile) => (profile ? `${profile.icon} ${profile.nickname}` : "Atanmamış");

export async function initShell() {
  try {
    await loadSettings();
    await reloadProfiles();
  } catch (error) {
    showError(error);
    throw error;
  }
  $("#active-profile-select").addEventListener("change", changeActiveProfile);
  setupNotificationPanel();
  onLive("measurement_saved", announceSavedMeasurement);
  refreshNotifications();
}

function renderActiveProfileSelect() {
  const select = $("#active-profile-select");
  if (!select) return;
  select.replaceChildren(
    h("option", { value: "" }, "— Seçilmedi —"),
    ...state.profiles.map((profile) => h("option", { value: profile.id }, profileLabel(profile))),
  );
  select.value = state.settings?.active_profile_id ?? "";
}

export async function setActiveProfile(profileId) {
  await api("/api/active-profile", { method: "PUT", body: { profile_id: profileId } });
  state.settings.active_profile_id = profileId;
  await reloadProfiles();
  document.dispatchEvent(new CustomEvent("active-profile-changed", { detail: profileId }));
}

async function changeActiveProfile(event) {
  const value = event.target.value;
  try {
    await setActiveProfile(value ? Number(value) : null);
    toast(`Aktif profil: ${profileLabel(profileById(Number(value)))}`, { type: "success", timeout: 3000 });
  } catch (error) {
    showError(error);
  }
}

function announceSavedMeasurement(data) {
  const owner = data.assigned_profile ? profileLabel(data.assigned_profile) : "atanmamış";
  toast(`Yeni ölçüm kaydedildi: ${fmtWeight(data.weight_kg)} → ${owner}`, { type: "success" });
  const suggestion = data.suggested_profile;
  if (suggestion) {
    toast(`Bu ölçüm ${profileLabel(suggestion)} profiline ait olabilir. Değiştirilsin mi?`, {
      type: "warning",
      timeout: 30000,
      actions: [
        { label: "Evet, değiştir", onClick: () => moveMeasurement(data.measurement_id, suggestion) },
        { label: "Hayır", secondary: true },
      ],
    });
  }
  reloadProfiles().catch(showError);
  refreshNotifications();
  document.dispatchEvent(new CustomEvent("measurement-saved", { detail: data }));
}

export async function moveMeasurement(measurementId, profile) {
  try {
    await api(`/api/measurements/${measurementId}`, { method: "PATCH", body: { profile_id: profile.id } });
    toast(`Ölçüm ${profileLabel(profile)} profiline taşındı`, { type: "success", timeout: 3000 });
    await reloadProfiles();
    refreshNotifications();
    document.dispatchEvent(new CustomEvent("measurement-saved", { detail: { measurement_id: measurementId } }));
  } catch (error) {
    showError(error);
  }
}

export async function verifyMeasurement(measurementId) {
  await api(`/api/measurements/${measurementId}`, { method: "PATCH", body: { is_verified: true } });
  toast("Ölçüm doğrulandı", { type: "success", timeout: 3000 });
  refreshNotifications();
}

function setupNotificationPanel() {
  const button = $("#notif-button");
  const panel = $("#notif-panel");
  button.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", String(!panel.hidden));
  });
  document.addEventListener("click", (event) => {
    if (!panel.hidden && !panel.contains(event.target) && !button.contains(event.target)) panel.hidden = true;
  });
}

export async function refreshNotifications() {
  if (!$("#notif-count")) return;
  let items;
  try {
    items = await api("/api/notifications");
  } catch (error) {
    showError(error);
    return;
  }
  const badge = $("#notif-count");
  badge.hidden = items.length === 0;
  badge.textContent = items.length;
  $("#notif-panel").replaceChildren(
    ...(items.length ? items.map(renderNotification) : [h("p", { class: "empty" }, "Bildirim yok")]),
  );
}

function renderNotification(item) {
  const actions = item.measurement_id
    ? h(
        "div",
        { class: "actions" },
        h(
          "button",
          {
            type: "button",
            class: "link-button",
            onclick: () => verifyMeasurement(item.measurement_id).catch(showError),
          },
          "Doğru, onayla",
        ),
        h("a", { class: "link-button", href: `/panel/history?profile_id=${item.profile_id}` }, "Geçmişte incele"),
      )
    : null;
  return h(
    "div",
    { class: `notif-item severity-${item.severity}` },
    h("div", { class: "avatar", style: `--profile-color: ${item.color}` }, item.icon),
    h(
      "div",
      {},
      h("div", { class: "title" }, `${item.nickname} · ${item.title}`),
      h("div", { class: "small" }, item.message),
      actions,
    ),
  );
}

/* ---------- Filtre çubuğu (Geçmiş / Analiz) ---------- */

export function filterQuery(filters, { includeProfile = true } = {}) {
  const query = new URLSearchParams();
  if (includeProfile && filters.profileId) query.set("profile_id", filters.profileId);
  if (filters.unassigned) query.set("unassigned", "true");
  if (filters.start) query.set("start", filters.start);
  if (filters.end) query.set("end", filters.end);
  filters.tags.forEach((tag) => query.append("tags", tag));
  return query.toString();
}

export function setupRangePresets({ startInput, endInput, onChange, initialRange }) {
  const presets = document.querySelectorAll("[data-range]");
  const markActive = (range) => presets.forEach((b) => b.classList.toggle("active", b.dataset.range === range));
  const apply = (range) => {
    markActive(range);
    startInput.value = range === "all" ? "" : isoDate(daysAgo(Number(range)));
    endInput.value = range === "all" ? "" : isoDate(new Date());
  };
  presets.forEach((button) =>
    button.addEventListener("click", () => {
      apply(button.dataset.range);
      onChange();
    }),
  );
  [startInput, endInput].forEach((input) =>
    input.addEventListener("change", () => {
      markActive(null);
      onChange();
    }),
  );
  if (initialRange) apply(initialRange);
}

export async function setupFilters({ onChange, includeUnassigned = false, defaultRange = "90" }) {
  const params = new URLSearchParams(location.search);
  const profileSelect = $("#filter-profile");
  const startInput = $("#filter-start");
  const endInput = $("#filter-end");
  const selectedTags = new Set(params.getAll("tags"));

  const options = state.profiles.map((profile) => h("option", { value: profile.id }, profileLabel(profile)));
  if (includeUnassigned) options.push(h("option", { value: "unassigned" }, "Atanmamış ölçümler"));
  profileSelect.replaceChildren(...options);
  profileSelect.value =
    params.get("unassigned") === "true" ? "unassigned" : params.get("profile_id") ?? state.settings.active_profile_id ?? "";
  if (!profileSelect.value && profileSelect.options.length) profileSelect.selectedIndex = 0;
  profileSelect.addEventListener("change", emit);

  await renderTagChips(selectedTags, emit);

  const hasExplicitRange = params.has("start") || params.has("end");
  if (hasExplicitRange) {
    startInput.value = params.get("start") ?? "";
    endInput.value = params.get("end") ?? "";
  }
  setupRangePresets({ startInput, endInput, onChange: emit, initialRange: hasExplicitRange ? null : defaultRange });

  function current() {
    const value = profileSelect.value;
    return {
      profileId: value && value !== "unassigned" ? Number(value) : null,
      unassigned: value === "unassigned",
      start: startInput.value || null,
      end: endInput.value || null,
      tags: [...selectedTags],
    };
  }

  function emit() {
    const filters = current();
    history.replaceState(null, "", `${location.pathname}?${filterQuery(filters)}`);
    Promise.resolve(onChange(filters)).catch(showError);
  }

  emit();
  return { current, reload: emit };
}

async function renderTagChips(selectedTags, onToggle) {
  const container = $("#filter-tags");
  const tags = await api("/api/tags");
  if (!tags.length) {
    container.replaceChildren(h("span", { class: "muted small" }, "Henüz etiket yok"));
    return;
  }
  container.replaceChildren(
    ...tags.map((tag) => {
      const chip = h("button", { type: "button", class: `chip${selectedTags.has(tag) ? " selected" : ""}` }, tag);
      chip.addEventListener("click", () => {
        if (selectedTags.has(tag)) selectedTags.delete(tag);
        else selectedTags.add(tag);
        chip.classList.toggle("selected");
        onToggle();
      });
      return chip;
    }),
  );
}
