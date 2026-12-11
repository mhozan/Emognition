# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Decoding the next clip in the background, while the participant answers.

One clip at a time, on one daemon thread: the thread spends its time blocked
on ffmpeg's pipe (which releases Python's lock), and a daemon thread can never
hold up quitting. The session asks for the next trial's clip as soon as a clip
has finished playing (:meth:`ClipLoader.prefetch`), and takes it before the
next trial starts (:meth:`ClipLoader.take`) -- waiting only if it isn't ready.
A clip that wasn't asked for is decoded on the spot.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from .decode import DecodedClip, decode_stretch


@dataclass(frozen=True, slots=True)
class ClipRequest:
    """Which stretch of which video, at what size."""

    path: str
    start_s: float
    duration_s: float
    size: tuple[int, int]


class ClipLoader:
    """Decodes clips one at a time, ahead of when they are needed."""

    def __init__(self) -> None:
        self._request: ClipRequest | None = None
        self._result: DecodedClip | None = None
        self._error: BaseException | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    @property
    def busy(self) -> bool:
        """True while a clip is being decoded."""
        return self._thread is not None and self._thread.is_alive()

    def prefetch(self, request: ClipRequest) -> None:
        """Start decoding *request* in the background (no-op if it is already the one)."""
        if request == self._request:
            return
        self.cancel()
        self._request, self._result, self._error = request, None, None
        self._stop.clear()
        self._thread = threading.Thread(target=self._work, args=(request,), name="emognition-video",
                                        daemon=True)
        self._thread.start()

    def _work(self, request: ClipRequest) -> None:
        try:
            self._result = decode_stretch(request.path, request.start_s, request.duration_s, request.size,
                                          should_stop=self._stop.is_set)
        except BaseException as exc:  # noqa: BLE001 -- handed to take()
            self._error = exc

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for the clip being decoded; True if none is running any more."""
        if self._thread is not None:
            self._thread.join(timeout)
        return not self.busy

    def take(self, request: ClipRequest) -> DecodedClip:
        """The clip for *request*: the one prefetched (waiting for it if need be), else decoded now.

        Raises:
            VideoError: if it can't be decoded.
        """
        if request != self._request:
            self.prefetch(request)
        self.wait()
        clip, error = self._result, self._error
        self._request, self._result, self._error, self._thread = None, None, None, None
        if error is not None:
            raise error
        assert clip is not None
        return clip

    def cancel(self) -> None:
        """Stop the decode under way (its ffmpeg is killed) and forget it."""
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
        self._request, self._result, self._error, self._thread = None, None, None, None

    def close(self) -> None:
        self.cancel()
