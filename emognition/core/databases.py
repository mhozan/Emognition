# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Where to find emotional speech stimuli: published databases, and their terms.

One record per database, written once and shown in three places: the
Calibration window's help ("Where to find stimuli"), ``docs/stimulus-databases.md``
(generated from these records; a test keeps the two equal), and -- for a
database Emognition can import -- the README and ``dataset_description.json``
written beside every imported copy, so the citation travels with the clips.

Licences and access terms change. Each record says when it was last checked,
and says plainly what wasn't found rather than guessing; read a database's own
terms before downloading or using it. Emognition includes none of these
databases, apart from sixteen RAVDESS sample clips.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

DISCLAIMER = (
    "Licences and access terms change. Each entry says when it was last checked; read the "
    "database's own terms before you download or use it. Emognition includes none of these "
    "databases, apart from sixteen RAVDESS sample clips."
)


@dataclass(frozen=True, slots=True)
class StimulusDatabase:
    """One published database of emotional speech or faces."""

    key: str                 # short id, e.g. "ravdess"
    name: str                # how people call it
    full_name: str
    media: str               # what kind of clips
    language: str
    speakers: str
    emotions: str
    licence: str             # in words, e.g. "CC BY-NC-SA 4.0 (non-commercial, share-alike)"
    access: str              # how to get it
    url: str
    verified: str            # ISO date the licence and access were last checked
    doi: str = ""
    citation: str = ""
    spdx: str = ""           # the licence's SPDX id, for dataset_description.json
    authors: tuple[str, ...] = ()
    download: str = ""       # which files to get, for Emognition's purposes
    imports: bool = False    # Emognition's importer reads its file names
    notes: str = ""
    # Emotions it labels that aren't among Emognition's eight (happy, scared,
    # neutral, sad, angry, calm, disgusted, surprised): such clips have no face
    # to answer with and are left out. "" when the eight cover it.
    beyond: str = ""

    @property
    def doi_url(self) -> str:
        return f"https://doi.org/{self.doi}" if self.doi else ""


