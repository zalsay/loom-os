#include "commit_policy.h"

static bool readable(loom450_key_t key)
{
    return key.state == LOOM450_ABSENT || key.state == LOOM450_PRESENT;
}

static bool allowed(loom450_key_t key)
{
    return key.state == LOOM450_ABSENT ||
           (key.state == LOOM450_PRESENT && (key.value == 0 || key.value == LOOM450_MAIN_APP_ADDR));
}

loom450_observation_t loom450_observe(loom450_snapshot_t s)
{
    if (!s.expected_image || s.running_addr != LOOM450_MAIN_APP_ADDR ||
            s.boot_addr != s.running_addr || s.ota == LOOM450_OTA_OTHER)
        return LOOM450_CONFLICT;
    if (!readable(s.last_good) || !readable(s.target) ||
            !s.active_sequence || s.active_sequence == UINT32_MAX ||
            (s.ota != LOOM450_OTA_PENDING && s.ota != LOOM450_OTA_VALID))
        return LOOM450_OBSERVATION_UNKNOWN;
    if (!allowed(s.last_good) || !allowed(s.target))
        return LOOM450_CONFLICT;
    if (s.ota == LOOM450_OTA_PENDING) return LOOM450_PENDING;
    return s.last_good.state == LOOM450_PRESENT && s.last_good.value == s.running_addr &&
           s.target.state == LOOM450_PRESENT && s.target.value == 0
           ? LOOM450_CONSISTENT : LOOM450_REPAIR_NEEDED;
}

loom450_action_t loom450_plan(loom450_snapshot_t s, loom450_action_t requested)
{
    const loom450_observation_t observation = loom450_observe(s);
    if (requested == LOOM450_CONFIRM_ONCE && observation == LOOM450_PENDING)
        return LOOM450_CONFIRM_ONCE;
    if (requested == LOOM450_REPAIR_METADATA && observation == LOOM450_REPAIR_NEEDED)
        return LOOM450_REPAIR_METADATA;
    return LOOM450_NONE;
}

loom450_result_t loom450_result(loom450_action_t attempted, bool api_ok,
                               loom450_snapshot_t before, loom450_snapshot_t after)
{
    if (attempted == LOOM450_NONE || loom450_plan(before, attempted) != attempted ||
            before.active_sequence != after.active_sequence ||
            (attempted == LOOM450_REPAIR_METADATA && after.ota != LOOM450_OTA_VALID))
        return LOOM450_WRITE_UNVERIFIED;
    switch (loom450_observe(after)) {
    case LOOM450_REPAIR_NEEDED:
        return LOOM450_PARTIAL_COMMIT;
    case LOOM450_CONSISTENT:
        return api_ok ? LOOM450_WRITE_VERIFIED : LOOM450_WRITE_FAILED;
    case LOOM450_PENDING:
        return api_ok ? LOOM450_WRITE_UNVERIFIED : LOOM450_WRITE_FAILED;
    default:
        return LOOM450_WRITE_UNVERIFIED;
    }
}
