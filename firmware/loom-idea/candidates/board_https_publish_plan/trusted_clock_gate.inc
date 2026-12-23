/* Checks the local wall clock against an already authenticated time anchor
 * from the board's separately authorized commissioning/time owner. No clock
 * setting, networking, certificate trust, or acceptance of browser input. */
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool independently_verified;  /* Only the privileged time owner produces it. */
    uint64_t epoch_at_anchor_s;
    uint64_t monotonic_at_anchor_us;
    uint64_t expiration_epoch_s;
    uint64_t same_boot_marker;
} l617_time_anchor;

static bool l617_trusted_clock_now(const l617_time_anchor *a,uint64_t wall_s,
                                   uint64_t monotonic_us,uint64_t this_boot_marker) {
    if(!a || !a->independently_verified || !this_boot_marker || !a->same_boot_marker ||
       a->same_boot_marker!=this_boot_marker || monotonic_us<a->monotonic_at_anchor_us ||
       a->epoch_at_anchor_s<UINT64_C(1577836800) || a->expiration_epoch_s<=a->epoch_at_anchor_s ||
       wall_s<a->epoch_at_anchor_s || wall_s>=a->expiration_epoch_s) return false;
    const uint64_t elapsed=(monotonic_us-a->monotonic_at_anchor_us)/UINT64_C(1000000);
    if(elapsed>=a->expiration_epoch_s-a->epoch_at_anchor_s) return false;
    const uint64_t expected=a->epoch_at_anchor_s+elapsed;
    const uint64_t drift=wall_s>expected ? wall_s-expected : expected-wall_s;
    /* One second is the natural fractional rounding difference for time_t;
       never continue after expiration or substitute the estimate for X.509. */
    return drift<=1;
}
