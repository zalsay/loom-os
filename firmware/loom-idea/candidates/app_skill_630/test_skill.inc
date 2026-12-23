/* Included in the 628 host peer; only the model response is scripted. */
enum { SKILL = 630 };

static int copies(const cJSON *node) {
    int count=cJSON_IsString(node) && !strcmp(node->valuestring,s630_body);
    for(const cJSON *it=node->child;it;it=it->next) count+=copies(it);
    return count;
}

static void skill_peer(cJSON *obj, claw_llm_http_response_t *out) {
    bool anthropic=profile.provider==M575_ANTHROPIC;
    bool responses=strstr(expected_url,"/responses")!=NULL;
    cJSON *tool=cJSON_GetArrayItem(cJSON_GetObjectItem(obj,"tools"),2);
    if(!anthropic && !responses) tool=cJSON_GetObjectItem(tool,"function");
    assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(tool,"name")),"load_skill"));
    cJSON *schema=cJSON_GetObjectItem(tool,anthropic?"input_schema":"parameters");
    cJSON *prop=cJSON_GetObjectItem(cJSON_GetObjectItem(schema,"properties"),"name");
    assert(!strcmp(cJSON_GetStringValue(cJSON_GetArrayItem(cJSON_GetObjectItem(prop,"enum"),0)),S630_ID));
    assert(calls<2 && copies(obj)==calls);
    const char *msg;
    if(anthropic) msg=calls?
        "{\"content\":[{\"type\":\"text\",\"text\":\"skill read\"}]}":
        "{\"content\":[{\"type\":\"tool_use\",\"id\":\"s1\",\"name\":\"load_skill\","
        "\"input\":{\"name\":\"loom_app_development\"}}]}";
    else if(responses) msg=calls?
        "{\"output\":[{\"type\":\"message\",\"role\":\"assistant\",\"content\":[{\"type\":\"output_text\",\"text\":\"skill read\"}]}]}":
        "{\"output\":[{\"type\":\"function_call\",\"call_id\":\"s1\",\"name\":\"load_skill\","
        "\"arguments\":\"{\\\"name\\\":\\\"loom_app_development\\\"}\"}]}";
    else msg=calls?
        "{\"choices\":[{\"message\":{\"role\":\"assistant\",\"content\":\"skill read\"}}]}":
        "{\"choices\":[{\"message\":{\"role\":\"assistant\",\"tool_calls\":[{\"id\":\"s1\",\"type\":\"function\","
        "\"function\":{\"name\":\"load_skill\",\"arguments\":\"{\\\"name\\\":\\\"loom_app_development\\\"}\"}}]}}]}";
    calls++;
    out->body=strdup(msg);
}

static void skill_checks(void) {
    claw_core_request_t req={0};
    a627_job j={0};
    char *out=NULL;
    const char *bad[]={"{}","null","[]","{\"name\":\"../secret\"}","{\"name\":42}",
        "{\"name\":\"loom_app_development\",\"path\":\"/\"}",
        "{\"name\":\"loom_app_development\",\"name\":\"x\"}",
        "{\"name\":\"loom_app_development\\u0000x\"}","{\"name\":\"loom_app_development\"}junk"};
    for(size_t i=0;i<sizeof bad/sizeof *bad;i++)
        assert(a627_call("load_skill",bad[i],&req,&out,&j)==ESP_ERR_INVALID_ARG && !out);
    const char *args="{\"name\":\"loom_app_development\"}";
    assert(a627_call("load_skill",args,&req,&out,&j)==ESP_OK && !strcmp(out,s630_body));
    free(out);
    assert(a627_call("load_skill",args,&req,&out,&j)==ESP_OK && strlen(out)<100);
    free(out);
    atomic_store(&j.cancel,true);
    assert(a627_call("load_skill",args,&req,&out,&j)==ESP_ERR_INVALID_STATE);
    puts("PASS strict skill name, malformed/extra fields, deduplication and cancellation");

    lua_State *vm=luaL_newstate();
    luaL_openlibs(vm);
    if(luaL_dofile(vm,"example.lua")) {
        fprintf(stderr,"%s\n",lua_tostring(vm,-1));
        abort();
    }
    lua_close(vm);
}
