"""Side-by-side diff review UI for the blocking openDiff tool.

Left pane: current file content (read-only). Right pane: Claude's proposal
in an editable scratch buffer — hand-edit freely, then Accept answers
FILE_SAVED with the edited buffer and Claude Code writes it to disk; Reject
answers DIFF_REJECTED.
Manually closing the proposal tab counts as Reject (no orphaned pending).

Two layouts (setting ``diff_layout``): ``"columns"`` swaps the window to a
two-column layout for the review; ``"split"`` splits only the pane that
holds the file (or the active pane) in half. Either way the window's layout
and every tab's position are saved when the first review opens and put back
when the last one closes — including grids and multi-row layouts, whose
lower panes Sublime would otherwise leave merged into the upper ones.

All functions here must run on the main thread (callers marshal).
"""

import os

import sublime

from ..claudeide import layout as L
from ..claudeide.diffcalc import (changed_new_lines, first_change_line,
                                  pick_target_path)

REGION_KEY = "claude_diff_changed"
SETTINGS_FILE = "Claude Code IDE.sublime-settings"

COLUMNS_LAYOUT = {"cols": [0.0, 0.5, 1.0], "rows": [0.0, 1.0],
                  "cells": [[0, 0, 1, 1], [1, 0, 2, 1]]}

_diffs = {}         # tab_name -> record dict
_phantom_sets = {}  # right view id -> PhantomSet (must be retained)
# set by bridge: fn(client_id, request_id, outcome_text). client_id here is
# the bridge's (window id, client id) key, compared only for equality.
_resolver = None
# window id -> {"layout", "sheets": [(view_id, group, index)], "active": view_id}
# captured when the first review opens in that window, restored after the last
_window_state = {}


def set_resolver(fn):
    global _resolver
    _resolver = fn


def _resolve(client_id, request_id, text):
    if _resolver is not None:
        _resolver(client_id, request_id, text)


def active_count():
    return len(_diffs)


def _settings():
    return sublime.load_settings(SETTINGS_FILE)


def diff_layout_mode():
    """``"inline"`` (default), ``"columns"`` or ``"split"``; anything else =
    inline."""
    mode = _settings().get("diff_layout", "inline")
    return mode if mode in ("columns", "split") else "inline"


# ---------- UI construction ----------


def open_diff_ui(window, client_id, request_id, old_file_path, new_file_path,
                 new_file_contents, tab_name):
    _remember_window(window)

    old_text = ""
    if old_file_path and os.path.exists(old_file_path):
        with open(old_file_path, encoding="utf-8", errors="replace") as fh:
            old_text = fh.read()

    target = pick_target_path(old_file_path, new_file_path)
    if tab_name in _diffs:
        tab_name = f"{tab_name} ({request_id})"
    syntax = _syntax_for(target)

    # "inline": only the proposal pane, in the group holding the file, drawn
    # entirely by Sublime's own diff (gutter bars + inline hunks); no OLD
    # pane, no layout change, no custom regions.
    mode = diff_layout_mode()
    left = None
    if mode == "inline":
        right_group = _find_view_group(window, target)
        if right_group is None:
            right_group = window.active_group()
    else:
        if mode == "split":
            source = _find_view_group(window, target)
            if source is None:
                source = window.active_group()
            new_layout, right_group = L.split_right(window.layout(), source)
            window.set_layout(new_layout)
            left_group = source
        else:
            if window.layout() != COLUMNS_LAYOUT:
                window.set_layout(COLUMNS_LAYOUT)
            left_group, right_group = 0, 1

        window.focus_group(left_group)
        left = window.new_file()
        left.set_scratch(True)
        left.set_name(f"OLD: {os.path.basename(target)}")
        if syntax:
            left.assign_syntax(syntax)
        left.run_command("append", {"characters": old_text})
        left.set_read_only(True)

    window.focus_group(right_group)
    right = window.new_file()
    right.set_scratch(True)
    right.set_name(tab_name)
    if syntax:
        right.assign_syntax(syntax)
    right.run_command("append", {"characters": new_file_contents})
    right.settings().set("claude_diff_tab", tab_name)
    # Diff the proposal against the file on disk (not the empty buffer it
    # started as): Sublime's gutter markers and Goto › Next/Previous
    # Modification (ctrl+. / ctrl+,) then step through the real changes,
    # deletions included, and follow hand-edits made before accepting.
    right.settings().set("mini_diff", True)
    right.set_reference_document(old_text)

    # Side-by-side modes only (inline mode leaves all drawing to Sublime).
    if left is not None:
        lines = changed_new_lines(old_text, new_file_contents)
        if lines:
            regions = [right.line(right.text_point(ln, 0)) for ln in lines]
            right.add_regions(REGION_KEY, regions, scope="markup.inserted",
                              flags=sublime.DRAW_NO_FILL)

    _add_action_phantom(right, tab_name)

    _diffs[tab_name] = {
        "client_id": client_id,
        "request_id": request_id,
        "left_id": left.id() if left is not None else None,
        "right_id": right.id(),
        "window_id": window.id(),
        "target": target,
        "resolved": False,
    }
    first = first_change_line(old_text, new_file_contents)
    _diffs[tab_name]["first_line"] = first[1] if first is not None else None
    if first is None:
        right.show(sublime.Region(0, 0))
    else:
        old_line, new_line = first
        if left is not None:
            left.show_at_center(left.text_point(old_line, 0))
        pt = right.text_point(new_line, 0)
        right.sel().clear()
        right.sel().add(sublime.Region(pt))
        right.show_at_center(pt)
    window.focus_view(right)

    if mode == "inline" and first is not None:
        # Open every inline hunk: toggle_inline_diff acts on the hunks under
        # the selection, so select the whole buffer, toggle, and put the
        # caret back on the first change. Deferred so mini_diff has computed
        # the hunks against the reference document first.
        def show_all_hunks(view=right, pt=right.text_point(first[1], 0)):
            if not view.is_valid():
                return
            view.sel().clear()
            view.sel().add(sublime.Region(0, view.size()))
            view.run_command("toggle_inline_diff")
            view.sel().clear()
            view.sel().add(sublime.Region(pt))
            view.show_at_center(pt)

        sublime.set_timeout(show_all_hunks, 150)

    sublime.status_message(f"Claude diff: {tab_name} — Accept/Reject in the proposal pane")


