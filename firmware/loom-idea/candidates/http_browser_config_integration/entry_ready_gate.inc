/* The public HTTP service can only read endpoint readiness. Publication comes
 * from the native owner's successful protected-listener startup, not from
 * HTTP input, setup status, a configured IP alone, or a client holding a key. */
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
static _Atomic uint32_t l620_active_https_addr;
static void l620_publish_https(uint32_t ip) {
    atomic_store_explicit(&l620_active_https_addr,ip,memory_order_release);
}
void loom_entry_https_invalidate(void) {
    l620_publish_https(0);
}
bool loom_entry_https_ready_for(uint32_t ip) {
    return ip && atomic_load_explicit(&l620_active_https_addr,memory_order_acquire)==ip;
}
