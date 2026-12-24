# Using AnnoLabel

[Install and quickstart](../README.md) · [Compatibility](compatibility.md)

## Use with an agent

### Recommended workflow: task → submit → review → optional correction

1. Start a task for one image with `annolabel task`. The reply names the `task` handle, the `view`, the `guide`, the editable `submission` file and a `next` step to follow.
2. Read the `guide` (it holds the researcher instructions, allowed object labels and geometry rule) and open the `view` with the agent's image tool.
3. Edit the `submission` file into a complete snapshot of all scene labels and objects, then run the `submit` command named in `next`.
4. Open the returned review `view` and check labels, omissions, boxes, and silhouettes.
5. Only if necessary, edit the returned `submission` and submit one corrected complete snapshot using the **new task handle**. Report unresolved uncertainty.
6. Export the image or its source folder; after the last pass, `next` gives the export command.

Task views have the exact EXIF-oriented source dimensions: **no padding, rulers, grid, or resizing**. The original and reviewed images share one pixel coordinate frame. The review view adds outlines with a number and a name on each object. The color belongs to the label. Numbers follow the order of the objects and are the same in `check`, `page` and `plate`.

### Copyable agent prompt

Replace the paths and researcher instructions below. Supply the prompt to Codex, Claude Code, Gemini/Antigravity, or your preferred vision-capable agent:

```text
Use the installed AnnoLabel CLI to label
/absolute/path/to/images/photo.jpg.

Researcher task: classify the scene and label every prominent foreground
object with a tight bounding box and a polygon tracing its visible silhouette.
Exclude tiny background objects. Describe appearance and note uncertain identity.

Run commands with:
annolabel

Create a task in /absolute/path/to/work/photo-task with --geometry both.
Read the returned guide and open the returned view with your image tool. Use
its original pixel dimensions: (0,0) is the top-left, x increases right and
y increases down.

Edit the returned submission file into one complete snapshot of classifications
and objects, keeping any saved objects' keys, and run the submit command named
in next. Use stable, unique object keys. A polygon alone can derive its enclosing bounding box.
Open the returned view once and check missing objects, wrong labels, clipped
silhouettes, excess background, and coordinate shifts.

If needed, make at most one correction using the NEW returned task handle,
retaining every unchanged object and class. Stop after that correction and
report uncertainty. If output is lost, use task-status on the initial handle.

Use your own vision. Do not call detectors or segmentation models, inspect
implementation code, or write crop/CLI helper scripts. AnnoLabel supplies those
operations. Export COCO to /absolute/path/to/work/photo-coco and report paths.
```

For reusable instructions, point your agent at [AGENTS.md](../AGENTS.md) and [agent-prompt.md](agent-prompt.md). Explicitly ask it to read these files when working outside the checkout. An agent-specific integration or MCP server is not required.

### Supply research instructions and categories

```sh
annolabel task /data/images/photo.jpg \
  --output /data/work/photo-task \
  --instructions /data/labeling-instructions.txt \
  --categories /data/categories.json \
  --geometry both
```

`--instructions` reads a plain-text file and stores it in the task. The task's `guide.txt` repeats the instructions, the allowed object labels (or says that labels are unrestricted), the scene-classification distinction and the geometry rule, so an agent given only the task reply can find them. Free-form text cannot automatically enforce semantic choices such as which objects are prominent or how an occluded object should be labeled.

`--categories` reads a JSON array of allowed **object labels**, for example `["car", "person", "bicycle"]`. Scene classifications are independent. Category membership and geometry constraints are checked on submission.

## Submission format and coordinates

Each task directory contains `submission.json`, a ready-to-edit complete snapshot in this format, and `schema.json`, its JSON schema. It starts as the saved state at that checkpoint, so an image that already has labels starts with all its objects, keys, geometry, notes and scene labels; change what is wrong and keep the rest. It is a **working copy**: edits there are unsaved until `submit` succeeds, and editing it never changes saved annotations or the task's internal checkpoint. `task-status` reports saved counts and handles; it does not read or reset this file. Do not edit `annotations.json`: it is the task's internal checkpoint.