def _remember_window(window):
    """Snapshot the layout, every tab's (group, index) and the active tab —
    once per window, when no review is open in it yet."""
    if window.id() in _window_state:
        return
    sheets = []
    for sheet in window.sheets():
        view = sheet.view()
        if view is None:
            continue
        group, index = window.get_sheet_index(sheet)
        if group is not None and group >= 0:
            sheets.append((view.id(), group, index))
    active = window.active_view()
    _window_state[window.id()] = {
        "layout": window.layout(),
        "sheets": sheets,
        "active": active.id() if active is not None else None,
    }


def _restore_window(window):
    st = _window_state.pop(window.id(), None)
    if st is None:
        return
    window.set_layout(st["layout"])
    by_id = {v.id(): v for v in window.views()}
    for vid, group, index in L.restore_order(st["sheets"], list(by_id),
                                              window.num_groups()):
        try:
            index = min(index, len(window.views_in_group(group)))
            window.set_view_index(by_id[vid], group, index)
        except Exception:  # noqa: BLE001 - best effort, never block teardown
            pass
    active = by_id.get(st["active"])
    if active is not None:
        window.focus_view(active)


def _find_view_group(window, file_path):
    norm = os.path.normcase(os.path.normpath(file_path)) if file_path else ""
    for group in range(window.num_groups()):
        for view in window.views_in_group(group):
            fn = view.file_name()
            if fn and os.path.normcase(os.path.normpath(fn)) == norm:
                return group
    return None


def _add_action_phantom(view, tab_name):
    html = """
    <body id="claude-diff-actions">
      <style>
        body { padding: 6px 0; }
        a.btn { padding: 3px 12px; border-radius: 4px; text-decoration: none; }
        a.accept { background-color: #1c4d2e; color: #e8ffe8; }
        a.reject { background-color: #5a1f1f; color: #ffecec; }
        span.hint { color: color(var(--foreground) alpha(0.5)); font-size: 0.9em; }
      </style>
      <div>
        <a class="btn accept" href="accept">✓ Accept</a>&nbsp;&nbsp;
        <a class="btn reject" href="reject">✗ Reject</a>&nbsp;&nbsp;
        <span class="hint">Claude Code proposal — edit freely, Accept writes the file</span>
      </div>
    </body>"""
    ps = sublime.PhantomSet(view, "claude_diff_actions")
    phantom = sublime.Phantom(
        sublime.Region(0, 0), html, sublime.LAYOUT_BLOCK,
        on_navigate=lambda href, t=tab_name: _on_action(href, t),
    )
    ps.update([phantom])
    _phantom_sets[view.id()] = ps


def _on_action(href, tab_name):
    if href == "accept":
        accept(tab_name)
    elif href == "reject":
        reject(tab_name)


# ---------- outcomes ----------


