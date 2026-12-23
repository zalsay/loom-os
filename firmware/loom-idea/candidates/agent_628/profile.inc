/* Resolve a validated snapshot once per request. Claw copies the config on
 * create and joins the backend path itself. Never rewrite the authority. */
typedef struct {
    char base[sizeof(((m575_profile_t *)0)->endpoint)+sizeof("/openai")];
    const char *backend,*tokens,*effort;
} a628_route;

static bool a628_suffix(const char *s,const char *part) {
    size_t n=strlen(s),m=strlen(part);
    return n>=m && !strcmp(s+n-m,part);
}

static bool a628_resolve(const m575_profile_t *p,a628_route *route) {
    static const char *const levels[]={NULL,"low","medium","high"};
    if(!m575_profile_valid(p) || p->effort>=sizeof levels/sizeof *levels) return false;
    *route=(a628_route){.backend="openai_compatible",.effort=levels[p->effort]};
    char *base=route->base;
    strcpy(base,p->endpoint);
    size_t n=strlen(base);
    if(base[n-1]=='/') base[--n]=0;
    if(strstr(base,"/../") || strstr(base,"/./") ||
       a628_suffix(base,"/..") || a628_suffix(base,"/.")) return false;
    const char *suffix=NULL;
    if(a628_suffix(base,"/chat/completions")) suffix="/chat/completions";
    else if(a628_suffix(base,"/responses")) suffix="/responses";
    else if(a628_suffix(base,"/messages")) suffix="/messages";
    if(suffix) base[n-strlen(suffix)]=0;
    switch(p->provider) {
    case M575_ANTHROPIC:
        if(suffix && strcmp(suffix,"/messages")) return false;
        route->backend="anthropic_compatible";
        break;
    case M575_GEMINI:
        if(suffix && strcmp(suffix,"/chat/completions")) return false;
        /* The built-in Gemini profile ends in /v1beta. An explicitly supplied
         * gateway or full chat endpoint already names the compatible API. */
        if(!suffix && !strcmp(base,m575_endpoints[M575_GEMINI]))
            strcat(base,"/openai");
        break;
    case M575_OPENAI:
    case M575_COMPATIBLE:
        if(suffix && !strcmp(suffix,"/messages")) return false;
        if(suffix && !strcmp(suffix,"/responses")) route->backend="openai_responses";
        else if(p->provider==M575_OPENAI) route->tokens="max_completion_tokens";
        break;
    default: return false;
    }
    return true;
}
