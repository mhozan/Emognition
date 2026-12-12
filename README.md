# Emognition 3

**Speech Emotion Recognition** — a behavioral experiment platform in which a participant
hears a short speech clip — or, with audiovisual stimuli, also sees the talker's
face — and identifies the conveyed emotion (happy, scared, neutral, sad, or
angry; and, for stimulus sets that have them, calm, disgusted or surprised).
Responses and millisecond-accurate reaction times are recorded and exported as
Excel, PDF, HTML, and CSV reports.

A Python / PsychoPy rewrite of the original MATLAB *Emognition 2* (Auditory
Prostheses & Perception Lab, Boys Town National Research Hospital, 2014–2020),
with feature parity plus a modern UX and cross-platform support. The software
was built for Dr. Monita Chatterjee's
[APPLab](https://sites.northwestern.edu/monitachatterjee/) (now at Northwestern
University) to support research on emotional prosody in cochlear-implant users.
Original MATLAB sources are preserved under [`matlab/`](matlab/) as reference
and homage.

---

## Screenshots

| Experimenter setup | Experiment screen | Live monitor |
|:---:|:---:|:---:|
| ![Experimenter setup panel](docs/screenshots/setup.png) | ![Experiment response screen](docs/screenshots/experiment.png) | ![Live monitor during a session](docs/screenshots/monitor.png) |
| Configure participant, stimulus folder, mode, and emotions before each session. | Participant hears a clip, then clicks the perceived emotion. The faces are on a circle, every one equally far from where the pointer starts; they activate after the clip ends. | Accuracy and reaction time update trial-by-trial on the experimenter's screen. |

