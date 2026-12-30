# FPV Cut | From raw DVR to vertical shorts

**Target for the pilot beta** — Turn 30 minutes of DVR into ten distinct, publishable 9:16 shorts in under ten minutes of hands-on work. Aim for fifteen on trick-rich flights. Show fewer when the footage runs out. These are targets, not measured results.

[Roadmap](FPV-Cut-Roadmap.pdf) · [Pilot’s guide](guide.md) · [Release history](../CHANGELOG.md)

## Measuring progress

- A publishable clip plays on a phone, respects every exclusion and needs no further editing. A distinct clip features a unique main passage. Keep alternate crops, effects and hooks in one group.
- Record proposed groups, exported files and accepted groups separately. Acceptance equals accepted groups divided by proposed groups. Leave undefined ratios blank.
- Start at folder selection and stop at MP4 approval. Separate machine-only time and interruptions. Count marking, music selection, review and corrections. Test a 9:30 budget with 2:30 for selection, 1:00 for music, 4:30 for review and 1:30 for fixes and export setup. Ten 30-second clips already take five minutes to watch at normal speed.
- P0 blocks the pilot beta. P1 can slip. P2 follows field testing. Use two-week planning windows per milestone and revise after each test.

## Completed foundations

- [x] 0.6–0.9.1 · Playback copies, In/Out, gap repair, Adaptive editing, locks, motion and static filters.
- [x] 0.10–0.12.1 · Local projects, flight status, song length guidance, trick tags, crash suggestions, up to five shorts, Telemetry layout and HDZero TS support.
- [x] 0.13 · Review inserts and extended edges in edit order with context. Keep, reject, undo and check the new selection before export.
- [x] 0.14 · Save decisions and cache motion scans. Replace rejected shots locally where possible. Include unmarked flights. Manage manual masks and confirmed crashes. Classic warns on conflicts. Respect exclusions in shorts.
- [x] 0.14.1 · Mark a confirmed crash directly, review detections across flights, tag looping moments, monitor exports and use a transparent project icon.
- [ ] Field test with one analog and one HDZero pilot. Reopen projects and verify that no rejected OSD, handling or crash frames survive in long edits or shorts.

### Regression flights

Use demos/shorts-demo without preset markers. Select motion.mp4 and timing.m4a in Adaptive. Mark unlocked 5-star tricks at 3, 20 and 37 seconds with two seconds on each side. Place accents at 2, 8 and 14 seconds.

| Case | Historical 0.12.1 baseline | Review check |
| --- | --- | --- |
| A · 5-star accents | Four 1.5 s inserts in 16 s | List inserts in output order |
| B · 2-star accents | No inserts in 16 s | Show extensions at 5–7 and 22–24 s |
| C · A with Crash at 20 s | Seven shots unchanged | With crash filtering enabled exclude frames from 18 s up to 22 s |

Check zero additions, both edges, overlapping masks, undo, short replacements, missing media and saved decisions. Preview and export must agree.

## 0.15 · Vertical composition / P0

- [x] Add Social MP4 at 1080 × 1920 without stretching. Keep legacy and long-edit resolution.
- [x] Set the camera format per video, trim black borders and mix formats in one short.
- [x] Triptych uses three 640 px bands. Keep the central trick at normal speed. Choose quiet straight lines above and below, dim and desaturate them, avoid sudden lighting changes and distracting OSD. Use half speed for 60 fps or faster input at 30 fps output. Otherwise use normal playback or blur.
- [x] Focus uses 480 / 960 / 480 px over a blurred background. Default layout after the pilot trial.
- Full screen moved to 0.19 as a very short passage. The trial lost quality and peripheral vision.
- [x] Save framing. Simulate TikTok, Reels and Shorts interface overlays only in preview. Apply exclusions to every band.
- [ ] Check six phone exports across MOV and TS, mixed sizes, rotation and both aspect ratios. Keep sync within one frame.

| Center layout | Height | 16:9 width kept | 4:3 width kept |
| --- | ---: | ---: | ---: |
| Triptych | 640 | 94.9% | 100% |
| Focus | 960 | 63.3% | 84.4% |
| Full screen | 1920 | 31.6% | 42.2% |

For fill cropping, divide band aspect ratio by source aspect ratio and cap at 100%. A 4:3 triptych loses about 21% of source height.

## 0.16 · Hook and pacing / P0

- [x] Extend duration from 20–60 to 5–60 seconds in UI, project validation and planning. Allow a single move in very short clips. Check sparse accents and short tracks.
- [x] Impact, Build-up and Free structures. Choose the opening with a Hook tag or by hand.
- [x] Alternate Focus and Triptych on tricks and accents, with a frequency slider. A single accent was tried first and went unnoticed.
- [x] Review auto cuts in shorts. Keep finished edits in the project and show planning progress.
- [ ] Test hook types on published shorts: a tight gap, proximity, mid-trick opening, failed attempt, reveal, mystery or question.
- [ ] Match tags, locks and beats to compatible structures. Require explicit permission for crashes. Manual exclusions always win.
- [ ] Save reusable music ranges and correct suggested accents. Try three lengths and three structures. Show a non-pilot the first second without sound or text and check whether the payoff matches their prediction.

| Structure | Duration | Key condition |
| --- | --- | --- |
| Instant impact | 5–9 s | One clean trick and exit |
| Loop | 6–12 s | Motion matches across the seam |
| Surprise ending | 8–15 s | Approved crash at the end |
| Escalation | 12–20 s | Simple to spectacular |
| Attempts to success | 12–25 s | Same obstacle, successful finish |
| Continuous flight | 15–30 s | Compatible lines and subtle transitions |

