# MaixCAM Pro Vision Tracker Maintenance Plan

Goal: maintain and improve `带串口圆形路径v1.2(1).py` for MaixCAM Pro so it can reliably tune LAB thresholds, detect a target paper/outer frame under rotation or perspective, generate a real-paper circular path, and send stable coordinates over UART.

## Phases

| Phase | Status | Notes |
|---|---|---|
| Understand current script | complete | Single-file MaixPy tracker with threshold UI, config save/load, blob tracking, circular path generation, UART output. |
| Add threshold UI debounce | complete | Added new-press detection and timed repeat for parameter adjustment. |
| Align timing with MaixPy recommendation | complete | Replaced `time.time_ms()` interval use with `time.ticks_ms()`. |
| Save MaixCAM Pro / MaixPy reference notes | complete | MaixCAM notes are now project-local only; removed the global memory extension copy. |
| Keep project-local MaixCAM notes | complete | Copied MaixCAM Pro / MaixPy notes into `project_notes/maixcam-pro-maixpy-notes.md` for this project only. |
| Clone and study reference implementation | complete | Cloned `heyu-233/maixcam-ees-vision-course` into `参考代码` as local learning material only; it is not part of the main code. |
| Integrate tilted rectangle detection | complete | Added OpenCV contour-based quadrilateral detection, corner ordering, and perspective projection. |
| Make paper orientation adaptive | complete | Perspective matrix now chooses portrait or landscape paper dimensions from detected quadrilateral side lengths. |
| Move black/white validation after perspective warp | paused | Removed for on-device debugging because rectangle detection did not lock; revisit after basic quadrilateral detection works. |
| Reduce per-frame OpenCV cost | revised | Low-frequency detection caused tracking lag; current debug build detects every frame and reduces projected-circle drawing detail. |
| Device validation on MaixCAM Pro | pending | Run in MaixVision/on device and check cv2/numpy availability, rectangle stability, FPS, and UART output. |
| Tune field parameters | pending | Adjust `MIN_RECT_AREA`, `ADAPTIVE_BLOCK_SIZE`, `ADAPTIVE_C`, aspect ratio bounds, LAB thresholds, and debounce speed based on real scene. |
| Improve runtime robustness | pending | Consider UART write return checks, signed byte protocol notes, `ticks_diff()` if available, and better fallback when target lost. |

## Current Decisions

- Keep camera processing resolution at 320x240 unless performance or detection quality requires changing it.
- Use the existing LAB threshold UI for target confirmation, not as the primary tilted-rectangle detector.
- Use OpenCV adaptive threshold + contour approximation for four-corner detection, inspired by `参考代码/lessons/04_rectangle_detection`.
- Sort corners as TL, TR, BR, BL before perspective work, inspired by `参考代码/lessons/05_corner_sorting`.
- Generate the circular path in real paper coordinates, then project back to camera image coordinates, inspired by `参考代码/lessons/06_perspective_warp`.
- Keep `参考代码/` out of Git commits for this project; it is an independent reference repository.
- Choose paper coordinate width/height from detected side lengths so the circular path can handle portrait and landscape placement.
- Temporarily skip black/white LAB validation in tracking mode so on-device testing can focus on whether OpenCV quadrilateral detection locks to the outer frame.
- Current tracking-priority build uses `DETECT_EVERY_N_FRAMES = 1`; projected-circle drawing is coarser to reduce display overhead.
- Prefer project-local notes in `project_notes/` for MaixCAM/MaixPy context in future sessions.

## Errors Encountered

| Error | Attempt | Resolution |
|---|---|---|
| `python` not found on local Windows PATH | Tried `python -m py_compile` | Could not locally compile; verify syntax by inspection and run on MaixVision/MaixCAM. |
| `git diff` initially failed before repo context was visible | Tried diff command in non-repo state | Later `.git` appeared in project, but avoid relying on git unless needed. |
| Network access denied by sandbox for direct GitHub download | Tried `Invoke-WebRequest` | Used approved `git clone` to clone reference repo into `参考代码`. |

## Next Recommended Step

Run the updated script on MaixCAM Pro. If MaixVision reports red waves or runtime errors, capture the exact error text. If it runs, observe whether the red/green detected quadrilateral locks to the outer frame under tilt.
