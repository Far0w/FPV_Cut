# FPV Cut ⚡ v0.27.1

**Land the trick. Hit the drop.**

Turn a card full of FPV footage into a music-synced edit or a batch of vertical shorts for TikTok, Reels and YouTube Shorts. FPV Cut runs on your computer, as a Windows application or in your browser, and keeps your flights on your machine.

[**Download ZIP**](https://github.com/Far0w/FPV_Cut/archive/refs/heads/main.zip) · [Pilot’s guide](docs/guide.md) · [What’s new](CHANGELOG.md)

![FPV Cut’s Edit screen showing the shot sequence, four automatic ranges to review and MP4 export controls](docs/fpv-cut-edit.webp)

## From DVR to drop

Start from **Home**: open an edit, or browse the **Library**, where the flights and moments of all your sessions are together. Your videos stay where they are.

1. **Mark the good stuff.** Add a folder of MOV or HDZero DVR footage (`.ts`) to the library and open a session. No project needed. Press **M** on your best moves, and **C** to mark a confirmed crash. Play at double speed with **X**, and send useless flights to the Recycle Bin.
2. **Check the flight log.** Review possible crashes across all flights. Then give each moment a quality and an energy, which FPV Cut suggests, and tag your tricks. Set places and correct dates for many clips at once. Filter and sort them by quality, energy, date, place or trick, and see how many projects each one is in.
3. **Pick your moments.** From one session or from a whole year, press **K** for the key moments and **F** for the filler, then create the edit. Key moments go first.
4. **Read the music.** Pick your track in **02 Music** and see its energy, its drops and every kick. Correct what you hear differently, and mark the beats that must be hit.
5. **Let Adaptive fill the gaps.** It looks for moving footage across flights, skips likely signal loss and keeps your tricks on beat.
6. **Be picky.** Review the extra shots with **K** to keep, **X** to replace and **Z** to undo. Save your picks in a `.fpv` project.
7. **Judge what you see.** In **04 Review**, each shot of your shorts plays and stops at its end. Press **1** for bad, **2** for good or **3** for super, and the next one starts. Starts a little too early? **K** and **L** shift it by 0.1 s. Choose a favourite with **H** and build another round: super shots stay, and the others meet something new until every shot is a match.
8. **Add the punch.** In **05 Effects**, slow the fast tricks, zoom in as they land and set the glitch.
9. **Send it.** In **06 Render**, pick a layout and export the full MP4 or a batch of shorts, always with your music. Watch them again from the edit or from the library. More on the [roadmap](docs/FPV-Cut-Roadmap.pdf).

## Made for the vertical feed

Build up to twenty shorts of 5 to 60 seconds from the same edit, ten by default. Your best tricks are shared out, so each short opens on its own. FPV Cut listens to your track, finds its hits and measures its energy. Every cut lands on a hit, fast when the music pushes and longer when it breathes. Your best clips come first, each where the music has the same energy: wild tricks on the peaks, long low passes on the calm parts. The **Pace** slider goes from calm to frantic. The picture races towards each trick, slows down as it lands and punches in on the beat. **Impact** opens right on a trick, **Build-up** keeps the best one for last. Each gets its own shots and its own part of the track, and exports as an MP4 at 1080 × 1920 and 30 fps.

| Layout | What you get |
| --- | --- |
| **Focus** (default) | The trick fills the middle half. The same picture, dark and blurred, extends above and below. |
| **Focus and Triptych** | Two slow shots join above and below on the way to a trick, then the trick lands in Focus. A slider sets how often. |
| **First video’s frame** | The shape and resolution of your first video, instead of 1080 × 1920. |

- **Made to be watched twice.** The last shot runs straight into the first one and the music comes back on the beat, so the video starts again without a visible cut.
- **A batch in two clicks.** Preview all the shorts, untick the ones you do not want and export. Each file lands in your project as soon as it is ready.
- **One short, several versions.** Tick more than one layout and each becomes its own file.
- **Your own look.** A glitch marks the cuts, the changes of layout and the drops, and leaves every trick clean. A slider takes it from light to extreme. Add a title with episode numbers, such as WHOOP_SESSION_017, a short opening text and a cover image.
- **Real slow motion.** Fast tricks land at half speed when the flight has 60 pictures per second, without moving a single cut.
- **Any goggles, any ratio.** Mix 4:3 and 16:9 flights in vertical shorts without stretching them. FPV Cut trims black borders and proposes a camera format, which you can correct per flight.
- **Check before you post.** Preview roughly where TikTok, Instagram Reels and YouTube Shorts put their icons and text. The overlay is never exported.

You upload the files yourself. FPV Cut never connects to your accounts. Details in the [guide](docs/guide.md#vertical-layouts).

## Take it for a spin

**On Windows**, run the installer, `FPV-Cut-Setup-0-26-0.exe`, and start FPV Cut from the Start menu. Nothing else to install. Details in the [guide](docs/guide.md#windows-application).

**From the ZIP**, on any system, extract it and install **Python 3.9+**. If FFmpeg is already on your PATH, skip the middle column.

| System | Get FFmpeg | Launch |
| --- | --- | --- |
| Windows | `py -3 -m pip install imageio-ffmpeg` | `Start-Windows.bat` |
| macOS | `python3 -m pip install imageio-ffmpeg` | `Start-Mac.command` |
| Linux | Use your package manager | `python3 app.py` |

Keep the terminal open. In both cases, start with **Open library → Add a folder…** and choose your flights.

[Contribute](CONTRIBUTING.md) · [Backlog](docs/FPV-Cut-Backlog.md) · License pending