`submit` accepts a UTF-8 JSON file or stdin with `--file -`. Both top-level arrays are required, even when empty:

```json
{
  "classifications": [{"label": "outdoor", "note": null}],
  "objects": [
    {
      "key": "object-1",
      "label": "car",
      "box": [100, 80, 300, 220],
      "polygon": [[100, 140], [140, 80], [280, 80], [300, 220], [100, 220]],
      "note": "Identity is clear; far-side boundary is occluded."
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `classifications` | Whole-image labels, each with `label` and optional `note`. |
| `objects` | All objects to retain in this image. |
| `key` | Stable, unique object identity across correction passes. |
| `label` | Object class or descriptive visual label. |
| `box` | `[x1, y1, x2, y2]` in original oriented pixels. |
| `polygon` | Ordered boundary vertices `[[x, y], ...]`; the closing edge is automatic. |
| `line` | Ordered points `[[x, y], ...]` along an open curve; it does not close and gets no box. |
| `note` | Optional uncertainty or labeling rationale. |

Rules:

- Use finite pixel coordinates with `0 <= x <= width` and `0 <= y <= height`. Width and height represent outer edges; the last raster pixel index is one less.
- Boxes require `x1 < x2` and `y1 < y2`. A provided box must contain its polygon.
- Polygons require at least three distinct vertices, nonzero area, and no self-intersections. Do not repeat the first vertex at the end. Either winding direction is accepted.
- A polygon-only object automatically receives its enclosing box in the batch workflows.
- `--geometry both` and `--geometry polygons` require a polygon for each submitted object. `--geometry boxes` permits box-only objects; it does not forbid polygons.
- `--geometry lines` requires a `line` for each submitted object: at least two distinct points in drawing order, for open curves such as a liquid level. A line object may also carry a box or polygon.
- Classifications-only submissions use `objects: []`. The geometry mode does not require objects to exist.
- Keys identify individual objects. Two objects with the same label need different keys.
- Do not include hashes, revision strings, annotation IDs, or output paths in `submit` JSON. The task handle manages them.
- **A submission replaces the entire image snapshot.** Omitted objects and scene labels are removed. Retain unchanged objects/classes in every correction.

An image viewer may scale a large PNG. Always reason in the original dimensions returned by `task`; coordinates measured from a resized screenshot are not corrected silently. The receipt of `submit` has `findings` when all outlines look shifted or measured on a smaller copy, and gives the factor.

## Review and correct annotations

A successful submission returns a compact receipt resembling (paths shortened):

```json
{"status":"saved","task":"/data/work/photo-task/pass1/task.json","view":"/data/work/photo-task/pass1/view.png","objects":2,"passes_left":1,"changes":{"added":["car1","car2"],"changed":[],"removed":[]},"guide":".../pass1/guide.txt","submission":".../pass1/submission.json","next":"Open .../pass1/view.png to review. If a correction is needed, edit .../pass1/submission.json and run annolabel submit .../pass1/task.json --file .../pass1/submission.json; otherwise stop and run annolabel export ... --output NEW_DATASET."}
```

Open that `view`, then submit a corrected full snapshot only if needed. The new checkpoint's `submission` file already holds what was just saved:

```sh
annolabel submit /data/work/photo-task/pass1/task.json \
  --file /data/work/photo-task/pass1/submission.json
