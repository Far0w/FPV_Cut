# FPV Cut release history

## 0.15.0

- Export shorts at 1080 × 1920. Focus is the default: the trick on the middle half, the same picture dark and blurred above and below. First video’s frame keeps the previous format. Music is always included.
- Try Triptych for variety. It adds calm footage above and below, at half speed from 50 fps sources. Replace, choose or blur each outer video. Exclusions and crashes stay out of every band.
- Set the camera format of each flight in Mark, or keep the automatic proposal. Black borders are trimmed. One short can mix 4:3, 16:9 and portrait footage without stretching or bars.
- Tick several layouts to export the same short in each of them, for the batch or for one short. Files are named after their layout.
- Preview the icons and texts that TikTok, Reels and Shorts draw over a video. The picture stays fully visible.
- Render several cuts at once in previews and exports. HDZero .ts files are prepared as soon as a short is selected. Previews keep their cuts, so changing one outer video renders again only what changed. Exported files are larger, with slightly more detail.
- Explain what to do when a browser tab has lost its FPV Cut window.
- Start from the Windows .bat files when the py launcher is present without Python. They now fall back to python.
- Existing projects open with Focus. The long edit keeps its format. Older versions open 0.15 projects but drop the new settings when they save.

## 0.14.1

- Confirm crashes directly with C or Mark crash. Review remaining detections across flights in 03 Crashes. Per-flight review remains available.
- Loop and tag non-crash moments in 04 Identify. Jump straight to 05 Edit at any time.
- Track encoded frames, elapsed time, estimated time left, speed and batch position on export.
- Redraw the project icon on a transparent background. Refresh the English roadmap, backlog, guide and screenshot.

## 0.14.0

- Save .fpv projects with Auto cut and extension review history. Older JSON projects remain readable. Windows users can register the FPV Cut icon and double-click action with Register-FPV-Windows.bat.
- Reuse motion and signal scans across sessions. Reanalyse a flight on demand.
- Search unmarked flights for Adaptive inserts. Try a local replacement on rejection and check for repeated source frames before rendering.
- Review just the uncovered portion of a changed shot, with adjustable edge tolerance. See remaining seconds and review progress. Review stays optional.
- Exclude footage or a whole flight in Mark footage, restore individual exclusions and filter confirmed crashes in long edits. Shorts respect rejected footage too.

## 0.13.0

- Review inserted shots and extended edges in edit order with optional source context, continuous playback, keyboard controls and a pending-only filter.
- Keep a range, exclude it from the Adaptive long edit and rebuild, or undo. The planner preserves retained sync points and warns about dropped moments. Review decisions last for this tab session only.
- Preview and export check the reviewed selection. Try the new auto cuts demo before opening your own flights.

## 0.12.1

First Git snapshot. HDZero DVR transport streams (.ts and .TS) support indexed seeking and automatic playback fallback. The editor uses the full window width.

## 0.12.0

Telemetry layout, source dimensions, per-flight crash review and marker navigation. Earlier changes are documented in the in-app history.