DATABASES: tuple[StimulusDatabase, ...] = (
    StimulusDatabase(
        key="ravdess",
        name="RAVDESS",
        full_name="The Ryerson Audio-Visual Database of Emotional Speech and Song",
        media="7,356 clips: audio-video (720p H.264 with 48 kHz AAC), video-only and audio-only "
              "(16-bit, 48 kHz .wav) versions of every recording",
        language="English (neutral North American accent); two sentences",
        speakers="24 professional actors, 12 female and 12 male",
        emotions="Speech: neutral, calm, happy, sad, angry, fearful, surprise, disgust; song: "
                 "neutral, calm, happy, sad, angry, fearful. Normal and strong intensity.",
        licence="CC BY-NC-SA 4.0 (non-commercial use; adaptations shared alike). Commercial "
                "licences are sold separately.",
        access="Open download from Zenodo, no registration.",
        url="https://zenodo.org/records/1188976",
        doi="10.5281/zenodo.1188976",
        citation="Livingstone SR, Russo FA (2018). The Ryerson Audio-Visual Database of Emotional "
                 "Speech and Song (RAVDESS): A dynamic, multimodal set of facial and vocal "
                 "expressions in North American English. PLoS ONE 13(5): e0196391. "
                 "https://doi.org/10.1371/journal.pone.0196391",
        spdx="CC-BY-NC-SA-4.0",
        authors=("Steven R. Livingstone", "Frank A. Russo"),
        download="Video_Speech_Actor_NN.zip for each actor you want, plus "
                 "Audio_Speech_Actors_01-24.zip: its .wav files are the original sound; the "
                 "videos' own sound is one frame (33 ms) late. Sung clips: the Song zips.",
        imports=True,
        notes="Actor 18 recorded no songs. Odd-numbered actors are male, even-numbered female.",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="ravdess-landmarks",
        name="RAVDESS Facial Landmark Tracking",
        full_name="RAVDESS Facial Landmark Tracking",
        media="OpenFace 2.1.0 tracking of every RAVDESS audio-video trial (facial landmarks, "
              "head pose, action units, gaze) as CSV, plus overlay videos",
        language="(as RAVDESS)",
        speakers="(as RAVDESS)",
        emotions="(as RAVDESS)",
        licence="CC BY-NC-SA 4.0 (non-commercial use; adaptations shared alike).",
        access="Open download from Zenodo, no registration.",
        url="https://zenodo.org/records/3255102",
        doi="10.5281/zenodo.3255102",
        citation="Swanson R, Livingstone SR, Russo FA (2019). RAVDESS Facial Landmark Tracking "
                 "(Version 1.0.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.3255102 "
                 "-- cite the RAVDESS paper too.",
        spdx="CC-BY-NC-SA-4.0",
        authors=("Riley Swanson", "Steven R. Livingstone", "Frank A. Russo"),
        notes="Its CSV files are named like the RAVDESS clips. An imported RAVDESS folder keeps "
              "each clip's original name in stimuli.tsv, so the tracking can be matched to it.",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="cremad",
        name="CREMA-D",
        full_name="Crowd-sourced Emotional Multimodal Actors Dataset",
        media="7,442 clips: video (.flv) and audio (.wav, .mp3)",
        language="English; 12 sentences",
        speakers="91 actors, 48 male and 43 female, aged 20 to 74",
        emotions="anger, disgust, fear, happy, neutral, sad; low, medium, high or unspecified "
                 "level",
        licence="Open Database License (ODbL) 1.0; the contents under the Database Contents "
                "License (DbCL) 1.0.",
        access="Download from its GitHub repository; the authors ask users to fill in a short "
               "form.",
        url="https://github.com/CheyneyComputerScience/CREMA-D",
        doi="10.1109/TAFFC.2014.2336244",
        citation="Cao H, Cooper DG, Keutmann MK, Gur RC, Nenkova A, Verma R (2014). CREMA-D: "
                 "Crowd-sourced Emotional Multimodal Actors Dataset. IEEE Transactions on "
                 "Affective Computing 5(4): 377-390.",
        spdx="ODbL-1.0",
        authors=("Houwei Cao", "David G. Cooper", "Michael K. Keutmann", "Ruben C. Gur",
                 "Ani Nenkova", "Ragini Verma"),
        download="VideoFlash (the .flv videos), AudioWAV, and VideoDemographics.csv: the file "
                 "names don't say the speaker's sex; the demographics file does.",
        imports=True,
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="javmeps",
        name="JAVMEPS",
        full_name="The Jena Audiovisual Stimuli of Morphed Emotional Pseudospeech",
        media="2,256 files: audio-only, video-only, and congruent and incongruent audiovisual "
              "clips, with voices morphed to several emotional intensities",
        language="Pseudowords (four bisyllabic)",
        speakers="12 speakers",
        emotions="anger, disgust, fear, happiness, sadness, surprise, and neutral",
        licence="Not stated where we looked; the authors describe the files as freely "
                "available for the scientific community.",
        access="Open Science Framework project.",
        url="https://osf.io/r3xqw",
        doi="10.3758/s13428-023-02264-5",
        citation="von Eiff CI, Kauk J, Schweinberger SR (2024). The Jena Audiovisual Stimuli of "
                 "Morphed Emotional Pseudospeech (JAVMEPS). Behavior Research Methods.",
        notes="Made for research with cochlear-implant users; validated with them.",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="savee",
        name="SAVEE",
        full_name="Surrey Audio-Visual Expressed Emotion database",
        media="Audio-visual recordings",
        language="British English (sentences from TIMIT)",
        speakers="4 male actors",
        emotions="anger, disgust, fear, happiness, sadness, surprise, neutral; 480 utterances",
        licence="Research use; licence text not found where we looked.",
        access="Registration on the database's site.",
        url="https://cvssp.org/savee/",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="enterface05",
        name="eNTERFACE'05",
        full_name="The eNTERFACE'05 Audio-Visual Emotion Database",
        media="Audio-visual recordings",
        language="English",
        speakers="42 speakers from 14 countries",
        emotions="anger, disgust, fear, happiness, sadness, surprise",
        licence="Described as publicly available for scientific research; no licence text "
                "found.",
        access="See the record below.",
        url="https://repository.mdx.ac.uk/item/83x21",
        citation="Martin O, Kotsia I, Macq B, Pitas I (2006). The eNTERFACE'05 Audio-Visual "
                 "Emotion Database. Proceedings of the 22nd International Conference on Data "
                 "Engineering Workshops.",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="mead",
        name="MEAD",
        full_name="MEAD: A Large-scale Audio-visual Dataset for Emotional Talking-face Generation",
        media="Talking-face video from seven camera angles",
        language="English",
        speakers="60 actors and actresses",
        emotions="angry, disgust, contempt, fear, happy, sad, surprised, neutral, at three "
                 "intensities",
        beyond="contempt",
        licence="A terms-of-use document in its GitHub repository (not checked here).",
        access="Download links from the project; its page was down when checked.",
        url="https://github.com/uniBruce/Mead",
        doi="10.1007/978-3-030-58589-1_42",
        citation="Wang K, Wu Q, Song L, Yang Z, Wu W, Qian C, He R, Qiao Y, Loy CC (2020). MEAD: "
                 "A Large-scale Audio-visual Dataset for Emotional Talking-face Generation. "
                 "ECCV 2020.",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="gemep",
        name="GEMEP",
        full_name="Geneva Multimodal Emotion Portrayals (core set)",
        media="145 portrayals, as audio only, face, full body or full body from the side",
        language="French-speaking actors; pseudo-speech",
        speakers="10 actors",
        emotions="18 portrayed emotions, no neutral: joy, amusement, pride, pleasure, relief, "
                 "interest, hot anger, panic fear, despair, irritation, anxiety, sadness, "
                 "admiration, contempt, disgust, shame, surprise, tenderness",
        beyond="all but joy, hot anger, panic fear, sadness, disgust and surprise",
        licence="Research only, no commercial use, under signed general conditions.",
        access="Send the signed conditions and a one-page project description to the Swiss "
               "Center for Affective Sciences (CISA), University of Geneva.",
        url="https://www.unige.ch/cisa/gemep",
        citation="Banziger T, Mortillaro M, Scherer KR (2012). Introducing the Geneva Multimodal "
                 "Expression Corpus for Experimental Research on Emotion Perception. Emotion "
                 "12(5).",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="iemocap",
        name="IEMOCAP",
        full_name="Interactive Emotional Dyadic Motion Capture database",
        media="About 12 hours of audiovisual dialogues, scripted and improvised",
        language="English",
        speakers="10 actors, in pairs",
        emotions="neutral, happiness, sadness, anger, surprise, fear, disgust, frustration, "
                 "excited, other; and dimensional ratings",
        beyond="frustration, excited, other",
        licence="No commercial use; released to academic users.",
        access="Electronic release form with an academic e-mail address; reviewed by hand "
               "(3 to 5 days).",
        url="https://sail.usc.edu/iemocap/",
        doi="10.1007/s10579-008-9076-6",
        citation="Busso C, Bulut M, Lee CC, Kazemzadeh A, Mower E, Kim S, Chang JN, Lee S, "
                 "Narayanan SS (2008). IEMOCAP: Interactive emotional dyadic motion capture "
                 "database. Language Resources and Evaluation 42(4): 335-359.",
        notes="Conversation, not single sentences: clips would need cutting.",
        verified="2026-12-10",
    ),
    StimulusDatabase(
        key="msp-improv",
        name="MSP-IMPROV",
        full_name="MSP-IMPROV: an acted corpus of dyadic interactions",
        media="Audiovisual recordings of improvised dialogues",
        language="English",
        speakers="12 actors, in pairs",
        emotions="acted targets happy, sad, angry and neutral; raters could also choose "
                 "frustrated, surprised, fear, depressed, excited, disgust or other",
        beyond="frustrated, depressed, excited, other (raters' labels)",
        licence="Academic licence agreement for internal research; sharing needs the lab's "
                "permission.",
        access="Signed licence agreement with the Multimodal Signal Processing Lab, UT Dallas.",
        url="https://ecs.utdallas.edu/research/researchlabs/msp-lab/publications/"
            "AcademicLicense-MSP-IMPROV.pdf",
        notes="Conversation, not single sentences: clips would need cutting.",
        verified="2026-12-10",
    ),
)


