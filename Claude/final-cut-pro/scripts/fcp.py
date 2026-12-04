#!/usr/bin/env python3
"""Operate Final Cut Pro through CommandPost's command line tool (cmdpost).

Every command except `doctor --offline` talks to CommandPost, so it must run
OUTSIDE the Claude Code sandbox (the sandbox blocks CommandPost's message port).

Commands:
  doctor                 check that FCP, CommandPost and the CLI are ready
  status                 library, project, dialog, skimming, clips, roles
  clips                  list timeline clips (number, name, start, duration, lane)
  roles                  list roles and whether each one is on
  role NAME on|off       turn a role on or off (Timeline Index > Roles checkbox)
  select CLIP...         select clips by number or name ("none" clears)
  disable CLIP...        select the clips and run Clip > Disable  (mute / hide)
  enable CLIP...         select the clips and run Clip > Enable
  solo CLIP...           select the clips and toggle Clip > Solo (only they play)
  unsolo                 turn solo off
  menu "A > B > C"       press any menu item (English menu names)
  undo                   Edit > Undo, once (prints what was undone)
  lua FILE|-             run your own Lua; the prelude's helpers are available
"""
import argparse
import json
import os
import subprocess
import sys

CMDPOST = "/Applications/CommandPost.app/Contents/Frameworks/hs/cmdpost"
FCP_APP = "/Applications/Final Cut Pro.app"
CP_APP = "/Applications/CommandPost.app"