```

When `passes_left` is 0, `next` says to stop labeling, report uncertainty and export.

Use the returned handle, rather than guessing paths. A second submission returns `passes_left: 0`. By default each task allows two successful submissions. Use `--max-passes 1` when creating a task to permit only one. Invalid submissions do not consume a pass.

The `changes` field lists added, changed, and removed object keys compared with the submitted handle's saved snapshot. Changes include label, geometry, or note edits. Receipts also include `warnings` when a snapshot removes saved objects, listing their keys. Keep unchanged objects in a correction: omitted objects are deleted.

A snapshot that would remove **every** saved object fails with `OBJECTS_REMOVED`, without writing files or using a pass. If the empty result is intentional, send the same file again with `--allow-empty`. The warning then names the removed keys and the file that still holds the old labels.

If a command response is lost, recover the latest committed handle, view, guide, working copy and next step:

```sh
annolabel task-status /data/work/photo-task/task.json
```

Task directories created before working copies existed have no `submission.json`; their replies omit `guide`, `submission` and `next`, and they remain readable and submittable as before. Old files are never rewritten. To get the new files for such a checkpoint, start a fresh task on the current source with the rules you want (`annolabel task IMAGE --output NEW_DIR ...`); it starts from the saved labels with a fresh pass budget.

An identical retry against the same checkpoint replays its saved receipt while its saved revision remains current. A different payload against a consumed checkpoint requires the next handle. If another writer has changed the source or labels, stop and reconcile the change before creating a new task.

The pass limit applies to this task chain. It is not a limit on agent tool calls and does not prevent an agent from creating another task. State the desired review budget in your prompt.

## Classifications, boxes, and polygons

### Whole-image classification

For a single class addition:

```sh
annolabel label /data/images/photo.jpg --label indoor \
  --note "Scene classification"
```

For complete snapshot replacement through a task, use:

```json
{"classifications":[{"label":"indoor"}],"objects":[]}
```

The latter removes any existing object annotations. Use the individual `label` command when you want to preserve them.

### Bounding boxes only

```sh
annolabel task /data/images/photo.jpg \
  --output /data/work/boxes-task --geometry boxes
```

Ask the agent to supply boxes without polygons:

```json
{"classifications":[],"objects":[{"key":"car-1","label":"car","box":[50,30,250,180]}]}
```

Boxes need fewer coordinate values than polygons. Actual labeling time and accuracy depend on the agent and image; AnnoLabel does not promise a fixed number of model calls.

### Segmentation polygons

Use the default task mode and submit ordered silhouette vertices. Transparent objects, occlusion, small objects, and fine boundaries need an explicit researcher policy. AnnoLabel stores the polygon you supply; it does not infer missing details.

Export one stored polygon as a binary PNG mask:

```sh
annolabel info /data/images/photo.jpg
# Copy a polygon's annotation id from the response, not its object_id.
annolabel mask /data/images/photo.jpg \
  --id POLYGON_ANNOTATION_ID --output /data/work/object-mask.png
