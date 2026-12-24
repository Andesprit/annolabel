"""Run picture work side by side; Pillow releases the interpreter lock while it works."""

import os
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

Item = TypeVar("Item")
Result = TypeVar("Result")


# Together the pictures in memory stay below this, about 1.5 GB while drawing.
MAX_PIXELS = 120_000_000


def parallel(
    work: Callable[[Item], Result], items: Iterable[Item], *, pixels: int = 0
) -> list[Result]:
    """Apply work to every item and keep the order; the first failure is raised.

    :param work: Function without shared mutable state.
    :param items: Inputs.
    :param pixels: Size of the largest picture that work decodes; fewer run at once if it is huge.
    :returns: Results in input order.
    """
    items = list(items)
    workers = min(8, os.cpu_count() or 1, len(items))
    if pixels:
        workers = min(workers, max(1, MAX_PIXELS // pixels))
    if workers <= 1:
        return [work(item) for item in items]
    with ThreadPoolExecutor(workers) as pool:
        try:
            return list(pool.map(work, items))
        except BaseException:
            # After a failure or Ctrl-C do not start the rest of a long list.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
