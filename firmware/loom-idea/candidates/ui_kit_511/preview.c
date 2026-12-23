/* 511 host LVGL bridge, based on the frozen 510 preview. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "lvgl.h"

enum { PANEL = 480 };
static uint16_t pixels[PANEL * PANEL];
static lv_indev_t *pointer;
static lv_point_t point;
static lv_indev_state_t pointer_state;
static unsigned flushes;

/* Compiled directly from the candidate's generated style adapter. */
void lua_lvgl_apply_font_style_field(lua_State *L, int index, lv_obj_t *obj);

static void flush(lv_display_t *display, const lv_area_t *area, uint8_t *data)
{
    assert(area->x1 == 0 && area->y1 == 0 && area->x2 == PANEL - 1 && area->y2 == PANEL - 1);
    assert((void *)data == pixels);
    ++flushes;
    lv_display_flush_ready(display);
}

static void read_pointer(lv_indev_t *device, lv_indev_data_t *sample)
{
    (void)device;
    sample->point = point;
    sample->state = pointer_state;
}

static int font_options(lua_State *L, lv_obj_t *obj)
{
    for (unsigned i = 0; i < 2; ++i) {
        lua_getfield(L, 2, i ? "text_color" : "bg_color");
        if (!lua_isnil(L, -1)) {
            unsigned hex;
            assert(sscanf(luaL_checkstring(L, -1), "#%6x", &hex) == 1);
            if (i) lv_obj_set_style_text_color(obj, lv_color_hex(hex), 0);
            else lv_obj_set_style_bg_color(obj, lv_color_hex(hex), 0);
        }
        lua_pop(L, 1);
    }
#define STYLE_INT(field) do { \
    lua_getfield(L, 2, #field); \
    if (!lua_isnil(L, -1)) lv_obj_set_style_##field(obj, (int)luaL_checkinteger(L, -1), 0); \
    lua_pop(L, 1); \
} while (0)
    STYLE_INT(bg_opa);
    STYLE_INT(radius);
    STYLE_INT(border_width);
    lua_getfield(L, 2, "pad");
    if (!lua_isnil(L, -1)) lv_obj_set_style_pad_all(obj, (int)luaL_checkinteger(L, -1), 0);
    lua_pop(L, 1);
    lua_lvgl_apply_font_style_field(L, 2, obj);
    return 1;
}

static lv_obj_t *object(lua_State *L)
{
    lv_obj_t **ud = luaL_checkudata(L, 1, "preview.lvgl");
    assert(lv_obj_is_valid(*ud));
    return *ud;
}

static int wrap(lua_State *L, lv_obj_t *obj)
{
    lv_obj_t **ud = lua_newuserdatauv(L, sizeof(*ud), 0);
    *ud = obj;
    luaL_setmetatable(L, "preview.lvgl");
    return 1;
}

static int ok(lua_State *L) { lua_pushboolean(L, 1); return 1; }
static int screen(lua_State *L) { return wrap(L, lv_screen_active()); }
static int load(lua_State *L) { lv_screen_load(object(L)); return ok(L); }
static int clean(lua_State *L) { lv_obj_clean(object(L)); return 0; }
static int scroll(lua_State *L)
{
    lua_getfield(L, 2, "dir");
    assert(!strcmp(luaL_checkstring(L, -1), "none"));
    lv_obj_set_scroll_dir(object(L), LV_DIR_NONE);
    return ok(L);
}
static int move(lua_State *L)
{
    lv_obj_set_pos(object(L), luaL_checkinteger(L, 2), luaL_checkinteger(L, 3));
    return ok(L);
}
static int change_flag(lua_State *L, bool add)
{
    const char *name = luaL_checkstring(L, 2);
    assert(!strcmp(name, "HIDDEN") || !strcmp(name, "CLICKABLE"));
    lv_obj_flag_t flag = !strcmp(name, "HIDDEN") ? LV_OBJ_FLAG_HIDDEN : LV_OBJ_FLAG_CLICKABLE;
    if (add) lv_obj_add_flag(object(L), flag);
    else lv_obj_remove_flag(object(L), flag);
    return ok(L);
}
static int add_flag(lua_State *L) { return change_flag(L, true); }
static int clear_flag(lua_State *L) { return change_flag(L, false); }
static int destroy(lua_State *L)
{
    lv_obj_delete(object(L));
    return ok(L);
}
static int children(lua_State *L)
{
    lua_pushinteger(L, lv_obj_get_child_count(object(L)));
    return 1;
}
static int style(lua_State *L) { font_options(L, object(L)); return ok(L); }
static int set_text(lua_State *L) { lv_label_set_text(object(L), luaL_checkstring(L, 2)); return ok(L); }
static int size(lua_State *L)
{
    lv_obj_t *obj = object(L);
    lv_obj_update_layout(obj);
    lua_pushinteger(L, lv_obj_get_width(obj));
    lua_pushinteger(L, lv_obj_get_height(obj));
    return 2;
}

