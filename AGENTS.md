# Using AnnoLabel to annotate images

AnnoLabel supplies annotation operations. You, the vision-capable agent, supply the interpretation and geometry. Do not invoke inference models or external labeling services for this workflow.

## Recommended agent workflow

By default, prefer `task IMAGE --output NEW_DIR` followed by `submit TASK_JSON --file JSON_OR_-`. The task reply names the `guide` (researcher instructions, allowed object labels, geometry rule), the coordinate `view`, an editable `submission` file and a `next` step. Read the guide, open the view, edit the submission file as a complete snapshot (it starts with any saved labels; keep their keys) and run the submit command in `next`. Open the returned view once, and optionally submit one corrected complete snapshot by editing the NEW returned submission file and using the NEW task handle. The submission file is an unsaved working copy until submit succeeds; do not edit `annotations.json`. Submit only `classifications` and `objects`; the handle manages hashes, revisions and output paths. The short view has exact oriented source dimensions with no padding, rulers, grid or resizing: image top-left is (0,0), x right, y down. Initial and review views share original pixel coordinates. Do not measure a resized viewer thumbnail. Check clipped contours, background inclusion, missed protrusions, object omissions and label meaning. Keep unchanged annotations in a correction. Submit receipts list added/changed/removed object keys in `changes` and warn about removals. When the receipt has `findings`, look at those objects first: a finding such as `MEASURED_ON_A_SMALLER_COPY` names the factor that puts every outline in place. If output is lost, `task-status INITIAL_TASK_JSON` recovers the latest handle, view, guide, submission file and next step; do not reconstruct revisions or inspect implementation. Stop after the correction and report uncertainty. Each task allows at most two successful submissions; `--max-passes 1` permits only one. Export normally; COCO is the default.

For a folder, use `task FOLDER --output NEW_DIR`. Open every view, write all labels into the returned `submission` file (`{"images": {"a.jpg": {"classifications": [], "objects": []}}}`) and save them with one `submit NEW_DIR/tasks.json --file SUBMISSION_JSON`. All images are checked before any is saved. To correct some images, submit only those to the same `tasks.json`. For long folders, work image by image with the per-image handles instead. `task-status NEW_DIR/tasks.json` shows progress and the latest handles. Keep loose previews and masks outside the source folder.

When the labels are saved, run `check IMAGE_OR_FOLDER`, correct what is really wrong, and offer the person `page IMAGE_OR_FOLDER --output labels.html`: one HTML file to look at the labels and fix them by hand. When they give you the fixes file, run `fix FILE`. Never change labels that a person checked; use `--replace-checked` only when that person asks for it. Use `plate` when they want a picture to share.

## Detailed workflow when additional review is requested

Use this workflow for full packets and crop pages:

1. Run `uv run --project <ANNOLABEL_DIR> annolabel prepare <IMAGE> --output <NEW_PREP_DIR>`. Include `--instructions <RESEARCHER_TEXT_FILE>`, `--categories <OBJECT_LABELS_JSON>`, and `--geometry boxes|polygons|both|lines` when supplied. The default is both; category restrictions concern object labels, not scene classifications.
2. Read the returned `guide` once and OPEN the `original` image with your image tool. Open `grid` only if useful. The packet includes oriented dimensions, absolute paths, rules, JSON schema, and an editable `annotations_file`. You do not need implementation source or custom crop/command scripts.
3. Edit the annotation JSON as a **complete snapshot**, retaining `image_sha256` and `base_revision`. Provide `classifications: [{"label":"scene","note":null}]` and `objects: [{"key":"obj1","label":"object","box":[x1,y1,x2,y2],"polygon":[[x,y],...],"note":null}]`. Choose stable unique object keys; AnnoLabel manages annotation IDs and links each pair automatically. Omitted objects/classes are removed. For segmentation, a polygon alone automatically gets its enclosing box. Do not equate equal labels with equal object identity.
4. Run `annolabel apply <IMAGE> --file <BATCH_JSON> --packet <PREP_DIR/packet.json> --output <NEW_REVIEW_DIR>`. All objects are validated and replaced together; no expand/update/shrink sequences. Output directories must be new. Failed edits preserve the sidecar. If the revision is stale, prepare the current state again and reconcile; do not blindly overwrite another edit.
5. OPEN the returned `overview` and each `review_pages` image. Review pages show padded original and annotated crops side by side, with labels outside the pixels. Check the full original/overview for missing or extra objects as well as boundaries and label meaning. Ruler numbers are **original EXIF-oriented pixels**, even in enlarged crops; do not measure a resized viewer thumbnail. For extra detail, use `review <IMAGE> --regions <REGIONS_JSON> --packet <PACKET> --output <NEW_DIR>`; regions are `[{"key":"detail1","box":[x1,y1,x2,y2]}]`. No custom Pillow scripts are needed.
6. Correct the complete snapshot in the latest returned `annotations_file` (it has the new revision), then apply again to a new review directory and inspect affected output. Prefer one deliberate correction pass; flag unresolved uncertainty instead of repeatedly redoing all crops. More passes may be appropriate when the research task specifically calls for them. Do not claim visual or pixel-perfect accuracy from validation alone.
7. Export with `annolabel export <IMAGE_OR_SOURCE_FOLDER> --output <NEW_DATASET_DIR>`; COCO remains the default. Report annotation, preview and export paths plus uncertainty.

