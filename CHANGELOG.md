# FPV Cut release history

## 0.27.1

- When a short loops, its first and last shot are one shot, so they share one verdict: rate either one and the other follows. Both carry a **Loop** label. In edits where the two ends had different verdicts, the last one given counts for both.
- After **K** or **L**, the review says that the shifted shot is being prepared, until it plays again. Before, a Play button that did nothing stood on the picture meanwhile.

## 0.27.0

- Fix the timing of a shot while you review it. When a shot is right but starts or ends a little too early or too late, press **K** for 0.1 s earlier in its flight, or **L** for 0.1 s later. Quick presses add up, and the shot plays again with its music. No other round is needed.
- The music, the cuts and the other shots do not move. The two ends of a seamless loop move together. Press **3** and the shot is locked with its new timing, in the next rounds and in the export.
- A super shot that you shifted keeps its timing when it comes into another short.
- Previews after a shift are quick: only the shifted shot is rendered again, and previews being prepared for other shorts give way.
- Putting an earlier shot back no longer forgets the verdicts already given to the other new shots of the round.

## 0.26.0

- Review your shorts in the new step **04 Review**. Each shot plays to its end and waits for your verdict: **1** bad, **2** good, **3** super. The next shot starts at once. A key pressed while the shot plays counts too, and the music goes on.
- Choose one or two favourites with **H** and build another round. A favourite keeps its music, its cuts and its landings. Super shots stay locked. Every other shot you judged meets something new, first the super shots of your other shorts, then footage you have not seen that looks like your super ones. Bad shots never come back in this edit.
- When a new shot is no better, **B** puts the earlier one back at once.
- See what is new in a round, compare it with the version before, and go back to any earlier round. Rounds and verdicts are saved in the project, and no setting changes them.
- **Other drafts** builds a new set without what you judged bad.
- At the end, your verdicts can refine the quality of your tricks in the library. FPV Cut suggests, you decide. The edit keeps its own ratings.
- The Quick guide opens on a chart of the whole way, from the flight to the finished short. Click a step to see what happens there. It also has its place on the home screen.
- Effects is now step 05, and Render step 06.
- Opening an older `.json` project no longer adds a second entry to **Continue an edit**, and the entries already there are gone. The files stay where they are.
- Long shots that change speed render again in the Windows application, in previews and in exports. When a preview fails, its message is readable.

## 0.25.0

- Make one edit from several sessions: a day, a place, a month or the best of the year. Filter the library, then press **K** for a key moment or **F** for filler on a clip, or take everything the filters show. The result is a long edit and a batch of shorts, as before.
- Key moments go first, and the best rated ones win when there are too many. Between equal clips, the one in the fewest projects comes first, then a draw that gives the same result each time. Filler completes, before the passages FPV Cut finds by itself. What is left out is listed.
- Look for passages in more flights: press **F** on a flight of the library. By default, only the flights of your moments are searched.
- Add or remove moments at any time with **+ From the library**, and turn a key moment into filler, or back, inside the edit.
- Give a clip several places, such as Forest and Copenhagen, and filter by one or by several together. The place set in 0.24 becomes the first one.
- See the energy next to the quality on every moment, and along each flight. Flights that were never opened are measured in the background.
- Sort the library: newest, best quality, strongest or calmest energy, least used, trick, and more.
- Find all your edits on one page, with their picture, date, number of moments and exports. **Duplicate** copies one.
- Watch your exports again in the edit they come from, or all together in the library.
- Add a music track from any folder with **Add a track…**. The music beside your sessions comes with their moments.
- Projects of earlier versions still open. Their moments are key moments.
- The samples are gone from the home screen.

## 0.24.0

