# FPV Cut · Pilot’s guide

[← Back to FPV Cut](../README.md)

## Windows application

Run `FPV-Cut-Setup-0-26-0.exe`. It installs FPV Cut for your Windows account, without administrator rights, with everything it needs. The installer is not signed yet, so Windows may show “Windows protected your PC” for a downloaded copy. Choose **More info → Run anyway** only if the file comes from this project.

- Start FPV Cut from the Start menu or the desktop, or double-click a .fpv project.
- **Continue an edit** on the home screen opens your last six projects in one click.
- Closing the window asks first when changes are not saved or an export is running. Ctrl+S saves.
- To update, run the new installer. It replaces the previous version and leaves your projects, tricks and title style alone. Close FPV Cut first.
- To remove it, use **Installed apps** in Windows Settings. Your projects stay.
- The window uses Microsoft Edge WebView2, which is part of Windows 11 and of up-to-date Windows 10. FPV Cut offers its download page if it is missing.
- If FPV Cut does not start, look at `%LOCALAPPDATA%\FPV Cut\fpv-cut.log`.

## Launch from the ZIP

Extract the entire ZIP. Install Python 3.9 or newer and FFmpeg. If FFmpeg is already on your PATH, you need no extra Python packages.

| System | Install FFmpeg if needed | Start FPV Cut |
| --- | --- | --- |
| Windows | `py -3 -m pip install imageio-ffmpeg` | Double-click **Start-Windows.bat** |
| macOS | `python3 -m pip install imageio-ffmpeg` | Double-click **Start-Mac.command** |
| Linux | Install FFmpeg with your package manager | Run `python3 app.py` |

Keep the terminal open while editing. Use the local URL printed there if the browser does not open. Folder and project pickers use Tkinter, which is included with the standard Windows Python installer.

## HDZero DVR footage (.ts)

Open the folder containing your MPEG transport streams. Both `.ts` and `.TS` are recognized, including inside subfolders and alongside MOV footage. Leave the originals in place. Mark, review, scan for motion and crashes, and export the same way as for MOV.

- On first playback or export, FFmpeg indexes the original video in a temporary MP4 so you can jump to a marker even between distant keyframes. This step copies the encoded video without recompression. It can take a moment for a long recording. The temporary folder needs space for roughly the size of each opened recording. Closing the local server normally clears these indexed files.
- If the browser cannot decode the indexed video, FPV Cut automatically requests a small H.264 playback copy. You can also prepare these in **01 Setup**. Playback copies are silent. Your full edit and shorts use the original-quality footage and your chosen music.
- The project file keeps the actual DVR filenames. A missing, damaged or unreadable stream may need to be recovered from your card. Plain TypeScript source files are ignored.

## Home and library

FPV Cut opens on the home screen. **New edit…** lets you choose moments in the library, **From a folder…** takes a whole folder at once, **Open project…** opens a .fpv file. **Library** shows everything you have filmed and marked. In the editor, **Home** brings you back and offers to save first.

- **Fill it** — **Add a folder…** takes a folder of flights, or the folder that holds them all. Each folder with videos becomes a session, named after its project. Without a project it takes the name of the folder, or of the one above when the folder is only called “videos”, “footage” or “DVR”. **Read my projects…** looks for .fpv files in a folder and brings in their moments. Your last projects come in by themselves, and so does every project you open or save.
- **Nothing is copied** — The library only remembers where your videos are. It never copies or moves them, and only changes the date of a file when you ask. It looks at your folders again each time you come home, so new flights appear by themselves.
- **Mark and sort** — Choose a session and click **Mark and sort this session**. Mark, Crashes and Identify open without a project or music. Every change is saved by itself. **← Library** brings you back.
- **Browse** — Choose a session, then filter by quality, energy, date, place or trick, and choose an order under **Sort by**. **No place yet** finds what is still to be placed. **Never used** shows the moments that no project has in its edit. Crashes are hidden until you tick **Show crashes**. **Flights** lists the videos, marked or not, with their energy from start to end. Flights you never opened are measured in the background, one at a time.
- **Change many clips at once** — Tick the box of a card, or use Ctrl and click. Shift and click takes everything in between, Ctrl+A the whole list, Escape clears. Then add or remove places, or set a date, a quality, an energy or a trick for all of them.
- **Places** — A clip can have several, such as Forest and Copenhagen. Type them with a comma in between. Select videos under **Flights** to place whole videos, and their moments follow. Select moments to give them places of their own. In the filters, two places together show only what has both.
- **Dates** — The date is the one of the file. A correction changes it in Windows too, keeps the time of day, and works on several videos at once. Projects and review decisions still recognise the file. The sheet of a corrected clip can give its first date back.
- **The sheet of a clip** — Click a card to play it and to change its name, quality, energy, tricks and places. The sheet lists the projects it appears in, whether they were exported or not. A moment that was marked in an edit but left out of it does not count. The left and right arrows go through the list, and 1 to 5 set the quality. **Adjust in the player…** opens the exact time and the In / Out limits.
- **One moment, several edits** — The same trick marked in two edits appears once. Until you sort it in the library, it follows the edit saved last. After that, the library keeps its own version: changes made in an edit stay in that edit, and corrections in the library serve your next edits without touching those you already have. Removing a moment from the library never removes it from an edit.
- **Missing footage** — When a folder has moved, its session says how many flights are missing. **Find missing flights…** looks in the folder you choose and recognises each flight by its size and pieces of its content, even under another name. A file with the right name and another content is never linked. Flights that are not found keep their moments and pictures.
- **New computer** — Copy your videos, your projects and the folder `FPV Cut Backup` from Documents to Documents there. FPV Cut picks up that library when it starts for the first time. Then use **Find missing flights…**.
- **Remove from library** — Only stops showing a folder. Videos and projects stay.

