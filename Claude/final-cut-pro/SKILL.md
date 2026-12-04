---
name: final-cut-pro
version: 1.0.0
description: Operate Final Cut Pro (FCP) on this Mac through CommandPost's command line tool — read the open library, project, timeline clips and roles; mute, disable, enable or solo clips; turn roles on and off; press any menu item (volume, fades, roles, export…); undo; or run custom Lua against CommandPost's FCP API. Also walks the user through installing and configuring CommandPost when it is missing. Use when the user asks you to do something in Final Cut Pro, to see or change what is open in FCP, to mute or solo a track/role/clip, to adjust a mix, or mentions CommandPost or cmdpost.
---

# Operate Final Cut Pro through CommandPost

Final Cut Pro has no scripting API of its own. CommandPost (free, open source) runs inside a Lua runtime with a large FCP library (`cp.apple.finalcutpro`). It drives FCP through the macOS accessibility API. Its command line tool, `cmdpost`, lets you send Lua to it from the terminal.

Files in this skill:
- `scripts/fcp.py`: the tool. Run it with `python3 <this skill's dir>/scripts/fcp.py <command>`. In this file, `FCP` means that command.
- `reference.md`: how FCP and CommandPost behave, and the traps. Read it before you write your own Lua, and when something fails.

## Rules

1. **Run every `FCP` command outside the Claude Code sandbox.** The sandbox blocks CommandPost's message port ("can't access CommandPost message port"). Use the sandbox bypass for each call. Only `FCP doctor --offline` works inside the sandbox. If the user works with FCP often in one project folder, they can turn the sandbox off for that folder in `.claude/settings.local.json`: `{"sandbox": {"enabled": false}}`. That is their decision; offer it, do not do it.
2. **Read before you change.** Run `FCP status` first. Tell the user which library and project you will change.
3. **Do not click dialogs.** If a command reports `STOPPED:` or a dialog, tell the user what the dialog says and let them decide.
4. **Tell the user not to touch FCP while a multi-step change runs.** FCP is brought to the front for every change. Clicks or key presses by the user can go to the wrong place.
5. **Every change must be checked.** The tool checks its own changes and exits with a non-zero code when the check fails. When you write your own Lua, read the state again after the change (see `reference.md`).
6. **Undo is the user's safety net.** Changes to the project go into FCP's undo history. `FCP undo` (or Cmd+Z in FCP) reverts the last one. Role on/off and solo are view settings, not edits. They are not in the undo history; switch them back explicitly.

## Setup (first use, or when `doctor` fails)

Run `FCP doctor`. It checks each item below and prints the fix for each failure. Walk the user through only the items that fail, one at a time, and run `doctor` again after each fix.

1. **Final Cut Pro** is installed and running, with the project open in the timeline.
2. **CommandPost is installed.** Ask the user to choose one:
   - Download it from https://commandpost.io and drag it to Applications.
   - Or, with Homebrew: `brew install --cask commandpost`. Ask the user to run it as `! brew install --cask commandpost`, because it writes outside the sandbox.
3. **CommandPost is open and has Accessibility permission.** On first launch CommandPost asks for it.
   - System Settings → Privacy & Security → Accessibility → turn on CommandPost.
   - Quit and reopen CommandPost after you grant it.
   - CommandPost runs as a menu bar icon, not a Dock app.
4. **CommandPost's command line support is on.**
   - Click the CommandPost menu bar icon → Settings → Scripting → turn on "Enable Command Line Support".
   - The tool itself is in the app bundle: `/Applications/CommandPost.app/Contents/Frameworks/hs/cmdpost`. The script uses that path, so nothing has to be on the `PATH`.
5. **FCP is in English.** The menu paths in this skill and in the script are English names. If FCP runs in another language, `menu` paths must use that language's names; use `FCP menu --list <Menu>` to see them.

If `doctor` passes but commands time out, a dialog is probably open in FCP or CommandPost. Ask the user to look.

## Commands

| Command | What it does |
|---|---|
| `FCP doctor` | Check the setup (see above). |
| `FCP status` | Library, project, open dialog, playing, skimming, solo, Edit menu (last undo), clips, roles (if the Roles tab shows). |
| `FCP clips [--json]` | Timeline clips: number, name, kind, duration, lane from top. Numbers follow start time, then lane. |
| `FCP roles` | Roles and subroles, on or off. Opens the Timeline Index on the Roles tab if needed. |
| `FCP role <name> on\|off` | Turn a role on or off. This is how you mute or hide a whole "track" in FCP. |
| `FCP select <clip>...` / `select none` | Select clips by number or name. |
| `FCP disable <clip>...` | Clip → Disable: the clip is muted (audio) or hidden (video). Checked through the Clip menu. |
| `FCP enable <clip>...` | Clip → Enable. |
| `FCP solo <clip>...` / `FCP unsolo` | Only these clips play / every clip plays again. Checked through the toolbar Solo button. |
| `FCP menu "A > B > C"` | Press any menu item. It acts on the current selection, so `select` first. |
| `FCP menu --list <Menu>` | List a top-level menu's items, with disabled and checked state. Use it to find exact names. |
| `FCP undo` | Edit → Undo once, and print what was undone. |
| `FCP lua <file> [--args JSON]` | Run your own Lua with the script's helpers (see `reference.md`). Fill table `R`; it comes back as JSON. |

A clip can be given as its number from `clips`, its exact name, or part of its name. If part of a name matches more than one clip, the tool stops and lists the matches.

## Common tasks

**Mute a "track".** FCP has no tracks; it has roles. Run `FCP roles`, then `FCP role <name> off`. To bring it back: `FCP role <name> on`. If the user means one clip, use `FCP disable <clip>` instead.

**Mute one clip temporarily.** `FCP disable <clip>`; later `FCP enable <clip>`.

**Listen to one part alone.** `FCP solo <clip>...`; later `FCP unsolo`.

**Change volume.** `FCP select <clip>`, then one of:
- `FCP menu "Modify > Adjust Volume > Up (+1 dB)"` or `"… > Down (-1 dB)"`. Run it several times for bigger steps.
- `FCP menu "Modify > Adjust Volume > Silence (-∞)"` or `"… > Reset (0dB)"`.
- `"… > Absolute…"` and `"… > Relative…"` open a field in FCP; the user types the value.

**Fades.** `FCP select <clip>`, then `FCP menu "Modify > Adjust Audio Fades > Fade In"` (or `Fade Out`, `Apply Fades`, `Remove Fades`).

**Change a clip's role.** `FCP select <clip>`, then `FCP menu "Modify > Assign Audio Roles > <role>"`.

**Something the commands do not cover.** Look for a menu item first (`FCP menu --list <Menu>`). If there is none, write Lua against CommandPost's API (`reference.md`, "Writing your own Lua"). Test it on something harmless, read the state again, and tell the user how to undo it.

After a change, tell the user what changed and how to revert it. Suggest that they play the part to check it by ear or eye; the tool cannot hear or see the result.

## Keeping this skill current

Update this skill when you learn something the next session needs: a new FCP or CommandPost behaviour, a new dialog, a fix to the script, or a new task that should become a command.

1. Change `SKILL.md`, `reference.md` or the script so that they describe only the current way of working. Rewrite or delete outdated text. Do not keep "previously" notes or a changelog.
2. Keep the skill generic. Do not put project names, file names or one-off settings in it.
3. Increase `version` in the front matter: patch for wording or a small fix, minor for a new command or behaviour, major when the workflow changes.
4. Test: `FCP doctor`, `FCP status`, and the command you changed, on a change you then revert.
5. Tell the user what you changed and the new version.
