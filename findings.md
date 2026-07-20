# Findings

## Current Project

- Main script: `D:\yxf\maicam\test\带串口圆形路径v1.2(1).py`.
- Reference repo cloned locally: `D:\yxf\maicam\test\参考代码`; this is independent learning material, not part of the main project code.
- Project-local MaixCAM Pro / MaixPy notes: `D:\yxf\maicam\test\project_notes\maixcam-pro-maixpy-notes.md`.
- The original script used LAB blob detection: find black blobs, filter low density, then find white blobs inside the black blob ROI.
- Original circular path was generated directly in image pixel coordinates using the white blob bounding width/height. This is weak under strong tilt or perspective.

## MaixCAM Pro / MaixPy Notes

- User hardware is MaixCAM Pro.
- MaixCAM Pro display is 640x480, while the current script processes camera frames at 320x240 for speed.
- Touchscreen `read()` returns x, y, pressed. It is not a UI debounce mechanism, so app code needs new-press/hold/release handling.
- For time intervals, MaixPy docs recommend tick-style timing over wall-clock timing because wall-clock time can jump after RTC/NTP changes.
- `display.show()` may scale the image to fit the physical display; current use of `image.resize_map_pos_reverse(...)` for touch coordinate mapping is appropriate.
- UART writes return a sent length; current script still does not check the return value.

## Reference Implementation: heyu-233/maixcam-ees-vision-course

- `lessons/04_rectangle_detection/camera_display.py` detects rectangles with OpenCV:
  - RGB to grayscale
  - Gaussian blur
  - adaptive threshold with `cv2.ADAPTIVE_THRESH_MEAN_C` and `cv2.THRESH_BINARY_INV`
  - `cv2.findContours(..., cv2.RETR_EXTERNAL, ...)`
  - contour area filtering
  - `cv2.approxPolyDP()` with epsilon proportional to perimeter
  - keep candidates whose approximation has exactly four points
  - choose the candidate with largest `cv2.contourArea(contour)`
- `lessons/05_corner_sorting/camera_display.py` sorts four points:
  - min sum -> top-left
  - max sum -> bottom-right
  - min diff -> top-right
  - max diff -> bottom-left
- `lessons/06_perspective_warp/camera_display.py` builds a perspective transform and uses inverse mapping to map points between normalized/warped space and original camera image.

## Current Integrated Algorithm

- Convert Maix image to OpenCV image with `image.image2cv(img, False, False)`.
- Detect the largest plausible quadrilateral through adaptive threshold and contour approximation.
- Tracking mode currently skips black/white LAB validation so basic OpenCV quadrilateral detection can be debugged first.
- Build a perspective matrix from real paper coordinates to ordered image corners. The code now chooses `17.4 x 26.0` or `26.0 x 17.4` from detected side lengths.
- Generate circle points in paper coordinates with radius 6.0 cm around the paper center.
- Project each paper point back to image coordinates with `cv2.perspectiveTransform`.
- Send projected image point offset from the 320x240 screen center over UART.
- Previous warped black-border/white-inner validation was removed temporarily because on-device testing could not yet identify the rectangle reliably.
- For tracking responsiveness, current build re-runs OpenCV detection every frame (`DETECT_EVERY_N_FRAMES = 1`). The cache is only used as a short fallback and is cleared after `MAX_TARGET_MISS_FRAMES` consecutive misses.

## Important Risks

- The updated script now imports `cv2` and `numpy`. Verify they are available in the target MaixPy/MaixVision runtime.
- Adaptive threshold can detect unrelated large rectangles in the background. With LAB validation disabled, clean test scenes are important.
- Current `paper width=17.4cm`, `paper height=26.0cm`, and `circle radius=6.0cm` constants must match the physical target dimensions.
- `current_time - last_time` with `ticks_ms()` may be acceptable for short runs, but `time.ticks_diff()` is more wrap-safe if available.
- Low-frequency cached detection improved FPS but lagged behind moving targets; prefer every-frame detection while debugging tracking responsiveness.
