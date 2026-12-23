-- Agent ABI 1. The host exposes only two synchronous Claw operations.
-- No standard libraries, file handles, model credentials or shared Launcher VM.
local model, replay, screen = ...
local skill = "@SKILL_ID@"
local document = [====[@DOCUMENT@]====]
local catalog = [====[[
  {"type":"function","function":{"name":"loom_status",
   "description":"Read uptime, Wi-Fi connectivity and available RAM",
   "parameters":{"type":"object","properties":{},"additionalProperties":false}}},
  {"type":"function","function":{"name":"loom_storage",
   "description":"Read current firmware slot and flash partition capacities in bytes",
   "parameters":{"type":"object","properties":{},"additionalProperties":false}}},
  @SKILL_TOOL@
]]====]
local prompt = "You are Loom on ESP-Mosaico. Use tools for live device facts. " ..
    "Never claim an action you cannot perform. Never request keys or passwords. " ..
    "Before answering Loom App development, review, debugging, packaging or standards " ..
    "questions in any language, call load_skill once with name " .. skill .. " and follow it. " ..
    "For other requests skip this skill. Give compact complete files when asked for code. " ..
    "Otherwise use short plain text."
if screen then prompt = prompt .. " For the local screen use concise ASCII English." end

-- The host retains the transcript (including provider-specific reasoning fields).
-- Decide when to infer, execute tools, continue, or accept the final answer here.
for round = 1, 4 do
    local calls = model(prompt, catalog)
    if calls == 0 then return true end
    if round == 4 then break end
    replay(skill, document)
end
return false
