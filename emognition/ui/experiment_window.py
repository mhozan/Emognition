# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The experiment window: play clips, collect responses, optionally give feedback.

This is the first piece that touches PsychoPy's drawing/timing machinery. It is
deliberately thin: it *presents* stimuli and *captures* responses, then hands
plain :class:`~emognition.core.Response` objects to the UI-free core for scoring.
No statistics live here.

Three session modes (see :class:`~emognition.core.SessionMode`):

* **TEST** -- standard. Clips play, participant responds, no feedback.
* **PASSIVE_TRAINING** -- clips play, correct answer glows for ``feedback_duration``
  seconds, participant does not respond. Use before a test block to teach the
  emotion-face mapping.
* **ACTIVE_TRAINING** -- participant responds, then the correct answer glows green
  and (if wrong) their choice glows orange for ``feedback_duration`` seconds.
  Responses are recorded so a learning-curve is available in the report. With
  ``retry_until_correct`` (the original's "Try until you get it right!") a wrong
  face is greyed out and the participant answers again until right; the first
  answer is the one scored, and every answer is kept in ``Response.choices``.

A session runs in three steps, mirroring the original's "Begin Test" flow
(proceed.m -> pb_beginner.m)::

    prepare(trials)     open the audio stream, decode backgrounds, warm up the GPU
    wait_for_begin()    background + a big "Begin" button; returns the start time
    run(trials)         the trials themselves

The trial loop (Test mode)::

    for each clip:
        (between trials) switch the background picture if the plan says so
        show the N emoticon buttons (greyed)
        schedule the audio to start at a known instant  -> that instant is t=0
        spin the draw/flip loop, polling keyboard + mouse, until a response
        RT = (response time) - (t=0); offset RT = onset RT - clip duration

The experimenter's keys: **P** pauses (P again resumes) and **Escape** asks
"Quit this session?" (Y quits, N carries on) -- one stray press by the
participant used to end the session. A clip or an answer interrupted either way is replayed
from the start (an RT that spans a pause would be meaningless) and counted in
``Response.n_pauses``.

Between trials, optional pacing (core/pacing.py; all off by
default, none of it tied to correctness): a star every N trials, a break screen
every N trials, and a "Ready for the next one?" button -- the original's Extra
button -- that the participant clicks to hear the next clip.

Two response modalities, one shared clock (reset at audio onset):
  * number keys 1..N  -> pyglet keyboard via psychopy.event (or the keys the
    experimenter chose, shortcuts such as Ctrl+5 included: core/keys.py)
  * clicking a face   -> mouse, faithful to the original GUI
Both are timed at frame resolution against a clock zeroed at the (precisely
scheduled) audio onset; we store which modality produced each RT
(``Response.answered_with``).

Two arrangements of the faces (core/layout.py). A click's reaction time includes
the pointer's travel to the face, so where the faces are matters:

* **ring** -- the faces, as round buttons, on a circle at the right of the
  screen; the prompt and a stimulus's picture keep the left, as beside the
  column. The pointer is hidden while a clip plays and put at the circle's
  centre when the answer opens: every face is the same distance away. Whether
  it really started there is read off its first movement (a pointer the system
  refused to move shows up where it was), and counted for the reports
  (:meth:`TestExperiment.timing_summary`). Where the system won't let a program
  move the pointer (some Wayland desktops), two such answers in a row switch
  the session to a round button at the circle's centre that the participant
  clicks before each clip, so the pointer starts from there all the same. (The
  optional Next button is that same button, in this layout.)
* **column** -- the original's column on the right, the pointer left where it is.

Why not PsychoToolbox's keyboard (sub-ms)? Its PsychHID C thread intermittently
corrupts the Python heap on this Linux stack -> random segfaults in the garbage
collector. iohub (separate process) is crash-free but its keyboard event
timestamps were unreliable here. The pyglet path is in-process, robust, and its
~refresh-rate resolution is dominated by audio-output latency anyway.

Frame-loop hygiene: because RTs are sampled once per frame, anything slow inside
the draw loop coarsens them. So nothing in :meth:`TestExperiment._draw_scene`
rebuilds text or allocates colours: label variants, prompts and feedback rings
are all built up front, and the few values that do change (progress, LED) are
only assigned when they actually change.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

# Audio backend + TextStim race fix MUST be configured before importing
# psychopy.sound / creating any TextStim. Doing it here guarantees the ordering
# no matter who imports this module.
from ..runtime import configure_prefs, harden_psychopy

configure_prefs()
harden_psychopy()

import math  # noqa: E402

import numpy as np  # noqa: E402
import psychtoolbox as ptb  # noqa: E402  (low-level clock: ptb.GetSecs)
from psychopy import core, event, sound, visual  # noqa: E402
from psychopy import logging as psychopy_logging  # noqa: E402

from ..core import (  # noqa: E402
    EMOTIONS_IN_ORDER,
    ORIGINAL_EMOTIONS,
    Emotion,
    Response,
    SessionMode,
    Stimulus,
    reaction_time,
)
from ..audio.source import read_audio  # noqa: E402
from ..core.backgrounds import BackgroundPlan  # noqa: E402
from ..core.keys import Chord, SessionKeys, held, session_keys  # noqa: E402
from ..core.layout import AnswerLayout  # noqa: E402
from ..core.playback import Modality, Playback  # noqa: E402
from ..core.pacing import BREAK, NEXT, STAR, between_trials, star_slots, stars_earned  # noqa: E402
from ..core.timing import ReactionTime  # noqa: E402
from .assets import Caption, emoticon_image, replay_button_path  # noqa: E402
from .backgrounds import BackgroundLayer  # noqa: E402
from ..imaging.faces import BADGE_PAD  # noqa: E402
from ..imaging.stars import star_row  # noqa: E402
from .geometry import (  # noqa: E402
    RING_FACE,
    VIDEO_BOX_CENTRE,
    VIDEO_BOX_SIZE,
    column_layout,
    ring_centre,
    ring_positions,
    ring_stage,
    rounded_rect_vertices,
)

# Sentinel returned by the response loop when the participant asks to replay.
_REPLAY = "__replay__"
# Frames per second for the amplitude envelope driving the LED.
_ENVELOPE_FPS = 60
# The LED brightness is quantised so its colour is only re-assigned on a change.
_LED_LEVELS = 32

# How far in the future to schedule each clip's onset. PsychoToolbox needs a
# small lead time to arm the sound for a sample-accurate start; 200 ms is plenty
# and imperceptible.
_ONSET_LEAD_SECONDS = 0.20

# Opacity levels an emoticon button is drawn at (see EmotionButton.draw).
_OPACITY_ENABLED = 1.0    # response phase
_OPACITY_DISABLED = 0.3   # clip playing: not clickable yet
_OPACITY_DIM = 0.12       # training feedback: not the button being taught
_OPACITY_LEVELS = (_OPACITY_ENABLED, _OPACITY_DISABLED, _OPACITY_DIM)

# Progress bar geometry ('height' units). 0.5 wide so it ends just left of the
# key-number column (and of its panel, when a picture is the background).
_PROGRESS_WIDTH = 0.5
_PROGRESS_Y = 0.44

# The prompt line.
_PROMPT_POS = (-0.15, 0.05)
_PROMPT_HEIGHT = 0.05
_PROMPT_WRAP = 0.7

# The ring layout's round "next" button, at the circle's centre (the faces'
# inner edges are 0.15 from it): clicking it leaves the pointer where every
# answer should start from.
_HOME_BUTTON_RADIUS = 0.085
# The pointer "started at the centre" if its first movement after being sent
# there is seen within this distance of it (a hand already moving covers a few
# hundredths of the screen's height in a frame; a pointer that was never moved
# shows up where it was: on a face, 0.36 away).
_HOME_TOLERANCE = 0.08
# ...and it "has moved" once it is this far from where it was noted to be: more
# than the pixel or two by which a system may report a move it has just made.
_POINTER_MOVED = 0.004
# This many mouse answers in a row that didn't start at the centre: the system
# isn't moving the pointer, so the centre button takes over.
_OFF_CENTRE_LIMIT = 2
_RESPONSE_PROMPT = "Listen, then choose the emotion you heard."
# With a picture, the prompts speak of watching too.
_RESPONSE_PROMPTS = {
    Modality.AUDIO: _RESPONSE_PROMPT,
    Modality.AV: "Watch and listen, then choose the emotion.",
    Modality.VIDEO: "Watch, then choose the emotion you saw.",
}
# Practice, retry until correct: after a wrong pick, then while answering again.
_WRONG_PROMPT = "Not quite!"
_RETRY_PROMPT = "Try again!"
_WRONG_FLASH_SECONDS = 0.8

# Translucent panels behind the text when a picture is the background, so the
# white prompt and key numbers stay readable over any photo.
_PANEL_OPACITY = 0.45
_PANEL_RADIUS = 0.03
_PANEL_PAD = (0.035, 0.022)   # horizontal, vertical padding around a prompt

# The Begin screen: a big, easy target for the participant; Space/Enter for the
# experimenter (or the key chosen for Begin / Next: core/keys.py).
_BEGIN_LABEL = "Begin"
_BEGIN_SIZE = (0.42, 0.14)
_BEGIN_FILL = (242, 239, 255)          # rgb255: soft lavender-white
_BEGIN_FILL_HOVER = (255, 255, 255)
_BEGIN_TEXT = (42, 34, 80)             # the setup window's title colour
# A short, calm pause after Begin before the first clip (hand away from the mouse).
_BEGIN_SETTLE_SECONDS = 0.5

# Optional pacing between trials (core/pacing.py). The original's Extra button
# showed random encouraging sentences (the list didn't survive); these praise
# listening, never the answers, so they can't act as feedback in a Test.
_NEXT_MESSAGES = (
    "Ready for the next one?",
    "Nice listening! Ready?",
    "Keep going! Next one?",
    "Here comes another one!",
)
_NEXT_BUTTON_HEIGHT = 0.11
_BREAK_TITLE = "Time for a short break!"
_BREAK_LABEL = "Continue"
# What's shown while a clip plays, per mode.
_LISTEN_PROMPTS = {
    SessionMode.TEST: "Listen...",
    SessionMode.PASSIVE_TRAINING: "Listen carefully.",
    SessionMode.ACTIVE_TRAINING: "Listen, then choose.",
}
_WATCH_PROMPTS = {
    Modality.AV: {SessionMode.TEST: "Watch and listen...",
                  SessionMode.PASSIVE_TRAINING: "Watch and listen carefully.",
                  SessionMode.ACTIVE_TRAINING: "Watch and listen, then choose."},
    Modality.VIDEO: {SessionMode.TEST: "Watch...",
                     SessionMode.PASSIVE_TRAINING: "Watch carefully.",
                     SessionMode.ACTIVE_TRAINING: "Watch, then choose."},
}
# A video trial: plain refreshes before the onset is scheduled (fresh flip times
# to schedule on), and at most this much memory for one decoded clip (a longer
# clip is decoded smaller; two are held while the next one is prepared).
_PREROLL_FLIPS = 3
_VIDEO_BUDGET_BYTES = 192 * 2**20
_STAR_MESSAGE = "You earned a star!"
_ALL_DONE_MESSAGE = "All done! Thank you!"
_STAR_SECONDS = 1.2
_STAR_Y = 0.395            # a row just under the progress bar
_STAR_MAX_SLOT = 0.055     # widest spacing; many stars share the bar's width

# The experimenter's keys (see the module docstring), and what each overlay says.
_PAUSE_KEY = "p"
_QUIT_KEY = "escape"
_CONFIRM_QUIT_KEYS = ("y",)
_KEEP_GOING_KEYS = ("n", "escape")
_OVERLAYS = {
    "pause": ("Paused", "Press P to continue."),
    "quit": ("Quit this session?", "Y: quit        N: keep going"),
}
_OVERLAY_PANEL_OPACITY = 1.0    # opaque: the prompt or Begin button mustn't show through


class ExperimentAborted(Exception):
    """Raised when the session is quit early (Escape, then Y; or the window closed)."""


class _Interrupted(Exception):
    """A clip or an answer was paused (or nearly quit): replay the trial from the start."""


@dataclass(frozen=True, slots=True)
class _Press:
    """A raw response event: which emotion, when (s since onset), how it arrived."""

    emotion: Emotion
    rt_onset: float
    modality: str  # "key" or "mouse"


class EmotionButton:
    """One clickable emoticon face, plus the emotion it stands for.

    Thin wrapper around a PsychoPy :class:`~psychopy.visual.ImageStim`. Keeping the
    emotion paired with its sprite (rather than juggling parallel lists, as the
    MATLAB code did with ``S.pbe(1..5)``) makes hit-testing self-explanatory.
    """

    def __init__(
        self,
        win: visual.Window,
        emotion: Emotion,
        number: int,
        pos: tuple[float, float],
        size: float,
        caption: Caption,
        *,
        shape: str = "tile",
        hint: bool = True,
    ) -> None:
        self.emotion = emotion
        self.number = number
        self.pos = (float(pos[0]), float(pos[1]))
        self.half = size / 2.0
        self.round = shape == "round"       # a round button (the ring's) or the original's square tile
        self.hint = hint                    # whether its key number is shown
        # The key hint (1..N for the buttons actually shown, not the emotion's
        # canonical code), when it is shown. The original's column has room for
        # a large number to the left of the face. A round button carries it as
        # a small badge on its own rim: the picture is then the face on a canvas
        # a little larger than itself, drawn that much larger, the face still
        # *size* across and centred on *pos*.
        badge = hint and self.round
        shown = size * (1.0 + 2.0 * BADGE_PAD) if badge else size
        self.stim = visual.ImageStim(
            win,
            image=emoticon_image(emotion, caption, key=str(number) if badge else "", shape=shape),
            pos=pos,
            size=(shown, shown),  # square; window 'height' units keep aspect honest
            interpolate=True,   # smooth scaling (PsychoPy's default is nearest-pixel)
            autoLog=False,
        )
        _trilinear(self.stim)   # the 512 px faces are shown at ~130-350 px
        self._stim_opacity = 1.0
        # The column's number -- one TextStim per opacity level. Assigning
        # TextStim.opacity makes PsychoPy rebuild the whole pyglet Label on the
        # next draw (psychopy/visual/text.py), which used to happen for every
        # button on every frame; switching variants is free.
        self._labels = {} if self.round or not hint else {
            level: visual.TextStim(
                win, text=str(number), pos=(pos[0] - size * 0.85, pos[1]),
                height=size * 0.45, color="white", opacity=level, autoLog=False,
            )
            for level in _OPACITY_LEVELS
        }
        # Training-feedback glows: filled circles drawn *behind* the face image,
        # pre-coloured (re-assigning fillColor allocates a Color every frame).
        # Green = correct answer; orange = participant's wrong choice.
        ring = dict(radius=size * 0.58, pos=pos, edges=32, lineColor=None, opacity=0.55, autoLog=False)
        self._rings = {
            "correct": visual.Circle(win, fillColor=(-1.0, 1.0, -1.0), **ring),
            "wrong": visual.Circle(win, fillColor=(1.0, 0.2, -1.0), **ring),
        }

    def draw(self, enabled: bool = True, highlight: str | None = None) -> None:
        """Draw the face; dim it while a clip is playing or during feedback.

        Args:
            enabled:   Full opacity when True (response phase); 0.3 when False
                       (playback phase, buttons not yet active).
            highlight: Training-feedback state for *this* button:
                       ``"correct"`` -- green glow, full opacity;
                       ``"wrong"``   -- orange glow, full opacity (bad choice);
                       ``"dim"``     -- almost invisible (not the focus);
                       ``None``      -- normal enabled/disabled rendering.
        """
        ring = self._rings.get(highlight or "")
        if ring is not None:
            ring.draw()
            opacity = _OPACITY_ENABLED
        elif highlight == "dim":
            opacity = _OPACITY_DIM   # nearly invisible; draws attention to the highlighted button
        else:
            opacity = _OPACITY_ENABLED if enabled else _OPACITY_DISABLED

        if opacity != self._stim_opacity:   # cheap for an ImageStim, but skip the churn
            self.stim.opacity = opacity
            self._stim_opacity = opacity
        self.stim.draw()
        label = self._labels.get(opacity)
        if label is not None:
            label.draw()

    def warm_up(self) -> None:
        """Draw every variant once (texture upload / display lists) before trial 1."""
        for ring in self._rings.values():
            ring.draw()
        self.stim.draw()
        for label in self._labels.values():
            label.draw()

    def clicked_by(self, mouse: event.Mouse) -> bool:
        """True if the cursor is currently inside this face's bounds (the face, not its badge's margin)."""
        x, y = mouse.getPos()
        if self.round:
            return math.hypot(x - self.pos[0], y - self.pos[1]) <= self.half
        return abs(x - self.pos[0]) <= self.half and abs(y - self.pos[1]) <= self.half


class BeginButton:
    """A large rounded button: "Begin", and the between-trial "Next"/"Continue".

    The original's "Begin Test" was a small dark button in the bottom-left corner
    (proceed.m); this one is big enough for any participant to find and hit, and as wide
    as its label needs (never narrower than 3x its height). The rounded outline
    is computed once; ``contains`` tests that exact shape.
    """

    def __init__(
        self,
        win: visual.Window,
        label: str = _BEGIN_LABEL,
        *,
        pos: tuple[float, float] = (0.0, 0.0),
        height: float = _BEGIN_SIZE[1],
    ) -> None:
        self._text = visual.TextStim(
            win, text=label, pos=pos, height=height * 0.46, color=_BEGIN_TEXT,
            colorSpace="rgb255", bold=True, autoLog=False,
        )
        text_width = self._text.boundingBox[0] / _pixels_per_unit(win)[0]
        width = self.width = max(3.0 * height, text_width + 1.1 * height)
        vertices = rounded_rect_vertices(width, height, height / 2.6)
        self._shadow = visual.ShapeStim(
            win, vertices=vertices, pos=(pos[0] + 0.006, pos[1] - 0.010),
            fillColor=(-1, -1, -1), lineColor=None, opacity=0.35, autoLog=False,
        )
        self._shape = visual.ShapeStim(
            win, vertices=vertices, pos=pos, fillColor=_BEGIN_FILL,
            colorSpace="rgb255", lineColor=None, autoLog=False,
        )
        self._hover = False

    def contains(self, mouse: event.Mouse) -> bool:
        return bool(self._shape.contains(mouse.getPos()))

    def set_hover(self, hover: bool) -> None:
        """Brighten under the cursor (colour re-assigned only when the state changes)."""
        if hover != self._hover:
            self._shape.fillColor = _BEGIN_FILL_HOVER if hover else _BEGIN_FILL
            self._hover = hover

    def draw(self) -> None:
        self._shadow.draw()
        self._shape.draw()
        self._text.draw()


class HomeButton:
    """The ring layout's "next": a round button at the circle's centre.

    Clicking it starts the next clip and leaves the pointer exactly where every
    answer should start from -- which is the point of it where the system won't
    let the program put the pointer there (see TestExperiment._count_mouse_answer).
    It answers to what :class:`BeginButton` answers to (contains / set_hover /
    draw), so the same waiting loop serves both.
    """

    def __init__(self, win: visual.Window, pos: tuple[float, float], radius: float = _HOME_BUTTON_RADIUS) -> None:
        self._pos, self._radius = (float(pos[0]), float(pos[1])), radius
        self._shadow = visual.Circle(
            win, radius=radius, pos=(pos[0] + 0.005, pos[1] - 0.008), edges=64,
            fillColor=(-1, -1, -1), lineColor=None, opacity=0.35, autoLog=False,
        )
        self._disc = visual.Circle(
            win, radius=radius, pos=pos, edges=64, fillColor=_BEGIN_FILL,
            colorSpace="rgb255", lineColor=None, autoLog=False,
        )
        # A "play" arrow, its centre of area on the button's centre.
        a, b = 0.26 * radius, 0.40 * radius
        self._arrow = visual.ShapeStim(
            win, vertices=[(-a, b), (-a, -b), (2 * a, 0.0)], pos=pos, fillColor=_BEGIN_TEXT,
            colorSpace="rgb255", lineColor=None, autoLog=False,
        )
        self._hover = False

    def contains(self, mouse: event.Mouse) -> bool:
        x, y = mouse.getPos()
        return math.hypot(x - self._pos[0], y - self._pos[1]) <= self._radius

    def set_hover(self, hover: bool) -> None:
        """Brighten under the cursor (colour re-assigned only when the state changes)."""
        if hover != self._hover:
            self._disc.fillColor = _BEGIN_FILL_HOVER if hover else _BEGIN_FILL
            self._hover = hover

    def draw(self) -> None:
        self._shadow.draw()
        self._disc.draw()
        self._arrow.draw()


def _trilinear(stim: visual.ImageStim) -> None:
    """Shrink *stim*'s image smoothly, from its mipmaps, when it's drawn small.

    PsychoPy builds mipmaps for every texture but samples them with plain
    bilinear filtering, which makes thin lines shimmer and break up once an
    image is drawn at less than half its size. A face is drawn at 512 px and
    shown at 130-350 px, so switch that texture to trilinear filtering
    (``GL_LINEAR_MIPMAP_LINEAR``), once: it is uploaded when the stim is made,
    and the emoticons never change. ``_texID`` is PsychoPy's own; if it ever
    disappears, bilinear filtering still looks fine.
    """
    from pyglet import gl

    try:
        gl.glBindTexture(gl.GL_TEXTURE_2D, stim._texID)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
    except Exception:  # noqa: BLE001 -- cosmetic only
        pass


def _panel(win: visual.Window, left: float, right: float, bottom: float, top: float) -> visual.ShapeStim:
    """A translucent dark rounded panel spanning the given box (window units)."""
    return visual.ShapeStim(
        win,
        vertices=rounded_rect_vertices(right - left, top - bottom, _PANEL_RADIUS),
        pos=((left + right) / 2.0, (bottom + top) / 2.0),
        fillColor=(-1, -1, -1), lineColor=None, opacity=_PANEL_OPACITY, autoLog=False,
    )


def _pixels_per_unit(win: visual.Window) -> tuple[float, float]:
    """Pixels per window unit along x and y (the app uses 'height' units)."""
    width, height = (float(v) for v in win.size)
    units = getattr(win, "units", "height")
    if units == "norm":
        return width / 2.0, height / 2.0
    if units == "pix":
        return 1.0, 1.0
    return height, height


class TestExperiment:
    """Runs a session: present each clip, collect a response, return the trials.

    Construct it with an open :class:`~psychopy.visual.Window`, then call
    :meth:`prepare`, :meth:`wait_for_begin` and :meth:`run` with the ordered
    stimuli (``run`` prepares on its own if needed). It does not create or close
    the window (the caller owns that), which keeps this class focused and
    reusable; call :meth:`close` when done to stop its helper thread.
    """

    def __init__(
        self,
        win: visual.Window,
        *,
        caption: Caption = Caption.NONE,
        emotions: list[Emotion] | None = None,
        button_size: float = 0.16,
        allow_replays: bool = False,
        max_replays: int = 0,
        amp_visualizer: bool = False,
        volume: float = 0.8,
        mode: SessionMode = SessionMode.TEST,
        feedback_duration: float = 1.5,
        background: BackgroundPlan | None = None,
        first_trial: int = 1,
        retry_until_correct: bool = False,
        next_button: bool = False,
        stars_every: int = 0,
        break_every: int = 0,
        modality: Modality | str = Modality.AUDIO,
        av_offset: float = 0.0,
        layout: AnswerLayout | str = AnswerLayout.RING,
        key_numbers: bool = True,
        keys: SessionKeys | None = None,
    ) -> None:
        self.win = win
        self.mouse = event.Mouse(win=win, visible=True)
        # Where the faces go (core/layout.py). The original's column stands at
        # the right; the ring's circle stands there too, wider, so the stage --
        # the prompt, a trial's video -- moves a little to the left of it.
        self.layout = AnswerLayout(layout)
        ring = self._ring = self.layout is AnswerLayout.RING
        half_width = float(win.size[0]) / max(1.0, float(win.size[1])) / 2.0
        if ring:
            self._video_centre, self._video_box = ring_stage(half_width)
            self._prompt_pos = (self._video_centre[0], _PROMPT_POS[1])
            self._prompt_wrap = min(_PROMPT_WRAP, self._video_box[0] - 0.06)
        else:
            self._video_centre, self._video_box = VIDEO_BOX_CENTRE, VIDEO_BOX_SIZE
            self._prompt_pos, self._prompt_wrap = _PROMPT_POS, _PROMPT_WRAP
        # How far the stage has moved: the replay button and the LED move with it.
        shift = self._prompt_pos[0] - _PROMPT_POS[0]
        # Ring: the pointer's home is the circle's centre. Each time an answer
        # opens the pointer is sent there; its first movement tells whether it
        # really started there (see _await_response).
        self._home = ring_centre(half_width)
        self._mouse_answers = 0         # answers given by clicking a face
        self._from_centre = 0           # ...that started with the pointer at the centre
        self._off_centre_run = 0        # ...in a row that didn't
        self._home_by_click = False     # the system won't move the pointer: a centre button before each clip
        self.allow_replays = allow_replays
        self.max_replays = max(0, int(max_replays))   # per trial; 0 = no limit
        self.amp_visualizer = amp_visualizer
        self.volume = max(0.0, min(1.0, volume))
        self.mode = mode
        self.feedback_duration = max(0.3, feedback_duration)
        self.retry_until_correct = retry_until_correct and mode == SessionMode.ACTIVE_TRAINING
        # Between-trial pacing (core/pacing.py); 0 / False = off.
        self.next_button = bool(next_button)
        self.stars_every = max(0, int(stars_every))
        self.break_every = max(0, int(break_every))
        # The star row: ONE pre-rendered strip (imaging/stars.py), re-rendered only
        # when a star is earned -- per-star shapes cost ~0.14 ms each, every frame.
        self._star_strip: visual.ImageStim | None = None
        self._star_slots = 0
        self._star_px = 0
        self._stars_earned = 0
        # > 1 when resuming an interrupted session: trial numbers (progress bar,
        # slideshow, monitor) continue from here instead of restarting at 1.
        self.first_trial = max(1, int(first_trial))
        # One clock, reset at each clip's audio onset; every RT is measured
        # against it (keyboard via psychopy.event, mouse via this clock).
        self.clock = core.Clock()
        self._envelope: np.ndarray = np.zeros(0)   # current clip's 0..1 RMS envelope
        self._envelopes: dict[str, np.ndarray] = {}  # per clip, computed in prepare()
        self._sound: sound.Sound | None = None     # one reusable audio stream
        # Audiovisual stimuli: what each trial plays (None = sound only, as always),
        # the decoded clip on screen, where it is drawn, and the clip being prepared.
        self.modality = Modality(modality)
        self.av_offset = float(av_offset)          # the sound's start after the first frame, s
        self._playbacks: list[Playback] | None = None
        self._playback: Playback | None = None
        self._run_index = 0                        # the current trial, counted within run()
        self._clip = None                          # its DecodedClip, if it has a picture
        self._surface: "VideoSurface | None" = None
        self._loader = None                        # a video.ClipLoader, when there are videos
        self._video_summaries: list[dict] = []     # one per video playback (timing QA)
        self._prepared = False
        self._progress_frac = 0.0
        self._progress_width: float | None = None   # last width assigned to the fill
        self._led_level: int | None = None          # last quantised LED level
        self._close_requested = False              # set when the window's X is clicked
        # Frame timing is recorded only while the screen animates continuously
        # (playback, waiting for the answer, feedback) -- the deliberate pauses
        # (the 200 ms onset spin, loading between trials) are not dropped frames.
        self.record_timing = True

        # Background: None keeps the plain window colour (what scripts expect).
        self.background = BackgroundLayer(win, background or BackgroundPlan(sources=()))

        # Mode-specific "listen" prompt (shown during playback, before response);
        # with a picture, a "watch" prompt -- seen just before the clip appears.
        self._listen_prompt = (_LISTEN_PROMPTS[mode] if self.modality is Modality.AUDIO
                               else _WATCH_PROMPTS[self.modality][mode])
        self._response_prompt = _RESPONSE_PROMPTS[self.modality]

        # Show only the emotions being tested (default: the original five), in
        # canonical order and renumbered 1..N; the number keys map to THESE.
        # Column: vertically centred on the right, as the original (Happy-vs-Sad
        # -> two centred buttons keyed 1 and 2). Ring: on a circle, 1 at 12
        # o'clock, then clockwise -- every face as far from the centre as any other.
        chosen = set(ORIGINAL_EMOTIONS if emotions is None else emotions)
        active = [e for e in EMOTIONS_IN_ORDER if e in chosen]
        n = len(active)
        if ring:
            size, ys = RING_FACE, []
            places = ring_positions(n, self._home)
        else:
            size, spacing = column_layout(n, button_size)
            ys = [((n - 1) / 2 - i) * spacing for i in range(n)]
            places = [(0.45, y) for y in ys]
        # The keys (core/keys.py): each face's number, R, Space or Enter -- or
        # what the experimenter chose instead. A face shows its number unless
        # the numbers are switched off or its key isn't that number any more
        # (the keys work all the same).
        self.keys = keys if keys is not None else session_keys(active)
        self.buttons = [
            EmotionButton(win, emo, number=i + 1, pos=pos, size=size, caption=caption,
                          shape="round" if ring else "tile",
                          hint=bool(key_numbers) and emo not in self.keys.remapped)
            for i, (emo, pos) in enumerate(zip(active, places))
        ]

        # Every prompt the session can show, built once (changing TextStim.text
        # rebuilds its pyglet Label; switching between pre-built stims is free),
        # each with a backing panel sized to its text for picture backgrounds.
        self._prompts: dict[str, visual.TextStim] = {}
        self._prompt_panels: dict[str, visual.ShapeStim] = {}
        for text in (*_LISTEN_PROMPTS.values(), self._listen_prompt, self._response_prompt,
                     "Correct!", _WRONG_PROMPT, _RETRY_PROMPT,
                     _STAR_MESSAGE, _ALL_DONE_MESSAGE,
                     *(_NEXT_MESSAGES if ring else ()),      # said beside the ring's round "next" button
                     *(f"This was: {e.label}" for e in active),
                     *(f"Correct answer: {e.label}" for e in active)):
            self._prompt_panel(text)

        # Panel behind the number + face column, used only over a picture: as
        # wide as the faces alone when no number is shown. (The ring's numbers
        # are badges with their own ground: no panel.)
        half = size / 2.0 + 0.025
        numbered = any(button.hint for button in self.buttons)
        label_left = 0.45 - size * 0.85 - size * 0.35 if numbered else 0.45 - half
        self._panels = (
            [_panel(win, label_left, 0.45 + half, ys[-1] - half, ys[0] + half)] if ys else []
        )

        # Progress BAR (no text): a grey track with a green fill proportional to
        # how far through the block we are.
        self._progress_track = visual.Rect(
            win, width=_PROGRESS_WIDTH, height=0.022, pos=(0.0, _PROGRESS_Y),
            fillColor=(-0.4, -0.4, -0.4), lineColor=None, autoLog=False,
        )
        self._progress_fill = visual.Rect(
            win, width=0.0, height=0.022, pos=(-_PROGRESS_WIDTH / 2, _PROGRESS_Y),
            fillColor=(-0.2, 0.5, -0.2), lineColor=None, anchor="left", autoLog=False,
        )

        # Amplitude "LED": top-left, brightens with the audio level; shown only
        # DURING playback when amp_visualizer is on (revives volumeLED.m).
        self.led = visual.Circle(
            win, radius=0.03, pos=(-0.45 + shift, 0.4), edges=32,
            fillColor=(-1, -1, -1), lineColor=(-0.4, -0.4, -0.4), autoLog=False,
        )
        # Replay button: bottom-left, shown only after offset when replays are
        # allowed ('r' also replays). Re-zeros the RT clock to the new onset.
        # (Round, like the faces, in the ring layout.)
        self.replay_button = visual.ImageStim(
            win, image=replay_button_path("round" if ring else "tile"), pos=(-0.42 + shift, -0.38),
            size=(0.12, 0.12), interpolate=True, autoLog=False,
        )
        _trilinear(self.replay_button)            # 512 px, shown at ~100-260 px
        self._begin_button = BeginButton(win)
        # Between trials: the original's "Ready for the next one?" buttons, where
        # the prompt stands. In the ring layout the button is a round one at the
        # circle's centre instead (the words are shown as the prompt): clicking
        # it leaves the pointer where every answer should start from.
        self._next_buttons = (
            [BeginButton(win, text, pos=_PROMPT_POS, height=_NEXT_BUTTON_HEIGHT) for text in _NEXT_MESSAGES]
            if self.next_button and not ring else []
        )
        self._home_button = HomeButton(win, self._home) if ring else None
        # Title screens (a title on a panel, readable over any picture, and a button).
        self._title_screens = {
            "break": self._build_title_screen(_BREAK_TITLE, _BREAK_LABEL),
        }

        # Pause / quit overlays, built once: the screen dimmed, a panel, two lines.
        self._overlay_dim = visual.Rect(
            win, width=4.0, height=4.0, fillColor=(-1, -1, -1), lineColor=None,
            opacity=0.55, autoLog=False,
        )
        self._overlays = {kind: self._build_overlay(*lines) for kind, lines in _OVERLAYS.items()}
        # Called with {"status": "paused" | "resumed", ...} -- the session runner
        # forwards these to the experimenter's monitor.
        self.on_status: "Callable[[dict], None] | None" = None

        # Make the window's X (close) button quit the session, like Escape. In
        # fullscreen there is no titlebar/X, so this only matters when windowed.
        try:
            self.win.winHandle.on_close = self._request_close
        except Exception:
            pass

    def _request_close(self) -> None:
        """Window X clicked: flag for the loops to abort (don't destroy the GL win)."""
        self._close_requested = True

    # -- public API -------------------------------------------------------

    def prepare(self, trials: list[Stimulus], playback: "list[Playback] | None" = None) -> None:
        """Get everything ready before the participant is asked to Begin.

        Opens the single reusable audio stream (a second ``sound.Sound`` would
        open a second exclusive ALSA stream and fail), computes the LED envelopes,
        starts decoding the next background picture, and warms up the GPU. Safe to
        call more than once; :meth:`run` calls it if you didn't.

        *playback*, one per trial, says what each trial plays when the stimuli
        have pictures (see :class:`~emognition.core.playback.Playback`); without
        it every trial plays its stimulus's sound file, as Emognition always did.
        A session with no sound at all (picture only) never opens the audio
        device.
        """
        if self._prepared:
            return
        if not trials:
            raise ValueError("cannot prepare a session with no trials")
        if playback is not None and len(playback) != len(trials):
            raise ValueError("one playback per trial, please")
        self._playbacks = list(playback) if playback is not None else None
        sounds = [t.path for t in trials] if playback is None else [p.sound for p in playback if p.sound]
        if self._sound is None and sounds:
            self._sound = sound.Sound(sounds[0], stereo=True)
        if self.amp_visualizer:
            for path in dict.fromkeys(sounds):
                self._envelopes[path] = self._compute_envelope(path)
        if playback is not None and any(p.video for p in playback):
            self._prepare_video(playback)
        total = self.first_trial - 1 + len(trials)
        self.background.prepare(total, self.first_trial)
        self._stars_earned = stars_earned(self.first_trial - 1, self.stars_every)
        self._build_stars(star_slots(total, self.stars_every))
        self._warm_up()
        self._prepared = True

    def wait_for_begin(self) -> datetime:
        """Show the Begin screen until the participant (or experimenter) starts.

        A click on the button (press and release inside it) or Space/Enter begins;
        Escape asks before quitting, and quitting (or closing the window) raises
        :class:`ExperimentAborted`. Returns the
        moment Begin was pressed -- the session start, as in the original, where
        pb_beginner.m stamped ``S.pb_begin.UserData = clock`` for the report's
        start/finish/duration.
        """
        self._wait_for_button(self._begin_button, self.background.draw)
        begun_at = datetime.now()
        self._settle(_BEGIN_SETTLE_SECONDS)
        return begun_at

    def run(
        self,
        trials: list[Stimulus],
        *,
        on_trial: "callable | None" = None,
        playback: "list[Playback] | None" = None,
    ) -> list[Response]:
        """Present every trial in order; return one Response per responding trial.

        Familiarization returns no responses (the list will be empty). Practice
        and Test return one Response per trial.

        Args:
            on_trial: Optional callback invoked after each trial with
                ``(response_or_none, index, total)``. Used by the experimenter
                monitor window to display live progress without coupling the
                experiment window to Qt.

        Raises:
            ExperimentAborted: if the session is quit (Escape, then Y); the
                responses collected so far are on the exception's ``.partial``.
        """
        self.prepare(trials, playback)
        self.win.frameIntervals = []
        self.win.nDroppedFrames = 0

        responses: list[Response] = []
        total = self.first_trial - 1 + len(trials)
        try:
            for i, stim in enumerate(trials, start=self.first_trial):
                # Trial boundary: the only moment the background may change (one
                # texture upload; the clip isn't scheduled yet, nothing is timed).
                self._run_index = i - self.first_trial
                self.background.select(i)
                result = self._present_trial(stim, i, total)
                if result is not None:       # familiarization produces no response
                    responses.append(result)
                if on_trial is not None:
                    try:
                        on_trial(result, i, total)
                    except Exception as exc:  # noqa: BLE001
                        # Monitor (or autosave) errors must never crash the experiment,
                        # but they shouldn't vanish either: stderr reaches the session log.
                        print(f"Trial callback failed: {exc!r}", file=sys.stderr)
                self._between_trials(i, total)   # optional star / break / Next (untimed)
        except ExperimentAborted as abort:
            abort.partial = responses  # type: ignore[attr-defined]
            raise
        finally:
            self._record_frames(False)
        return responses

    def timing_summary(self) -> dict:
        """Display/audio timing QA for the reports (refresh rate, dropped frames, latency).

        Reaction times are sampled once per frame, so the refresh rate and the
        share of dropped frames say how precise this session's RTs really were.
        """
        intervals = np.asarray(self.win.frameIntervals, dtype=float)
        measured = getattr(self.win, "_monitorFrameRate", None)
        period = float(getattr(self.win, "monitorFramePeriod", 0.0) or 0.0)
        summary = {
            "refresh_hz": round(float(measured), 2) if measured else (round(1.0 / period, 2) if period else None),
            "refresh_measured": bool(measured),
            "frames_recorded": int(intervals.size),
            "frames_dropped": int(getattr(self.win, "nDroppedFrames", 0)),
            "frame_interval_ms_mean": round(float(intervals.mean()) * 1000, 3) if intervals.size else None,
            "frame_interval_ms_sd": round(float(intervals.std(ddof=1)) * 1000, 3) if intervals.size > 1 else None,
            "frame_interval_ms_max": round(float(intervals.max()) * 1000, 3) if intervals.size else None,
            "audio_predicted_latency_ms": None,
        }
        try:   # PsychPortAudio's own estimate of output latency
            latency = self._sound.stream.status.get("PredictedLatency") if self._sound else None
            if latency is not None:
                summary["audio_predicted_latency_ms"] = round(float(latency) * 1000, 2)
        except Exception:  # noqa: BLE001 -- QA info only, never fatal
            pass
        if self._video_summaries:
            from ..video.timing import session_summary

            summary["video"] = session_summary(self._video_summaries, self.av_offset)
        if self._ring:
            # Of the answers given with the mouse, how many started with the
            # pointer at the circle's centre (the equal-distance claim rests on
            # it), and whether that took the centre button because the system
            # wouldn't move the pointer.
            summary["pointer"] = {"mouse_answers": self._mouse_answers,
                                  "from_centre": self._from_centre,
                                  "by_click": self._home_by_click}
        return summary

    def close(self) -> None:
        """Release helper resources (the background prefetch thread, a decoding video)."""
        self.background.close()
        if self._loader is not None:
            self._loader.close()

    # -- internals --------------------------------------------------------

    def _prompt_stim(self, text: str) -> visual.TextStim:
        """The pre-built TextStim showing *text* (built on first use otherwise)."""
        stim = self._prompts.get(text)
        if stim is None:
            stim = visual.TextStim(
                self.win, text=text, pos=self._prompt_pos, height=_PROMPT_HEIGHT,
                color="white", wrapWidth=self._prompt_wrap, autoLog=False,
            )
            self._prompts[text] = stim
        return stim

    def _prompt_panel(self, text: str) -> visual.ShapeStim:
        """The backing panel for *text*, fitted to its rendered size (built once)."""
        panel = self._prompt_panels.get(text)
        if panel is None:
            w_px, h_px = self._prompt_stim(text).boundingBox     # pixels, per PsychoPy
            px_x, px_y = _pixels_per_unit(self.win)
            half_w = w_px / px_x / 2.0 + _PANEL_PAD[0]
            half_h = h_px / px_y / 2.0 + _PANEL_PAD[1]
            x, y = self._prompt_pos
            panel = _panel(self.win, x - half_w, x + half_w, y - half_h, y + half_h)
            self._prompt_panels[text] = panel
        return panel

    def _build_overlay(self, title: str, hint: str):
        """(panel, title, hint) for one overlay, the panel fitted to the longer line."""
        title_stim = visual.TextStim(self.win, text=title, pos=(0.0, 0.04), height=0.07,
                                     color="white", wrapWidth=1.4, autoLog=False)
        hint_stim = visual.TextStim(self.win, text=hint, pos=(0.0, -0.06), height=0.04,
                                    color="white", wrapWidth=1.4, autoLog=False)
        px_x, _px_y = _pixels_per_unit(self.win)
        half_w = max(title_stim.boundingBox[0], hint_stim.boundingBox[0]) / px_x / 2.0 + 0.06
        panel = _panel(self.win, -half_w, half_w, -0.13, 0.14)
        panel.opacity = _OVERLAY_PANEL_OPACITY
        return panel, title_stim, hint_stim

    def _key_presses(self, chords: "Iterable[Chord]", clock: "core.Clock | None" = None,
                     ) -> "list[tuple[Chord, float]]":
        """The presses, since last asked, of the keys of *chords* and of P and Escape: (chord, when).

        A chord is the key and which of Ctrl, Alt and Shift were down, so the
        caller can tell ``5`` from ``ctrl+5``. P and Escape are the
        experimenter's whatever is held with them: look at ``chord.key``.
        """
        names = sorted({chord.key for chord in chords} | {_QUIT_KEY, _PAUSE_KEY})
        return [(Chord(name, held(modifiers)), when) for name, modifiers, when
                in event.getKeys(keyList=names, modifiers=True, timeStamped=clock or self.clock)]

    def _wait_for_button(self, button: BeginButton, backdrop: "Callable[[], None]") -> None:
        """Show *button* over *backdrop* until it's clicked or the Begin / Next key is pressed
        (Space or Enter, unless the experimenter chose another).

        A click counts only if it's pressed *and* released on the button. Escape
        asks before quitting and P pauses (see :meth:`_interrupt`); closing the
        window aborts. The press is cleared, so it can't count as an answer.
        """
        try:
            self.win.winHandle.activate()   # keyboard focus, so Space works straight away
        except Exception:
            pass
        self._show_pointer(True)            # (the ring hides it while a clip plays)

        def scene() -> None:
            backdrop()
            button.draw()

        event.clearEvents()
        self.mouse.clickReset()
        mouse_was_down = self.mouse.getPressed()[0] == 1
        pressed_inside = False
        while True:
            if self._close_requested:
                raise ExperimentAborted()
            pressed = [chord for chord, _when in self._key_presses(self.keys.next)]
            names = [chord.key for chord in pressed]
            if _QUIT_KEY in names or _PAUSE_KEY in names:
                self._interrupt("quit" if _QUIT_KEY in names else "pause", backdrop=scene)
                mouse_was_down, pressed_inside = self.mouse.getPressed()[0] == 1, False
                continue
            if any(chord in self.keys.next for chord in pressed):
                break
            inside = button.contains(self.mouse)
            button.set_hover(inside)
            mouse_down = self.mouse.getPressed()[0] == 1
            if mouse_down and not mouse_was_down:
                pressed_inside = inside
            elif mouse_was_down and not mouse_down:
                if pressed_inside and inside:
                    break                       # a complete click on the button
                pressed_inside = False
            mouse_was_down = mouse_down
            scene()
            self.win.flip()
        button.set_hover(False)
        event.clearEvents()
        self.mouse.clickReset()

    def _between_trials(self, done: int, total: int) -> None:
        """The optional pacing after trial *done*: a star, a break, the Next button."""
        steps = between_trials(done, total, stars_every=self.stars_every,
                               break_every=self.break_every,
                               next_button=self.next_button or self._home_by_click)
        if STAR in steps and self._star_strip is not None:
            self._set_stars(stars_earned(done, self.stars_every))
            message = _ALL_DONE_MESSAGE if done >= total else _STAR_MESSAGE
            self._hold(_STAR_SECONDS, lambda: self._draw_scene(enabled=False, prompt_override=message),
                       record=False)
        if BREAK in steps:
            self._notify({"status": "paused", "reason": "break"})
            self._show_title_screen("break")
            self._notify({"status": "resumed"})
        elif NEXT in steps and self._home_button is not None:
            # Ring: the words as the prompt, the round button at the circle's centre.
            message = _NEXT_MESSAGES[(done - 1) % len(_NEXT_MESSAGES)]
            self._wait_for_button(self._home_button,
                                  lambda: self._draw_scene(enabled=False, prompt_override=message))
        elif NEXT in steps:
            button = self._next_buttons[(done - 1) % len(self._next_buttons)]
            self._wait_for_button(button, lambda: self._draw_scene(enabled=False, show_prompt=False))

    def _build_title_screen(self, title: str, label: str):
        """(panel, title, button) for a screen that waits for one click."""
        stim = visual.TextStim(self.win, text=title, pos=(0.0, 0.13), height=0.065,
                               color="white", wrapWidth=1.4, autoLog=False)
        w_px, h_px = stim.boundingBox
        px_x, px_y = _pixels_per_unit(self.win)
        half_w, half_h = w_px / px_x / 2.0 + _PANEL_PAD[0], h_px / px_y / 2.0 + _PANEL_PAD[1]
        panel = _panel(self.win, -half_w, half_w, 0.13 - half_h, 0.13 + half_h)
        return panel, stim, BeginButton(self.win, label, pos=(0.0, -0.06))

    def _show_title_screen(self, kind: str) -> None:
        """The background, a title and a button; returns once the button is used."""
        panel, title, button = self._title_screens[kind]

        def backdrop() -> None:
            self.background.draw()
            panel.draw()
            title.draw()

        self._wait_for_button(button, backdrop)

    def _build_stars(self, slots: int) -> None:
        """The star strip under the progress bar, left-aligned with it (none if *slots* is 0)."""
        self._star_strip, self._star_slots = None, slots
        if slots <= 0:
            return
        slot = min(_STAR_MAX_SLOT, _PROGRESS_WIDTH / slots)       # window units
        self._star_px = max(8, round(slot * _pixels_per_unit(self.win)[1]))
        width = slots * slot
        self._star_strip = visual.ImageStim(
            self.win, image=star_row(slots, self._stars_earned, self._star_px),
            pos=(-_PROGRESS_WIDTH / 2.0 + width / 2.0, _STAR_Y), size=(width, slot),
            interpolate=True, autoLog=False,
        )

    def _set_stars(self, earned: int) -> None:
        """Show *earned* gold stars (one texture upload; call between trials only)."""
        if self._star_strip is not None and earned != self._stars_earned:
            self._stars_earned = earned
            self._star_strip.image = star_row(self._star_slots, earned, self._star_px)

    def _notify(self, evt: dict) -> None:
        """Pass a status event to :attr:`on_status` (the monitor); never fatal."""
        if self.on_status is not None:
            try:
                self.on_status(evt)
            except Exception as exc:  # noqa: BLE001
                print(f"Status callback failed: {exc!r}", file=sys.stderr)

    def _interrupt(self, kind: str, backdrop: "Callable[[], None] | None" = None) -> None:
        """Hold the session on an overlay until the experimenter decides.

        ``"pause"`` waits for P again. ``"quit"`` asks: Y quits (raises
        :class:`ExperimentAborted`, as closing the window does), N or Escape
        carries on. Returning means "carry on"; a caller that was playing a clip
        or waiting for an answer then replays the trial. The clip is silenced at
        once, and the overlay is taken down before anything is timed again.
        """
        draw_backdrop = backdrop or (lambda: self._draw_scene(enabled=False))
        if self._sound is not None:
            self._sound.stop()                 # back to the clip's start, too
        self._record_frames(False)             # a pause is not a run of dropped frames
        self._notify({"status": "paused", "reason": kind})
        keys = [_PAUSE_KEY] if kind == "pause" else [*_CONFIRM_QUIT_KEYS, *_KEEP_GOING_KEYS]
        panel, title, hint = self._overlays[kind]
        event.clearEvents()
        while True:
            if self._close_requested:
                raise ExperimentAborted()
            pressed = event.getKeys(keyList=keys)
            if kind == "quit" and any(k in _CONFIRM_QUIT_KEYS for k in pressed):
                raise ExperimentAborted()
            if pressed:
                break
            draw_backdrop()
            self._overlay_dim.draw()
            panel.draw()
            title.draw()
            hint.draw()
            self.win.flip()
        draw_backdrop()
        self.win.flip()
        event.clearEvents()
        self.mouse.clickReset()
        self._notify({"status": "resumed"})

    def _warm_up(self) -> None:
        """Draw every stimulus variant once, without showing anything.

        A stim's first draw uploads its texture and compiles its display list;
        doing it here -- then waiting for the GPU and clearing the back buffer
        instead of flipping -- keeps those one-off costs out of trial 1.
        """
        from pyglet import gl

        self.background.draw()
        for panel in (*self._panels, *self._prompt_panels.values()):
            panel.draw()
        self._progress_track.draw()
        self._progress_fill.draw()
        for prompt in self._prompts.values():
            prompt.draw()
        for button in self.buttons:
            button.warm_up()
        self.led.draw()
        self.replay_button.draw()
        self._begin_button.draw()
        self._overlay_dim.draw()
        for stims in self._overlays.values():
            for stim in stims:
                stim.draw()
        for button in self._next_buttons:
            button.draw()
        if self._home_button is not None:
            self._home_button.draw()
        for stims in self._title_screens.values():
            for stim in stims:
                stim.draw()
        if self._star_strip is not None:
            self._star_strip.draw()
        if self._surface is not None:
            self._surface.draw()
        gl.glFinish()
        self.win.clearBuffer()

    def _settle(self, seconds: float) -> None:
        """Hold the (greyed) trial screen briefly, before the first clip."""
        self._hold(seconds, lambda: self._draw_scene(enabled=False), record=False)

    def _hold(self, seconds: float, scene: "Callable[[], None]", *, record: bool = True) -> None:
        """Show *scene* for *seconds*. P or Escape interrupts (see :meth:`_interrupt`);
        afterwards the hold restarts, since nothing being shown is timed."""
        countdown = core.CountdownTimer(seconds)
        while countdown.getTime() > 0:
            if self._close_requested:
                raise ExperimentAborted()
            pressed = event.getKeys(keyList=[_QUIT_KEY, _PAUSE_KEY])
            if pressed:
                self._interrupt("quit" if _QUIT_KEY in pressed else "pause", backdrop=scene)
                self._record_frames(record)
                countdown.reset(seconds)
            scene()
            self.win.flip()
        event.clearEvents()

    def _present_trial(
        self, stim: Stimulus, index: int, total: int
    ) -> "Response | None":
        """Dispatch to the mode-appropriate trial implementation."""
        if self.mode == SessionMode.PASSIVE_TRAINING:
            return self._present_passive_trial(stim, index, total)
        return self._present_responding_trial(stim, index, total)

    def _present_passive_trial(
        self, stim: Stimulus, index: int, total: int
    ) -> None:
        """Familiarization (passive): play the clip, reveal the correct label, advance.

        No response is collected. The correct button glows green for
        ``self.feedback_duration`` seconds so the participant learns the mapping.
        Returns ``None`` (caller skips it when building the response list).
        """
        duration = self._load_trial(stim)
        self._progress_frac = index / total

        self._draw_scene(enabled=False)
        self.win.flip()
        while True:
            try:
                self._play(duration)
                break
            except _Interrupted:
                continue                         # paused mid-clip: play it again
        self._show_feedback(stim.emotion, chosen=None)
        if self._sound is not None:
            self._sound.stop()
        self._record_frames(False)               # loading the next trial isn't a dropped frame
        return None

    def _present_responding_trial(
        self, stim: Stimulus, index: int, total: int
    ) -> Response:
        """Test / Practice: play, collect response, optionally show feedback.

        Practice (active) adds a visual feedback phase after the response:
        correct button = green, wrong choice = orange (if the participant erred).
        With ``retry_until_correct``, a wrong answer is followed by more tries
        (see :meth:`_retry_until_correct`) before the green "Correct!".
        """
        duration = self._load_trial(stim)
        self._progress_frac = index / total

        self._draw_scene(enabled=False)
        self.win.flip()

        n_replays = n_pauses = 0
        while True:
            try:
                self._play(duration)                   # (re)zeros the clock at onset
                outcome = self._await_response(can_replay=self._can_replay(n_replays))
            except _Interrupted:
                n_pauses += 1                    # the RT would span the pause: replay
                continue
            if outcome is _REPLAY:
                n_replays += 1
                continue
            press = outcome
            break

        rt: ReactionTime = reaction_time(
            press_time=press.rt_onset,    # measured from the latest playback's onset
            onset_time=0.0,
            clip_duration=duration,
        )

        # Practice: flash feedback before moving on.
        choices: tuple[Emotion, ...] = ()
        if self.mode == SessionMode.ACTIVE_TRAINING:
            if self.retry_until_correct and press.emotion != stim.emotion:
                choices = self._retry_until_correct(stim.emotion, press.emotion, duration, n_replays)
                self._show_feedback(stim.emotion, chosen=stim.emotion)   # "Correct!" at last
            else:
                self._show_feedback(stim.emotion, chosen=press.emotion)

        if self._sound is not None:
            self._sound.stop()
        self._record_frames(False)               # loading the next trial isn't a dropped frame
        return Response(
            stimulus=stim,
            responded=press.emotion,
            rt_onset=rt.from_onset,
            rt_offset=rt.from_offset,
            n_replays=n_replays,
            background=self.background.label,
            n_pauses=n_pauses,
            choices=choices,
            modality=self.modality.value,
            video_late_start_ms=(self._video_summaries[-1]["late_start_ms"]
                                 if self._clip is not None and self._video_summaries else None),
            answered_with=press.modality,
        )

    def _retry_until_correct(
        self, correct: Emotion, first: Emotion, duration: float, replays_used: int = 0,
    ) -> "tuple[Emotion, ...]":
        """Practice the original's way: grey out a wrong face, ask again.

        Mirrors pb_5emotions_call.m, which disabled just the wrong button until
        the right one was clicked -- but, unlike the original, keeps every answer.
        Only the first (already recorded) answer is timed and scored. Replays and
        pauses are allowed (replays within the trial's limit: *replays_used* were
        spent before the first answer); neither undoes an answer. Returns all
        answers in order.
        """
        choices, wrong = [first], {first}
        while True:
            excluded, last = frozenset(wrong), choices[-1]     # built once per round, not per frame
            self._hold(_WRONG_FLASH_SECONDS, lambda: self._draw_scene(
                enabled=False, feedback_chosen=last, excluded=excluded,
                prompt_override=_WRONG_PROMPT))
            while True:
                try:
                    outcome = self._await_response(exclude=excluded, prompt=_RETRY_PROMPT,
                                                   can_replay=self._can_replay(replays_used))
                except _Interrupted:
                    continue                     # the scored answer is in: just ask again
                if outcome is _REPLAY:
                    replays_used += 1
                    try:
                        self._play(duration)
                    except _Interrupted:
                        pass
                    continue
                break
            choices.append(outcome.emotion)
            if outcome.emotion == correct:
                return tuple(choices)
            wrong.add(outcome.emotion)

    def _show_feedback(self, correct: Emotion, chosen: "Emotion | None") -> None:
        """Highlight the correct button (and the wrong choice if any) for a beat.

        Drives the training feedback display:
        * Familiarization -- ``chosen`` is None; only the correct button glows.
        * Practice        -- correct glows green; if ``chosen != correct`` the
          participant's choice also glows orange so they see what they got wrong.
        All other buttons dim to near-invisible so the focus is clear.
        """
        if chosen is None:
            prompt = f"This was: {correct.label}"
        elif chosen == correct:
            prompt = "Correct!"
        else:
            prompt = f"Correct answer: {correct.label}"

        self._hold(self.feedback_duration, lambda: self._draw_scene(
            enabled=False, feedback_correct=correct, feedback_chosen=chosen,
            prompt_override=prompt))

    # -- audiovisual trials ------------------------------------------------------------

    def _prepare_video(self, playback: "list[Playback]") -> None:
        """Before the session: ffmpeg found, the surface proven, the first clip decoding."""
        from ..video import ClipLoader, ffmpeg_exe

        ffmpeg_exe()                                    # no ffmpeg: say so now, not at trial 1
        self._loader = ClipLoader()
        first = next(p for p in playback if p.video)
        request, size = self._clip_request(first)
        self._ensure_surface(request.size, size)
        if not self._surface.self_test():
            raise RuntimeError("This computer's graphics driver doesn't show video frames the way "
                               "Emognition draws them; video stimuli can't be shown here.")
        if playback[0].video:
            self._loader.prefetch(request)

    def _clip_request(self, playback: Playback):
        """What to decode for *playback* (the stretch, at its size on screen) and that size in units."""
        from ..video import ClipRequest, budget_size, probe
        from .geometry import video_place

        info = probe(playback.video)
        source_h = info.width if info.rotation in (90, 270) else info.height
        source = (max(2, round(source_h * info.display_aspect)), source_h)
        # On the stage: the free area left of the faces (the layout says where).
        size, pixels = video_place(info.display_aspect, _pixels_per_unit(self.win)[1], source,
                                   centre=self._video_centre, box=self._video_box)
        n_frames = int(playback.duration_s * max(info.fps, 1.0)) + 2
        pixels = budget_size(pixels, n_frames, _VIDEO_BUDGET_BYTES)
        return ClipRequest(playback.video, playback.video_start_s, playback.duration_s, pixels), size

    def _ensure_surface(self, pixels: tuple[int, int], size: tuple[float, float]) -> None:
        """A surface of exactly *pixels*, *size* units wide and tall (made anew only when it changes)."""
        from .video_player import VideoSurface

        if self._surface is None or self._surface.pixels != pixels:
            self._surface = VideoSurface(self.win, self._video_centre, size, pixels)

    def _load_trial(self, stim: Stimulus) -> float:
        """Get the trial's sound (and picture) ready; return how long the stimulus lasts."""
        if self._playbacks is None:                        # sound only, as always
            self._load_clip(stim.path)
            return self._sound.getDuration()
        playback = self._playback = self._playbacks[self._run_index]
        if playback.sound:
            self._load_clip(playback.sound)
        else:
            self._envelope = np.zeros(0)
        self._clip = None
        if playback.video:
            request, size = self._clip_request(playback)
            self._clip = self._loader.take(request)       # prefetched while the last trial was answered
            self._ensure_surface(request.size, size)
            self._surface.forget()
        return playback.duration_s

    def _show_pointer(self, visible: bool) -> None:
        """Show or hide the mouse pointer over the window (never fatal)."""
        try:
            self.win.mouseVisible = visible
        except Exception:  # noqa: BLE001 -- cosmetic
            pass

    def _send_pointer_home(self) -> "tuple[float, float]":
        """Ring: put the pointer at the circle's centre and show it; return where the window now takes it to be.

        It is moved while still hidden: an X server running under Wayland only
        honours a move of a hidden pointer. PsychoPy notes the new position as
        the pointer's own without asking the system, so the value returned says
        nothing yet about where the pointer really is: its first movement does
        (see :meth:`_await_response`). Once the centre button has taken over
        (the system doesn't move the pointer), nothing is sent: the note would
        only be wrong.
        """
        if not self._home_by_click:
            try:
                self.mouse.setPos(self._home)
            except Exception:  # noqa: BLE001 -- its first movement will tell
                pass
        self._show_pointer(True)
        return self._pointer()

    def _pointer(self) -> "tuple[float, float]":
        x, y = self.mouse.getPos()
        return float(x), float(y)

    def _near_home(self, pos: "tuple[float, float]") -> bool:
        return math.hypot(pos[0] - self._home[0], pos[1] - self._home[1]) <= _HOME_TOLERANCE

    def _count_mouse_answer(self, from_centre: bool) -> None:
        """Ring: one more answer by mouse, and whether the pointer started at the centre.

        A run of answers that didn't (:data:`_OFF_CENTRE_LIMIT`) means the
        system isn't moving the pointer: from the next trial on the participant
        clicks a button at the centre before each clip instead.
        """
        self._mouse_answers += 1
        if from_centre:
            self._from_centre += 1
            self._off_centre_run = 0
            return
        self._off_centre_run += 1
        if self._off_centre_run >= _OFF_CENTRE_LIMIT:
            self._home_by_click = True

    def _play(self, duration: float) -> None:
        """Play the trial's stimulus: sound only as always, or with its picture."""
        if self._ring:
            self._show_pointer(False)     # nothing to click yet; it comes back at the circle's centre
        if self._clip is None:
            self._play_and_wait_offset(duration)
            return
        self._loader.wait()                                # never decode while a clip plays
        self._play_video_and_wait_offset(duration)
        self._prefetch_next()

    def _prefetch_next(self) -> None:
        """Start decoding the next trial's clip, while this one is answered."""
        following = self._run_index + 1
        if self._playbacks is not None and following < len(self._playbacks) and self._playbacks[following].video:
            self._loader.prefetch(self._clip_request(self._playbacks[following])[0])

    def _flip(self) -> float:
        """Flip; return when it happened, on PsychToolbox's clock (the one sound is scheduled on)."""
        return float(self.win.flip()) + psychopy_logging.defaultClock.getLastResetTime()

    def _refresh_period(self) -> float | None:
        """The display's refresh period from its recent flips; PsychoPy's own measure if not steady."""
        from ..video.timing import steady_period

        period = steady_period(list(self.win._frameTimes))
        if period is None and getattr(self.win, "_monitorFrameRate", None):
            period = float(self.win.monitorFramePeriod)    # measured when the window opened
        return period

    def _play_video_and_wait_offset(self, duration: float) -> None:
        """Show the trial's clip in step with its sound; hold (greyed) until the stimulus ends.

        The first frame appears on a screen refresh, and the sound is scheduled
        with PsychToolbox for that same instant (moved by ``av_offset``, for a
        display measured to show pictures late); the reaction-time clock reads 0
        when the sound starts. Each refresh then shows the frame showing at its
        middle. Early key presses are discarded; P or Escape interrupts, as for
        sound only. The video is never decoded here: the whole clip is in memory.
        """
        from ..video.timing import PlaybackLog, frame_for_refresh, next_flip, onset_flip, start_clock_at, summarize

        clip, surface = self._clip, self._surface
        with_sound = self._sound is not None and bool(self._playback.sound)
        if with_sound:
            try:
                self._sound.volume = self.volume     # experimenter-set playback level
            except Exception:
                pass
        event.clearEvents("keyboard")
        self._record_frames(False)                # the run-up below is a deliberate pause
        surface.forget()
        surface.show(clip, 0)                     # frame 0 is on the GPU before anything is timed
        for _ in range(_PREROLL_FLIPS):
            self._draw_scene(enabled=False)
            last = self._flip()
        period = self._refresh_period()
        onset = onset_flip(last, period, ptb.GetSecs() + _ONSET_LEAD_SECONDS + max(0.0, -self.av_offset))
        zero = onset + self.av_offset             # the sound's first sample: t = 0 for every RT
        if with_sound:
            self._sound.play(when=zero)           # sample-accurate scheduled start
        start_clock_at(self.clock, zero)
        self.mouse.clickReset()
        self._record_frames(True)

        log = PlaybackLog(onset=onset, period=period)
        half = period / 2 if period else 0.0
        while self.clock.getTime() < duration:
            if self._close_requested:
                raise ExperimentAborted()
            pressed = event.getKeys()             # drains presses: early answers don't count
            if _QUIT_KEY in pressed or _PAUSE_KEY in pressed:
                self._interrupt("quit" if _QUIT_KEY in pressed else "pause")
                raise _Interrupted()
            due = next_flip(last, period, ptb.GetSecs())
            t = due - onset
            if t + half < 0:                      # before the first frame: the waiting screen
                self._draw_scene(enabled=False)
                frame = -1
            else:
                frame = frame_for_refresh(clip.times, t, period)
                self._draw_scene(enabled=False, show_prompt=False,
                                 amplitude=self._amplitude_at(t - self.av_offset))
                surface.show(clip, frame)
                surface.draw()
            last = self._flip()
            if frame >= 0:
                log.note(due, last, frame)
        event.clearEvents()
        summary = summarize(log, clip.times, duration)
        summary["free_running"] = period is None
        self._video_summaries.append(summary)

    def _load_clip(self, path: str) -> None:
        """Point the reusable stream at *path* and pick up its LED envelope."""
        assert self._sound is not None
        self._sound.setSound(path)
        if self.amp_visualizer:
            envelope = self._envelopes.get(path)
            if envelope is None:                       # not seen in prepare()
                envelope = self._envelopes[path] = self._compute_envelope(path)
            self._envelope = envelope
        else:
            self._envelope = np.zeros(0)

    @staticmethod
    def _compute_envelope(path: str, fps: int = _ENVELOPE_FPS) -> np.ndarray:
        """Return a normalised (0..1) short-time RMS envelope at *fps* samples/sec."""
        data, rate = read_audio(path, dtype="float32", always_2d=True)
        mono = data.mean(axis=1)
        hop = max(1, rate // fps)
        n_full = len(mono) // hop
        frames = mono[: n_full * hop].reshape(n_full, hop)
        env = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
        tail = mono[n_full * hop:]                     # the last, partial frame
        if tail.size:
            env = np.append(env, np.sqrt(np.mean(tail.astype(np.float64) ** 2)))
        peak = env.max() if env.size else 0.0
        return env / peak if peak > 0 else env

    def _amplitude_at(self, t: float) -> float:
        """LED level for playback time *t* (0 if past the envelope / no envelope)."""
        if self._envelope.size == 0:
            return 0.0
        idx = int(t * _ENVELOPE_FPS)
        return float(self._envelope[idx]) if 0 <= idx < self._envelope.size else 0.0

    def _play_and_wait_offset(self, duration: float) -> None:
        """Schedule the clip, zero the clock at onset, and hold (greyed, LED live)
        until the clip finishes. Early key presses are discarded; P or Escape
        interrupts (see :meth:`_interrupt`) and raises :class:`_Interrupted`."""
        assert self._sound is not None
        try:
            self._sound.volume = self.volume     # experimenter-set playback level
        except Exception:
            pass
        event.clearEvents("keyboard")
        self._record_frames(False)                # the spin below is a deliberate pause
        now = ptb.GetSecs()
        onset = now + _ONSET_LEAD_SECONDS
        self._sound.play(when=onset)             # sample-accurate scheduled start
        while ptb.GetSecs() < onset:             # brief spin to the exact instant
            pass
        self.clock.reset()                        # t = 0 is the audio onset
        self.mouse.clickReset()
        self._record_frames(True)                 # continuous flips from here to the answer

        while self.clock.getTime() < duration:
            if self._close_requested:
                raise ExperimentAborted()
            pressed = event.getKeys()             # drains presses: early answers don't count
            if _QUIT_KEY in pressed or _PAUSE_KEY in pressed:
                self._interrupt("quit" if _QUIT_KEY in pressed else "pause")
                raise _Interrupted()
            self._draw_scene(enabled=False, amplitude=self._amplitude_at(self.clock.getTime()))
            self.win.flip()
        event.clearEvents()

    def _can_replay(self, used: int) -> bool:
        """May the participant replay the clip again, *used* replays into the trial?"""
        return self.allow_replays and (self.max_replays == 0 or used < self.max_replays)

    def _await_response(
        self, exclude: "frozenset[Emotion]" = frozenset(), prompt: str | None = None,
        can_replay: bool | None = None,
    ) -> "_Press | str":
        """Poll input until a response (or a replay request) arrives.

        Faces in *exclude* (wrong picks while retrying) are greyed out and can't
        be chosen, by click or key. *can_replay* (default: replays allowed at
        all) shows the replay button and accepts its key (R, unless the
        experimenter chose another); once a trial's replays are used up, both
        are gone. P or Escape interrupts (see :meth:`_interrupt`) and raises
        :class:`_Interrupted`.
        """
        if can_replay is None:
            can_replay = self.allow_replays
        answers = {chord: emotion for emotion, chord in self.keys.answers.items() if emotion not in exclude}
        replay = self.keys.replay if can_replay else ()
        # Ring: the answer opens with the pointer at the centre, every face the
        # same distance away. Whether it really started there shows at its first
        # movement: near the centre, or -- a pointer the system didn't move --
        # wherever it had been left.
        noted = self._send_pointer_home() if self._ring else None
        from_centre: bool | None = None
        if noted is not None and self._home_by_click:
            # Nothing was sent (the centre button is in charge), so the note is
            # simply where the pointer is: at the centre, if the button was clicked.
            from_centre, noted = self._near_home(noted), None
        mouse_was_down = self.mouse.getPressed()[0] == 1  # ignore a held-over click
        while True:
            if self._close_requested:
                raise ExperimentAborted()
            for chord, t in self._key_presses([*answers, *replay]):
                if chord.key in (_QUIT_KEY, _PAUSE_KEY):
                    self._interrupt("quit" if chord.key == _QUIT_KEY else "pause")
                    raise _Interrupted()
                if chord in replay:
                    return _REPLAY
                if chord in answers:          # (the right key with other modifiers held is no answer)
                    return _Press(answers[chord], t, "key")
            if noted is not None:                 # (the key poll above read the pointer's events)
                here = self._pointer()
                if math.hypot(here[0] - noted[0], here[1] - noted[1]) > _POINTER_MOVED:
                    from_centre, noted = self._near_home(here), None     # its first movement: where from?

            mouse_down = self.mouse.getPressed()[0] == 1
            if mouse_down and not mouse_was_down:
                if can_replay and self.replay_button.contains(self.mouse.getPos()):
                    return _REPLAY
                for button in self.buttons:
                    if button.emotion not in exclude and button.clicked_by(self.mouse):
                        if self._ring:
                            # (No movement seen at all: it was sitting on this face.)
                            self._count_mouse_answer(bool(from_centre))
                        return _Press(button.emotion, self.clock.getTime(), "mouse")
            mouse_was_down = mouse_down

            self._draw_scene(enabled=True, excluded=exclude, prompt_override=prompt,
                             show_replay=can_replay)
            self.win.flip()

    def _record_frames(self, on: bool) -> None:
        """Start/stop PsychoPy's frame-interval recording (restarting resets the clock)."""
        self.win.recordFrameIntervals = bool(on and self.record_timing)

    def _set_progress(self, fraction: float) -> None:
        """Size the progress fill (assigned only when it changes: Rect.width allocates)."""
        width = max(0.0, min(1.0, fraction)) * _PROGRESS_WIDTH
        if width != self._progress_width:
            self._progress_fill.width = width
            self._progress_width = width

    def _set_led(self, amplitude: float) -> None:
        """Set the LED brightness, quantised so the colour changes only on a step."""
        level = round(max(0.0, min(1.0, amplitude)) * _LED_LEVELS)
        if level != self._led_level:
            green = -1.0 + 2.0 * level / _LED_LEVELS   # -1 (off) .. +1 (full)
            self.led.fillColor = (-1.0, green, -1.0)
            self._led_level = level

    def _draw_scene(
        self,
        *,
        enabled: bool = True,
        amplitude: float = 0.0,
        feedback_correct: "Emotion | None" = None,
        feedback_chosen: "Emotion | None" = None,
        prompt_override: str | None = None,
        excluded: "frozenset[Emotion]" = frozenset(),
        show_prompt: bool = True,
        show_replay: bool | None = None,
    ) -> None:
        """Draw one frame: background, prompt, buttons, progress, LED, replay button.

        Args:
            enabled:          Dim buttons (False) while a clip plays; full (True)
                              when awaiting response.
            amplitude:        0..1 LED level, driven by the RMS envelope.
            feedback_correct: When set (training modes), the button for this
                              emotion gets a green glow.
            feedback_chosen:  When set and different from *feedback_correct*, this
                              button gets an orange glow (wrong choice). Set
                              without *feedback_correct* (a retry), only the
                              wrong pick glows: the answer isn't given away.
            prompt_override:  Replace the default prompt text for this frame
                              (used during the feedback phase).
            excluded:         Faces drawn greyed out even when *enabled* (wrong
                              picks while retrying).
            show_replay:      Draw the replay button (default: when replays are
                              allowed); False once a trial's replays are used up.
            show_prompt:      False leaves the prompt's place empty (the Next
                              button sits there).
        """
        # Prompt: pick the pre-built stim for this frame's text.
        if prompt_override is not None:
            text = prompt_override
        elif enabled:
            text = self._response_prompt
        else:
            text = self._listen_prompt

        self.background.draw()
        if self.background.shows_picture:
            for panel in self._panels:
                panel.draw()
            if show_prompt:
                self._prompt_panel(text).draw()
        if show_prompt:
            self._prompt_stim(text).draw()

        # Buttons: apply feedback highlights when in a training feedback phase.
        for button in self.buttons:
            if feedback_correct is not None:
                if button.emotion == feedback_correct:
                    hl: "str | None" = "correct"
                elif feedback_chosen is not None and button.emotion == feedback_chosen:
                    hl = "wrong"
                else:
                    hl = "dim"
            elif button.emotion == feedback_chosen:
                hl = "wrong"
            else:
                hl = None
            button.draw(enabled and button.emotion not in excluded, highlight=hl)

        # Progress bar (no text): green fill = fraction of the block completed.
        self._progress_track.draw()
        self._set_progress(self._progress_frac)
        self._progress_fill.draw()
        if self._star_strip is not None:                  # optional: a star every N trials
            self._star_strip.draw()

        # Amplitude LED: only while a clip is playing (responses disabled).
        if self.amp_visualizer and not enabled:
            self._set_led(amplitude)
            self.led.draw()
        # Replay button: only after the clip has finished (response phase), and
        # only while the trial has replays left.
        if (self.allow_replays if show_replay is None else show_replay) and enabled:
            self.replay_button.draw()
