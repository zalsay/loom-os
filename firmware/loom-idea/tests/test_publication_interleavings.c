#define _POSIX_C_SOURCE 200809L
#include "publication_test_hooks.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

static struct {
    pthread_mutex_t mutex;
    pthread_cond_t cond;
    const loom_display_publication_t *target;
    publication_test_point_t point;
    bool armed, reached, released;
    unsigned hits;
} gate={.mutex=PTHREAD_MUTEX_INITIALIZER,.cond=PTHREAD_COND_INITIALIZER};

static struct timespec deadline(void)
{
    struct timespec end;
    assert(clock_gettime(CLOCK_REALTIME,&end)==0);
    end.tv_sec+=5;
    return end;
}
void loom_pub_test_hook(publication_test_point_t point, const loom_display_publication_t *p)
{
    assert(!pthread_mutex_lock(&gate.mutex));
    if (gate.armed && gate.target==p && gate.point==point && !gate.reached) {
        gate.reached=true; gate.hits++;
        assert(!pthread_cond_broadcast(&gate.cond));
        struct timespec end=deadline();
        while (!gate.released) assert(!pthread_cond_timedwait(&gate.cond,&gate.mutex,&end));
    }
    assert(!pthread_mutex_unlock(&gate.mutex));
}
static void arm(loom_display_publication_t *p,publication_test_point_t point)
{
    assert(!pthread_mutex_lock(&gate.mutex));
    gate.target=p;gate.point=point;gate.armed=true;gate.reached=false;gate.released=false;gate.hits=0;
    assert(!pthread_mutex_unlock(&gate.mutex));
}
static void await_gate(void)
{
    assert(!pthread_mutex_lock(&gate.mutex));
    struct timespec end=deadline();
    while (!gate.reached) assert(!pthread_cond_timedwait(&gate.cond,&gate.mutex,&end));
    assert(gate.hits==1 && !gate.released);
    assert(!pthread_mutex_unlock(&gate.mutex));
}
static void release_gate(void)
{
    assert(!pthread_mutex_lock(&gate.mutex));
    assert(gate.reached && gate.hits==1);
    gate.released=true;
    assert(!pthread_cond_broadcast(&gate.cond));
    assert(!pthread_mutex_unlock(&gate.mutex));
}
static void disarm(void)
{
    assert(!pthread_mutex_lock(&gate.mutex));
    assert(gate.reached && gate.released && gate.hits==1);
    gate.armed=false;
    assert(!pthread_mutex_unlock(&gate.mutex));
}
static loom_pub_state_t state(unsigned n)
{
    return (loom_pub_state_t){.producer=n*16u,.generation=n,.phase=LOOM_PUB_ACTIVE,
        .operation_error=-(int)n,.cleanup_error=(int)n+1,.restore_error=-(int)n-2,
        .cleanup_step=n^0x55u,.flags=n^0xaau};
}
static loom_pub_view_t sentinel(void)
{
    return (loom_pub_view_t){.state=state(99),.version=0xcafeu,.terminal=true};
}
static void same_state(const loom_pub_state_t *a,const loom_pub_state_t *b)
{
    assert(a->producer==b->producer && a->generation==b->generation && a->phase==b->phase);
    assert(a->operation_error==b->operation_error && a->cleanup_error==b->cleanup_error);
    assert(a->restore_error==b->restore_error && a->cleanup_step==b->cleanup_step && a->flags==b->flags);
}
static void unchanged(const loom_pub_view_t *v)
{
    loom_pub_view_t s=sentinel();same_state(&v->state,&s.state);
    assert(v->version==s.version && v->terminal==s.terminal);
}
static void snapshot(loom_display_publication_t *p,unsigned n,uint32_t version,bool terminal)
{
    loom_pub_view_t v;loom_pub_state_t s=state(n);
    assert(loom_pub_read(p,&v)==LOOM_PUB_OK);same_state(&v.state,&s);
    assert(v.version==version && v.terminal==terminal);
}
typedef struct {
    loom_display_publication_t *p;
    bool reading;
    loom_pub_state_t input;
    loom_pub_view_t output;
    loom_pub_result_t result;
} job_t;
static void *execute(void *arg)
{
    job_t *j=arg;
    j->result=j->reading ? loom_pub_read(j->p,&j->output) : loom_pub_publish(j->p,&j->input);
    return NULL;
}