- Mark, check crashes and identify tricks in the **Library**, one session at a time, without a project or music. **Mark and sort this session** opens it, and every change is saved by itself.
- Start an edit with everything you sorted: moments, excluded footage, picture formats, crash decisions and review status. What an edit changes stays in it, and a correction in the library never changes an edit that already exists.
- Work with five steps in an edit: Setup, Music, Edit, Effects and Render. **◎ Moments** corrects or marks a moment for that edit, and **From the library** adds the moments sorted since.
- Select many moments or videos, with Shift for a range and Ctrl+A for all of them. Set a place, correct a date, or change the quality, energy and tricks of the whole selection.
- Give each video a place, and another one to a moment when needed. A date correction changes the date of the file in Windows and keeps its time of day. Projects, review decisions and finished edits still recognise the file, and its first date can come back.
- Filter by quality, energy, date, place and trick.
- Click a clip for its sheet: player, name, quality, energy, tricks, place, and the projects it appears in. Arrows go from one clip to the next, 1 to 5 set the quality.
- Count projects instead of exports. **Never used** now means that no project shows the moment in its edit.
- Analyse a flight once for all your edits. The energy suggested from the movement shows in the library.

## 0.23.0

- Start from a home screen. It leads to your edits and to the new library, and shows your latest edits with a picture. **Home** in the editor brings you back, and offers to save first.
- Find all your flights and marked moments in the **Library**, whatever the edit they come from. Filter them by session, trick, 4 stars and more, or never used in an export. Click a moment to play it or to open its edit.
- Keep your videos where they are. Add a folder once: each folder of flights becomes a session, named after its project, and new flights appear by themselves. Nothing is copied, moved or changed.
- Bring in the moments of earlier edits with **Read my projects…**. FPV Cut reads the .fpv files of a folder without changing them. Recent projects come in by themselves.
- See a moment once, even when several edits have it. The version saved last counts. The other edits do not change.
- Find moved or renamed footage again. **Find missing flights…** recognises each flight by its content, not by its name, and never links another video. Projects then open with the new place, review decisions included.
- Share playback copies between edits. A flight has one copy instead of one per project. Copies made by 0.22 move to the library when you open their project.
- Keep a backup of the library in Documents, in the folder FPV Cut Backup. FPV Cut uses it when the library is missing or damaged, for example on a new computer.

## 0.22.0

- Give each moment a quality and an energy in 05 Identify. The stars you already gave become the quality. The energy uses the levels of the music, from Calm to Peak. FPV Cut suggests it from the movement on screen, and you correct it.
- Put each clip where the music has the same energy. Quality comes first: a good clip of the nearest energy is better than a weak clip of the right one.
- Stop the order of the list from deciding which moments are used. Between equal moments, the liveliest comes first, then a draw. The arrows are gone from 02 Mark, where moments now follow the time of the flight. **Shuffle tied moments** makes another draw.
- Slow down the landing of fast tricks, in flights recorded at 60 pictures per second. Cuts, tricks, music and loops do not move.
- Set slow motion, zoom and glitch in a step of their own, 07 Effects. Render becomes 08.
- Mark accents without stars. The energy and the kicks of the track say how much each one counts, in the shorts and in the full edit.
- See where playback is in **Found in the track**: the last moment reached is highlighted, also among your accents.
- Mark at double speed with the new button or the X key.
- Move a flight to the Recycle Bin from 02 Mark, after a confirmation. Its moments leave the project.
- See your flights better: playback copies are now 960 × 540 at 30 fps instead of 320 × 180 at 15 fps. They take about 0.9 GB for an hour of flight. Older copies still play and are replaced when you open the flight.
- Wait less for the first playback of a flight. Its copy is made together with the crash scan, instead of both reading the video at the same time. Copies start when the project opens, with the flight on screen first, and a percentage shows how far they are.
- Read sharp text in the Windows application when the screen is set above 100%.
- Remove the second "Preparing" message in 02 Mark.
- Open existing projects as before. Their shorts change with the new choice of clips.

## 0.21.0

