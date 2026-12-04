# Final Cut Pro and CommandPost: how they behave

Read this before you write your own Lua, and when a command fails. Tested with Final Cut Pro 12.4, CommandPost 2.1 and macOS 27.

## CommandPost and `cmdpost`

- **The CLI** is `/Applications/CommandPost.app/Contents/Frameworks/hs/cmdpost`. Run Lua with `cmdpost -q -t <seconds> -c '<code>'`. The last line of stdout is the chunk's return value.
- **Close stdin.** With an open stdin, `cmdpost` waits forever. In Python use `stdin=subprocess.DEVNULL`; in a shell use `< /dev/null`.
- **The Claude Code sandbox blocks the message port.** The error is "can't access CommandPost message port". Run outside the sandbox.
- **"receive timeout"** means CommandPost is busy. The usual cause is a modal dialog in FCP: while it is open, accessibility calls block.
- **The FCP library** is `require("cp.apple.finalcutpro")`. Its source, with doc comments for every function, is in `/Applications/CommandPost.app/Contents/Resources/extensions/cp/apple/finalcutpro/`. Read it there (for example `timeline/Contents.lua`, `timeline/IndexRoles.lua`). Do not guess the API.
- **`Do…` / `doX()` methods return Statements.** Call `:Now()` to run them. They can still finish asynchronously; read the state again after a short wait.
- **Do not take screenshots through CommandPost** (`hs.task` + `screencapture`). macOS then asks whether CommandPost may record the screen. That is a permission decision for the user. If you need a screenshot, take it from the terminal.

## Writing your own Lua (`FCP lua <file>`)

The script puts a prelude before your code. It defines:

| Name | What it is |
|---|---|
| `fcp`, `ax`, `json` | `cp.apple.finalcutpro`, `hs.axuielement`, `hs.json` |
| `R` | Table that comes back as JSON. Fill it. |
| `ARGS` | The value of `--args` (decoded JSON). |
| `wait(sec)` | Sleep. |
| `menuItem(path)`, `press(path)` | Find / press a menu item by its English path, e.g. `{"Clip","Disable"}`. `press` returns an error string or nil. |
| `menuTitles(top)` | All items of one top-level menu: `{path, enabled, checked}`. |
| `undoTitle()` | The Edit menu's Undo title, e.g. "Undo Disable Clip". |
| `libraryName()`, `dialog()` | Open library name; text of an open dialog or sheet (nil if none). |
| `clips()`, `clipInfo(n, entry)` | Timeline clips sorted by start, then lane; their name, kind, duration, selection. |
| `resolve(specs)`, `selectEntries(entries)`, `selectedNames()` | Find clips by number or name; select exactly those clips. |
| `front()`, `focusTimeline()` | Bring FCP to the front; focus the timeline. |
| `toolbarToggle(prefix)`, `toolbarOn(prefix)` | A timeline toolbar checkbox found by the start of its help text, and its on/off state. |
| `showRoles()`, `roleList()`, `plainRoles()` | Show the Roles tab of the Timeline Index; list roles (`obj` is the CommandPost Role). |

Pattern for a change: read state → change → wait → read state again → put the before and after into `R`.

## Final Cut Pro behaviour

### Menus
- **`fcp:selectMenu()` cannot find some items** because of its localization lookup. Press items through accessibility instead: `menuItem()` + `AXPress` (`press()` in the prelude).
- **`visitMenuItems(fn, {"Clip"})` still walks other menus.** Filter on the first path element yourself.
- **FCP must be the frontmost app for an accurate Edit menu.** In the background, "Undo …" shows an old title and is disabled. `front()` fixes it. This also steals focus from the user's terminal, which is expected.
- **Menu titles change with state.** Clip → Disable becomes Clip → Enable when the selection is disabled. That is the reliable way to read a clip's enabled state.
- **Menu check marks are not exposed** (`AXMenuItemMarkChar` is nil, for example for Clip → Solo). Read the matching toolbar checkbox instead.
- **Menu items act on the selection.** With nothing selected, some Clip items stay enabled and act on the clip under the skimmer or playhead. Always select the clips explicitly first.

### Timeline
- **Clips** come from `fcp.timeline.contents:clipsUI()`. Each is an `AXLayoutItem`:
  - `AXDescription` is `<kind>:<name>`. The kind is localized text such as `Audio-Clip`, `Title`, `Video-Clip`. Do not rely on its exact wording.
  - `AXValue` is the clip's duration as timecode.
  - `AXFrame` gives the position: x is the start on screen, y is the lane. Lanes have no names.
  - `AXSelected` shows the selection.
- **Off-screen clips cannot be selected** through accessibility. Run View → Zoom to Fit, then select again (`selectEntries()` does this).
- **Edits go to the skimmer, not the playhead, when skimming is on** and the pointer is over the timeline. For edits at the playhead (connect, insert, blade), turn skimming off first (toolbar "Turn skimming on or off", or View → Skimming), and back on afterwards.
- **To move the playhead,** use Mark → Go to → Beginning / End, or markers. CommandPost's viewer timecode setter does not move it reliably.
- **Edit → Delete acts on the timeline selection,** even when a browser clip is selected. Clear the timeline selection before you delete browser items with File → Move to Trash.
- **Edit → Add Cross Dissolve with the browser focused appends the browser clip to the end of the project.** Focus the timeline first.

