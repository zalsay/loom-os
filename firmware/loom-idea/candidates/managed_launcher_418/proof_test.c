#include "proof.h"
#include <assert.h>
#include <stdio.h>

static int vm, session, display, root, touch, other;
static const loom418_owner_t owner = {&vm, &session, &display, &root, &touch, 7};

static loom418_proof_t loaded(void)
{
    loom418_proof_t p = {0};
    assert(loom418_expect(&p));
    assert(loom418_load(&p, &vm, true, true));
    return p;
}

static loom418_proof_t running(void)
{
    loom418_proof_t p = loaded();
    assert(loom418_bind(&p, owner));
    return p;
}

int main(void)
{
    loom418_proof_t p = {0};
    assert(!loom418_load(&p, &vm, true, true));
    assert(loom418_expect(&p) && !loom418_expect(&p));
    assert(!loom418_bind(&p, owner));
    puts("PASS submission alone is not a running Lua job");

    assert(!loom418_load(&p, &vm, false, true));
    assert(!loom418_load(&p, &vm, true, false));
    assert(!loom418_load(&p, NULL, true, true));
    assert(loom418_load(&p, &vm, true, true));
    assert(!loom418_load(&p, &other, true, true));
    assert(!loom418_running(&p, owner));
    puts("PASS only expected async file completion captures the VM");

    for (int i = 0; i < 5; ++i) {
        loom418_owner_t bad = owner;
        switch (i) {
        case 0: bad.vm = &other; break;
        case 1: bad.session = NULL; break;
        case 2: bad.display = NULL; break;
        case 3: bad.root = NULL; break;
        case 4: bad.generation = 0; break;
        }
        assert(!loom418_bind(&p, bad));
    }
    assert(loom418_bind(&p, owner) && loom418_running(&p, owner));
    assert(!loom418_bind(&p, owner));
    puts("PASS fixed VM needs a live session display root and generation");

    assert(!loom418_enqueue(&p, owner, NULL, true, true));
    assert(!loom418_enqueue(&p, owner, &other, true, true));
    assert(!loom418_enqueue(&p, owner, &touch, false, true));
    assert(!loom418_enqueue(&p, owner, &touch, true, false));
    assert(!loom418_dispatch(&p, 1, owner, true));
    uint32_t t = loom418_enqueue(&p, owner, &touch, true, true);
    assert(t && !p.touch_dispatched);
    assert(!loom418_enqueue(&p, owner, &touch, true, true));
    puts("PASS wrong source and non-click rejected; enqueue/coalescing is not dispatch");

    assert(!loom418_dispatch(&p, t, owner, false));
    const uint32_t t2 = loom418_enqueue(&p, owner, &touch, true, true);
    assert(t2 > t && !loom418_dispatch(&p, t, owner, true));
    assert(loom418_dispatch(&p, t2, owner, true) && p.touch_dispatched);
    assert(!loom418_dispatch(&p, t2, owner, true));
    assert(!loom418_enqueue(&p, owner, &touch, true, true));
    puts("PASS failed callback consumes ticket and successful receipt cannot be replayed");

    for (int i = 0; i < 6; ++i) {
        p = running();
        t = loom418_enqueue(&p, owner, &touch, true, true);
        loom418_owner_t wrong = owner;
        switch (i) {
        case 0: wrong.vm = &other; break;
        case 1: wrong.session = &other; break;
        case 2: wrong.display = &other; break;
        case 3: wrong.root = &other; break;
        case 4: wrong.touch = &other; break;
        case 5: ++wrong.generation; break; /* exact same pointers reused */
        }
        assert(!loom418_running(&p, wrong) && !loom418_dispatch(&p, t, wrong, true));
        assert(!p.touch_dispatched);
    }
    puts("PASS all six identity fields rechecked after callback");

    for (int i = 0; i < 3; ++i) {
        p = running();
        t = loom418_enqueue(&p, owner, &touch, true, true);
        loom418_end(&p, &other, &other, false);
        assert(loom418_running(&p, owner));
        if (i == 0) loom418_end(&p, &vm, NULL, false);
        if (i == 1) loom418_end(&p, NULL, &session, false);
        if (i == 2) loom418_end(&p, NULL, &session, true);
        assert(t && !loom418_dispatch(&p, t, owner, true));
        assert(!loom418_running(&p, owner) && !loom418_expect(&p));
    }
    puts("PASS VM exit, lease drop and close invalidate queued proof without rearm");

    p = loaded();
    loom418_end(&p, NULL, &session, true);
    assert(!loom418_bind(&p, owner));
    p = (loom418_proof_t){0};
    assert(loom418_expect(&p));
    loom418_end(&p, NULL, NULL, true);
    assert(!loom418_load(&p, &vm, true, true));
    puts("PASS early exit and submission failure block later evidence");

    p = running();
    p.next = UINT32_MAX - 1;
    t = loom418_enqueue(&p, owner, &touch, true, true);
    assert(t == UINT32_MAX && !loom418_dispatch(&p, t, owner, false));
    assert(!loom418_enqueue(&p, owner, &touch, true, true));
    puts("PASS ticket exhaustion never wraps");
    return 0;
}
