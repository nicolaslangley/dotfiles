"""Open a C/C++ symbol by name in Sublime Text, resolved through the running clangd (LSP-clangd) session.

Driven by subl://symbol?name=<Symbol>[&path=/abs/file][&line=N] links (see install-subl-url-handler.sh):
    subl --command 'clangd_goto_symbol {"url": "subl://symbol?name=Renderer::Present&path=/abs/Renderer.cpp"}'

Works in any project where LSP-clangd is running (a compile_commands.json or .clangd at the root).

Resolution order:
  1. clangd workspace/symbol on the qualified name; ranked by exact leaf name, matching scope and
     closeness to the hint path. One best match opens directly, ties open a quick panel.
  2. Text search inside the hint file (locals, parameters, macros clangd does not index).
  3. Sublime's own symbol index.
"""
from __future__ import annotations

import os
import re
import urllib.parse

import sublime
import sublime_plugin

try:
    from LSP.plugin.core.protocol import Request
    from LSP.plugin.core.registry import windows as lsp_windows
    from LSP.plugin.core.url import parse_uri
except ImportError:  # LSP not installed: fall back to text search only
    Request = None
    lsp_windows = None
    parse_uri = None

POLL_MS = 300
MAX_SESSION_POLLS = 40  # ~12 s for clangd to start
MAX_LOAD_POLLS = 50

# workspace/symbol SymbolKind values that define something, preferred over e.g. variables.
TYPE_KINDS = {5, 10, 11, 23, 26}  # Class, Enum, Interface, Struct, TypeParameter
FUNCTION_KINDS = {6, 9, 12}  # Method, Constructor, Function


LOG_PATH = os.path.expanduser("~/Library/Logs/clangd_goto_symbol.log")


def _log(msg: str) -> None:
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1 << 20:
            os.remove(LOG_PATH)
        with open(LOG_PATH, "a") as f:
            f.write(msg + "\n")
    except OSError:
        pass


def _status(msg: str) -> None:
    _log(msg)
    sublime.status_message(msg)


def _split_symbol(name: str) -> tuple[str, str]:
    """'ns::Class::Method(int)' -> ('ns::Class', 'Method')."""
    name = name.strip().strip("`")
    name = re.sub(r"\(.*\)\s*(const)?\s*$", "", name)  # drop parameter list
    name = re.sub(r"<[^<>]*>", "", name)  # drop simple template args
    name = name.replace("->", "::").replace(".", "::")
    parts = [p for p in name.split("::") if p]
    if not parts:
        return "", ""
    return "::".join(parts[:-1]), parts[-1]


_last_root = ""


def _window_for(path: str) -> sublime.Window | None:
    best, best_len = None, -1
    for w in sublime.windows():
        for folder in w.folders():
            folder = folder.rstrip("/")
            if (path == folder or path.startswith(folder + "/")) and len(folder) > best_len:
                best, best_len = w, len(folder)
    return best


def _pick_window(path: str, root: str) -> sublime.Window:
    """The window whose folder holds path, else root, else the last root used, else the active window."""
    global _last_root
    for candidate in (path, root, _last_root):
        if candidate:
            window = _window_for(candidate)
            if window:
                folder = max((f for f in window.folders() if candidate.startswith(f.rstrip("/"))), key=len)
                _last_root = folder.rstrip("/")
                return window
    window = sublime.active_window()
    if root and window and not _window_for(root):
        window.run_command("new_window")
        window = sublime.active_window()
        window.set_project_data({"folders": [{"path": root}]})
        _last_root = root
    return window


def _clangd_sessions(window: sublime.Window) -> list:
    if not lsp_windows:
        return []
    manager = lsp_windows.lookup(window)
    if not manager:
        return []
    return [
        s for s in manager.get_sessions()
        if "clangd" in s.config.name and s.has_capability("workspaceSymbolProvider")
    ]


def _location_path(location: dict) -> str:
    uri = location.get("uri", "")
    if parse_uri:
        try:
            return parse_uri(uri)[1]
        except Exception:
            pass
    return urllib.parse.unquote(uri[len("file://"):]) if uri.startswith("file://") else uri


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0].lower()


class ClangdGotoSymbolCommand(sublime_plugin.ApplicationCommand):
    def run(self, url: str = "", name: str = "", path: str = "", root: str = "", line: int = 0) -> None:
        if url:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            name = query.get("name", [name])[0]
            path = query.get("path", [path])[0]
            root = query.get("root", [root])[0]
            line = int(query.get("line", [line])[0] or 0)
        if path.startswith("file://"):
            path = path[len("file://"):]
        if not name:
            _status("no symbol name given")
            return
        _log("request name=%r path=%r root=%r line=%r" % (name, path, root, line))
        window = _pick_window(path, root.rstrip("/"))
        if hasattr(window, "bring_to_front"):
            window.bring_to_front()
        _Resolver(window, name, path, line).start()


