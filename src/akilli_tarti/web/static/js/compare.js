import { $, api, h, initShell, profileLabel, setupRangePresets, showError, state } from "./common.js";
import { compareChartConfig, renderChart } from "./charts.js";

const startInput = $("#filter-start");
const endInput = $("#filter-end");
let mode = "absolute";

await initShell();
const selected = new Set(state.profiles.map((profile) => profile.id));
renderProfileChips();
document.querySelectorAll("[data-mode]").forEach((button) =>
  button.addEventListener("click", () => {
    mode = button.dataset.mode;
    document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b === button));
    load();
  }),
);
setupRangePresets({ startInput, endInput, onChange: load, initialRange: "90" });
load();

function renderProfileChips() {
  $("#compare-profiles").replaceChildren(
    ...state.profiles.map((profile) => {
      const chip = h(
        "button",
        { type: "button", class: `chip${selected.has(profile.id) ? " selected" : ""}`, style: `--profile-color: ${profile.color}` },
        profileLabel(profile),
      );
      chip.addEventListener("click", () => {
        if (selected.has(profile.id)) selected.delete(profile.id);
        else selected.add(profile.id);
        chip.classList.toggle("selected");
        load();
      });
      return chip;
    }),
  );
}

async function load() {
  $("#compare-empty").hidden = selected.size > 0;
  if (!selected.size) {
    renderChart("compare-chart", compareChartConfig([], mode));
    return;
  }
  const query = new URLSearchParams({ mode });
  selected.forEach((id) => query.append("profile_ids", id));
  if (startInput.value) query.set("start", startInput.value);
  if (endInput.value) query.set("end", endInput.value);
  try {
    renderChart("compare-chart", compareChartConfig(await api(`/api/compare?${query}`), mode));
  } catch (error) {
    showError(error);
  }
}
