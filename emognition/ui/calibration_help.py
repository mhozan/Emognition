# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The words in the Calibration window: tooltips and the "How it works" panels.

Written for the people who run the booth -- a technician, a speech-language
pathology student, an audiologist: what each step measures, by which method,
with which constants, and what it does to the data (reaction times above all).
Wherever a number depends on the recordings, the panel is rebuilt with this
folder's own figures once they're measured.

Plain strings only (Qt renders the HTML subset used here); no Qt imports, so
the texts can be read, and tested, without a display.
"""

from __future__ import annotations

import math

from ..audio.analysis import (
    DC_LIMIT,
    EDGE_S,
    NOISE_MARGIN_DB,
    QUIET_PEAK_DB,
    SPEC_HOP_MS,
    SPEC_MAX_HZ,
    SPEC_RANGE_DB,
    SPEC_WINDOW_MS,
    THRESHOLD_DB,
)
from ..audio.loudness import DEFAULT_CEILING_DB, DEFAULT_TARGET_DB, NormalizationMethod
from ..audio.preprocess import DEFAULT_PAD_S, SIDECAR_NAME, BatchPlan
from ..audio.review import TITLES, WORTH_SAYING_MS, in_sentence, not_padded_note
from ..core.emotions import MAX_NAME_LENGTH as _MAX_NAME

# Styles for the QTextBrowser panels (Qt's rich text knows this CSS subset).
HELP_CSS = """
body { color: #20203a; font-size: 13px; }
h3 { color: #2a2250; font-size: 14px; margin: 12px 0 4px 0; }
p, li { margin: 0 0 6px 0; line-height: 135%; }
code { color: #3a2f9a; }
.num { color: #3a2f9a; font-weight: 600; }
.muted { color: #5a5a7a; }
"""

_PAD_MS = DEFAULT_PAD_S * 1000.0
_LUFS_TARGET = DEFAULT_TARGET_DB[NormalizationMethod.LUFS]
_RMS_TARGET = DEFAULT_TARGET_DB[NormalizationMethod.RMS]
_PEAK_TARGET = DEFAULT_TARGET_DB[NormalizationMethod.PEAK]


def db(value: float) -> float:
    """20 log10 of an amplitude (no -inf for silence)."""
    return 20.0 * math.log10(max(value, 1e-12))


def minus(text: str) -> str:
    """Typeset minus signs (U+2212) in a formatted number."""
    return text.replace("-", "−")


def _num(text: str) -> str:
    return f'<span class="num">{minus(text)}</span>'


# -- tooltips ---------------------------------------------------------------

TIPS: dict[str, str] = {
    "folder": (
        "The stimulus folder that every tab works on: sound files, videos, or both. Nothing here "
        "changes it except Rename legacy -> canonical; calibrated copies go to a new folder "
        "beside it."),
    "help": "Show or hide the explanations beside each tab.",
    "use_for_sessions": (
        "Make this folder the setup window's Stimulus folder: the next sessions play these files. "
        "Greyed out when sessions already use this folder."),
    # Stimuli / naming
    "inspect": "Read the file names again and list what each one says. Nothing is written.",
    "write_manifest": (
        "Write stimuli.tsv (one row per file, editable in a spreadsheet; what you typed into an "
        "existing one is kept) and stimuli.json (what each column means)."),
    "rename": (
        "Rename legacy files (01_ang_f.wav) to BIDS-style names "
        "(speaker-01_emotion-angry_sex-f.wav) in place. Never overwrites a file; manifest rows "
        "follow their files."),
    "col_file": "The file name in this folder.",
    "import_db": (
        "Copy a downloaded database (RAVDESS, CREMA-D) into a new folder with Emognition's "
        "names: straight from its zip files or its folders. The download is never changed; the "
        "copy keeps every original name in stimuli.tsv, and the database's licence and "
        "citation."),
    "col_video": (
        "The stimulus's picture: a video with the same name as its sound file. '(the same "
        "file)' means the sound is the video's own track. Empty: an audio-only stimulus."),
    "col_recording": (
        "The recording's identifier: the legacy prefix (01 in 01_ang_f.wav) or the speaker "
        "entity of a BIDS-style name."),
    "col_emotion": (
        "The intended emotion, read from the name (ANG/HAP/NEU/SAD/SCA, CAL/DIS/SUR, or "
        "emotion-...)."),
    "col_sex": "The speaker's sex, read from the name: f, m or u (unknown).",
    "col_status": (
        "ok: a session can play it. UNRECOGNIZED: the name can't be read; rename the file to "
        "include it. Not one of Emognition's emotions: the name is fine, the clip isn't used."),
    "balance": (
        "Clips per emotion and speaker sex. Unequal counts let a response bias score above "
        "chance: always answering the commonest emotion is right as often as it occurs."),
    # Clip check
    "check_again": (
        "Read the folder again and quick-check every file: level, clipping, DC offset, noise "
        "floor, speech span and flags. About a millisecond a clip; nothing is written."),
    "deep": (
        "Make a spectrogram card for every clip (the Cards view), on one time scale, to look "
        "over the whole set at once. The estimate is measured on this computer; Cancel stops "
        "it and keeps the cards made so far."),
    "cancel": "Stop the analysis; the cards made so far stay.",
    "view_table": (
        "One row per clip: the quick check's numbers and flags. Click a column header to sort; "
        "flagged clips come first."),
    "view_cards": "A spectrogram card for every clip (click Analyze to fill it).",
    "flagged_only": "Show only the clips with a flag.",
    "play_clip": (
        "Hear the selected clip as a participant will: through the session's audio path, at its "
        "Volume (Space, or a double-click, does the same). The first play takes a second or two "
        "to open the audio device."),
    "col_flag": "\u26a0 = at least one flag: worth a listen. Hover the row for the details.",
    "col_wave": "The waveform (full scale = the cell's height), the detected speech shaded.",
    "col_duration_clip": "File length.",
    "col_peak_clip": "The highest sample, dBFS (0 = full scale).",
    "col_rms_clip": "RMS level of the whole file, silence included, dBFS.",
    "col_lead_clip": "Silence before the detected start of speech.",
    "col_tail_clip": "Silence after the detected end of speech: what the file-offset RT includes.",
    "col_noise": (
        "The level of the quietest 5 % of 20 ms frames: the background. 'digital silence': at "
        "the 16-bit floor or below."),
    "col_format": "Sample rate and channels.",
    "col_video": (
        "The stimulus's video: its size and frame rate (\"own sound\": the sound is the video's "
        "own track, there being no sound file of the same name). Hover for the file name."),
    "col_flags": "What the quick check found; hover the row for what each means and what to do.",
    # Loudness & trim
    "method": (
        "What to equalise. RMS level, the default, gives every clip the same average level, "
        "so the SPL tone played from the calibrated folder matches each clip, not just their "
        "average. Perceived loudness (LUFS) weights frequencies roughly as the ear does and "
        "skips pauses. Peak only lines up the loudest samples."),
    "method_lufs": (
        f"ITU-R BS.1770 integrated loudness: K-weighted (the ear's frequency sensitivity, "
        f"roughly) and gated, so pauses don't count. Target {minus(f'{_LUFS_TARGET:g}')} LUFS "
        "(EBU R128). Clips under 0.4 s can't be measured."),
    "method_rms": (
        f"The default. Root-mean-square level of the clip as it is written, pauses included, in dBFS. "
        f"Target {minus(f'{_RMS_TARGET:g}')} dBFS: afterwards every clip has the RMS the SPL "
        "tone plays at. Close to what the original version did."),
    "method_peak": (
        f"Every clip's highest sample brought to {minus(f'{_PEAK_TARGET:g}')} dBFS. Equal peaks "
        "are not equal loudness; use it only to match another lab's peak-normalised set."),
    "preview": (
        "Measure every file and show what calibration would change: the table and the charts. "
        "Nothing is written."),
    "apply": (
        "Write the calibrated copies -- whatever is ticked: the level, the silences -- to a new folder "
        "(same names, same sample format) "
        f"plus {SIDECAR_NAME}; the originals are never changed. Videos are copied unchanged, "
        "with a record of where each calibrated sound starts in its video. Then every clip is "
        "measured again, so the charts show what was written."),
    "cancel_apply": (
        "Stop after the clip being written. The new folder is then incomplete (and has no "
        f"{SIDECAR_NAME}): don't use it; Apply again to finish it."),
    "equalise": (
        "Bring every clip to the same level (the method beside it). Unticked: the levels are "
        "left exactly as recorded, and only the silences are set."),
    "silence": (
        "Give every clip the same silence around its speech. Each side has its tick and its "
        "margin: a longer silence is trimmed down to the margin, a shorter one is padded up to it."),
    "silence_before": (
        "Give every clip the same silence before the speech: the margin beside this. A longer "
        "silence is cut down to it; a shorter one is padded up to it with silence. Unticked: "
        "every clip keeps its start as recorded -- its lead-in can be part of a stimulus's "
        "timing, and of a face's first frames. A video is never cut (the session shows the "
        "stretch of it that matches the calibrated sound), and a stimulus with a video is never "
        "padded: there is no picture to show under added silence."),
    "silence_after": (
        "Give every clip the same silence after the speech: the margin beside this. A longer "
        "silence is cut down to it; a shorter one is padded up to it with silence. Unticked: "
        "every clip keeps its end as recorded (the reaction time from the end of the file then "
        "includes whatever silence that is; the one from the end of speech doesn't)."),
    "pad_before": (
        f"The silence every clip gets before the speech ({_PAD_MS:.0f} ms by default; set apart "
        "from the one after it). More keeps more of a face's lead-in before the first word."),
    "pad_after": (
        f"The silence every clip gets after the speech ({_PAD_MS:.0f} ms by default; set apart "
        "from the one before it). The reaction time from the end of the file counts from the "
        "end of this."),
    "use_calibrated": (
        "Point this window at the calibrated folder: check it in Clip check, and set the SPL "
        "tone from the set you will actually present."),
    "use_calibrated_sessions": (
        "Use the calibrated folder for sessions: it becomes the setup window's Stimulus folder, "
        "and this window moves to it too, so the SPL tone is set from what will be played."),
    # Emotions
    "emotion_name": (
        "Your word for this emotion: shown under its face (Caption: English), in the feedback "
        "prompts and in every report. Leave it empty for the built-in name."),
    "emotion_face": "The face as the participant sees it with English captions.",
    "emotion_key": (
        "The key that answers with this emotion. Empty: its number among the faces shown (1, 2, "
        "...), as always. Click the field and press a key, a shortcut such as Ctrl+5, or the "
        "button of a response pad; \u00d7 puts the number back. Your key replaces the number, "
        "and the face then shows none."),
    "replay_key": (
        "The key that replays the clip, when replays are allowed. Empty: R. Click and press a "
        "key to change it; it then replaces R."),
    "next_key": (
        "The key that presses Begin, Next and Continue. Empty: Space or Enter. Click and press a "
        "key to change it; it then replaces them (the buttons can always be clicked)."),
    "reset_keys": "Every key back to the usual one: the faces' numbers, R, Space or Enter.",
    "emotion_code": "The number every report uses for this emotion. It never changes.",
    "emotion_words": (
        "How file names say this emotion: its word (emotion-...), its three-letter tag "
        "(..._TAG_F.wav), and other words that are read as it."),
    "emotion_clips": "Stimuli of this emotion in the folder above.",
    "reset_names": "Back to the built-in names (Happy, Scared, Neutral, Sad, Angry, Calm, Disgusted, Surprised).",
    "chart": (
        "Each dot is a clip, as recorded (grey) and calibrated (purple); hover for the file. "
        "Every value is also in the table below."),
    "col_duration": "File length in seconds: as recorded -> as calibrated.",
    "col_lead": (
        "Silence before the detected start of speech, ms: as recorded -> as calibrated (its "
        "margin, when that side is ticked: trimmed down to it, or padded up to it)."),
    "col_tail": (
        "Silence after the detected end of speech, ms -- the gap between end of speech and "
        "end of file, which the file-offset RT includes: as recorded -> as calibrated (its "
        "margin, when that side is ticked: trimmed down to it, or padded up to it)."),
    "col_loudness": (
        "Measured on the clip as it is written, its silences set (how the gain is computed): "
        "before -> after."),
    "col_peak": "Highest sample, dBFS: before -> after the gain.",
    "col_gain": "The gain applied: target minus measured, less where the peak ceiling caps it.",
    "col_note": (
        "A clip whose sound file and video disagree in length, with nothing to say where the "
        "sound belongs, can't be calibrated: Apply refuses until it is fixed. "
        f"PEAK-LIMITED: reaching the target would push a sample above "
        f"{minus(f'{DEFAULT_CEILING_DB:g}')} dBFS, so the gain stops there and the clip stays "
        "quieter than the target by the amount shown. Not padded: a stimulus with a video keeps "
        "a silence shorter than its margin, there being no picture to show under added silence."),
    # SPL tone
    "seconds": "How long the tone plays (2-300 s); Stop ends it early.",
    "play_tone": (
        "Play a steady 1 kHz tone at the folder's average level, through the same stereo stream "
        "and at the same Volume as the session's clips."),
    "stop": "Stop the tone.",
    "volume": (
        "The Volume the tone plays at: the setup window's (sessions play at it). Set it there "
        "before calibrating, then leave it alone."),
}


# -- How it works: Stimuli / naming ------------------------------------------

def databases_help() -> str:
    """"Where to find stimuli": the database records (core/databases.py) for the help panel."""
    import html

    from ..core.databases import DATABASES, DISCLAIMER

    blocks = [f'<h3>Where to find stimuli</h3><p class="muted">{html.escape(DISCLAIMER)}</p>']
    for db in DATABASES:
        uses = "Import database&hellip; reads its downloads." if db.imports else \
            "Rename its files to Emognition's names to use them."
        if db.key == "ravdess-landmarks":
            uses = "Not clips: tracking data, matched to imported RAVDESS clips through stimuli.tsv."
        blocks.append(
            f'<p><a href="{html.escape(db.url)}"><b>{html.escape(db.name)}</b></a> &mdash; '
            f"{html.escape(db.media)}. {html.escape(db.speakers)}; {html.escape(db.language)}.<br>"
            f"<b>Emotions:</b> {html.escape(db.emotions)}."
            + (f" <i>Beyond Emognition's eight:</i> {html.escape(db.beyond)}." if db.beyond else "")
            + "<br>"
            f"<b>Licence and access</b> (checked {db.verified}): {html.escape(db.licence)} "
            f"{html.escape(db.access)}<br>"
            f"<b>In Emognition:</b> {uses}"
            + (f'<br><span class="muted">{html.escape(db.citation)}</span>' if db.citation else "")
            + "</p>")
    return "\n".join(blocks)


def stimuli_help() -> str:
    return f"""
<h3>What a file name must say</h3>
<p>Each recording needs an <b>emotion</b> and the speaker's <b>sex</b> in its name.
Two schemes are understood (letter case doesn't matter):</p>
<ul>
<li><b>BIDS-style</b> (recommended): key-value pairs joined by "_", e.g.
<code>speaker-01_emotion-happy_sex-f.wav</code>. Required: <code>emotion</code>
(happy, scared, neutral, sad, angry, calm, disgusted, surprised; "fearful" is
read as scared, "disgust" as disgusted) and <code>sex</code> (f, m, u). Optional: <code>speaker</code>, <code>lang</code>,
<code>intensity</code>, <code>sentence</code>, <code>take</code>, <code>voice</code>;
any other key is kept.</li>
<li><b>Legacy</b> (the MATLAB version's): <code>&lt;id&gt;_&lt;EMO&gt;_&lt;G&gt;.wav</code>
with EMO = ANG, HAP, NEU, SAD or SCA (and CAL, DIS, SUR for the three the
original didn't have) and G = F or M, e.g. <code>01_ang_f.wav</code>.</li>
</ul>
<p>A <b>video</b> is named exactly as its sound would be
(<code>speaker-01_emotion-happy_sex-f.mp4</code>). With a sound file of the same
name beside it, that file is its sound; without one, the video's own sound track
is. The table lists each such stimulus once.</p>
<p>A file that matches neither is listed as UNRECOGNIZED and never played. A
well-formed name with another emotion (contempt, boredom&hellip;) is listed
as <i>not one of Emognition's emotions</i>: nothing is wrong with it, it just isn't
used. Every recognised clip of an emotion being tested is one trial. The reports code the
emotions 1 Happy, 2 Scared, 3 Neutral, 4 Sad, 5 Angry, as the original did, then
6 Calm, 7 Disgusted, 8 Surprised (the <b>Emotions</b> tab has the list, and renames them).</p>

<h3>Balance</h3>
<p>The chart counts clips per emotion and speaker sex. With equal counts,
chance is 1/k for k emotions whatever a participant favours; with unequal
counts, always answering the commonest emotion scores above 1/k.</p>

<h3>The manifest</h3>
<p><b>Write stimuli.tsv + .json</b> saves one row per file &mdash; recording ID,
speaker, emotion, sex, language, intensity, word, processing status (clipped,
trimmed, normalized, loudness), include, notes &mdash; to edit in a spreadsheet;
writing it again keeps what you typed. <code>stimuli.json</code> is its data
dictionary (each column's meaning and allowed values, BIDS-style), so the folder
documents itself.</p>

<h3>Import database</h3>
<p>Published databases name their files their own way (RAVDESS:
<code>01-01-05-01-01-01-01.mp4</code>) and often ship them in zip files.
<b>Import database&hellip;</b> copies one into a new folder with Emognition's
names, straight from the zip files or the unpacked folders: each recording's
video and sound file side by side
(<code>speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.mp4</code>
and <code>&hellip;.wav</code>). You choose spoken or sung clips, every emotion
or only the original five, and only recordings with video. The download is never changed;
<code>stimuli.tsv</code> keeps every original name (so companion data such as
the RAVDESS landmark tracking still matches), and <code>README.md</code> and
<code>dataset_description.json</code> carry the licence and the citation. Then
calibrate the new folder as any other.</p>

<h3>Rename legacy &rarr; canonical</h3>
<p>Renames legacy files in place to BIDS-style names
(<code>01_ang_f.wav</code> &rarr; <code>speaker-01_emotion-angry_sex-f.wav</code>),
after asking. It is the only button in this window that changes the recordings
folder: it never overwrites a file, a sound file and its video are renamed
together or not at all, and the manifest rows follow their files.</p>
""" + databases_help()


# -- How it works: Emotions --------------------------------------------------

def emotions_help() -> str:
    from ..core.emotions import EMOTION_WORDS, EMOTIONS_IN_ORDER

    rows = []
    for emotion in EMOTIONS_IN_ORDER:
        others = sorted(w for w, e in EMOTION_WORDS.items()
                        if e is emotion and w not in (emotion.word, emotion.tag))
        also = f" (also read: {', '.join(others)})" if others else ""
        rows.append(f"<li><b>{int(emotion)} {emotion.default_label}</b> &mdash; "
                    f"<code>emotion-{emotion.word}</code>, tag <code>{emotion.tag.upper()}</code>{also}</li>")
    return f"""
<h3>The eight emotions</h3>
<p>The original program tested five emotions, coded 1 to 5 in every report it
wrote. Emognition keeps those codes and adds the three that RAVDESS has beyond
them, as 6, 7 and 8:</p>
<ul>{''.join(rows)}</ul>
<p>A session tests the emotions ticked in the setup window: only their clips are
played and only their faces shown. Calm, Disgusted and Surprised are ticked for
you when the Stimulus folder has such clips.</p>

<h3>Your own names</h3>
<p>Labs call the same category by different words &mdash; <i>fearful</i> or
<i>afraid</i> for scared, <i>mad</i> for angry. Type your word beside an emotion
and it is used wherever a person reads that emotion's name:</p>
<ul>
<li>under its face, when the setup window's Caption is <b>English</b> (in lower
case, like the built-in words; the picture here shows it);</li>
<li>in the Familiarization and Practice prompts ("This was: Fearful");</li>
<li>in the experimenter's monitor and in every report: the tables, and the
<code>true_emotion</code> and <code>chosen_emotion</code> columns of the CSV.</li>
</ul>
<p><b>What a name never changes:</b> the emotion's code (so data from labs that
use different words can still be pooled by <code>true_code</code> and
<code>chosen_code</code>), the file names, and the Spanish and Chinese captions,
which have their own words. Each session's <code>.json</code> lists the answers
on offer with the names in force (<code>answers</code>).</p>
<p>A name can have {_MAX_NAME} characters; two emotions can't share one; and the
caption type has Latin, Greek and Cyrillic letters. Names are saved with the
setup window's settings.</p>

<h3>Keys</h3>
<p>A participant answers by clicking a face or pressing its key: its number
among the faces shown, 1 to N. <b>Replay</b> is R, and <b>Begin / Next</b> is
Space or Enter. To give any of them another key &mdash; for a response pad, whose
buttons send whatever keys it was programmed with &mdash; click its <b>Key</b>
field and press the key, the shortcut (Ctrl+5) or the pad's button.</p>
<ul>
<li>Your key <b>replaces</b> the usual one: an emotion given Ctrl+5 no longer
answers to its number, and its face shows no number. The others keep theirs.</li>
<li>A key is the key <i>and</i> what is held with it: 5 and Ctrl+5 are different
keys. Num Lock and Caps Lock don't matter.</li>
<li><b>P</b>, <b>Esc</b>, <b>Y</b> and <b>N</b> are yours (pause, quit and its
question) and can't be given away.</li>
<li>Only keys that arrive the same on every system are taken: letters, digits,
F1&ndash;F12, the arrows, Space, Enter and the numeric keypad (with Num Lock on),
alone or with Ctrl or Alt; Shift only with letters and function keys. Ctrl+Alt
together and Alt with a function key belong to the desktop.</li>
<li>Two actions can't share a key. If your key for one emotion is another
face's number in a session (your 3 for Happy while Neutral is the third face),
the setup window says so when you click Proceed.</li>
<li>Set the keys with the keyboard on an English layout, and keep it there for
the sessions: under another layout the keys have other names.</li>
</ul>
<p>The session's <code>.json</code> records each answer's key and what Replay
and Begin / Next answered to; the per-trial CSV says whether each answer was a
key or a click (<code>answered_with</code>).</p>

<h3>Emotions other databases have</h3>
<p>These eight cover RAVDESS, CREMA-D, SAVEE, eNTERFACE'05, JAVMEPS and TESS
entirely. Some databases label emotions Emognition has no face for:
<b>contempt</b> (MEAD, GEMEP), <b>boredom</b> (EMO-DB), <b>frustration</b> and
<b>excitement</b> (IEMOCAP, MSP-IMPROV), and GEMEP's finer ones (amusement,
pride, relief, interest, despair, irritation, anxiety, tenderness&hellip;). A
clip named with one of those is listed in <b>Stimuli / naming</b> as <i>not one
of Emognition's emotions</i> and is never played.</p>
"""


# -- How it works: Clip check ------------------------------------------------

def clips_help() -> str:
    return f"""
<h3>Quick check first, then in depth</h3>
<p>The table checks every stimulus's sound at once, about a millisecond a clip:
its level, clipping, DC offset, noise floor and where the speech starts and
ends. For a stimulus with a video, the sound is its sound file of the same name,
or else the video's own track; the <b>Video</b> column gives the picture's size
and frame rate. Clips with a flag come first &mdash; those are the ones worth a
listen. Click a column header to sort; hover a row for every number.</p>
<p>Select a clip to see it in full below: waveform, spectrogram and RMS curve,
with the detected speech and, washed out, what trimming would cut. A stimulus
with a video also shows its <b>picture</b> on top, as tiles on the same time
axis (each tile is the frame on screen at its middle), so the face can be seen
to start talking where the speech starts &mdash; and the trim's wash covers the
picture too, as calibration cuts both. The line above it says how the video's
own sound lines up with a separate sound file (in RAVDESS it is one frame,
33 ms, later; sessions play the sound file). <b>Play</b> (or Space, or a
double-click) plays the sound through the session's own audio path, at its
Volume, with a playhead.</p>
<p><b>Analyze</b> makes a spectrogram card for every clip (the Cards
view), so the whole set can be looked over at once. The button says roughly how
long it will take on this computer, and it can be cancelled.</p>

<h3>Reading the large view and the cards</h3>
<p>The cards are all on one time scale (the longest file's), so an odd length
stands out; the grey area is past the end of that file.</p>
<ul>
<li><b>Waveform</b> (top): the samples, channels averaged; the edges are full
scale. Red bars at the top and bottom: clipped samples.</li>
<li><b>Spectrogram</b> (middle): 0&ndash;{SPEC_MAX_HZ / 1000:g} kHz,
{SPEC_WINDOW_MS:g} ms Hann windows every {SPEC_HOP_MS:g} ms, a
{SPEC_RANGE_DB:g} dB range below the clip's maximum (brighter is louder).
Look for hum (a steady line at 50/60 Hz and its harmonics, along the bottom),
hiss (a haze over all frequencies in the pauses), clicks (thin vertical lines)
and band limits (nothing above about 3.4 kHz is a telephone-band recording).</li>
<li><b>RMS curve</b> (bottom): the short-time RMS the end-of-speech detector
decides on (20 ms frames every 10 ms), on a fixed
{minus('-70')}&hellip;0 dBFS scale so levels compare from card to card. Dashed:
the detector's threshold, {abs(THRESHOLD_DB):g} dB below the loudest frame.
Shaded, between the lines: the detected speech.</li>
</ul>

<h3>The numbers</h3>
<p><b>Peak</b>: the highest sample. <b>RMS</b>: the whole file, silence
included. <b>Before / after</b>: the silence before the detected start and after
the detected end of speech. <b>Noise</b>: the level of the quietest 5 % of
frames &mdash; "digital silence" means the pauses are at the 16-bit floor or
below. All in dBFS = 20&middot;log<sub>10</sub>(value), full scale = 1, so a
full-scale sine has an RMS of {minus('-3')} dBFS.</p>

<h3>The flags</h3>
<ul>
<li><b>Clipped</b>: samples at full scale. Turning the clip down doesn't remove
the distortion &mdash; re-record it or leave it out.</li>
<li><b>DC offset</b>: the mean sample is {DC_LIMIT * 100:g} % of full scale or
more. It wastes headroom and biases RMS; an editor's high-pass filter removes it.</li>
<li><b>Low level</b>: the peak is below {minus(f'{QUIET_PEAK_DB:g}')} dBFS.
Normalising raises it, noise and all.</li>
<li><b>Noisy</b>: the background is within {NOISE_MARGIN_DB:g} dB of the loudest
speech. The end of speech is found {abs(THRESHOLD_DB):g} dB below the loudest
frame, so noise may count as speech: trimming and the speech-offset RT are
unreliable for that clip.</li>
<li><b>Speech at the edge</b>: under {EDGE_S * 1000:g} ms of silence before or
after the speech &mdash; the recording may be cut off.</li>
<li><b>Sample rate / channels</b> unlike most of the folder: usually a different
recording chain.</li>
<li><b>Out of step</b>: a sound file and its video differ in length and no
calibration.json says where the sound belongs in the picture (a trimmed sound
beside an untrimmed video, for instance). Sessions with a picture refuse it,
naming it; use the untrimmed sound file, or remove it to use the video's own
sound.</li>
<li><b>Silent track</b>: the sound is a video's own track, and it is digital
silence (a video-only file). Put a sound file of the same name beside it.</li>
</ul>
"""


# -- How it works: Loudness & trim -------------------------------------------

def _folder_numbers(plan: BatchPlan) -> str:
    """This folder's silences and loudness, before and after, in words."""
    clips = plan.clips
    tails = [(c.orig_duration - c.offset_s) * 1000.0 for c in clips]
    leads = [c.onset_s * 1000.0 for c in clips]
    loud = [c.measured_db for c in clips]
    limited = [c for c in clips if c.will_limit]
    unit = "LU" if plan.method is NormalizationMethod.LUFS else "dB"
    pad, pad_after = plan.pad_s * 1000.0, plan.pad_after_s * 1000.0
    parts = [
        f"<p><b>In this folder</b> ({len(clips)} files): speech ends "
        f"{_num(f'{min(tails):.0f}')}&ndash;{_num(f'{max(tails):.0f}')} ms before the end of the "
        f"file (mean {_num(f'{sum(tails) / len(tails):.0f}')} ms) and starts "
        f"{_num(f'{min(leads):.0f}')}&ndash;{_num(f'{max(leads):.0f}')} ms after its beginning. ",
    ]
    parts.append(_silences_in_words(plan, pad, pad_after))
    parts.append(
        f"Measured {in_sentence(TITLES[plan.method])} spans {_num(f'{min(loud):.1f}')} to {_num(f'{max(loud):.1f}')} "
        f"(a spread of {_num(f'{max(loud) - min(loud):.1f}')} {unit}).")
    if not plan.normalize:
        parts.append(" The levels are left as they are.")
    if limited:
        short_by = [plan.gain_applied_db(c) - c.gain_db for c in limited]
        parts.append(
            f" {len(limited)} clip{'s' if len(limited) != 1 else ''} will be peak-limited, ending "
            f"{_num(f'{-max(short_by):.1f}')}&ndash;{_num(f'{-min(short_by):.1f}')} dB below "
            "the target.")
    parts.append("</p>")
    return "".join(parts)


def _silences_in_words(plan: BatchPlan, pad: float, pad_after: float) -> str:
    """What every clip's silences will be, and how many clips are padded to get there."""
    if not plan.trim:
        return "The silences are left as they are. "
    if plan.trim_start and plan.trim_end:
        margins = (f"{pad:.0f} ms of silence on each side" if pad == pad_after
                   else f"{pad:.0f} ms of silence before the speech and {pad_after:.0f} ms after it")
        other_side = ""
    elif plan.trim_start:
        margins, other_side = f"{pad:.0f} ms of silence before the speech", "; its end stays as recorded"
    else:
        margins, other_side = f"{pad_after:.0f} ms of silence after the speech", "; its start stays as recorded"
    padded = sum(1 for c in plan.clips if c.added_ms >= WORTH_SAYING_MS)
    short = sum(1 for c in plan.clips if not_padded_note(plan, c))
    said = f"Calibrated, every clip has {margins}{other_side}"
    if padded:
        said += (f" ({padded} clip{'s' if padded != 1 else ''} with less "
                 f"{'are' if padded != 1 else 'is'} padded up to it)")
    if short:
        said += (f" &mdash; except {short} with a video, which can't be padded and "
                 f"keep{'s' if short == 1 else ''} what {'it has' if short == 1 else 'they have'}")
    return said + ". "


def loudness_help(plan: BatchPlan | None = None) -> str:
    numbers = _folder_numbers(plan) if plan is not None and plan.clips else (
        '<p class="muted">Press Preview to see this folder\'s numbers here.</p>')
    return f"""
<h3>End of speech is not end of file</h3>
<p>Each file is mixed to mono and its RMS is taken in 20 ms frames every 10 ms.
Frames within {abs(THRESHOLD_DB):g} dB of the file's loudest frame count as
speech (a threshold relative to each recording, so it adapts to its level).
<b>Start of speech</b> = the start of the first speech frame; <b>end of
speech</b> = the end of the last one. What follows it to the end of the file is
trailing silence &mdash; and breaths or noise quieter than the threshold.</p>
{numbers}

<h3>Trimming and padding: one margin</h3>
<p>A calibrated clip runs from {_PAD_MS:.0f} ms before the start of speech to
{_PAD_MS:.0f} ms after its end (the two fields of <b>Set silence</b>, a margin
for each side): enough to protect soft onsets (/f/, /s/, /h/) and release
bursts without audible dead air. Trimming and padding are the two sides of that
one coin. A silence <b>longer</b> than its margin is cut down to it; one that
is <b>shorter</b> &mdash; a recording cut close to the word &mdash; is
<b>padded</b> up to it with digital silence. So before calibration a clip
carries whatever silence was recorded; after it, exactly its margins, the same
for every clip.</p>
<p>Nothing new is heard where silence is added: before a file starts and after
it ends the sound card plays silence anyway, so the step to the first sample
is the one that was always there. What changes is the timing: every clip's
speech now starts, and ends, at the same distance from the file's edges (see
<i>Reaction times</i>, below).</p>
<p>Padding gives a recording its margin; it can't give back a sound that was
cut off. <b>Clip check</b> flags those in the folder as recorded (<i>Speech at
the edge</i>): look there first, because a calibrated copy, with its margin of
silence, no longer shows it.</p>

<h3>Each adjustment is yours to leave out</h3>
<p>Three things are done, and each has its tick: <b>Equalise</b> the level,
set the silence <b>before</b> the speech, set the silence <b>after</b> it.
Untick what you don't want &mdash; only the level, say, with every clip's
lead-in left as it was recorded; or only the silences. The two are set
separately: each has its own margin (a longer lead-in for a face, say, than
the voice needs after its last word). What is unticked is not touched, the
charts show it unchanged, and <code>{SIDECAR_NAME}</code> says which
adjustments were made, with what margins, and how much silence each file lost
or was given.</p>

<h3>Videos</h3>
<p>A stimulus with a picture is calibrated through its sound: the sound file of
the same name, or else the video's own sound track (written out as a
<code>.wav</code> of the same name). The video itself is <b>copied
unchanged</b> &mdash; never re-encoded, never cut. Trimming shortens the sound,
so <code>{SIDECAR_NAME}</code> records where the calibrated sound's first
sample falls in its video, and a session shows only that stretch of picture:
sound and lips stay together, to the sample.</p>
<p>A stimulus with a video is trimmed but <b>never padded</b>: there is no
picture to show under added silence, before the first frame or after the last.
One whose silence is shorter than its margin keeps it, and its Note says how
much that is.</p>
<p>A separate sound file is taken to start with the video's first frame (how
databases publish their recordings). When the two lengths differ by more than
50 ms and no record says why &mdash; typically a sound file trimmed elsewhere
beside its untrimmed video &mdash; that clip can't be calibrated: playing it
would put voice and lips out of step. Use the untrimmed sound file, or remove it
to use the video's own sound.</p>

<h3>Loudness</h3>
<ul>
<li><b>RMS</b> (default): 20&middot;log<sub>10</sub> of the clip's RMS as it is
written (its silences set), pauses included. Target {_num(f'{_RMS_TARGET:g}')} dBFS. Every calibrated clip
then has the same RMS, the quantity the SPL tone reproduces, so the meter
reading holds for each clip, not just on average (a PEAK-LIMITED clip stays
below it).</li>
<li><b>LUFS</b>: ITU-R BS.1770 integrated loudness &mdash; K-weighted
(a high-shelf plus a high-pass filter, roughly the ear's sensitivity) and gated
(400 ms blocks quieter than {minus('-70')} LUFS, or more than 10 LU below the
rest, are ignored), so pauses don't count. Target {_num(f'{_LUFS_TARGET:g}')}
LUFS (EBU R128).</li>
<li><b>Peak</b>: the highest sample. Target {_num(f'{_PEAK_TARGET:g}')} dBFS.</li>
</ul>
<p>Gain = target &minus; measured, applied to the clip as written. No sample may
pass {_num(f'{DEFAULT_CEILING_DB:g}')} dBFS: where the gain would push one past
it, the gain stops so the peak lands exactly there, and the clip is flagged
<b>PEAK-LIMITED</b> (quieter than the target by the amount shown).</p>

<h3>What Apply writes</h3>
<p>A new folder <code>&lt;folder&gt;_calibrated</code>: the same file names and
sample format (16-bit stays 16-bit), the videos, the folder's README, licence
and citation files, and <code>{SIDECAR_NAME}</code> with the method, target,
ceiling, margins and every file's trimmed and added silence and gain (and, for
a video, where its sound starts), for the methods section. The originals are never changed. Point
the setup window's <b>Stimulus folder</b> at the calibrated folder to use it.</p>

<h3>Reaction times</h3>
<p>Answers are taken once a clip has finished playing. The <b>file-offset
RT</b> (the default, as in the original) counts from the end of the file, so
the trailing silence is time the participant has already had to decide: it
varies from clip to clip before calibration, and is the same for every clip
after it &mdash; the margin, {_PAD_MS:.0f} ms unless you set another &mdash;
for the recording with a second to spare, which is trimmed, and for the one cut
20 ms after its last word, which is padded. (A stimulus with a video is never
padded: its trailing silence can stay shorter.) The <b>speech-offset RT</b>
counts from the detected end of speech (file-offset RT + trailing silence), so
it measures the same thing before and after calibration &mdash; though it can't
be shorter than the trailing silence, since answers wait for the end of the
file: another reason to keep that silence short, and the same. Onset RTs count
from the start of the file, so setting the silence before the speech moves
them too, by what is trimmed or added.</p>
"""


# -- How it works: SPL tone --------------------------------------------------

def tone_numbers(rms: float, volume: float) -> str:
    """The folder's level, the tone's, and what leaves the app at this Volume."""
    vol_db = db(volume) if volume > 0 else float("-inf")
    out = db(rms) + vol_db
    return (
        f"<p><b>This folder</b>: average RMS {_num(f'{rms:.4f}')} = "
        f"{_num(f'{db(rms):.1f}')} dBFS. <b>The tone</b>: 1 kHz at "
        f"{_num(f'{db(rms):.1f}')} dBFS RMS (peak {_num(f'{db(rms * math.sqrt(2)):.1f}')} dBFS). "
        f"<b>At Volume {volume:.2f}</b> ({minus(f'{vol_db:+.1f}')} dB) it leaves the app at "
        f"{_num(f'{out:.1f}')} dBFS RMS &mdash; as the clips do, on average.</p>")


def tone_help(rms: float | None = None, volume: float = 0.8) -> str:
    numbers = tone_numbers(rms, volume) if rms else (
        '<p class="muted">Measuring the folder...</p>')
    return f"""
<h3>Why a tone</h3>
<p>Digital levels (dBFS) say nothing about how loud a clip is at the
participant's ear: that depends on the sound card, the system volume, the
amplifier and the headphones or loudspeakers. Speech is no good for setting it
&mdash; a meter's reading swings by 20 dB or more between syllables and pauses
&mdash; so you set the level with a steady tone at the stimuli's average level,
and read that.</p>

<h3>What it is</h3>
<p>A 1 kHz sine whose RMS equals the average RMS of the folder's files (each
file's whole length, silence included; a stereo file counts the mean of its two
channels' RMS), so
the meter's reading for the tone is the long-term average level of the stimuli
as they are played. It fades in and out over 50 ms so it starts and stops
without a click.</p>
{numbers}

<h3>How</h3>
<ol>
<li>Set the <b>Volume</b> in the setup window first: the tone plays at it,
through the same stereo stream as the clips.</li>
<li>Put the meter's microphone where the participant's head will be
(loudspeakers), or the earphone on a coupler or artificial ear (headphones).</li>
<li>Press <b>Play tone</b> and turn the amplifier or the system volume (not the
app's Volume) until the meter reads your protocol's level, e.g. 65 dB SPL.
Slow time weighting gives a steady reading; at 1 kHz the A, C and Z weightings
are all 0 dB, so any of them reads the same.</li>
<li>Then leave every volume control alone for all sessions. Changing the app's
Volume from 1.00 to 0.75 lowers every clip by 2.5 dB.</li>
</ol>

<h3>Which folder</h3>
<p>Set the level from the set you will present: after <b>Apply</b> in Loudness
&amp; trim, switch this window to the calibrated folder (trimming and normalising both
change the files' RMS). Check the level again at the start of each testing
day.</p>
"""
