import {
  $,
  api,
  confirmDialog,
  displayUnit,
  fmtDateTime,
  fmtDelta,
  fmtNumber,
  fmtWeight,
  h,
  initShell,
  reloadProfiles,
  setActiveProfile,
  showError,
  state,
  toDisplay,
  toKg,
  toast,
} from "./common.js";
import { goalBlock } from "./widgets.js";

const ICONS = ["👤", "🧑", "👨", "👩", "👴", "👵", "🧒", "👦", "👧", "🏃", "💪", "❤️"];
const dialog = $("#profile-dialog");
const form = $("#profile-form");
let editing = null;

await initShell();
render();
form.icon.replaceChildren(...ICONS.map((icon) => h("option", { value: icon }, icon)));
$("#new-profile").addEventListener("click", () => openForm(null));
form.addEventListener("submit", submitForm);
dialog.querySelector('[data-role="cancel"]').addEventListener("click", () => dialog.close());
document.addEventListener("measurement-saved", () => reloadProfiles().then(render).catch(showError));
document.addEventListener("active-profile-changed", render);

function render() {
  $("#profile-grid").replaceChildren(...state.profiles.map(profileCard));
  $("#profile-empty").hidden = state.profiles.length > 0;
}

function profileCard(profile) {
  const trend = profile.trend;
  return h(
    "article",
    { class: `card profile-card${profile.is_active ? " active" : ""}`, style: `--profile-color: ${profile.color}` },
    h(
      "div",
      { class: "profile-head" },
      h("div", { class: "avatar" }, profile.icon),
      h(
        "div",
        {},
        h("div", { class: "name" }, profile.nickname, profile.is_active ? h("span", { class: "active-badge" }, "Aktif") : null),
        h("div", { class: "muted small" }, `${profile.full_name} · ${profile.age} yaş · ${fmtNumber(profile.height_cm, 0)} cm`),
      ),
    ),
    h(
      "div",
      { class: "profile-metrics" },
      metric("Son ağırlık", fmtWeight(profile.last_weight_kg)),
      metric("BMI", profile.bmi != null ? `${fmtNumber(profile.bmi)} · ${profile.bmi_label}` : "—"),
      metric("Eğilim", trend ? `${trend.arrow} ${fmtDelta(trend.weekly_rate_kg)}/hf` : "—"),
    ),
    h(
      "div",
      { class: "muted small" },
      profile.last_measured_at
        ? `Son ölçüm: ${fmtDateTime(profile.last_measured_at)} · ${profile.measurement_count} ölçüm`
        : "Henüz ölçüm yok",
    ),
    goalBlock(profile.goal),
    h(
      "div",
      { class: "profile-actions" },
      profile.is_active ? null : actionButton("Aktif yap", () => activate(profile)),
      h("a", { class: "button small secondary", href: `/panel/history?profile_id=${profile.id}` }, "Geçmiş"),
      h("a", { class: "button small secondary", href: `/panel/analytics?profile_id=${profile.id}` }, "Analiz"),
      actionButton("Düzenle", () => openForm(profile), "secondary"),
      actionButton("Sil", () => removeProfile(profile), "danger"),
    ),
  );
}

function metric(label, value) {
  return h("div", { class: "metric" }, h("div", { class: "label" }, label), h("div", { class: "value" }, value));
}

function actionButton(label, onClick, variant = "") {
  return h("button", { type: "button", class: `button small ${variant}`, onclick: onClick }, label);
}

async function activate(profile) {
  try {
    await setActiveProfile(profile.id);
    render();
  } catch (error) {
    showError(error);
  }
}

function openForm(profile) {
  editing = profile;
  form.reset();
  setFormError(null);
  dialog.querySelector('[data-role="title"]').textContent = profile ? "Profili düzenle" : "Yeni profil";
  dialog.querySelector('[data-role="unit"]').textContent = displayUnit();
  if (profile) {
    for (const field of ["nickname", "full_name", "gender", "birth_date", "height_cm", "color", "icon"]) {
      form[field].value = profile[field];
    }
    form.goal_direction.value = profile.goal?.direction ?? "";
    form.goal_target.value = profile.goal ? Math.round(toDisplay(profile.goal.target_kg) * 10) / 10 : "";
    form.goal_date.value = profile.goal?.target_date ?? "";
  }
  dialog.showModal();
}

async function submitForm(event) {
  event.preventDefault();
  setFormError(null);
  const goal = readGoal();
  if (goal === undefined) return;
  const payload = {
    nickname: form.nickname.value,
    full_name: form.full_name.value,
    gender: form.gender.value,
    birth_date: form.birth_date.value,
    height_cm: Number(form.height_cm.value),
    color: form.color.value,
    icon: form.icon.value,
  };
  try {
    const saved = editing
      ? await api(`/api/profiles/${editing.id}`, { method: "PUT", body: payload })
      : await api("/api/profiles", { method: "POST", body: payload });
    if (goal) await api(`/api/profiles/${saved.id}/goal`, { method: "PUT", body: goal });
    else if (editing?.goal) await api(`/api/profiles/${saved.id}/goal`, { method: "DELETE" });
    dialog.close();
    await reloadProfiles();
    render();
    toast("Profil kaydedildi", { type: "success", timeout: 3000 });
  } catch (error) {
    setFormError(error.message);
  }
}

function readGoal() {
  const direction = form.goal_direction.value;
  if (!direction) return null;
  const target = Number(form.goal_target.value);
  if (!target) {
    setFormError("Hedef için hedef kiloyu girin.");
    return undefined;
  }
  return {
    direction,
    target_kg: Math.round(toKg(target) * 100) / 100,
    target_date: form.goal_date.value || null,
  };
}

function setFormError(message) {
  const box = form.querySelector('[data-role="error"]');
  box.hidden = !message;
  box.textContent = message ?? "";
}

async function removeProfile(profile) {
  const { confirmed, checked } = await confirmDialog({
    title: "Profili sil",
    message: `“${profile.nickname}” profili silinecek. Bu işlem geri alınamaz.`,
    confirmLabel: "Sil",
    checkboxLabel: `Ölçümlerini de sil (${profile.measurement_count} ölçüm). İşaretlenmezse ölçümler “Atanmamış” olarak kalır.`,
  });
  if (!confirmed) return;
  try {
    await api(`/api/profiles/${profile.id}?delete_measurements=${checked}`, { method: "DELETE" });
    if (state.settings.active_profile_id === profile.id) state.settings.active_profile_id = null;
    await reloadProfiles();
    render();
    toast("Profil silindi", { timeout: 3000 });
  } catch (error) {
    showError(error);
  }
}
