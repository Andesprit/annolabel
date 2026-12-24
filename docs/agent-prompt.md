# Reusable labeling prompt

Replace every angle-bracket placeholder before giving this to your agent. Provide the research instructions in this prompt, even when also saving them with `--instructions`.

```text
Label <ABSOLUTE_IMAGE_PATH> with AnnoLabel installed at <ABSOLUTE_ANNOLABEL_DIR>.
Researcher instructions: <WHAT_TO_LABEL_AND_BOUNDARY_POLICY>.
Allowed object labels: <LABELS_OR_FREE_FORM>.

Use: uv run --project <ABSOLUTE_ANNOLABEL_DIR> annolabel
Create a task in <NEW_ABSOLUTE_TASK_DIR> with the appropriate --geometry mode.
Read the returned guide and open the returned view using your image tool.
Coordinates are original oriented pixels: (0,0) at top-left, x right, y down.
No padding or coordinate offset.

Edit the returned submission file as one complete snapshot of all
classifications and objects; it already holds any saved labels, so keep their
stable unique keys. Run the submit command named in next. Open the returned
view once. Check labels, omissions, excess background, clipped contours and
coordinate shifts. Only if needed, make one correction by editing the NEW
returned submission file and submitting it with the new task handle, retaining
every unchanged object and class. Then stop.

Objects that a person checked must stay exactly as they are.
If output is lost, run task-status on the initial handle. Fix reported invalid
JSON once and retry the same unconsumed handle. Stop on TASK_CONFLICT or PASS_LIMIT.
Use your own vision; no detectors, inference models, other agents, implementation
inspection or crop/CLI helper scripts. Run check and correct what is really
wrong. Export COCO to <NEW_ABSOLUTE_DATASET_DIR>. Write a review page with page.
Report source count, object counts, annotation/review/export paths and uncertainty.
```

For a folder, replace `<ABSOLUTE_IMAGE_PATH>` with the folder path. `task FOLDER --output NEW_DIR` creates one task per image and one `submission` file for all of them; `submit NEW_DIR/tasks.json --file SUBMISSION_JSON` saves the whole folder at once. `task-status NEW_DIR/tasks.json` shows progress and the export command. Keep a single writer per image. Never reuse coordinates from this repository's synthetic example on another image.
