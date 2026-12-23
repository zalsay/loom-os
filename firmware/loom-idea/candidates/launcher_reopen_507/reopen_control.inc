/* Called only from the existing app_main owner, never from Iris or LVGL. */
bool loom507_claim_open(bool local_click)
{
    portENTER_CRITICAL(&loom506_lock);
    const bool home = loom506.view == LOOM506_IDEA_HOME;
    portEXIT_CRITICAL(&loom506_lock);
    if (!home) return false;

    /* Preserve the USB session/TTL/view checks and consume at most once.
     * Do not erase a USB intent if it arrived concurrently with a click. */
    const unsigned action = loom506_take();
    portENTER_CRITICAL(&loom506_lock);
    const bool available = loom506.view == LOOM506_IDEA_HOME &&
        (action == LOOM507_REOPEN ||
         (local_click && !loom506_active() && loom506.revision <= UINT32_MAX - 2));
    if (available) loom506_set_view(LOOM507_OPENING);
    portEXIT_CRITICAL(&loom506_lock);
    return available;
}
