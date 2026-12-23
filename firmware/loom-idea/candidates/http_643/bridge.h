#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
enum { H643_URI=400, H643_BODY=1024, H643_REPLY=4096 };
typedef struct {
    uint32_t ticket;
    bool post;
    char uri[H643_URI+1],body[H643_BODY+1];
    size_t bytes;
} h643_input;

unsigned h643_code(void);
void h643_offline(void);
void h643_routes(bool active);
bool h643_take(h643_input *dst);
void h643_reply(uint32_t ticket,int status,int format,const char *data,size_t bytes);