- Use FPV Cut as a Windows application. One installer adds it to the Start menu and, if you like, the desktop. Python, FFmpeg and the terminal window are no longer needed. It installs for your account only, without administrator rights.
- Work in a window of its own instead of a browser tab. The title shows the project, with a dot when changes are not saved.
- Double-click a .fpv file to open it. The installer sets this up.
- Pick up where you left off with **Recent projects** on the start screen.
- Open a project straight away with its saved footage folder, without a question. FPV Cut only asks when that folder is gone or lacks a file. Change it at any time with **Change folder…** in 01 Setup.
- Get a warning before closing with unsaved changes or during an export. **Save and close** does both.
- Save with Ctrl+S.
- Open the folder of your exports and shorts from 07 Render.
- Closing FPV Cut always stops its exports, even after a crash. The temporary copies left by an interrupted session are removed at the next start.
- Work with FFmpeg 9, which refused the motion analysis. FFmpeg 5.1 or newer is now required.
- Start-Windows.bat and the other systems work as before, from the ZIP.

## 0.20.0

- Build up to 20 shorts at once. New projects start with ten.
- Share the best moments between the shorts of a batch. Each one gets a strong trick of its own to open on, or to end on in a build-up. Before, the first shorts took them all.
- Loop a short without a visible cut. Its last shot is the approach to its first trick, at the same speed, and the glitch leaves that place alone. When the track has a steady beat, the short lasts a whole number of bars and the music goes on where it started, to within half a frame. Turn it off with Seamless loop. A short whose trick has no clean footage around it does not loop and says so.
- See which shorts are variants of an earlier one, with the same main trick.
- Preview the whole batch in one click. Stop at any time and keep what is ready.
- Untick the shorts you do not want to export. The episode numbers follow each other without a gap.
- Save each exported file in the project as soon as it is ready, without a ZIP. An error no longer loses the finished ones. Exporting again only renders what changed.
- Use less disk space while exporting. Temporary copies of the flights are removed when space runs low, and a clear message says how much is missing.
- Mark a short for review only when something deserves it. Automatic cuts and one 3★ moment beside a stronger one no longer count.
- Existing projects keep their number of shorts. Their shorts change with the new sharing and the loop.

## 0.19.1

- Set the strength of the glitch with a slider, from Light, as in 0.19.0, to Extreme. Medium is the new default, for existing projects too. The picture still stays clean when a trick lands, and there are never more than three bursts a second.
- The title reads as one word in one colour, like the stamp of a surveillance camera: WHOOP_SESSION_017. White is the default. A project saved with 0.19.0 keeps its colour.
- The title moves to the top right. It no longer sits against the picture, whose size changes with the layout.
- Show or hide the title with one click, without losing the series name.

## 0.19.0

- Give your shorts a light digital glitch. For a sixth of a second, on cuts, layout changes and drops, the colours split, a few lines slip and the grain rises. The picture stays clean when a trick lands, there are never more than three bursts a second and the brightness does not flash. The last frames answer the first ones when the video starts again.
- Turn the glitch off with one click in 07 Render. Cuts, tricks and music do not move. It is on for existing projects too.
- Sign a series: a name, an episode number that goes up with each short, and a colour. They sit under the picture, clear of the buttons of TikTok, Reels and Shorts. The next new project continues your last exported series.
- Add an opening text of up to 40 characters to each short. It stays for the first two to three seconds.
- Pick a cover for each short from the preview. It is saved as a JPG beside the video, with the opening text.
- Files with the glitch are about twice as large, because grain is hard to compress.

## 0.18.0

