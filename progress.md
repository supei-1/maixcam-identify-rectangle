# Progress Log

## 2026-07-20

- Read the only project code file: `带串口圆形路径v1.2(1).py`.
- Explained current behavior: LAB threshold adjustment UI, config save/load, black/white blob target detection, circular point generation, UART packet format.
- Added touch debounce:
  - `TOUCH_DEBOUNCE_MS = 180`
  - `self.touch_was_pressed`
  - `self.last_param_adjust_time`
  - buttons trigger on new press only
  - parameter adjustment repeats at a controlled interval while held
- Changed interval timing from `time.time_ms()` to `time.ticks_ms()` for debounce and circular point sending.
- Made `_adjust_param()` safer and friendlier to MaixVision static checks by validating `selected_param` and using dictionary `.get()`.
- Studied official Sipeed/MaixPy documentation and saved long-term memory note at:
  - `C:\Users\24271\.codex\memories\extensions\ad_hoc\notes\2026-07-20T13-54-31-maixcam-pro-maixpy-notes.md`
- Cloned reference repo:
  - source: `https://github.com/heyu-233/maixcam-ees-vision-course`
  - destination: `D:\yxf\maicam\test\参考代码`
- Read reference lessons 04, 05, and 06.
- Replaced the initial `find_rects()` based four-corner draft with the reference OpenCV approach:
  - `cv2.cvtColor`
  - `cv2.GaussianBlur`
  - `cv2.adaptiveThreshold`
  - `cv2.findContours`
  - `cv2.approxPolyDP`
  - largest valid quadrilateral selection
- Added corner sorting and perspective projection helpers.
- Changed circular path generation from image-space pixel circle to real-paper coordinate circle projected into camera image.
- Added projected yellow circle drawing and green corner markers for debugging.
- Clamped `pw` and `ph` to 0..255 before UART packet construction.

## Current State

- Code has not yet been run on actual MaixCAM Pro after the OpenCV/perspective update.
- Local `python` command is unavailable, so local syntax compilation was not performed.
- Next validation should happen in MaixVision or directly on MaixCAM Pro.
- Initialized a local Git repository and switched to branch `perspective-tracking`.
- Repository has no commits yet; make a first checkpoint commit before relying on Git for rollback.
- Used the user-provided original script as the first Git baseline commit:
  - commit: `3d3fe6b baseline original tracker script`
  - branch: `perspective-tracking`
- Restored the current perspective-tracking prototype back into the working tree after the baseline commit, so the original version is preserved in Git and current edits remain available for the next checkpoint.
- Added `.gitignore` entry for `参考代码/` because the reference repo is independent learning material and should not be committed as part of the main project.
- Updated the perspective prototype to infer portrait vs landscape paper coordinates from ordered quadrilateral side lengths, then pass the selected paper width/height through center mapping, projected-circle drawing, and point sending.
- Copied the MaixCAM Pro / MaixPy learning note from the global memory extension into project-local `project_notes/maixcam-pro-maixpy-notes.md` so future sessions can read project-scoped context directly.
- Deleted the global memory extension copy of the MaixCAM Pro / MaixPy note; keep only the project-local note for this project.
- Reworked target confirmation so LAB black/white checks happen after perspective correction:
  - warp candidate quadrilateral to a standard paper view
  - check outer border black-mask ratio
  - check inner area white-mask ratio
  - removed the previous horizontal-ROI `find_blobs` confirmation
- Added low-frequency detection with target caching for FPS:
  - `DETECT_EVERY_N_FRAMES = 3`
  - `MAX_TARGET_MISS_FRAMES = 12`
  - tracking loop reuses the last valid perspective target between detection frames
- Removed the warped black/white LAB validation for the current debugging version because the device could not identify the rectangle. Tracking now accepts the largest valid OpenCV quadrilateral directly.
- Changed tracking responsiveness settings after on-device feedback that detection can find the rectangle but cannot follow well:
  - `DETECT_EVERY_N_FRAMES = 1`
  - `MAX_TARGET_MISS_FRAMES = 3`
  - added `PROJECTED_CIRCLE_STEP_DEG = 30` to reduce projected-circle drawing overhead
- On-device feedback: the current version can track the rectangle. Commit this as a working perspective-tracking checkpoint.
- Reverted the later tolerant-acquisition experiment after on-device feedback that it performed worse. The code is back to commit `002d234` behavior; only this progress note remains as a record not to repeat that exact approach.