# Helpers available to every Lua body. The body fills table R; R is returned as JSON.
PRELUDE = r"""
local fcp = require("cp.apple.finalcutpro")
local ax = require("hs.axuielement")
local json = require("hs.json")
local R = {}
local function wait(sec) hs.timer.usleep(math.floor(sec * 1000000)) end

-- Menu items found by walking the real menu (fcp:selectMenu misses some items).
local function menuItem(path)
  local want, found = table.concat(path, " > "), nil
  fcp:menu():visitMenuItems(function(p, item)
    if table.concat(p, " > ") .. " > " .. tostring(item:attributeValue("AXTitle")) == want then found = item end
  end, {path[1]})
  return found
end
local function press(path)
  local item = menuItem(path)
  if not item then return "menu item not found: " .. table.concat(path, " > ") end
  if not item:attributeValue("AXEnabled") then return "menu item disabled: " .. table.concat(path, " > ") end
  item:performAction("AXPress")
  return nil
end
local function menuTitles(top)
  local out = {}
  fcp:menu():visitMenuItems(function(p, item)
    local t = item:attributeValue("AXTitle")
    if p[1] == top and t and t ~= "" then table.insert(out, {path = table.concat(p, " > ") .. " > " .. t,
      enabled = item:attributeValue("AXEnabled") == true,
      checked = (item:attributeValue("AXMenuItemMarkChar") or "") ~= ""}) end
  end, {top})
  return out
end
local function undoTitle()
  for _, m in ipairs(menuTitles("Edit")) do
    if m.path:match("^Edit > Undo") or m.path:match("^Edit > Can’t Undo") then return m.path:gsub("^Edit > ", "") end
  end
end
local function libraryName()
  local name
  fcp:menu():visitMenuItems(function(p, item)
    local t = item:attributeValue("AXTitle")
    if t then local n = t:match("^Close Library “(.*)”$"); if n then name = n end end
  end, {"File"})
  return name
end

-- Text of an open dialog or sheet, or nil when there is none.
local function texts(el, out, depth)
  if depth > 6 then return end
  for _, ch in ipairs(el:attributeValue("AXChildren") or {}) do
    local r = ch:attributeValue("AXRole")
    if r == "AXStaticText" then table.insert(out, tostring(ch:attributeValue("AXValue"))) end
    if r == "AXButton" then table.insert(out, "[" .. tostring(ch:attributeValue("AXTitle")) .. "]") end
    texts(ch, out, depth + 1)
  end
end
local function dialog()
  local app = ax.applicationElement(fcp:application())
  local fw = app:attributeValue("AXFocusedWindow")
  local sheet
  for _, w in ipairs(app:attributeValue("AXWindows") or {}) do
    for _, ch in ipairs(w:attributeValue("AXChildren") or {}) do
      if ch:attributeValue("AXRole") == "AXSheet" then sheet = ch end
    end
  end
  if fcp:isModalDialogOpen() or sheet or (fw and fw:attributeValue("AXTitle") ~= "Final Cut Pro") then
    local out = {}
    texts(sheet or fw, out, 0)
    return table.concat(out, " ")
  end
end

-- Timeline clips, sorted by start (x), then lane (y). Numbers are 1-based, in this order.
local function clips()
  local list = {}
  for _, c in ipairs(fcp.timeline.contents:clipsUI(false) or {}) do
    local f = c:attributeValue("AXFrame") or {}
    table.insert(list, {ui = c, x = f.x or 0, y = f.y or 0})
  end
  table.sort(list, function(a, b) if a.x ~= b.x then return a.x < b.x end return a.y < b.y end)
  return list
end
local function clipInfo(i, e)
  local d = tostring(e.ui:attributeValue("AXDescription") or "")
  local kind, name = d:match("^(.-):(.*)$")
  return {n = i, name = name or d, kind = kind or "", description = d,
          duration = tostring(e.ui:attributeValue("AXValue") or ""),
          selected = e.ui:attributeValue("AXSelected") == true, x = e.x, y = e.y}
end
-- Resolve "3" or a name (exact, then case-insensitive substring) to clip entries.
local function resolve(specs)
  local list, out, errs = clips(), {}, {}
  for _, s in ipairs(specs) do
    local n, hit = tonumber(s), {}
    if n then
      if list[n] then hit = {list[n]} end
    else
      for i, e in ipairs(list) do if clipInfo(i, e).name == s then table.insert(hit, e) end end
      if #hit == 0 then
        local names = {}
        for i, e in ipairs(list) do
          local info = clipInfo(i, e)
          if info.description:lower():find(s:lower(), 1, true) then table.insert(hit, e); table.insert(names, i .. ". " .. info.name) end
        end
        if #hit > 1 then
          table.insert(errs, "\"" .. s .. "\" matches several clips (" .. table.concat(names, ", ") .. "); use numbers or the exact name")
          hit = {false}
        end
      end
    end
    if #hit == 0 then table.insert(errs, "no clip matches: " .. s) end
    for _, e in ipairs(hit) do if e then table.insert(out, e) end end
  end
  return out, errs
end
local function selectedNames()
  local out = {}
  for _, c in ipairs(fcp.timeline.contents:selectedClipsUI(false) or {}) do
    table.insert(out, tostring(c:attributeValue("AXDescription")))
  end
  return out
end
-- FCP must be frontmost: otherwise the Edit menu (Undo) shows a stale, disabled state.
local function front()
  if not fcp:isFrontmost() then fcp:application():activate(); wait(0.6) end
end
local function focusTimeline()
  front()
  if not fcp.timeline.contents:isFocused() then press({"Window", "Go To", "Timeline"}); wait(0.3) end
end
-- Select exactly these clips. Off-screen clips cannot be selected: zoom to fit and retry once.
local function selectEntries(entries)
  focusTimeline()
  local uis = {}
  for _, e in ipairs(entries) do table.insert(uis, e.ui) end
  fcp.timeline.contents:selectClips(uis); wait(0.3)
  if #selectedNames() ~= #uis then
    press({"View", "Zoom to Fit"}); wait(0.5)
    local again = {}
    local list = clips()
    for _, e in ipairs(entries) do
      local d = e.ui:attributeValue("AXDescription")
      for _, f in ipairs(list) do if f.ui == e.ui or (f.x == e.x and f.y == e.y and f.ui:attributeValue("AXDescription") == d) then table.insert(again, f.ui) end end
    end
    fcp.timeline.contents:selectClips(again); wait(0.3)
  end
  return selectedNames()
end

-- Timeline toolbar toggles, found by the start of their help text (e.g. "Solo the selected").
-- Their AXValue (0/1) is the real state; menu check marks are not exposed.
local function toolbarToggle(helpPrefix)
  local found
  local function walk(el, d)
    if found or d > 8 then return end
    for _, ch in ipairs(el:attributeValue("AXChildren") or {}) do
      local h = tostring(ch:attributeValue("AXHelp") or "")
      if h:sub(1, #helpPrefix) == helpPrefix then found = ch; return end
      walk(ch, d + 1)
    end
  end
  local ui = fcp.timeline.toolbar:UI()
  if ui then walk(ui, 0) end
  return found
end
local function toolbarOn(helpPrefix)
  local t = toolbarToggle(helpPrefix)
  if t then return t:attributeValue("AXValue") == 1 end
end

-- Roles in the Timeline Index. Showing the Roles tab opens the index if needed.
local function showRoles()
  local idx = fcp.timeline.index
  if not idx:isShowing() then idx:doShow():Now(); wait(0.5) end
  if not idx.roles:isShowing() then idx.roles:doShow():Now(); wait(0.5) end
  return idx.roles:isShowing()
end
local function roleList()
  local out = {}
  for _, r in ipairs(fcp.timeline.index.roles:allRoles(true) or {}) do
    table.insert(out, {title = tostring(r.title:value()), on = r.active:checked() == true,
                       type = tostring(r:type()), subrole = r:subroleRow() == true, obj = r})
  end
  return out
end
local function plainRoles()
  local out = {}
  for _, r in ipairs(roleList()) do table.insert(out, {title = r.title, on = r.on, type = r.type, subrole = r.subrole}) end
  return out
end
local ARGS = json.decode(%s)
"""


