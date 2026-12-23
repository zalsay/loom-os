/* Call only after TLS, fixed route, source and authorized cookie passed. */
static l616_commit_result l618_serial_commit(const char *bytes,size_t n) {
    if(!l618_claim_model()) return L616_STORAGE_UNAVAILABLE;
    const l616_commit_result result=loom_form_submit(bytes,n);
    l618_release_model();
    return result;
}
