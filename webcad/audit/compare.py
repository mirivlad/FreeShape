"""Compare geometry recorded by the GUI runs and index their paired captures."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path


def compare(output):
    desktop = json.loads((output / "desktop.json").read_text(encoding="utf-8"))
    browser = json.loads((output / "browser.json").read_text(encoding="utf-8"))
    assert desktop["valid_gl"] and desktop["platform"] == "xcb"
    assert desktop["dimensions_mm"] == browser["dimensions_mm"]
    for key in ("area_mm2", "volume_mm3"):
        assert math.isclose(desktop[key], browser[key], rel_tol=1e-7), key
    assert Counter(desktop["constraints"]) == Counter(browser["constraints"])

    lines = ["# FreeShape GUI comparison", "", "| Recorded rectangle | Qt | Chromium |",
             "| --- | --- | --- |"]
    for key in ("dimensions_mm", "area_mm2", "volume_mm3"):
        lines.append(f"| {key} | {desktop[key]} | {browser[key]} |")
    lines += ["", "## Drawing tools", "", "| Tool | Entity types match | Constraints match |",
              "| --- | --- | --- |"]
    for name in sorted(desktop["drawing"].keys() | browser["drawing"].keys()):
        qt, web = desktop["drawing"].get(name), browser["drawing"].get(name)
        if qt is None or web is None:
            lines.append(f"| {name} | Only {'Qt' if web is None else 'Chromium'} captured | — |")
            continue
        for key in ("types", "constraints"):
            qt[key], web[key] = Counter(qt[key]), Counter(web[key])
        types = "Yes" if qt["types"] == web["types"] else f"Qt {dict(qt['types'])}, Web {dict(web['types'])}"
        constraints = ("Yes" if qt["constraints"] == web["constraints"]
                       else f"Qt {dict(qt['constraints'])}, Web {dict(web['constraints'])}")
        lines.append(f"| {name} | {types} | {constraints} |")

    if desktop.get("projects") and browser.get("projects"):
        lines += ["", "## Project transfer", "", "| Project | Parts | Before, mm³ | After, mm³ |", "| --- | --- | --- | --- |"]
        for name, qt in desktop["projects"].items():
            web = browser["projects"][name]
            assert qt["parts"] == web["parts"], name
            for key in ("before_mm3", "after_mm3"):
                assert math.isclose(qt[key], web[key], abs_tol=.01), (name, key)
            lines.append(f"| {name} | {qt['parts']} | {qt['before_mm3']:.3f} | {qt['after_mm3']:.3f} |")

    lines += ["", "## Captures", "", "| Stage | Qt | Chromium |", "| --- | --- | --- |"]
    reloads = {p.name.removesuffix("-qt.png") for p in output.glob("G-*-from-web-qt.png")}
    for stage in sorted(set(desktop["actions"]) | set(browser["actions"]) | reloads):
        cells = []
        for app in ("qt", "web"):
            image = f"{stage}-{app}.png"
            cells.append(f"[{app}]({image})" if (output / image).is_file() else "—")
        lines.append(f"| {stage} | {' | '.join(cells)} |")
    (output / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Rectangle geometry matched. Capture index: {output / 'index.md'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    compare(parser.parse_args().output)
