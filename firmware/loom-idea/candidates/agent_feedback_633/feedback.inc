/* One worker owns this slot, including while a cancelled request winds down.
 * The USB reader gets counters only, never request or provider data. */
enum {
    F633_PROFILE=1, F633_PACKAGE, F633_MODEL, F633_TOOLS, F633_SAVE,
    F633_OK, F633_FAILED, F633_CANCELLED, F633_NETWORK, F633_CONFIG,
    F633_MODULE_ERROR, F633_TIMEOUT, F633_RESPONSE
};
static atomic_uint f633_status;
uint32_t loom633_agent_status(void) { return atomic_load(&f633_status); }
static void f633_begin(void) {
    uint32_t serial=(loom633_agent_status()>>16)+1;
    atomic_store(&f633_status,(serial<<16)|F633_PROFILE);
}
static void f633_step(unsigned phase) {
    uint32_t old=loom633_agent_status();
    atomic_store(&f633_status,(old&0xffffff00u)|phase);
}
static void f633_http(unsigned code) {
    uint32_t old=loom633_agent_status();
    atomic_store(&f633_status,(old&0xffff00ffu)|((code/100u&255u)<<8));
}
static const char *f633_failure(const char *error) {
    /* Fixed status categories only: raw provider errors can include secrets. */
    if(!error) return "No usable model reply.";
    if(!strncmp(error,"HTTP 401",8) || !strncmp(error,"HTTP 403",8))
        return "Access denied. Check API key and model access.";
    if(!strncmp(error,"HTTP 429",8)) return "Rate or quota limit. Try later.";
    if(!strncmp(error,"HTTP 404",8)) return "Check API address and model name.";
    if(!strncmp(error,"HTTP 4",6)) return "Model rejected the request. Check AI Model settings.";
    if(!strncmp(error,"HTTP 5",6)) return "Model service unavailable. Try later.";
    if(!strncmp(error,"HTTP request failed:",20)) return "Connection failed. Check network and API address.";
    return "Could not read the model reply.";
}