```

Masks contain 0 for background and 255 for foreground. A pixel belongs to the mask when its center is inside the outline, so a 100 x 50 rectangle has exactly 5,000 pixels. Up to 0.5.1 masks were one pixel larger at the right and the bottom.

## Label folders and batch agent work

Start a folder once; AnnoLabel creates an ordinary task for each image and a `tasks.json` index:

```sh
annolabel task /data/images --output /data/work/image-tasks
annolabel task-status /data/work/image-tasks/tasks.json
```

1. Fill in the returned `submission` file. It has one entry per image, named relative to the folder: `{"images": {"a.jpg": {"classifications": [], "objects": []}}}`. Then save the whole folder with one command: `annolabel submit /data/work/image-tasks/tasks.json --file /data/work/image-tasks/submission.json`. Every image is checked first. When one has a problem, nothing is saved, and the answer lists all problems by image name.
2. Open the saved views; images with findings come first in the answer. To correct some images, submit a file with only those images to the same `tasks.json`. Images left out, and images that did not change, stay as they are and use no pass. An agent can also work on one image at a time with its own `task.json`.
3. Run `task-status` on the folder index whenever you need progress or lose a reply. It follows each image's checkpoint chain, including corrections, and names the next pending handle.
4. When all images are saved, status returns the export command: `annolabel export /data/images --output NEW_DATASET`. Replace `NEW_DATASET` with a new output directory.

Status lists each source image with its latest `task`, `view`, `state` (`saved`, `pending`, or `error`), `objects` and `passes_left`, plus `totals` for images, saved and pending. Saved means a snapshot was submitted in this folder task, including an intentionally empty one. Pending totals include unresolved error entries. If a checkpoint is missing or damaged, its entry contains `error`, `code` and `recovery`; healthy entries remain available, and the overall status is `attention`. Resolve those errors before exporting. Sending the labels of one image to the folder index returns `IMAGE_TASK_REQUIRED`.

Folder start discovers files recursively by extension: `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`, `.tiff` and `.gif`, case-insensitively. Multi-frame images remain unsupported. Sources are sorted by resolved path and symlink aliases are deduplicated. Task directories are numbered `000001`, `000002`, and so on; the index maps each number to its source, so nested files and equal stems cannot collide. The index fixes the image list at creation.

The new output directory and existing AnnoLabel bundles marked by `packet.json`, `tasks.json` or `annotations/instances_default.json` are excluded from discovery. **Keep unmarked loose previews and masks outside the source folder**: they look like source images. Folder export uses annotation sidecars, rather than image extensions, and includes only images with saved sidecars. An empty folder or one containing no supported source images returns `NO_IMAGES` with recovery instructions.

An unreadable picture (empty, damaged, cut off, or not a picture) does not stop the folder. It is left out and listed under `skipped` in the answer, with the reason. Long lists come last in an answer, so a reader that cuts long output still sees the `next` step; `tasks.json` always has the full list.

A folder submission without any label is refused with `NOTHING_TO_SAVE` and uses no pass. To save one image as empty on purpose, submit it with its own `task.json`.

Stopping a command, a crash or a full disk never damages saved labels. Each image has its old labels or its new labels, never half of them. Run the same command again to finish.

Keep **one writer per source image**; concurrent agents can work on different images. Avoid stitching images unless your calling system also maps the coordinates back to each source.

## Check labels

```sh
annolabel check /data/images
```

`check` reads saved labels and pictures and lists what is probably wrong. It uses geometry, names and edges in the picture, not a model. Each finding has a `code`, a `message`, a `fix`, the object keys, and often an `action` that a program can apply.

| Code | Meaning |
|---|---|
| `MEASURED_ON_A_SMALLER_COPY` | All outlines fit the picture after one common resize. |
| `ALL_SHIFTED` | All outlines fit the picture after one common move. |
| `SHARES_NOT_PIXELS` | All coordinates are between 0 and 1. |
| `DUPLICATE`, `TWO_LABELS` | Two objects mark the same place, with the same or with different labels. |
| `SIMILAR_LABEL` | A rare name is almost the same as a common one. |
| `UNUSUAL_SIZE` | An object is far larger or smaller than others with its label. |
| `TINY`, `WHOLE_PICTURE`, `LOOSE_BOX` | The shape itself is suspicious. |

The first two compare outlines with edges in the picture. They need at least three polygons and stay silent when the evidence is weak, so small shifts are not reported. `submit` runs the checks for its image and adds `findings` to the receipt. A finding is a reason to look, not a proof, and an empty list does not prove that labels are right.

## Fix labels by hand

```sh
annolabel page /data/images --output labels.html --open
annolabel fix ~/Downloads/annolabel-fixes-20270101-120000.json
```

`page` writes one HTML file with the pictures, the labels and the findings. It works without a server and without a network, on a computer or a phone. Click an object to choose it, drag its corners, rename it, remove it, or drag on an empty place to draw a new box. Press `?` for all keys. Labels for the whole picture are separated with a semicolon. Unsaved work and its undo steps survive a closed tab, and two open tabs of the same page stay the same.

**Is this right?** The page asks about one label at a time. Press `Y` when it is right, or fix it. The most doubtful ones come first, compared with the rest of the set by size, colors, and how well the outline sits on edges. When a label looks like another one, one press renames it. Every other question is picked at random, unless the doubtful ones keep being wrong. Only the random ones are used to estimate how many wrong labels are left. After 20 of them, the page says it is fine to stop when it expects wrong labels in 2% of the set or less. The higher number it shows is a limit that holds nine times out of ten. Objects that nobody drew are not counted.

A web page cannot write next to your images. **Save fixes** puts a file in your downloads, and `fix` puts that file into the labels. When an agent changed other objects after the page was made, `fix` keeps both. When both changed the same object, the person wins. An image is left out only when two people corrected the same object in different ways, or when the picture itself was replaced; those are listed in `not_saved`, and all other images are saved. Running it twice is safe.

`fix` also writes `IMAGE.checked.json`, a record of what a person confirmed, corrected or removed. After that, `submit` and `apply` refuse a snapshot that would undo it, with the code `CHECKED_BY_A_PERSON`. Add `--replace-checked` when you want the agent to start over. Small commands such as `box --id` and `remove` name one annotation, so they still work and end the protection of that object. Version 0.5.1 ignores this file. Unlabeled images also appear on the page, so you can label by hand from the start.

Large folders get smaller pictures, so that the page still opens: 1600 pixels up to 60 images, 1100 up to 250, 800 up to 1,000, and 560 above that. Coordinates always stay in original pixels.

The page contains your pictures and the paths of their files. Share it only with people who may see them.

## Make a picture to share

```sh
annolabel plate /data/images/photo.jpg --output plate.png --title "Autumn table"
annolabel plate /data/images --output plates
```

A plate shows the picture with numbered objects and a key below. A folder gives one plate per image and contact sheets with twelve pictures each.

## Export for training

```sh
annolabel export /data/images --output /data/datasets/labeled
```

COCO is the default. Folder export discovers `*.labels.json` recursively and excludes images without sidecars. Images with zero objects still export, including any whole-image classifications; the receipt names them in `warnings`.

| `--format` | Contents |
|---|---|
| `coco` | One JSON file with boxes and polygons (default) |
| `yolo` | `data.yaml`, and one text file per image with boxes |
| `yolo-seg` | The same with polygons; an object with only a box becomes a four-corner polygon |
| `voc` | One Pascal VOC XML file per image, boxes only |
| `masks` | Two PNG masks per image: one with class numbers, one with object numbers |
| `labelstudio` | `tasks.json` with the labels as predictions you can edit, and a matching `config.xml` |

Open lines are COCO keypoints and Label Studio vectors. The other formats have no lines, so those objects are left out and counted in `warnings`.

For Label Studio, add `--document-root DIR`: the `LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT` of its server. The images must lie inside that folder. This format points at your own files and copies no picture.

`--val 0.2` holds out about that share of the images for validation. The same images are chosen every time. Without it there is one part and no split. `--images original` copies upright source files instead of encoding them again as PNG, which is faster and smaller; it is the default for every format except COCO. Rotated phone photos are always written upright, because the labels use the upright picture. Place, time, device and comments are taken out of every exported picture; your own files are not changed.

A COCO export looks like this:

```text
labeled/
├── annotations/
│   └── instances_default.json
├── images/
│   └── default/
│       ├── 000001.png
│       └── 000002.png
├── categories.json
├── classifications.csv
├── provenance.json
└── README.txt
```

- Point a COCO loader at `annotations/instances_default.json` and use **`images/default/` as its image root**. COCO `file_name` values are relative to that root.
- Each object exports as one record combining its box and optional polygon.
- COCO boxes are `[x, y, width, height]`; AnnoLabel converts them from its input `[x1, y1, x2, y2]` convention.
- Polygons export as COCO polygon segmentations with `iscrowd: 0`. Box-only records omit segmentation.
- Area is continuous polygon area when available, otherwise box area.
- Images export as PNGs in their EXIF-oriented annotation coordinate frame.
- Whole-image labels are stored in `classifications.csv`, since COCO instances do not represent scene classifications.
- `provenance.json` preserves original annotation IDs, object IDs, notes, hashes, and source paths. Account for those source paths when sharing an exported dataset.

### Keep category IDs stable across splits

Prepare a complete ordered vocabulary shared by all splits, such as `["car", "person", "bicycle"]`, then reuse it:

```sh
annolabel export /data/train --output /data/datasets/train \
  --categories /data/categories.json
