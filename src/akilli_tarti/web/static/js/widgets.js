import { fmtDate, fmtDateTime, fmtDelta, fmtNumber, fmtWeight, h } from "./common.js";

export const GOAL_DIRECTION_LABELS = { lose: "Kilo ver", gain: "Kilo al", maintain: "Kiloyu koru" };

export const GOAL_STATUS_LABELS = {
  no_data: "Ölçüm bekleniyor",
  in_progress: "Devam ediyor",
  achieved: "Hedefe ulaşıldı 🎯",
  overdue: "Hedef tarihi geçti",
  maintaining: "Kilo korunuyor",
  off_track: "Hedef aralığın dışında",
};

export function goalBlock(goal) {
  if (!goal) return h("div", { class: "muted small" }, "Hedef tanımlı değil");
  const heading = [`${GOAL_DIRECTION_LABELS[goal.direction]}: ${fmtWeight(goal.target_kg)}`];
  if (goal.target_date) heading.push(`son tarih ${fmtDate(goal.target_date)}`);
  const details = [GOAL_STATUS_LABELS[goal.status]];
  if (goal.progress_percent != null) details.push(`%${fmtNumber(goal.progress_percent, 0)}`);
  if (goal.remaining_kg != null && goal.status !== "achieved") {
    details.push(`kalan ${fmtWeight(Math.abs(goal.remaining_kg))}`);
  }
  if (goal.estimated_date) details.push(`tahmini ulaşma ${fmtDate(goal.estimated_date)}`);
  return h(
    "div",
    { class: "goal-block" },
    h("div", { class: "small" }, h("strong", {}, heading.join(" · "))),
    goal.progress_percent != null
      ? h("div", { class: "progress", title: `%${goal.progress_percent}` }, h("span", { style: `width: ${goal.progress_percent}%` }))
      : null,
    h("div", { class: "muted small" }, details.join(" · ")),
  );
}

function stat(label, value, sub = null) {
  return h(
    "div",
    { class: "stat" },
    h("div", { class: "label" }, label),
    h("div", { class: "value" }, value),
    sub ? h("div", { class: "sub" }, sub) : null,
  );
}

export function summaryStats(dashboard) {
  const { profile, summary, period_changes: changes } = dashboard;
  const trend = profile.trend;
  const stats = [
    stat("Güncel kilo", fmtWeight(profile.last_weight_kg), fmtDateTime(profile.last_measured_at)),
    stat("BMI", fmtNumber(profile.bmi), profile.bmi_label ?? "—"),
    stat(
      "Haftalık hız",
      trend ? `${trend.arrow} ${fmtDelta(trend.weekly_rate_kg)}` : "—",
      trend ? "son 30 gün eğilimi" : "yetersiz veri",
    ),
    stat("Son 7 gün", fmtDelta(changes["7"])),
    stat("Son 30 gün", fmtDelta(changes["30"])),
    stat("Son 90 gün", fmtDelta(changes["90"])),
  ];
  if (summary) {
    stats.push(
      stat("Aralıkta değişim", fmtDelta(summary.change_from_start_kg), `ilk: ${fmtWeight(summary.first_kg)}`),
      stat("En düşük", fmtWeight(summary.min_kg)),
      stat("En yüksek", fmtWeight(summary.max_kg)),
      stat("Ortalama", fmtWeight(summary.average_kg), `${summary.count} ölçüm`),
    );
  }
  return stats;
}

export function alertItem(alert, actions = null) {
  return h(
    "div",
    { class: `alert-item ${alert.severity}` },
    h("div", { class: "title" }, alert.title),
    h("div", {}, alert.message),
    actions,
  );
}
