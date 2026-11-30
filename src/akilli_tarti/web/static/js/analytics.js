import { $, api, filterQuery, h, initShell, setupFilters, showError, verifyMeasurement } from "./common.js";
import { bmiChartConfig, fatChartConfig, renderChart, weeklyChartConfig, weightChartConfig } from "./charts.js";
import { alertItem, goalBlock, summaryStats } from "./widgets.js";

await initShell();
const filters = await setupFilters({ onChange: load, defaultRange: "90" });
document.addEventListener("measurement-saved", () => filters.reload());

async function load(current) {
  $("#report-link").href = `/panel/report?${filterQuery(current)}`;
  if (!current.profileId) {
    showEmpty("Analiz için önce bir profil oluşturun.");
    return;
  }
  const dashboard = await api(`/api/analytics/${current.profileId}?${filterQuery(current, { includeProfile: false })}`);
  showEmpty(dashboard.series.length ? null : "Bu profil için seçilen aralıkta ölçüm yok.");
  $("#summary-cards").replaceChildren(...summaryStats(dashboard));
  $("#goal-card").replaceChildren(
    h("h2", {}, "Hedef"),
    goalBlock(dashboard.profile.goal),
    h("p", { class: "small" }, h("a", { href: "/panel/profiles" }, "Hedefi düzenle →")),
  );
  renderAlerts(dashboard.alerts, `/panel/history?${filterQuery(current)}`);
  renderCharts(dashboard);
}

function showEmpty(message) {
  const box = $("#analytics-empty");
  box.hidden = !message;
  box.textContent = message ?? "";
}

function renderAlerts(alerts, historyUrl) {
  $("#alerts-card").replaceChildren(
    h("h2", {}, "Uyarılar"),
    ...(alerts.length
      ? alerts.map((alert) =>
          alertItem(alert, alert.measurement_id ? verifyActions(alert.measurement_id, historyUrl) : null),
        )
      : [h("p", { class: "muted" }, "Uyarı yok ✓")]),
  );
}

function verifyActions(measurementId, historyUrl) {
  return h(
    "div",
    { class: "actions" },
    h(
      "button",
      {
        type: "button",
        class: "link-button",
        onclick: () => verifyMeasurement(measurementId).then(() => filters.reload()).catch(showError),
      },
      "Doğru, onayla",
    ),
    h("a", { class: "link-button", href: historyUrl }, "Geçmişte düzenle / taşı"),
  );
}

function renderCharts(dashboard) {
  const { series } = dashboard;
  renderChart("weight-chart", weightChartConfig(series, { goal: dashboard.profile.goal }));
  renderChart("bmi-chart", bmiChartConfig(series, dashboard.bmi_bands));
  renderChart("weekly-chart", weeklyChartConfig(dashboard.weekly_averages));
  const hasFat = series.some((p) => p.body_fat_percent != null);
  $("#fat-section").hidden = !hasFat;
  if (hasFat) renderChart("fat-chart", fatChartConfig(series));
}