class _Resolver:
    def __init__(self, window: sublime.Window, name: str, path: str, line: int) -> None:
        self.window = window
        self.name = name
        self.path = path if path and os.path.isfile(path) else ""
        self.line = line
        self.scope, self.leaf = _split_symbol(name)
        self.polls = 0

    def start(self) -> None:
        if not self.leaf:
            _status("cannot parse symbol '%s'" % self.name)
            return
        if not lsp_windows:
            self._fallback()
            return
        if not _clangd_sessions(self.window):
            # clangd attaches when a C++ file is open: open the hint file to start it.
            if self.path:
                self.window.open_file(self.path)
            elif not any(v.match_selector(0, "source.c++ | source.c | source.objc++") for v in self.window.views()):
                self._fallback()
                return
        self._wait_for_session()

    def _wait_for_session(self) -> None:
        sessions = _clangd_sessions(self.window)
        if sessions:
            self.session = sessions[0]
            query = (self.scope + "::" if self.scope else "") + self.leaf
            self.session.send_request(
                Request.workspaceSymbol({"query": query}), self._on_symbols, lambda _err: self._fallback())
            return
        self.polls += 1
        if self.polls > MAX_SESSION_POLLS:
            _status("clangd not running, searching text")
            self._fallback()
            return
        sublime.set_timeout(self._wait_for_session, POLL_MS)

    def _score(self, item: dict) -> int:
        if item.get("name") != self.leaf:
            return -1
        score = 100
        container = item.get("containerName") or ""
        if self.scope:
            if container == self.scope:
                score += 60
            elif container.endswith("::" + self.scope) or self.scope.endswith("::" + container):
                score += 40
            elif self.scope.split("::")[-1] in container.split("::"):
                score += 20
            else:
                score -= 50
        kind = item.get("kind")
        if kind in TYPE_KINDS:
            score += 8
        elif kind in FUNCTION_KINDS:
            score += 5
        if not self.scope and not container:
            score += 3  # unqualified name: prefer the global symbol over same-named members
        if self.path:
            target = _location_path(item.get("location", {}))
            if target == self.path:
                score += 30
            elif _stem(target) == _stem(self.path):
                score += 25
            elif os.path.dirname(target) == os.path.dirname(self.path):
                score += 10
        return score

    def _on_symbols(self, response) -> None:
        items = response if isinstance(response, list) else []
        _log("clangd returned %d symbols for %r" % (len(items), self.name))
        scored = sorted(((self._score(i), i) for i in items), key=lambda p: -p[0])
        scored = [(s, i) for s, i in scored if s >= 0]
        if not scored:
            sublime.set_timeout(self._fallback, 0)
            return
        top = scored[0][0]
        best = [i for s, i in scored if s == top]
        if len(best) == 1:
            self._open(best[0]["location"])
            return
        sublime.set_timeout(lambda: self._choose(best), 0)

    def _open(self, location: dict) -> None:
        _log("open %s %s" % (_location_path(location), location.get("range", {}).get("start")))
        if "range" not in location:
            sublime.set_timeout(lambda: self.window.open_file(_location_path(location)), 0)
            return
        sublime.set_timeout_async(
            lambda: self.session.open_location_async(location, sublime.NewFileFlags.ENCODED_POSITION))

    def _choose(self, items: list) -> None:
        def label(item: dict) -> sublime.QuickPanelItem:
            loc = item["location"]
            path = _location_path(loc)
            row = loc.get("range", {}).get("start", {}).get("line", 0) + 1
            container = item.get("containerName") or ""
            return sublime.QuickPanelItem(
                (container + "::" if container else "") + item["name"], "%s:%d" % (path, row))

        self.window.show_quick_panel(
            [label(i) for i in items], lambda idx: idx >= 0 and self._open(items[idx]["location"]))

    # --- fallbacks -------------------------------------------------------------------------------

    def _fallback(self) -> None:
        _log("fallback for %r (path=%r)" % (self.name, self.path))
        if self.path:
            view = self.window.open_file(self.path)
            self._search_when_loaded(view, 0)
            return
        if self.window.lookup_symbol_in_index(self.leaf):
            self.window.run_command("goto_definition", {"symbol": self.leaf})
        else:
            _status("symbol '%s' not found" % self.name)

    def _search_when_loaded(self, view: sublime.View, polls: int) -> None:
        if view.is_loading() and polls < MAX_LOAD_POLLS:
            sublime.set_timeout(lambda: self._search_when_loaded(view, polls + 1), 100)
            return
        leaf = re.escape(self.leaf)
        scope = re.escape(self.scope.split("::")[-1]) if self.scope else ""
        patterns = []
        if scope:
            patterns.append(r"\b%s\s*::\s*%s\b" % (scope, leaf))
        patterns += [
            r"\b(class|struct|union|enum(\s+class)?|namespace|typedef|using)\s+%s\b" % leaf,
            r"#\s*define\s+%s\b" % leaf,
            r"^[ \t]*[\w:<>,&*\s]+[\s&*]%s\s*(=[^=]|;|\[|\{|\(.*\)\s*(const\s*)?(override\s*)?\{?\s*$)" % leaf,
            r"\b%s\b" % leaf,
        ]
        if self.line > 0:
            start = view.text_point(self.line - 1, 0)
            hit = view.find(r"\b%s\b" % leaf, start)
            if hit and view.rowcol(hit.a)[0] <= self.line + 5:
                self._show(view, hit)
                return
        for pattern in patterns:
            hit = view.find(pattern, 0)
            if hit and hit.a >= 0:
                leaf_hit = view.find(r"\b%s\b" % leaf, hit.a)
                self._show(view, leaf_hit if leaf_hit and leaf_hit.a >= 0 else hit)
                return
        _status("'%s' not found in %s" % (self.name, os.path.basename(self.path)))

    def _show(self, view: sublime.View, region: sublime.Region) -> None:
        self.window.focus_view(view)
        view.sel().clear()
        view.sel().add(sublime.Region(region.a, region.b))
        view.show_at_center(region.a)
