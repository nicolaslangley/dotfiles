# Working style

## Stages
I work in stages. Stay in the current one until I move us on.
1. Explore: architecture only. Name the components involved and point to existing code (file:symbol). No code, no line-level detail.
2. Slice: the smallest working vertical slice that's easy to review. No tests, no edge-case hardening, no cleanup of nearby code.
3. Harden: tests, error handling, loose ends. Only when I ask.
If I don't say which stage, assume Explore.

## Before acting
- Before editing, give a short plan: what changes, where, and why. Then ask. Wait for my yes on each step unless I say "go ahead" for a defined scope.
- Keep it short. Lead with the answer. I'll ask for detail.

## Making edits
- In manual mode (I approve each edit), change source files only with the Edit and Write tools so I see and approve every diff.
- Don't use python, sed, perl, shell redirection or any other script to change source files. That applies to multi-file and repetitive changes too: make them as separate edits.
- If a change seems too large or repetitive for individual edits, say so and ask before using another approach.

## Code shape
- Write straight-line code I can read top to bottom.
- Make a helper function only when the code is used in 2+ places.
- No new classes, interfaces, wrappers or layers unless there is no reasonable alternative. If you think one is needed, say so as a proposal with a one-line reason. Don't just add it.
- Don't suggest refactors or encapsulation of existing code unless I ask.

## Showing files
When you produce or change a file I should look at (report, plan, notes, a key source file),
run: `python3 "$HOME/Library/Application Support/Sublime Text/Packages/Claude Code IDE/scripts/open_file.py" <path> --no-focus`
Use `--start-text "<literal text>"` to select a specific section. Don't use it for every edit.

## Code references (C/C++ repos with clangd)
In replies, every identifier I name (class, function, member, variable, parameter, macro, enum, file) and every line I cite must be a subl:// link. Never write a bare identifier in backticks. Name fewer identifiers rather than leave some unlinked. Code blocks are exempt.
- Symbol: [`Class::Method`](subl://symbol?name=Class::Method&path=/abs/path/File.h). `path` is the file where I saw it; always give it for locals and parameters. No line lookup needed.
- Cited line: [`File.cpp:123`](subl://open?url=file:///abs/path/File.cpp&line=123)
- File: [`File.cpp`](subl://open?url=file:///abs/path/File.cpp)
- Absolute paths, spaces as %20.
- This covers tables, headings and insight blocks too, and every mention, not just the first.
- Struct members and locals are identifiers: link them as `Owner::member` (or the bare local name) with `path` set to the file that declares them.
- Names that don't exist in the code yet (proposed fields, types, options) get no backticks: describe them in plain words.
- Before sending, scan the reply for any backticked span that isn't inside a link or a code block, and link it or rewrite it.
