# Third-party material in Emognition

Emognition's own code is licensed under the GNU AGPL-3.0-or-later (see
[LICENSE](LICENSE)). The material below ships with it under its own terms,
which are not changed by Emognition's licence.

## RAVDESS sample clips (`assets/audiovisual/`)

Ten audiovisual recordings (two actors, five emotions; a video and its sound
file each) from **The Ryerson Audio-Visual Database of Emotional Speech and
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
  `assets/audiovisual/README.md` gives the details, and `stimuli.tsv` each
  file's original name.
- **Cite:** Livingstone SR, Russo FA (2018). The Ryerson Audio-Visual Database
  of Emotional Speech and Song (RAVDESS): A dynamic, multimodal set of facial
  and vocal expressions in North American English. *PLoS ONE* 13(5): e0196391.
  https://doi.org/10.1371/journal.pone.0196391
