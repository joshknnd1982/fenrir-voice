"""Reads the windows of a program from outside, through AT-SPI, exactly where a screen reader reads them."""
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib  # noqa: E402

Atspi.init()
Atspi.set_timeout(3000, 15000)
S = Atspi.StateType


def _safe(function, *arguments, default=None):
    try:
        value = function(*arguments)
        return default if value is None else value
    except GLib.Error:
        return default


def program(name: str, seconds: float = 30):
    """The program with this accessible name."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        desktop = Atspi.get_desktop(0)
        desktop.clear_cache()
        for i in range(_safe(desktop.get_child_count, default=0)):
            child = _safe(desktop.get_child_at_index, i)
            if child and _safe(child.get_name) == name:
                return child
        time.sleep(0.2)
    names = [_safe(desktop.get_child_at_index(i).get_name) for i in range(_safe(desktop.get_child_count, default=0))]
    raise AssertionError(f"no program named {name!r}, but {names}")


def children(node):
    return [c for c in (_safe(node.get_child_at_index, i) for i in range(min(_safe(node.get_child_count, default=0), 3000))) if c]


def role(node) -> str:
    return _safe(node.get_role_name, default="")


def has(node, *states) -> bool:
    found = _safe(node.get_state_set)
    return bool(found) and all(found.contains(s) for s in states)


def labels(node) -> str:
    """The words of the labels that belong to this control."""
    out = []
    for relation in _safe(node.get_relation_set, default=[]):
        if relation.get_relation_type() == Atspi.RelationType.LABELLED_BY:
            out += [_safe(relation.get_target(i).get_name, default="") for i in range(relation.get_n_targets())]
    return " ".join(dict.fromkeys(out))


def name(node) -> str:
    """What a screen reader calls the control: its label, or its own name. The own name of a combo box is its value."""
    return labels(node) or _safe(node.get_name, default="")


def text(node) -> str:
    return _safe(Atspi.Text.get_text, node, 0, -1, default="") if _safe(node.get_text_iface) else ""


def walk(node, showing=True, depth=0):
    """Everything below a node, in the order of the window. Lists and tables are not opened: they may be long."""
    for child in children(node):
        if showing and not has(child, S.SHOWING):
            continue
        yield child
        if depth < 40 and role(child) not in ("table", "tree table", "tree", "combo box", "text"):
            yield from walk(child, showing, depth + 1)


def controls(node):
    """What the Tab key can reach."""
    return [c for c in walk(node) if has(c, S.FOCUSABLE) and role(c) not in ("page tab list", "scroll pane", "page tab", "frame", "dialog")]


def focused(node):
    """The control with the focus below a node. The entry of a list counts as its list."""
    for c in walk(node):
        if has(c, S.FOCUSED) and role(c) not in ("frame", "dialog", "table cell"):
            return c
        if role(c) == "combo box" and any(has(x, S.FOCUSED) for x in walk(c)):
            return c
    return None


_last = []


def _on_focus(event):
    if event.detail1:
        _last[:] = [event.source]


_listener = Atspi.EventListener.new(_on_focus)
_listener.register("object:state-changed:focused")


def last_focus():
    """The control that said last that it got the focus. Screen readers listen to the same event."""
    context = GLib.MainContext.default()
    while context.iteration(False):
        pass
    node = _last[0] if _last else None
    around = node
    for _up in range(4):
        around = _safe(around.get_parent) if around else None
        if around and role(around) in ("combo box", "table"):           # the button inside a choice, the cell of a list
            return around
    return node


def rows(table, most=20):
    """(headings, the words of each cell row by row)"""
    count, wide = _safe(Atspi.Table.get_n_rows, table, default=0), _safe(Atspi.Table.get_n_columns, table, default=0)
    heads = [_safe(lambda c=c: Atspi.Table.get_column_header(table, c).get_name(), default="") for c in range(wide)] if wide else []
    cells = [[_safe(lambda r=r, c=c: Atspi.Table.get_accessible_at(table, r, c).get_name(), default="") for c in range(wide)] for r in range(min(count, most))]
    return heads, cells, count


def windows(app):
    app.clear_cache()
    return [w for w in children(app) if has(w, S.SHOWING)]
