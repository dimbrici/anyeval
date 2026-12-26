# Add undo/redo to the editor core

Add undo/redo to `texted.editor.Editor`. Standard library only; keep the existing API and behaviour.

## API

- `Editor(text="", max_history=100)` — `max_history` is the maximum number of undo steps kept.
- `undo() -> bool`, `redo() -> bool`: return `True` if something was undone/redone, `False` if there was nothing to do (and change nothing).
- `undo_depth` / `redo_depth` (read-only properties): number of steps currently available to undo / redo.

## Semantics

Every operation that **changes the text** (`insert`, `backspace`, `delete`, `replace`) is recorded as an undo step. `move_cursor` is not an undoable step.

- **Undo** restores the text and the cursor to what they were just before the step. **Redo** re-applies the step, restoring the text and the cursor to what they were right after it.
- **No-ops are not recorded**: `insert("")`, `backspace`/`delete` that remove nothing (e.g. `backspace()` at position 0), and a `replace` that leaves the text unchanged (it still sets the cursor as before, but is not a step and does **not** clear the redo history).
- **Redo invalidation**: any recorded edit clears the redo history (including an edit that merges into the previous typing step, see below).
- **Typing groups**: consecutive single-character `insert` calls are merged into one undo step when the new character is inserted exactly where the previous step's insertion ended (i.e. at the cursor, and the previous step is a typing group whose end is that cursor position), and the character is not `"\n"`. Details:
  - Multi-character inserts (pastes) are always their own step and never merge with anything, before or after.
  - A `"\n"` insert is always its own step and never merges with anything, before or after.
  - `backspace`, `delete`, `replace` are always their own steps and end any typing group.
  - Calling `move_cursor` ends the typing group, even if the cursor is moved to the position it is already at.
  - `undo()` and `redo()` end the typing group too (typing after an undo starts a new step).
  - Undoing a merged group undoes all its characters at once and puts the cursor where it was before the first one; redoing puts it after the last one.
- **History limit**: at most `max_history` undo steps are kept; when a new step would exceed this, the oldest step is dropped (a merged typing group counts as one step, merging into an existing group never drops anything). `max_history=0` disables undo entirely (`undo()` is always `False`, `undo_depth` is 0). The redo history never exceeds the limit either.
- **Bulk replace**: `texted.search.replace_all(editor, ...)` must be a **single** undo step no matter how many matches it replaces (and zero matches records nothing). Undoing it restores the original text and the cursor from before the call; redoing re-applies it with the cursor where the call originally left it. `replace_all` keeps returning the number of replacements.
