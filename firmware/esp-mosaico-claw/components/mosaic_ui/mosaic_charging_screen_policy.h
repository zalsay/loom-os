/*
 * SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    MOSAIC_CHARGING_SCREEN_UNCHANGED = 0,
    MOSAIC_CHARGING_SCREEN_STARTED,
    MOSAIC_CHARGING_SCREEN_STOPPED,
} mosaic_charging_screen_transition_t;

enum {
    MOSAIC_CHARGING_SCREEN_CMD_REARM = 1U << 0,
    MOSAIC_CHARGING_SCREEN_CMD_WAKE = 1U << 1,
};

static inline bool mosaic_charging_screen_is_charging(
    bool battery_available, bool battery_charging)
{
    return battery_available && battery_charging;
}

static inline mosaic_charging_screen_transition_t
mosaic_charging_screen_transition(bool was_charging, bool is_charging)
{
    if (was_charging == is_charging) {
        return MOSAIC_CHARGING_SCREEN_UNCHANGED;
    }
    return is_charging ? MOSAIC_CHARGING_SCREEN_STARTED :
                         MOSAIC_CHARGING_SCREEN_STOPPED;
}

static inline uint32_t mosaic_charging_screen_notification_commands(
    bool was_charging, bool battery_available, bool battery_charging)
{
    const bool is_charging = mosaic_charging_screen_is_charging(
        battery_available, battery_charging);
    const mosaic_charging_screen_transition_t transition =
        mosaic_charging_screen_transition(was_charging, is_charging);
    if (transition == MOSAIC_CHARGING_SCREEN_STARTED) {
        return MOSAIC_CHARGING_SCREEN_CMD_REARM |
               MOSAIC_CHARGING_SCREEN_CMD_WAKE;
    }
    if (transition == MOSAIC_CHARGING_SCREEN_STOPPED) {
        return MOSAIC_CHARGING_SCREEN_CMD_REARM;
    }
    return 0U;
}

static inline uint64_t mosaic_charging_screen_timer_period_us(
    uint32_t timeout_ms)
{
    return (uint64_t)timeout_ms * 1000ULL;
}

static inline bool mosaic_charging_screen_timer_may_arm(
    uint32_t timeout_ms, bool charging, bool asleep, bool hub_foreground,
    bool presenter_active)
{
    return timeout_ms != 0U && !charging && !asleep && hub_foreground &&
           presenter_active;
}

static inline bool mosaic_charging_screen_sleep_may_start(
    uint32_t timeout_ms, bool charging, bool asleep, bool panel_enabled,
    bool hub_foreground, bool presenter_active)
{
    return timeout_ms != 0U && !charging && !asleep && panel_enabled &&
           hub_foreground && presenter_active;
}

static inline bool mosaic_charging_screen_abort_paused_sleep(
    bool charging, bool rearm_or_wake_pending)
{
    return charging || rearm_or_wake_pending;
}