- Work on the music in its own step, 03 Music. See the energy of the whole track, from Calm to Peak, and every hit around the playhead, with the bass and the kick in yellow. 02 Mark now only holds your flights. The next steps move by one: 04 Crashes, 05 Identify, 06 Edit, 07 Render.
- Shorts follow the energy of the music. A calm track gets longer and fewer shots, an energetic one quick cuts, with the same Pace. Inside one short, shots get longer when the music falls and shorter when it rises. Speed-ups and zooms follow too. Turn it off with Follow the energy of the music.
- Longer shots at every Pace from Relaxed up. Punchy, the default, now averages about 1.4 seconds on the strongest parts instead of one, and about 4 seconds on a calm track. Shorts of existing projects change too. Choose Frantic for quicker cuts.
- Know whether a drop raises or lowers the energy. Your accents show it, and the shorts mark both.
- Correct the energy of any part in one click, and split parts where you want.
- Give cuts and tricks more weight on the bass and the kick, including moments you did not mark. Add the ones you like as accents.
- Fix “A reviewed range overlaps this edit” when building shorts. A sped-up shot could take one picture too many, inside an excluded passage.
- Compare tracks whatever their volume. A quiet file is no longer heard as a calm one.

## 0.17.1

- See the videos above and below a Triptych in the shot sequence, under the shot they appear with. The ones on screen are highlighted during the preview. Replace, exclude, choose or blur them there or in 06 Render.
- Exclude an outer video everywhere in one click, like an auto cut.
- Choose better outer videos. They only come from flights with a moment of 3★ or more that is not a crash, preferably within 30 seconds of one. They stay 5 seconds away from every excluded passage, instead of using what was left right beside it.
- Remove the list of picture formats under the preview. 02 Mark still shows the format of each video.

## 0.17.0

- Cut shorts on the music. FPV Cut listens to the track on your computer and finds its hits, its tempo and its drops. Every cut and every trick lands on a hit, and your marked accents keep priority. Marking accents is now optional for shorts.
- Set the Pace of the shorts, from Calm (about 4 seconds per shot, as before) to Frantic (about 0.6). Punchy, about one second, is the default. Shots alternate between long, medium and quick.
- Speed up between tricks. A shot starts at up to about twice its speed, returns to normal on the trick and speeds up again towards the next cut. Calm approaches get the most speed. No picture is shown twice.
- Zoom in briefly when a trick lands and, less, on each cut. Add contrast and colour to the middle picture. Both can be turned off.
- Fill quick shorts with the liveliest passages of every flight, including unmarked ones, timed on the beat. Suspected crashes, handling before and after the flight, and calm stretches stay out.
- Give each short its own part of the track, preferably with a drop early on.
- Export from the new step 06 Render: the look of the shorts, their files and the full edit. 05 Edit only builds and previews.
- Place Focus and Triptych changes on the hits of the track instead of even parts of the time between accents.
- Fade the music out at the end of a short.
- New projects aim for 15-second shorts instead of 40. Existing projects keep their target, and their shorts change with the new Pace. Choose Calm for the former rhythm.
- Sort the program into folders. Only what you start and read stays in the main one.

## 0.16.0

- Build shorts from 5 seconds. The target used to start at 20.
- Choose how a short is built. Impact opens on a trick within a second of the first frame, right on a music accent. Build-up goes from the simplest trick to the best. Free follows the music as before. Impact is the default.
- Tag a moment Hook to make it open a short, or pick the opening and the structure of one short by hand.
- Triptych now alternates with Focus. It leads up to a trick, and the trick lands in Focus. The Layout changes slider goes from rare to very often, for the batch or for one short. Changes fall on cuts, on your music accents and, at the two highest settings, on even parts of the time between them. The tricks, the cuts and the music do not move.
- Outer videos come from more flights.
- Review the automatic cuts of a short. Replace one in that short only, or exclude the passage everywhere.
- Keep finished edits. A project that has not changed finds its long edit and its shorts again without matching the tricks a second time. They are saved in the .fpv file too.
- Follow a progress bar while flights are read, checked and matched with the music.
- Open flights whose recording was cut short much faster. The empty end of the file is no longer copied. One such 397 MB flight took a minute at every launch and now takes two seconds.
- Outer videos prefer footage in flight over a drone waiting on the ground.
- Line up App overlay with the View buttons, above the preview.
- Existing projects open with Impact, so their shorts change. Choose Free to get the former order. 0.15 opens 0.16 projects but drops the new settings when it saves. It refuses targets under 20 seconds.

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
