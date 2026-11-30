import { $, api, fmtDate, fmtDateTime, fmtNumber, fmtWeight, h, initShell, profileLabel, state } from "./common.js";
import { bmiChartConfig, renderChart, weightChartConfig } from "./charts.js";
import { goalBlock, summaryStats } from "./widgets.js";

await initShell();
$("#print-button").addEventListener("click", () => window.print());

const params = new URLSearchParams(location.search);
const profileId = params.get("profile_id") ?? state.settings.active_profile_id;
params.delete("profile_id");

if (!profileId) {
  $("#report-subtitle").textContent = "Rapor için bir profil seçin (Analiz sayfasından “Yazdırılabilir rapor”).";
} else {
  const [dashboard, measurements] = await Promise.all([
    api(`/api/analytics/${profileId}?${params}`),
    api(`/api/measurements?profile_id=${profileId}&${params}`),
  ]);
  renderHeader(dashboard.profile);
  $("#report-summary").replaceChildren(...summaryStats(dashboard));
  $("#report-goal").replaceChildren(goalBlock(dashboard.profile.goal));
  renderChart("report-weight-chart", weightChartConfig(dashboard.series, { goal: dashboard.profile.goal, animation: false }));
  renderChart("report-bmi-chart", bmiChartConfig(dashboard.series, dashboard.bmi_bands, { animation: false }));
  $("#report-rows").replaceChildren(...measurements.map(row));
}

function renderHeader(profile) {
  const tags = params.getAll("tags");
  const range = `${params.get("start") ? fmtDate(params.get("start")) : "ilk ölçüm"} – ${
    params.get("end") ? fmtDate(params.get("end")) : "bugün"
  }`;
  document.title = `${profile.nickname} · Kilo Takip Raporu`;
  $("#report-title").textContent = `${profileLabel(profile)} · Kilo Takip Raporu`;
  $("#report-subtitle").textContent = [
    profile.full_name,
    `${profile.age} yaş`,
    `${fmtNumber(profile.height_cm, 0)} cm`,
    `Aralık: ${range}`,
    tags.length ? `Etiket: ${tags.join(", ")}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  $("#report-generated").textContent = `Oluşturma: ${fmtDateTime(new Date())}`;
}

function row(view) {
  return h(
    "tr",
    {},
    h("td", { class: "num" }, fmtDateTime(view.measured_at)),
    h("td", { class: "num" }, fmtWeight(view.weight_kg, 2)),
    h("td", { class: "num" }, view.bmi != null ? fmtNumber(view.bmi) : "—"),
    h("td", { class: "num" }, view.body_fat_percent != null ? `%${fmtNumber(view.body_fat_percent)}` : "—"),
    h("td", {}, view.tags.join(", ")),
    h("td", { class: "note" }, view.note),
  );
}