| Audiovisual trial |
|:---:|
| ![An audiovisual trial: a talker's face beside the circle of emotion buttons](docs/screenshots/experiment_av.png) |
| With audiovisual stimuli the talker's face and voice play together, in step; here all eight emotions are on offer. (A bundled [RAVDESS](https://zenodo.org/records/1188976) sample, CC BY-NC-SA 4.0.) |

<details>
<summary><strong>Calibration & settings window (5 tabs)</strong></summary>

| Stimuli / naming | Clip check |
|:---:|:---:|
| ![Stimuli tab](docs/screenshots/calibration_stimuli.png) | ![Clip check tab](docs/screenshots/calibration_clips.png) |
| **Loudness & trim** | **SPL tone** |
| ![Loudness tab](docs/screenshots/calibration_loudness.png) | ![SPL tone tab](docs/screenshots/calibration_tone.png) |
| **Emotions & keys** | |
| ![Emotions and keys tab](docs/screenshots/calibration_emotions.png) | |

</details>

---

## Features

| Feature | Details |
|---|---|
| **Millisecond-accurate RTs** | PTB-scheduled audio onset; RT measured from both offset (default, matching legacy) and onset |
| **Audiovisual stimuli** | A talking face with its voice, in sync: the sound is scheduled for the screen refresh that shows the first frame, and each refresh shows the frame due at its middle. Present sound and picture, sound only, or picture only. Sixteen bundled [RAVDESS](https://zenodo.org/records/1188976) samples |
| **Eight emotions** | The original five (happy, scared, neutral, sad, angry; codes 1–5, unchanged) plus calm, disgusted and surprised (6–8), the set RAVDESS has. A session tests the ones you tick; the three new ones are ticked for you when the stimulus folder has such clips. Call any of them by your own word (*fearful* for scared) in **Calibration & settings → Emotions & keys** |
| **Equal mouse travel** | The answer faces stand on a circle, as round buttons, and the pointer is put at its centre when the answer opens: no face is quicker to reach than another (in a line, the middle ones are). The original's column remains an option. Each trial records whether it was answered with the mouse or a key |
| **Test mode** | Blind test — no feedback — full confusion-matrix report |
| **Familiarization** | The participant just listens and watches: each clip's correct face is revealed after it (the original's passive training) |
| **Practice** | The participant responds, then gets correct (green) / wrong (orange) feedback before advancing; optionally *retry until correct*, as in the original (its active training) |
| **Emoticon buttons** | Crisp at any screen size (drawn at 512 px from the original artwork, and three new faces in the same hand), as round buttons or the original's square tiles; captions in English (your own names for the emotions, if you gave any), Spanish or Traditional Chinese, or none, set in Noto Sans — a round button's word follows its rim, so the face stays in the middle. The key numbers on the faces can be switched off |
| **Your own keys** | Each emotion's answer key, Replay and Begin/Next can be given another key or shortcut (Ctrl+5, F9, a numeric-keypad key) in **Calibration & settings → Emotions & keys**: for a response pad, whose buttons send whatever keys it was programmed with |
| **Begin screen** | The participant starts the session with a big **Begin** button (or Space/Enter); the report's start time and duration count from that press |
| **Background pictures** | Calm, text-free backgrounds to keep participants engaged: a soothing gradient by default, 30 bundled scenes, your own pictures via **Add picture…**, or a slideshow that changes every N trials |
| **Balanced order** | A shuffle with at most N of one emotion in a row, reproducible from the recorded seed |
| **Replays** | Allowed by default, up to 5 per trial (1–10, or no limit; or not at all) |
| **Participant IDs** | BIDS-style `sub-001`, filled in with the next free number; an ID that already has reports can be amended, reused or edited |
| **Engagement and pacing** | Opt-in: a *Next* button between trials (the original's Extra button), a star every N trials, a break screen every N trials. None of it depends on whether answers are right |
| **Pause and safe quit** | **P** pauses and resumes; **Esc** asks before quitting. A trial interrupted either way is replayed, and the per-trial CSV counts it |
| **Crash-safe autosave** | Every trial is on disk the moment it ends; an interrupted session resumes at the next trial, in the same order |
| **Calibration** | Check a stimulus set at a glance (waveform, spectrogram and RMS curve of every clip, flags for clipping, DC offset, noise, cut-off speech; a video's frames on the same time axis); equalise level (RMS by default, or ITU-R BS.1770 loudness) and give every clip the same silence around its speech — a longer one trimmed, sound and picture together; a shorter one padded — with before/after charts; BIDS-style renaming; an SPL tone at the session volume. Every step is explained in the window |
| **Experimenter monitor** | Live per-trial accuracy and RT on the experimenter's screen while the participant runs |
| **Reports** | Self-contained HTML, PDF (confusion heatmap + RT charts), Excel (4 sheets), CSV |
| **Multi-display** | Experiment auto-routes to the participant's screen; setup stays on the experimenter's |
| **Stimulus flexibility** | Legacy `01_ang_f.wav` and BIDS-style `speaker-01_emotion-angry_sex-f.wav` both accepted, for sound files and videos alike; **Import database…** copies a downloaded RAVDESS or CREMA-D into Emognition's names, and a guide lists [other databases](docs/stimulus-databases.md) |
| **Open source** | AGPL-3.0-or-later; no MATLAB, no proprietary toolboxes |

---

## Installation

Ready-to-run downloads for Windows, Mac (Apple silicon) and Linux are on the
[**Releases page**](https://github.com/mhozan/Emognition/releases); what changed
in each version is in [CHANGELOG.md](CHANGELOG.md).

**Linux — quick start (pre-built; x86_64, Ubuntu 22.04 or newer)**

```bash
# Download emognition-linux-x86_64.zip from the Releases page, then:
unzip emognition-linux-x86_64.zip
chmod +x emognition/emognition
./emognition/emognition
```

<details>
<summary><strong>Windows — pre-built (no Python needed)</strong></summary>

**No Python, no installation program — just unzip and run.**

1. Go to the [**Releases page**](https://github.com/mhozan/Emognition/releases)
   and click the latest release (top of the list).

2. Under **Assets**, click **`emognition-windows-x86_64.zip`** to download it.

3. **Extract the zip:**
   - Find the downloaded file (usually in your `Downloads` folder).
   - Right-click it → **Extract All…**
   - Choose where to put it — e.g. your Desktop or Documents folder — then
     click **Extract**.
   - This creates an **`emognition`** folder at that location.

4. **Open the `emognition` folder** (double-click it).
   Inside you will see `emognition.exe` alongside many support files — this is
   normal. The support files must stay in the same folder as the `.exe`.

5. **Double-click `emognition.exe`** to launch the experiment.

> **"Windows protected your PC" warning** — if Windows SmartScreen appears,
> click **More info** then **Run anyway**. This warning appears because the app
> has not been submitted to Microsoft's paid signing programme; the software
> itself is safe and open-source.

> **Black terminal window** — a small black window may appear behind the main
> window when the app starts. This is normal; you can minimise or ignore it.
> It closes automatically when you exit the app.

> **Slow first launch** — the first start can take 10–20 seconds while Windows
> scans the bundle. Subsequent launches are faster.

</details>

<details>
<summary><strong>macOS (Apple Silicon) — pre-built (no Python needed)</strong></summary>

For Macs with an Apple chip (M1 or later) on **macOS 14 Sonoma or newer**. On
an Intel Mac, run from source (below).

1. Go to the [**Releases page**](https://github.com/mhozan/Emognition/releases),
   click the latest release, and under **Assets** download
   **`emognition-macos-arm64.zip`**.

2. **Double-click the zip** in your `Downloads` folder. This creates an
   **`emognition`** folder next to it (Safari may already have unpacked it).

3. **Clear the download flag (once).** The app isn't signed with an Apple
   developer certificate yet, so macOS won't open a downloaded copy. Open
   **Terminal** (press `Cmd + Space`, type `Terminal`, press Return) and paste:
   ```bash
   xattr -dr com.apple.quarantine ~/Downloads/emognition
   ```
   (Moved the folder? Type `xattr -dr com.apple.quarantine ` and drag the folder
   onto the Terminal window to fill in its path.)

4. **Double-click `emognition`** inside the folder. A Terminal window opens
   beside the app; leave it open while you work.

> **"Apple could not verify 'emognition' is free of malware"?** Click **Done**,
> not *Move to Trash*, and do step 3: the flag is still on. *Open Anyway* in
> System Settings doesn't help here, because macOS would ask again for each of
> the app's several hundred libraries.

> **"Operation not permitted" in Terminal?** Let Terminal into your Downloads
> folder: **System Settings → Privacy & Security → Files and Folders →
> Terminal → Downloads Folder**, then run the command again.

> **Slow first launch** — the first start can take a little while as macOS
> checks the bundle. Later launches are faster.

</details>

**Which Python?** The pre-built downloads above include their own Python. To
run from source you need **Python 3.11**, the newest version the whole stack
runs on reliably. PsychoPy 2026.2 installs on Python 3.10–3.12, but its audio
engine, PsychToolbox, crashes on 3.12 and later on Linux unless the computer is
set up for realtime audio. Python 3.13 and later, including the current 3.15,
can't install PsychoPy at all yet. Emognition will move to a newer Python as
soon as PsychoPy and PsychToolbox allow it. Any 3.11.x works; 3.11 gets security
fixes until October 2027.

<details>
<summary><strong>Windows — from source</strong></summary>

You need **Python 3.11** (see *Which Python?* above).
All commands below are for **PowerShell**; do not use Command Prompt.

**Step 1 — Open PowerShell**

- **Windows 11:** press `Win + X` → click **Terminal**.
- **Windows 10:** press `Win`, type `PowerShell`, right-click → **Run as administrator**.

> **"Running scripts is disabled"?** Run this once in an administrator PowerShell, then reopen:
> ```powershell
> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
> ```

**Step 2 — Install Python 3.11**

Download **Windows installer (64-bit)** from
[python.org/downloads/release/python-3119](https://www.python.org/downloads/release/python-3119/)
(`python-3.11.9-amd64.exe`). 3.11.9 is the newest 3.11 release that has an
installer; later 3.11 releases are security fixes published as source code only.
On the first screen, tick **"Add python.exe to PATH"**, then click **Install Now**.

Check it: `py -3.11 --version` should print `Python 3.11.9`.

**Step 3 — Install Git**

Download from [git-scm.com/download/win](https://git-scm.com/download/win), run with default options, then reopen PowerShell.

**Step 4 — Download and set up**

```powershell
cd "$HOME\Documents"
git clone https://github.com/mhozan/Emognition.git
cd Emognition
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install --no-deps -r requirements.txt
python -m emognition
```

> **Next time:** open PowerShell in the `Emognition` folder, then:
> ```powershell
> .venv\Scripts\Activate.ps1
> python -m emognition
> ```

</details>

<details>
<summary><strong>macOS — from source</strong></summary>

This runs natively on Apple Silicon and on Intel Macs. PsychToolbox brings its
own audio library, so Python is the only thing to install (macOS offers to
install `git` the first time it's used).

**Step 1 — Install Python 3.11**

Option A ([Homebrew](https://brew.sh), which keeps 3.11 at its newest patch release):
```bash
brew install python@3.11
```

Option B: download the **macOS 64-bit universal2 installer** from
[python.org/downloads/release/python-3119](https://www.python.org/downloads/release/python-3119/)
and run it. 3.11.9 is the newest 3.11 release with an installer.

**Step 2 — Download and set up**

```bash
git clone https://github.com/mhozan/Emognition.git
cd Emognition
python3.11 -m venv .venv
source .venv/bin/activate
pip install --no-deps -r requirements.txt
python -m emognition
```

> Run `source .venv/bin/activate` at the start of each new terminal session.

</details>

<details>
<summary><strong>Linux — from source</strong></summary>

**Step 1 — Install Python 3.11 and the system libraries**

Ubuntu doesn't ship a current Python 3.11, so add the deadsnakes PPA first
(or install 3.11 with pyenv: `pyenv install 3.11` picks the newest 3.11.x):

```bash
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt-get update
sudo apt-get install -y \
  python3.11 python3.11-venv python3.11-dev \
  libglu1-mesa libgl1 libegl1 libsndfile1 libportaudio2 \
  libxcb-cursor0 libxcb-xinerama0 libxkbcommon-x11-0 libdbus-1-3 \
  git
```

> **Realtime audio (recommended).** PsychToolbox runs its audio thread at
> realtime priority when the system allows it, which makes playback more robust
> under load. Without it, PsychToolbox prints a `PTB-CRITICAL ... Failed to set
> new basePriority` line at the first sound; on Python 3.11 that line is
> harmless. To allow it, add yourself to the group that `/etc/security/limits.d/`
> grants `rtprio` (on Ubuntu, `pipewire`), then log out and back in:
> `sudo usermod -aG pipewire $USER`.

**Step 2 — Download and set up**

```bash
git clone https://github.com/mhozan/Emognition.git
cd Emognition
python3.11 -m venv .venv
source .venv/bin/activate
pip install --no-deps -r requirements.txt
python -m emognition
```

</details>

---

## Using the app

### 1. Setup window

The settings are grouped in boxes: **Participant**, **Session**, **Order and
replays** and **Engagement and pacing** on the left; **Participant screen** and
**Stimuli and files** on the right. Hover over any setting for what it does, what
it does to the data, and its default. Settings that don't apply to the current
choices are greyed out or hidden in their place — Retry until correct outside
Practice, Present for a folder without videos, the slideshow options until
Slideshow is ticked, the replay limit until replays are allowed — and the line
under the Stimulus folder always has room for two lines: nothing in the window
moves when you tick a box or choose from a list.

Your settings are remembered: they're saved when a session starts, when
Calibration & settings opens and when the window closes. **Reset to defaults**
(top right) puts every session option back — Test with the folder's emotions,
shuffled, up to 5 replays, full screen, faces in a circle without key numbers,
English captions, the calm gradient, no pacing, audiovisual — and keeps the
stimulus and save folders, the experimenter, the Volume (your SPL calibration
depends on it, and a reset must not make sessions louder) and your names and
keys for the emotions. A new installation starts with the Volume at 1.0 (full
scale) and the experimenter "MH", the initials of Emognition's creator: type
your own. (These are the setup window's defaults. The command line keeps its
own, older ones — no caption, no replays, key numbers shown, Volume 0.8 — so
that existing command lines mean what they meant; see the CLI reference.)

**Emotions** are the ones tested: only their clips are played and only their
faces shown, numbered 1..N. The original five are yours to tick; **Calm**,
**Disgusted** and **Surprised** are ticked for you when you choose a folder that
has such clips (and unticked when it hasn't). The line under the Stimulus folder
says how many clips the unticked emotions leave out.

**Faces** sets where the answer faces go. **In a circle** (the default): round
buttons on a circle at the right of the screen. The pointer is hidden while a
clip plays and put at the circle's centre when the answer opens, so every face
is the same distance away — a reaction time taken with the mouse includes the
trip to the face, and in a line the middle faces are closer than the end ones.
**In a column** is the original's arrangement (square faces, the pointer left
where it is), for sessions that must look as earlier ones did or are answered
with the number keys. The reports record the layout and, for the circle, how
many mouse answers really began at its centre (**Pointer start**). On Windows,
macOS and X11 the program moves the pointer itself. On a Wayland desktop it can
only ask the desktop to, and a scaled display (125 %, 200 %…) wants the place
stated in another scale: Emognition finds the form the desktop honours from the
desktop's own reply, the first time an answer opens (tested with GNOME). Where
a desktop moves no pointers at all, Emognition notices after two answers and
shows a round button at the circle's centre to click before each clip instead,
which leaves the pointer in the same place; the Pointer start row then says so.

**Key numbers**, beside Faces, shows each face's answer key on it: a number
beside a square face, a small badge on the rim of a round one. It is off by
default (faces without numbers); the keys work either way. A face whose key you
changed (Calibration & settings → Emotions & keys) shows no number. With a
**Caption** — English by default — a square face has its word under it, and a
round one along the bottom of its rim, the face staying in the middle of the
button.

**Stimulus folder** is the folder of stimuli: sound files, videos, or both. The
line under it counts them ("72 stimuli, all with video · RAVDESS (renamed for
Emognition)"), and Proceed refuses a folder without any. Under it, **Browse…**
chooses a folder and **Import database…** opens Calibration & settings straight
on its import dialog and makes the imported copy the Stimulus folder (see
[Stimulus corpus](#3-stimulus-corpus)). The line **Bundled examples** below the
count switches to one of the two sets that come with Emognition, to try it out:
the ten *sound clips*, or sixteen *audiovisual clips* from RAVDESS with all
eight emotions. **Present** chooses how the stimuli of a folder with videos are
shown: **Audiovisual** (the default: the face and its voice), **Audio only**,
or **Video only** (the face, silent; the audio device isn't opened). With
video, stimuli that have none are left out, and the reports say how many. For a
folder without videos there is nothing to choose: Present is greyed out at
Audio only.

**Participant ID** is filled in with the next free BIDS-style ID (`sub-001`,
`sub-002`, ...), counting the reports and unfinished sessions in the save
folder, and moves on after every recorded session. **New ID** fills it in
again after you've typed something else (it's greyed out while the field
already holds the next free ID). If an ID you type already has reports, the
window offers to **use** the
next free variant (`sub-003` becomes `sub-005` if `sub-004` is taken; `jo`
becomes `jo2`), to **reuse** it (the earlier reports are kept: every file name
carries its date and time), or to **edit** it.

Choose a session mode, listed in the order a protocol usually runs them:

| Mode | What it does | In the original |
|---|---|---|
| **Familiarization** | The participant listens and watches: after each clip its face lights up. Nothing to answer | passive training |
| **Practice** | The participant answers, then sees the correct face (green) and, if wrong, their choice (orange). Answers are recorded | active training |
| **Test** | No feedback; this is what the confusion matrix, % correct, Hu and κ come from | test |

On the command line they are `--mode passive`, `--mode active` and `--mode
test` (the default), as before.

**Retry until correct** (Practice only) works the way the original
did: a wrong answer greys out that face ("Not quite!") and the participant
chooses again until the right one is picked, without being shown the answer.
Only the first answer is scored and timed. The per-trial CSV's `attempts` and
`choices` columns keep every answer, e.g. `Sad > Angry > Happy`.

**At most N of one emotion in a row** (0 = no limit) shuffles so that long runs
of one emotion can't happen; a run invites guessing. The order is still random
and reproducible from the recorded seed, and with no limit, a seed gives the
same order as before. If the clips can't be arranged that way, for example when
most of them are one emotion, the session says so instead of starting.

**Allow replays** is on by default: the participant can hear a clip again (the
replay button, or **R**) up to a limit per trial — 5, which can be set from 1
to 10, or to *no limit*. Once a trial's replays are used up the button goes
away. Each replay restarts the RT clock at its onset, and the per-trial CSV's
`replays` column counts them. Untick it for a session without replays.

**Calibration & settings...** opens what is set up once rather than for each
session: the stimulus tools, the SPL tone, and your names and keys for the
emotions (next section). **Resume...**
lists the unfinished sessions in the save folder; **Clear...** under it puts
away the ones you won't finish: they move to the save folder's `cleared/`
folder (nothing is deleted, and an ID used there is never handed out again)
and stop being offered.

**Background** sets what the participant sees behind the buttons:

- **Calm gradient (default)**: a soothing indigo-to-teal blend, drawn at the
  screen's exact resolution.
- **A bundled scene**: 30 of them, for example a starry night, the sea floor,
  misty mountains, an aurora, a lantern-lit sky, a city at night, or Classic
  purple (the original Emognition background). All are calm and static,
  contain no text, faces or characters, keep their detail to the edges, and
  are dark enough for the white prompt to stay readable. Each list entry shows
  a small preview.
- **Your own picture**: click **Add picture…**. The picture is copied into
  `~/.emognition/backgrounds/`, turned upright, resized, and stripped of all
  metadata, including phone GPS. Delete files from that folder to remove them.
  Bright photos are dimmed slightly, and the on-screen text gets a translucent
  panel behind it.
- **None (plain)**: the classic plain grey screen.

Tick **Slideshow** to let the bundled and added pictures take turns, starting
with the one chosen above: a new picture every *N* trials (1–20), shuffled or
in the list's order, as in the original. Pictures only change *between* trials
and are decoded ahead of time, so they never touch audio timing or reaction
times.

**Full screen** is on by default; with a second display connected, the session
opens full screen there automatically and the setup window stays on yours.

When the session starts, the participant window shows the background and a
large **Begin** button. The session, and its recorded start time, begins when
the participant clicks it, or when the experimenter presses Space or Enter (or
the key you gave Begin / Next).

**Engagement and pacing** (all off by default):

- **Next button**: after each answer, the participant clicks *Ready for the next
  one?* (or the experimenter presses Space) to hear the next clip. This is the
  original's "Extra button".
- **Star every N trials**: a row of stars under the progress bar fills up,
  with *You earned a star!* and, at the end, *All done!*. Stars mark progress,
  never correctness, so they can't act as feedback in a Test.
- **Break every N trials**: a *Time for a short break!* screen that waits for
  *Continue*.

Nothing between trials is timed, and each trial is saved before any of these
appear.

**Keys during a session**

| Key | Who | What it does |
|---|---|---|
| Click a face, or **1**–**N** | participant | Answer (the numbers follow the faces shown: 1–5 with five emotions) |
| **R** | participant | Replay the clip (when replays are allowed) |
| **Space** or **Enter** | either | Begin, *Ready for the next one?* and Continue after a break (each can be clicked too) |
| **P** | experimenter | Pause; **P** again resumes |
| **Esc** | experimenter | Asks "Quit this session?": **Y** quits and saves the trials so far, **N** carries on |

A clip or an answer interrupted by **P** or **Esc** is replayed from the start,
because a reaction time that spans a pause would be meaningless. The `pauses`
column of the per-trial CSV counts how often that happened on each trial, since
the participant then heard the clip more than once. The experimenter monitor
shows *Paused* or *Quit?* while the session waits.

The answer keys, **R** and **Space/Enter** are the keys out of the box: each can
be given another key or a shortcut such as Ctrl+5 — for a response pad, say — in
[Calibration & settings → Emotions & keys](#2-calibration). **P**, **Esc**, **Y** and **N**
stay the experimenter's.

### 2. Calibration

Open **Calibration & settings...** before the first session with a new set of
recordings.
It works on one stimulus folder (the setup window's Stimulus folder) and never
changes it, except for the explicit Rename. Each tab explains its methods, with
the folder's own numbers, in a *How it works* panel, and every control has a
tooltip. **Use for sessions**, beside the folder, makes whatever folder the
window is looking at — an imported database, a calibrated copy, a folder you
browsed to — the setup window's Stimulus folder.

- **Stimuli / naming**: what each file name says (emotion, speaker sex), a chart
  of clips per emotion and sex (unequal counts let a response bias score above
  chance), the `stimuli.tsv` manifest with its `stimuli.json` data dictionary,
  and renaming legacy names to BIDS style (a video and its sound file are
  renamed together, after you confirm). **Import database…** copies a
  downloaded database into Emognition's names (see
  [Stimulus corpus](#3-stimulus-corpus)); its help panel lists where to find
  stimuli.
- **Clip check**: every recording is quick-checked at once (about a
  millisecond a clip) into a sortable table — duration, peak and RMS level,
  silence before and after the speech, noise floor, format, and a small
  waveform. Flags point at the clips worth a listen, which come first: clipped
  samples, a DC offset, a low level (peak below −20 dBFS), noise within 30 dB of
  the speech, speech running into the start or end of the file, a sample rate
  or channel count unlike the rest, a sound file out of step with its video, a
  video whose own sound is silent. A **Video** column gives each picture's size
  and frame rate. The selected clip is analysed in full for a large view —
  waveform, spectrogram (0–8 kHz) and the short-time RMS curve the
  end-of-speech detector decides on, with what trimming would cut; for a
  stimulus with a video, its frames on the same time axis and how the video's
  own sound lines up with the sound file — and **Play** (or Space) plays it
  through the session's own audio path, at its Volume, with a playhead. **Analyze**, on request, makes a spectrogram card
  for every clip on one time scale; the button estimates how long that will
  take on your computer, and it can be cancelled.
- **Loudness & trim**: *Preview* shows what calibration would change for every
  clip (duration, silence before and after the speech, loudness, peak), as a
  table and as before/after charts with the target, the ceiling and each
  silence's margin.
  *Apply* writes a calibrated copy to `<folder>_calibrated/`, with a
  `calibration.json` record for your methods section, and measures the written
  files again. **Use for sessions** then makes the calibrated folder the setup
  window's Stimulus folder in one click (*Check the calibrated folder* only
  looks at it).
  Each adjustment has its own tick, all on to begin with: **Equalise** the
  level, **Set silence** *before* the speech, and *after* it. The two silences
  are set separately, each to its own margin (100 ms by default) — and *set*
  is both sides of one coin: a longer silence is trimmed down to the margin,
  and a shorter one (a recording cut close to the word) is padded up to it with
  silence. Every clip then has the same lead-in and the same pause after its
  last word, so the reaction time from the end of the file means the same for
  each. Untick what you don't want — only the level, say, with every clip's
  lead-in left as it was recorded; the record says which were made, with what
  margins, and how much silence each file lost or was given. A video is
  calibrated through its sound — the separate sound file, or its own track
  written out as a `.wav` — and copied unchanged: the record says where in the
  video the trimmed sound starts, and sessions show exactly that stretch, so
  sound and picture stay together. A stimulus with a video is trimmed but
  never padded (there is no picture to show under added silence); one that
  stays short of its margin says so in the table's Note.
- **SPL tone**: a 1 kHz tone at the recordings' average RMS, played through the
  same stereo stream and at the same Volume as the session's clips, for setting
  the presentation level with a sound level meter.
- **Emotions & keys**: the eight emotions with their faces, report codes (1–8) and the
  words file names use for them, and a field to call each by your own word —
  *fearful* for scared, *mad* for angry. Your word is then what people read:
  under the face (Caption: English), in the Familiarization and Practice
  prompts, in the monitor and in every report, including the CSV's
  `true_emotion` and `chosen_emotion`. Codes and file names never change, so
  data from labs that use different words still pool by `true_code` and
  `chosen_code`; the session's `.json` lists the answers on offer with the names
  in force. The help panel also lists the emotions other databases have that
  Emognition doesn't (contempt, boredom, frustration…).

  The **Key** column, and the **Replay** and **Begin / Next** rows under the
  table, give an action a key of your own: click the field and press the key,
  the shortcut (Ctrl+5) or the button of a response pad — a pad's buttons send
  whatever keys it was programmed with. The **×** beside a field puts the usual
  key back, and **Reset keys** all of them.
  - Your key **replaces** the usual one (an emotion's number among the faces
    shown, R, Space or Enter): an emotion given Ctrl+5 no longer answers to its
    number, and its face shows none. The other emotions keep theirs.
  - A key is the key *and* what is held with it: 5 and Ctrl+5 are different
    keys. Num Lock and Caps Lock don't matter.
  - Taken: letters, digits, F1–F12, the arrows, Space, Enter, the numeric
    keypad (with Num Lock on) and common punctuation, alone or with Ctrl or
    Alt; Shift only with letters, function keys and arrows. These arrive under
    the same name on Linux, macOS and Windows. Not taken: **P**, **Esc**, **Y**
    and **N** (pause, quit and its question), Ctrl+Alt together, and Alt with a
    function key, Space or Enter, which desktops keep for themselves.
  - Two actions can't share a key. If your key for one emotion is another
    face's number in a session (your 3 for Happy while Neutral is the third
    face), the setup window says so at Proceed.
  - Set the keys, and run the sessions, with the keyboard on an English
    layout: under another layout the keys have other names.

  The session's `.json` records each answer's key (`answers`) and what Replay
  and Begin / Next answered to (`keys`).

**End of speech is not end of file.** Each file's RMS is taken in 20 ms frames
every 10 ms, and frames within 40 dB of the loudest one count as speech; speech
starts at the first such frame and ends at the end of the last. What follows is
trailing silence (188–276 ms in the bundled clips), which the file-offset RT
includes. Calibration gives every clip 100 ms before and after the speech:
more is trimmed, less is padded with silence (a stimulus with a video is only
trimmed). Levels are matched by RMS by default (target −23 dBFS: every
calibrated clip then has the RMS the SPL tone plays at), or by ITU-R BS.1770
loudness (LUFS, target −23, as in EBU R128) or peak; no sample may pass
−1 dBFS, so a clip that would clip is held below the target and flagged
PEAK-LIMITED.

**Setting the level.** Set the Volume in the setup window first. Put the meter
where the participant's head will be, or the earphone on a coupler; play the
tone; and turn the amplifier or the system volume until the meter reads your
protocol's level, e.g. 65 dB SPL (at 1 kHz the A, C and Z weightings agree).
Then leave every volume control alone. If you calibrated, set the level from
the calibrated folder: trimming and normalising change the files' RMS.

### 3. Stimulus corpus

The app accepts two naming conventions:

**Legacy** (Emognition 2):
```
01_ang_f.wav   02_hap_m.wav   03_neu_f.wav ...
 ^  ^   ^
 ID emo sex   (ang/hap/sad/neu/sca  ×  f/m;  cal/dis/sur for calm, disgusted, surprised)
```

**BIDS-style canonical** (produced by the Calibration & settings → Rename step):
```
speaker-01_emotion-angry_sex-f.wav
speaker-01_emotion-angry_sex-m.wav
speaker-02_emotion-happy_sex-f.wav  ...
```

Use **Calibration & settings → Stimuli / Naming** to inspect what the app has parsed from
your folder and confirm each file's detected emotion and sex before running.

Optional BIDS-style parts are kept in order after `sex-`: `lang-`,
`intensity-`, `sentence-`, `take-`, `voice-` (e.g. `voice-song`).
The emotion is one of `happy`, `scared`, `neutral`, `sad`, `angry`, `calm`,
`disgusted`, `surprised`; the words databases use are read too (`fearful` or
`fear` as scared, `disgust`, `surprise`). A name with an emotion Emognition has
no face for (contempt, boredom…) is listed as such and not presented.

**Videos** are named the same way, with a video extension (`.mp4`, `.m4v`,
`.mov`, `.mkv`, `.webm`, `.avi`, `.flv`). A video and a sound file of the same
name are one stimulus, the sound file being its sound:

```
speaker-01_emotion-angry_sex-m.mp4     the picture
speaker-01_emotion-angry_sex-m.wav     its sound (optional: else the video's own track)
```

**Published databases.** *Calibration & settings → Stimuli → Import database…* (or
`scripts/import_database.py`) reads a downloaded **RAVDESS** or **CREMA-D** —
the folder or the zip files themselves — and copies the recordings you choose
(spoken or sung, every emotion or only the original five, with video) into one
folder under
Emognition's names, e.g. `speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.mp4`
and its `.wav`. The download is never changed. Beside the copies go
`stimuli.tsv` (every file's original name), a `README.md` and a
`dataset_description.json` with the database's licence and citation — and the
reports quote it. A sound file that doesn't line up with its video (one RAVDESS
`.wav` starts 67 ms early) is moved to `set_aside/`, so that stimulus plays its
video's own sound. [docs/stimulus-databases.md](docs/stimulus-databases.md)
lists more databases — CREMA-D, JAVMEPS, SAVEE, eNTERFACE'05, MEAD, GEMEP,
IEMOCAP and others — with their access terms; the same guide is in the
Calibration & settings window's help.

### Audiovisual stimuli: how sound and picture stay together

- **One rule places the sound.** A sound file starts with the video's first
  frame, unless the folder's `calibration.json` says where its trimmed sound
  begins. If a sound file and its video differ in length by more than 50 ms
  and nothing says why, the session refuses to start and names the files —
  a trimmed `.wav` beside an untrimmed video would otherwise play out of sync.
- **The start is put on a screen refresh.** Each clip is decoded into memory
  at its on-screen size before it plays (the next one while the participant
  answers). The refresh period is measured from the window's own refreshes;
  the sound is scheduled with PsychToolbox for the refresh that shows the
  first frame, and the reaction-time clock starts there.
- **Each refresh shows the frame due at its middle**, so a frame boundary that
  falls on a refresh never flickers between two frames. The trial ends when the
  sound's duration has elapsed, exactly as with sound only; the picture then
  leaves the screen.
- **Checked every trial:** how late the first frame came, late refreshes, and
  frames an ideal display would have shown but didn't. They go into the
  reports, the per-trial CSV (`video_late_start_ms`) and the session's `.json`.
- **Your display's own lag** can't be seen by software. If you measure it
  (a phone filming at 240 fps, or a photodiode), `--av-offset-ms` starts the
  sound that much after the first frame is sent.
- RAVDESS's videos carry their own sound one frame (33 ms) late; its separate
  `.wav` files have the original timing, which is why the importer pairs them.

### 4. Reports

After each session these files are written to your chosen save folder. The raw
CSV goes first, so the data is safe even if a later format fails:

- `ParticipantID_YYYYMMDD_HHMMSS.csv` — per-trial raw data, plus `_summary.csv`
- `.json` — how the session was run: every setting, the **random seed** and the
  resulting trial order, the background plan, timing quality (refresh rate,
  dropped frames, predicted audio latency, and for videos the picture's
  timing) and software versions; with videos, also how they were presented,
  each trial's video and stretch, what was left out, and the stimulus folder's
  source and citation. Re-run the exact same order with `--seed <seed>`.
- `.html` — self-contained dark-themed report with confusion matrix, RT
  distribution charts (onset + offset), per-trial table
- `.pdf` — same content, portable
- `.xlsx` — four sheets: Session Info, Confusion Matrix (heat-mapped), Percentages
  (by sex), Pressed Keys (with RT + quality flags + recording ID)

Every format shows the same session details, including the seed, the refresh
rate and the share of dropped frames (reaction times are sampled once per
frame, so these say how precise the RTs were). Alongside % correct, the reports
give **Wagner's unbiased hit rate (Hu)** per emotion and **Cohen's κ** overall.
Raw % correct gives a participant who answers "Neutral" every time 100% on
Neutral; Hu and κ don't. They also give the RT median, SD and IQR, and the
confusion matrix as counts and as % of each row (Excel sheet *Confusion (% of
row)*, and `_confusion.csv` in long format for R/pandas). The per-trial CSV
records which background picture was on screen, and — at the end, so existing
scripts keep working — `video_file`, `modality` (`audio`, `av` or `video`),
`video_late_start_ms` and `answered_with` (`mouse` or `key`: a click's reaction
time includes the pointer's trip to the face, a key's doesn't). The session
details include **Presentation** (audio only, audiovisual, or video only),
**Answer layout** (circle or column) with, for the circle, **Pointer
start** (how many mouse answers began at its centre) and, when the stimulus
folder has a `dataset_description.json` (imported databases and the bundled
samples do), **Stimulus source**: the database, its licence and its DOI.

The tables cover the original five emotions (always, as the original's did) and
any of calm, disgusted and surprised that was played or chosen; a session of
the original five therefore has the original's 5×5 confusion matrix.

**If a session is interrupted** (a crash, a power cut, the window closed), its
trials are not lost: each one is written to
`ParticipantID_YYYYMMDD_HHMMSS.partial.jsonl` the moment it ends. The setup
window's **Resume...** button lists every unfinished session in the save folder
(participant, start time, trials done), and clicking Proceed with the same
participant ID offers it too. The session then carries on at the next trial with
the same settings and trial order, and its reports cover all of it. From the
command line, use `--resume <that file>`. The `.partial.jsonl` file is deleted
once the reports are written. A session stopped with Esc writes reports for the
trials so far and keeps the file, so it can still be finished later.

<details>
<summary><strong>Reaction-time definition</strong></summary>

Reaction times are measured **two ways**, matching the original tool:

- **From audio offset** *(default, matches legacy `reactiontime.m`)* — time from
  when the clip *ends* to the response. Positive = answered after the clip.
- **From audio onset** — time from when the clip *starts*. Both are included in
  the Excel and HTML reports.
- **With a video**, the clip starts at the sound's first sample, on the screen
  refresh that shows its frame (picture only: where that sample would be), and
  ends when the sound's duration has elapsed — so the RTs mean the same in
  every mode.
- **From the end of speech** *(per-trial CSV, `rt_speech_offset_s`)* — time
  from the moment the voice actually stops: the last moment within 40 dB of
  the clip's peak. A file's trailing silence and any calibration padding
  don't shift it. The bundled clips end with 188–276 ms of silence, so the
  file-offset RT starts a quarter of a second late, by an amount that varies
  from clip to clip. The session's `.json` lists where speech starts and ends
  in every clip.

The RT quality flags `anticipatory` (< 150 ms from onset; since answers unlock
only when the clip ends, this can only happen with clips shorter than that) and
`slow outlier` (above median + 3 × 1.4826 × MAD, the robust SD, floored at 50 ms)
are marked in the reports and excluded from the reaction-time means. Accuracy
and the confusion matrix always use every answered trial.

</details>

---

## Development

```bash
pytest                           # the whole suite; no display or audio needed
pytest -v tests/test_timing.py   # just the timing tests
FONTCONFIG_FILE=$PWD/tests/no_fonts.conf pytest   # Linux: the windows' tests on a computer without fonts
```

The windows are tested without a screen, where the size of every label depends
on the fonts the computer happens to have — and GitHub's Windows runner has
none there: each character is a box 12 px wide, twice a letter's width, so a
sentence wraps onto twice the lines. The third command shows on Linux what that
runner will see; worth a run after changing a window's layout, or a test of one.

### Testing the pointer on a Wayland desktop

With the faces on a circle, the pointer is put at the circle's centre when an
answer opens. Under Wayland a program can only *ask* the desktop to do that, so
whether it works depends on the desktop, its version and the display's scale —
and neither the test suite (no display) nor a virtual X server can tell.
`scripts/wayland_qa/` runs the real thing without a screen: GNOME's compositor
(mutter) with its own Xwayland, in a private session that reads and changes
nothing of yours, and a hand that moves its pointer the way a mouse would.

```bash
# A short silent session answered by that hand; "OK" (exit 0) if every answer
# truly started at the circle's centre and Emognition counted it so.
scripts/wayland_qa/desktop.sh --scale 1.25 .venv/bin/python scripts/wayland_qa/session.py
# ...with the hand in motion as each answer opens, and what was asked and reported:
scripts/wayland_qa/desktop.sh --scale 1.25 .venv/bin/python scripts/wayland_qa/session.py --hand moving --trace
# Where a pointer the program moves really lands (the measurement behind core/homing.py):
scripts/wayland_qa/desktop.sh --scale 1.25 .venv/bin/python scripts/wayland_qa/probe.py
```

Linux with GNOME; `desktop.sh` lists what it needs and fetches the small `mutter`
program on first use if it isn't installed (no root). Worth repeating after a
GNOME or Xwayland update, and at other scales (`--scale 2.5 --monitor 3840x2400`).

### Project layout

```
emognition/
  core/        UI-free logic: emotions (codes, words, your names for them), stimuli, timing,
               scoring, session modes, the answer faces' layout, the keys
  audio/       Loudness normalization (RMS, LUFS, peak), speech endpoints, trimming and padding, clip analysis,
               the sound/picture sync rule, SPL tone
  video/       ffmpeg (bundled) as a subprocess: probe, decode, sound tracks; refresh arithmetic
  naming/      BIDS-style canonical names + legacy parser + TSV manifest; pairing by name;
               database importer (RAVDESS, CREMA-D)
  playlist.py  What each trial plays, settled before the participant's window opens
  imaging/     Backgrounds, picture import, the calibration clip cards, the emoticon faces (Pillow)
  ui/          PyQt6 setup/calibration/monitor windows; PsychoPy experiment window
  reports/     HTML, PDF, Excel, CSV writers
  io/          File helpers: open/reveal, autosave and resume, spreadsheet-safe text
assets/
  audio/       10 reference clips (5 emotions × 2 sexes), BIDS-named
  audiovisual/ 16 RAVDESS samples (video + .wav each; CC BY-NC-SA 4.0, see its README)
  images/      Emoticon buttons (square tiles; round/ for the circle of faces), backgrounds, icon
matlab/        Original MATLAB sources (reference + homage)
scripts/       Build helpers; timing spike; import_database.py; make_av_samples.py;
               wayland_qa/ (the pointer on a Wayland desktop, tested without a screen)
tests/         pytest suite
```

### Adding a new report format

Implement a `write_XYZ_report(responses, path, *, info)` function in
`emognition/reports/XYZ.py`, import it in `emognition/reports/__init__.py`,
and add it to `_write_reports()` in `emognition/app.py` (each format is written
in isolation, after the raw CSV). Every report test builds a small list of
`Response` objects inline (see `tests/test_csv_report.py`); copy that pattern.
`tests/test_report_info.py` and `tests/test_report_consistency.py` check that
all formats show the same details and numbers.

<details>
<summary><strong>Building a standalone executable</strong></summary>

Requires the pinned build tools (the same PyInstaller CI uses):

```bash
.venv/bin/pip install -r requirements-build.txt
scripts/build_executable.sh       # Linux / macOS
scripts\build_executable.bat      # Windows
```

CI (`.github/workflows/build.yml`) runs the test suite on Linux, Windows and
macOS (Apple Silicon) for every push to `master` and every pull request;
version tags (`v*`) also build the three bundles, smoke-test them with
`--selfcheck`, and publish them with a `SHA256SUMS.txt`.

Output: `dist/emognition/` (about 0.55 GB unzipped; zip it to distribute).

Verify the bundle without a display:

```bash
./dist/emognition/emognition --selfcheck
```

Per-OS binaries are also built automatically by
[GitHub Actions](.github/workflows/build.yml) on every tagged release.

</details>

<details>
<summary><strong>CLI reference</strong></summary>

```
python -m emognition [OPTIONS]

Options:
  (no args)          Open the experimenter setup window
  --setup            Same as above
  --calibrate        Open the Calibration & settings window
  --selfcheck        Headless import test — use to verify a frozen bundle
  --participant ID   Participant label [sub-001]
  --experimenter ID  Experimenter name [APPstaff]
  --stimulus-dir PATH  Folder of stimuli: sound files, videos, or both
                     (default: the bundled clips; bundled:audiovisual for the
                     bundled RAVDESS samples; --audio-dir is the old name)
  --modality M       auto | audio | av | video  [auto: audiovisual when the
                     folder has videos, else audio only; video = the picture, silent]
  --av-offset-ms MS  Start the sound MS ms after a video's first frame is sent
                     (a measured display lag; -1000..1000)  [0]
  --save-dir PATH    Output folder for reports [save_location/ next to the app,
                     or in the current folder when run from source]
  --mode MODE        test | passive (Familiarization) | active (Practice)  [test]
  --emotions LIST    Comma-separated emotions by tag or name, e.g. hap,sad,ang or
                     happy,calm,surprised; 'all' for all eight  [the original five]
  --emotion-name E=NAME  Call an emotion by your own word, e.g. scared=Fearful
                     (repeat for more): captions (English), prompts, reports
  --layout L         ring | column: the answer faces on a circle, the pointer put
                     at its centre when the answer opens, or the original's column  [ring]
  --key ACTION=KEY   Give an action its own key or shortcut, e.g. angry=ctrl+5,
                     replay=f9, next=f10 (repeat for more; ACTION is an emotion,
                     replay or next). It replaces the usual key: the emotion's
                     number among the faces shown, R, Space or Enter
  --[no-]key-numbers Show each face's answer key on it (a number beside a square
                     face, a badge on a round one)  [on]
  --caption LANG     none | english | mandarin | spanish  [none]
  --volume FLOAT     Playback volume 0–1, for the clips and the SPL tone  [0.8]
  --fullscreen       Run the experiment window fullscreen
  --screen INT       Display index for the experiment window [0]
  --no-shuffle       Present clips in folder order instead of shuffled
  --allow-replays    Show a replay button (and 'r' key)
  --max-replays N    With --allow-replays: at most N replays per trial (0 = no limit)  [0]
  --amp-visualizer   Show a green amplitude LED during playback
  --background SPEC  default | none | slideshow | picture file | picture folder  [default]
  --background-every N        Slideshow: change picture every N trials (1–20)  [5]
  --[no-]background-shuffle   Slideshow: shuffle the picture order  [on]
  --background-first PICTURE  Slideshow: the picture to start with  [the first in the order]
  --seed N           Random seed for the trial and picture order  [random; recorded]
  --max-run N        Shuffle with at most N of one emotion in a row (0 = no limit)  [0]
  --next-button      Between trials, wait for a click on "Ready for the next one?"
  --stars-every N    A star every N trials (0 = off)  [0]
  --break-every N    A break screen every N trials (0 = off)  [0]
  --retry-until-correct   Practice: grey out a wrong face and ask again
                          until right (only the first answer is scored)
  --play-tone        Play the SPL tone (RMS --tone-rms, --tone-seconds long, at --volume)
  --resume LOG       Continue an interrupted session from its .partial.jsonl file
                     (its settings and trial order; only the display is new)
  --no-begin         Start straight away, without the Begin screen (automation)
  --version          Print version and exit
```

</details>

---

## Citation

If you use Emognition in a publication, please cite the software:

```
Hozan, M. (2026). Emognition 3: A cross-platform Speech Emotion Recognition
experiment (PsychoPy). GitHub. https://github.com/mhozan/Emognition
```

> A methods paper describing the updated platform is in preparation.

Representative peer-reviewed studies produced with Emognition:

> Chatterjee, M., Kulkarni, A. M., Siddiqui, R. M., Christensen, J. A.,
> Hozan, M., Sis, J. L., & Damm, S. A. (2019). Acoustics of emotional prosody
> produced by prelingually deaf children with cochlear implants.
> *Frontiers in Psychology*, 10, 2190.
> [doi:10.3389/fpsyg.2019.02190](https://doi.org/10.3389/fpsyg.2019.02190)

> Cannon, S. A., & Chatterjee, M. (2019). Voice emotion recognition by children
> with mild-to-moderate hearing loss.
> *Ear and Hearing*, 40(3), 477–492.
> [doi:10.1097/AUD.0000000000000637](https://doi.org/10.1097/AUD.0000000000000637)

> Christensen, J. A., Sis, J., Kulkarni, A. M., & Chatterjee, M. (2019).
> Effects of age and hearing loss on the recognition of emotions in speech.
> *Ear and Hearing*, 40(5), 1069–1083.
> [doi:10.1097/AUD.0000000000000694](https://doi.org/10.1097/AUD.0000000000000694)

> Chatterjee, M., Gajre, S., Kulkarni, A. M., Barrett, K. C., & Limb, C. J. (2024).
> Predictors of emotional prosody identification by school-age children with
> cochlear implants and their peers with normal hearing.
> *Ear and Hearing*, 45(2), 411–424.
> [doi:10.1097/AUD.0000000000001436](https://doi.org/10.1097/AUD.0000000000001436)

---

## License

[GNU AGPL-3.0-or-later](LICENSE). Copyleft; compatible with PsychoPy (GPLv3+).
Derivatives — **including modified versions offered over a network** — must remain
open under the same license.

For commercial / proprietary licensing inquiries regarding the original author's
own contributions, contact the author directly.

**Bundled third-party material keeps its own licence**
([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)): the sixteen audiovisual sample
clips in `assets/audiovisual/` are from
[RAVDESS](https://zenodo.org/records/1188976) (Livingstone & Russo, 2018) under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) —
non-commercial use only.

---

## Acknowledgements

Emognition 3 builds on the shoulders of:

- **PsychoPy** (Peirce et al.) — experiment engine and PTB audio backend
- **PyQt6** — experimenter UI
- **pyloudnorm** — ITU-R BS.1770 loudness normalization
- **openpyxl**, **fpdf2**, **matplotlib** — report generation
- **soundfile / libsndfile** — audio I/O
- **RAVDESS** (Steven R. Livingstone and Frank A. Russo) — the bundled
  audiovisual samples are sixteen of its recordings. Livingstone SR, Russo FA
  (2018), *PLoS ONE* 13(5): e0196391,
  [doi:10.1371/journal.pone.0196391](https://doi.org/10.1371/journal.pone.0196391);
  the whole database: [zenodo.org/records/1188976](https://zenodo.org/records/1188976)
- The original **Emognition 2** design and MATLAB implementation (Auditory
  Prostheses & Perception Lab, Boys Town National Research Hospital, 2014–2020)
- **Dr. Monita Chatterjee** and the
  [APPLab](https://sites.northwestern.edu/monitachatterjee/) (now at
  Northwestern University, Dept. of Communication Sciences and Disorders),
  whose research program on emotional prosody in cochlear-implant users this
  software was built for