def lua(body, args=None, timeout=20):
    """Run PRELUDE + body in CommandPost and return R as a dict."""
    if not os.path.exists(CMDPOST):
        sys.exit(f"CommandPost CLI not found at {CMDPOST}. Run `doctor`.")
    code = PRELUDE.replace("%s", json.dumps(json.dumps(args or {}), ensure_ascii=False), 1) \
        + body + "\nreturn json.encode(R)"
    try:
        r = subprocess.run([CMDPOST, "-q", "-t", str(timeout), "-c", code], capture_output=True,
                           text=True, stdin=subprocess.DEVNULL, timeout=timeout + 10)  # cmdpost hangs on an open stdin
    except subprocess.TimeoutExpired:
        sys.exit("CommandPost did not answer in time. Final Cut Pro may show a dialog; ask the user.")
    out = (r.stdout or "") + (r.stderr or "")
    if "can't access CommandPost message port" in out or "message port" in out:
        sys.exit("Cannot reach CommandPost. Is it running, with its command line tool on "
                 "(CommandPost Settings > Scripting > Enable Command Line Support)? Inside the Claude Code sandbox, run this "
                 "command outside the sandbox.")
    if "receive timeout" in out:
        sys.exit("CommandPost did not answer in time. Final Cut Pro may show a dialog; ask the user.")
    if r.returncode != 0:
        sys.exit(f"Lua error:\n{out.strip()}")
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        sys.exit(f"Unexpected answer from CommandPost:\n{out.strip()}")
    return res if isinstance(res, dict) else {}  # an empty Lua table encodes as []


def need_fcp(res):
    if not res.get("running"):
        sys.exit("Final Cut Pro is not running.")
    if res.get("dialog"):
        sys.exit(f"STOPPED: Final Cut Pro shows a dialog: {res['dialog']}\n"
                 "Tell the user what it says and let them decide. Do not click it.")


GUARD = """
R.running = fcp:isRunning()
if not R.running then return json.encode(R) end
R.dialog = dialog()
if R.dialog then return json.encode(R) end
"""


def show_clips(clips):
    if not clips:
        print("  (no clips on the timeline)")
    lanes = sorted({c["y"] for c in clips})
    for c in clips:
        sel = " [selected]" if c["selected"] else ""
        print(f"  {c['n']:>3}. {c['name']}  ({c['kind']}, duration {c['duration']}, "
              f"lane {lanes.index(c['y']) + 1} from top){sel}")


def show_roles(roles):
    for r in roles:
        indent = "      " if r["subrole"] else "  "
        print(f"{indent}[{'on ' if r['on'] else 'off'}] {r['title']} ({r['type'].lower()})")