annolabel export /data/validation --output /data/datasets/validation \
  --categories /data/categories.json
```

IDs start at 1 in the supplied order. Without a vocabulary, categories are sorted from the labels present in that export. You can reuse an emitted `categories.json`, provided it includes every label used by the later split. Missing labels are rejected.

## Detailed reviews and individual commands

For larger review budgets, `prepare` / `apply` / `review` expose the full packet, revision snapshot, coordinate grid, and paired original/annotated crops:

```sh
annolabel prepare /data/images/photo.jpg \
  --output /data/work/prepared --instructions /data/instructions.txt
# Open original.png and read guide.txt; edit the returned annotations.json.
# Keep image_sha256 and base_revision when using apply.
annolabel apply /data/images/photo.jpg \
  --file /data/work/prepared/annotations.json \
  --packet /data/work/prepared/packet.json --output /data/work/review-1
annolabel review /data/images/photo.jpg \
  --packet /data/work/review-1/packet.json \
  --output /data/work/extra-review --per-page 2 --padding 0.25
```

`apply` accepts the full snapshot including `image_sha256` and `base_revision`; `submit` accepts only classifications and objects. Do not interchange these two JSON contracts.

Detailed views have padding and original-coordinate rulers. Read the ruler values for source coordinates. An advanced object `view_id` can instead select actual PNG canvas coordinates for a specific packet panel; the packet maps its `content_rect` into its `source_rect`. This requires the matching packet. Do not mix ruler values, canvas positions, and resized screen coordinates.

For an arbitrary detail, write a region file such as `[{"key":"detail-1","box":[100,80,300,220]}]`, then:

```sh
annolabel review /data/images/photo.jpg \
  --regions /data/work/regions.json --output /data/work/detail-review
