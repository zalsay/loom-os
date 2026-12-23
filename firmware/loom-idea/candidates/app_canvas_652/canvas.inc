/* Called only for canvases. Parse Lua options before acquiring the LVGL lock. */
static lv_color_format_t canvas652_format(lua_State *L, const lua_lvgl_opts_t *opts)
{
    if (opts->w < 1 || opts->h < 1 || opts->w > 480 || opts->h > 480)
        return luaL_error(L, "canvas width and height must be 1..480");
    const char *format = lua_lvgl_get_opt_string_field(L, 2, "color_format");
    if (!format || !strcmp(format, "rgb565")) return LV_COLOR_FORMAT_RGB565;
    if (!strcmp(format, "argb8888")) return LV_COLOR_FORMAT_ARGB8888;
    return luaL_error(L, "canvas format must be rgb565 or argb8888");
}

/* The standard record delete callback frees data, including heap_caps allocations. */
static bool canvas652_attach(lv_obj_t *obj, lua_lvgl_obj_record_t *record,
                             int w, int h, lv_color_format_t format)
{
    size_t bytes = (size_t)lv_draw_buf_width_to_stride(w, format) * h;
    void *pixels = heap_caps_calloc(1, bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!pixels) return false;
    record->data = pixels;
    record->data_size = bytes;
    record->data_width = w;
    record->data_height = h;
    lv_canvas_set_buffer(obj, pixels, w, h, format);
    return true;
}
