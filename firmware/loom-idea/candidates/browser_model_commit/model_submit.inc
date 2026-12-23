/* Include after the 605 model profile/store implementations.
 * Call from the exclusive model storage worker, only after transport has
 * verified its own model-config write grant. This private operation has no
 * route, authentication code, export, or network request. Input memory is
 * owned by the caller, which must clear it after the operation. */
#include <string.h>

typedef enum {
    L616_INVALID = 0,
    L616_SAVED,
    L616_UNCHANGED,
    L616_KEY_REQUIRED,
    L616_STORAGE_UNAVAILABLE,
    L616_READ_FAILED,
    L616_WRITE_FAILED,
} l616_commit_result;

static l616_commit_result l616_model_submit(const m575_profile_t *input, bool replace_key) {
    if(!input) return L616_INVALID;
    m575_profile_t next=*input;
    l616_commit_result result=L616_INVALID;
    if(!replace_key) {
        /* Keep must never silently ignore an included key or accept a mask. */
        for(size_t i=0;i<sizeof next.key;i++) if(next.key[i]) goto done;
        next.key[0]='-'; /* Validate all other fields without reading storage. */
    }
    if(!m575_profile_valid(&next)) goto done;
    if(m575_key_id()<0) {
        result=L616_STORAGE_UNAVAILABLE;
        goto done;
    }
    if(!replace_key) {
        m575_profile_t current;
        const int load=m575_load(&current);
        if(load==M575_UNAVAILABLE) result=L616_STORAGE_UNAVAILABLE;
        else if(load==M575_BAD) result=L616_READ_FAILED;
        else if(load!=M575_OK || next.provider!=current.provider ||
                strcmp(next.endpoint,current.endpoint)) result=L616_KEY_REQUIRED;
        else {
            memcpy(next.key,current.key,sizeof next.key);
            result=memcmp(&next,&current,sizeof next)==0 ? L616_UNCHANGED :
                m575_save(&next) ? L616_SAVED : L616_WRITE_FAILED;
        }
        m575_wipe(&current,sizeof current);
    } else {
        result=m575_save(&next) ? L616_SAVED : L616_WRITE_FAILED;
    }
done:
    m575_wipe(&next,sizeof next);
    return result;
}
