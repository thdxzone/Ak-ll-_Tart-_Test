import { displayUnit, fmtDate, fmtNumber, toDisplay } from "./common.js";

const annotationPlugin = window["chartjs-plugin-annotation"];
if (annotationPlugin) Chart.register(annotationPlugin);

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

Chart.defaults.color = cssVar("--muted");
Chart.defaults.borderColor = cssVar("--border");
Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.maintainAspectRatio = false;

export const COLORS = {
  weight: "#2f6fe4",
  average: "#f08c2e",
  goal: "#1f9d61",
  bmi: "#8b5cf6",
  fat: "#e0457b",
  weekly: "#3aa7c4",
};

const BMI_BAND_COLORS = {
  underweight: "rgba(61, 123, 217, 0.12)",
  normal: "rgba(31, 157, 97, 0.12)",
  overweight: "rgba(240, 140, 46, 0.14)",
  obese: "rgba(210, 59, 59, 0.14)",
};

const charts = new Map();

export function renderChart(canvasId, config) {
  charts.get(canvasId)?.destroy();
  const chart = new Chart(document.getElementById(canvasId), config);
  charts.set(canvasId, chart);
  return chart;
}

function timeScale() {
  return {
    type: "time",
    time: {
      tooltipFormat: "dd.MM.yyyy HH:mm",
      displayFormats: {
        millisecond: "HH:mm:ss",
        second: "HH:mm:ss",
        minute: "HH:mm",
        hour: "dd.MM HH:mm",
        day: "dd.MM",
        week: "dd.MM",
        month: "MM.yyyy",
        quarter: "MM.yyyy",
        year: "yyyy",
      },
    },
    ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 10 },
  };
}

function lineDataset(label, points, color, extra = {}) {
  return {
    label,
    data: points,
    borderColor: color,
    backgroundColor: color,
    pointRadius: points.length > 60 ? 0 : 3,
    tension: 0.25,
    spanGaps: true,
    ...extra,
  };
}

function timeLineConfig({ datasets, yTitle, annotations = {}, yRange = {}, animation = true }) {
  return {
    type: "line",
    data: { datasets },
    options: {
      animation,
      interaction: { mode: "nearest", intersect: false },
      scales: { x: timeScale(), y: { title: { display: true, text: yTitle }, ...yRange } },
      plugins: { annotation: { annotations } },
    },
  };
}

const point = (moment, value) => ({ x: new Date(moment), y: value });

export function weightChartConfig(series, { goal = null, animation = true } = {}) {
  const unit = displayUnit();
  const datasets = [
    lineDataset(`Ağırlık (${unit})`, series.map((p) => point(p.measured_at, toDisplay(p.weight_kg))), COLORS.weight),
  ];
  if (series.some((p) => p.moving_average_kg != null)) {
    datasets.push(
      lineDataset(
        "7 günlük ortalama",
        series.map((p) => point(p.measured_at, toDisplay(p.moving_average_kg))),
        COLORS.average,
        { borderDash: [6, 4], pointRadius: 0 },
      ),
    );
  }
  const annotations = {};
  const yRange = {};
  if (goal) {
    const target = toDisplay(goal.target_kg);
    annotations.goal = {
      type: "line",
      yMin: target,
      yMax: target,
      borderColor: COLORS.goal,
      borderWidth: 2,
      borderDash: [4, 4],
      label: { display: true, content: `Hedef ${fmtNumber(target)} ${unit}`, position: "end" },
    };
    yRange.suggestedMin = target - 1;
    yRange.suggestedMax = target + 1;
  }
  return timeLineConfig({ datasets, yTitle: unit, annotations, yRange, animation });
}

export function bmiChartConfig(series, bands, { animation = true } = {}) {
  const annotations = Object.fromEntries(
    bands.map((band) => [
      band.category,
      {
        type: "box",
        yMin: band.lower || undefined,
        yMax: band.upper ?? undefined,
        backgroundColor: BMI_BAND_COLORS[band.category],
        borderWidth: 0,
        label: { display: true, content: band.label, position: { x: "start", y: "center" }, color: cssVar("--muted"), font: { size: 11 } },
      },
    ]),
  );
  const datasets = [lineDataset("BMI", series.map((p) => point(p.measured_at, p.bmi)), COLORS.bmi)];
  return timeLineConfig({
    datasets,
    yTitle: "BMI",
    annotations,
    yRange: { suggestedMin: 16, suggestedMax: 33 },
    animation,
  });
}

export function fatChartConfig(series, { animation = true } = {}) {
  const points = series.filter((p) => p.body_fat_percent != null).map((p) => point(p.measured_at, p.body_fat_percent));
  return timeLineConfig({
    datasets: [lineDataset("Tahmini yağ oranı (%)", points, COLORS.fat)],
    yTitle: "%",
    animation,
  });
}

export function weeklyChartConfig(weeklyAverages, { animation = true } = {}) {
  const unit = displayUnit();
  return {
    type: "bar",
    data: {
      labels: weeklyAverages.map((week) => fmtDate(week.period_start)),
      datasets: [
        {
          label: `Haftalık ortalama (${unit})`,
          data: weeklyAverages.map((week) => toDisplay(week.average_kg)),
          backgroundColor: COLORS.weekly,
          borderRadius: 4,
        },
      ],
    },
    options: {
      animation,
      scales: { y: { beginAtZero: false, title: { display: true, text: unit } } },
      plugins: {
        tooltip: { callbacks: { afterLabel: (ctx) => `${weeklyAverages[ctx.dataIndex].count} ölçüm` } },
      },
    },
  };
}

export function compareChartConfig(seriesList, mode) {
  const isPercent = mode === "percent";
  const datasets = seriesList.map((series) =>
    lineDataset(
      series.nickname,
      series.points.map((p) => point(p.measured_at, isPercent ? p.value : toDisplay(p.value))),
      series.color,
    ),
  );
  const annotations = isPercent
    ? { zero: { type: "line", yMin: 0, yMax: 0, borderColor: cssVar("--muted"), borderWidth: 1 } }
    : {};
  return timeLineConfig({ datasets, yTitle: isPercent ? "Başlangıca göre %" : displayUnit(), annotations });
}
