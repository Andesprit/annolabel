# AnnoLabel

[![CI](https://github.com/Andesprit/annolabel/actions/workflows/ci.yml/badge.svg)](https://github.com/Andesprit/annolabel/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/annolabel)](https://pypi.org/project/annolabel/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Your vision agent labels the pictures. AnnoLabel shows you which labels are wrong.**

Give Codex, Claude Code, Gemini, or another vision-capable agent a folder of images. The agent draws boxes and outlines. AnnoLabel saves them, finds the doubtful ones, makes a page where you fix them by hand, and exports **COCO, YOLO, Pascal VOC, or masks**.

It calls no models and guesses no boundaries.

**Where your photos go.** AnnoLabel sends nothing anywhere. Your agent is different: to label a photo it has to look at it, and Codex, Claude Code and Gemini look at it on their company's servers. So with such an agent, every photo you give it leaves your computer. For photos that must not leave, use an agent with a local model, or label them by hand on the review page.

![Twelve leaves, pebbles and berries with outlines and numbers, and a key below that names each number](docs/images/plate.jpg)

## Try it in one minute

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed:

```sh
uvx annolabel demo --open
```

This draws three sample pictures, labels them with some mistakes planted, and opens the review page. No download, no agent, no account. The demo and the page show commands that start with `annolabel`; if you did not install it, write `uvx annolabel` instead.

![The review page: all outlines are too small, and a button offers to resize them](docs/images/review-page.jpg)

In this picture the coordinates were measured on a smaller copy. Agents do this often. **Resize all** puts every outline in its place.

## Install

```sh
uv tool install annolabel
annolabel --help
```

Your agent needs to be able to open images and run shell commands. Installs from [PyPI](https://pypi.org/project/annolabel/). No Git or cloning required. Supports Python 3.11–3.14 on Linux, macOS, and Windows; see [compatibility](docs/compatibility.md). If the command is not found, run `uv tool update-shell` and restart your shell.

## Example prompts

Paste one of these into your agent and replace the image path.

### Classify the whole image

```text
Use AnnoLabel to classify /path/to/photo.jpg as indoor or outdoor.
```

### Draw bounding boxes

```text
Use AnnoLabel to draw tight bounding boxes around every person in
/path/to/photo.jpg. Review the boxes and export the labels as COCO.
```

### Segment with polygons

```text
Use AnnoLabel to trace each leaf in /path/to/photo.jpg with a polygon
along its visible outline. Review the polygons and export the labels as COCO.
```

Replace the classes and objects with whatever you want to label.

[Detailed usage guide](docs/usage.md) · [Reusable agent instructions](docs/agent-prompt.md).

### Label a whole folder

```text
Use AnnoLabel to trace every leaf in the folder /path/to/photos with a polygon.
Run "annolabel task /path/to/photos --output /path/to/work" and follow the "next"
step of every answer. Then run the check, correct what is really wrong, and make
the review page for me.
```

## What happens to a folder

```sh
annolabel task photos/ --output work        # views, a guide, and one file to fill in
annolabel submit work/tasks.json --file work/submission.json
annolabel check photos/                     # labels that are probably wrong
annolabel page photos/ --open               # look at them and fix them by hand
annolabel fix FIXES_FILE                    # the page shows this command, ready to copy
annolabel export photos/ --output dataset --format yolo --val 0.2
```

The agent runs the first three. Between the first and the second it looks at every view and fills in `submission.json`, which looks like this:

```json
{"images": {"photo-1.jpg": {
  "classifications": [{"label": "outdoor"}],
  "objects": [{"key": "leaf1", "label": "leaf", "polygon": [[120, 160], [200, 80], [310, 150], [210, 240]]}]
}}}
```

Coordinates are pixels of the original picture, from the top left corner. Use `"box": [x1, y1, x2, y2]` for a rectangle. Every answer names the `next` step, so it needs no other instructions.

| To get | Run |
|---|---|
| A picture with a key, to share | `annolabel plate photo.jpg --output plate.png` |
| COCO, the default | `annolabel export photos/ --output dataset` |
| YOLO boxes or outlines | `--format yolo` or `--format yolo-seg` |
| Pascal VOC, or mask images | `--format voc` or `--format masks` |
| Label Studio tasks | `--format labelstudio --document-root FOLDER` |
| A validation part | `--val 0.2` |

## Look at a few labels, not at all of them

The page asks about one label at a time, the most doubtful first, and says why: "It looks more like berry." Half of the questions are picked at random. From those it tells you how good the rest is, and when it is fine to stop:

> You looked at 48 of 240 labels. We expect about 5 wrong ones in the other 192. Nine times out of ten it is not more than 21.

![The page asks: Is this right? Number 6, oak leaf. It looks more like berry.](docs/images/is-this-right.jpg)

We tested it with mistakes planted in labels that were known to be right. In 240 labels on drawn pictures, 48 looks found all 27 mistakes. In 719 outlines on 125 real photos, with 80 kinds of objects, it needed 480 looks to find 33 of 39: hard photos save you less work, and the page says so.

What you checked is safe. An agent that runs again cannot change it, unless you ask for that.

## A real result

![A photo of four round coins and one knife-shaped coin, each with a thin outline and a number](docs/images/coins-plate.jpg)

An agent, Claude Opus 5.6, looked at [this photo](docs/images/coins.jpg) and wrote these five outlines in one pass, with no correction. The outlines are close, not perfect. The holes count as part of the coins, because AnnoLabel has no holes. The photo is by 5snake5, [CC0](https://commons.wikimedia.org/wiki/File:Chinese_cash_coins_a.jpg).

## Learn more

- [Commands, coordinates, review, recovery, and export](docs/usage.md)
- [Compatibility and limitations](docs/compatibility.md)
- [Evaluation data, method, and model results](benchmarks/README.md)
- [Migrating from LabelKit](docs/migration.md)
- [Contributing and running tests](CONTRIBUTING.md) · [Architecture](docs/architecture.md)
- [Changelog](CHANGELOG.md) · [Publishing releases](docs/publishing.md)
- [Report a bug](https://github.com/Andesprit/annolabel/issues/new/choose) · [Security](SECURITY.md)

Boxes, simple polygons and open lines are supported; holes, multipart instances, video, and keypoints are not. `check` finds common mistakes; it cannot prove that a label is right. Someone still has to look. The estimate counts wrong labels, not objects that nobody drew.

## License

[MIT](LICENSE). See [asset provenance](ASSETS.md) for image licenses and attribution.
