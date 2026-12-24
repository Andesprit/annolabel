# Asset provenance

The code and documentation are available under [MIT](LICENSE). The following generated project assets are also MIT-licensed:

| Asset | Origin |
|---|---|
| `examples/shapes.png` | Synthetic rectangle and triangle created for this project. |
| `docs/images/shapes-annotated.png` | AnnoLabel rendering of that synthetic image. |
| `docs/images/plate.jpg`, `docs/images/review-page.jpg`, `docs/images/is-this-right.jpg` | Output of `annolabel demo`. Its pictures are drawn by `src/annolabel/modules/sample.py`; no photograph is used. |
| `examples/*.json`, `examples/shapes-task.txt` | Project-authored example instructions and design-coordinate annotations. |
| `benchmarks/reference.json` | Synthetic design geometry from the example, awaiting independent human review. |
| `benchmarks/predictions/*.json` | Agent-generated annotations retained from the project's 2026-09-09 evaluations. |
| `benchmarks/prompts/*.txt`, `benchmarks/manifest.json`, `benchmarks/results.json` | Project-authored prompts and evaluation records; local paths are replaced with placeholders. |

## Fonts

`src/annolabel/assets/*.ttf` and `*.woff2` are subsets of Sofia Sans and Sofia Sans Semi Condensed, copyright the Sofia Sans Project Authors, under the [SIL Open Font License 1.1](src/annolabel/assets/OFL.txt). They are not covered by the MIT grant. They ship inside the package and inside every review page.

## Photograph of old Chinese coins

`docs/images/coins.jpg` is a smaller copy (1280 pixels wide) of [Chinese cash coins a.jpg](https://commons.wikimedia.org/wiki/File:Chinese_cash_coins_a.jpg) by Wikimedia Commons user 5snake5, their own work, published under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The page and the file (SHA-1 `bd9cc02f1d38729cd904899a4ca82b90f31968db`) were checked on 2026-12-23. `docs/images/coins-plate.jpg` is `annolabel plate` output for that photograph. Its outlines were written by the agent Claude Opus 5.6 in one pass.

Contributors must document the origin and redistribution license of any added asset. A model's annotation does not change the underlying image's license.
