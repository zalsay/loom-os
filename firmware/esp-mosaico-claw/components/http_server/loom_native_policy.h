/* SPDX-License-Identifier: Apache-2.0 */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <math.h>
#include <string.h>
#include "cJSON.h"

/* HTTPD serializes these callbacks. Do not call this state from other tasks. */
typedef struct {
    uint32_t epoch, last_id;
    unsigned failures;
    uint64_t blocked_until_ms;
    char boot_id[17];
} loom_native_gate_t;
typedef struct {
    uint32_t id;
    bool tap, restart;
    uint16_t x, y, hold_ms;
} loom_native_command_t;

static inline bool loom_native_fields(const cJSON *obj, const char *const *keys, int count)
{
    if (!cJSON_IsObject(obj) || cJSON_GetArraySize(obj) != count) return false;
    for (const cJSON *item = obj->child; item; item = item->next) {
        bool found = false;
        for (int i = 0; i < count; ++i)
            if (item->string && !strcmp(item->string, keys[i])) found = true;
        if (!found) return false;
        for (const cJSON *other = item->next; other; other = other->next)
            if (other->string && !strcmp(item->string, other->string)) return false;
    }
    return true;
}
static inline bool loom_native_int(const cJSON *value, uint32_t min, uint32_t max)
{
    return cJSON_IsNumber(value) && isfinite(value->valuedouble) &&
        value->valuedouble >= min && value->valuedouble <= max &&
        floor(value->valuedouble) == value->valuedouble;
}
static inline bool loom_native_token(const cJSON *value)
{
    if (!cJSON_IsString(value) || strlen(value->valuestring) != 4) return false;
    for (int i = 0; i < 4; ++i) {
        char c = value->valuestring[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9'))) return false;
    }
    return true;
}
static inline uint32_t loom_native_id(const cJSON *value)
{
    if (!cJSON_IsString(value)) return 0;
    const char *s = value->valuestring;
    size_t length = strlen(s);
    if (!length || length > 10 || s[0] < '1' || s[0] > '9') return 0;
    uint64_t n = 0;
    for (size_t i = 0; i < length; ++i) {
        if (s[i] < '0' || s[i] > '9') return 0;
        n = n * 10 + (unsigned)(s[i] - '0');
    }
    return n <= 2147483647U ? (uint32_t)n : 0;
}

/* Returns an HTTP status. An accepted ID is consumed BEFORE any hardware call,
 * including one that later fails. No retry or arbitrary execution exists here. */
static inline int loom_native_accept(loom_native_gate_t *gate,
    const cJSON *config, const cJSON *request, const char *boot_id,
    uint64_t now_ms, uint32_t width, uint32_t height, loom_native_command_t *out)
{
    static const char *const config_keys[] = {"schema","enabled","token","epoch"};
    static const char *const request_keys[] = {"token","id","boot_id","action","params"};
    if (!boot_id || strlen(boot_id)!=16) return 503;
    if (now_ms < gate->blocked_until_ms) return 429;
    const cJSON *schema = cJSON_GetObjectItemCaseSensitive(config,"schema");
    const cJSON *enabled = cJSON_GetObjectItemCaseSensitive(config,"enabled");
    const cJSON *token = cJSON_GetObjectItemCaseSensitive(config,"token");
    const cJSON *epoch = cJSON_GetObjectItemCaseSensitive(config,"epoch");
    if (!loom_native_fields(config,config_keys,4) || !loom_native_int(schema,1,1) ||
        !cJSON_IsTrue(enabled) || !loom_native_token(token) ||
        !loom_native_int(epoch,1,2147483647U)) return 503;
    if (!loom_native_fields(request,request_keys,5)) return 400;
    const cJSON *provided = cJSON_GetObjectItemCaseSensitive(request,"token");
    unsigned difference = 0;
    if (loom_native_token(provided)) {
        for (int i=0;i<4;++i) difference |= (unsigned char)provided->valuestring[i] ^ (unsigned char)token->valuestring[i];
    } else difference = 1;
    if (difference) {
        if (++gate->failures >= 5) {
            gate->failures = 0;
            gate->blocked_until_ms = now_ms + 30000;
        }
        return 403;
    }
    const cJSON *boot = cJSON_GetObjectItemCaseSensitive(request,"boot_id");
    if (!cJSON_IsString(boot) || strcmp(boot->valuestring,boot_id)) return 409;
    uint32_t id = loom_native_id(cJSON_GetObjectItemCaseSensitive(request,"id"));
    if (!id) return 400;
    uint32_t current_epoch = (uint32_t)epoch->valuedouble;
    bool same_boot = !strcmp(gate->boot_id,boot_id);
    if (same_boot && (current_epoch < gate->epoch ||
        (current_epoch == gate->epoch && id <= gate->last_id))) return 409;
    const cJSON *action = cJSON_GetObjectItemCaseSensitive(request,"action");
    const cJSON *params = cJSON_GetObjectItemCaseSensitive(request,"params");
    if (!cJSON_IsString(action) || !cJSON_IsObject(params)) return 400;
    memset(out,0,sizeof(*out)); out->id=id;
    if (!strcmp(action->valuestring,"runtime.start") || !strcmp(action->valuestring,"device.restart")) {
        if (cJSON_GetArraySize(params)) return 400;
        out->restart=!strcmp(action->valuestring,"device.restart");
    } else if (!strcmp(action->valuestring,"input.tap")) {
        static const char *const two[] = {"x","y"};
        static const char *const three[] = {"x","y","hold_ms"};
        bool hold = cJSON_HasObjectItem(params,"hold_ms");
        if (!loom_native_fields(params,hold?three:two,hold?3:2)) return 400;
        const cJSON *x=cJSON_GetObjectItemCaseSensitive(params,"x");
        const cJSON *y=cJSON_GetObjectItemCaseSensitive(params,"y");
        const cJSON *ms=cJSON_GetObjectItemCaseSensitive(params,"hold_ms");
        if (!width || !height || !loom_native_int(x,0,width-1) ||
            !loom_native_int(y,0,height-1) || x->valuedouble>UINT16_MAX ||
            y->valuedouble>UINT16_MAX || (hold && !loom_native_int(ms,16,250))) return 400;
        out->tap=true; out->x=(uint16_t)x->valuedouble; out->y=(uint16_t)y->valuedouble;
        out->hold_ms=hold?(uint16_t)ms->valuedouble:32;
    } else return 400;
    memcpy(gate->boot_id,boot_id,17);
    gate->epoch=current_epoch; gate->last_id=id;
    return 200;
}
