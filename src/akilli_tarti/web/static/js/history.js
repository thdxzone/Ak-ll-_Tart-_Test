import {
  $,
  api,
  confirmDialog,
  fmtDateTime,
  fmtNumber,
  fmtWeight,
  filterQuery,
  h,
  initShell,
  profileLabel,
  refreshNotifications,
  reloadProfiles,
  setupFilters,
  showError,
  state,
  toast,
} from "./common.js";
import { renderChart, weightChartConfig } from "./charts.js";

const dialog = $("#measurement-dialog");
const form = $("#measurement-form");
let editing = null;

await initShell();
const filters = await setupFilters({ onChange: load, includeUnassigned: true, defaultRange: "90" });
form.addEventListener("submit", saveMeasurement);
dialog.querySelector('[data-role="cancel"]').addEventListener("click", () => dialog.close());
document.addEventListener("measurement-saved", () => filters.reload());

async function load(current) {
  updateExportLinks(current);
  if (!current.profileId && !current.unassigned) {
    renderRows([]);
    return;
  }
  const views = await api(`/api/measurements?${filterQuery(current)}`);
  renderRows(views);
  renderChart("history-chart", weightChartConfig(views.map((v) => ({ ...v, moving_average_kg: null }))));
}

function updateExportLinks(current) {
  const query = filterQuery(current, { includeProfile: false });
  for (const format of ["csv", "xlsx"]) {
    const link = $(`#export-${format}`);
    link.hidden = !current.profileId;
    link.href = current.profileId ? `/api/export/${current.profileId}.${format}?${query}` : "#";
  }
}

function renderRows(views) {
  $("#history-empty").hidden = views.length > 0;
  $("#history-rows").replaceChildren(...[...views].reverse().map(row));
}

function row(view) {
  return h(
    "tr",
    {},
    h("td", { class: "num" }, fmtDateTime(view.measured_at)),
    h("td", { class: "num" }, h("strong", {}, fmtWeight(view.weight_kg, 2)), view.is_verified ? " ✓" : ""),
    h("td", { class: "num" }, view.original_display),
    h("td", { class: "num" }, view.bmi != null ? `${fmtNumber(view.bmi)} (${view.bmi_label})` : "—"),
    h("td", { class: "num" }, view.body_fat_percent != null ? `%${fmtNumber(view.body_fat_percent)}` : "—"),
    h("td", { class: "num" }, view.resistance_ohm ? `${view.resistance_ohm} Ω` : "—"),
    h("td", {}, view.tags.map((tag) => h("span", { class: "tag" }, tag))),
    h("td", { class: "note" }, view.note),
    h(
      "td",
      { class: "num" },
      h("button", { type: "button", class: "link-button", onclick: () => openEditor(view) }, "Düzenle"),
      h("button", { type: "button", class: "link-button danger", onclick: () => removeMeasurement(view) }, "Sil"),
    ),
  );
}

async function openEditor(view) {
  editing = view;
  form.querySelector('[data-role="summary"]').textContent =
    `${fmtDateTime(view.measured_at)} · ${fmtWeight(view.weight_kg, 2)}`;
  form.querySelector('[data-role="error"]').hidden = true;
  form.profile_id.replaceChildren(
    h("option", { value: "" }, "Atanmamış"),
    ...state.profiles.map((profile) => h("option", { value: profile.id }, profileLabel(profile))),
  );
  form.profile_id.value = view.profile_id ?? "";
  form.tags.value = view.tags.join(", ");
  form.note.value = view.note;
  form.is_verified.checked = view.is_verified;
  const tags = await api("/api/tags");
  $("#tag-suggestions").replaceChildren(...tags.map((tag) => h("option", { value: tag })));
  dialog.showModal();
}

async function saveMeasurement(event) {
  event.preventDefault();
  const body = {
    profile_id: form.profile_id.value ? Number(form.profile_id.value) : null,
    note: form.note.value,
    tags: form.tags.value.split(",").map((tag) => tag.trim()).filter(Boolean),
    is_verified: form.is_verified.checked,
  };
  try {
    await api(`/api/measurements/${editing.id}`, { method: "PATCH", body });
    dialog.close();
    toast("Ölçüm güncellendi", { type: "success", timeout: 3000 });
    await afterChange();
  } catch (error) {
    const box = form.querySelector('[data-role="error"]');
    box.textContent = error.message;
    box.hidden = false;
  }
}

async function removeMeasurement(view) {
  const { confirmed } = await confirmDialog({
    title: "Ölçümü sil",
    message: `${fmtDateTime(view.measured_at)} tarihli ${fmtWeight(view.weight_kg, 2)} ölçüm silinecek.`,
    confirmLabel: "Sil",
  });
  if (!confirmed) return;
  try {
    await api(`/api/measurements/${view.id}`, { method: "DELETE" });
    toast("Ölçüm silindi", { timeout: 3000 });
    await afterChange();
  } catch (error) {
    showError(error);
  }
}

async function afterChange() {
  await reloadProfiles();
  refreshNotifications();
  filters.reload();
}