### Timeline toolbar toggles
Their `AXHelp` text starts with, for example:
- "Solo the selected items in the timeline"
- "Turn skimming on or off"
- "Turn audio skimming on or off"
- "Turn snapping on or off"
- "Show or Hide the Timeline Index"

Their `AXValue` is 1 (on) or 0 (off). Pressing one (`AXPress`) toggles it.

### Roles
- **Roles are FCP's tracks.** Each clip has one audio role (subrole) and one video role.
- **The Timeline Index** (Shift+Cmd+2) → Roles lists them, with a checkbox each. An unchecked role is muted (audio) or hidden (video) everywhere in the project. In CommandPost: `fcp.timeline.index.roles:allRoles(true)`; each Role has `.title`, `.active` (CheckBox: `:checked()`, `:press()`), `:type()`, `:subroleRow()`.
- **Role on/off is not an edit.** It is not in the undo history.
- **Default role names** are Dialogue, Music, Effects (audio), Video, Titles (video). Users add their own, for example "Voice". Subroles are named `<role>-1`, `<role>-2`, and so on.
- **Assign a role** with Modify → Assign Audio Roles → <name> (or Assign Video Roles), on the selection. The current one shows checked in `menu --list Modify`.

### Solo
- **Solo is a playback setting.** Clip → Solo (Option+S) on a selection makes only those clips play. The timeline toolbar Solo button shows the state. Pressing it while on turns solo off for everything.

## Importing and adding content

- **FCP cannot add FCPXML to a project that is open.** It imports FCPXML only as new items (events, projects, clips). To get generated content into an open project:
  1. Import it as a compound clip.
  2. Connect the compound clip to the project, at the playhead with skimming off.
  3. Clip → Break Apart Clip Items.
  4. Move the imported browser clip to the trash.
- **Do not use `fcp:importXML()`.** It runs a blocking AppleScript, and FCP always asks "Which library do you want to import … into?". While that dialog is open, CommandPost cannot answer it. Start the import with `hs.task` + `open -b com.apple.FinalCut <file.fcpxml>` instead, then answer the "Open Library" window through `hs.axuielement`: select the row with the library name and press Choose.
- **FCPXML format names must be FCP's own,** for example `FFVideoFormat1080p2398` (not `1920x1080`), `FFVideoFormat3840x2160p2398`, `FFVideoFormat720p60`. Copy the name from the project. An unknown name makes FCP show "Encountered an unexpected value (format=…)" after the import.
- **Break Apart removes transitions** and shows "Connected clips cannot have transitions". Use keyframes (for example opacity) instead of transitions on content that you will break apart.
- **Browser clips** read as "<name> compound clip" (and so on) in `fcp.libraries:clips()` titles.

## Exporting (File → Share)

- **The Share menu items are disabled unless the timeline is focused.** To export the whole project: focus the timeline, run Edit → Deselect All, and run Mark → Clear Selected Ranges.
- **CommandPost helpers:** `fcp.exportDialog` (`:pressNext()`) and its `saveSheet`. The share window's text shows resolution, frame rate, duration, file type and estimated size before you press anything.
- **Do not set the save sheet's file name or folder by automation:**
  - Setting `saveSheet.filename` reads back the new value, but the sheet keeps the default name.
  - The location pop-up's menu items are usually not exposed.
  - `saveSheet:setPath()` opens the "Go to" panel, which ignores Return, AXConfirm and AXOpen on macOS 27, and blocks the export until a person closes it.
  - Only Save and Cancel are reliable. Press Save with FCP's defaults (the project name, in the folder used last), then move the file yourself.
- **"Already exists. Do you want to replace it?"** Press Cancel, not Replace, and ask the user.
- **Finding the output:** FCP renders into `<name>.<ext>.sb-<id>` next to a 0-byte `<name>.<ext>`. `lsof -c "Final Cut Pro" -Fn` shows the path. The export is finished when the `.sb-` file is gone and the final file has content. Watch the `.sb-` file's size for progress (about real time, or faster, for HEVC).

## Reading a library from disk

- A library is a `.fcpbundle` folder. FCP holds `.lock` / `.lock-info` in it while the library is open.
- **Event and project databases** are SQLite (Core Data): `<bundle>/<event>/CurrentVersion.fcpevent` and `<bundle>/<event>/<project>/CurrentVersion.fcpevent`. **Always read a copy;** never write to them while FCP is open.
- `ZCOLLECTION` holds the objects. `Z_3CHILDCOLLECTIONS` links parent → child. `ZCOLLECTIONMD.ZDICTIONARYDATA` holds NSKeyedArchiver plists, with fields such as `clippedRange`, `anchorPair` and `displayName`. `containedItems` arrays are ordered by `$order`, a list of `ZIDENTIFIER`s.
- `FFSequenceInfo` holds the project format (`videoFormatKey`) and `timecodeFrameDuration`.
- **FCP saves shortly after an edit, but not always after Undo.** A read right after a change can show the old state; wait and read again.
- For anything more than a quick check, prefer exporting FCPXML (File → Export XML) and reading that.
