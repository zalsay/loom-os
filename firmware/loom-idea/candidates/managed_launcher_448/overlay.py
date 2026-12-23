"""Join guarded Launcher callbacks to the native trial, for simulation only."""


def edit(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"448 anchor drift: {old[:80]!r}")
    return src.replace(old, new, 1)


def header(src):
    src = edit(src, "uint32_t ticket, uint32_t *generation);",
               "uint32_t ticket, uint32_t *generation, loom431_work_t *simulation);")
    return edit(src, "bool success, const void *task);",
                """bool success, const void *task);
bool loom448_owner_complete(loom418_owner_t owner, uint32_t ticket, const void *task,
                            uint64_t now, loom431_work_t *simulation);
loom431_stage_t loom448_finish_simulation(loom431_work_t simulation);""")


def event(src):
    src = edit(src, "    uint32_t generation = 0;",
               "    uint32_t generation = 0;\n    loom431_work_t simulation = {0};")
    src = edit(src, "t, &generation);", "t, &generation, &simulation);")
    return edit(src, "    if (locked) lua_lvgl_unlock();",
                """    if (locked) lua_lvgl_unlock();
    if (simulation.epoch.boot) (void)loom448_finish_simulation(simulation);""")


def guard(src):
    src = edit(src, "    uint32_t ticket;\n",
               "    uint32_t ticket;\n    uint64_t now_ms;\n    loom431_work_t *simulation;\n")
    src = edit(src, "return loom441_owner_complete(request->owner, request->ticket, true, request->task);",
               """return loom448_owner_complete(request->owner, request->ticket, request->task,
                                  request->now_ms, request->simulation);""")
    src = edit(src, "uint32_t ticket, uint32_t *generation)",
               "uint32_t ticket, uint32_t *generation, loom431_work_t *simulation)")
    src = edit(src, "!ticket || !generation ||", "!ticket || !generation || !simulation ||")
    return edit(src, "                .ticket = ticket,",
                """                .ticket = ticket,
                .now_ms = (uint64_t)now / 1000,
                .simulation = simulation,""")


def wiring(src):
    src = edit(src, "const uint32_t ticket = loom431_touch(&trial, owner, source, true, true);",
               """/* An early click still reaches Lua, but cannot spend the one-shot
     * witness before the first frame is on the panel. */
    const uint32_t ticket = trial.frame.phase == LOOM416_COMPLETE ?
                            loom431_touch(&trial, owner, source, true, true) : 0;""")
    return edit(src, "void loom432_lease_end(", """/* Called under the live LVGL, handoff and presenter guards. Record the
 * successful callback, confirm, and claim under one owner lock. */
bool loom448_owner_complete(loom418_owner_t owner, uint32_t ticket, const void *task,
                            uint64_t now, loom431_work_t *simulation)
{
    *simulation = (loom431_work_t){0};
    portENTER_CRITICAL(&owner_lock);
    const bool dispatched = task && task == worker && owner.vm == loaded_vm &&
                            loom431_callback_done(&trial, trial.job, owner, ticket, true);
    if (dispatched) {
        const loom_launcher_epoch_t epoch = {boot, trial.job.generation, owner.generation};
        if (loom431_confirm(&trial, epoch, trial.job, owner, now) == LOOM_HEALTH_OK)
            (void)loom431_claim(&trial, trial.job, owner, now, simulation);
    }
    portEXIT_CRITICAL(&owner_lock);
    return dispatched;
}

/* Invoke only after releasing LVGL, handoff, presenter and owner locks.
 * No durable write, Iris announcement or externally accepted health state. */
loom431_stage_t loom448_finish_simulation(loom431_work_t simulation)
{
    portENTER_CRITICAL(&owner_lock);
    (void)loom431_finish(&trial, simulation, true);
    const loom431_stage_t stage = loom431_observe(&trial);
    portEXIT_CRITICAL(&owner_lock);
    return stage;
}

void loom432_lease_end(""")