def accept(tab_name):
    rec = _diffs.get(tab_name)
    if rec is None or rec["resolved"]:
        return False
    right = _view_by_id(rec["right_id"])
    if right is None:
        return reject(tab_name)
    content = right.substr(sublime.Region(0, right.size()))
    rec["resolved"] = True
    # Two content blocks (outcome + final contents): the client ignores a
    # bare FILE_SAVED and would re-prompt/retry the edit without the body.
    # Claude Code writes the file from this body itself; writing it here
    # first makes its stale-file check refuse the edit.
    _resolve(rec["client_id"], rec["request_id"], ["FILE_SAVED", content])
    _teardown(tab_name)
    sublime.status_message(f"Claude diff accepted → {os.path.basename(rec['target'])}")

    # Keep the edited file in view, after teardown has put the layout back:
    # focus its tab, or open it in the active pane, caret on the first change.
    # Claude Code writes the file once it has the answer above, so a new file
    # is waited for (up to 5 s) — opening it earlier would make an empty
    # buffer that clashes with the write. Sublime reloads an existing file
    # when the write lands. Session colour comes from the on_load listener.
    window = _window_by_id(rec["window_id"])
    target = rec["target"]
    line = rec.get("first_line")

    def open_when_written(tries):
        if window is None or not window.is_valid():
            return
        if not os.path.exists(target):
            if tries > 0:
                sublime.set_timeout(lambda: open_when_written(tries - 1), 100)
            return
        view = window.find_open_file(target)
        if view is None:
            position = f"{target}:{line + 1}" if line is not None else target
            view = window.open_file(position, sublime.ENCODED_POSITION,
                                    group=window.active_group())
        elif line is not None:
            pt = view.text_point(line, 0)
            view.sel().clear()
            view.sel().add(sublime.Region(pt))
            view.show_at_center(pt)
        window.focus_view(view)

    open_when_written(50)
    return True


def reject(tab_name):
    rec = _diffs.get(tab_name)
    if rec is None or rec["resolved"]:
        return False
    rec["resolved"] = True
    _resolve(rec["client_id"], rec["request_id"], ["DIFF_REJECTED", tab_name])
    _teardown(tab_name)
    sublime.status_message("Claude diff rejected")
    return True


def handle_view_close(view):
    """on_pre_close hook: manually closing the proposal tab = Reject."""
    vid = view.id()
    for tab_name, rec in list(_diffs.items()):
        if rec["right_id"] == vid and not rec["resolved"]:
            rec["resolved"] = True
            _resolve(rec["client_id"], rec["request_id"], ["DIFF_REJECTED", tab_name])
            sublime.set_timeout(lambda t=tab_name: _teardown(t), 0)
            return


def close_tab(tab_name):
    """Protocol close_tab for one of our diff tabs. Returns True if handled."""
    if tab_name in _diffs:
        reject(tab_name)      # resolves if still pending
        _teardown(tab_name)   # no-op if reject already tore down
        return True
    return False


def close_all(window_id):
    """Protocol closeAllDiffTabs, for the diffs open in window ``window_id``
    only (each window's server has its own sessions). Returns number of
    tabs closed."""
    tabs = [name for name, rec in _diffs.items() if rec["window_id"] == window_id]
    for tab_name in tabs:
        reject(tab_name)
        _teardown(tab_name)
    return len(tabs)


def close_for_client(client_id):
    """One session disconnected: tear down only its tabs, silently
    (its pending entries are already resolved by the bridge)."""
    for tab_name, rec in list(_diffs.items()):
        if rec["client_id"] == client_id:
            rec["resolved"] = True
            _teardown(tab_name)


# ---------- internals ----------


def _teardown(tab_name):
    rec = _diffs.pop(tab_name, None)
    if rec is None:
        return
    _phantom_sets.pop(rec["right_id"], None)
    for vid in (rec["left_id"], rec["right_id"]):
        view = _view_by_id(vid)
        if view is not None:
            view.set_scratch(True)
            view.close()
    window = _window_by_id(rec["window_id"])
    same_window_active = any(r["window_id"] == rec["window_id"] for r in _diffs.values())
    if window is not None and not same_window_active:
        _restore_window(window)


def _syntax_for(path):
    try:
        return sublime.find_syntax_for_file(path)
    except Exception:  # noqa: BLE001 - older builds
        return None


def _view_by_id(view_id):
    for window in sublime.windows():
        for view in window.views():
            if view.id() == view_id:
                return view
    return None


def _window_by_id(window_id):
    for window in sublime.windows():
        if window.id() == window_id:
            return window
    return None
