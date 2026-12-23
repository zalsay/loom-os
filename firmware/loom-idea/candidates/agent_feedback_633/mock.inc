static atomic_bool w629_request,w629_manual_ok,w629_web_ready;
static atomic_uint w629_before_manual;
static void w629_page(bool active) { (void)active; }
#define w629_submit m575_connect
typedef struct {
    atomic_bool done;
    bool clear;
    const char *error,*note;
    char prompt[513], reply[3073];
} a627_job;
static unsigned sent;
static a627_job job;
static a627_job *a627_submit(const char *text,bool local,bool clear) {
    assert(local && !clear && !strcmp(text,"hi"));
    ++sent;
    job=(a627_job){.prompt="hi",.reply="Hello!"};
    return &job;
}
static void a627_detach(a627_job **j) { *j=NULL; }
static void a627_copy(char *out,size_t n,const char *text) { snprintf(out,n,"%s",text); }
#if !BEFORE
#include "feedback.inc"
#endif