# ---------------------------------------------------------------------------
def cmd_doctor(a):
    ok = True

    def line(good, text, fix=None):
        nonlocal ok
        ok &= good
        print(f"[{'ok' if good else '!!'}] {text}")
        if fix and not good:
            print(f"     -> {fix}")

    def version(app):
        try:
            return subprocess.run(["defaults", "read", f"{app}/Contents/Info.plist",
                                   "CFBundleShortVersionString"], capture_output=True, text=True).stdout.strip()
        except OSError:
            return "?"

    line(os.path.exists(FCP_APP), f"Final Cut Pro installed ({version(FCP_APP) if os.path.exists(FCP_APP) else '-'})",
         "Install Final Cut Pro from the Mac App Store.")
    line(os.path.exists(CP_APP), f"CommandPost installed ({version(CP_APP) if os.path.exists(CP_APP) else '-'})",
         "Install CommandPost: https://commandpost.io (or `brew install --cask commandpost`). See SKILL.md, Setup.")
    line(os.path.exists(CMDPOST), "CommandPost CLI binary present", "Reinstall CommandPost.")
    if a.offline or not ok:
        sys.exit(0 if ok else 1)
    try:
        r = subprocess.run([CMDPOST, "-q", "-t", "10", "-c",
                            'local fcp=require("cp.apple.finalcutpro"); '
                            'return require("hs.json").encode({fcp=fcp:isRunning(), '
                            'ax=hs.accessibilityState(), ver=hs.processInfo.version})'],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        out = "receive timeout"
    if "message port" in out:
        line(False, "CommandPost answers on its message port",
             "Open CommandPost, then CommandPost Settings > Scripting > turn on \"Enable Command Line Support\". "
             "If you are inside the Claude Code sandbox, run this command outside it.")
        sys.exit(1)
    if "timeout" in out:
        line(False, "CommandPost answers in time", "CommandPost is busy or a dialog is open. Check its menu bar icon.")
        sys.exit(1)
    try:
        res = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        line(False, "CommandPost answers as expected", out.strip())
        sys.exit(1)
    line(True, "CommandPost answers on its message port")
    line(bool(res.get("ax")), "CommandPost has Accessibility permission",
         "System Settings > Privacy & Security > Accessibility > turn on CommandPost, then restart CommandPost.")
    line(bool(res.get("fcp")), "Final Cut Pro is running", "Open Final Cut Pro and the project.")
    print("\nReady." if ok else "\nNot ready: fix the items marked !! and run doctor again.")
    sys.exit(0 if ok else 1)


def cmd_status(a):
    res = lua(GUARD + """
R.library = libraryName()
R.project = fcp.timeline.toolbar.title:value()
R.playing = fcp.timeline:isPlaying()
R.skimming = toolbarOn("Turn skimming on or off")
R.solo = toolbarOn("Solo the selected")
R.clips = {}
for i, e in ipairs(clips()) do table.insert(R.clips, clipInfo(i, e)) end
R.indexShowing = fcp.timeline.index:isShowing()
if R.indexShowing and fcp.timeline.index.roles:isShowing() then R.roles = plainRoles() end
R.undo = undoTitle()
""")
    if not res.get("running"):
        sys.exit("Final Cut Pro is not running.")
    print(f"Library:  {res.get('library') or '-'}")
    print(f"Project:  {res.get('project') or '- (no project open in the timeline)'}")
    print(f"Dialog:   {res.get('dialog') or 'none'}")
    if res.get("dialog"):
        return
    print(f"Playing:  {res.get('playing')}    Skimming: {res.get('skimming')}    Solo: {res.get('solo')}")
    print(f"Edit menu: {res.get('undo')}")
    print(f"Clips ({len(res.get('clips', []))}):")
    show_clips(res.get("clips", []))
    if res.get("roles"):
        print("Roles:")
        show_roles(res["roles"])
    else:
        print("Roles:    (Roles tab not showing; run `roles` to read them)")


def cmd_clips(a):
    res = lua(GUARD + """
R.clips = {}
for i, e in ipairs(clips()) do table.insert(R.clips, clipInfo(i, e)) end
""")
    need_fcp(res)
    if a.json:
        print(json.dumps(res["clips"], indent=1, ensure_ascii=False))
    else:
        show_clips(res.get("clips", []))


def cmd_roles(a):
    res = lua(GUARD + """
R.shown = showRoles()
if R.shown then R.roles = plainRoles() end
""")
    need_fcp(res)
    if not res.get("shown"):
        sys.exit("Could not show the Roles tab of the Timeline Index.")
    show_roles(res.get("roles", []))


def cmd_role(a):
    res = lua(GUARD + """
showRoles()
local want = ARGS.state == "on"
local target
for _, r in ipairs(roleList()) do if r.title:lower() == ARGS.name:lower() then target = r end end
if not target then R.error = "no role named " .. ARGS.name; R.roles = plainRoles(); return json.encode(R) end
if target.on ~= want then target.obj.active:press(); wait(0.4) end
for _, r in ipairs(roleList()) do if r.title == target.title then R.now = r.on end end
R.roles = plainRoles()
""", {"name": a.name, "state": a.state})
    need_fcp(res)
    if res.get("error"):
        print(res["error"] + ". Roles:")
        show_roles(res.get("roles", []))
        sys.exit(1)
    want = a.state == "on"
    print(f"Role {a.name}: {'on' if res.get('now') else 'off'}" + ("" if res.get("now") == want else "  <- NOT CHANGED"))
    show_roles(res.get("roles", []))
    sys.exit(0 if res.get("now") == want else 1)


SELECT = """
local entries, errs = resolve(ARGS.clips)
if #errs > 0 then R.error = table.concat(errs, "; "); return json.encode(R) end
R.selected = selectEntries(entries)
R.wanted = #entries
"""


def run_select(a, extra=""):
    if a.clips == ["none"]:
        res = lua(GUARD + "focusTimeline(); fcp.timeline.contents:selectNone(); wait(0.3); R.selected = selectedNames()")
        need_fcp(res)
        print("Selection cleared." if not res.get("selected") else f"Still selected: {res['selected']}")
        return res
    res = lua(GUARD + SELECT + extra, {"clips": a.clips})
    need_fcp(res)
    if res.get("error"):
        sys.exit(res["error"] + "\nRun `clips` to see the numbers and names.")
    if len(res.get("selected", [])) != res.get("wanted"):
        sys.exit(f"STOPPED: wanted {res.get('wanted')} clip(s), selected {res.get('selected')}. Nothing was changed.")
    print("Selected: " + ", ".join(res["selected"]))
    return res


def cmd_select(a):
    run_select(a)


def menu_action(a, label):
    """Select the clips, then press the Clip menu item for `label`."""
    extra = """
if #R.selected ~= R.wanted then return json.encode(R) end
local item = ARGS.item
if ARGS.action == "disable" and menuItem({"Clip","Enable"}) and not menuItem({"Clip","Disable"}) then R.already = true; return json.encode(R) end
if ARGS.action == "enable" and menuItem({"Clip","Disable"}) and not menuItem({"Clip","Enable"}) then R.already = true; return json.encode(R) end
R.pressError = press({"Clip", item})
wait(0.6)
R.undo = undoTitle()
R.soloOn = toolbarOn("Solo the selected")
-- Verify through the Clip menu: "Enable" is offered when the selection is disabled.
if ARGS.action == "disable" then R.verified = menuItem({"Clip","Enable"}) ~= nil end
if ARGS.action == "enable" then R.verified = menuItem({"Clip","Disable"}) ~= nil end
"""
    item = {"disable": "Disable", "enable": "Enable", "solo": "Solo"}[label]
    res = lua(GUARD + SELECT + extra, {"clips": a.clips, "action": label, "item": item})
    need_fcp(res)
    if res.get("error"):
        sys.exit(res["error"] + "\nRun `clips` to see the numbers and names.")
    if len(res.get("selected", [])) != res.get("wanted"):
        sys.exit(f"STOPPED: wanted {res.get('wanted')} clip(s), selected {res.get('selected')}. Nothing was changed.")
    print("Selected: " + ", ".join(res["selected"]))
    if res.get("already"):
        print(f"Already {label}d. Nothing changed.")
        return
    if res.get("pressError"):
        sys.exit(f"STOPPED: {res['pressError']}. Nothing was changed.")
    if label == "solo":
        print(f"Solo is now {'ON' if res.get('soloOn') else 'OFF'} (timeline toolbar Solo button). "
              "Solo is a playback setting: it does not change the project and is not in Undo.")
    elif not res.get("verified"):
        sys.exit(f"STOPPED: pressed Clip > {label.title()}, but the Clip menu does not show the new state. "
                 "Run `status` and check Final Cut Pro.")
    else:
        print(f"Done: clip(s) now {label}d.")
    if label != "solo":
        print(f"Edit menu now says: {res.get('undo')}  (`undo` or Cmd+Z in FCP reverts it)")


def cmd_menu(a):
    path = [p.strip() for p in a.path.split(">")]
    res = lua(GUARD + """
front()
R.pressError = press(ARGS.path)
wait(0.5)
R.dialogAfter = dialog()
R.undo = undoTitle()
""", {"path": path})
    need_fcp(res)
    if res.get("pressError"):
        sys.exit(res["pressError"] + "\nTip: `menu --list Clip` lists the items of a menu.")
    print(f"Pressed: {' > '.join(path)}")
    if res.get("dialogAfter"):
        print(f"A dialog opened: {res['dialogAfter']}\nTell the user; do not click it yourself.")
    print(f"Edit menu now says: {res.get('undo')}")


def cmd_menu_list(top):
    res = lua(GUARD + "R.items = menuTitles(ARGS.top)", {"top": top})
    need_fcp(res)
    for m in res.get("items", []):
        flags = ("" if m["enabled"] else "  (disabled)") + ("  [checked]" if m["checked"] else "")
        print(f"  {m['path']}{flags}")


def cmd_undo(a):
    res = lua(GUARD + """
front()
R.before = undoTitle()
if not R.before or not R.before:match("^Undo ") then R.pressError = "nothing to undo"; return json.encode(R) end
R.pressError = press({"Edit", R.before})
wait(0.5)
R.after = undoTitle()
""")
    need_fcp(res)
    if res.get("pressError"):
        sys.exit(f"Nothing to undo ({res.get('before')}).")
    print(f"Done: {res.get('before')}\nEdit menu now says: {res.get('after')}")


def cmd_unsolo(a):
    res = lua(GUARD + """
front()
local t = toolbarToggle("Solo the selected")
if not t then R.error = "Solo button not found in the timeline toolbar"; return json.encode(R) end
R.before = t:attributeValue("AXValue") == 1
if R.before then t:performAction("AXPress"); wait(0.5) end
R.after = toolbarOn("Solo the selected")
""")
    need_fcp(res)
    if res.get("error"):
        sys.exit(res["error"])
    if not res.get("before"):
        print("Solo was already off.")
    else:
        print("Solo is now " + ("ON  <- NOT CHANGED" if res.get("after") else "off: every clip plays."))


def cmd_lua(a):
    body = sys.stdin.read() if a.file == "-" else open(a.file, encoding="utf-8").read()
    res = lua(body, json.loads(a.args) if a.args else None, timeout=a.timeout)
    print(json.dumps(res, indent=1, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor"); d.add_argument("--offline", action="store_true",
                                                 help="only check files (works inside the sandbox)")
    sub.add_parser("status")
    c = sub.add_parser("clips"); c.add_argument("--json", action="store_true")
    sub.add_parser("roles")
    r = sub.add_parser("role"); r.add_argument("name"); r.add_argument("state", choices=["on", "off"])
    for name in ("select", "disable", "enable", "solo"):
        s = sub.add_parser(name); s.add_argument("clips", nargs="+", help="clip numbers or names")
    m = sub.add_parser("menu"); m.add_argument("path", nargs="?", help='e.g. "Modify > Adjust Volume > Down"')
    m.add_argument("--list", metavar="MENU", help="list the items of one top-level menu")
    sub.add_parser("unsolo")
    sub.add_parser("undo")
    l = sub.add_parser("lua"); l.add_argument("file", help="Lua file, or - for stdin")
    l.add_argument("--args", help="JSON value available in Lua as ARGS")
    l.add_argument("--timeout", type=int, default=30)
    a = p.parse_args()

    if a.cmd == "menu":
        if a.list:
            return cmd_menu_list(a.list)
        if not a.path:
            p.error("menu needs a path or --list MENU")
        return cmd_menu(a)
    if a.cmd in ("disable", "enable", "solo"):
        return menu_action(a, a.cmd)
    {"doctor": cmd_doctor, "status": cmd_status, "clips": cmd_clips, "roles": cmd_roles,
     "role": cmd_role, "select": cmd_select, "undo": cmd_undo, "unsolo": cmd_unsolo, "lua": cmd_lua}[a.cmd](a)


if __name__ == "__main__":
    main()