Use original coordinates by default. Optional object `view_id` accepts actual PNG canvas coordinates for that exact packet view; supply its `--packet` and let AnnoLabel transform coordinates. Those coordinates must lie inside the view's `content_rect`, excluding rulers and padding. Do not mix ruler values with view-local coordinates. PNGs viewed at another scale require the original-coordinate rulers instead.

Keep a single writer per source image. Apply's revision check detects stale snapshots but is not a multi-process lock. Prepare/review do not annotate or infer boundaries, and task instructions cannot automatically verify visual correctness.

## Individual annotation commands

The existing low-level commands remain available for small edits and compatibility:

1. Run `uv run --project <ANNOLABEL_DIR> annolabel info <ABSOLUTE_IMAGE_PATH>`. Read the original oriented width/height and existing annotations.
2. Open and visually inspect the image with your image-viewing tool. If orientation or coordinate placement is unclear, run `render` with `--grid 100` into a separate previews directory and inspect that full-resolution file. The grid and image dimensions define the coordinate frame, even if your viewer scales the preview.
3. Apply the researcher’s labeling instructions. Use `label` for a whole-image class, `box --xyxy X1 Y1 X2 Y2` for a rectangle, or `polygon --points "[[x,y],...]"` for a traced segmentation boundary. All require `--label NAME`. Coordinates use the original EXIF-oriented pixels. Use `--note` for relevant uncertainty.
4. Read the returned JSON and retain both the annotation ID and object ID. When a box and polygon describe the same object, create the second geometry with `--object-id OBJECT_ID`; for existing pairs use `link --ids BOX_ID POLYGON_ID`. Each object has one label, at most one box and one polygon, and the box must enclose the polygon. Do not group objects merely because their labels match. Commands add annotations by default. To correct one, repeat its command with `--id ID` and the complete replacement geometry/label; use `remove --id ID` for an unwanted annotation. Do not duplicate already-correct annotations.
5. Run `render --output <PREVIEW.png>`, then OPEN that preview with your image-viewing tool. Check both label meaning and boundary placement. Correct errors and render again with `--force` until the result matches the instructions or flag what remains uncertain.
6. If requested, use `mask --id POLYGON_ID --output <MASK.png>` for a binary segmentation mask. It rasterizes your polygon; it does not infer a boundary.
7. Report the sidecar and preview paths and any uncertainties. Do not claim pixel-perfect accuracy from valid JSON alone.

When using low-level commands for folders, enumerate original source images first and repeat per image. Keep previews and masks outside the source folder. Serialize edits to each image; do not run multiple writers against the same sidecar.

A basic example:

```sh
uv run --project <ANNOLABEL_DIR> annolabel box <IMAGE> --label car --xyxy 50 30 250 180
uv run --project <ANNOLABEL_DIR> annolabel polygon <IMAGE> --label leaf --points "[[25,40],[60,20],[90,45],[60,90]]"
uv run --project <ANNOLABEL_DIR> annolabel render <IMAGE> --output <PREVIEW.png>
```

Use `annolabel <COMMAND> --help` for full arguments. Inspect each image before choosing coordinates; example coordinates are not annotations for your image.

## Default training dataset export

Run `uv run --project <ANNOLABEL_DIR> annolabel export <IMAGE_OR_SOURCE_FOLDER> --output <NEW_DATASET_DIR>`. COCO is the default; no format flag is needed. `--format yolo|yolo-seg|voc|masks` writes other formats and `--val 0.2` holds out a validation part. Folder export discovers annotation sidecars recursively and excludes unannotated images without sidecars.

The export contains `annotations/instances_default.json` and oriented PNGs under `images/default/`. Each object has one record combining its box and polygon. Whole-image labels are preserved in `classifications.csv`, and original IDs and notes in `provenance.json`. Reuse the emitted `categories.json` via `--categories` when exporting separate splits, so category IDs match. Without `--val` there is no split.

Read legacy sidecars normally, but link known box/polygon pairs before export. Do not assume equal class names mean equal object identity.

## Developing AnnoLabel

Keep CLI parsing in `main.py`, facade/service wiring in `core/`, annotation and rendering logic in `modules/`, Pydantic contracts in `schemas/`, and external connections in `services/<name>/base.py` plus an implementation. Core may instantiate concrete services; modules depend only on their base contracts. Lower layers must not import core or the CLI. `main.py` imports commands lazily, so help and version stay fast. All drawing of labels goes through `modules/plate.py`; the review page is `assets/page.html`. Keep `__init__.py` files empty unless exports are explicitly needed.

Tests mirror the package paths: `tests/test_main.py`, `tests/core/`, `tests/modules/`, `tests/schemas/`, and `tests/services/<name>/`. Put shared fixtures in `tests/conftest.py` and helper functions in `tests/helpers.py`; do not import one test module from another. Mocks are allowed, particularly for injected service failures and filesystem error paths. Preserve meaningful real CLI/image coverage. Run `uv run pytest -q` and validate the built CLI before release.
