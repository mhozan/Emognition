# RAVDESS samples (audiovisual)

Sixteen audiovisual recordings from **The Ryerson Audio-Visual Database of Emotional Speech and Song (RAVDESS)** by Steven R. Livingstone and Frank A. Russo, https://zenodo.org/records/1188976 (DOI [10.5281/zenodo.1188976](https://doi.org/10.5281/zenodo.1188976)), bundled with Emognition as a sample set.

**Licence:** [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)](https://creativecommons.org/licenses/by-nc-sa/4.0/). These files are not covered by Emognition's licence (AGPL-3.0-or-later): use them for non-commercial purposes only, credit the authors, and share any adaptation under the same licence. Commercial licences are available from the authors.

**What is here:** actors 01 (male) and 02 (female) speaking statement 1 ("Kids are talking by the door") with RAVDESS's eight emotions (its *fearful* is Emognition's *scared*, its *disgust* *disgusted*), at normal intensity, first take. Each recording is a video (`.mp4`) and its sound (`.wav`) under Emognition's BIDS-style names; `files.tsv` gives each file's original RAVDESS name and the numbers of the checks made when it was built.

**What was changed:**

- The videos were re-encoded to make them smaller (74 MB -> 5.4 MB): H.264 at the original 1280x720, every frame kept at its original time, the video's own sound track (AAC) copied unchanged.
- The `.wav` files are byte-for-byte copies.
- The files were renamed.

The whole database is at https://zenodo.org/records/1188976. To use more of it, download it and bring it in with Emognition's *Calibration > Stimuli > Import database...*.

**Cite:** Livingstone SR, Russo FA (2018). The Ryerson Audio-Visual Database of Emotional Speech and Song (RAVDESS): A dynamic, multimodal set of facial and vocal expressions in North American English. PLoS ONE 13(5): e0196391. https://doi.org/10.1371/journal.pone.0196391

Facial landmark tracking for every RAVDESS recording (OpenFace) is published separately: Swanson R, Livingstone SR, Russo FA (2019). RAVDESS Facial Landmark Tracking (Version 1.0.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.3255102

Made by `scripts/make_av_samples.py` with Emognition 3.0.0-alpha.2 on 2026-12-11.
