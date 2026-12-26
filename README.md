# FPV Cut ⚡ v0.15.0

**Land the trick. Hit the drop.**

Turn a card full of FPV footage into a music-synced edit or a batch of short clips. FPV Cut runs locally in your browser and keeps your flights on your machine.

[**Download ZIP**](https://github.com/Far0w/FPV_Cut/archive/refs/heads/main.zip) · [Pilot’s guide](docs/guide.md) · [What’s new](CHANGELOG.md)

![FPV Cut’s Edit screen showing the shot sequence, four automatic ranges to review and MP4 export controls](docs/fpv-cut-edit.webp)

## From DVR to drop

1. **Mark the good stuff.** Load MOV or HDZero DVR footage (`.ts`). Press **M** on your best moves, then on the beats you want them to hit. Press **C** to mark a confirmed crash.
2. **Check the flight log.** Review possible crashes across all flights and tag tricks in a looping player. Both steps are optional.
3. **Let Adaptive fill the gaps.** It looks for moving footage across flights, skips likely signal loss and keeps your tricks on beat.
4. **Be picky.** Review the extra shots with **K** to keep, **X** to replace and **Z** to undo. Save your picks in a `.fpv` project.
5. **Send it.** Export the full MP4 or build up to five vertical shorts (1080 × 1920). **Focus** keeps the trick large, **Triptych** adds slow footage above and below. Mix 4:3 and 16:9 flights without stretching them. More on the [roadmap](docs/FPV-Cut-Roadmap.pdf).

## Take it for a spin

Extract the ZIP and install **Python 3.9+**. If FFmpeg is already on your PATH, skip the middle column.

| System | Get FFmpeg | Launch |
| --- | --- | --- |
| Windows | `py -3 -m pip install imageio-ffmpeg` | `Start-Windows.bat` |
| macOS | `python3 -m pip install imageio-ffmpeg` | `Start-Mac.command` |
| Linux | Use your package manager | `python3 app.py` |

Keep the terminal open. Click **Try auto cuts demo → 05 Edit → Review auto cuts**, then press **X** and watch the shot list change. No goggles required.

[Contribute](CONTRIBUTING.md) · [Backlog](docs/FPV-Cut-Backlog.md) · License pending