## 0.17 · More distinct clips / P0

- [ ] Suggest active windows and direction changes locally. Filter stops, static and rejected frames. Supply moving thumbnails, keyboard approval, trim controls and manual additions.
- [ ] Compare three hand-marked sessions for missed tricks, selection time and false positives from vibration, OSD and handling. Avoid ranking by motion alone.
- [x] 0.20 · Up to twenty shorts, one main passage each, variants named after the first one, export of selected shorts and resume without overwriting prior renders. Not done: a chosen number of variants per passage.
- [ ] Detect tempo, strong beats and drops in the music, then propose accents to accept or correct.
- [x] 0.20 · Loops built from one continuous shot, on a whole number of bars.
- [ ] P1 loop test compares direction, horizon, speed, color and beat phase. Watch three repeats. Drop poor loops.
- [ ] Time review and fixes locally with opt-in logging. Test ten distinct proposals on rich footage. Request fifteen from seven usable passages and explain the shortfall.

## 0.18 · Music energy / P0

- [x] Measure the energy of a track on one scale for every track, whatever its volume. Split it where the energy changes.
- [x] Shot length, speed-ups, zoom and choice of footage follow the energy inside each short.
- [x] A Music step: energy, hits, accents, corrections by hand.
- [ ] Check the levels by ear on more styles. Heavily distorted guitars may read too low.
- [ ] Let the full edit follow the energy too.

## 0.19 · Visual identity and effects / P1

- [x] Reusable glitch and digital noise style, applied to a whole batch.
- [x] Series name, episode number and colour, opening text and cover image.
- [ ] Show two or three episodes to people who do not fly: do they recognise the series?
- [ ] Switch layouts on beats. Try full screen at 0–2 s, Triptych at 2–5, Focus at 5–7 around a trick at 6, full screen at 7–10 and Focus at 10–12.
- [ ] Test a one-to-two-second echo with outer bands offset by ±0.5 s. Align three attempts at one obstacle. Try speed ramps and replay.
- [x] Disable each effect independently without shifting the trick or revealing blocked frames.

## 0.20 · First run / P0

- [ ] Package a portable Windows launcher and dependencies after checking redistribution rights. Keep Python launch available.
- [ ] Guide pilots from demo to first export. Recover from unreadable TS, moved footage, unwritable folders and missing dependencies.
- [ ] Offer opt-in, locally reviewed diagnostics with version, OS, browser, codec, duration, step and error. Strip names, paths and IDs. Never upload automatically.
- [ ] Test two clean Windows PCs without Python or FFmpeg. Include small screens and accented paths with spaces. Require demo, save and MP4 export without terminal commands.

## 0.23 to 0.27 · One place for everything / P0

- [x] 0.23 · Home screen. Library of all flights and moments, without copying footage. Find moved or renamed flights by content. Shared playback copies.
- [x] 0.24 · Sorting in the library: mark, crashes and identify without a project, places, dates, filters, many clips at once, a sheet per clip with its projects.
- [x] 0.25 · Edits across sessions, from the moments picked in the library.
- [x] 0.26 · Review of the shorts: verdicts shot by shot, favourites, rounds that keep the best. Quick guide with a chart.
- [x] 0.27 · Shift a shot by 0.1 s during the review, without another round.
- [ ] Later · Music board: ideas for the next edits, with notes and a filter by style.

## 1.0 beta · Independent pilots / P0

Give five pilots a build, known limitations and feedback channel. Ask each to launch, edit 30 minutes of personal DVR, reject an unwanted passage, save, reopen, export and review on a phone without coaching.

| Pilot | Source | First export unaided | Active / wait | Files / groups / kept | Rejection respected | Main blocker |
| --- | --- | --- | --- | --- | --- | --- |
| P1 | Indoor analog | | | | | |
| P2 | Outdoor analog | | | | | |
| P3 | Short HDZero TS | | | | | |
| P4 | Long HDZero TS | | | | | |
| P5 | Mixed MOV and TS | | | | | |

- [ ] At least four of five pilots export independently. At least three sessions deliver ten distinct publishable shorts under ten active minutes. Diagnose scarce footage, missed detection and review time separately.
- [ ] Stop expansion for project loss, altered sources, returned exclusions or persistent export failure. Record configuration, reproduction, expected and actual behavior without private paths.
- [ ] Beta 2 depends on feedback. Have affected pilots retest fixes. Prioritize recurring issues. Before stable, verify old projects, phone playback, rollback and zero critical defects. Five trials guide decisions without proving general performance.

## After publication

Compare similar subjects and durations on one platform after seven days. Vary one factor at a time, starting with Triptych versus Focus, then immediate action versus gradual approach. Record views, early retention definition, average percentage watched, completion, replays, shares and follows per 1,000 views. Keep unavailable metrics blank and separate incompatible definitions. Revisit openings for immediate drop-off and pacing for mid-clip losses.

P2 experiments include roll match cuts, manual crop keyframes before tracking, local analytics, 50/60 fps, macOS and Linux packaging. Compare Classified, Telemetry, Analog Underground, Clean Cinematic, Industrial and Dreamstate styles.

## Every release

Run the automated suite and affected real scenarios. Update the version, release notes, README and in-app changelog in English. Verify a fresh ZIP extraction, record time and open issues, document rollback and reassess the next milestone.