def database(key: str) -> StimulusDatabase:
    """The record called *key* (KeyError if there is none)."""
    for db in DATABASES:
        if db.key == key:
            return db
    raise KeyError(key)


DESCRIPTION_FILE = "dataset_description.json"


def read_dataset_description(folder: str) -> dict:
    """A stimulus folder's ``dataset_description.json`` (BIDS's fields), or ``{}``.

    The importer writes one beside every imported copy, calibration copies it
    along, and the bundled samples carry one: it is how a session's reports can
    say where their stimuli came from. A missing or unreadable file is simply no
    description -- it never stops a session.
    """
    try:
        with open(os.path.join(folder, DESCRIPTION_FILE), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def source_line(description: dict) -> str:
    """One line for the reports: name, licence and the first link (or DOI), e.g.

    ``RAVDESS (renamed for Emognition) · CC-BY-NC-SA-4.0 · https://doi.org/...``
    """
    name = str(description.get("Name", "")).strip()
    if not name:
        return ""
    links = description.get("ReferencesAndLinks") or []
    link = next((str(x) for x in links if "doi.org" in str(x)), str(links[0]) if links else "")
    parts = [name, str(description.get("License", "")).strip(), link.strip()]
    return " · ".join(p for p in parts if p)


def databases_markdown() -> str:
    """``docs/stimulus-databases.md``, generated from :data:`DATABASES`."""
    lines = [
        "# Where to find stimuli",
        "",
        "<!-- Generated by scripts/generate_database_docs.py from emognition/core/databases.py;"
        " edit those, not this file. -->",
        "",
        "Published databases of emotional speech and faces that work with Emognition, or can be "
        "made to. Databases marked **imports** can be turned into a folder of Emognition-named "
        "clips with *Calibration & settings > Stimuli > Import database...* (or "
        "`scripts/import_database.py`), straight from the downloaded zip files.",
        "",
        f"> {DISCLAIMER}",
        "",
    ]
    for db in DATABASES:
        title = f"## [{db.name}]({db.url})" + (" — imports" if db.imports else "")
        lines += [title, "", f"*{db.full_name}*", ""]
        lines.append(f"- **Clips:** {db.media}")
        lines.append(f"- **Speakers:** {db.speakers}")
        lines.append(f"- **Language:** {db.language}")
        lines.append(f"- **Emotions:** {db.emotions}")
        if db.beyond:
            lines.append(f"- **Beyond Emognition's eight emotions:** {db.beyond} (such clips "
                         "have no face to answer with and are left out)")
        lines.append(f"- **Licence:** {db.licence}")
        lines.append(f"- **Access:** {db.access} (checked {db.verified})")
        if db.download:
            lines.append(f"- **Download for Emognition:** {db.download}")
        if db.notes:
            lines.append(f"- **Note:** {db.notes}")
        if db.citation:
            lines.append(f"- **Cite:** {db.citation}")
        if db.doi:
            lines.append(f"- **DOI:** {db.doi_url}")
        lines.append("")
    return "\n".join(lines)
