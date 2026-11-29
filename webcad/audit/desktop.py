"""Capture the real FreeShape window after comparable GUI actions."""
import argparse
import json
from pathlib import Path
import shutil

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QFont, QSurfaceFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFontComboBox, QLineEdit, QPushButton, QToolButton

from freeshape.__main__ import _snapshot
from freeshape import kernel as K
from freeshape.i18n import initialize
from freeshape.ui.mainwindow import MainWindow, ROLE_ID


def run(output, reload_web=False):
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
            name = case["tool"]
            case_id = case.get("id", name)
            prefix = f"{case.get('stage', 'B')}-{case_id}"
            sketch_setup()
            if "line" in case:
                activate_tool("line")
                for point in case["line"]:
                    click_at(point)
                if window.sketcher._editor:
                    QTest.keyClick(window.sketcher._editor, Qt.Key_Escape)
            activate_tool(case.get("qtTool", name))
            capture(f"{prefix}-ready")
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
    for _ in range(2):
        QTest.mouseClick(toolbar("undo"), Qt.LeftButton)
        QTest.qWait(180)
    assert not window.doc.features
    data["drawing"] = drawing_cases()
    data["projects"] = projects()
    (output / "desktop.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--reload-web", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    run(args.output, args.reload_web)