static int option(lua_State *L, const char *key, int fallback)
{
    lua_getfield(L, 2, key);
    int result = (int)luaL_optinteger(L, -1, fallback);
    lua_pop(L, 1);
    return result;
}

static int create(lua_State *L)
{
    int type = (int)lua_tointeger(L, lua_upvalueindex(1));
    lv_obj_t *parent = object(L);
    lv_obj_t *obj = type == 1 ? lv_label_create(parent) : type == 2 ? lv_button_create(parent) : lv_obj_create(parent);
    assert(obj);
    lv_obj_set_size(obj, option(L, "w", LV_SIZE_CONTENT), option(L, "h", LV_SIZE_CONTENT));
    lua_getfield(L, 2, "align");
    const char *align = luaL_optstring(L, -1, "top_left");
    const char *const names[] = {"top_left", "left_mid", "top_right", "right_mid", NULL};
    const lv_align_t values[] = {LV_ALIGN_TOP_LEFT, LV_ALIGN_LEFT_MID, LV_ALIGN_TOP_RIGHT, LV_ALIGN_RIGHT_MID};
    int index = 0;
    while (names[index] && strcmp(align, names[index])) ++index;
    assert(names[index]);
    lv_obj_align(obj, values[index],
                 option(L, "x", 0), option(L, "y", 0));
    lua_pop(L, 1);
    if (type) {
        lua_getfield(L, 2, "text");
        lv_obj_t *label = type == 2 ? lv_label_create(obj) : obj;
        lv_label_set_text(label, luaL_checkstring(L, -1));
        if (type == 2) lv_obj_center(label);
        lua_pop(L, 1);
    }
    font_options(L, obj);
    return wrap(L, obj);
}

typedef struct { lua_State *L; int ref; } callback_t;
static void event(lv_event_t *e)
{
    callback_t *cb = lv_event_get_user_data(e);
    if (lv_event_get_code(e) == LV_EVENT_DELETE) {
        luaL_unref(cb->L, LUA_REGISTRYINDEX, cb->ref);
        lv_free(cb);
    } else if (lv_event_get_code(e) == LV_EVENT_CLICKED) {
        lua_rawgeti(cb->L, LUA_REGISTRYINDEX, cb->ref);
        if (lua_pcall(cb->L, 0, 0, 0) != LUA_OK) {
            fprintf(stderr, "%s\n", lua_tostring(cb->L, -1));
            assert(!"LVGL click callback error");
        }
    }
}

static int on(lua_State *L)
{
    assert(!strcmp(luaL_checkstring(L, 2), "clicked"));
    luaL_checktype(L, 3, LUA_TFUNCTION);
    callback_t *cb = lv_malloc(sizeof(*cb));
    lua_pushvalue(L, 3);
    *cb = (callback_t){L, luaL_ref(L, LUA_REGISTRYINDEX)};
    assert(lv_obj_add_event_cb(object(L), event, LV_EVENT_ALL, cb));
    return ok(L);
}

static int click(lua_State *L)
{
    point = (lv_point_t){(int)luaL_checkinteger(L, 1), (int)luaL_checkinteger(L, 2)};
    lv_obj_update_layout(lv_screen_active());
    pointer_state = LV_INDEV_STATE_PRESSED;
    lv_indev_read(pointer);
    pointer_state = LV_INDEV_STATE_RELEASED;
    lv_indev_read(pointer);
    return 0;
}