int main(int argc,char **argv)
{
    assert(argc==2);const char *name=argv[1];
    bool read_first=!strcmp(name,"reader_version_change");
    bool read_payload=!strcmp(name,"reader_payload_change");
    bool stale=!strcmp(name,"reader_close_after_latch");
    bool odd_read=!strcmp(name,"writer_odd_read");
    bool payload_close=!strcmp(name,"writer_payload_close");
    bool even_close=!strcmp(name,"writer_even_close");
    bool collision=!strcmp(name,"writer_collision");
    assert(read_first||read_payload||stale||odd_read||payload_close||even_close||collision);
    bool reading=read_first||read_payload||stale;
    publication_test_point_t point=read_first ? PUB_HOOK_READER_FIRST :
        ((read_payload||stale) ? PUB_HOOK_READER_PAYLOAD :
        (payload_close ? PUB_HOOK_WRITER_PAYLOAD : (even_close ? PUB_HOOK_WRITER_EVEN : PUB_HOOK_WRITER_ODD)));
    loom_display_publication_t p;assert(loom_pub_init(&p));
    loom_pub_state_t one=state(1),two=state(2);
    if (reading) assert(loom_pub_publish(&p,&one)==LOOM_PUB_OK);
    arm(&p,point);
    job_t job={.p=&p,.reading=reading,.input=one,.output=sentinel(),.result=LOOM_PUB_INVALID};
    pthread_t worker;assert(!pthread_create(&worker,NULL,execute,&job));await_gate();
    unsigned busy=0,closed=0,stale_views=0;
    loom_pub_view_t v=sentinel();
    if (odd_read||payload_close) {
        assert(loom_pub_read(&p,&v)==LOOM_PUB_BUSY);busy++;unchanged(&v);
        assert(!loom_pub_validate(&p,16,1));
    }
    if (payload_close||even_close) {
        if (even_close) {
            snapshot(&p,1,2,false);assert(loom_pub_validate(&p,16,1));
        }
        loom_pub_close(&p);assert(!loom_pub_validate(&p,16,1));
    } else if (read_first||read_payload) {
        assert(loom_pub_publish(&p,&two)==LOOM_PUB_OK);
    } else if (collision) {
        assert(loom_pub_publish(&p,&two)==LOOM_PUB_BUSY);busy++;
    } else if (stale) loom_pub_close(&p);
    release_gate();assert(!pthread_join(worker,NULL));disarm();
    if (payload_close||even_close) {
        assert(job.result==LOOM_PUB_CLOSED);closed++;
        snapshot(&p,1,2,true);
        assert(loom_pub_publish(&p,&two)==LOOM_PUB_CLOSED);closed++;
        assert(!loom_pub_validate(&p,16,1));
    } else if (read_first||read_payload) {
        assert(job.result==LOOM_PUB_BUSY);busy++;unchanged(&job.output);
        snapshot(&p,2,4,false);
    } else if (stale) {
        assert(job.result==LOOM_PUB_OK && !job.output.terminal && job.output.version==2);
        same_state(&job.output.state,&one);stale_views++;
        snapshot(&p,1,2,true);assert(!loom_pub_validate(&p,16,1));
    } else {
        assert(job.result==LOOM_PUB_OK);snapshot(&p,1,2,false);
        assert(loom_pub_validate(&p,16,1));
    }
    printf("COVER %s point=%u hits=1 busy=%u closed=%u stale=%u\nPASS %s\n",
        name,(unsigned)point,busy,closed,stale_views,name);
    assert(!pthread_cond_destroy(&gate.cond));assert(!pthread_mutex_destroy(&gate.mutex));
    return 0;
}
