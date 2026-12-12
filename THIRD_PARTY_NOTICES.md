# Third-party material in Emognition

Emognition's own code is licensed under the GNU AGPL-3.0-or-later (see
[LICENSE](LICENSE)). The material below ships with it under its own terms,
which are not changed by Emognition's licence.

## RAVDESS sample clips (`assets/audiovisual/`)

Sixteen audiovisual recordings (two actors, eight emotions; a video and its
sound file each) from **The Ryerson Audio-Visual Database of Emotional Speech and
Song (RAVDESS)** by Steven R. Livingstone and Frank A. Russo.

- **Source:** https://zenodo.org/records/1188976 (DOI
  [10.5281/zenodo.1188976](https://doi.org/10.5281/zenodo.1188976)); the full
  database is there.
- **Licence:** [Creative Commons Attribution-NonCommercial-ShareAlike 4.0
  International (CC BY-NC-SA 4.0)](https://creativecommons.org/licenses/by-nc-sa/4.0/).
  Non-commercial use only; credit the authors; share adaptations under the same
  licence. Commercial licences are available from the authors.
- **Changes:** the videos were re-encoded smaller (H.264, every frame and frame
  time kept, their sound tracks copied unchanged); the `.wav` files are
  byte-for-byte copies; all files were renamed to Emognition's names.
  `assets/audiovisual/README.md` gives the details, and `files.tsv` each
  file's original name.
- **Also in the documentation:** `docs/screenshots/experiment_av.png` and
  `docs/screenshots/calibration_clips.png` show frames of these clips, under
  the same licence.
- **Cite:** Livingstone SR, Russo FA (2018). The Ryerson Audio-Visual Database
  of Emotional Speech and Song (RAVDESS): A dynamic, multimodal set of facial
  and vocal expressions in North American English. *PLoS ONE* 13(5): e0196391.
  https://doi.org/10.1371/journal.pone.0196391

## FFmpeg (the `ffmpeg` program in the downloads)

Emognition reads video stimuli with [FFmpeg](https://ffmpeg.org), which it runs
as a separate program; no FFmpeg code is linked into Emognition. The program
comes from [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) 0.6.0
(itself BSD-2-Clause), whose wheels carry a ready-built FFmpeg for each
system: on Linux, John Van Sickle's static build of FFmpeg 7.0.2
(https://johnvansickle.com/ffmpeg/); on Windows, gyan.dev's "essentials" build
of FFmpeg 7.1 (https://www.gyan.dev/ffmpeg/builds/); on macOS, FFmpeg 7.1.

- **Licence:** FFmpeg is licensed under the GNU LGPL 2.1 or later, and a build
  configured with `--enable-gpl` under the GNU GPL — version 3 or later when
  also configured with `--enable-version3`, as the Linux build is. Running
  `ffmpeg -version` prints a build's configuration. See
  https://ffmpeg.org/legal.html.
- **Source code:** every FFmpeg release's source is at
  https://ffmpeg.org/releases/ (7.0.2 and 7.1 included); the builders publish
  how their builds are made.
- In the downloads it is `_internal/imageio_ffmpeg/binaries/ffmpeg-*` inside the
  `emognition` folder. A lab can use its own ffmpeg instead by setting the
  `IMAGEIO_FFMPEG_EXE` environment variable to its path.
