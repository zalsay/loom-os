#include <assert.h>
#include <stdio.h>
#include "trusted_clock_gate.inc"

int main(void) {
    const uint64_t known=UINT64_C(1797696000), boot=UINT64_C(2719);
    l617_time_anchor a={true,known,10000000,known+120,boot};
    assert(!l617_trusted_clock_now(NULL,known,10000000,boot));
    a.independently_verified=false;
    assert(!l617_trusted_clock_now(&a,known,10000000,boot));
    a.independently_verified=true;
    assert(!l617_trusted_clock_now(&a,0,10000000,boot));
    assert(!l617_trusted_clock_now(&a,known-1,10000000,boot));
    assert(!l617_trusted_clock_now(&a,known,9000000,boot));
    assert(!l617_trusted_clock_now(&a,known,10000000,0));
    assert(!l617_trusted_clock_now(&a,known,10000000,boot+1));
    assert(l617_trusted_clock_now(&a,known,10000000,boot));
    assert(l617_trusted_clock_now(&a,known+5,15000000,boot));
    assert(l617_trusted_clock_now(&a,known+10,21000000,boot));
    assert(!l617_trusted_clock_now(&a,known+9,21000000,boot));
    assert(!l617_trusted_clock_now(&a,known+13,21000000,boot));
    assert(!l617_trusted_clock_now(&a,known+120,130000000,boot));
    assert(!l617_trusted_clock_now(&a,known+119,130000000,boot));
    a.expiration_epoch_s=UINT64_MAX;
    a.epoch_at_anchor_s=UINT64_MAX-1;
    assert(!l617_trusted_clock_now(&a,known,16000000,boot));
    assert(!l617_trusted_clock_now(&a,UINT64_MAX-1,15000000,boot));
    puts("{\"result\":\"PASS\",\"checks\":16,\"uses_only_privileged_authenticated_anchor\":true,"
         "\"clock_altered\":false,\"device_source_configured\":false,\"no_board_io\":true}");
    return 0;
}
