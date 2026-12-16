"""What the inventory command prints: the timer while it reads, then the summary."""

from __future__ import annotations

import sys
import time
from collections import Counter

from .inventory import RULES, folder_links


TEXTS = RULES["texts"]


class Progress:
    """Writes the estimate and a timer to the error stream, so that output can be redirected."""

    def __init__(self, stream=None) -> None:
        self.stream = stream or sys.stderr
        self.shown = 0.0

    def counted(self, files: int, size: int) -> None:
        print(TEXTS["counted"].format(files=files, size=_size(size)), file=self.stream)

    def advanced(self, number: int, count: int, done: int, total: int, elapsed: float) -> None:
        enough = number >= min(RULES["estimate_after_files"], count) and done > 0
        if number < count and time.monotonic() - self.shown < RULES["progress_seconds"]:
            return
        self.shown = time.monotonic()
        width = RULES["progress_width"]
        filled = width * number // max(count, 1)
        left = TEXTS["total"].format(time=_time(elapsed * total / done)) if enough else TEXTS["estimating"]
        bar = TEXTS["bar_full"] * filled + TEXTS["bar_empty"] * (width - filled)
        line = TEXTS["progress"].format(bar=bar, number=number, count=count, elapsed=_time(elapsed), left=left)
        print(f"\r{line}", end="\n" if number == count else "", file=self.stream, flush=True)


def summary(inventory: dict) -> str:
    files = inventory["files"]
    lines = [TEXTS["header"].format(files=len(files), size=_size(sum(e["bytes"] for e in files)),
                                    lines=sum(e["lines"] for e in files), time=_time(inventory["seconds"]))]
    lines.append(TEXTS["types"].format(list=_counts(entry["type"] for entry in files)))
    lines.append(TEXTS["read"].format(list=_counts(entry["read"] for entry in files)))
    lines += [f"  {entry['read']}: {entry['path']}" for entry in files if entry["read"] != RULES["read_labels"]["text"]]
    if inventory["not_entered"]:
        lines.append(TEXTS["not_entered"].format(list=", ".join(inventory["not_entered"])))
    links = folder_links(inventory)
    referring = {end for reference in inventory["references"] for end in reference[:2]}
    lines.append(TEXTS["references"].format(count=len(inventory["references"]), none=sum(e["path"] not in referring for e in files)))
    lines.append(TEXTS["folders"])
    shown = links[: RULES["shown_folder_links"]]
    lines += [TEXTS["link"].format(start=start, end=end, count=count, file=first[0], line=first[2], match=first[3])
              for start, end, count, first in shown] or [TEXTS["no_links"]]
    if len(links) > len(shown):
        lines.append(TEXTS["more"].format(count=len(links) - len(shown)))
    return "\n".join(lines)


def _counts(values) -> str:
    return ", ".join(f"{name} {count}" for name, count in Counter(values).most_common())


def _size(size: int) -> str:
    if size >= 1_000_000:
        return TEXTS["megabytes"].format(value=size / 1_000_000)
    return TEXTS["kilobytes"].format(value=size / RULES["kilo"])


def _time(seconds: float) -> str:
    if seconds < 1:
        return TEXTS["seconds_short"].format(value=seconds)
    if seconds < 60:
        return TEXTS["seconds"].format(value=seconds)
    return TEXTS["minutes"].format(minutes=int(seconds // 60), seconds=int(seconds % 60))