### Choose moments for an edit

A day, a place, a month or the best of a year are all made the same way.

1. Under **Moments**, filter the library until you see what you want. Point at a clip and press **K** for a key moment or **F** for filler. The same key again takes it out. The keys also work while a clip plays, and go on to the next one. **Key · all shown** and **Filler · all shown** take everything the filters show.
2. For more footage between the tricks, open **Flights** and press **F** on a flight. FPV Cut may then take passages from it. The flights of your key moments are always searched, those of filler only when you choose them.
3. Click **Create the edit →**, give it a name and choose where to save it. The music beside your sessions is already in the list.

- **Key moments** go first. When there are too many for the music, the best rated ones win. Between equal ones, the moment in the fewest projects comes first, then a draw that gives the same result each time you open the edit. Those left out are listed under the shot sequence and under the shorts.
- **Filler** completes, before the passages FPV Cut finds by itself. You check those with **Review auto cuts**, as before.
- **Change your mind** — In the edit, **◎ Moments → + From the library** adds moments or flights. **Key** and **Filler** beside a moment switch from one to the other, and **×** takes it out of this edit only.

### Edits and exports

- **Edits** shows every project FPV Cut knows, with its picture, date, number of moments and exports. Click one to open it. **Duplicate** copies it beside the first one, without its exports.
- **Exports** shows the finished films of all your edits. Click one to watch it, and use the arrows to go to the next. **Open folder** shows the file. The films of one edit are also in **03 Edit** and **06 Render**.
- Choose a session on the left to see only the edits and exports that use it.

## 01 · Project setup

