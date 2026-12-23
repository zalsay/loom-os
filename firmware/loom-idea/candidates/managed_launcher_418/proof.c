#include "proof.h"

bool loom418_expect(loom418_proof_t *p)
{
    if (p->stage != LOOM418_IDLE) return false;
    p->stage = LOOM418_EXPECTED;
    return true;
}

bool loom418_load(loom418_proof_t *p, const void *vm, bool expected_file, bool async_job)
{
    if (p->stage != LOOM418_EXPECTED || !vm || !expected_file || !async_job) return false;
    p->vm = vm;
    p->stage = LOOM418_LOADED;
    return true;
}

bool loom418_bind(loom418_proof_t *p, loom418_owner_t o)
{
    if (p->stage != LOOM418_LOADED || o.vm != p->vm ||
            !o.session || !o.display || !o.root || !o.generation) return false;
    p->owner = o;
    p->stage = LOOM418_RUNNING;
    return true;
}

bool loom418_running(const loom418_proof_t *p, loom418_owner_t o)
{
    const loom418_owner_t a = p->owner;
    return p->stage == LOOM418_RUNNING && a.vm == o.vm && a.session == o.session &&
           a.display == o.display && a.root == o.root && a.touch == o.touch &&
           a.generation == o.generation;
}

uint32_t loom418_enqueue(loom418_proof_t *p, loom418_owner_t o, const void *source,
                        bool click, bool owned_target)
{
    if (!click || !owned_target || !source || source != o.touch || !loom418_running(p, o) ||
            p->pending || p->touch_dispatched || p->next == UINT32_MAX) return 0;
    p->pending = ++p->next;
    return p->pending;
}

bool loom418_dispatch(loom418_proof_t *p, uint32_t t, loom418_owner_t o, bool callback_ok)
{
    if (!t || p->pending != t) return false;
    p->pending = 0; /* consume on every outcome; the next click needs a new ticket */
    if (!callback_ok || !loom418_running(p, o)) return false;
    p->touch_dispatched = true;
    return true;
}

void loom418_end(loom418_proof_t *p, const void *vm, const void *session, bool closing)
{
    if ((vm && p->vm == vm) || (session && p->owner.session == session) ||
            (closing && p->stage == LOOM418_LOADED && !p->owner.session) ||
            (closing && !vm && !session && p->stage != LOOM418_IDLE)) {
        p->stage = LOOM418_ENDED;
        p->pending = 0;
        p->touch_dispatched = false;
        p->vm = 0;
        p->owner = (loom418_owner_t){0};
    }
}
