/* One read-only, compiled ESP-Claw skill. No path or file API is exposed.
 * The generated header supplies the tool schema, ID and Markdown body. */
#include "skill_data.h"

static esp_err_t s630_load(a627_job *job,const char *args,char **out) {
    if(strlen(args)>96 || strchr(args,'\\')) return ESP_ERR_INVALID_ARG;
    cJSON *obj=cJSON_ParseWithOpts(args,NULL,true);
    const cJSON *id=cJSON_GetObjectItemCaseSensitive(obj,"name");
    bool valid=cJSON_IsObject(obj) && cJSON_IsString(id) && !id->next &&
               obj->child==id && !strcmp(id->valuestring,S630_ID);
    cJSON_Delete(obj);
    if(!valid) return ESP_ERR_INVALID_ARG;
    /* Multiple calls in a single model response must not multiply the
     * document in the Claw replay buffer. Each new job starts unloaded. */
    *out=strdup(job->skill_loaded?"Already loaded. Use the previous skill result.":s630_body);
    if(!*out) return ESP_ERR_NO_MEM;
    job->skill_loaded=true;
    return ESP_OK;
}
