#include "loom_owner.h"

static int authorized(const loom_owner_t *o, uintptr_t actor)
{
    return o && actor && o->owner_token == actor ? LOOM_OK : LOOM_INVALID;
}

static bool valid_result(int result)
{
    return result >= LOOM_OK && result <= LOOM_DUPLICATE;
}

static bool valid_budget(uint64_t now, uint32_t budget)
{
    return budget && budget <= LOOM_OWNER_MAX_BUDGET_MS &&
           now <= UINT64_MAX - budget;
}

static int needs_cleanup(loom_owner_t *o, int result)
{
    o->state = LOOM_OWNER_NEEDS_CLEANUP;
    o->observed_caps = 0;
    o->expires_ms = 0;
    o->result = result;
    return result;
}

/* Call only for a live operation or READY. A boundary receipt is late. */
static int check_time(loom_owner_t *o, uint64_t now)
{
    if (now < o->last_ms) return needs_cleanup(o, LOOM_FAILED);
    o->last_ms = now;
    if (o->state != LOOM_OWNER_READY && now >= o->expires_ms)
        return needs_cleanup(o, LOOM_EXPIRED);
    return LOOM_OK;
}

int loom_owner_bind(loom_owner_t *o, uintptr_t token)
{
    if (!o || !token) return LOOM_INVALID;
    if (o->owner_token || o->state != LOOM_OWNER_UNBOUND || o->init_attempted ||
        o->probe_attempted || o->expires_ms || o->last_ms || o->observed_caps ||
        o->result || o->cleanup_result) return LOOM_DUPLICATE;
    o->owner_token = token;
    o->state = LOOM_OWNER_IDLE;
    return LOOM_OK;
}

int loom_owner_begin_init(loom_owner_t *o, uintptr_t actor,
                          uint64_t now, uint32_t budget)
{
    if (authorized(o, actor) != LOOM_OK) return LOOM_INVALID;
    if (o->state == LOOM_OWNER_INITIALIZING) return LOOM_BUSY;
    if (o->init_attempted) return LOOM_DUPLICATE;
    if (o->state != LOOM_OWNER_IDLE) return LOOM_NOT_READY;
    if (!valid_budget(now, budget)) return LOOM_INVALID;
    o->init_attempted = true; /* consume before an external adapter does work */
    o->last_ms = now;
    o->expires_ms = now + budget;
    o->state = LOOM_OWNER_INITIALIZING;
    return LOOM_OK;
}

int loom_owner_finish_init(loom_owner_t *o, uintptr_t actor,
                           uint64_t now, int result, uint32_t caps)
{
    if (authorized(o, actor) != LOOM_OK || !valid_result(result)) return LOOM_INVALID;
    if (o->state != LOOM_OWNER_INITIALIZING) return LOOM_NOT_READY;
    int timed = check_time(o, now);
    if (timed != LOOM_OK) return timed;
    if (result != LOOM_OK) return needs_cleanup(o, result);
    if (caps != LOOM_OWNER_DISPLAY_TOUCH) return needs_cleanup(o, LOOM_UNSUPPORTED);
    o->observed_caps = caps;
    o->expires_ms = 0;
    o->state = LOOM_OWNER_READY;
    o->result = LOOM_OK;
    return LOOM_OK;
}

int loom_owner_begin_probe(loom_owner_t *o, uintptr_t actor, uint16_t test_id,
                           uint64_t now, uint32_t budget)
{
    if (authorized(o, actor) != LOOM_OK) return LOOM_INVALID;
    if (o->state == LOOM_OWNER_PROBING) return LOOM_BUSY;
    if (o->state != LOOM_OWNER_READY) return LOOM_NOT_READY;
    if (o->probe_attempted) return LOOM_DUPLICATE;
    if (test_id != LOOM_TEST_UI_TOUCH_READY) return LOOM_UNSUPPORTED;
    if (!valid_budget(now, budget)) return LOOM_INVALID;
    int timed = check_time(o, now);
    if (timed != LOOM_OK) return timed;
    o->probe_attempted = true;
    o->last_ms = now;
    o->expires_ms = now + budget;
    o->state = LOOM_OWNER_PROBING;
    return LOOM_OK;
}

int loom_owner_finish_probe(loom_owner_t *o, uintptr_t actor,
                            uint64_t now, int result)
{
    if (authorized(o, actor) != LOOM_OK || !valid_result(result)) return LOOM_INVALID;
    if (o->state != LOOM_OWNER_PROBING) return LOOM_NOT_READY;
    int timed = check_time(o, now);
    if (timed != LOOM_OK) return timed;
    if (result != LOOM_OK) return needs_cleanup(o, result);
    o->state = LOOM_OWNER_READY;
    o->expires_ms = 0;
    o->result = LOOM_OK;
    return LOOM_OK;
}

int loom_owner_poll(loom_owner_t *o, uintptr_t actor, uint64_t now)
{
    if (authorized(o, actor) != LOOM_OK) return LOOM_INVALID;
    if (o->state != LOOM_OWNER_INITIALIZING && o->state != LOOM_OWNER_PROBING &&
        o->state != LOOM_OWNER_READY) return LOOM_NOT_READY;
    return check_time(o, now);
}

int loom_owner_begin_cleanup(loom_owner_t *o, uintptr_t actor, bool quiesced)
{
    if (authorized(o, actor) != LOOM_OK) return LOOM_INVALID;
    if (o->state != LOOM_OWNER_READY && o->state != LOOM_OWNER_NEEDS_CLEANUP)
        return LOOM_NOT_READY;
    if (!quiesced) return LOOM_BUSY;
    o->observed_caps = 0;
    o->expires_ms = 0;
    o->state = LOOM_OWNER_CLEANING;
    return LOOM_OK;
}

int loom_owner_finish_cleanup(loom_owner_t *o, uintptr_t actor, int result)
{
    if (authorized(o, actor) != LOOM_OK || !valid_result(result)) return LOOM_INVALID;
    if (o->state != LOOM_OWNER_CLEANING) return LOOM_NOT_READY;
    o->cleanup_result = result; /* preserve the original init/probe result */
    o->state = result == LOOM_OK ? LOOM_OWNER_CLOSED : LOOM_OWNER_QUARANTINED;
    return result;
}

uint32_t loom_owner_capabilities(const loom_owner_t *o)
{
    return o && (o->state == LOOM_OWNER_READY || o->state == LOOM_OWNER_PROBING) ?
           o->observed_caps & LOOM_OWNER_DISPLAY_TOUCH : 0;
}

bool loom_owner_runtime_verified(const loom_owner_t *o)
{
    (void)o;
    return false;
}
