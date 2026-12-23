/* Shared by the existing native Settings worker and this HTTPS worker. Never
 * perform NAND I/O with the LVGL lock held; a concurrent request simply fails
 * busy, without queueing undisclosed later writes. */
#include <stdatomic.h>
static atomic_flag l618_model_writer=ATOMIC_FLAG_INIT;
static bool l618_claim_model(void) {
    return !atomic_flag_test_and_set_explicit(&l618_model_writer,memory_order_acquire);
}
static void l618_release_model(void) {
    atomic_flag_clear_explicit(&l618_model_writer,memory_order_release);
}