```

Small individual additions are also available:

```sh
annolabel box /data/images/photo.jpg --label car --xyxy 50 30 250 180
annolabel polygon /data/images/photo.jpg --label leaf \
  --points '[[25,40],[60,20],[90,45],[60,90]]'
annolabel render /data/images/photo.jpg --output /data/work/preview.png
```

These commands add annotations by default. To edit an existing one, use its `--id` with the complete replacement geometry. To attach a second geometry to the same object, use its `--object-id`; to link existing annotations, use `annolabel link IMAGE --ids BOX_ID POLYGON_ID`. Equal class names never imply equal object identity. Use `remove IMAGE --id ANNOTATION_ID` to remove one annotation. Render again and inspect your edit.

## Files, recovery, and limitations

Annotations live next to each source as `photo.jpg.labels.json`. Version 2 sidecars store the source hash, oriented dimensions, annotations, and object identity. Version 1 files can be read, but known legacy box/polygon pairs must be linked explicitly before export. The original image is not modified.

Task directories contain source/review PNGs, internal packets and snapshots, task handles, and saved receipts. They use absolute paths and are working state, not a portable training format. Keep the image, sidecar, and task directory in place while a task is active. Use COCO export to move a dataset between machines.

Successful results are JSON on stdout with exit code `0`. A mistyped command or option gives a short text message with a working example. Other failures return one JSON object on stderr. Both have exit code `2`. Every JSON failure includes `error`, `code`, and a specific `recovery` step. Validation `details` are plain strings naming fields and object indexes/keys, such as `objects[0] (leaf1): box requires x1 < x2 and y1 < y2`. Fix all reported problems together and retry the same unconsumed handle with a complete snapshot. Failed validation does not save annotations or consume a pass. If there are no scene classes, include `"classifications": []`.

| Problem | What to do |
|---|---|
| `VALIDATION_ERROR` | Fix the reported JSON/geometry issue and retry the same unconsumed handle. |
| `CHECKPOINT_USED` | Run `task-status` on the initial handle; use the latest returned handle for a different snapshot. |
| `TASK_CONFLICT` | Stop and reconcile source/annotation changes; do not reconstruct hashes to force an overwrite. |
| `OBJECTS_REMOVED` | Keep the named objects in the snapshot, or add `--allow-empty` if removing all of them is intended. No pass was used. |
| `PASS_LIMIT` | Stop this task and report uncertainty. Export remains available. |
| `IO_ERROR` | Check paths and access. Use absolute paths when the agent's working directory is uncertain. |
| `OUTPUT_EXISTS` | Choose a new task, review, or export directory. `render` and `mask` can explicitly overwrite their PNGs with `--force`. |
| Annotation outlines are shifted | Recheck original oriented dimensions and whether coordinates came from a resized or padded image. |
| `NO_ANNOTATIONS` | Run `task` and `submit` for the source images first, then export the folder containing their sidecars. |
| `SOURCE_CHANGED`, `SOURCE_RENAMED` | The labels belong to other pixels or another filename. The message says how to go on. |
| `IMAGE_MISSING` | Put the named image back next to its labels, or move the labels away. |
| `FIXES_NOT_APPLIED` | Make a new page and repeat the fixes for the named images. |
| `NO_IMAGES` | Pass a folder containing supported source images; keep generated views outside it and use a new task output directory. |
| `IMAGE_TASK_REQUIRED` | Send `{"images": {...}}` to the folder's `tasks.json`, or submit one image to its own `next_task`. |

Current scope:

- Single-frame raster images supported by Pillow; multi-frame images are rejected. No video labeling.
- Simple, single-component polygons, and open lines. No holes, multipart instances, brushes, keypoints, or native RLE input.
- No inference engine and no automatic model orchestration.
- Revision checks protect against stale edits but are not a process lock. Serialize writes to the same image.
- Geometry validation does not verify object identity, completeness, class meaning, or pixel-perfect boundaries. Review the image and report uncertainty.

## Command reference

Run `annolabel COMMAND --help` for full arguments.

| Command | Purpose |
|---|---|
| `demo [DIR]` | Walk the whole path on three sample pictures. |
| `task IMAGE_OR_FOLDER --output DIR` | Prepare a short task with a source-sized view per image. |
| `submit TASK --file JSON_OR_-` | Replace a complete annotation snapshot through a saved task handle. |
| `task-status TASK` | Recover the latest task handle and view. |
| `check IMAGE_OR_FOLDER` | List labels that are probably wrong. |
| `page IMAGE_OR_FOLDER` | Write one HTML file to look at labels and fix them. |
| `fix FILE` | Put the fixes from that page into the labels. |
| `plate IMAGE_OR_FOLDER --output PNG_OR_DIR` | Make a picture with a key, to share. |
| `info IMAGE` | Read source metadata and current annotations. |
| `label IMAGE --label CLASS` | Add or update a scene classification. |
| `box IMAGE --label CLASS --xyxy X1 Y1 X2 Y2` | Add or update a bounding box. |
| `polygon IMAGE --label CLASS --points JSON` | Add or update a polygon; `--points-file` also accepts a JSON file. |
| `link IMAGE --ids ID ID` | Join existing geometries into one object. |
| `remove IMAGE --id ID` | Remove one annotation. |
| `render IMAGE --output PNG` | Render labels and geometries; optional `--grid PIXELS`. |
| `mask IMAGE --id ID --output PNG` | Rasterize a stored polygon as a binary mask. |
| `prepare IMAGE --output DIR` | Prepare full metadata, editable snapshot, and detailed views. |
| `apply IMAGE --file JSON --packet PACKET --output DIR` | Apply a complete revision-aware snapshot and render detailed reviews. |
| `review IMAGE --output DIR` | Render detailed review pages or custom regions. |
| `export IMAGE_OR_FOLDER --output DIR` | Export COCO, YOLO, Pascal VOC or masks. |
