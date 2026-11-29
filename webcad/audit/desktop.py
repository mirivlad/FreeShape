"""Capture the real FreeShape window after comparable GUI actions."""
import argparse
import json
import math
from pathlib import Path
import shutil

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QFont, QSurfaceFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QDialogButtonBox, QFontComboBox, QLineEdit,
                               QMenu, QMessageBox, QPushButton, QToolButton)

from freeshape.__main__ import _snapshot
from freeshape import kernel as K
from freeshape.i18n import initialize
from freeshape.ui.mainwindow import MainWindow, ROLE_ID


def run(output, reload_web=False, edit_only=False, history_only=False, solids_only=False, dimensions_only=False):
    fmt = QSurfaceFormat()
    fmt.setSamples(4)
    fmt.setDepthBufferSize(24)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QApplication([])
    app.setApplicationName("FreeShape")
    initialize(app)
    window = MainWindow()
    window.resize(1400, 900)
    window.show()
    QTest.qWaitForWindowExposed(window)
    view = window.viewport
    actions = []

    def capture(stage):
        QTest.qWait(220)
        path = output / f"{stage}-qt.png"
        _snapshot(window, str(path))
        assert path.is_file(), stage
        actions.append(stage)

    def toolbar(name):
        return next(b for b in window.findChildren(QToolButton)
                    if b.isVisible() and b.property("icon_name") == name)

    def new_document():
        button = next(b for b in window.findChildren(QToolButton, "menuButton")
                      if b.isVisible() and b.text().startswith("☰"))
        menu = button.menu()
        action = next(a for a in menu.actions() if a.shortcut().toString() == "Ctrl+N")
        QTimer.singleShot(100, lambda: QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center()))
        button.showMenu()
        QTest.qWait(150)
        assert not window.doc.features

    def choose_feature(name, edit=False):
        tree = window.left.features
        for index in range(tree.count()):
            item = tree.item(index)
            if item.data(ROLE_ID) == name:
                tree.scrollToItem(item)
                point = tree.visualItemRect(item).center()
                QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=point)
                if edit:
                    QTest.mouseDClick(tree.viewport(), Qt.LeftButton, pos=point)
                    QTest.qWait(200)
                return
        raise AssertionError(f"Tree row {name} not found")

    def dialog_action(kind):
        assert window.dialog is not None
        button = window.dialog.findChild(QToolButton, kind + "Button")
        assert button is not None and button.isEnabled()
        QTest.mouseClick(button, Qt.LeftButton)
        QTest.qWait(400)

    def type_value(editor, value):
        QTest.mouseClick(editor, Qt.LeftButton)
        QTest.keyClick(editor, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(editor, str(value))

    def volume():
        return sum(K.volume(part.shape) for part in window.doc.state.parts.values())

    def sketch_setup():
        choose_feature("Top")
        QTest.mouseClick(toolbar("sketch"), Qt.LeftButton)
        QTest.qWait(550)
        assert window.sketcher is not None
        view.cam.scale = 1 / 7.5
        view.update()

    def pixel(uv):
        return QPoint(*(round(v) for v in window.sketcher.scr(view, uv)))

    def click_at(uv):
        point = pixel(uv)
        QTest.mouseMove(view, point)
        QTest.mouseClick(view, Qt.LeftButton, pos=point)

    def activate_tool(name):
        button = window._sketch_buttons[name]
        menu = button.menu()
        if menu is not None and button.property("current") != name:
            action = next(a for a, key in window._menu_actions if key == name and a in menu.actions())
            QTimer.singleShot(100, lambda: QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center()))
            button.showMenu()
        else:
            QTest.mouseClick(button, Qt.LeftButton)
        assert window.sketcher.tool == name, (name, window.sketcher.tool)

    def accept_cad_text(case, prefix):
        dialog = app.activeModalWidget()
        assert dialog is not None
        try:
            buttons = dialog.findChild(QDialogButtonBox)
            editor = dialog.findChild(QLineEdit)
            dialog.findChild(QFontComboBox).setCurrentFont(QFont(case["font"]))
            app.clipboard().setText(case["text"])
            QTest.mouseClick(editor, Qt.LeftButton)
            QTest.keyClick(editor, Qt.Key_V, Qt.ControlModifier)
            stage = f"{prefix}-parameters"
            assert dialog.grab().save(str(output / f"{stage}-qt.png"))
            actions.append(stage)
            QTest.mouseClick(buttons.button(QDialogButtonBox.Ok), Qt.LeftButton)
        finally:
            if dialog.isVisible():
                dialog.reject()

    def drawing_cases():
        results = {}
        for case in json.loads(Path(__file__).with_name("drawing.json").read_text(encoding="utf-8")):
            if case.get("webOnly"):
                continue
            if edit_only and case.get("stage") != "D":
                continue
            name = case["tool"]
            case_id = case.get("id", name)
            prefix = f"{case.get('stage', 'B')}-{case_id}"
            sketch_setup()
            setup = case.get("setup", [])
            if "line" in case:
                setup = [{"tool": "line", "points": case["line"]}]
            for shape in setup:
                activate_tool(shape["tool"])
                construction = shape.get("construction", False)
                if construction:
                    QTest.mouseClick(toolbar("construction"), Qt.LeftButton)
                for point in shape["points"]:
                    click_at(point)
                if window.sketcher._editor:
                    QTest.keyClick(window.sketcher._editor, Qt.Key_Escape)
                if construction:
                    QTest.mouseClick(toolbar("construction"), Qt.LeftButton)
            if case.get("select"):
                activate_tool("select")
                for point in case["select"]:
                    click_at(point)
            activate_tool(case.get("qtTool", name))
            capture(f"{prefix}-ready")
            selection = []
            for step, (point, expected) in enumerate(case.get("selection", []), 1):
                click_at(point)
                capture(f"{prefix}-selection-{step}")
                selection.append(len(window.sketcher.selection))
                assert selection[-1] == expected, (name, step, selection)
            if case.get("drag"):
                start, end = map(pixel, case["drag"])
                QTest.mousePress(view, Qt.LeftButton, pos=start)
                QTest.mouseMove(view, end)
                capture(f"{prefix}-drag-preview")
                QTest.mouseRelease(view, Qt.LeftButton, pos=end)
                assert len(window.sketcher.selection) == selection[-1]
            for step, point in enumerate(case["points"], 1):
                QTest.mouseMove(view, pixel(point))
                capture(f"{prefix}-{step:02}-move")
                if "text" in case:
                    QTimer.singleShot(200, lambda: accept_cad_text(case, prefix))
                click_at(point)
                capture(f"{prefix}-{step:02}-click")
            if "qtParameter" in case:
                editor = window.sketcher._editor
                assert editor is not None, name
                capture(f"{prefix}-parameters")
                type_value(editor, case["qtParameter"])
                QTest.keyClick(editor, Qt.Key_Return)
            for key, value in case.get("parameters", []):
                editor = window.sketcher._editor
                assert editor is not None, (name, key)
                capture(f"{prefix}-parameter-{key}")
                type_value(editor, value)
                capture(f"{prefix}-preview-{key}")
                QTest.keyClick(editor, Qt.Key_Return)
            if case.get("enter"):
                QTest.keyClick(view, Qt.Key_Return)
            if case.get("escape"):
                QTest.keyClick(view, Qt.Key_Escape)
            if window.sketcher._editor:
                capture(f"{prefix}-offer")
                QTest.keyClick(window.sketcher._editor, Qt.Key_Escape)
            capture(f"{prefix}-result")
            sketch = window.sketcher.sk
            types = [e["type"] for e in sketch.entities.values()]
            assert case["type"] in types, (name, types)
            if "count" in case:
                assert types.count(case["type"]) == case["count"], (name, types)
            if "text" in case:
                assert any(e.get("text") == case["text"] for e in sketch.entities.values())
            if "closed" in case:
                assert any(e["type"] == "spline" and e["closed"] == case["closed"] for e in sketch.entities.values())
            results[case_id] = {"types": types, "constraints": [c["type"] for c in sketch.constraints]}
            if case.get("stage") == "D":
                results[case_id]["sketch"] = sketch.to_dict()
            if case.get("selection"):
                results[case_id]["selection"] = selection
            dialog_action("cancel")
        return results

    def projects():
        results = {}
        for name in ("bracket", "hinge_parts"):
            source = Path.cwd() / "examples" / f"{name}.fshape"
            copy = output / f"{name}-qt.fshape"
            shutil.copyfile(source, copy)
            window.open_any(str(copy))
            assert not window.doc.errors
            before = volume()
            capture(f"G-{name}-opened")
            operations = (("F3", "fillet", None), ("F8", "chamfer", None), ("F2", "extrude", 42)) \
                if name == "bracket" else (("F6", "extrude", 25),)
            for feature, tool, depth in operations:
                choose_feature(feature, edit=True)
                assert window.dialog is not None and window.dialog.ftype == tool
                QTest.qWait(650)
                capture(f"G-{name}-{tool}-edit")
                if depth is not None:
                    type_value(window.dialog.widgets["depth"], depth)
                    QTest.qWait(450)
                    dialog_action("ok")
                    assert window.doc.feature(feature)["params"]["depth"] == depth
                else:
                    dialog_action("cancel")
            assert not window.doc.errors
            window.save()
            after = volume()
            capture(f"G-{name}-saved")
            results[name] = {"before_mm3": before, "after_mm3": after, "parts": len(window.doc.state.parts)}
        return results

    def history():
        window.open_any(str(Path.cwd() / "examples" / "bracket.fshape"))
        assert not window.doc.errors
        results = {}

        def record(stage):
            capture(f"F-{stage}")
            results[stage] = {"volume_mm3": volume(), "errors": sorted(window.doc.errors),
                              "features": len(window.doc.features)}

        def command(fid, action, stage, accept=None):
            tree = window.left.features
            item = next(tree.item(i) for i in range(tree.count()) if tree.item(i).data(ROLE_ID) == fid)
            tree.scrollToItem(item)
            point = tree.visualItemRect(item).center()
            QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=point)
            position = tree.viewport().mapToGlobal(point)
            errors = []

            def choose():
                menu = app.activePopupWidget()
                try:
                    assert isinstance(menu, QMenu)
                    QTest.qWait(120)
                    frame = window.frameGeometry()
                    shot = menu.screen().grabWindow(0, frame.x(), frame.y(), frame.width(), frame.height())
                    assert shot.save(str(output / f"F-{stage}-menu-qt.png"))
                    actions.append(f"F-{stage}-menu")
                    entry = next(a for a in menu.actions() if a.text().replace("&", "") in action)
                    if accept is not None:
                        QTimer.singleShot(150, respond)
                    QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(entry).center())
                except Exception as exc:
                    errors.append(exc)
                    if menu is not None:
                        menu.close()

            def respond():
                dialog = app.activeModalWidget()
                try:
                    assert dialog is not None
                    accept(dialog)
                except Exception as exc:
                    errors.append(exc)
                    if dialog is not None:
                        dialog.reject()

            QTimer.singleShot(200, choose)
            event = QContextMenuEvent(QContextMenuEvent.Mouse, point, position)
            QApplication.sendEvent(tree.viewport(), event)
            assert not errors, errors
            QTest.qWait(250)
            record(stage)

        def rename(dialog):
            editor = dialog.findChild(QLineEdit)
            type_value(editor, "Bracket base")
            QTest.keyClick(editor, Qt.Key_Return)

        record("10-history-opened")
        command("F2", {"Rename…", "Переименовать…"}, "11-renamed", rename)
        assert window.doc.feature("F2")["name"] == "Bracket base"
        command("F2", {"Suppress", "Подавить"}, "12-suppressed")
        assert window.doc.feature("F2")["suppressed"] and window.doc.errors
        command("F2", {"Unsuppress", "Восстановить"}, "13-restored")
        assert not window.doc.feature("F2").get("suppressed") and not window.doc.errors
        command("F2", {"Delete", "Удалить"}, "14-deleted",
                lambda dialog: QTest.mouseClick(dialog.button(QMessageBox.Yes), Qt.LeftButton))
        assert window.doc.feature("F2") is None and window.doc.errors
        for icon, stage, broken in (("undo", "15-history-undo", False), ("redo", "16-history-redo", True)):
            QTest.mouseClick(toolbar(icon), Qt.LeftButton)
            assert bool(window.doc.errors) == broken
            record(stage)
        return results

    def revolve_cases():
        new_document()
        sketch_setup()
        activate_tool("rect")
        click_at((10, -8))
        click_at((20, 8))
        for value in (10, 16):
            editor = window.sketcher._editor
            type_value(editor, value)
            QTest.keyClick(editor, Qt.Key_Return)
        profile = pixel((15, 0))
        dialog_action("ok")
        results = {}

        def choice(key, value):
            combo = window.dialog.widgets[key]
            wanted = next(i for i in range(combo.count()) if combo.itemData(i) == value)
            QTest.keyClick(combo, Qt.Key_Home)
            for _ in range(wanted):
                QTest.keyClick(combo, Qt.Key_Down)
            assert combo.currentData() == value

        for end, angle, back in (("full", 360, 0), ("one", 90, 0),
                                 ("symmetric", 120, 0), ("two", 60, 30)):
            if end == "full":
                QTest.mouseClick(toolbar("revolve"), Qt.LeftButton)
                QTest.qWait(300)
                QTest.mouseClick(view, Qt.LeftButton, pos=profile)
                capture("E-revolve-missing-axis")
                assert window.dialog.err.isVisible()
                choice("axis_std", "Y")
            else:
                choose_feature(window.doc.features[-1]["id"], edit=True)
            assert window.dialog.ftype == "revolve"
            choice("end", end)
            if end != "full":
                type_value(window.dialog.widgets["angle"], angle)
            if back:
                type_value(window.dialog.widgets["angle2"], 330)
                capture("E-revolve-invalid-two")
                assert window.dialog.err.isVisible()
                type_value(window.dialog.widgets["angle2"], back)
            capture(f"E-revolve-{end}-preview")
            assert not window.dialog.err.isVisible(), window.dialog.err.text()
            preview = sum(K.volume(shape) for shape in view.part_shapes.values())
            assert abs(preview - math.radians(angle + back) * 2400) < .01, (end, preview)
            dialog_action("ok")
            assert not window.doc.errors and abs(preview - volume()) < 1e-4
            feature = window.doc.features[-1]
            assert feature["params"]["end"] == end and feature["params"]["axis"] == {"kind": "std", "name": "Y"}
            capture(f"E-revolve-{end}-committed")
            results[end] = {"volume_mm3": volume(), "preview_mm3": preview}
            assert len(window.doc.features) == 2
        return results

    def dimension_cases():
        new_document()
        sketch_setup()
        for tool, points in (
            ("circle", ((-25, 10), (-19, 10))),
            ("arc3", ((-2, 8), (10, 8), (4, 14))),
            ("line", ((-26, -18), (-12, -18))),
            ("line", ((5, -20), (16, -12))),
        ):
            activate_tool(tool)
            for point in points:
                click_at(point)
            if window.sketcher._editor:
                QTest.keyClick(window.sketcher._editor, Qt.Key_Escape)
        results = {}
        for kind, points, expression, expected in (
            ("diameter", ((-19, 10), (-16, 19)), "2 * 7", 14),
            ("radius", ((8.24, 12.24), (15, 20)), "7", 7),
            ("angle", ((-20, -18), (11, -16), (0, -5)), "90 / 2", 45),
        ):
            activate_tool("dimension")
            for point in points[:-1]:
                click_at(point)
            QTest.mouseMove(view, pixel(points[-1]))
            capture(f"C-{kind}-preview")
            click_at(points[-1])
            editor = window.sketcher._editor
            assert editor is not None, kind
            constraint = window.sketcher.sk.constraints[-1]
            assert constraint["type"] == kind, constraint
            type_value(editor, expression)
            capture(f"C-{kind}-editor")
            QTest.keyClick(editor, Qt.Key_Return)
            capture(f"C-{kind}-result")
            constraint = next(c for c in window.sketcher.sk.constraints if c["id"] == constraint["id"])
            assert abs(constraint["value"] - expected) < 1e-5, constraint
            results[kind] = constraint["value"]
        return results

    if reload_web:
        recorded = json.loads((output / "browser.json").read_text(encoding="utf-8"))["projects"]
        assert recorded, "Run the browser project audit before reloading web files"
        for name, result in recorded.items():
            path = output / f"{name}-web.fshape"
            assert path.is_file(), path
            window.open_any(str(path))
            assert not window.doc.errors
            assert len(window.doc.state.parts) == result["parts"]
            assert abs(volume() - result["after_mm3"]) < .01
            capture(f"G-{name}-from-web")
        print(f"Qt rebuilt {len(recorded)} browser files")
        return

    capture("A-00-launch")
    start = window.home.findChild(QPushButton, "homePrimary")
    QTest.mouseClick(start, Qt.LeftButton)
    QTest.qWait(250)
    assert window.doc is not None and view.isVisible()
    capture("A-01-document")
    if dimensions_only:
        data = {"actions": actions, "manual_dimensions": dimension_cases(), "valid_gl": view.isValid(),
                "platform": app.platformName()}
        (output / "desktop.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return
    if solids_only:
        data = {"actions": actions, "revolve": revolve_cases(), "valid_gl": view.isValid(),
                "platform": app.platformName()}
        (output / "desktop.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return
    if history_only:
        data = {"actions": actions, "history": history(), "valid_gl": view.isValid(),
                "platform": app.platformName()}
        (output / "desktop.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return
    if edit_only:
        data = {"actions": actions, "drawing": drawing_cases(), "valid_gl": view.isValid(),
                "platform": app.platformName()}
        (output / "desktop.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return
    sketch_setup()
    capture("A-02-sketch")
    dialog_action("ok")
    assert window.mode == "idle" and not window.doc.features
    capture("A-03-finish-empty")
    sketch_setup()
    dialog_action("cancel")
    assert window.mode == "idle" and not window.doc.features
    capture("A-04-cancel-sketch")
    sketch_setup()
    QTest.mouseClick(toolbar("rect"), Qt.LeftButton)
    capture("B-01-rectangle-ready")
    click_at((-16, -10))
    QTest.mouseMove(view, pixel((14, 10)))
    capture("B-02-rectangle-preview")
    click_at((14, 10))
    capture("B-03-rectangle-width")
    dims = []
    for value, stage in (("30", "B-04-rectangle-height"), ("20", "B-05-rectangle-dimensioned")):
        editor = window.sketcher._editor
        assert editor is not None
        type_value(editor, value)
        QTest.keyClick(editor, Qt.Key_Return)
        capture(stage)
        dims.append(float(value))
    assert len(window.sketcher.sk.entities) == 4
    sketch = window.sketcher.sk.to_dict()
    activate_tool("select")
    capture("C-01-constraints")
    width = next(c for c in sketch["constraints"] if c.get("value") == 30)
    previous_pos = list(width["pos"])
    position = window.sketcher._dim_rects[width["id"]].center().toPoint()
    shifted = position + QPoint(20, -25)
    QTest.mousePress(view, Qt.LeftButton, pos=position)
    QTest.mouseMove(view, shifted)
    QTest.mouseRelease(view, Qt.LeftButton, pos=shifted)
    capture("C-02-dimension-moved")
    moved = next(c for c in window.sketcher.sk.constraints if c["id"] == width["id"])
    assert list(moved["pos"]) != previous_pos
    QTest.mouseClick(toolbar("undo"), Qt.LeftButton)
    capture("C-03-dimension-undo")
    badge_rect, badge_id = window.sketcher._glyph_rects[0]
    QTest.mouseClick(view, Qt.LeftButton, pos=badge_rect.center().toPoint())
    assert badge_id in window.sketcher.selection
    QTest.keyClick(view, Qt.Key_Delete)
    assert all(c["id"] != badge_id for c in window.sketcher.sk.constraints)
    capture("C-04-constraint-removed")
    QTest.mouseClick(toolbar("undo"), Qt.LeftButton)
    capture("C-05-constraint-restored")
    dialog_action("ok")
    assert [f["type"] for f in window.doc.features] == ["sketch"]
    area = sum(K.face_info(face)["area"] for result in window.doc.state.sketches.values()
               for face in result.regions)
    capture("F-01-sketch-committed")
    QTest.mouseClick(toolbar("extrude"), Qt.LeftButton)
    QTest.qWait(650)
    capture("E-01-extrude-dialog")
    QTest.mouseClick(view, Qt.LeftButton, pos=view.rect().center() + QPoint(-44, 38))
    type_value(window.dialog.widgets["depth"], 10)
    capture("E-02-extrude-preview")
    dialog_action("ok")
    assert abs(volume() - 6000) < 1e-4
    capture("E-03-extrude-committed")
    for control, expected, stage in (("undo", 0, "F-02-undo"), ("redo", 6000, "F-03-redo")):
        QTest.mouseClick(toolbar(control), Qt.LeftButton)
        QTest.qWait(250)
        assert abs(volume() - expected) < 1e-4
        capture(stage)
    data = {"platform": app.platformName(), "viewport": [view.width(), view.height()],
            "valid_gl": view.isValid(), "actions": actions, "dimensions_mm": dims,
            "area_mm2": area, "volume_mm3": volume(), "constraints": [c["type"] for c in sketch["constraints"]]}
    assert data["valid_gl"] and abs(area - 600) < 1e-4
    choose_feature(window.doc.features[0]["id"], edit=True)
    assert window.sketcher is not None
    QTest.qWait(250)
    position = window.sketcher._dim_rects[width["id"]].center().toPoint()
    QTest.mouseDClick(view, Qt.LeftButton, pos=position)
    editor = window.sketcher._editor
    assert editor is not None
    type_value(editor, 36)
    capture("F-04-early-sketch-dimension")
    QTest.keyClick(editor, Qt.Key_Return)
    dialog_action("ok")
    assert not window.doc.errors and abs(volume() - 7200) < 1e-4
    data["rebuilt_mm3"] = volume()
    capture("F-05-early-sketch-rebuilt")
    QTest.mouseClick(toolbar("undo"), Qt.LeftButton)
    QTest.qWait(200)
    assert abs(volume() - 6000) < 1e-4
    for _ in range(2):
        QTest.mouseClick(toolbar("undo"), Qt.LeftButton)
        QTest.qWait(180)
    assert not window.doc.features
    data["drawing"] = drawing_cases()
    data["projects"] = projects()
    data["history"] = history()
    data["revolve"] = revolve_cases()
    data["manual_dimensions"] = dimension_cases()
    (output / "desktop.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--reload-web", action="store_true")
    parser.add_argument("--edit-only", action="store_true")
    parser.add_argument("--history-only", action="store_true")
    parser.add_argument("--solids-only", action="store_true")
    parser.add_argument("--dimensions-only", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    run(args.output, args.reload_web, args.edit_only, args.history_only, args.solids_only, args.dimensions_only)
