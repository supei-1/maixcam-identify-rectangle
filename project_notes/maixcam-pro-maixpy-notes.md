# MaixCAM Pro / MaixPy notes for current vision tracker work

Date learned: 2026-07-20

User hardware: MaixCAM Pro.

Official sources reviewed:

- https://wiki.sipeed.com/maixpy/api/
- https://wiki.sipeed.com/hardware/zh/maixcam/maixcam_pro.html
- https://wiki.sipeed.com/maixpy/api/maix/camera.html
- https://wiki.sipeed.com/maixpy/api/maix/display.html
- https://wiki.sipeed.com/maixpy/api/maix/image.html
- https://wiki.sipeed.com/maixpy/api/maix/peripheral/uart.html
- https://wiki.sipeed.com/maixpy/api/maix/touchscreen.html
- https://wiki.sipeed.com/maixpy/api/maix/time.html
- https://wiki.sipeed.com/maixpy/api/maix/app.html

Relevant MaixCAM Pro hardware facts:

- CPU/SoC is SG2002. Main Linux core is 1GHz RISC-V C906, with an alternate 1GHz ARM A53 option, plus a 700MHz RISC-V RTOS core and low-power 8051 core.
- NPU is 1TOPS INT8 and supports common models such as MobileNetV2, YOLOv5 and YOLOv8.
- RAM is 256MB DDR3.
- Camera support: up to 5M; official 4M GC4653 and OS04A10 cameras are listed, via 4-lane MIPI CSI.
- Built-in display is 2.4 inch IPS capacitive touch, 640x480, MIPI DSI; user scripts may still choose smaller camera/image working resolution such as 320x240 for speed.
- IO includes a 2.54mm PMOD header with 12 IO plus power/GND and a 1.25mm 6-pin extension. Common peripherals include I2C/SPI/UART/ADC/PWM/WDT.

Relevant MaixPy API facts for the current tracker script:

- `maix.camera.Camera(width, height, format=..., device=None, fps=-1, buff_num=3, open=True, raw=False)` opens automatically by default. The docs say max resolution support is 2560x1440, but lower resolutions are sensible for real-time blob tracking.
- `Camera.read(block=True, block_ms=-1)` returns an `image.Image`. Docs recommend opening before read; auto-open can throw on failure. Low `block_ms` on MaixCam may produce duplicate frames.
- `Camera.skip_frames(num)` can drop unstable startup frames after opening.
- `Camera.clear_buff()` can ensure the next read is the latest image.
- `Camera.exposure()`, `gain()`, `iso()`, `luma()`, `constrast()` [sic in docs], `saturation()`, AWB/exposure mode, and WB gain APIs affect ISP/image appearance. For LAB threshold tracking, automatic exposure/white balance changes can shift thresholds; consider locking exposure/WB or saving per-lighting threshold profiles if recognition drifts.
- `maix.display.Display.show(img, fit=image.FIT_CONTAIN by default)` resizes/pads to fit display and also sends frames to MaixVision if connected. If touch coordinates come from physical display size while code uses a smaller logical image size, map coordinates back with `image.resize_map_pos_reverse(...)`, as the current script does.
- `maix.image.resize_map_pos_reverse(w_in, h_in, w_out, h_out, fit, x, y, ...)` maps a displayed/resized point back to the original image coordinate space.
- `maix.touchscreen.TouchScreen.read()` returns `[x, y, pressed]`. It can discard repeated move events and return the latest move event, but it is not UI debouncing. Button handling should still track new-press vs hold vs release, and value adjustment should use a timed repeat interval.
- `TouchScreen.available(timeout=0)` and `clear()` exist if event-buffer handling becomes necessary.
- `maix.time.time_ms()` returns wall-clock ms and docs warn NTP/RTC changes can cause large jumps. For intervals such as UI debounce and circular-point send timing, prefer `time.ticks_ms()` plus `time.ticks_diff()` where available.
- `maix.app.need_exit()` should be called as a function inside long loops to allow launcher/app exit. `app.running()` is equivalent to not needing exit.
- `maix.peripheral.uart.UART(port, baudrate, ...)`: if `port` is non-empty, constructor auto-opens; if empty, it does not. `uart.list_devices()` can discover port names.
- `UART.write(bytes)` sends bytes and returns sent length; negative values indicate errors. Current script does not check return value.

Notes for `D:\yxf\maicam\test\带串口圆形路径v1.2(1).py`:

- Current script uses `SCREEN_WIDTH, SCREEN_HEIGHT = 320, 240` and `camera.Camera(320, 240)` although MaixCAM Pro display is 640x480. This is reasonable for speed; keep coordinate mapping for touch.
- The threshold UI needs explicit debouncing. A good pattern is: buttons trigger only on new press; parameter increment/decrement repeats at a controlled interval while held.
- For debounce/periodic send timing, replace `time.time_ms()` with `time.ticks_ms()` if the installed MaixPy version supports it. The docs specifically recommend ticks APIs for interval measurement because wall-clock time can jump.
- Existing serial packet uses `bytearray([0xaa, 0, outx & 0xFF, outy & 0xFF, pw, ph, 0, 0, 0, 0xbb])`. Receiver must parse `outx/outy` as signed 8-bit if negative values are encoded with `& 0xFF`.
- Guard `pw` and `ph` before putting into `bytearray`; values must be 0..255.
- If LAB thresholds drift during operation, consider disabling/locking auto exposure or auto white balance after startup, or add saved profiles for lighting conditions.
- `final_thr_write`, `thr_write`, and `write_blobs` in the current file appear to mean `white`; rename later for readability if making a cleanup pass.