1. [Choose moments in the library](#choose-moments-for-an-edit), or click **New edit from this session** there. **From a folder…** on the home screen asks for the source folder containing your flights and music. Moments already sorted in the library come with it. Subfolders are included. You can add music later.
2. Enter a project name. Use **Choose folder…** to select a parent location. **Create project** makes a new folder named after your project. Choose a different name if that folder already exists.
3. Choose **Create all playback copies** for video formats the browser struggles to play, or **Skip · Mark footage** to work with originals. Click **01 Setup** to revisit this choice.

For a project named *Night Flight*, the new folder will contain the following files as you work.

| Path inside Night Flight | Purpose |
| --- | --- |
| `Night Flight.fpv` | Saved project, including the path to your originals |
| `Exports/Night Flight.mp4` | Full render |
| `Shorts/Night Flight_01.mp4` | First social short. The layout is added when it has several versions |
| `.fpv-cut/` | Reusable analysis data and finished edits |

**Save** updates the project file. An amber dot by the name means you have unsaved changes. Save before closing FPV Cut. Preview and export use the current edit but do not save changes to the project file. Repeated exports get numbered names such as `Night Flight (2).mp4`. Originals stay where they are. Preserve their names and subfolders. The .fpv file contains a local source path, so check it before sharing.

**Load Project** opens a .fpv project or an earlier .json project. It uses the footage folder saved in the project. If that folder is gone or lacks a file the project uses, FPV Cut looks in the library for the new place, and asks where the footage is only when it cannot tell. **Change folder…** in **01 Setup** picks another one at any time and keeps your edit, as long as the same file names are inside. An edit made in the library remembers the place of each flight instead, and finds a moved one through the library. Save to remember the new location. Keep the .fpv file inside its project folder. On the first save of a named JSON project, FPV Cut creates a sibling .fpv file and leaves the original intact. If that .fpv already exists, open it directly. If you load an older markers JSON, pick its source folder and create a named project. The old file stays intact. A legacy duration is split evenly around the marker. Older moments without a duration get 2 seconds on each side.

The .fpv file stores readable JSON. It references the media and saves your markers, Auto cut and extension decisions, exclusions and review settings. Session-only decisions from 0.13 cannot be recovered from an older JSON file. When a reviewed recording is missing or its size or modification time changes, check the warning and review it again.

**Windows icon and double-click** — The Windows application sets this up by itself. With the ZIP, put the extracted application folder in its permanent location. Run **Register-FPV-Windows.bat** once for your Windows account. This associates .fpv projects with FPV Cut and its yellow logo. Run it again after moving the application. If Windows has another default app, change the .fpv association in Windows Settings. Opening projects via **Load Project** works without registration.

### Reopening a project

FPV Cut keeps the finished long edit and the last batches of shorts in `.fpv-cut/`, and in the .fpv file when you save. It uses them again as long as the moments, accents, exclusions, settings and recordings are the same. Any change starts a new match. A progress bar shows each step that takes more than an instant. The first check of a new flight is the longest one and is also done only once.

### Command line

If the native picker is unavailable, supply paths in the terminal. Use an existing parent directory and a new project name. For example, from the extracted application folder:

```sh
python3 app.py demos/example --work-dir . --name "Test flight"
python3 app.py --load "Test flight/Test flight.fpv"
```

On Windows use `py -3` in place of `python3`. Use `--load` only with a trusted file. Add the source directory as the first argument to override a saved path. To import older markers from the command line, specify the source folder, `--load` with the legacy file, `--work-dir` and `--name` together.

## Mark footage

Mark, Crashes and Identify are the three steps of a session opened from the library. In an edit, whose steps are Setup, Music, Edit, Review, Effects and Render, **◎ Moments** opens the same three pages to correct or mark a moment for that edit only. **+ From the library** adds moments or flights of any session.

In a project, **+ New**, **Load** and **Save** sit in the header. The dimensions to the left of the file selector describe the original flight, including rotation, even when playing a low-resolution copy. Hover over the dimensions for its codec.

Click a moment or crash time to pause on its timestamp in the main player. Use **Review / edit** for the separate moment editor. The status controls apply only to the selected video. The project totals and suggested music length cover all flights.

### Trick tags and crash review

- Click **+ Tag** or **Review / edit** on a moment. Search names such as Split S, Trippy Spin or Inverted Orbit, click **All tricks** to browse the list or enter a custom name and press Enter. Add several tags if needed. Click a chip to remove it. Choose **Save moment** to apply your changes.
- Tags are optional. Older projects work without them. Custom names are stored locally in `~/.fpv-cut/tricks.json` for use across projects. Tags on the moments themselves are saved in the project file.
- When you open a footage folder or project, a background scan starts on the original videos, one flight at a time. Mark footage while it runs, with or without playback copies. Open **Crash review** under the player for the selected video. Click a dashed orange pin to jump to the suspected impact. Select **Review** in the list to inspect it in a separate player.
- **Review** plays the area around the likely impact. Adjust timing, rating and limits if needed, then choose **Confirm crash**. The quick **Confirm** action creates a 3★ Crash moment with two seconds on each side. **Ignore** dismisses the proposal. **Restore ignored for this flight** brings back only the selected video’s dismissed suggestions. Use **Save** to keep your decisions.
- The detector looks for recent sustained motion, an abrupt change and at least two seconds of stillness. It considers short bursts of signal loss, and filters isolated flashes. High and Medium are heuristic indications. Landings can trigger suggestions. Continued tumbling, camera vibration or signal loss can hide an impact. Review the footage and tag missed crashes manually.
- Pending suggestions do not change either edit. **Exclude confirmed crashes** in Edit blocks Crash windows from the long edit. It starts on for new projects. Older projects retain their previous behavior. Shorts have a separate **Include crashes** option.
- Open **Excluded footage** under the player. Use **Set In**, **Set Out**, choose a reason such as OSD or Handling, then **Exclude range**. You can also **Exclude flight** or restore any excluded range. These exclusions apply to Adaptive and shorts. Classic reports a conflict if a cut crosses one. Click **Save** to keep changes.

### Picture format

Goggles often record a 4:3 camera stretched across a 16:9 file, and the file’s dimensions do not show it. Open **Picture format** under the player to see the current frame with its proportions corrected. The setting is per video, is saved in the project and applies to vertical shorts. The long edit is unchanged.

- **Automatic** keeps the recorded shape, except when black borders surround a picture that is neither 4:3 nor 16:9, or for standard-definition captures. Both are treated as a 4:3 camera. The result is written next to the image.
- Choose **4:3** if round objects look wide. A 4:3 picture stretched over a full 16:9 file cannot be detected, so check one frame of each recorder. **16:9**, **As recorded** and **Other…** (5:4, for example) are also available. **Apply to all videos** copies the setting to every flight.
- **Trim black borders** removes borders found across the recording, plus about 1% of the edge where analog recorders leave blank lines. A dark sky is not a border. Turn it off if it cuts into a very dark flight.

### Flight review

Set each flight to **To do** (red), **In progress** (yellow) or **Done** (green). The selector displays a colored dot beside each video. **Flight review** counts Done videos divided by all videos. You can finish a review without marking any moments. At 100% a check appears with a short animation when motion is enabled. Review is optional and never affects shot selection. **Save** keeps your statuses, last selected file, markers, star ratings, locks, edit mode and music accents.

### Pick a song

**Suggested music** updates while you mark footage, even before you choose a song. The range is an estimate for a useful section of music, from 75% to 100% of the unique marked footage. With a minute of marked action, try a section of 45–60 seconds. The shorter end leaves room to tighten cuts. Flight boundaries limit the windows. Overlapping windows count once per file and free shots count too. After the motion scan, Adaptive excludes detected stops and static. Your final duration depends on accent placement, unused shots and extra cuts. A longer song can also work.

Click **Add a track…** in **02 Music** to use a track from any folder. It stays where it is. Or copy it beside your flights or your project and click **Refresh music**. Existing accents stay in place until you confirm a track change.

### Mark and review

1. Select a flight and press **M** at the most important instant of the action. Mark as many moments as you like across your flights. Press **X** to play at double speed. The list follows the time of the flight, and the place of a moment in it decides nothing.
2. Click **Review / edit**. Change the quality, from 1 to 5 stars, here, directly in the list or in Identify. Closing the dialog discards pending changes. Pause on the first clean frame and click **Set In**, then at the end of the move click **Set Out**. You can also enter **Before** and **After** in seconds. Each defaults to 2 seconds. Set Before to 0 to start on the trick. Use **Set trick** to move the sync point within the window, or type a new trick time to shift the window. Check **Replay window** and click **Save moment**.
3. In **02 Music**, choose your track. Press **M** where a trick must land. Switch a moment to **Free shot** to keep it between synced moments without assigning it a drop.
4. Select **03 Edit** to see the matches, unassigned moments and shot counts by file. **Shuffle tied moments** makes another choice between moments of equal quality and energy, in the full edit and in the shorts. The planner may settle on the same cut if it fits better.
5. Click **Preview edit**, then **Render →** and **Export MP4**. The preview follows the export aspect ratio with a maximum long edge of 640 pixels. Both use the original footage. The MP4 uses H.264 at CRF 18 and 30 fps, with AAC music.

On the timeline the white dot follows playback. Click the track to seek, or a pin to pause on its marker. Brighter pins have higher ratings. The faint band shows the preferred window. Lock the window for strict limits. Hover over the pin for times and the rating. In the review dialog, the track zooms to the action for precise seeking. Click **Show full flight** to zoom out. **Quick guide** in the header gives a short walkthrough.

## Delete a flight

Copy every video of your goggles into one folder, then sort in FPV Cut. In **Mark**, **Delete…** moves the flight on screen to the Recycle Bin after a confirmation. Its moments and exclusions leave the project, and the next flight opens. To undo, restore the file from the Recycle Bin and open the project again. Once the project is saved, its moments do not come back. On a drive without a Recycle Bin, Windows warns you that the file would be deleted for good. The last flight of a project cannot be deleted.

## Prepare playback copies

When the player cannot read your videos, as with most HDZero recordings, copies are made on their own as soon as the project opens, together with the crash scan. The flight on screen goes first. While you wait, the time beside the player shows how far its copy is.


Use **Create all playback copies** in **01 Setup**. The selected flight runs first, followed by the other videos. The progress bar shows how many files have been processed. You can start marking footage while copies are being made. A failed file is listed under **Files to retry** and the rest of the batch continues. **Stop after this file** pauses the queue. Start it again to process missing copies. Copies belong to the flight, so all your edits share them. They are in `.fpv-cut/library/copies` in your user folder. You can delete them with FPV Cut closed to reclaim disk space. Leave the `.fpv-cut` folder of a project in place so generated outputs stay out of the media list.

Video copies use H.264 at 30 fps within 960 × 540 pixels, about 0.9 GB for an hour of flight. FPV Cut stops making copies when less than 2 GB would remain on the disk. The small copies made before 0.22 still play, and a better one replaces them when you open the flight. Large MJPEG recordings use reduced-resolution decoding where supported. Return to **01 Setup** to switch between **Use original** and **Use playback copy** for the selected file. A playback error also offers a single-file fix in the player. Click a tick below the player to jump to a marker. The arrow buttons beside the filename switch files.

## 02 · Music

Choose the track here. FPV Cut listens to it once, on your computer, in about ten seconds. Then it knows where the music is calm and where it pushes.

- **The track** — The colour and the white curve show the energy, from **Calm** to **Peak**. The height only shows the loudness. Click to move the playhead. The strip below shows eight seconds around it, with every hit: yellow for the bass and the kick, white for the others. Click a hit to stop right on it.
- **What energy means** — It counts how much the sound moves: kicks, bass, drums, busy melodies. The volume of the file does not matter, so two tracks can be compared. A drum and bass drop is **Peak** and a slow piece without drums is **Calm**, even at the same volume. Heavily distorted guitars move little and can read too low: correct them.
- **Energy of a part** — FPV Cut splits the track where its energy changes. Click a part and choose another level if you hear it differently. **Measured** forgets your correction. **Split at the playhead** lets you treat half of a part differently, and **Join with the part before** undoes it.
- **Music accents** — Press **M** where a trick must land. An accent has no rating: the energy and the kicks of the track say how much it counts. Each accent says what the music does there: **rises to**, **falls to**, or the level it stays in. Accents are optional for shorts. The full edit needs at least one.
- **Found in the track** — The moments where the energy rises or falls and where the bass comes back. Tick **Bass hits** to add the strongest kicks and bass notes. Shorts already use all of them. **+ Accent** makes a trick land there. While the track plays, the last moment reached is highlighted, among these and among your accents.
- **Cutting speed** — The [Pace](#rhythm) of the shorts, and whether it follows the energy. The text shows the shot lengths this gives in your track.

Changing track removes the accents and corrections of the previous one, after asking. **Save** keeps them in the project. The full edit follows the energy at each accent.

## Crash review

Press **C** or **Mark crash** beside Mark moment while playing a flight in Mark. This creates a confirmed 3★ Crash with two seconds on each side. Nearby detections within one second in that flight stay out of the pending list. Use Review / edit to refine the marker.

Choose **Crashes** to loop suspected impacts from every flight. Confirm creates a Crash marker. Ignore dismisses the suggestion. The next clip opens automatically. More clips may appear while scanning continues. The original per-flight controls in Mark still let you adjust timing, retry scans and restore ignored detections. Click Save to keep decisions.

## Identify tricks

Two ratings tell FPV Cut what to do with a moment.

- **Quality**, from 1 to 5 stars, says how good the clip is. It is the same value as in Mark. From 3★ a moment can enter a short, and 4–5★ come first.
- **Energy**, from **Calm** to **Peak**, says where it belongs. It uses the levels of 02 Music. A long, slow flight close to the ground is calm. A fast, complex trick is a peak. FPV Cut suggests a level from the movement on screen around the moment. Click another one to correct it, and **Suggested** to go back. A trick in the open sky moves few pixels and can read too low.

Quality decides first. Among good clips, each goes where the music has the same energy. When none has it, a good clip of the nearest energy is better than a weak clip of the right one. Between equal clips the liveliest comes first, then a draw that does not depend on the order of your list.

Choose **Identify** to loop non-crash moments in file and time order. Click a preset to toggle it, or type a custom name and press Enter. Combine tags as needed. Use Next or Previous to move between clips. The count shows how many moments have at least one tag. Save your project before closing. Both review pages are optional.

## 03 · Edit, 05 · Effects and 06 · Render

**03 Edit** builds and previews the full edit and the shorts. **05 Effects** sets the slow motion, the zoom and the glitch of the shorts. **06 Render** holds everything about the files: layouts, titles and every export. The preview of a short follows you from one step to the other.

During MP4 export the bar tracks encoded frames across all shots. For batches it shows the current file and the total count. Speed and remaining time are estimates based on elapsed time. The bar holds at 99% while files are finalized. Reusing an existing batch can finish immediately.

### Output size

The first video in alphabetical filename order sets the resolution for both the full edit and shorts. Sorting ignores letter case, includes subfolders, and uses the relative path to break ties. The reference video counts even when it has no selected moments. Check **06 Render → Full edit** for its name and dimensions. A 90° or 270° rotation swaps the width and height to match playback. The other shots are fitted into the frame with padding as needed. An unreadable reference must be fixed or moved before reopening the folder.

## Adaptive editing (default)

Mark the tricks and the music. Under **03 Edit**, choose **Adaptive** in the Full edit panel to use the local motion scan. Any flights still waiting for their scan will be checked now. The first pass may take a while, especially on high-resolution recordings. FPV Cut keeps motion and signal analysis in the project’s `.fpv-cut/analysis/` folder across restarts. Keep this folder when moving projects. Missing, invalid or outdated entries are recalculated. Use **Mark footage → Crash review → Reanalyse flight** to force a new scan. It works with FFmpeg alone, without a new Python dependency. Playback copies are optional.

- **Adaptive** treats Before and After as preferences. Open **Review / edit**, check **Lock In / Out** and save to keep a particular trick inside its window. A locked shot may be shortened. Automatic inserts also avoid the locked window and the three seconds on each side. Other parts of that flight can still be used. The original times in your marker file never move automatically.
- **Analog static** is filtered automatically. On the 30 fps output timeline the scanner looks for near-neutral color and dense, irregular grain throughout the central image. It excludes likely signal loss plus 0.1 seconds on both sides. Amber stripes on the flight and review timelines show these ranges after the first scan. The duration shown under **Full edit** includes the safety margin across scanned flights. A marker in these ranges stays editable. The filter applies to auto cuts, synced shots, free shots and extensions, including locked moments. Locking a window prevents extension and does not override the filter.
- A clean monochrome scene can still be selected. Snow mixed with a visible scene or heavily tinted interference may escape detection. A very dense monochrome texture may occasionally be rejected. Check **Play cut** to review selections. The originals remain untouched. **Classic** ignores signal and movement filtering in the long edit. Background crash suggestions remain available.
- For motion, the planner samples the center of the original picture ten times per second. It filters runs of very little image change lasting roughly 0.8 seconds and uses a tighter 0.5-second threshold when picking inserts and trimming energetic shots. It ignores uniform brightness changes and most border overlays. Very slow flight may look static, and vibration, analog interference or moving objects can look like motion. A crash in motion can still appear. Check **Play cut** for the selected range.
- The energy of the track sets the pace, one level higher on a kick. Between two accents on calm parts the planner prefers a longer moving shot. Between two accents on High or Peak parts it aims for extra cuts on gaps of at least 4.5 seconds, often using inserts around 1.8 seconds. Other parts use an intermediate pace. Each trick goes to the accent whose energy suits it. Space, locks and the available motion take priority.
- The search tests several partial sequences at once, tries alternate clips and accents, and can fit free shots into other slots when necessary. Moving footage can fill gaps outside marked windows, even on flights without any markers. Turn off **Use unmarked flights for auto cuts** to limit the search to flights with at least one marker. The planner avoids reusing frames and keeps every matched trick on its assigned accent. If footage runs out, it can use fewer matches and a shorter music range. **Shot sequence** and **Full edit** show these decisions. The search is bounded and does not guarantee a global optimum.
- Blue **Auto cut** rows are extra shots. **Extended** identifies a shot going beyond the preferred window. Use **Play cut** to inspect the actual source range and **Review / edit** to change a marker. Shots skipped for low motion remain editable. If no moving synced moment remains, mark a moving passage or choose **Classic**.
- **Save** remembers the editing mode and locks. Projects without a mode open in Adaptive. Select **Classic** to reproduce the previous workflow.

## Review auto cuts · 0.14.0

Choose Adaptive and mark flight moments and music accents first.

- Review is optional. The percentage tracks the duration of added footage cleared in the current edit. Pending ranges and seconds show what remains to check. Excluded counts past rejections and manual exclusions, including those outside the current edit. **Auto cut** is a whole insert. **Extended in** and **Extended out** are only the extra frames before In and after Out. Both sides of a single shot can appear separately.
- The queue follows the edit. The yellow bar marks the exact range affected. Grey areas show up to half a second of adjacent source footage on each side. Turn off context to see just the addition. Play through advances without approving anything. The player is muted. Use **Preview edit** to hear the music with the actual transitions.
- **K** approves the highlighted source frames. **Pending only** shows just the parts you have yet to check. A shorter cut inside an approved passage stays approved. **Edge tolerance** ignores small changes on overlapping ranges (0.2 s by default). Choose **Off** to review every added frame. Separate passages always need their own approval. Clear **Pending only** to revisit kept shots. Approval does not lock a shot in the edit.
- **X** excludes the highlighted range. The editor first looks for a replacement of equal length, favoring unused flights and keeping other shots in place. If that fails, it rebuilds the edit. Replacements respect your locks, exclusions and the original music accents of retained tricks. If a shorter edit is necessary, check the missing moments and use **Undo last** to go back. Changing markers or shuffling ties can reassign accents.
- **Z** undoes the last review decision. **Space** plays or pauses, **← / →** navigate and **Esc** closes. You can export with pending shots after confirming the warning. Preview and export share the reviewed plan and use originals.
- Close the window and click **Save** to retain decisions in the .fpv project. Rejected ranges stay excluded from Adaptive and shorts. Check **Mark footage → Excluded footage** to restore a range.

## Classic editing

Better moments and stronger parts of the track take priority. Among equally ranked alternatives the planner tries different pairings, including replacement candidates. It favors short actions before close accents, longer actions before wider gaps, and fresh ranges of source footage. Each synced marker stays on its assigned accent. Free shots use some of the space between accents. Move a free shot with its arrows under **Shot sequence** to fill a specific gap, even if the footage comes from a different file. Before and After are hard limits for all shots, including free shots. For a trick at 12 seconds with 0.5 seconds before and 3 after, the planner can only use footage from 11.50 to 15.00 seconds. A cut can be shorter. The planned source range is shown next to each shot. Timing is resolved to the 30 fps output grid. The trick frame itself is always included, even with zero After. If there is a gap, extend a safe edge, add a free shot between the two moments or adjust an accent.

The planner compares a limited number of alternatives to keep marking responsive. **Repeated footage** measures the portion of the proposed edit that shows source frames already used elsewhere in that edit. Showing the same second three times counts two repeated seconds. Zero reuse is green, less than 20% is amber, and 20% or more is red. Different files count as different sources, even if they contain identical images. Add moments from other parts of a flight or from other flights to give the planner more choices. If the footage cannot span the selected accents, the editor explains the spacing problem.

## Fix a gap in Classic

The two red rows in **Shot sequence** surround the first gap. Click **Show moments** to locate them. **Auto-fix** offers available extensions within the total tolerance for this gap (0.5 seconds by default). For example, 11 missing frames at 30 fps need roughly 0.37 seconds. You can extend After, extend Before, or split the time if the footage allows. The first suggestion favors After, to avoid bringing back footage before the next trick.

Compare the proposed source times. **Cancel** keeps your limits. **Apply fix** updates the selected edges, leaves the markers in place and recalculates the sequence. Check for additional gaps and review the extra footage. **Undo last fix** restores the last change until the next edit. If no proposal fits, increase tolerance only if the footage is clean, or add a free shot. **Save** includes accepted changes.

## Build and export shorts

Select **03 Edit**, then **Build shorts →** in the Full edit panel. A long edit can have gaps or remain unrendered. Shorts have their own planner, use all flights, or only the marked ones without **Use unmarked flights for auto cuts**, and always check movement and signal, even if the full edit is in Classic.

1. Choose **1–20 shorts** and a **5–60 second target**. The initial setting is ten shorts of 15 seconds each. The planner aims for ±15% of the target, and never more than ±3 seconds. A shorter track, sparse usable footage or locked limits can force a shorter result.
2. Choose a **Structure**.
   - **Impact** opens on a strong trick, within a second of the first frame and right on a music accent. Moments tagged **Hook** come first. This is the default.
   - **Build-up** orders the tricks from the simplest to the best and ends on it.
   - **Free** lets the music decide, as before 0.16.
3. Set the **Pace** and keep **Speed up between tricks** for the most energy. See [Rhythm](#rhythm) below.
4. Keep **Prefer different tricks** enabled to avoid repeating tags within each short. A new 4★ move can beat a repeated 5★ move. Multi-tag moments are compared on their shared tags. Untagged moments remain eligible.
5. **Use fresh moments first** gives unused moments priority across the batch. The planner prefers 4–5★ footage in that pool, then 3★ support. Moments rated 1–2★ stay out. When fresh choices run out it can reuse moments. Turn off this preference to prioritize the strongest moments even if they appeared earlier. In a batch, the strongest moments are shared out: each short has one of its own, and the last shorts are as good as the first.
6. **Include crashes** starts off. Every Crash window is blocked, including for automatic inserts and extended shots. Overlapping markers inside that window can also be excluded. Checking the box lets eligible crash markers compete by the same ratings and tags as other shots. They have no fixed position. For a confirmed impact right at a stop, the planner can keep a brief tail. Signal loss stays excluded.
7. Press **Build shorts**. Use the list to inspect each sequence, source ranges, tags, ratings, shared moments and music times. Times refer to the original music track. Each short takes another part of the track as long as there is enough music. At least one eligible synced moment is needed. The **Calm** pace also needs a marked accent. Free shots do not consume accents. When there are too few suitable accents, extra marked moments can appear between them. The sequence identifies these separately from automatic inserts.
8. **Preview short** renders the selected sequence with any available playback copies and uses the originals for missing copies. It includes the soundtrack. **Preview all** does the same for the whole batch, and a second click stops it. Use **01 Setup** to prepare copies. Rebuilding after changing settings or editing a moment invalidates the previous selection.
9. **Render →**, then **Export shorts** writes the complete batch from the original media to the project's **Shorts** folder. Each file appears there as soon as it is ready. Untick a short to leave it out. Exporting again only renders what changed, under a new name if the first file is still there. Without a named project you get a ZIP instead. Shorts are 1080 × 1920, 30 fps H.264, always with your music in AAC.

The planner keeps the requested count when a feasible sequence exists. Check **Review** flags for weaker ratings, repeated footage and duration compromises. **Variant of Short 02** means that both have the same main trick: post one of them, or leave a few days between them. With very little material, some sequences can be similar or identical. If there is no usable moment, FPV Cut explains what to change. Finished sequences are kept with the project, so an unchanged project shows them again at once. Previews are temporary. Exporting `.ts` flights needs temporary copies on the disk of your system. FPV Cut removes the oldest ones when less than 2 GB would remain.

### Seamless loop

A video that starts again without a visible cut is often watched twice. **Seamless loop** starts on.

- One continuous shot is cut in two. The short opens on its second half, with the trick, and ends on the first half, its approach. In a **Build-up**, the short ends on the best trick and opens on what follows it.
- When the track has a steady beat, the short lasts a whole number of bars, so the music comes back on the beat. The text above the sequence says after how many. Otherwise only the picture loops, and the sound blends in less than a tenth of a second.
- The sequence shows both ends: **Leads back to the start** or **Goes on from the end**. They have no **Replace** button, because another passage would break the loop. **Exclude** still works and builds the batch again.
- A trick locked too tightly, or right after an excluded passage, has no clean approach. The short then ends as before, and a note says so.
- The preview plays in a loop. Your browser can pause for an instant when it starts again. The exported file has no pause of its own.

**Calm** follows only your accents and does not loop.

### Rhythm

From **Relaxed** up, every cut falls on a hit of the track, and so does every trick. Hits of the bass and the kick count most. An accent you marked always wins over a hit nearby.

**Follow the energy of the music** starts on. The pace you choose then applies to the strongest parts, and calmer parts get longer shots: about 1.4 times longer at **Medium**, up to 4 times at **Calm**. Speed-ups and zooms soften too, calm parts prefer flowing footage and each trick goes to a part of its own energy. When the music falls, a cut marks it and longer shots follow. Turn it off to keep one pace from start to end. When your flights have no long enough passages, shots are shortened a little.

| Pace | Average shot on the strongest parts | Highest speed |
| --- | ---: | ---: |
| **Calm** | 4 s | normal. Only your accents count, as in 0.16 |
| **Relaxed** | 2.6 s | ×1.4 |
| **Lively** | 2 s | ×1.8 |
| **Punchy** (default) | 1.4 s | ×2.15 |
| **Frantic** | 0.75 s | ×2.4 |

- Shots alternate between long, medium and quick ones. The tricks prefer the long ones.
- **Speed up between tricks** starts a shot fast, returns to normal speed on the trick and leaves faster. A calm approach is sped up more than a wild one. The sequence shows the average speed of a shot, such as ×1.3.
- Tricks alone rarely fill a quick short. The other shots are **Auto cuts**, chosen for their movement and placed so that the liveliest instant is on the beat. They stay clear of suspected crashes, of what follows the last one, and of the start and end of a recording. Replace or exclude the ones you do not like.
- The tempo shown above the sequence is a guide. A track at 90 can read as 180. The cuts follow the hits, not this number.
- A track without clear hits, or too little moving footage, gives longer shots. A note says so.

### Adjust one short

The other shorts of the batch keep their sequence.

- **Opens with** puts a chosen moment first, on an accent. **Structure** overrides the batch. Changing either one gives a new sequence, so replaced cuts and outer videos of that short start over.
- In **Shot sequence**, **Replace** swaps an auto cut for another moving passage of the same length, in this short only. **Restore replaced cuts** brings the first ones back.
- **Exclude** bans the passage from shorts and from the long edit, then builds the batch again. Restore it in **◎ Moments → Excluded footage**.
- In **Focus and Triptych**, the sequence also lists the videos **▲ Top** and **▼ Bottom**, under the shot they appear with. During the preview, what is on screen is highlighted. **Replace**, **Exclude** and the other buttons work on each of them.
- Click a time in the sequence to jump there in the preview.

### Review your shorts

**04 Review** plays the shorts you built, one shot at a time, with their music. Each shot plays to its end and waits there. Your verdict starts the next one.

| Key | Verdict | In the next round |
| --- | --- | --- |
| **1** | Bad | Goes away, and never comes back in this edit |
| **2** | Good | Meets a challenger, until something is super here |
| **3** | Super, picture and music together | Stays locked on this moment of the music |
| **→** | No opinion, next shot | Meets a challenger too |
| **←** and **Space** | Previous shot, play or see again | |
| **K** and **L** | The shot starts 0.1 s earlier or later in its flight | |
| **H** | This short is a favourite, two at most | It is the base of the next round |

- You can press a key while the shot plays: the verdict counts and the music goes on without a stop. Untick **Pause after each shot** to watch the whole short in one go.
- A shot that is right but starts or ends a little too early or too late needs no other round. **K** and **L** shift it by 0.1 s in its flight, up to 5 seconds, and it plays again with its music. Several quick presses add up. The music, the cuts and the length of the shot stay, and so do the other shots. Only the first and the last shot of a seamless loop move together, because they are one. Then press **3** to lock it. The number between the two buttons shows the shift. Click it to go back to the first timing. A shot that was shifted waits for a new verdict, and keeps its timing in the next rounds and in the export. It stops at the ends of the flight, at footage you excluded and at passages already in the same short.
- When a short loops, its first and last shot are one shot, so they share one verdict: rate either one and the other follows. They carry a **Loop** label.
- **Build round 2** improves your favourites. They keep their music, cuts and rhythm. Every shot that is not super meets something new: first the super shots of your other shorts, then footage you have not seen, where tricks and flights like your super ones come first. A good shot stays when nothing else fits. A shot you did not judge stays too, unless a super one fits there. Both ends of a seamless loop change together. New shots carry a label and wait for your verdict, because a super shot must also work with its new music.
- **Put the earlier shot back**, or **B**, undoes one new shot that is no better. A shot you judged bad does not return.
- **Before** shows the version you started from. **Drafts** and every round stay in the project, and you can go back to any of them. A round never changes when you change a setting. It needs the track it was cut on.
- **Other drafts** builds a new set, without what you judged bad.
- **Finish** goes on to the effects. When your verdicts say something clear about a marked trick, FPV Cut first suggests one star more or less in the library. Untick what you disagree with. The ratings of this edit never change.
- **05 Effects** and **06 Render** work on the round that is open in Review. **Build shorts** in 03 Edit starts again from drafts and keeps your rounds.

### Effects

**05 Effects** applies to all your shorts. Cuts, tricks and music stay in place, so nothing is rebuilt. Pick a short and preview it there. The full edit has no effects.

- **Slow motion** shows the landing of a trick at half speed, then returns to normal. The shot keeps its length and simply shows a little less of the flight. It applies to marked tricks of **High** or **Peak** energy, in flights recorded at 60 pictures per second, so every picture is a real one. **Length** goes from **Short** to **Long**. The page lists where the chosen short slows down. Shots that are too short, and the place where a loop joins, keep their speed. In a preview, a flight whose original is not ready yet uses its playback copy, which moves less smoothly than the export.
- **Zoom on impact** enlarges the middle picture when the action lands, by 7, 12 or 19%, then lets go. Each cut gets a smaller one.
- **Glitch** is described below.

### Vertical layouts

In **06 Render**, tick one or more **Layouts** for every short, or the boxes of one short under **Your files**. Each ticked layout becomes its own file, such as `Night Flight_01_focus.mp4` and `Night Flight_01_triptych.mp4`. Use **View** to switch between versions. The shot sequence and its sync stay the same, so there is nothing to rebuild. Save keeps your choices as long as the sequence does not change.

| Layout | Picture | Width kept, 4:3 camera | Width kept, 16:9 camera |
| --- | --- | ---: | ---: |
| **Focus** (default) | Trick on the middle half. The same picture, dark and blurred, extends above and below | 84% | 63% |
| **Focus and Triptych** | Focus on the tricks. In between, the trick shot on the middle third with slow footage above and below. The widths are those of the Triptych passages | 100%, with 21% of the height cropped | 95% |
| **First video’s frame** | Shape and resolution of the first video, as before 0.15. Other shapes get black bars | 100% | 100% |

Every shot fills its band without stretching or bars, even when a short mixes formats. The crop is centred.

**Layout changes** sets how often the short alternates. A Triptych passage leads up to a trick and ends exactly on it, so the picture grows with the action. A trick is never shown in Triptych. Only the layout changes: tricks, cuts and music are the same frame for frame as in the Focus version.

| Slider | What happens |
| --- | --- |
| **Rare**, **Now and then** | A passage before some of the strongest tricks |
| **Every trick** (default) | A passage before each trick, or an accent on a strong part, when a cut or an accent gives it at least one second |
| **Often**, **Very often** | More changes in between, on your accents and on the hits of the track. At the **Calm** pace, on even parts of the time between two accents |

The slider under **Look** applies to every short. The one under the preview changes a single short. The strip below it shows the Triptych passages in blue. Click it to jump there in the preview. For no change at all, tick **Focus** instead.

**More contrast** gives the middle picture deeper blacks and stronger colours. The outer bands stay as they are. Neither applies to the full edit.

**Glitch** marks the first frame, the cuts, the changes of layout, the drops and the end with a burst of five to eight frames. Colours split by a few pixels, some lines slip and the grain rises, softer on calm music. Nothing glitches from one frame before a trick lands to a fifth of a second after it. Bursts are at least a third of a second apart and do not change the brightness. A trace of grain stays between them. The preview shows the same bursts as the export. **Glitch strength** goes from **Light** to **Extreme**: colours split further, more and thicker lines slip, grain and bursts grow. **Medium** is the default. Files are two to four times larger with it.

**Show the title** writes the series and an episode number at the top right as one word, such as WHOOP_SESSION_017, in the colour you choose. The first short takes the number in **First episode**, the next ones follow. Untick it, or leave the series empty, for no title. After an export, your next new project starts with the same series and the next free number.

**Opening text**, under the preview, belongs to one short. It appears above the picture for the first two to three seconds and leaves with a glitch. Use 40 characters at most, without emoji. **Use this picture as cover** saves the frame on screen as a JPG beside the video, always with the opening text. Each layout you export gets its own cover. Upload it as the cover where the app accepts an image, or pick the same moment in the app.

The footage above and below is listed in the **Shot sequence** of 03 Edit and under **Outer videos** here. FPV Cut searches for little movement in the flights where you marked a moment of 3★ or more that is not a crash, preferably within 30 seconds of one. It stays 5 seconds away from your exclusions, and clear of Crash windows, signal loss, the seconds after a possible crash, the end of each flight and every frame already used in that short. Recordings at 50 fps or more play at half speed, slower ones at normal speed. Footage in flight comes before a drone that hardly moves on the ground. When nothing is calm enough, the band shows the blurred main picture. The measure is the amount of change, so check the preview: it cannot recognise a room, an on-screen menu or a slow roll.

- **Replace** moves to the next calm passage. **Exclude** bans the passage from shorts and from the long edit, and builds the batch again. **Choose…** takes any flight and start time. **Blur** shows the main picture. **Automatic** restores the original choice.
- Your picks may be faster or repeat footage, but never cross an exclusion.

**App overlay** sketches the icons and texts TikTok, Reels and Shorts draw over a video. Your picture is not cropped. Keep the important action away from them. Positions are approximate and vary with the phone and the caption. The overlay is never exported. A preview made from playback copies is less smooth than the export.

## Local checks

Run `python -m unittest discover -v` in the extracted folder to exercise the planner, detection, project compatibility, playback copies and real FFmpeg exports. Tests use temporary folders.

## Releases

Open **Changelog** at the bottom of the editor. For each new iteration, update `VERSION` in `fpvcut/app.py` and add an entry to the changelog.
