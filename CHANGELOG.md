# Changelog

Notable changes to Emognition, the PsychoPy port. Downloads for each version are
on the [Releases page](https://github.com/mhozan/Emognition/releases); the
release notes there repeat the version's section below.

## 3.0.0-alpha.4 — 2026-12-12

### Calibration
- **Padding, the other side of trimming.** *Loudness & trim* now **sets** the
  silence around the speech (**Set silence** *before the speech to* … *after it
  to* …): a silence longer than its margin is trimmed down to it, as before,
  and one that is shorter — a recording cut close to the word — is padded up
  to it with silence. Every calibrated clip then has the same lead-in and the
  same pause after its last word, so the reaction time from the end of the
  file counts from the same moment for each. (Before, a clip with less than
  its margin kept what it had.) Each side still has its own tick and its own
  margin; an unticked side is left exactly as recorded.
- A stimulus with a video is trimmed but never padded: there is no picture to
  show under added silence. One that stays short of its margin says so in the
  table's Note.
- Padding gives a recording its margin; it can't give back a sound that was
  cut off. *Clip check* flags those in the folder as recorded (*Speech at the
  edge*): look there first, because a calibrated copy no longer shows it.
- The status line says what is trimmed and what is added; `calibration.json`
  records `padded`, and for each file `lead_pad_s` and `tail_pad_s` beside its
  trims. `scripts/calibrate_audio.py` lists each clip's silence as cut (−) or
  added (+).

## 3.0.0-alpha.3 — 2026-12-12

### Audiovisual stimuli
- **A talking face with its voice.** A stimulus can be a video, with its sound
  in a `.wav` of the same name or in the video itself. The setup window's
  **Present** shows a folder with videos as **Audiovisual** (the default),
  **Audio only** or **Video only** (the picture, silent; `--modality`); stimuli
  that can't be shown that way are left out and counted.
- **In sync, and checked.** The sound is scheduled for the screen refresh that
  shows the first frame, and the RT clock starts there; each refresh shows the
  frame due at its middle. Every trial records how late its first frame came;
  the reports sum up late refreshes and skipped frames. `--av-offset-ms` makes
  up for a display's measured lag.
- **One rule places the sound** in its video, for sessions and calibration
  alike: a sound file starts with the first frame unless `calibration.json`
  says otherwise, and a pair whose lengths disagree is refused, by name, before
  the session starts.
- **Bundled samples:** sixteen audiovisual clips from
  [RAVDESS](https://zenodo.org/records/1188976) (two actors, its eight emotions;
  Livingstone & Russo, 2018; CC BY-NC-SA 4.0, non-commercial use), each a video
  and its lossless sound file. The setup window's *Bundled examples* line
  picks them.

### Eight emotions
- **Calm, disgusted and surprised** join the original five, as codes 6, 7 and 8
  (1–5 are unchanged), each with a face drawn in the original's hand: the set
  RAVDESS has, which also covers CREMA-D, SAVEE, eNTERFACE'05 and JAVMEPS. File
  names say `emotion-calm`, `-disgusted`, `-surprised` (or `disgust`,
  `surprise`), and legacy names `_cal_`, `_dis_`, `_sur_`.
- A session tests the emotions ticked in the setup window; the three new ones
  are ticked for you when the stimulus folder has such clips. The command line
  takes `--emotions all` (the default stays the original five).
- **Your own names.** *Calibration & settings → Emotions & keys* lists the eight emotions and lets
  you call each by your own word (*fearful* for scared): shown under its face
  (Caption: English), in prompts, in the monitor and in every report
  (`--emotion-name`). Codes and file names don't change.
- The reports' tables cover the original five, plus any of the new three that
  was played or chosen: a session of the original five looks as before.

### The answer faces
- **On a circle, equally far.** The faces are round buttons on a circle at the
  right of the screen, and the pointer is put at its centre when the answer
  opens (it is hidden while a clip plays): no face is quicker to reach with the
  mouse than another. *Setup → Faces* (`--layout`) keeps the original's column
  as an option; an interrupted session from before resumes in its column.
- The reports record the layout and how many mouse answers began at the
  circle's centre, and the per-trial CSV whether each answer was a click or a
  key (`answered_with`). On a Wayland desktop, where a program can only ask
  for the pointer to be moved, the request is put in the form the desktop
  honours (a display scaled to 125 % wants half the coordinates) and checked
  against the desktop's reply. Where a desktop moves no pointers at all, a round
  button at the circle's centre, clicked before each clip, takes over.
- A round button's face is in its middle, with or without a caption: the word
  follows the bottom of the rim.
- **Key numbers are optional.** *Setup → Key numbers* puts the answer keys'
  numbers on the faces, square or round, or leaves them off
  (`--no-key-numbers`); the keys work either way.

### Keys
- **Your own keys.** *Calibration & settings → Emotions & keys* gives each emotion's
  answer, Replay and Begin/Next a key or shortcut of your choice — Ctrl+5, F9,
  a numeric-keypad key (`--key ACTION=KEY`) — so that a response pad, whose
  buttons send whatever keys it was programmed with, can answer. Click a Key
  field and press the key or the pad's button.
- Your key replaces the usual one (the face's number, R, Space or Enter), and
  a face with a key of its own shows no number. **P**, **Esc**, **Y** and
  **N** stay the experimenter's. Only keys that arrive under the same name on
  Linux, macOS and Windows are taken (no Shift with a digit, no Ctrl+Alt), and
  two actions that would share a key are refused, by name, before the session
  starts.
- The session's `.json` records each answer's key and what Replay and
  Begin/Next answered to.

### Stimuli
- **Import database…** (beside Browse in the setup window, in Calibration →
  Stimuli, or `scripts/import_database.py`) copies a downloaded RAVDESS or
  CREMA-D — straight from its zip files — into Emognition's names, with each
  file's original name, the licence and the citation beside the copies. The
  download is never changed. Started from the setup window, the copy becomes
  the Stimulus folder.
- A guide to published databases (RAVDESS, CREMA-D, JAVMEPS, SAVEE, eNTERFACE'05,
  MEAD, GEMEP, IEMOCAP, MSP-IMPROV), with their access terms as checked, in the
  Calibration window's help and in `docs/stimulus-databases.md`.
- BIDS-style names take `sentence-` and `voice-`; `emotion-fearful` is scared;
  a name with an emotion Emognition has no face for (contempt, boredom…) is
  listed as "not one of Emognition's emotions".
- Renaming to BIDS style renames a video and its sound file together, after a
  confirmation. Hidden files (macOS `._` companions) are skipped everywhere.

### Setup window
- New defaults: English captions, replays allowed (up to 5 per trial), no key
  numbers on the faces, Volume 1.0. *Reset to defaults* goes back to these; it
  keeps the folders, the experimenter and the Volume. A new installation's
  experimenter is "MH", the initials of Emognition's creator. (The command
  line keeps its own defaults, so existing command lines mean what they meant.)
- **Nothing in the window moves** when a box is ticked or a list chosen from:
  **Present** is always there (greyed out at Audio only for a folder without
  videos), *Retry until correct* stays in its place (greyed out outside
  Practice), the options that come and go keep their room, the Proceed button
  keeps its width, and the line under the Stimulus folder always has room for
  two lines.
- Every drop-down is a short list under its box that scrolls (Background's
  forty pictures used to open as a menu as tall as the screen), with roomier
  rows; **Caption** offers English (default), Spanish, Chinese (Traditional)
  and None.
- The **Calibration...** button is now **Calibration & settings...**: the
  window it opens also holds your names and keys for the emotions.
- The bundled stimulus sets are a line of links under the stimulus count
  (*Bundled examples: sound clips · audiovisual clips*) instead of a *Samples*
  button between Browse and Import database.

### Calibration
- **Each adjustment has its own tick**: equalise the level, trim the silence
  before the speech, trim the silence after it. Untick what you don't want
  (only the level, say, leaving every clip's lead-in as recorded). The two
  trims are set separately, each with its own margin of silence to keep.
  `calibration.json` records which were made and with what margins
  (`normalized`, `trimmed_start`, `trimmed_end`, `pad_s`, `pad_end_s`).
  `scripts/calibrate_audio.py` has `--no-trim-start`, `--no-trim-end` and
  `--pad-end-ms`.
- The tabs hold still: each status line always has room for two lines, so the
  charts and tables under it no longer jump as a preview comes in, and a new
  preview leaves the help panel and the table scrolled where they were. Long
  file names end in an ellipsis (the whole name in a tooltip), so the tables'
  other columns show.
- **Use for sessions** makes the folder Calibration is looking at the setup
  window's Stimulus folder: beside the folder at the top, and after Apply for
  the calibrated copies.
- A video is calibrated through its sound and copied unchanged; trimming cuts
  sound and picture together (`calibration.json` records where the sound
  starts). The padding kept around the speech can be set; **Cancel** stops an
  Apply.
- **Clip check** lists every stimulus's sound, with a Video column, flags for a
  pair out of step or a silent video track, the selected clip's frames on the
  waveform's time axis, and how the video's own sound lines up.

### Data and reports
- Report rows **Presentation**, **Stimulus folder** (was Audio folder) and
  **Stimulus source** (from the folder's `dataset_description.json`); the
  per-trial CSV ends with `video_file`, `modality`, `video_late_start_ms`.
- The autosave log (version 2) keeps each trial's video; an older log resumes
  as sound only.
- `--stimulus-dir` (`--audio-dir` still works).

### Fixes
- Loudness & trim: a preview overtaken by a change of settings (a box ticked
  while it was being worked out) was shown as current, and Apply would have
  written it. Each preview now knows the settings it was made for.
- The **Import a database** dialog and the setup window grow to hold their
  text: what the dialog says about a download (the plan, the licence, the
  citation) used to squeeze its fields and buttons onto each other, and a long
  message under the Stimulus folder was cut off.
- The words under the faces are set the same way on every system (without
  kerning), so a name of your own is spaced exactly like the bundled words on
  Windows, macOS and Linux alike. The bundled English and Spanish words moved
  by a pixel here and there.
- The HTML report's details card kept one column outside its border when the
  stimulus folder's path was long; long values now wrap, and the five summary
  tiles share one row.
- A missing or empty stimulus folder is a plain message, not a traceback.
- The Clip check's Play button showed the SPL tone's tooltip.

### Downloads
- The bundles include ffmpeg (from imageio-ffmpeg; GPL) and the samples: about
  42 MB more per download (on Linux: 29 MB of ffmpeg, 12 MB of samples).
  `--selfcheck` writes, decodes and reads a test video with the bundle's own
  ffmpeg.

## 3.0.0-alpha.2 — 2026-10-27

### Downloads
- **Mac with Apple silicon**: a native build (M1 or later, macOS 14 or newer),
  alongside Windows and Linux.

### Sessions
- Modes named for what they do: **Familiarization** (was passive training),
  **Practice** (was active training; it can retry until correct, as the
  original did) and **Test**. The command line and the logs keep the old values.
- A **Begin** screen; the session's start time and duration count from it.
- Calm **background pictures**: a gradient by default, 30 bundled scenes, your
  own pictures, or a slideshow.
- Crisp emoticon and replay buttons; captions in English, Spanish or
  Traditional Chinese (Noto Sans), or none.
- Opt-in pacing: a *Next* button between trials, a progress star every N
  trials, a break screen every N trials.
- **P** pauses and **Esc** asks before quitting; an interrupted trial is played
  again.
- A per-trial **replay limit** (replays are off by default).
- A balanced shuffle (at most N of one emotion in a row), reproducible from the
  recorded random seed.

### Data and reports
- Every trial is saved the moment it ends, and an interrupted session
  **resumes** where it stopped.
- A second reaction time, from the **end of speech**, next to the file-offset RT.
- A JSON sidecar per session with its settings, seed and timing checks.
- Reports add the unbiased hit rate, Cohen's kappa, RT spread and row-percent
  confusion matrices; the HTML, PDF, Excel and CSV reports agree with each other.
- Exports neutralise spreadsheet formulas.

### Setup window
- Organised into groups, with a tooltip on every control; options that don't
  apply are hidden.
- BIDS-style participant IDs (`sub-001`), filled in with the next free number;
  an ID that already has reports can be amended, reused or edited.
- Settings are remembered, and **Reset to defaults** restores them;
  **Resume…** lists interrupted sessions and **Clear…** sets them aside.

### Calibration window (new)
- **Stimuli**: what each file name says, the number of clips per emotion and
  speaker sex, a `stimuli.tsv` manifest, and BIDS-style renaming.
- **Clip check**: every clip quick-checked into a table, with flags for
  clipping, DC offset, a low level, noise and cut-off speech; the selected clip
  in full (waveform, spectrogram, RMS curve), and playable; **Analyze** draws a
  spectrogram card for every clip.
- **Loudness & trim**: trims the silence to at most 100 ms on each side of the
  speech and equalises the level (**RMS by default**, or LUFS or peak), with
  before/after charts; writes a calibrated copy and a `calibration.json` record.
- **SPL tone**: a 1 kHz tone at the clips' average RMS, through the same stereo
  path and Volume as a session, for setting the level with a sound level meter.

### Under the hood
- Python 3.11 and PsychoPy 2026.2.5 (PsychToolbox's audio crashes on Python
  3.12 and later on Linux).
- Every change is tested on Linux, Windows and macOS; releases come with
  `SHA256SUMS.txt`.

## 3.0.0-alpha.1 — 2026-06-09

- First pre-release of the PsychoPy port of the MATLAB Emognition, with Windows
  and Linux downloads.
