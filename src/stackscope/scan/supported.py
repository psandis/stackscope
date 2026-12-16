"""What Stackscope supports, collected from the settings and extensions, so the list cannot go stale."""

from __future__ import annotations

from ..config import CONFIG
from ..extensions import extensions
from .languages import languages
from .inventory import RULES, _manifest_names


def supported() -> dict:
    return {
        "file_types": {kind: sorted(set(types.values())) for kind, types in languages().kinds.items()},
        "searched_for_text_signals": CONFIG["signal_files"]["kinds"],
        "package_files": sorted(_manifest_names()),
        "extensions": [
            {
                "name": item.name,
                "title": item.title,
                "type": item.type,
                "reads": [*item.files.get("names", []), *item.files.get("suffixes", [])],
                "recognises": {key: values for key, values in item.detect.items() if values},
            }
            for item in sorted(extensions(), key=lambda item: item.name)
        ],
    }


def supported_text() -> str:
    found, labels = supported(), RULES["supported_texts"]
    lines = [labels["file_types"]]
    lines += [f"  {kind}: {', '.join(names)}" for kind, names in found["file_types"].items()]
    lines.append(labels["signals"].format(list=", ".join(found["searched_for_text_signals"])))
    lines.append(labels["package_files"].format(list=", ".join(found["package_files"])))
    lines.append(labels["extensions"].format(count=len(found["extensions"])))
    for item in found["extensions"]:
        how = [labels["reads"].format(list=", ".join(item["reads"]))] if item["reads"] else []
        how += [f"{key}: {', '.join(values)}" for key, values in item["recognises"].items()]
        lines.append(f"  {item['title']} ({item['name']}, {item['type']})")
        lines += [f"      {part}" for part in how]
    return "\n".join(lines)
