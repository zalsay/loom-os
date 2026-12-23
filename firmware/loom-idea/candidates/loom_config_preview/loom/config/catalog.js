(function (root) {
  "use strict";

  // Documented choices only, never discovered from a device or network.
  const choices = {
    openai: {
      label: "OpenAI",
      models: {
        "gpt-5.6-sol": { label: "GPT-5.6 Sol", efforts: ["default", "none", "low", "medium", "high", "xhigh", "max"] },
        "gpt-5.4-mini": { label: "GPT-5.4 mini", efforts: ["default", "none", "low", "medium", "high", "xhigh"] },
      },
    },
    anthropic: {
      label: "Anthropic",
      models: {
        "claude-sonnet-4-6": { label: "Claude Sonnet 4.6", efforts: ["default", "low", "medium", "high"] },
        "claude-haiku-4-5": { label: "Claude Haiku 4.5", efforts: ["default"] },
      },
    },
    deepseek: {
      label: "DeepSeek",
      models: {
        "deepseek-flash": { label: "DeepSeek V4 Flash", efforts: ["default", "none", "low", "high", "max"] },
        "deepseek-v4-pro": { label: "DeepSeek V4 Pro", efforts: ["default", "none", "low", "high", "max"] },
      },
    },
  };
  const labels = Object.freeze({
    default: "供应商默认", none: "关闭", low: "低", medium: "中", high: "高", xhigh: "很高", max: "最高",
  });

  for (const provider of Object.values(choices)) {
    for (const model of Object.values(provider.models)) {
      Object.freeze(model.efforts);
      Object.freeze(model);
    }
    Object.freeze(provider.models);
    Object.freeze(provider);
  }
  Object.freeze(choices);

  function own(object, key) {
    return typeof key === "string" && Object.hasOwn(object, key) ? object[key] : null;
  }

  function selectModel(provider, model) {
    const entry = own(choices, provider);
    return entry ? own(entry.models, model) : null;
  }

  function draft(provider, model, effort) {
    const entry = own(choices, provider);
    if (!entry) throw new Error("未知供应商");
    const id = own(entry.models, model) ? model : Object.keys(entry.models)[0];
    const legal = entry.models[id].efforts;
    return Object.freeze({ provider, model: id, effort: legal.includes(effort) ? effort : "default" });
  }

  function newState() { return { profiles: Object.create(null), active: null }; }

  function clean(value) {
    const state = newState();
    if (!value || typeof value !== "object" || value.schema !== 1 || !Array.isArray(value.profiles)) return state;
    for (const item of value.profiles) {
      if (!item || typeof item !== "object") continue;
      const model = selectModel(item.provider, item.model);
      if (model && model.efforts.includes(item.effort)) {
        const entry = draft(item.provider, item.model, item.effort);
        state.profiles[entry.provider] = entry;
      }
    }
    if (own(state.profiles, value.active)) state.active = value.active;
    return state;
  }

  function snapshot(state) {
    return { schema: 1, active: state.active, profiles: Object.values(state.profiles) };
  }

  function save(state, next) {
    const model = selectModel(next.provider, next.model);
    if (!model || !model.efforts.includes(next.effort)) throw new Error("模型或思考深度不适用");
    const value = draft(next.provider, next.model, next.effort);
    return Object.assign(newState(), {
      active: value.provider,
      profiles: Object.assign(Object.create(null), state.profiles, { [value.provider]: value }),
    });
  }

  const api = Object.freeze({ choices, labels, selectModel, draft, newState, clean, snapshot, save });
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.LoomModelPreview = api;
})(globalThis);
