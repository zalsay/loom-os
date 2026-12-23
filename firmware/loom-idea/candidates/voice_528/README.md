# Loom IDEA 528 — Voice offline candidate

The Loom home page exposes Settings as a top-right gear. The old Settings
footer position starts Voice; the Install/Manage slot is unchanged. Tap
**Send** to stop early, or wait for the eight-second limit. **Cancel** during
capture discards the buffer. **Back** during submission stops locally where
possible; it cannot undo transmission or downstream processing.

The SYSTEM-only native provider uses the Mosaico BSP microphone and captures
16 kHz mono PCM16LE into PSRAM. It does not run at boot, expose an App
capability, store an audio file, or automatically resend a request. The Wi-Fi
and HTTPS work runs on a separate task. The provider uses the existing
`ai-education/backend/modules/model-request/modelrequest/responses_audio_json.go`
contract: one Responses fusion request containing WAV and the ESP-Claw
instructions. It does not forward personal files or an ESP-Claw session
history. It checks DR01 framing and does not play the reply or run
`device_status` continuations in this version.

The prototype expects NVS namespace `loom_voice` with strings `mr_token`
(model-request audience access token), `wifi_ssid`, and `wifi_pass`
(empty only for an intentionally open network). This is a read-only contract,
not a provisioning mechanism. No credentials were installed. A deployed
version needs a trusted enrollment/refresh path; do not put these values in
this repo, the firmware, logs, or screen recordings. Do not copy tokens from
another device. When the TLS clock is unset, the prototype tries SNTP on
`time.cloudflare.com`; TLS uses the ESP-IDF certificate bundle and hostname
verification.

## Offline verification

```sh
python3 -B firmware/loom-idea/candidates/voice_528/verify.py wire
python3 -B firmware/loom-idea/candidates/voice_528/verify.py ui --output /tmp/loom-528-ui
firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python -B \
  firmware/loom-idea/candidates/voice_528/build.py /tmp/loom-528-size
```

Use `--ffmpeg /absolute/path/to/ffmpeg` for a silent, labelled host replay.
The Go test runs the real local receiver parser with synthetic WAV via a
temporary overlay, without modifying the backend or reaching the cloud.
The host preview uses real LVGL touch coordinates with a mocked audio provider.

The direct Wi-Fi/TLS candidate links but **does not fit** the sealed Vibe
`main_app` slot: 2,642,784 bytes versus 2,031,616 bytes. The build exits
nonzero and exports only a size receipt. No flash image is published and no
partition layout changes are made. A further design decision is needed:
reuse a base firmware that already provides networking, or, if a host
dependency is acceptable, forward the audio through the existing USB link
to a local authenticated gateway. Neither design is proven by this receipt.
