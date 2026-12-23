/* Plain HTTP's only scope is public, exact read-only discovery. This unit does
 * not know about storage, model or Wi-Fi passwords, cookies or enrolment. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define L619_PATH "/loom/config"
#define L619_PAGE_LIMIT 1056u

typedef enum { L619_OTHER,L619_GET,L619_HEAD } l619_method;
/* addr comes from the bound interface, not request headers. */
static int l619_entry_html(char page[L619_PAGE_LIMIT],const uint8_t addr[4],bool secure_ready,
                          l619_method method,const char *path,bool content) {
    if(!path || strcmp(path,L619_PATH)) return 404;
    if(method!=L619_GET && method!=L619_HEAD) return 405;
    if(content) return 400;
    if(!page) return 500;
    static const char top[]=
       "<!doctype html><html lang=en><meta charset=utf-8>"
       "<meta name=viewport content='width=device-width,initial-scale=1'>"
       "<title>LoomOS configuration</title>"
       "<style>body{margin:0 auto;max-width:38rem;padding:2rem 1rem;color:#f4f4f5;"
       "background:#121212;font:1rem/1.5 system-ui}a{color:#ffc484}h1{font-size:1.8rem}</style>"
       "<main><h1>LoomOS configuration</h1>";
    const bool known=addr && addr[0]>0 && addr[0]!=127 && addr[0]<224;
    int bytes;
    if(secure_ready && known) {
        bytes=snprintf(page,L619_PAGE_LIMIT,
            "%s<p>Open the secure page to configure your AI model.</p>"
            "<p><a href='https://%u.%u.%u.%u/loom/config'>Open secure configuration</a></p>"
            "<p>Check the address shown on your board. Do not enter passwords or API keys on HTTP.</p></main>",
            top,(unsigned)addr[0],(unsigned)addr[1],(unsigned)addr[2],(unsigned)addr[3]);
    } else {
        bytes=snprintf(page,L619_PAGE_LIMIT,
            "%s<p>Secure configuration is not available yet.</p>"
            "<p>This HTTP page does not accept passwords or API keys.</p></main>",top);
    }
    return bytes>0 && (unsigned)bytes<L619_PAGE_LIMIT ? 200:500;
}
