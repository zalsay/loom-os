(function () {
  "use strict";

  const app = globalThis.LoomModelPreview;
  const byId = (id) => document.getElementById(id);
  const provider = byId("provider");
  const model = byId("model");
  const effort = byId("effort");
  const hint = byId("effort-hint");
  const status = byId("save-result");
  const form = byId("editor");
  const profiles = byId("profiles");
  const storageKey = "loom-model-config-offline-preview-v1";
  let storage;
  let saved = app.newState();

  function noteStorage() {
    byId("storage-hint").textContent = storage
      ? "模拟配置仅保留在当前标签页。"
      : "此浏览器未启用标签页存储，刷新预览时会清空。";
  }

  try {
    storage = globalThis.sessionStorage;
    const raw = storage.getItem(storageKey);
    if (raw) saved = app.clean(JSON.parse(raw));
  } catch {
    storage = null;
  }
  noteStorage();

  function options(control, pairs, value) {
    control.replaceChildren();
    for (const [id, text] of pairs) control.add(new Option(text, id, false, id === value));
    control.value = value;
  }

  function show(value) {
    const entry = app.choices[value.provider];
    const target = app.selectModel(value.provider, value.model);
    provider.value = value.provider;
    options(model, Object.entries(entry.models).map(([key, item]) => [key, item.label]), value.model);
    options(effort, target.efforts.map((key) => [key, app.labels[key]]), value.effort);
    effort.disabled = target.efforts.length === 1;
    hint.textContent = effort.disabled
      ? "此模型在本页不提供可调档位，按供应商默认处理。"
      : "仅显示此模型实际支持的档位；选择默认不会额外指定深度。";
    byId("draft-model").textContent = target.label;
    byId("draft-effort").textContent = app.labels[value.effort];
  }

  function renderProfiles() {
    const values = Object.values(saved.profiles);
    byId("empty").hidden = values.length > 0;
    byId("count").textContent = String(values.length);
    profiles.replaceChildren();
    for (const row of values) {
      const li = document.createElement("li");
      const info = document.createElement("div");
      const name = document.createElement("strong");
      const summary = document.createElement("p");
      const edit = document.createElement("button");
      name.textContent = app.choices[row.provider].label;
      if (row.provider === saved.active) {
        const active = document.createElement("span");
        active.className = "current";
        active.textContent = "当前选择";
        name.append(active);
      }
      summary.textContent = app.selectModel(row.provider, row.model).label + " · 思考深度：" + app.labels[row.effort];
      edit.type = "button";
      edit.textContent = "编辑";
      edit.className = "edit";
      edit.setAttribute("aria-label", "编辑 " + app.choices[row.provider].label);
      edit.addEventListener("click", () => {
        show(row);
        status.textContent = "修改后请保存。";
        provider.focus();
      });
      info.append(name, summary);
      li.append(info, edit);
      profiles.append(li);
    }
  }

  const first = saved.profiles[saved.active] || app.draft("openai");
  options(provider, Object.entries(app.choices).map(([id, v]) => [id, v.label]), first.provider);
  provider.disabled = false;
  model.disabled = false;
  byId("save").disabled = false;
  if (saved.active) status.textContent = "已保存 " + app.choices[saved.active].label + "（模拟）。";
  show(first);
  renderProfiles();

  provider.addEventListener("change", () => {
    show(saved.profiles[provider.value] || app.draft(provider.value));
    status.textContent = "当前选择尚未保存。";
  });
  model.addEventListener("change", () => {
    show(app.draft(provider.value, model.value, effort.value));
    status.textContent = "当前选择尚未保存。";
  });
  effort.addEventListener("change", () => {
    show(app.draft(provider.value, model.value, effort.value));
    status.textContent = "当前选择尚未保存。";
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    try {
      saved = app.save(saved, { provider: provider.value, model: model.value, effort: effort.value });
    } catch {
      status.textContent = "此模型和档位不兼容，未保存。";
      return;
    }
    if (storage) {
      try { storage.setItem(storageKey, JSON.stringify(app.snapshot(saved))); }
      catch {
        storage = null;
        noteStorage();
      }
    }
    renderProfiles();
    status.textContent = "已保存 " + app.choices[provider.value].label + "（模拟）。";
    status.classList.remove("saved-feedback");
    void status.offsetWidth;
    status.classList.add("saved-feedback");
  });
})();
