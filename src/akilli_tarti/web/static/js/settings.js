import { $, api, fmtDateTime, h, initShell, loadSettings, state, toast } from "./common.js";

const SEEN_REFRESH_MS = 5000;
const macFilter = $("#mac-filter");

await initShell();
const view = state.settingsView;
$("#source-name").textContent = view.scale_source === "ble" ? "Bluetooth (BLE)" : "Simülasyon (fake)";
$("#calc-name").textContent = view.body_composition_method;
macFilter.value = view.settings.mac_filter.join("\n");
$("#display-unit").value = view.settings.display_unit;
$("#match-tolerance").value = view.settings.match_tolerance_kg;
$("#maintain-tolerance").value = view.settings.goal_maintain_tolerance_kg;
renderRules(await api("/api/alert-rules"));
refreshSeenScales();
setInterval(refreshSeenScales, SEEN_REFRESH_MS);
$("#settings-form").addEventListener("submit", save);

function filterMacs() {
  return macFilter.value
    .split(/\s+/)
    .map((mac) => mac.trim().toUpperCase())
    .filter(Boolean);
}

async function refreshSeenScales() {
  const scales = await api("/api/scales/seen");
  const active = new Set(filterMacs());
  $("#seen-empty").hidden = scales.length > 0;
  $("#seen-scales").replaceChildren(
    ...scales.map((scale) => {
      const checkbox = h("input", { type: "checkbox", checked: active.has(scale.mac) });
      checkbox.addEventListener("change", () => toggleMac(scale.mac, checkbox.checked));
      return h(
        "tr",
        {},
        h("td", {}, checkbox),
        h("td", { class: "num" }, scale.mac),
        h("td", { class: "num" }, fmtDateTime(scale.last_seen_at)),
        h("td", { class: "num" }, scale.rssi != null ? `${scale.rssi} dBm` : "—"),
      );
    }),
  );
}

function toggleMac(mac, include) {
  const macs = new Set(filterMacs());
  if (include) macs.add(mac);
  else macs.delete(mac);
  macFilter.value = [...macs].join("\n");
}

function renderRules(rules) {
  $("#alert-rules").replaceChildren(
    ...rules.map((rule) =>
      h(
        "div",
        { class: "rule", dataset: { rule: rule.code } },
        h(
          "label",
          { class: "checkbox rule-head" },
          h("input", { type: "checkbox", "data-role": "enabled", checked: rule.enabled }),
          rule.title,
        ),
        h(
          "div",
          { class: "form-grid" },
          rule.parameters.map((param) =>
            h(
              "label",
              {},
              `${param.label}${param.unit ? ` (${param.unit})` : ""}`,
              h("input", {
                type: "number",
                step: "any",
                min: "0",
                required: true,
                "data-param": param.key,
                value: rule.values[param.key],
              }),
            ),
          ),
        ),
      ),
    ),
  );
}

function collectRules() {
  const parameters = {};
  const disabled = [];
  document.querySelectorAll("[data-rule]").forEach((ruleBox) => {
    const code = ruleBox.dataset.rule;
    if (!ruleBox.querySelector('[data-role="enabled"]').checked) disabled.push(code);
    parameters[code] = Object.fromEntries(
      [...ruleBox.querySelectorAll("[data-param]")].map((input) => [input.dataset.param, Number(input.value)]),
    );
  });
  return { parameters, disabled };
}

async function save(event) {
  event.preventDefault();
  const errorBox = $("#settings-error");
  errorBox.hidden = true;
  const rules = collectRules();
  try {
    await api("/api/settings", {
      method: "PATCH",
      body: {
        mac_filter: filterMacs(),
        display_unit: $("#display-unit").value,
        match_tolerance_kg: Number($("#match-tolerance").value),
        goal_maintain_tolerance_kg: Number($("#maintain-tolerance").value),
        alert_parameters: rules.parameters,
        disabled_alert_rules: rules.disabled,
      },
    });
    await loadSettings();
    macFilter.value = state.settings.mac_filter.join("\n");
    toast("Ayarlar kaydedildi", { type: "success", timeout: 3000 });
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  }
}
