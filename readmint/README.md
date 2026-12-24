# Readmint setup

The profile README is rendered by the [Readmint](https://github.com/MrLarkyy/Readmint) Action (`.github/workflows/readmint.yml`, pinned to `v0.5.1`) from the designs in `designs/stavebnice/`. Every section is drawn light and dark, and in two sizes: 840 px wide, and 320 px wide for phones (`-m`). The SVGs in this folder are committed by the workflow; do not edit them by hand.

- **Texts, clients, stack, links**: everything is in `designs/stavebnice/source/content.json`. Edit it, run `python3 readmint/designs/stavebnice/build.py` and commit the result. The script writes the designs, `renders.json` and the root `README.md`.
- **Open source**: the six cards show the pinned repositories (organization repositories included) live, in pin order. A picture in a README cannot change its link, so after changing the pins update `pinned` in `content.json` to the same order and run the script.
- **The model**: `images/hero-*.webp` is a pre-rendered animation of the contributions from December 2025 to December 2026. It does not update itself; its dates are in the caption.
- **Logos and icons**: `source/logos.json` holds the client logos, `source/icons.json` the technology icons from [Simple Icons](https://simpleicons.org) (CC0). A technology without an icon there gets a small block.
- **Font**: Instrument Sans, SIL Open Font License 1.1 (`fonts/OFL.txt`).
- **Token**: the workflow reads the repository secret `PROFILE`, a personal access token of the profile owner. It is never written to a file or a log.
- **The previous design** is still in `designs/year-ring/`; it is not rendered any more.