static void bounds(lv_obj_t *parent)
{
    lv_area_t area;
    lv_obj_get_coords(parent, &area);
    for (uint32_t i = 0; i < lv_obj_get_child_count(parent); ++i) {
        lv_obj_t *obj = lv_obj_get_child(parent, (int32_t)i);
        lv_area_t child;
        lv_obj_get_coords(obj, &child);
        if (lv_obj_has_class(obj, &lv_label_class)) {
            const char *label = lv_label_get_text(obj);
            if (!*label) continue;
            if (child.x1 < area.x1 || child.y1 < area.y1 || child.x2 > area.x2 || child.y2 > area.y2) {
                fprintf(stderr, "Clipped label: %s [%d,%d..%d,%d]\n", label, child.x1, child.y1, child.x2, child.y2);
                assert(!"preview label clipped");
            }
        }
        if (lv_obj_has_class(obj, &lv_button_class)) {
            assert(lv_obj_get_height(obj) >= 56 && lv_obj_get_width(obj) >= 56);
            assert(child.x1 >= area.x1 && child.y1 >= area.y1 && child.x2 <= area.x2 && child.y2 <= area.y2);
        }
        bounds(obj);
    }
}

static int capture(lua_State *L)
{
    lv_obj_t *active = lv_screen_active();
    lv_obj_update_layout(active);
    bounds(active);
    const unsigned before = flushes;
    lv_obj_invalidate(active);
    lv_refr_now(lv_display_get_default());
    assert(flushes == before + 1);
    FILE *fp = fopen(luaL_checkstring(L, 1), "wbx");
    assert(fp);
    fprintf(fp, "P6\n%d %d\n255\n", PANEL, PANEL);
    for (unsigned i = 0; i < PANEL * PANEL; ++i) {
        unsigned p = pixels[i];
        fputc((p >> 11) * 255 / 31, fp);
        fputc(((p >> 5) & 63) * 255 / 63, fp);
        fputc((p & 31) * 255 / 31, fp);
    }
    assert(fclose(fp) == 0);
    return 0;
}

static int tick(lua_State *L) { lv_tick_inc((uint32_t)luaL_checkinteger(L, 1)); return ok(L); }

int main(int argc, char **argv)
{
    assert(argc > 1);
    lv_init();
    lv_display_t *display = lv_display_create(PANEL, PANEL);
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(display, pixels, NULL, sizeof(pixels), LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(display, flush);
    pointer = lv_indev_create();
    lv_indev_set_type(pointer, LV_INDEV_TYPE_POINTER);
    lv_indev_set_mode(pointer, LV_INDEV_MODE_EVENT);
    lv_indev_set_read_cb(pointer, read_pointer);
    lua_State *L = luaL_newstate();
    luaL_openlibs(L);
    luaL_newmetatable(L, "preview.lvgl");
    const luaL_Reg methods[] = {{"delete", destroy}, {"children", children}, {"set_pos", move},
        {"add_flag", add_flag}, {"clear_flag", clear_flag}, {"get_size", size}, {"set_style", style}, {"set_scroll", scroll},
        {"is_valid", ok}, {"set_text", set_text}, {"load", load}, {"clean", clean}, {"on", on}, {NULL, NULL}};
    luaL_setfuncs(L, methods, 0);
    lua_pushvalue(L, -1);
    lua_setfield(L, -2, "__index");
    lua_pop(L, 1);
    lua_newtable(L);
    const luaL_Reg module[] = {{"init", ok}, {"screen", screen}, {"tick", tick},
        {"click", click}, {"capture", capture}, {NULL, NULL}};
    luaL_setfuncs(L, module, 0);
    const char *names[] = {"container", "label", "button"};
    for (int i = 0; i < 3; ++i) {
        lua_pushinteger(L, i);
        lua_pushcclosure(L, create, 1);
        lua_setfield(L, -2, names[i]);
    }
    lua_setglobal(L, "preview_lvgl");
    lua_newtable(L);
    for (int i = 1; i < argc; ++i) {
        lua_pushstring(L, argv[i]);
        lua_rawseti(L, -2, i - 1);
    }
    lua_setglobal(L, "arg");
    int result = luaL_dofile(L, argv[1]);
    if (result) fprintf(stderr, "%s\n", lua_tostring(L, -1));
    lv_deinit();
    lua_close(L);
    return result ? 1 : 0;
}
