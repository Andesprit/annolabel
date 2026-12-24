# Changelog

## 0.6.0 — 2026-12-24

Added

- `demo`: the whole path on three drawn sample pictures, with no download.
- `page` and `fix`: one HTML file to look at labels and fix them by hand, without a server.
- The page asks "Is this right?" about the most doubtful labels first, and says how many wrong ones it expects in the rest and when it is fine to stop.
- `submit` refuses a file that would remove every saved object of an image. `--allow-empty` allows it.
- Labels that a person checked are protected: `submit` and `apply` refuse to change them without `--replace-checked`. The record is `IMAGE.checked.json`.
- `check`, and `findings` in every `submit` receipt: outlines measured on a smaller copy, shifted outlines, duplicates, misspelled labels and odd sizes.
- `plate`: a picture with numbered objects and a key, and contact sheets for a folder.
- `task FOLDER` and one `submit` for all images of the folder.
- Open lines (`--geometry lines`) for curves such as liquid levels, drawn with white points and editable on the page. COCO exports them as keypoints.
- `export --format labelstudio`: tasks with editable predictions and a matching labeling config.
- `export --format yolo|yolo-seg|voc|masks`, `--val SHARE` and `--images original`.
- Folder tasks and pages leave unreadable pictures out and list them under `skipped`.
- Every task answer names the `guide`, an editable `submission` file and the `next` command.

Changed

- Review pictures show a number and a name on each object. Colors belong to labels, stay apart for color-blind people, and have at least 3:1 contrast on any background. `render` no longer prints annotation IDs on the picture; its answer lists the numbered objects with their IDs.
- Masks have exactly the pixels whose center is inside the outline. Before, `mask` painted one pixel too much at the right and the bottom. The benchmark keeps the old rule, so published scores do not change.
- Exported pictures carry no place, time, device or comments.
- A box that only repeats the bounds of its outline is not drawn a second time.
- Mistyped commands get a short message with a working example.
- Short task folders no longer contain the grid and overview pictures.
- PNG files are written on several cores, with the same pixels and about the same size.
- Replies put long lists last, after the `next` step.
- Much faster on large pictures and many objects; see `PERF.md`.

Fixed

- Labels with accents, Chinese, Arabic and other letters are drawn, not shown as empty squares.
- Broken, empty and very large pictures and a full disk get a message that says what to do. The largest accepted picture has 1,000 megapixels.
- A task that was stopped in the middle of saving can be submitted again.
- The last two ruler numbers on review pictures no longer overlap.
- 16-bit, 12-bit and floating-point gray pictures are scaled to a visible range instead of turning white or black.
- Phone photos stored as MPO open.
- Text files are UTF-8 on Windows. Saved labels keep normal file permissions.


## 0.5.1 — 2026-09-09

- Licensed AnnoLabel under MIT, with license and maintainer metadata in distributions.
- Added automatic PR checks, Python 3.11–3.14 coverage, and Linux/macOS/Windows tests.
- Added contribution and security guidance, issue/PR templates, compatibility policy, and weekly dependency update PRs.
- Shortened the README and made the example downloadable without cloning.
- Added reproducible synthetic annotation evaluation data, archived model predictions, scoring, and explicit measurement limitations.
- Applied consistent formatting and import ordering without changing annotation behavior.
- Automated GitHub release notes and tags after successful PyPI publication.

## 0.5.0 — 2026-09-09

- Renamed the project and GitHub repository to AnnoLabel (`Andesprit/annolabel`).
- The PyPI package, CLI command, and Python module are now `annolabel`. The core facade is `AnnoLabel`.
- Update existing scripts and agent prompts from `labelkit` to `annolabel`. Install the new package with `uv tool install annolabel`; it is a separate distribution from `andesprit-labelkit`.
- Existing annotation sidecars, task handles, object IDs, and COCO exports remain compatible. Labeling behavior is unchanged.
- Moved local image loading behind `ImageServiceBase` / `LocalImageService`, wired by core facades and injected into export logic.
- Organized tests to mirror package folders, retaining real CLI coverage and adding direct module/schema/service tests and mocked I/O failure checks.
