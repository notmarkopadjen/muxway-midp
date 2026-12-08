#!/usr/bin/env python3
"""Runs the end-to-end suite and writes the run directory:
summary.md, results.xml (JUnit), report/index.html, logs/, screens/.

    tests/e2e/run.py [-j N] <run directory> <muxway binary> [test id ...]

With -j N above 1 the emulator tests are shared out among N workers, each
with an X display, emulators, hubs and tmux servers of its own, in shares of
about equal time by what the tests took in the last run; the run directory
and its report are one, as for a run in one process.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import xml.sax.saxutils as sax
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402
from harness import GRID, HOST, PANES_MENU_PLUS, Core, Failure, Phone, Relay, check, wait_for  # noqa: E402

TESTS = []


def test(tid, title, kind, profiles=("midp1", "midp2")):
    """profiles: a build, or (build, device) to run that same build on another screen."""
    def register(fn):
        TESTS.append({"id": tid, "title": title, "kind": kind, "profiles": profiles, "fn": fn})
        return fn
    return register


class Run:
    def __init__(self, out, binary, display=True):
        self.out = Path(out)
        self.binary = binary
        self.tmp = tempfile.mkdtemp(prefix="mxw-midp-")
        os.chmod(self.tmp, 0o700)
        self.secrets = []
        self.shots = {}
        self.cleanups = []
        # The device a test runs on, set by main() for the runs that ask for one; None is the default phone.
        self.device = None
        self.xvfb = None
        if display:
            # A display no other X server holds: workers of one run start together.
            n = 90 + os.getpid() % 900
            while Path(f"/tmp/.X{n}-lock").exists() or Path(f"/tmp/.X11-unix/X{n}").exists():
                n += 1
            self.display = f":{n}"
            # Wide enough for the widest device's window (the e90 skin is 820x696), which the
            # smaller phones do not notice: every screenshot is cropped and every click is window-relative.
            self.xvfb = subprocess.Popen(["Xvfb", self.display, "-screen", "0", "1400x900x24", "-nolisten", "tcp"],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1)

    def logs(self, test):
        p = self.out / "logs" / test
        p.mkdir(parents=True, exist_ok=True)
        return p

    def screens(self, test, profile):
        p = self.out / "screens" / test / profile
        p.mkdir(parents=True, exist_ok=True)
        return p

    def add_shot(self, test, profile, path):
        self.shots.setdefault((test, profile), []).append(path)

    def close(self):
        if self.xvfb:
            self.xvfb.terminate()
        shutil.rmtree(self.tmp, ignore_errors=True)


def setup(run, name, profile, mode="normal", expose="--write", read=f"{HOST}/*", write=f"{HOST}/*",
          props=None, revoke=False, before=None, says_claude=False, inbox=False, files=None, preview=False,
          sessions=False, close=False, flags=None, home=False, starters=()):
    """flags: the hosts' flags column the relay writes, set before the phone's first read."""
    logs = run.logs(name)
    core = Core(run, run.binary, logs).start(expose=expose, inbox=inbox, preview=preview, sessions=sessions, close=close,
                                            home=home, starters=starters)
    run.cleanups.append(core.close)
    tok = core.token(read=read, write=write)
    if revoke:
        core.revoke_all()
    relay = Relay(core.url, logs, mode)
    relay.says_claude = says_claude
    if flags:
        relay.hosts_flags = {HOST: flags}
    run.cleanups.append(relay.close)
    if before:
        before(core)  # the tmux side a test wants in place before the phone looks
    all_props = {"Muxway-Server": relay.url, "Muxway-Token": tok}
    all_props.update(props or {})
    phone = Phone(run, name, profile, all_props, files=files)
    run.cleanups.append(phone.close)
    return core, relay, phone, tok


def open_pane(phone):
    phone.expect(r"^Panes: .*test-pane \(bash\)", "pane list")
    phone.shot("panes")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "pane content")
    time.sleep(1)
    phone.shot("pane")


def echo_query(profile):
    """The query an input that asks for the screen carries: the read's own."""
    return r"\?read=1&lines=" + ("40" if profile == "midp1" else "120") + r"&width=400" + (r"&charset=latin1" if profile == "midp1" else "") + "$"


def pane_reads(relay, since=0):
    """The reads of a pane since the n-th request."""
    return [r["path"] for r in relay.requests[since:] if r["method"] == "GET" and r["path"].startswith(f"/v1/panes/{HOST}/")]


def inputs(relay, since=0):
    """The inputs posted since the n-th request."""
    return [r["path"] for r in relay.requests[since:] if r["method"] == "POST" and "/input" in r["path"]]


def dismiss(phone):
    """Dismisses the alert on screen and waits until the screen behind it is back.

    The 2.0 build traces an alert once it is on screen and again when it has gone: the emulator
    switches screens on a thread of its own, so a click sent on the alert's call alone landed on the
    screen the alert was about to cover (Refresh on the pane list, or worse), and a menu opened right
    after the click on the alert lost its pick; both happened on a loaded machine (CI beside another
    job), and the first in every run, since the emulator shows an alert at once but the screen asked
    for just before it in its turn, on top of the alert. The 1.0 build has no room for the fix or
    the thread that watches the alert: there the screen behind the alert is given a moment."""
    if phone.profile == "midp1":
        phone.click("right")
        time.sleep(1.5)
        return
    lines = phone.trace()
    alerts = [i for i, l in enumerate(lines) if l.startswith("Alert: ")]
    check(alerts, "dismiss without an alert on the trace")
    n = alerts[-1]
    phone.click("right")
    phone.expect("^Alert gone: " + re.escape(lines[n][7:]) + "$", "the alert gone", after=n)


# --- security ---------------------------------------------------------------------

@test("S01", "Revoked token: Token refused, back to Settings, token cleared", "e2e-security")
def s01(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, revoke=True)
    phone.expect(r"^Alert: Token refused", "refusal")
    phone.shot("refused")
    dismiss(phone)
    phone.shot("settings")
    check(all(tok not in line for line in phone.trace()), "token shown on screen")


@test("S02", "The token never travels in a URL", "e2e-security")
def s02(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    check(relay.requests, "no requests reached the relay")
    for r in relay.requests:
        check(tok not in r["path"], f"token in URL {r['path'][:40]}")
        check(r["headers"].get("X-Muxway-Token") == tok, "token not in X-Muxway-Token")
        check("Authorization" not in r["headers"], "app sent Authorization, which WAP stacks rewrite")


@test("S03", "The token never reaches the screen, Settings shows it empty", "e2e-security")
def s03(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    phone.expect(r"^Panes: ", "pane list")
    phone.pick_list("Settings")
    phone.expect(r"^Settings: ", "settings")
    phone.shot("settings")
    check(all(tok not in line and tok[4:20] not in line for line in phone.trace()), "token shown on screen")


@test("S04", "Read-only pane: no Reply; a relay that lies about it gets Read only", "e2e-security")
def s04(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, expose=None, mode="lie-writable")
    phone.expect("^" + phone.lp + r"\* ", "the lying relay's list")
    before = core.pane()
    phone.click("select")
    phone.expect(r"^View .*writable", "view")
    phone.expect(r"^work/0\.0: ", "content")
    phone.click("right")  # Reply, offered because the relay lied
    phone.type("echo nope")
    phone.shot("typed")
    phone.click("right")  # Send
    phone.expect(r"^Alert: Read only", "hub's refusal shown")
    phone.shot("read-only")
    check(core.pane() == before, "pane changed")
    # A fresh start against an honest relay: no star, a read-only view.
    relay.mode = "normal"
    phone.close()
    phone = Phone(run, name, profile, {"Muxway-Server": relay.url, "Muxway-Token": tok})
    run.cleanups.append(phone.close)
    phone.expect("^" + phone.lp + r"  ", "honest list without a star")
    time.sleep(1)
    phone.click("select")
    phone.expect(r"^View .* read-only", "read-only view")
    phone.shot("read-only-view")


@test("S05", "Hostile server: 1 MiB answer, invalid UTF-8, control characters", "e2e-security",
      profiles=("midp1", "midp2", ("midp2", "e90")))
def s05(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="big")
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: x", "capped content")
    shown = [l for l in phone.trace() if l.startswith("work/0.0: ")][-1]
    check(len(shown) <= 32 * 1024 + 20, f"showed {len(shown)} characters of a 1 MiB answer")
    phone.shot("big")
    relay.mode = "garbage"
    phone.pick("Refresh")
    phone.expect(r"^work/0\.0: ok ", "garbage content")
    shown = [l for l in phone.trace() if l.startswith("work/0.0: ok")][-1]
    check(not re.search(r"[\x00-\x08\x0b-\x1f\x7f]", shown), f"control characters shown: {shown!r}")
    phone.shot("garbage")
    relay.mode = "normal"
    phone.pick("Refresh")
    phone.expect(r"^work/0\.0: \$", "back to normal")
    check("Exception" not in open(phone.out, errors="replace").read(), "the app threw")


@test("S08", "A relay that lies about the charset: decoded as UTF-8, the app stays up", "e2e-security")
def s08(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="charset-hostile")
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: .*Claude Code", "content")
    for i in range(4):
        if i:
            n = len(phone.trace())
            phone.pick("Refresh")  # the next lie
            rows = phone.rows_after(n, f"lie {i} drawn")
        else:
            rows = phone.rows_after(0, "drawn")
        check(any(r.startswith(("\u276f fix the typo", "> fix the typo")) for r in rows), f"lie {i}: not decoded: {rows}")
    check(not any("Exception" in line or "Error" in line for line in phone.trace()), "the app failed")
    phone.shot("lied-to")


@test("S09", "A relay that forges pane titles: the mark follows the mode column, long titles are cut", "e2e-security",
      profiles=("midp1", "midp2", ("midp2", "e90")))
def s09(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-title")
    phone.expect(r"^Panes: ", "pane list")
    labels = panes_shown(phone)
    check(len(labels) == 2, f"{len(labels)} entries, expected 2: {labels}")
    # The title's own "* " is dropped as decoration; the mark stays the hub's read-only blank.
    check(labels[0].startswith("  " + HOST + "/work/0.0 claude"), f"a star in the title was taken for the mark: {labels[0]!r}")
    check(labels[1].startswith("* xxxx") and len(labels[1]) <= 66, f"the long title was not cut: {labels[1]!r}")
    phone.shot("forged")


@test("S10", "A relay that says a shell runs claude: the lens applied by program hides nothing of a shell", "e2e-security")
def s10(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, says_claude=True)
    phone.expect(r"^Panes: .*\(claude\)" if profile == "midp1" else r"^Panes: .*Claude \u00b7 test-pane", "list says claude")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    rows = phone.rows_after(0, "drawn")
    check(rows[-1].startswith("$"), f"the shell's prompt is not the last row: {rows}")
    phone.shot("shell-as-claude")


@test("S06", "Hostile Claude-like screen: 400-column and a thousand rules, control characters, a lying footer",
      "e2e-security")
def s06(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="claude-hostile")
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: transcript row 0", "content")
    rows = phone.rows_after(0, "drawn")
    # The relay skips the hub, so the escape sequences lose only their ESC here.
    check(any(r.startswith("\u276f box ") for r in rows[-2:]), f"box not pinned: {rows[-2:]}")
    check(not any("fake footer" in r for r in rows), "the footer was shown without asking")
    check(not rows[-1].startswith("\u2500"), f"a rule on the last row: {rows[-1]}")
    phone.shot("hostile")
    n = len(phone.trace())
    phone.click("star")
    rows = phone.rows_after(n, "revealed")
    check(any("fake footer" in r for r in rows), f"* did not reveal the footer: {rows}")
    phone.shot("revealed")
    check("Exception" not in open(phone.out, errors="replace").read(), "the app threw")


@test("S07", "Read-only pane: keypad 5 and 0 open nothing and send nothing", "e2e-security")
def s07(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, expose=None)
    phone.expect("^" + phone.lp + r"  ", "list without a star")
    phone.click("select")
    phone.expect(r"^View .* read-only", "read-only view")
    phone.expect(r"^work/0\.0: ", "content")
    phone.click("k5")
    phone.click("k0")
    time.sleep(1)
    phone.shot("after-5-and-0")
    check(not any(l in ("Reply", "Keys") for l in phone.trace()), "Reply or Keys opened on a read-only pane")
    check(not any(r["method"] == "POST" for r in relay.requests), "a key reached the relay")


# --- features ----------------------------------------------------------------------

@test("F07", "List, open, read: unwrapped rows asked for, wrapped to the whole screen", "e2e-ui",
      profiles=("midp1", "midp2", ("midp2", "e90")))
def f07(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    widths = [int(m.group(1)) for r in relay.requests for m in [re.search(r"[?&]width=(\d+)", r["path"])] if m]
    check(widths and widths[0] == 400, f"asked for width {widths[:1]}, expected 400 (rows as they are)")
    rows = phone.rows_after(0, "drawn")
    cols = max(len(r) for r in rows)
    hi, rlo, rhi = GRID[phone.device]
    check(rlo <= len(rows) <= rhi, f"{len(rows)} rows on {phone.device}, expected {rlo} to {rhi}")
    check(cols <= hi, f"a row of {cols} characters on {phone.device}, more than fit")
    check(rows[-1].startswith("$"), f"the prompt is not on the last row: {rows[-1]!r}")
    phone.expect(r"^View " + HOST + r"/work/0\.0 writable", "writable view")


@test("F53", "The grid is measured from the screen: the trace says it and the overlay's foot shows it",
      "e2e-ui", profiles=("midp2", ("midp2", "e90")))
def f53(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    drawn = phone.rows_after(0, "drawn")
    traced = [l for l in phone.trace() if l.startswith("Grid: ")]
    check(traced, "the view measured no grid")
    m = re.match(r"Grid: (\d+)x(\d+) in (\d+)x(\d+)$", traced[-1])
    check(m, f"the grid is unreadable: {traced[-1]!r}")
    cols, rows, w, h = (int(x) for x in m.groups())
    hi, rlo, rhi = GRID[phone.device]
    check(rlo <= rows <= rhi, f"{rows} rows measured on {phone.device}, expected {rlo} to {rhi}")
    check(8 <= cols <= hi, f"{cols} columns measured on {phone.device}, expected 8 to {hi}")
    check(rows == len(drawn), f"measured {rows} rows but drew {len(drawn)}")
    check(max(len(r) for r in drawn) <= cols, f"a drawn row is wider than the {cols} columns measured")
    # A handset has no console to read a trace from, so the foot of the overlay carries the same
    # grid; the screenshot is what says it is there, since the foot is not traced.
    phone.click("pound")
    phone.expect(r"^Info on", "overlay")
    time.sleep(1)
    phone.shot("overlay-grid")
    said = [l for l in phone.trace() if l.startswith("work/0.0: ")]
    print(f"    grid on {phone.device}: {cols}x{rows} in {w}x{h}, "
          f"{len(said[-1]) - 10 if said else 0} characters in the last pane read", flush=True)

@test("F08", "Reply: text and Enter reach the pane", "e2e-ui")
def f08(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    phone.click("right")  # Reply
    # No character twice in a row: the emulator drops the second one.
    phone.type("echo hi-$(expr 40 + 2)")
    phone.shot("typed")
    m = len(relay.requests)
    phone.click("right")  # Send
    wait_for("echo output", lambda: "hi-42" in core.pane())
    phone.expect(r"^work/0\.0: .*hi-42", "the pane shows the output")
    phone.shot("output")
    # The screen came with the Enter's answer: the text posted plain, the Enter with the read's query, no read.
    time.sleep(1.5)
    sent = inputs(relay, m)
    check(len(sent) == 2 and sent[0].endswith("/input") and re.search(echo_query(profile), sent[1]), f"posted: {sent}")
    check(not pane_reads(relay, m), f"the pane was read after the input: {pane_reads(relay, m)}")
    log = (run.out / "logs" / name / "relay.log").read_text().rsplit("input?read=1", 1)[1].split("\n")
    check(len(log) > 1 and " -> 200 " in log[1], f"the Enter was not answered with the screen: {log[1:2]}")


@test("F09", "Keys: Ctrl-C stops a running command", "e2e-ui")
def f09(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    core.tmux_cmd("send-keys", "-t", "work:0.0", "-l", "sleep 100")
    core.tmux_cmd("send-keys", "-t", "work:0.0", "Enter")
    wait_for("sleep running", lambda: core.command() == "sleep")
    open_pane(phone)
    phone.pick("Keys")
    phone.shot("keys")
    phone.key("Down")  # Ctrl-C is second
    n, m = len(phone.trace()), len(relay.requests)
    phone.click("select")
    wait_for("sleep interrupted", lambda: core.command() == "bash")
    phone.expect(r"^work/0\.0: ", "the screen from the key's answer", after=n)
    phone.shot("interrupted")
    time.sleep(1.5)
    sent = inputs(relay, m)
    check(len(sent) == 1 and re.search(echo_query(profile), sent[0]), f"posted: {sent}")
    check(not pane_reads(relay, m), f"the pane was read after the key: {pane_reads(relay, m)}")


@test("F10", "Auto refresh: unchanged pane answered 304", "e2e")
def f10(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, props={"Muxway-Refresh": "2"})
    open_pane(phone)
    phone.pick("Auto")
    phone.expect(r"^Alert: Auto refresh every 2 s", "auto on")
    dismiss(phone)
    time.sleep(7)
    conditional = [r for r in relay.requests if r["headers"].get("If-None-Match")]
    check(len(conditional) >= 2, f"{len(conditional)} conditional reads in 7 s")
    check(" -> 304 " in (run.out / "logs" / name / "relay.log").read_text(), "no 304 answers")


@test("F11", "Host offline and hub down are reported; the app recovers", "e2e-ui")
def f11(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    core.stop("agent")
    wait_for("host offline", lambda: f"{HOST}\toffline" in core.cli("hub", "agents", "--dir", str(core.dir / "hub")))
    phone.pick("Refresh")
    phone.expect(r"^Alert: Host offline", "offline")
    phone.shot("offline")
    dismiss(phone)
    core.start_agent()
    n = len(phone.trace())
    phone.pick("Refresh")
    wait_for("content again", lambda: any(l.startswith("work/0.0: ") for l in phone.trace()[n:]), 25)
    phone.shot("recovered")
    relay.close()
    phone.pick("Refresh")
    phone.expect(r"^Alert: No connection", "relay gone")
    phone.shot("no-connection")


CHROME = ("shift+tab", "Update installed", "Crunched for")  # each short enough to survive wrapping


@test("F14", "Claude Code lens: rules, summary, notice and footer hidden, the typed box stays at the bottom while scrolling, * shows all",
      "e2e-ui")
def f14(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="claude")
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: .*Claude Code", "content")
    rows = phone.rows_after(0, "drawn")
    # The small build asks for Latin-1, so the hub (here the relay) spells the prompt as >.
    box = [i for i, r in enumerate(rows) if r.startswith(("\u276f fix the typo", "> fix the typo"))]
    check(box and box[0] >= len(rows) - 2, f"input box not at the bottom: {rows}")
    # The rule carries the session name, which is why it is looked for; the banner's path row
    # carries it too and is not a rule, and a screen tall enough to hold the banner shows it.
    check(not any("\u2500" in r or "----" in r or ("demo" in r and "/home/" not in r) for r in rows),
          f"a rule is shown: {rows}")
    check(not any(c in r for r in rows for c in CHROME), f"chrome shown: {rows}")
    check(rows[box[0] - 1].strip(), f"blank row above the box: {rows}")
    time.sleep(1)
    phone.shot("claude")
    n = len(phone.trace())
    phone.click("k2")
    phone.click("k2")
    scrolled = phone.rows_after(n, "scrolled")
    check(scrolled[:box[0]] != rows[:box[0]], "2 did not scroll")
    check(scrolled[box[0]] == rows[box[0]], f"the box moved while scrolling: {scrolled}")
    phone.shot("scrolled")
    # * shows the chrome in place, footer last, no rule.
    n = len(phone.trace())
    phone.click("star")
    shown = phone.rows_after(n, "revealed")
    check("agents" in shown[-1] and any("shift+tab" in r for r in shown[-3:]), f"the footer is not the last row: {shown}")
    check(not any("\u2500" in r or "----" in r for r in shown), f"a rule is shown when revealed: {shown}")
    phone.shot("revealed")
    n = len(phone.trace())
    for _ in range(6):
        phone.click("k2")
    up = phone.rows_after(n, "scrolled up when revealed")
    check(all(any(c in r for r in shown + up) for c in CHROME[1:]), f"summary and notice not reachable: {shown + up}")
    n = len(phone.trace())
    phone.click("pound")
    phone.expect(r"^Info on", "overlay")
    time.sleep(0.5)
    phone.shot("info")


@test("F15", "Keypad: 5 opens Reply, 0 opens Keys, 8 scrolls back, 1 refreshes", "e2e-ui",
      profiles=("midp1", "midp2", ("midp2", "e90")))
def f15(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    phone.click("k5")
    phone.expect(r"^Reply$", "reply by 5")
    phone.type("seq 2 60")  # more rows than any screen, so there is something to scroll
    phone.shot("reply-by-5")
    phone.click("right")  # Send
    wait_for("seq output", lambda: "59\n60" in core.pane())
    phone.expect(r"^work/0\.0: .*59\|60", "refreshed pane shows the output")
    phone.click("k0")
    phone.expect(r"^Keys$", "keys by 0")
    phone.shot("keys-by-0")
    phone.click("select")  # Enter, the first key
    time.sleep(2)
    rows = phone.rows()
    n = len(phone.trace())
    phone.click("k2")
    up = phone.rows_after(n, "scrolled up")
    check(up != rows, "2 did not scroll")
    n = len(phone.trace())
    phone.click("k8")
    down = phone.rows_after(n, "scrolled down")
    check(down == rows, f"8 did not scroll back: {down}")
    reads = lambda: len([r for r in relay.requests if r["path"].startswith("/v1/panes/" + HOST)])
    before = reads()
    phone.click("k1")
    wait_for("1 read the pane again", lambda: reads() > before)
    phone.shot("refreshed-by-1")


@test("F16", "Keys: Shift-Tab reaches the pane", "e2e-ui")
def f16(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    # cat echoes what it gets, so Shift-Tab shows as ^[[Z; a shell would swallow it.
    core.tmux_cmd("send-keys", "-t", "work:0.0", "-l", "cat")
    core.tmux_cmd("send-keys", "-t", "work:0.0", "Enter")
    wait_for("cat running", lambda: core.command() == "cat")
    open_pane(phone)
    phone.click("k0")
    phone.expect(r"^Keys$", "keys by 0")
    phone.key("Down", "Down", "Down", "Down")  # Enter, Ctrl-C, Escape, Tab, Shift-Tab
    phone.shot("shift-tab")
    phone.click("select")
    wait_for("shift-tab typed", lambda: "^[[Z" in core.pane())
    phone.expect(r"^work/0\.0: .*\^\[\[Z", "pane shows the escape")
    phone.shot("typed")


def second_pane(core, title="test-pane-2"):
    core.tmux_cmd("split-window", "-t", "work:0.0", "bash --norc --noprofile")
    core.tmux_cmd("select-pane", "-t", "work:0.1", "-T", title)  # never the machine's own name
    core.cli("expose", "--tmux-name", core.tmux, "-t", "work:0.1", "--write")


def panes_shown(phone):
    """The entries of the pane list as last drawn."""
    lists = [l for l in phone.trace() if l.startswith("Panes: ")]
    check(lists, "no pane list drawn")
    return [e for e in lists[-1][7:].split("|") if e and not e.startswith("= ")]


@test("F17", "Pane: View set to Plain for one pane shows its rules, is kept, and leaves other panes alone",
      "e2e-ui")
def f17(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="claude", before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "pane list with two panes")
    phone.click("select")
    phone.expect(r"^work/0\.0: .*Claude Code", "content")
    rows = phone.rows_after(0, "drawn")
    check(not any("shift+tab" in r for r in rows), f"Auto did not hide the footer: {rows}")
    phone.pick("Pane")
    time.sleep(1)
    phone.shot("pane-view")
    phone.key("Down")  # Plain
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^Pane view 1$", "plain chosen")
    rows = phone.rows_after(n, "plain")
    check(any("shift+tab" in r for r in rows), f"Plain still hides the footer: {rows}")
    phone.shot("plain")
    # Kept across a reopen; the second pane is still Auto.
    phone.pick("Back")
    phone.expect(r"^Panes: ", "pane list again")
    n = len(phone.trace())
    phone.click("select")
    rows = phone.rows_after(n, "reopened")
    check(any("shift+tab" in r for r in rows), f"the pane forgot Plain: {rows}")
    phone.pick("Back")
    phone.expect(r"^Panes: ", "pane list once more")
    phone.key("Down")
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1", "second pane")
    rows = phone.rows_after(n, "second pane drawn")
    check(not any("shift+tab" in r for r in rows), f"Plain leaked to another pane: {rows}")


@test("F18", "Pane: View set to Claude Code pins the prompt row of a screen without rules", "e2e-ui")
def f18(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="claude-norules")
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: .*Claude Code", "content")
    rows = phone.rows_after(0, "drawn")
    check(any("shift+tab" in r for r in rows), f"Auto hid rows of a screen it cannot know: {rows}")
    phone.pick("Pane")
    time.sleep(1)
    phone.key("Down", "Down")  # Claude Code
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^Pane view 2$", "lens chosen")
    rows = phone.rows_after(n, "forced")
    box = [i for i, r in enumerate(rows) if r.startswith(("\u276f fix the typo", "> fix the typo"))]
    check(box and box[0] >= len(rows) - 2, f"prompt row not pinned: {rows}")
    check(not any("shift+tab" in r for r in rows), f"footer shown: {rows}")
    phone.shot("forced")
    n = len(phone.trace())
    phone.click("star")
    rows = phone.rows_after(n, "revealed")
    check(any("shift+tab" in r for r in rows), f"* did not reveal the footer: {rows}")


@test("F19", "Text: the small build asks for Latin-1 and reads the hub's spelling, the large one asks for nothing",
      "e2e")
def f19(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="claude")
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: .*Claude Code", "content")
    charsets = [m.group(1) for r in relay.requests for m in [re.search(r"[?&]charset=([a-z0-9-]+)", r["path"])] if m]
    rows = phone.rows_after(0, "drawn")
    if profile == "midp1":
        check(charsets and charsets[0] == "latin1", f"asked for {charsets[:1]}, expected latin1")
        check(any(r.startswith("> fix the typo") for r in rows), f"the ASCII prompt is not shown: {rows}")
        check(not any("\u276f" in r or "\u2500" in r for r in rows), f"Unicode on a Latin-1 phone: {rows}")
    else:
        check(not charsets, f"asked for a charset: {charsets}")
        check(any(r.startswith("\u276f fix the typo") for r in rows), f"the prompt is not shown: {rows}")


def host_named_pane(core):
    second_pane(core, HOST)  # tmux's default title is the machine's name, and a host is often named after it


@test("F20", "Panes listed by title and program: a title like the host falls back to the address, a program's own title shows",
      "e2e-ui")
def f20(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=host_named_pane)
    phone.expect("^" + phone.lp + r"\* test-pane \(bash\)\|", "first pane by title")
    labels = panes_shown(phone)
    check(labels == ["* test-pane (bash)", "* work/0.1 (bash)"], f"list: {labels}")
    phone.shot("list")
    # The program in the first pane names itself the way Claude Code does.
    core.tmux_cmd("send-keys", "-t", "work:0.0", "-l", "printf '\\033]2;\u2733 build\\a'")
    core.tmux_cmd("send-keys", "-t", "work:0.0", "Enter")
    wait_for("title set", lambda: "build" in core.tmux_cmd("display-message", "-p", "-t", "work:0.0", "#{pane_title}"))
    time.sleep(1.2)  # the hub lists panes from a one-second cache
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.click("pound")
    time.sleep(0.5)
    phone.shot("overlay")
    phone.pick("Back")
    # The spark says Claude on the 2.0 build, as on every client; the small build drops it as decoration.
    phone.expect("^" + phone.lp + (r"\* Claude \u00b7 build\|" if profile == "midp2" else r"\* build \(bash\)\|"), "the program's title, its mark dropped")
    phone.shot("titled")


@test("F21", "Auto picks the Claude Code lens by the program: no rules needed, the empty box is hidden until *", "e2e-ui",
      profiles=("midp1", "midp2", ("midp2", "e90")))
def f21(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="claude-empty", says_claude=True)
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    rows = phone.rows_after(0, "drawn")
    check(rows[-1].endswith("pong"), f"the last transcript row is not at the bottom: {rows}")
    check(not any(r.strip() in ("\u276f", ">") for r in rows), f"the empty box is shown: {rows}")
    check(not any(c in r for r in rows for c in CHROME), f"chrome shown: {rows}")
    phone.shot("auto-claude")
    n = len(phone.trace())
    phone.click("star")
    shown = phone.rows_after(n, "revealed")
    check("agents" in shown[-1] and any(r.strip() in ("\u276f", ">") for r in shown), f"* did not show box and footer: {shown}")
    phone.shot("revealed")


@test("J14", "A new install file replaces the saved token; the same one is taken once", "e2e")
def j14(run, name, profile):
    logs = run.logs(name)
    core = Core(run, run.binary, logs).start()
    run.cleanups.append(core.close)
    first, second = core.token(), core.token()
    relay = Relay(core.url, logs, "normal")
    run.cleanups.append(relay.close)
    home = Path(run.tmp) / f"home-{name}-{profile}"
    home.mkdir()
    phone = Phone(run, name, profile, {"Muxway-Server": relay.url, "Muxway-Token": first}, home=home)
    phone.expect(r"^Panes: ", "list with the first token")
    phone.close()
    n = len(relay.requests)
    phone = Phone(run, name, profile, {"Muxway-Server": relay.url, "Muxway-Token": second}, home=home)
    run.cleanups.append(phone.close)
    phone.expect(r"^Panes: ", "list after the reinstall")
    used = [r["headers"].get("X-Muxway-Token") for r in relay.requests]
    check(used[:n] and all(t == first for t in used[:n]), "the first install did not use its token")
    check(used[n:] and all(t == second for t in used[n:]), f"the reinstall kept the old token")


@test("J13", "Without settings in the install file the app opens Settings", "e2e-ui")
def j13(run, name, profile):
    phone = Phone(run, name, profile, {})
    run.cleanups.append(phone.close)
    phone.expect(r"^Settings: $", "settings first")
    phone.shot("settings")


# --- images ----------------------------------------------------------------------

def jpeg(width=64, height=48):
    """A synthetic JPEG from ImageMagick; nothing of anyone's."""
    return subprocess.run(["convert", "-size", f"{width}x{height}", "xc:gray50", "jpg:-"], capture_output=True, check=True).stdout


def png():
    return subprocess.run(["convert", "-size", "8x8", "xc:gray50", "png:-"], capture_output=True, check=True).stdout


def send_image(phone, shots=False):
    """3 on the pane, Gallery, the first file of the phone's memory; the upload is then on its way."""
    n = len(phone.trace())
    phone.click("k3")
    phone.expect(r"^Image: Gallery$", "the Camera / Gallery choice (no camera in the emulator)", after=n)
    if shots:
        phone.shot("source")
    phone.click("select")  # Gallery, the only entry
    phone.expect(r"^Gallery file:///c/: \.\.\|", "the photo folder", after=n)
    if shots:
        phone.shot("gallery")
    phone.key("Down")  # past ..
    phone.click("select")
    return n


def files_requests(relay):
    return [r for r in relay.requests if r["path"].split("?")[0].endswith("/files")]


@test("S11", "Read-only token: no Image in the menu, 3 does nothing", "e2e-security")
def s11(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, write=None, inbox=True)
    open_pane(phone)
    phone.click("k3")
    time.sleep(2)
    phone.shot("pane")
    check(not any(l.startswith("Image:") for l in phone.trace()), "Image opened on a read-only pane")
    check(not files_requests(relay), "a files request for a read-only pane")


@test("S12", "Host without an inbox: Image says so, no camera, no upload", "e2e-security", profiles=("midp2",))
def s12(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    phone.click("k3")
    phone.expect(r"^Alert: The host takes no files", "no inbox reported")
    phone.shot("no-inbox")
    reqs = files_requests(relay)
    check(reqs and all(r["method"] == "GET" for r in reqs), f"not just the probe: {[r['method'] for r in reqs]}")
    check(not any(l.startswith("Image:") for l in phone.trace()), "the Camera / Gallery choice opened anyway")


@test("S13", "Upload answered with a hostile path: cut, printable, in the box only; garbage is an error",
      "e2e-security", profiles=("midp2",))
def s13(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="upload-notstring", inbox=True, files={"photo.jpg": jpeg()})
    open_pane(phone)
    for mode in ("notstring", "notjson"):
        relay.mode = "upload-" + mode
        n = send_image(phone)
        phone.expect(r"^Alert: Unexpected answer\.", f"{mode}: an error, not a path", after=n)
        dismiss(phone)
    relay.mode = "upload-control"
    n = send_image(phone)
    line = phone.expect(r"^Reply ", "the box with the path", after=n)
    check(line == "Reply /tmp/x[2Jy z.jpg", f"control characters not dropped: {line!r}")
    phone.shot("control")
    phone.menu(1)  # Back, to the pane
    relay.mode = "upload-long"
    n = send_image(phone)
    line = phone.expect(r"^Reply /a+$", "the long path", after=n)
    check(len(line) == len("Reply ") + 256, f"path not cut to 256: {len(line)}")
    phone.shot("long")
    probes = [r for r in files_requests(relay) if r["method"] == "GET"]
    check(len(probes) == 1, f"the host was asked {len(probes)} times whether it takes files")


@test("S14", "A file over 1 MiB is refused on the phone, before any request", "e2e-security", profiles=("midp2",))
def s14(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, inbox=True, files={"big.jpg": jpeg() + b"\0" * (1 << 20)})
    open_pane(phone)
    n = send_image(phone)
    phone.expect(r"^Alert: Too big for the phone", "refused", after=n)
    phone.shot("too-big")
    check(all(r["method"] == "GET" for r in files_requests(relay)), "the file was sent")


@test("S15", "Every refusal of an upload has its message and leaves the pane usable", "e2e-security", profiles=("midp2",))
def s15(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="upload-429", inbox=True, files={"photo.jpg": jpeg()})
    open_pane(phone)
    said = {"429": "Too many tries", "413": r"Too big \(8 MiB", "415": "Not an image the host takes",
            "507": "The host's inbox is full", "404": "The host takes no files", "403": "Read only"}
    for status, text in said.items():
        relay.mode = "upload-" + status
        n = send_image(phone)
        phone.expect(r"^Alert: " + text, f"{status} reported", after=n)
        dismiss(phone)
    phone.shot("pane")
    sent = [r for r in files_requests(relay) if r["method"] == "POST"]
    check(len(sent) == len(said), f"{len(sent)} uploads for {len(said)} tries")


@test("S17", "A .jpg holding PNG bytes: the hub refuses it", "e2e-security", profiles=("midp2",))
def s17(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, inbox=True, files={"fake.jpg": png()})
    open_pane(phone)
    n = send_image(phone)
    phone.expect(r"^Alert: Not an image the host takes", "refused by the hub", after=n)
    phone.shot("refused")
    check(not list(core.inbox.glob("*")), "the file landed in the inbox")


@test("F22", "Image from the gallery: the file lands in the inbox, the path in the box, the reply in the pane",
      "e2e-ui", profiles=("midp2",))
def f22(run, name, profile):
    photo = jpeg()
    core, relay, phone, tok = setup(run, name, profile, inbox=True, files={"photo.jpg": photo})
    open_pane(phone)
    n = send_image(phone, shots=True)
    line = phone.expect(r"^Reply /\S+/inbox/\S+\.jpg$", "the box with the inbox path", after=n)
    path = line[len("Reply "):]
    time.sleep(1)
    phone.shot("reply")
    landed = list(core.inbox.glob("*.jpg"))
    check(len(landed) == 1 and landed[0].read_bytes() == photo, f"inbox holds {landed}")
    check(str(landed[0]) == path, f"the path shown is not the file's: {path}")
    sent = [r for r in files_requests(relay) if r["method"] == "POST"]
    check(len(sent) == 1 and tok not in sent[0]["body"].decode("latin-1"), "the token is in the upload's body")
    check(b'filename="file"' in sent[0]["body"] and b"photo.jpg" not in sent[0]["body"], "the phone's file name was sent")
    phone.click("text")
    phone.key("End")
    phone.xdo("type", "--delay", "80", "ok")
    phone.click("right")  # Send
    # The path may wrap in the 80-column pane; its file name does not.
    wait_for("the reply in the pane", lambda: Path(path).name in core.pane() and " ok" in core.pane())
    phone.expect(r"^work/0\.0: .*inbox/", "the pane shows the path", after=n)
    phone.shot("pane")


@test("F23", "Image from the menu, probed once; the overlay names the key", "e2e-ui", profiles=("midp2",))
def f23(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, inbox=True, files={"photo.jpg": jpeg()})
    open_pane(phone)
    phone.pick("Image")
    phone.expect(r"^Image: Gallery$", "the choice from the menu")
    phone.shot("source")
    phone.click("left")  # Back
    phone.expect(r"^work/0\.0: ", "back on the pane")
    n = len(phone.trace())
    phone.click("k3")
    phone.expect(r"^Image: Gallery$", "the choice from the key", after=n)
    probes = [r for r in files_requests(relay) if r["method"] == "GET"]
    check(len(probes) == 1, f"the host was asked {len(probes)} times whether it takes files")


@test("F25", "MIDP 1.0 build: no Image on a writable pane, 3 does nothing", "e2e", profiles=("midp1",))
def f25(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, inbox=True)
    open_pane(phone)
    phone.click("k3")
    time.sleep(2)
    check(not any(l.startswith("Image:") for l in phone.trace()), "Image opened on the MIDP 1.0 build")
    check(not files_requests(relay), "a files request from the MIDP 1.0 build")


# --- the inbox and answers ---------------------------------------------------------

ALLOWED = re.compile(r"^/v1/(hosts|panes|inbox|talk|desk)(\?[^/]*)?$|^/v1/panes/[^/?]+/[^/?]+/[^/?]+(/(input|answer|files|later|mail|close))?(\?[^/]*)?$"
                     r"|^/v1/hosts/[^/?]+/sessions$|^/v1/windows/[^/?]+/[^/?]+/[^/?]+/panes$")
# A read-only pane's menu: Refresh takes the soft key, and nothing that writes is offered.
RO_MENU = ["Back", "Auto", "Mail", "Pane", "Settings", "Exit"]
MENU_WITH_CLOSE = ["Keys", "Back", "Image", "Refresh", "Auto", "Mail", "Commands", "Pane", "Later", "Settings", "Close", "Exit"]
# The list's menu with + pane alone (a writable pane, no host that starts sessions).
PANES_MENU_SPLIT = ["Desk", "Inbox", "Messages", "Auto", "Settings", "+ pane", "Exit"]


def asks(core):
    core.ask("deploy?", ["yes", "no"])
    wait_for("the ask on the hub", lambda: core.command() != "bash", 10)
    time.sleep(1.2)  # the hub lists from a one-second cache


@test("S16", "Read-only token: the inbox row offers no choices and opens the pane; a relay that lies about the mode gets the hub's refusal",
      "e2e-security", profiles=("midp2",))
def s16(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, write=None, before=asks)
    phone.expect("^" + phone.lp + r" \?test-pane \(muxway\)", "a question, no star")
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: \? test-pane \(muxway\): deploy\?", "the inbox row")
    phone.shot("inbox")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.0 read-only", "the row opened the pane, no choices offered")
    phone.expect(r"^work/0\.0: ", "content")
    check(not any(l.startswith("Answer:") for l in phone.trace()), "choices offered on a read-only pane")
    check(not any(r["method"] == "POST" for r in relay.requests), "something was posted")
    phone.shot("opened")
    # The relay says the pane is writable: the choices are offered, the hub refuses the answer.
    relay.mode = "lie-writable"
    phone.pick("Back", RO_MENU)
    phone.expect("^" + phone.lp + r"\*\?test-pane", "the lying list", after=1)
    n = len(phone.trace())
    phone.pick_list("Inbox", PANES_MENU_SPLIT)
    phone.expect(r"^Inbox: \? test-pane \(muxway\): deploy\?", "the inbox row again", after=n)
    phone.click("select")
    phone.expect(r"^Answer: yes\|no\|", "the choices", after=n)
    phone.shot("choices")
    phone.click("select")  # yes
    phone.expect(r"^Alert: Read only", "the hub's refusal")
    phone.shot("refused")
    check(not re.search(r"^EXIT=\d", core.pane(), re.M), "the ask ended")
    check(core.waiting(tok), "the question left the inbox")


@test("S18", "A relay that forges inbox choices: nine of them, one too long, one with a control character",
      "e2e-security", profiles=("midp2",))
def s18(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-inbox")
    phone.expect(r"^Panes: ", "pane list")
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: \? test-pane \(bash\): pick one", "the forged row")
    phone.click("select")
    answer = phone.expect(r"^Answer: ", "the choices")
    shown = [e for e in answer[8:].split("|") if e]
    check(len(shown) == 8, f"{len(shown)} choices offered: {shown}")
    check(shown[0] == "x" * 40, f"the long choice is not cut: {shown}")
    check(shown[1] == "badctl", f"control character kept: {shown}")
    phone.shot("capped")


@test("S19", "The app requests only the paths a relay forwards: the desk, the inbox, an answer, the feed, mail, a session, a split and a close included",
      "e2e-security", profiles=("midp2",))
def s19(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=asks, sessions=True, close=True, flags="sessions|close|mail|later|ask")
    phone.expect("^" + phone.lp + r"\*\?test-pane", "pane list")
    phone.pick_list("Desk", PANES_MENU_PLUS)
    phone.expect(r"^Alert: The desk is empty", "nothing written to the desk yet")
    dismiss(phone)
    phone.pick_list("Inbox", PANES_MENU_PLUS)
    phone.expect(r"^Inbox: \? test-pane", "inbox")
    phone.click("select")
    phone.expect(r"^Answer: yes", "choices")
    phone.click("select")
    phone.expect(r"^Answered 204", "answered")
    wait_for("the ask printed the answer", lambda: "EXIT=0" in core.pane())
    phone.expect(r"^Inbox: $", "the inbox empty again", after=1)
    phone.menu(0)  # Back
    n = len(phone.trace())
    phone.pick_list("Messages", PANES_MENU_PLUS)
    phone.expect(r"^Messages: ", "the feed", after=n)
    phone.menu(0)  # Back
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.pick("Mail", MENU_WITH_CLOSE)
    phone.expect(r"^Mail: ", "the pane's mail")
    phone.menu(0)  # Mail pane
    phone.type("a mail")
    phone.click("right")  # Send
    phone.expect(r"^Mailed .* 201", "mailed")
    dismiss(phone)
    phone.menu(1)  # Back to the pane
    phone.pick("Close", MENU_WITH_CLOSE)
    phone.expect(r"^Confirm Close", "the question")
    phone.click("select")  # Close
    phone.expect(r"^Close 204", "closed")
    n = len(phone.trace())
    phone.expect(r"^Panes: ", "the list again", after=n - 1)
    phone.pick_list("+ session", PANES_MENU_PLUS)
    phone.expect(r"^Session " + HOST + "$", "the session box")
    phone.type("scratch")
    phone.click("right")  # Start
    phone.expect(r"^Session 201", "started")
    phone.expect(r"^View " + HOST + r"/scratch/0\.0", "its pane opened")
    phone.pick("Back", MENU_WITH_CLOSE)
    n = len(phone.trace())
    phone.expect(r"^Panes: ", "the list once more", after=n - 1)
    phone.pick_list("+ pane", PANES_MENU_PLUS)  # the new session sorts first: its pane is under the cursor
    phone.expect(r"^Confirm New pane", "the question")
    phone.click("select")  # Beside
    phone.expect(r"^Split 201", "split")
    phone.expect(r"^View " + HOST + r"/scratch/0\.1", "the new pane opened")
    paths = [r["path"] for r in relay.requests]
    bad = [p for p in paths if not ALLOWED.match(p)]
    check(not bad, f"paths outside the relay's list: {bad}")
    for want in ("/v1/desk", "/v1/inbox", "/answer", "/v1/talk", "/mail", "/close", "/sessions", "/panes"):
        check(any(want in p for p in paths), f"{want} never requested: {paths}")


@test("S20", "A relay that forges the mail and talk columns: letters, 300 digits, itself, a path, a stranger",
      "e2e-security")
def s20(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-talk", before=second_pane)
    shown = phone.expect(r"^Panes: .*test-pane-2", "pane list")
    check(shown == phone.list + "* test-pane (bash)|* test-pane-2 (bash)|", f"the forged columns left a mark: {shown}")
    phone.shot("intact")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the first row opens its pane")


def three_panes(core):
    second_pane(core)
    core.tmux_cmd("split-window", "-t", "work:0.1", "bash --norc --noprofile")
    core.tmux_cmd("select-pane", "-t", "work:0.2", "-T", "test-pane-3")
    core.cli("expose", "--tmux-name", core.tmux, "-t", "work:0.2", "--write")


@test("F29", "Panes that talked are framed one under the other, unread mail counted after the name", "e2e-ui")
def f29(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="talk", before=three_panes)
    shown = phone.expect(r"^Panes: .*test-pane-3", "pane list")
    if profile == "midp2":
        want = phone.list + "[* test-pane \u2709 2 (bash)|]* test-pane-3 (bash)| * test-pane-2 (bash)|"
    else:
        # The 1.0 build has no room for the frame: the list as always.
        want = phone.list + "* test-pane (bash)|* test-pane-2 (bash)|* test-pane-3 (bash)|"
    check(shown == want, f"the list reads {shown!r}, want {want!r}")
    phone.shot("talk")


@test("F30", "A row pulled next to its partner opens the pane it names", "e2e-ui", profiles=("midp2",))
def f30(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="talk", before=three_panes)
    phone.expect("^" + phone.lp + r"\[\* test-pane .*\]\* test-pane-3", "the regrouped list")
    phone.key("Down")  # the partner, pulled up from the third place
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.2 writable", "the third pane opened")
    phone.expect(r"^work/0\.2: ", "content")
    phone.shot("partner")


@test("F24", "A pane that waits shows what for after its mark; working clears it and the pane opens plain", "e2e-ui")
def f24(run, name, profile):
    def question(core):
        core.notify("question", "deploy?")
        time.sleep(1.2)
    core, relay, phone, tok = setup(run, name, profile, before=question)
    phone.expect("^" + phone.lp + r"\*\?test-pane \(bash\)", "the question mark")
    phone.shot("question")
    core.notify("permission", "run it?")
    time.sleep(1.2)
    phone.click("right")  # Refresh
    phone.expect("^" + phone.lp + r"\*!test-pane \(bash\)", "the permission mark", after=1)
    core.notify("working")
    time.sleep(1.2)
    phone.click("right")
    phone.expect("^" + phone.lp + r"\* test-pane \(bash\)", "cleared", after=2)
    phone.shot("cleared")
    # A working pane is plain on the keypad: no glyph, no word, no paint (guideline 1.2).
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the working pane opens")
    phone.click("pound")
    phone.expect(r"^Info on", "overlay on the working pane")
    time.sleep(1)
    phone.shot("working-open")


@test("F26", "The inbox lists what waits, oldest first; a row without choices opens its pane", "e2e-ui",
      profiles=("midp2", ("midp2", "e90")))
def f26(run, name, profile):
    def two(core):
        second_pane(core, HOST)
        core.notify("done", "finished", "work:0.1")
        time.sleep(1.1)
        core.notify("question", "deploy?")
        time.sleep(1.2)
    core, relay, phone, tok = setup(run, name, profile, before=two)
    phone.expect("^" + phone.lp + r"\*\?test-pane", "pane list")
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: v work/0\.1 \(bash\): finished\|\? test-pane \(bash\): deploy\?", "oldest first")
    phone.shot("inbox")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable", "the oldest pane opened")
    phone.expect(r"^work/0\.1: ", "content")
    phone.shot("opened")


@test("F27", "A question answered from the inbox reaches the asking process; one that ended says so", "e2e-ui",
      profiles=("midp2",))
def f27(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=asks)
    phone.expect("^" + phone.lp + r"\*\?test-pane", "pane list")
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: \? test-pane \(muxway\): deploy\?", "the question")
    phone.click("select")
    phone.expect(r"^Answer: yes\|no\|", "the choices")
    phone.key("Down")
    phone.click("select")  # no
    phone.expect(r"^Answered 204", "answered")
    wait_for("the ask printed the answer", lambda: "EXIT=0" in core.pane())
    check("\nno\n" in core.pane() or core.pane().endswith("no"), f"the answer is not on the pane: {core.pane()[-80:]}")
    phone.expect(r"^Inbox: $", "nothing waits", after=1)
    phone.shot("answered")
    # A question that ends before the phone answers: the hub says so.
    core.ask("still there?", ["yes", "no"], timeout="6s")
    wait_for("the ask on the hub", lambda: core.waiting(tok), 10)
    phone.click("right")  # Refresh
    phone.expect(r"^Inbox: \? test-pane \(muxway\): still there\?", "the second question", after=2)
    phone.click("select")
    phone.expect(r"^Answer: yes", "its choices", after=2)
    wait_for("the ask timed out", lambda: "EXIT=2" in core.pane(), 15)
    phone.click("select")
    phone.expect(r"^Alert: No question now", "the hub's 409 in words")
    phone.shot("gone")


@test("F28", "Key 9 opens the inbox from a pane on the MIDP 2.0 build; the 1.0 build has no inbox", "e2e-ui")
def f28(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    phone.click("k9")
    time.sleep(2)
    opened = any(l.startswith("Inbox: ") for l in phone.trace())
    asked = any(r["path"].startswith("/v1/inbox") for r in relay.requests)
    if profile == "midp2":
        check(opened and asked, "9 did not open the inbox")
        phone.shot("inbox-by-9")
    else:
        check(not opened and not asked, "the MIDP 1.0 build asked for the inbox")


# --- later -------------------------------------------------------------------------

def later_posts(relay):
    return [r for r in relay.requests if r["method"] == "POST" and r["path"].endswith("/later")]


def parked(core, target="work:0.0"):
    """Another client parks the pane before the phone looks."""
    core.later(core.token(), f"{HOST}/{target.replace(':', '/')}", True)
    time.sleep(1.2)  # the hub lists from a one-second cache


@test("S21", "Read-only token: a parked pane shows its mark and opens without a wake; a forged later column is a mark only",
      "e2e-security")
def s21(run, name, profile):
    def two(core):
        second_pane(core)
        parked(core)
    core, relay, phone, tok = setup(run, name, profile, write=None, mode="lie-later", before=two)
    shown = phone.expect("^" + phone.lp + r" zz test-pane \(bash\)", "the parked mark on a read-only row")
    check(shown == phone.list + " zz test-pane (bash)| zz test-pane-2 (bash)|", f"list: {shown!r}")
    phone.shot("marks")
    phone.click("select")  # the pane the hub parked: a reader opens it, nothing is posted
    phone.expect(r"^View " + HOST + r"/work/0\.0 read-only", "read-only view")
    phone.expect(r"^work/0\.0: ", "content of the parked pane")
    time.sleep(1)
    check(not any(r["method"] == "POST" for r in relay.requests), f"a reader posted: {[r['path'] for r in relay.requests]}")
    rows = core.waiting(tok)
    check(len(rows) == 1 and "\tlater\t" in rows[0], f"the pane is not parked any more: {rows}")
    phone.shot("opened-read-only")


@test("F31", "Later on the pane's menu parks it: zz in the list, last in the inbox; opening it from the inbox wakes it; Wake wakes it",
      "e2e-ui", profiles=("midp2",))
def f31(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=host_named_pane)
    open_pane(phone)
    phone.pick("Later")
    phone.expect(r"^Later true 204", "parked on the hub")
    phone.expect(r"^Alert: Parked for later", "told so")
    phone.shot("parked")
    dismiss(phone)
    rows = core.waiting(tok)
    check(len(rows) == 1 and rows[0].startswith(f"{HOST}/work/0.0\tlater\t"), f"the hub's inbox: {rows}")
    phone.click("pound")
    phone.expect(r"^Info on", "overlay")
    time.sleep(1)
    phone.shot("overlay")
    n = len(phone.trace())
    phone.pick("Back")
    phone.expect("^" + phone.lp + r"\*zz test-pane \(bash\)\|\* work/0\.1 \(bash\)\|$", "the mark in the list", after=n)
    phone.shot("parked-list")
    # A question on the other pane, younger than the parking: the inbox lists it first all the same.
    core.notify("question", "deploy?", "work:0.1")
    time.sleep(1.2)
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: \? work/0\.1 \(bash\): deploy\?\|zz test-pane \(bash\)\|$", "awake first, parked last")
    phone.shot("parked-inbox")
    phone.key("Down")
    n = len(phone.trace())
    phone.click("select")  # the parked row: open, and wake
    phone.expect(r"^View " + HOST + r"/work/0\.0 writable", "the parked pane opened", after=n)
    phone.expect(r"^Later false 204", "woken as it opened", after=n)
    phone.expect(r"^work/0\.0: ", "content", after=n)
    posts = later_posts(relay)
    check(len(posts) == 2 and posts[1]["body"] == b'{"later":false}', f"the wake: {[(p['path'], p['body']) for p in posts]}")
    phone.shot("woken")
    n = len(phone.trace())
    phone.pick("Back")
    phone.expect("^" + phone.lp + r"\* test-pane \(bash\)\|\*\?work/0\.1", "plain again, the question still there", after=n)
    # Later, then Wake from the menu.
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content", after=n)
    phone.pick("Later")
    phone.expect(r"^Later true 204", "parked again", after=n)
    dismiss(phone)
    n = len(phone.trace())
    phone.pick("Wake")
    phone.expect(r"^Later false 204", "woken from the menu", after=n)
    phone.expect(r"^Alert: Awake", "told so", after=n)
    phone.shot("awake")
    rows = core.waiting(tok)
    check(len(rows) == 1 and "\tquestion\t" in rows[0], f"the hub's inbox after the wake: {rows}")


@test("F32", "A pane parked elsewhere: zz on both builds; opening it wakes it on the 2.0 build and leaves it on the 1.0 build", "e2e-ui")
def f32(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=parked)
    phone.expect("^" + phone.lp + r"\*zz test-pane \(bash\)", "the parked mark")
    phone.shot("parked")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    time.sleep(1)
    posts = later_posts(relay)
    rows = core.waiting(tok)
    if profile == "midp2":
        check(len(posts) == 1 and posts[0]["body"] == b'{"later":false}', f"the open did not wake the pane: {posts}")
        check(not rows, f"still in the hub's inbox: {rows}")
        n = len(phone.trace())
        phone.pick("Back")
        phone.expect("^" + phone.lp + r"\* test-pane \(bash\)", "plain again", after=n)
    else:
        check(not posts, "the 1.0 build posted a wake")
        check(len(rows) == 1 and "\tlater\t" in rows[0], f"the pane is not parked any more: {rows}")
    phone.shot("after-open")


def named(core):
    """The titled pane gets an alias, the second pane none."""
    second_pane(core)
    core.alias("work:0.0", "review")


@test("S22", "A relay that forges the alias and folder columns: 300 letters, control characters, a path up, a stranger's address",
      "e2e-security")
def s22(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-names", before=three_panes)
    phone.expect(r"^Panes: ", "pane list")
    labels = panes_shown(phone)
    check(len(labels) == 3, f"{len(labels)} entries, expected 3: {labels}")
    check(all(len(l) <= 66 and all(c >= " " for c in l) for l in labels), f"a row too long or not printable: {labels!r}")
    check(labels[0].startswith("* " + "a" * 60), f"the forged alias is not the name, cut: {labels[0]!r}")
    # The stranger's address is a name like any other: the row opens the hub's pane, not the stranger's.
    check(labels[2].startswith("* bob/work/0.0"), f"the third row: {labels[2]!r}")
    if profile == "midp2":
        check(labels[1] == "* ../../etc /.. \u00b7 test-pane-2 (bash)", f"the path up is text: {labels[1]!r}")
    else:
        check(labels[1] == "* ../../etc (bash)", f"no folder on the small build: {labels[1]!r}")
    phone.shot("forged")
    phone.key("Down", "Down")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.2 writable", "the row opens the pane of its first column")
    phone.expect(r"^work/0\.2: ", "content")
    check(not any(r["method"] == "POST" for r in relay.requests), f"something was posted: {[r['path'] for r in relay.requests]}")


@test("S23", "A read-only token sees no folder: the hub keeps the path from a reader", "e2e-security", profiles=("midp2",))
def s23(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, write=None, preview=True, before=named)
    shown = phone.expect(r"^Panes: .*test-pane-2", "pane list")
    check(shown == phone.list + "  review \u00b7 test-pane (bash)|  test-pane-2 (bash)|", f"a reader was shown a folder: {shown!r}")
    check("/project" not in "".join(l for l in phone.trace()), "the folder reached the phone")
    phone.shot("reader")


@test("F33", "The alias is the name: in the list, the overlay and the inbox; the folder and the status follow on the 2.0 build", "e2e-ui")
def f33(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, preview=True, before=named)
    if profile == "midp2":
        want = phone.list + "* review /project \u00b7 test-pane (bash)|* test-pane-2 /project (bash)|"
    else:
        want = phone.list + "* review (bash)|* test-pane-2 (bash)|"
    shown = phone.expect("^" + phone.lp + r"\* review", "the alias first")
    check(shown == want, f"list: {shown!r}, want {want!r}")
    phone.shot("named")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.0 writable", "the named pane opens")
    phone.expect(r"^work/0\.0: ", "content")
    phone.click("pound")
    phone.expect(r"^Info on", "overlay")
    time.sleep(1)
    phone.shot("overlay")
    if profile == "midp2":
        n = len(phone.trace())
        phone.pick("Back")
        phone.expect("^" + phone.lp + r"\* review", "the list again", after=n)
        core.notify("question", "deploy?")
        time.sleep(1.2)
        phone.pick_list("Inbox")
        phone.expect(r"^Inbox: \? review /project \u00b7 test-pane \(bash\): deploy\?\|$", "the inbox names the alias")
        phone.shot("inbox")


@test("F34", "A parked pane's name slants in the overlay and straightens when woken", "e2e-ui", profiles=("midp2",))
def f34(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    phone.click("pound")
    phone.expect(r"^Info on: > test-pane \(bash\)$", "overlay, plain")
    phone.click("pound")
    phone.pick("Later")
    phone.expect(r"^Later true 204", "parked")
    dismiss(phone)
    n = len(phone.trace())
    phone.click("pound")
    phone.expect(r"^Info on italic: > zz test-pane \(bash\)$", "the name in the italic face", after=n)
    time.sleep(1)
    phone.shot("slanted")
    phone.click("pound")
    n = len(phone.trace())
    phone.pick("Wake")
    phone.expect(r"^Later false 204", "woken", after=n)
    dismiss(phone)
    n = len(phone.trace())
    phone.click("pound")
    phone.expect(r"^Info on: > test-pane \(bash\)$", "plain again", after=n)
    time.sleep(1)
    phone.shot("straight")


# --- messages and mail -------------------------------------------------------------------

def mail_address(target="work:0.0"):
    return f"{HOST}/{target.replace(':', '/')}"


@test("S24", "Read-only token: the pane's mail lists, nothing offers to mail; a relay that lies about the mode gets the hub's refusal",
      "e2e-security", profiles=("midp2",))
def s24(run, name, profile):
    def mails(core):
        second_pane(core)
        t = core.token()
        core.mail(t, mail_address(), "run the tests")
        core.mail(t, mail_address(), "and tell me", origin=core.pane_id("work:0.1"))
    core, relay, phone, tok = setup(run, name, profile, write=None, before=mails)
    phone.expect(r"^Panes: ", "pane list")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.pick("Mail", RO_MENU)
    shown = phone.expect(r"^Mail: ", "the mail list")
    check("< phone " in shown and "unread: run the tests" in shown and "< test-pane-2 (bash) " in shown, f"the rows: {shown!r}")
    phone.shot("mail")
    phone.click("select")  # the client's mail: nobody to mail back
    phone.expect(r"^Alert: No sender to mail back", "nothing to aim at")
    dismiss(phone)
    phone.key("Down")
    phone.click("select")  # the pane's mail: its sender is read-only too
    phone.expect(r"^Alert: No sender to mail back", "a read-only sender is not offered")
    dismiss(phone)
    check(not any(r["method"] == "POST" for r in relay.requests), "something was posted")
    # The relay says every pane is writable: the box opens, the hub refuses.
    relay.mode = "lie-writable"
    phone.menu(0)  # Back, to the pane
    phone.pick("Back", RO_MENU)
    phone.expect("^" + phone.lp + r".*\* test-pane \u2709", "the lying list", after=1)
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content again", after=n)
    phone.pick("Mail")
    phone.expect(r"^Mail: ", "the list again", after=n)
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^Mail box " + HOST + r"/work/0\.1", "the box, aimed at the sender", after=n)
    phone.type("thanks")
    phone.click("right")  # Send
    phone.expect(r"^Mailed .* 403", "refused by the hub")
    phone.expect(r"^Alert: Read only", "said so")
    phone.shot("refused")


@test("S25", "A relay that forges the feed and the mail rows: letters, strangers, a path, no kind, 300 characters with control characters",
      "e2e-security", profiles=("midp2",))
def s25(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-feed", before=second_pane)
    phone.expect(r"^Panes: ", "pane list")
    phone.pick_list("Messages")
    shown = phone.expect(r"^Messages: ", "the forged feed")
    rows = [r for r in shown[10:].split("|") if r]
    check(len(rows) == 1, f"{len(rows)} rows shown of four forged and the next row: {rows}")
    check(rows[0].startswith("test-pane (bash) \u2192 y/0.0 ") and len(rows[0]) <= 240 and all(c >= " " for c in rows[0]),
          f"the stranger's row: {rows[0]!r}")
    phone.shot("feed")
    phone.click("select")  # a stranger: nothing opens, nothing is asked
    time.sleep(2)
    check(not any(l.startswith("View ") for l in phone.trace()), "a stranger's pane was opened")
    phone.menu(0)  # Back
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.pick("Mail")
    shown = phone.expect(r"^Mail: ", "the forged mail")
    rows = [r for r in shown[6:].split("|") if r]
    check(len(rows) == 1 and rows[0].startswith("< " + "a" * 32 + " ") and len(rows[0]) <= 242 and all(c >= " " for c in rows[0]),
          f"the forged mail rows: {rows!r}")
    phone.shot("mail")
    check(not any(r["method"] == "POST" for r in relay.requests), "something was posted")


@test("F35", "Messages: what panes said to panes, oldest first, by the list's names; 7 opens it; a typed row opens its pane, a mail row its mail",
      "e2e-ui", profiles=("midp2", ("midp2", "e90")))
def f35(run, name, profile):
    def talk(core):
        second_pane(core)
        t = core.token()
        core.say(t, mail_address("work:0.1"), "echo hello", core.pane_id("work:0.0"))
        core.mail(t, mail_address(), "look at the log", origin=core.pane_id("work:0.1"))
    core, relay, phone, tok = setup(run, name, profile, before=talk)
    phone.expect(r"^Panes: ", "pane list")
    phone.pick_list("Messages")
    shown = phone.expect(r"^Messages: ", "the feed")
    want = r"^Messages: test-pane \(bash\) \u2192 test-pane-2 \(bash\) \d\d:\d\d: echo hello\|test-pane-2 \(bash\) \u2192 test-pane \(bash\) \d\d:\d\d: \u2709 look at the log\|$"
    check(re.match(want, shown), f"the feed reads {shown!r}")
    phone.shot("messages")
    phone.click("select")  # the typed row opens the pane it was said to
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable", "the second pane")
    phone.expect(r"^work/0\.1: ", "its content")
    n = len(phone.trace())
    phone.click("k7")
    phone.expect(r"^Messages: ", "the feed by 7", after=n)
    phone.shot("from-7")
    phone.key("Down")
    phone.click("select")  # the mail row opens the mail of the pane it went to
    shown = phone.expect(r"^Mail: ", "the first pane's mail", after=n)
    check(re.match(r"^Mail: < test-pane-2 \(bash\) \d\d:\d\d unread: look at the log\|$", shown), f"the mail reads {shown!r}")
    phone.shot("mail")


@test("F36", "Mail: what came in and what the pane sent, merged by time; Mail pane and mail back reach their mailboxes",
      "e2e-ui", profiles=("midp2",))
def f36(run, name, profile):
    def mails(core):
        second_pane(core)
        t = core.token()
        core.mail(t, mail_address(), "run the tests")
        core.mail(t, mail_address("work:0.1"), "ok", origin=core.pane_id("work:0.0"))
        core.mail(t, mail_address(), "and tell me", origin=core.pane_id("work:0.1"))
    core, relay, phone, tok = setup(run, name, profile, before=mails)
    phone.expect(r"^Panes: .*test-pane \u2709 2", "the list, the unread mail counted")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.pick("Mail")
    shown = phone.expect(r"^Mail: ", "the mail list")
    rows = [r for r in shown[6:].split("|") if r]
    check(len(rows) == 3 and re.match(r"^< phone \d\d:\d\d unread: run the tests$", rows[0])
          and re.match(r"^> test-pane-2 \(bash\) \d\d:\d\d: ok$", rows[1])
          and re.match(r"^< test-pane-2 \(bash\) \d\d:\d\d unread: and tell me$", rows[2]), f"the rows: {rows!r}")
    phone.shot("mail")
    phone.menu(0)  # Mail pane
    phone.expect(r"^Mail box " + HOST + r"/work/0\.0", "the box, aimed at the pane")
    phone.type("done, two failures")
    phone.shot("box")
    phone.click("right")  # Send
    phone.expect(r"^Mailed " + HOST + r"/work/0\.0 201", "mailed")
    phone.expect(r"^Alert: Mailed", "said so")
    dismiss(phone)
    shown = [l for l in phone.trace() if l.startswith("Mail: ")][-1]
    check("unread: done, two failures" in shown, f"the new mail is not listed: {shown!r}")
    phone.shot("mailed")
    phone.key("Down", "Down")
    phone.click("select")  # the pane's mail: mail back
    phone.expect(r"^Mail box " + HOST + r"/work/0\.1", "the box, aimed at the sender")
    phone.type("thanks")
    phone.click("right")
    phone.expect(r"^Mailed " + HOST + r"/work/0\.1 201", "mailed back")
    status, box = core.get(tok, f"/v1/panes/{mail_address('work:0.1')}/mail")
    check("\tthanks" in box, f"the sender's mailbox: {box!r}")
    sent = [r for r in relay.requests if r["method"] == "POST" and r["path"].endswith("/mail")]
    check(all(b"from" not in r["body"] for r in sent), f"a mail claimed an origin: {[r['body'] for r in sent]}")


# --- hosts, the overlay, next and previous ----------------------------------------------

@test("S26", "A relay that forges the hosts' flags: unknown words, 300 columns, a ghost host; sessions claimed get the hub's refusal",
      "e2e-security")
def s26(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-hosts")
    shown = phone.expect(r"^Panes: .*test-pane", "pane list")
    if profile == "midp1":
        check(shown == "Panes: * test-pane (bash)|", f"the forged hosts left a mark on the small build: {shown!r}")
        return
    check(shown == f"Panes: = {HOST} online|* test-pane (bash)|= ghost nothing exposed|", f"list: {shown!r}")
    phone.shot("forged")
    phone.pick_list("+ session", PANES_MENU_PLUS)
    phone.expect(r"^Session " + HOST + "$", "the session box")
    phone.type("scratch")
    phone.click("right")  # Start
    phone.expect(r"^Session 404$", "the hub does not start sessions here")
    phone.expect(r"^Alert: This host does not start sessions", "said so")
    phone.shot("refused")
    posts = [r for r in relay.requests if r["method"] == "POST"]
    check(len(posts) == 1 and posts[0]["path"] == f"/v1/hosts/{HOST}/sessions" and posts[0]["body"] == b'{"name":"scratch"}',
          f"posted: {[(p['path'], p['body']) for p in posts]}")


@test("F37", "A line per host with its state; a group across two hosts is framed under each; an agent gone reads offline",
      "e2e-ui", profiles=("midp2",))
def f37(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="talk-across", read="*/*", write="*/*",
                                    before=lambda c: c.add_host("bob-desktop", expose=True))
    shown = phone.expect(r"^Panes: .*bob-desktop", "two hosts")
    check(shown == f"Panes: = {HOST} online|[* test-pane (bash)|= bob-desktop online|[* bob-desktop-pane (bash)|", f"list: {shown!r}")
    phone.shot("hosts")
    phone.click("select")  # the cursor starts on the first pane, under the line
    phone.expect(r"^View " + HOST + r"/work/0\.0 writable", "the first pane opened")
    phone.expect(r"^work/0\.0: ", "content")
    phone.pick("Back")
    core.stop("agent-bob-desktop")
    wait_for("bob offline", lambda: "bob-desktop\toffline" in core.cli("hub", "agents", "--dir", str(core.dir / "hub")))
    n = len(phone.trace())
    phone.click("right")  # Refresh
    shown = phone.expect(r"^Panes: .*bob-desktop offline", "the host offline", after=n)
    check(shown == f"Panes: = {HOST} online|* test-pane (bash)|= bob-desktop offline|", f"list: {shown!r}")
    phone.shot("offline")


@test("F38", "Auto on the list re-reads it on the timer without a key, the cursor kept", "e2e-ui", profiles=("midp2",))
def f38(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, props={"Muxway-Refresh": "2"}, before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.pick_list("Auto")
    phone.expect(r"^Alert: Auto refresh every 2 s", "auto on")
    dismiss(phone)
    phone.key("Down")  # the second pane
    core.tmux_cmd("split-window", "-t", "work:0.1", "bash --norc --noprofile")
    core.tmux_cmd("select-pane", "-t", "work:0.2", "-T", "test-pane-3")
    core.cli("expose", "--tmux-name", core.tmux, "-t", "work:0.2", "--write")
    n = len(phone.trace())
    phone.expect(r"^Panes: .*test-pane-3", "the third pane listed by the timer", after=n)
    lists = [r for r in relay.requests if r["path"].split("?")[0] == "/v1/panes"]
    check(len(lists) >= 2, f"{len(lists)} list reads")
    phone.shot("auto-list")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable", "the cursor stayed on the second pane")


@test("F39", "D-pad right and left open the next and the previous pane, round at the ends", "e2e-ui")
def f39(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=three_panes)
    phone.expect(r"^Panes: .*test-pane-3", "three panes")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the first pane")
    for key, pane in (("Right", "0.1"), ("Right", "0.2"), ("Right", "0.0"), ("Left", "0.2")):
        n = len(phone.trace())
        phone.key(key)
        phone.expect(r"^View " + HOST + "/work/" + pane.replace(".", r"\."), f"{key} to {pane}", after=n)
        phone.expect(r"^work/" + pane.replace(".", r"\.") + ": ", "its content", after=n)
    phone.shot("next")


@test("F40", "Claude named as every client names it, its title the status; an alias leads, the harness after it", "e2e-ui")
def f40(run, name, profile):
    def named_second(core):
        second_pane(core)
        core.alias("work:0.1", "review")
    core, relay, phone, tok = setup(run, name, profile, says_claude=True, before=named_second)
    shown = phone.expect(r"^Panes: .*review", "pane list")
    if profile == "midp2":
        want = phone.list + "* Claude \u00b7 test-pane|* review \u00b7 Claude \u00b7 test-pane-2|"
    else:
        want = phone.list + "* test-pane (claude)|* review (claude)|"
    check(shown == want, f"list: {shown!r}, want {want!r}")
    phone.shot("harness")


@test("F41", "The overlay carries the kind's glyph and read-only on the 2.0 build", "e2e-ui")
def f41(run, name, profile):
    def question(core):
        core.notify("question", "deploy?")
        time.sleep(1.2)
    core, relay, phone, tok = setup(run, name, profile, expose=None, before=question)
    phone.expect(r"^Panes: .* \?test-pane", "the question on a read-only row")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.click("pound")
    want = r"^Info on:   \? test-pane \(bash\) read-only$" if profile == "midp2" else r"^Info on$"
    phone.expect(want, "the overlay")
    time.sleep(1)
    phone.shot("overlay-read-only")


def colour_share(path, rgb):
    """The share of a screenshot's pixels that are exactly one colour."""
    out = subprocess.run(["convert", str(path), "-fill", "black", "+opaque", "#" + rgb, "-fill", "white", "-opaque", "#" + rgb,
                          "-format", "%[fx:mean]", "info:"], capture_output=True, text=True).stdout
    return float(out or 0)


@test("F43", "Theme: green, paper and blue chosen in Settings paint the pane; the choice is kept across a restart", "e2e-ui",
      profiles=("midp2", ("midp2", "e90")))
def f43(run, name, profile):
    logs = run.logs(name)
    core = Core(run, run.binary, logs).start()
    run.cleanups.append(core.close)
    tok = core.token()
    relay = Relay(core.url, logs, "normal")
    run.cleanups.append(relay.close)
    home = Path(run.tmp) / f"home-{name}-{profile}-{run.device}"
    home.mkdir()
    phone = Phone(run, name, profile, {"Muxway-Server": relay.url, "Muxway-Token": tok}, home=home)
    run.cleanups.append(phone.close)
    open_pane(phone)
    phone.expect(r"^Theme 0$", "amber by default")
    phone.shot("amber")
    # Server, token, width, refresh, the three Text entries, then the themes. The emulator enters a
    # group at its chosen entry, so paper is one Down from green, as green was from amber; a Down more
    # would leave the themes for the box after them.
    for downs, theme, shot in ((8, 1, "green"), (8, 2, "paper"), (8, 3, "blue")):
        phone.pick("Settings")
        phone.expect(r"^Settings: ", "settings")
        phone.key(*(["Down"] * downs), confirm=False)
        phone.click("select")
        phone.click("right")  # OK
        phone.expect(r"^Theme " + str(theme) + "$", f"theme {theme} saved")
        n = len(phone.trace())
        phone.expect(r"^Panes: ", "the list", after=n - 1)
        phone.click("select")
        phone.expect(r"^work/0\.0: ", "content", after=n)
        time.sleep(1)
        phone.shot(shot)
    # Blue is a flat ground with a pale ink: the screenshot holds both, the ground over most of the screen.
    blue = run.shots[(name, phone.label)][-1]
    ground, ink = colour_share(blue, "123a8c"), colour_share(blue, "e6eeff")
    check(ground > 0.05, f"blue's ground covers {ground:.4f} of the shot")
    phone.click("pound")
    phone.expect(r"^Info on", "the overlay on blue")
    time.sleep(1)
    phone.shot("blue-overlay")
    over = colour_share(run.shots[(name, phone.label)][-1], "e6eeff")
    check(over > 0.01 and over > ink * 3, f"the overlay's rows are not the ink's: {over:.4f} of the shot, {ink:.4f} without it")
    phone.close()
    phone = Phone(run, name, profile, {"Muxway-Server": relay.url, "Muxway-Token": tok}, home=home)
    run.cleanups.append(phone.close)
    open_pane(phone)
    phone.expect(r"^Theme 3$", "blue kept across the restart")


@test("F44", "The inbox on a read-only pane with choices: the row opens the pane, nothing is offered", "e2e-ui", profiles=("midp2",))
def f44(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, write=None, before=asks)
    phone.expect("^" + phone.lp + r" \?test-pane", "the question")
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: \? test-pane \(muxway\): deploy\?", "the inbox row")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the pane opened")
    check(not any(l.startswith("Answer:") for l in phone.trace()), "the Answer list opened")
    phone.shot("opened")


@test("S27", "A session name is checked on the phone: a path, 33 letters, a capital; nothing is asked", "e2e-security", profiles=("midp2",))
def s27(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, flags="sessions")
    phone.expect(r"^Panes: ", "pane list")
    phone.pick_list("+ session", PANES_MENU_PLUS)
    phone.expect(r"^Session " + HOST + "$", "the box")
    for bad in ("../x", "abcdefghijklmnopqrstuvwxyz0123456", "Scratch"):
        phone.click("text")
        phone.key("ctrl+a", "BackSpace")
        phone.xdo("type", "--delay", "80", bad)
        n = len(phone.trace())
        phone.click("right")  # Start
        phone.expect(r"^Alert: A name is a-z, 0-9, - and _, up to 32", f"{bad!r} refused", after=n)
        dismiss(phone)
    phone.shot("refused")
    check(not any(r["method"] == "POST" for r in relay.requests), "a bad name reached the relay")


@test("S28", "A relay that lies about the mode on a host that closes: + pane and Close are offered, the hub refuses both",
      "e2e-security", profiles=("midp2",))
def s28(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, expose=None, mode="lie-writable", close=True, flags="close|mail")
    phone.expect("^" + phone.lp + r"\* ", "the lying list")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.pick("Close", MENU_WITH_CLOSE)
    phone.expect(r"^Confirm Close", "the question")
    phone.click("select")
    phone.expect(r"^Close 403$", "refused")
    phone.expect(r"^Alert: Read only", "said so")
    dismiss(phone)
    phone.pick("Back", MENU_WITH_CLOSE)
    phone.expect("^" + phone.lp + r"\* ", "the list again", after=1)
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Confirm New pane", "the question")
    phone.click("select")
    phone.expect(r"^Split 403$", "refused too")
    phone.expect(r"^Alert: Read only", "said so")
    phone.shot("refused")
    check(core.pane(), "the pane is gone")


@test("S29", "A relay that forges what waits under a pane: letters, 300 of them, a kind on an awake pane", "e2e-security")
def s29(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, write=None, before=lambda c: (second_pane(c), parked(c)))
    phone.expect(r"^Panes: ", "the list")
    relay.pending = {f"{HOST}/work/0.0": "x" * 300, f"{HOST}/work/0.1": "question"}
    n = len(phone.trace())
    phone.click("right")  # Refresh, with the forged column
    shown = phone.expect(r"^Panes: .*test-pane-2", "the list again", after=n)
    check(shown == phone.list + " zz test-pane (bash)|  test-pane-2 (bash)|", f"the forged column left a mark: {shown!r}")
    relay.pending = {f"{HOST}/work/0.0": "\x1b[2J"}
    n = len(phone.trace())
    phone.click("right")
    shown = phone.expect(r"^Panes: .*test-pane-2", "the list once more", after=n)
    check(shown == phone.list + " zz test-pane (bash)|  test-pane-2 (bash)|", f"the forged column left a mark: {shown!r}")
    phone.shot("intact")


@test("F42", "Commands: a shell's starters sent with Enter; Claude Code's slash commands when the program is claude; /rename waits in Reply",
      "e2e-ui", profiles=("midp2",))
def f42(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    open_pane(phone)
    phone.pick("Commands")
    phone.expect(r"^Commands 29$", "the shell's starters")
    phone.shot("commands")
    for _ in range(23):
        phone.key("Down")  # pwd, whose one line stays on the screen
    phone.click("select")
    wait_for("pwd ran", lambda: re.search(r"^\$ pwd\n/", core.pane(), re.M))
    phone.expect(r"^work/0\.0: .*\$ pwd\|/", "the pane shows it")
    phone.shot("sent")
    relay.says_claude = True
    phone.pick("Back")
    phone.expect("^" + phone.lp + r"\* Claude", "the list says claude", after=1)
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content", after=n)
    phone.pick("Commands")
    phone.expect(r"^Commands 24$", "the slash commands", after=n)
    phone.key("Down", "Down", "Down")  # /rename
    phone.click("select")
    phone.expect(r"^Reply$", "waits in Reply", after=n)
    phone.shot("rename")
    sent = [r for r in relay.requests if r["method"] == "POST"]
    check(len(sent) == 2 and sent[0]["body"] == b'{"text":"pwd"}' and sent[1]["body"] == b'{"key":"Enter"}', f"posted: {[r['body'] for r in sent]}")


@test("F45", "+ session from the host's line, + pane beside or below, Close: each where the host allows it, with its confirm list",
      "e2e-ui", profiles=("midp2",))
def f45(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, sessions=True, close=True, flags="sessions|close|mail")
    phone.expect(r"^Panes: ", "the list")
    phone.pick_list("+ session", PANES_MENU_PLUS)
    phone.expect(r"^Session " + HOST + "$", "the box")
    phone.type("scratch")
    phone.shot("session")
    phone.click("right")  # Start
    phone.expect(r"^Session 201$", "started")
    # The session's pane is titled with the machine's name by tmux, so the list is not read for it.
    phone.expect(r"^View " + HOST + r"/scratch/0\.0 writable", "its first pane opened")
    phone.expect(r"^scratch/0\.0: ", "content")
    phone.pick("Back", MENU_WITH_CLOSE)
    n = len(phone.trace())
    phone.expect(r"^Panes: ", "the list", after=n - 1)
    # The new session sorts first, so the cursor is on its pane.
    phone.pick_list("+ pane", PANES_MENU_PLUS)
    phone.expect(r"^Confirm New pane beside ", "the question")
    phone.shot("split")
    phone.key("Down")  # Below
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^Split 201$", "split", after=n)
    phone.expect(r"^View " + HOST + r"/scratch/0\.1 writable", "the new pane opened", after=n)
    phone.expect(r"^scratch/0\.1: ", "its content", after=n)
    split = [r for r in relay.requests if r["path"].endswith("/panes") and r["method"] == "POST"]
    check(len(split) == 1 and split[0]["path"] == f"/v1/windows/{HOST}/scratch/0/panes" and split[0]["body"] == b'{"direction":"v"}',
          f"the split: {[(r['path'], r['body']) for r in split]}")
    phone.pick("Close", MENU_WITH_CLOSE)
    phone.expect(r"^Confirm Close the pane on " + HOST, "the question")
    phone.shot("close")
    n = len(phone.trace())
    phone.click("select")  # Close
    phone.expect(r"^Close 204$", "closed", after=n)
    shown = phone.expect(r"^Panes: ", "the list again", after=n)
    rows = [r for r in shown[7:].split("|") if r and not r.startswith("= ")]
    check(len(rows) == 2 and "split-pane" not in shown and "new-pane" in shown, f"the list after the close: {shown!r}")
    phone.shot("closed")
    # On a host line + pane asks for a pane first; on a host without the flag + session says so.
    phone.key("Up")
    phone.pick_list("+ pane", PANES_MENU_PLUS)
    phone.expect(r"^Alert: Pick a writable pane first", "a line is no pane")
    dismiss(phone)
    relay.hosts_flags = {HOST: "mail"}
    n = len(phone.trace())
    phone.click("right")  # Refresh
    phone.expect(r"^Panes: ", "the list read again", after=n)
    time.sleep(1)
    # The list read again has the host's line chosen: a pane first. (Checked from here on only: the Confirm
    # of the + pane before would match as well, and once did, while this pick met the host's line.)
    phone.key("Down")
    n = len(phone.trace())
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Confirm New pane", "+ pane needs no flag", after=n)
    phone.menu(0)  # Back
    posts = [r for r in relay.requests if r["method"] == "POST"]
    check(len(posts) == 3, f"{len(posts)} writes, expected the session, the split and the close")


@test("F46", "What waits under a parked pane: zz ! in the list, the inbox and the overlay (2.0); zz alone on the 1.0 build", "e2e-ui")
def f46(run, name, profile):
    def park(core):
        parked(core)
        core.notify("permission", "run it?")
        time.sleep(1.2)
    core, relay, phone, tok = setup(run, name, profile, write=None, before=park)
    phone.expect(r"^Panes: ", "the list without the column")
    relay.pending = {f"{HOST}/work/0.0": "permission"}
    n = len(phone.trace())
    phone.click("right")  # Refresh, with the column
    want = " zz ! test-pane (bash)|" if profile == "midp2" else " zz test-pane (bash)|"
    phone.expect("^" + phone.lp + re.escape(want) + "$", "the mark with what waits under it", after=n)
    phone.shot("under")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content")
    phone.click("pound")
    phone.expect(r"^Info on italic:   zz ! test-pane \(bash\) read-only$" if profile == "midp2" else r"^Info on$", "the overlay")
    time.sleep(1)
    phone.shot("overlay")
    if profile == "midp2":
        phone.click("pound")
        phone.click("k9")
        phone.expect(r"^Inbox: zz ! test-pane \(bash\): run it\?\|$", "the inbox row")
        phone.shot("inbox")


def no_writes(relay):
    """Nothing but reads reached the relay."""
    return [f"{r['method']} {r['path']}" for r in relay.requests if r["method"] != "GET"]


@test("S30", "A late answer is nobody's: a read the phone gave up on lands after another pane was opened, and is dropped",
      "e2e-security")
def s30(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="late", before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.click("select")  # the first pane: the relay holds its read past the phone's patience
    phone.expect(r"^View " + HOST + r"/work/0\.0 writable", "the view")
    time.sleep(2)
    check(all(r == "" for r in phone.rows()), f"rows drawn before any answer: {phone.rows()}")
    check(not any(l.startswith("work/0.0: ") for l in phone.trace()), "content traced before any answer")
    phone.shot("blank")
    phone.expect(r"^Alert: No answer from the server", "the give-up", timeout=55)
    dismiss(phone)
    time.sleep(1)  # a menu opened right after the alert has picked the wrong entry
    n = len(phone.trace())
    phone.pick("Back")
    phone.expect(r"^Panes: ", "the list again", after=n)
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable", "the second pane's view", after=n)
    phone.expect(r"^work/0\.1: ", "its rows", after=n)
    wait_for("the late answer sent", lambda: relay.answered_late, 40)
    time.sleep(2)
    check(not any("LATE ANSWER" in l for l in phone.trace()), "the late answer reached a view")
    check(not any(l.startswith("work/0.0: ") for l in phone.trace()), "the first pane's rows were traced")
    rows = phone.rows()
    check(any(r.strip() for r in rows) and not any("LATE" in r for r in rows), f"the screen: {rows}")
    check(not no_writes(relay), f"something was written: {no_writes(relay)}")
    phone.shot("other")


@test("S31", "A relay that forges the desk: a path up, a stranger's pane, 300 letters with control characters, a window that is a path",
      "e2e-security", profiles=("midp2",))
def s31(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-desk", before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    for want in ("../../admin", "bob-desktop/work/0.0", "a" * 64, "../."):
        n = len(phone.trace())
        phone.pick_list("Desk")
        phone.expect(r"^Desk " + re.escape(want), "the forged pick read", after=n)
        phone.expect(r"^Alert: The desk's pane is not in the list", "nothing opened", after=n)
        check(not any(l.startswith("View ") for l in phone.trace()[n:]), "a pane opened on a forged desk")
        dismiss(phone)
    phone.shot("forged")
    check(not no_writes(relay), f"something was written: {no_writes(relay)}")
    paths = {r["path"].split("?")[0] for r in relay.requests}
    check(paths <= {"/v1/desk", "/v1/hosts", "/v1/panes"}, f"paths asked for: {paths}")


@test("S32", "A read-only token on one pane: the hub keeps the desk's other panes from it, and the phone opens what is left, read-only",
      "e2e-security", profiles=("midp2",))
def s32(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, read=f"{HOST}/work/0.0", write=None, before=second_pane)
    phone.expect(r"^Panes: .*test-pane", "the one pane")
    owner = core.token()
    status, body = core.desk(owner, {"view": "panes", "panes": [f"{HOST}/work/0.0", f"{HOST}/work/0.1"],
                                     "focused": f"{HOST}/work/0.1", "arrangement": "row"})
    check(status == 200, f"the owner's desk refused: {status} {body[:80]}")
    n = len(phone.trace())
    phone.pick_list("Desk")
    phone.expect(r"^Desk " + HOST + r"/work/0\.0$", "the focus the token may not read is gone; the first pane left", after=n)
    phone.expect(r"^View " + HOST + r"/work/0\.0 read-only", "opened read-only", after=n)
    phone.expect(r"^work/0\.0: ", "its rows", after=n)
    check(not any("work/0.1" in l for l in phone.trace()), "the other pane's address reached the phone")
    check(not no_writes(relay), f"something was written: {no_writes(relay)}")
    phone.shot("reader")


@test("F47", "A pane that is gone closes with a word and the list is read again: on a refresh, and on a key sent", "e2e-ui")
def f47(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable", "the second pane")
    phone.expect(r"^work/0\.1: ", "its rows")
    core.tmux_cmd("kill-pane", "-t", "work:0.1")
    time.sleep(1.5)  # the hub lists from a one-second cache
    n = len(phone.trace())
    phone.click("k1")  # refresh
    phone.expect(r"^Alert: This pane is gone", "the word", after=n)
    shown = phone.expect(r"^Panes: ", "the list again", after=n)
    check("test-pane-2" not in shown, f"the dead pane still listed: {shown!r}")
    phone.shot("gone")
    dismiss(phone)
    # Once more with a key: the hub refuses the input of a pane that is not there.
    second_pane(core)
    time.sleep(1.5)
    n = len(phone.trace())
    phone.click("right")  # Refresh
    phone.expect(r"^Panes: .*test-pane-2", "two panes again", after=n)
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^work/0\.1: ", "its rows", after=n)
    core.tmux_cmd("kill-pane", "-t", "work:0.1")
    time.sleep(1.5)
    n = len(phone.trace())
    phone.click("k0")  # Keys
    phone.expect(r"^Keys$", "the keys", after=n)
    phone.click("select")  # Enter
    phone.expect(r"^Alert: This pane is gone", "the word after the key", after=n)
    shown = phone.expect(r"^Panes: ", "the list once more", after=n)
    check("test-pane-2" not in shown, f"the dead pane still listed: {shown!r}")


@test("F48", "While a pane view has nothing of its own it shows the warm-up (2.0) or a blank box (1.0), never another screen", "e2e-ui",
      profiles=("midp1", "midp2", ("midp2", "e90")))
def f48(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="slow")
    phone.expect(r"^Panes: .*test-pane", "pane list")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.0", "the view")
    time.sleep(1.2)
    phone.shot("warm-up" if profile == "midp2" else "blank")
    check(not any(l.startswith("work/0.0: ") for l in phone.trace()), "rows traced before the answer")
    check(all(r == "" for r in phone.rows()), f"rows drawn before the answer: {phone.rows()}")
    if profile == "midp2":
        phone.expect(r"^Warm-up$", "the tube coming on")
    phone.expect(r"^work/0\.0: ", "the rows", timeout=10)
    if profile == "midp2":
        lines = phone.trace()
        check(lines.index("Warm-up") < next(i for i, l in enumerate(lines) if l.startswith("work/0.0: ")), "the warm-up came after the rows")
    phone.shot("rows")


@test("F49", "Desk on the list's menu opens the desk's focused pane; without a focus the first; a window desk its first pane; an empty desk says so",
      "e2e-ui", profiles=("midp2",))
def f49(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.pick_list("Desk")
    phone.expect(r"^Desk empty$", "nothing written yet")
    phone.expect(r"^Alert: The desk is empty", "said so")
    phone.shot("empty")
    dismiss(phone)
    # Each desk another client wrote is opened by a phone started on the list, as the owner picks it up.
    for desk, want in (({"view": "panes", "panes": [f"{HOST}/work/0.0", f"{HOST}/work/0.1"], "focused": f"{HOST}/work/0.1",
                         "arrangement": "row"}, "0.1"),
                       ({"view": "panes", "panes": [f"{HOST}/work/0.1", f"{HOST}/work/0.0"]}, "0.1"),
                       ({"view": "window", "window": f"{HOST}/work/0"}, "0.0")):
        status, body = core.desk(tok, desk)
        check(status == 200, f"the desk refused: {status} {body[:80]}")
        phone.close()
        phone = Phone(run, name, profile, {"Muxway-Server": relay.url, "Muxway-Token": tok})
        run.cleanups.append(phone.close)
        phone.expect(r"^Panes: .*test-pane-2", "the list")
        phone.pick_list("Desk")
        phone.expect(r"^View " + HOST + r"/work/" + want.replace(".", r"\.") + " writable", f"the desk's pane {want} opened")
        phone.expect(r"^work/" + want.replace(".", r"\.") + ": ", "its rows")
        if desk["view"] == "panes" and "focused" in desk:
            phone.shot("focused")
    check(not no_writes(relay), f"the phone wrote something: {no_writes(relay)}")


def marked_third(core):
    """Three panes, the third with a marker on its screen that must never show under another pane's title."""
    three_panes(core)
    core.tmux_cmd("send-keys", "-t", "work:0.2", "-l", "echo STRANGER-ROWS")
    core.tmux_cmd("send-keys", "-t", "work:0.2", "Enter")


@test("S33", "After the host renumbers, the view draws nothing of the pane that took its address, follows its own pane by id, and a key reaches it",
      "e2e-security", profiles=("midp2",))
def s33(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=marked_third)
    own, other = core.pane_id("work:0.1"), core.pane_id("work:0.2")
    phone.expect(r"^Panes: .*test-pane-3", "three panes")
    phone.shot("panes")
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable " + re.escape(own) + "$", "the second pane, known by its id")
    phone.expect(r"^work/0\.1: ", "its rows")
    phone.shot("pane")
    # The first pane closes: the host renumbers, and work/0.1 is the third pane now.
    core.tmux_cmd("kill-pane", "-t", "work:0.0")
    time.sleep(2)
    n = len(phone.trace())
    phone.click("k1")  # refresh
    phone.expect(r"^Stranger " + re.escape(other) + " at " + HOST + r"/work/0\.1$", "the stranger seen", after=n)
    phone.expect(r"^Follow " + re.escape(own) + " " + HOST + r"/work/0\.1 " + HOST + r"/work/0\.0$", "the follow", after=n)
    phone.expect(r"^work/0\.0: ", "its own rows at the new address", after=n)
    time.sleep(1)
    check(not any(l.startswith("work/0.1: ") for l in phone.trace()[n:]), "the stranger's rows were traced as the view's")
    check(not any("STRANGER" in l for l in phone.trace()[n:]), "the stranger's rows reached the trace")
    check(not any("STRANGER" in r for r in phone.rows()), f"the stranger's rows on the screen: {phone.rows()}")
    phone.shot("followed")
    # A key after the renumber goes to the pane the owner sees, never to the pane that took its address.
    m = len(relay.requests)
    phone.click("k0")  # Keys
    phone.expect(r"^Keys$", "the keys", after=n)
    phone.click("select")  # Enter
    wait_for("the key posted", lambda: any(r["method"] == "POST" for r in relay.requests[m:]), 10)
    time.sleep(1)
    posts = [r["path"] for r in relay.requests[m:] if r["method"] == "POST"]
    check(len(posts) == 1 and re.match(f"/v1/panes/{HOST}/work/0.0/input" + echo_query(profile), posts[0]), f"posted: {posts}")
    check(not any("work/0.1" in r["path"] for r in relay.requests[m:]), "the old address asked for after the follow")
    check(not pane_reads(relay, m), f"the pane was read after the key, whose answer carried the screen: {pane_reads(relay, m)}")


@test("S34", "A relay that forges Muxway-Pane: a header that is no id is unknown and the rows are the hub's; a stranger's id ends the view with a word, in two reads, nothing written",
      "e2e-security", profiles=("midp2",))
def s34(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-pane")
    own = core.pane_id("work:0.0")
    open_pane(phone)  # the first read answers with ../x in the header
    for lie in ("%abc", "three hundred digits"):
        n = len(phone.trace())
        phone.click("k1")
        phone.expect(r"^work/0\.0: ", f"rows drawn under the header {lie}", after=n)
    check(not any(l.startswith("Stranger") for l in phone.trace()), "a header that is no id was taken for a pane")
    n, m = len(phone.trace()), len(relay.requests)
    phone.click("k1")  # a well-formed id of a pane the list does not hold, from here on
    phone.expect(r"^Stranger %999999 at " + HOST + r"/work/0\.0$", "the forged id seen", after=n)
    phone.expect(r"^Follow " + re.escape(own) + " " + HOST + r"/work/0\.0 " + HOST + r"/work/0\.0$", "the list names the pane where it was", after=n)
    phone.expect(r"^Alert: This pane is gone", "the end after the second stranger", after=n)
    phone.shot("forged")
    check(not any(l.startswith("work/0.0: ") for l in phone.trace()[n:]), "rows of a forged answer were drawn")
    reads = [r["path"] for r in relay.requests[m:] if r["path"].startswith(f"/v1/panes/{HOST}/")]
    check(len(reads) == 2, f"reads after the lie: {reads}")
    check(not no_writes(relay), f"something was written: {no_writes(relay)}")
    paths = {r["path"].split("?")[0] for r in relay.requests}
    check(paths <= {"/v1/hosts", "/v1/panes", f"/v1/panes/{HOST}/work/0.0"}, f"paths asked for: {paths}")


@test("S35", "A relay that answers an input itself: a megabyte with control characters is cut and filtered; a stranger's Muxway-Pane draws nothing, one listing and one read follow; nothing written but the keys",
      "e2e-security", profiles=("midp2",))
def s35(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="lie-input")
    own = core.pane_id("work:0.0")
    open_pane(phone)
    m = len(relay.requests)
    # The first key's answer: a megabyte of x with control characters. Cut at 32 KiB, filtered, drawn; the app stays up.
    n = len(phone.trace())
    phone.click("k0")  # Keys
    phone.expect(r"^Keys$", "the keys", after=n)
    phone.click("select")  # Enter
    shown = phone.expect(r"^work/0\.0: x", "the big answer drawn, cut", after=n)
    check(len(shown) < 40000, f"more than 32 KiB drawn: {len(shown)} characters")
    check("\x1b" not in shown and "\x07" not in shown, "control characters reached the view")
    phone.shot("big")
    # The second: a screen marked FORGED under a stranger's id. Nothing of it drawn; the list, one read, its own rows.
    n = len(phone.trace())
    phone.click("k0")
    phone.expect(r"^Keys$", "the keys again", after=n)
    k = len(relay.requests)
    phone.click("select")
    phone.expect(r"^Stranger %999999 at " + HOST + r"/work/0\.0$", "the forged id seen", after=n)
    phone.expect(r"^Follow " + re.escape(own) + " " + HOST + r"/work/0\.0 " + HOST + r"/work/0\.0$", "the list names the pane where it was", after=n)
    phone.expect(r"^work/0\.0: \$", "its own rows read once more", after=n)
    time.sleep(1)
    check(not any("FORGED" in l for l in phone.trace()[n:]), "the forged screen reached the trace")
    check(not any("FORGED" in r for r in phone.rows()), f"the forged screen on the screen: {phone.rows()}")
    reads = [r["path"].split("?")[0] for r in relay.requests[k:] if r["method"] == "GET"]
    check(reads == ["/v1/hosts", "/v1/panes", f"/v1/panes/{HOST}/work/0.0"], f"asked after the forged answer: {reads}")
    phone.shot("forged")
    # The third: the hub's own answer, drawn at once.
    n, k = len(phone.trace()), len(relay.requests)
    phone.click("k0")
    phone.expect(r"^Keys$", "the keys once more", after=n)
    phone.click("select")
    phone.expect(r"^work/0\.0: \$", "the hub's screen from the key's answer", after=n)
    time.sleep(1)
    check(not pane_reads(relay, k), f"the pane was read after the key: {pane_reads(relay, k)}")
    phone.shot("own")
    sent = inputs(relay, m)
    check(len(sent) == 3 and all(re.search(echo_query(profile), p) for p in sent), f"posted: {sent}")
    check(no_writes(relay) == [f"POST {p}" for p in sent], f"something else was written: {no_writes(relay)}")


@test("F50", "Auto on: the poll after a renumber follows the pane to its new address by itself, with no key pressed", "e2e-ui",
      profiles=("midp2",))
def f50(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, props={"Muxway-Refresh": "2"}, before=marked_third)
    own = core.pane_id("work:0.1")
    phone.expect(r"^Panes: .*test-pane-3", "three panes")
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable", "the second pane")
    phone.expect(r"^work/0\.1: ", "its rows")
    phone.pick("Auto")
    phone.expect(r"^Alert: Auto refresh every 2 s", "auto on")
    dismiss(phone)
    time.sleep(3)  # a poll or two with If-None-Match, answered 304 with the pane's own id
    core.tmux_cmd("kill-pane", "-t", "work:0.0")
    n = len(phone.trace())
    phone.expect(r"^Follow " + re.escape(own) + " " + HOST + r"/work/0\.1 " + HOST + r"/work/0\.0$", "the follow without a key", after=n, timeout=15)
    phone.expect(r"^work/0\.0: ", "its rows at the new address", after=n)
    time.sleep(1)
    check(not any(l.startswith("work/0.1: ") or "STRANGER" in l for l in phone.trace()[n:]), "the stranger's rows reached the view")
    check(not any("STRANGER" in r for r in phone.rows()), f"the stranger's rows on the screen: {phone.rows()}")
    phone.shot("followed")


@test("F51", "An inbox row opens its pane by id: after a renumber the phone's stale list still opens the pane the row names", "e2e-ui",
      profiles=("midp2",))
def f51(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=marked_third)
    own = core.pane_id("work:0.1")
    phone.expect(r"^Panes: .*test-pane-3", "three panes: the list the phone holds from here on")
    core.notify("question", "deploy?", "work:0.1")
    core.tmux_cmd("kill-pane", "-t", "work:0.0")  # the asking pane is work/0.0 now; the phone's list says work/0.1
    time.sleep(2)
    n = len(phone.trace())
    phone.pick_list("Inbox")
    phone.expect(r"^Inbox: .*deploy\?", "the row, at the pane's new address", after=n)
    phone.shot("inbox")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.1 writable " + re.escape(own) + "$", "opened by its id from the stale list", after=n)
    phone.expect(r"^Follow " + re.escape(own) + " " + HOST + r"/work/0\.1 " + HOST + r"/work/0\.0$", "followed to where the hub has it", after=n)
    phone.expect(r"^work/0\.0: ", "its rows", after=n)
    check(not any(l.startswith("work/0.1: ") or "STRANGER" in l for l in phone.trace()[n:]), "the stranger's rows reached the view")
    phone.shot("opened")


# --- runner -------------------------------------------------------------------------

@test("F52", "An older hub answers an input with 204, a WAP relay with 200 ok: the phone reads the pane as before and never draws the ok", "e2e-ui")
def f52(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, mode="old-hub")
    open_pane(phone)
    # A key: asked with the screen, answered 204 by the older hub; the read of before follows.
    n, m = len(phone.trace()), len(relay.requests)
    phone.click("k0")  # Keys
    phone.expect(r"^Keys$", "the keys", after=n)
    phone.click("select")  # Enter
    phone.expect(r"^work/0\.0: ", "the rows from the read after the key", after=n)
    time.sleep(1)
    sent = inputs(relay, m)
    check(len(sent) == 1 and re.search(echo_query(profile), sent[0]), f"posted: {sent}")
    check(len(pane_reads(relay, m)) == 1, f"reads after the key: {pane_reads(relay, m)}")
    check(" -> 204 " in (run.out / "logs" / name / "relay.log").read_text(), "the older hub's 204 never came")
    phone.shot("old-hub")
    # The WAP way: the 204 becomes 200 ok without an ETag. The ok is no screen; the read of before follows.
    relay.mode = "wap"
    phone.click("k5")  # Reply
    phone.type("echo w-$(expr 1 + 2)")
    n, m = len(phone.trace()), len(relay.requests)
    phone.click("right")  # Send
    wait_for("echo output", lambda: "w-3" in core.pane())
    phone.expect(r"^work/0\.0: .*w-3", "the rows from the read after the Enter", after=n)
    time.sleep(1)
    sent = inputs(relay, m)
    check(len(sent) == 2 and sent[0].endswith("/input") and re.search(echo_query(profile), sent[1]), f"posted: {sent}")
    check(len(pane_reads(relay, m)) == 1, f"reads after the Enter: {pane_reads(relay, m)}")
    check(not any(re.match(r"^work/0\.0: ok$", l) for l in phone.trace()[n:]), "the relay's ok was drawn as the screen")
    phone.shot("wap")


# --- brief answers, projects, the quiet check, where a pane starts -------------------

def input_bodies(relay, since=0):
    """The bodies of the inputs posted since the n-th request, as the phone wrote them."""
    return [r["body"] for r in relay.requests[since:] if r["method"] == "POST" and r["path"].split("?")[0].endswith("/input")]


def reply(phone, text, after=0):
    """Reply on the open pane: the text, then Send."""
    phone.click("right")  # Reply
    phone.expect(r"^Reply$", "the reply box", after=after)
    phone.type(text)
    phone.click("right")  # Send


def back_and_open(phone, row):
    """Back to the list, which is read again, and into its first pane once more."""
    n = len(phone.trace())
    phone.pick("Back")
    phone.expect(r"^Panes: .*" + row, "the list again", after=n)
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "content", after=n)
    time.sleep(1)


@test("S36", "Brief goes only where it may: not to a shell, not to a host without the flag, never with a key; a hub that does not know the field refuses and nothing is typed",
      "e2e-security")
def s36(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile)
    wide = profile == "midp2"
    claude = r"Claude · test-pane" if wide else r"test-pane \(claude\)"
    open_pane(phone)
    # A shell pane on a host that lists the flag: a text is a text.
    m = len(relay.requests)
    reply(phone, "echo a1")
    wait_for("the first text", lambda: "a1" in core.pane())
    time.sleep(1.5)
    check(input_bodies(relay, m) == [b'{"text":"echo a1"}', b'{"key":"Enter"}'], f"to a shell: {input_bodies(relay, m)}")
    # Claude, the list says, on a host whose flags lack brief: no flag either, and no setting to offer.
    relay.says_claude = True
    relay.hosts_flags = {HOST: "mail|later"}
    back_and_open(phone, claude)
    m = len(relay.requests)
    reply(phone, "echo b2")
    wait_for("the second text", lambda: "b2" in core.pane())
    time.sleep(1.5)
    check(input_bodies(relay, m) == [b'{"text":"echo b2"}', b'{"key":"Enter"}'], f"to a host without the flag: {input_bodies(relay, m)}")
    # A relay that claims the flag for a hub that does not know the field: the hub's refusal in words, nothing typed.
    relay.hosts_flags = {HOST: "mail|later|brief"}
    relay.refuse_brief = True
    back_and_open(phone, claude)
    m = len(relay.requests)
    n = len(phone.trace())
    reply(phone, "echo c3", after=n)
    if wide:
        phone.expect(r"^Alert: The hub refused the request", "the refusal said", after=n)
        phone.shot("refused")
        dismiss(phone)
        check(input_bodies(relay, m) == [b'{"text":"echo c3","brief":true}'], f"after the refusal: {input_bodies(relay, m)}")
        check("c3" not in core.pane(), "a refused text was typed")
    else:
        wait_for("the third text", lambda: "c3" in core.pane())
        time.sleep(1.5)
        check(input_bodies(relay, m) == [b'{"text":"echo c3"}', b'{"key":"Enter"}'], f"the small build sent: {input_bodies(relay, m)}")
    # A key never carries it, Claude pane and flag and all.
    m = len(relay.requests)
    n = len(phone.trace())
    phone.click("k0")  # Keys
    phone.expect(r"^Keys$", "the keys", after=n)
    phone.click("select")  # Enter
    wait_for("the key posted", lambda: input_bodies(relay, m), 10)
    time.sleep(1)
    check(input_bodies(relay, m) == [b'{"key":"Enter"}'], f"a key: {input_bodies(relay, m)}")
    check(not any(b"brief" in b for b in input_bodies(relay) if b'"key"' in b), "a key carried brief")
    if wide:
        # Where no host lists the flag the setting is not there to be set.
        relay.hosts_flags = {HOST: "mail|later"}
        back_and_open(phone, claude)
        n = len(phone.trace())
        phone.pick("Settings")
        phone.expect(r"^Brief not offered$", "no setting without the flag", after=n)
        phone.shot("settings")
    else:
        check(not any(b"brief" in b for b in input_bodies(relay)), "the small build sent brief")


def colour_cells(relay, cells):
    """Forged cells of the listing: {pane index: (done_at, colour)}."""
    for pane, (done, colour) in cells.items():
        relay.cells[(f"{HOST}/work/0.{pane}", 11)] = done
        relay.cells[(f"{HOST}/work/0.{pane}", 12)] = colour


@test("S37", "A relay that forges the colour and done columns: a name in capitals, 300 letters, control characters, a time of letters; no bar, no mark",
      "e2e-security")
def s37(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=three_panes, says_claude=True)
    colour_cells(relay, {0: ("17x", "Cyan"), 1: ("9" * 300, "c" * 300), 2: ("-1", "\x1b[2J../x")})
    phone.expect(r"^Panes: .*test-pane-3", "pane list")
    n = len(phone.trace())
    phone.click("right")  # Refresh: the forged cells from the first read on
    shown = phone.expect(r"^Panes: .*test-pane-3", "the forged list", after=n)
    labels = panes_shown(phone)
    if profile == "midp2":
        check(labels == ["* Claude · test-pane", "* Claude · test-pane-2", "* Claude · test-pane-3"], f"rows: {labels!r}")
        hues = [l for l in phone.trace()[n:] if l.startswith("Hues:")]
        check(hues and hues[-1] == "Hues: - - -", f"a forged colour was taken: {hues}")
    else:
        check(labels == ["* test-pane (claude)", "* test-pane-2 (claude)", "* test-pane-3 (claude)"], f"rows: {labels!r}")
        check(not any(l.startswith("Hues:") for l in phone.trace()), "the small build traced colours")
    check(all(c >= " " for c in shown), f"a control character on the list: {shown!r}")
    phone.shot("forged")
    # A colour that is one, on a row whose directory the hub never told: drawn as the relay says, nothing more.
    colour_cells(relay, {0: ("1767225600", "cyan")})
    n = len(phone.trace())
    phone.click("right")  # Refresh
    phone.expect(r"^Panes: .*test-pane-3", "the list again", after=n)
    labels = panes_shown(phone)
    if profile == "midp2":
        check(labels[0] == "*.Claude · test-pane" and labels[1:] == ["* Claude · test-pane-2", "* Claude · test-pane-3"], f"rows: {labels!r}")
        check([l for l in phone.trace()[n:] if l.startswith("Hues:")][-1] == "Hues: cyan - -", "the colour named")
    else:
        check(labels == ["* test-pane (claude)", "* test-pane-2 (claude)", "* test-pane-3 (claude)"], f"rows: {labels!r}")
    phone.shot("one-colour")
    check(not any(r["method"] == "POST" for r in relay.requests), f"something was posted: {[r['path'] for r in relay.requests]}")


def project_panes(core):
    """Four panes: the project, a pane outside every root (told no directory), another directory, the project again."""
    (core.preview / "other").mkdir()
    for i, where in enumerate(("/", core.preview / "other", core.preview / "project"), start=1):
        core.tmux_cmd("split-window", "-t", f"work:0.{i - 1}", "-c", str(where), "bash --norc --noprofile")
        core.tmux_cmd("select-layout", "-t", "work:0", "tiled")
        core.tmux_cmd("select-pane", "-t", f"work:0.{i}", "-T", f"test-pane-{i + 1}")
        core.cli("expose", "--tmux-name", core.tmux, "-t", f"work:0.{i}", "--write")


LISTED = ["test-pane (bash)", "test-pane-2 (bash)", "test-pane-3 (bash)", "test-pane-4 (bash)"]


@test("S38", "A reader's list is unchanged: told no directory, it sees no group and no colour", "e2e-security")
def s38(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, write=None, preview=True, before=project_panes)
    phone.expect(r"^Panes: .*test-pane-4", "pane list")
    rows = core.listing(tok)
    check(all(len(f) == 13 and f[8] == "" and f[12] == "" for f in rows.values()), f"the hub told a reader a directory or a colour: {rows}")
    check(panes_shown(phone) == ["  " + l for l in LISTED], f"a reader's rows: {panes_shown(phone)!r}")
    if profile == "midp2":
        check([l for l in phone.trace() if l.startswith("Hues:")][-1] == "Hues: - - - -", "a reader was shown a colour")
    check("/project" not in "".join(phone.trace()) and "/other" not in "".join(phone.trace()), "a folder reached the phone")
    phone.shot("reader")
    check(not any(r["method"] == "POST" for r in relay.requests), f"something was posted: {[r['path'] for r in relay.requests]}")


def splits(relay, since=0):
    return [r["body"] for r in relay.requests[since:] if r["method"] == "POST" and r["path"].endswith("/panes")]


def pane_count(core):
    return len(core.tmux_cmd("list-panes", "-s", "-t", "work").splitlines())


@test("S39", "A relay that claims cwd, home and starters the host has not got: the pick is sent, the hub's refusal is said and nothing is made; without the flags no field is sent",
      "e2e-security", profiles=("midp2",))
def s39(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, flags="mail|cwd|home|start=claude,sh,../x,claude --resume")
    phone.expect("^" + phone.lp + r"\* test-pane", "the list")
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    # No directory was told, so home is all there is to ask; of the starters only a word of the list stays.
    phone.expect(r"^Where Here\|Home$", "where")
    phone.shot("where")
    phone.key("Down")
    phone.click("select")  # Home
    phone.expect(r"^What Shell\|Claude$", "what")
    phone.shot("what")
    phone.key("Down")
    phone.click("select")  # Claude
    phone.expect(r"^Confirm New pane in home with Claude beside test-pane \(bash\)\?$", "the question")
    n = len(phone.trace())
    phone.click("select")  # Beside
    phone.expect(r"^Split 400$", "refused", after=n)
    phone.expect(r"^Alert: The host refused it\. Nothing was made\.$", "said so", after=n)
    phone.shot("refused")
    check(splits(relay) == [b'{"direction":"h","home":true,"start":"claude"}'], f"the split: {splits(relay)}")
    check(pane_count(core) == 1, f"{pane_count(core)} panes after a refused split")
    dismiss(phone)
    # The same host as its hub lists it: nothing to ask, and the body of every split before this.
    relay.hosts_flags = {HOST: "mail"}
    n = len(phone.trace())
    phone.click("right")  # Refresh
    phone.expect("^" + phone.lp + r"\* test-pane", "the list again", after=n)
    time.sleep(2.5)  # the hub takes one creation in two seconds, a refused one counted
    m = len(relay.requests)
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Confirm New pane beside test-pane \(bash\)\?$", "nothing asked", after=n)
    phone.click("select")  # Beside
    phone.expect(r"^Split 201$", "made", after=n)
    check(splits(relay, m) == [b'{"direction":"h"}'], f"the plain split: {splits(relay, m)}")
    check(not any(l.startswith(("Where ", "What ")) for l in phone.trace()[n:]), "a host with nothing to ask was asked")
    check(pane_count(core) == 2, f"{pane_count(core)} panes")


@test("F54", "Brief answers: on by default, the text carries the wish and Enter does not; turned off in Settings, and kept off across a restart", "e2e-ui")
def f54(run, name, profile):
    logs = run.logs(name)
    core = Core(run, run.binary, logs).start()
    run.cleanups.append(core.close)
    tok = core.token()
    relay = Relay(core.url, logs, "normal")
    relay.says_claude = True
    run.cleanups.append(relay.close)
    home = Path(run.tmp) / f"home-{name}-{profile}"
    home.mkdir()
    props = {"Muxway-Server": relay.url, "Muxway-Token": tok}
    phone = Phone(run, name, profile, props, home=home)
    run.cleanups.append(phone.close)
    wide = profile == "midp2"
    listed = core.get(tok, "/v1/hosts")[1]
    check("|brief|" in "|" + listed.split("\t")[2].strip() + "|", f"the test host does not list brief: {listed!r}")

    def opened(phone, after=0):
        phone.expect(r"^Panes: .*test-pane", "pane list", after=after)
        phone.click("select")
        phone.expect(r"^work/0\.0: ", "content", after=after)
        time.sleep(1)

    opened(phone)
    m = len(relay.requests)
    reply(phone, "echo hi-$(expr 40 + 2)")
    wait_for("the output", lambda: "hi-42" in core.pane())
    time.sleep(1.5)
    phone.shot("sent")
    want = b'{"text":"echo hi-$(expr 40 + 2)","brief":true}' if wide else b'{"text":"echo hi-$(expr 40 + 2)"}'
    check(input_bodies(relay, m) == [want, b'{"key":"Enter"}'], f"posted: {input_bodies(relay, m)}")
    if not wide:
        check(not any(l.startswith("Brief") for l in phone.trace()), "the small build has the setting")
        return
    # Off in Settings: the box after the three themes.
    n = len(phone.trace())
    phone.pick("Settings")
    phone.expect(r"^Brief on$", "the setting, on", after=n)
    phone.key(*(["Down"] * 13), confirm=False)  # server, token, width, refresh, three Text entries, four themes, two Keyboard entries, then the box
    phone.shot("settings")
    phone.click("select")
    phone.click("right")  # OK
    phone.expect(r"^Brief off$", "turned off", after=n)
    opened(phone, after=n)
    m = len(relay.requests)
    reply(phone, "echo second", after=n)
    wait_for("the second output", lambda: core.pane().count("second") == 2)
    time.sleep(1.5)
    check(input_bodies(relay, m) == [b'{"text":"echo second"}', b'{"key":"Enter"}'], f"posted with the setting off: {input_bodies(relay, m)}")
    phone.close()
    phone = Phone(run, name, profile, props, home=home)
    run.cleanups.append(phone.close)
    opened(phone)
    m = len(relay.requests)
    reply(phone, "echo third")
    wait_for("the third output", lambda: core.pane().count("third") == 2)
    time.sleep(1.5)
    check(input_bodies(relay, m) == [b'{"text":"echo third"}', b'{"key":"Enter"}'], f"posted after the restart: {input_bodies(relay, m)}")
    n = len(phone.trace())
    phone.pick("Settings")
    phone.expect(r"^Brief off$", "kept off across the restart", after=n)
    phone.shot("kept")


@test("F55", "The list by project: a directory's panes together inside their host, a pane without a directory last and unmarked; the hub's colour named, a pin followed, in the overlay too",
      "e2e-ui")
def f55(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, preview=True, before=project_panes)
    phone.expect(r"^Panes: .*test-pane-4", "pane list")
    rows = core.listing(tok)
    told = {a.rsplit(".", 1)[1]: (f[8], f[12]) for a, f in rows.items()}
    check(told["0"][0].endswith("/project") and told["3"][0] == told["0"][0] and told["2"][0].endswith("/other") and told["1"] == ("", ""),
          f"the hub's directories: {told}")
    check(told["0"][1] in COLOURS and told["2"][1] in COLOURS, f"the hub's colours: {told}")
    if profile == "midp1":
        check(panes_shown(phone) == ["* " + l for l in LISTED], f"the small build's rows: {panes_shown(phone)!r}")
        check(not any(l.startswith("Hues:") for l in phone.trace()), "the small build traced colours")
        phone.shot("listing-order")
        return
    want = ["* test-pane /project (bash)", "* test-pane-4 /project (bash)", "* test-pane-3 /other (bash)", "* test-pane-2 (bash)"]
    check(panes_shown(phone) == want, f"rows: {panes_shown(phone)!r}")
    hues = [l for l in phone.trace() if l.startswith("Hues:")][-1]
    check(hues == f"Hues: {told['0'][1]} {told['0'][1]} {told['2'][1]} -", f"colours: {hues!r}, the hub's {told}")
    phone.shot("projects")
    # The owner pins the project's colour from another client, and takes the other directory's away.
    pin = "mint" if told["0"][1] != "mint" else "pink"
    status, data = core.put(tok, "/v1/colours", {"colours": {told["0"][0]: pin, told["2"][0]: "none"}, "rev": 0})
    check(status == 200, f"the pin: {status} {data[:120]}")
    time.sleep(1.2)
    n = len(phone.trace())
    phone.click("right")  # Refresh
    phone.expect(r"^Panes: .*test-pane-4", "the list again", after=n)
    check(panes_shown(phone) == want, f"rows after the pin: {panes_shown(phone)!r}")
    hues = [l for l in phone.trace()[n:] if l.startswith("Hues:")][-1]
    check(hues == f"Hues: {pin} {pin} - -", f"colours after the pin: {hues!r}")
    phone.shot("pinned")
    # The second row is the project's other pane, the listing's fourth: the row opens the pane it names.
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^View " + HOST + r"/work/0\.3 writable", "the project's second pane")
    phone.expect(r"^work/0\.3: ", "its rows")
    phone.click("pound")
    phone.expect(r"^Info on: > test-pane-4 /project \(bash\) hue " + pin + "$", "the overlay names the colour")
    time.sleep(1)
    phone.shot("overlay")
    check(not any(r["method"] == "POST" for r in relay.requests), f"something was posted: {[r['path'] for r in relay.requests]}")


COLOURS = ["gold", "lemon", "lime", "green", "mint", "cyan", "azure", "blue", "violet", "magenta", "pink", "tan"]


@test("F56", "A turn that ended: the waiting mark, then the quiet one once the notice was seen; nothing in the inbox; a shell unmarked; a hub without the column as before",
      "e2e-ui")
def f56(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, says_claude=True)
    wide = profile == "midp2"
    name_ = "Claude · test-pane" if wide else "test-pane (claude)"
    phone.expect(r"^Panes: .*test-pane", "pane list")

    def listed(what):
        time.sleep(1.2)  # the hub lists from a one-second cache
        n = len(phone.trace())
        phone.click("right")  # Refresh
        phone.expect(r"^Panes: .*test-pane", what, after=n)
        return panes_shown(phone)

    core.notify("done", "finished")
    check(listed("waiting") == ["*v" + name_], f"a pane that waits: {panes_shown(phone)!r}")
    phone.shot("waiting")
    # The owner looks: a key into the pane clears the attention and leaves the turn's end.
    status, data = core.post(tok, f"/v1/panes/{HOST}/work/0.0/input", {"key": "Escape"})
    check(status == 204, f"the key: {status}")
    rows = listed("quiet")
    f = core.listing(tok)[f"{HOST}/work/0.0"]
    check(f[4] == "" and f[11].isdigit(), f"the hub's row: kind {f[4]!r}, done_at {f[11]!r}")
    check(rows == [("*." if wide else "* ") + name_], f"a turn that ended: {rows!r}")
    check(core.waiting(tok) == [], f"the inbox: {core.waiting(tok)}")
    phone.shot("quiet")
    if wide:
        # The list alone says it: the overlay has no mark.
        phone.click("select")
        phone.expect(r"^work/0\.0: ", "content")
        phone.click("pound")
        phone.expect(r"^Info on: > Claude · test-pane$", "the overlay without the mark")
        n = len(phone.trace())
        phone.pick("Back")
        phone.expect(r"^Panes: .*test-pane", "the list", after=n)
    # The same column on a shell's row says nothing.
    relay.says_claude = False
    check(listed("a shell") == ["* test-pane (bash)"], f"a shell: {panes_shown(phone)!r}")
    # A hub before the column ends the row at the pane's id.
    relay.says_claude = True
    relay.cut = 11
    check(listed("an older hub") == ["* " + name_], f"an older hub: {panes_shown(phone)!r}")
    relay.cut = 0
    check(listed("the column back") == [("*." if wide else "* ") + name_], f"the column back: {panes_shown(phone)!r}")
    # The CLI works again: the hub takes the time away.
    core.notify("working")
    check(listed("working") == ["* " + name_], f"working: {panes_shown(phone)!r}")
    check(not any(r["method"] == "POST" for r in relay.requests), f"the phone posted: {[r['path'] for r in relay.requests]}")


def other_pane(core):
    """A second pane in another directory under the root."""
    (core.preview / "other").mkdir()
    core.tmux_cmd("split-window", "-t", "work:0.0", "-c", str(core.preview / "other"), "bash --norc --noprofile")
    core.tmux_cmd("select-pane", "-t", "work:0.1", "-T", "test-pane-2")
    core.tmux_cmd("select-pane", "-t", "work:0.0")
    core.cli("expose", "--tmux-name", core.tmux, "-t", "work:0.1", "--write")


@test("F57", "+ pane asks where and what: another directory with Claude, home with the shell, here; each body, and each pane where it was asked for",
      "e2e-ui", profiles=("midp2",))
def f57(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, preview=True, home=True, starters=("claude", "codex"), before=other_pane)
    phone.expect(r"^Panes: .*test-pane-2", "the list")
    flags = core.get(tok, "/v1/hosts")[1].split("\t")[2].strip().split("|")
    check("cwd" in flags and "home" in flags and flags[-1] == "start=claude,codex", f"the host's flags: {flags}")
    project, other, home = str(core.preview / "project"), str(core.preview / "other"), str(core.dir / "home")

    def path_of(address):
        return core.tmux_cmd("display-message", "-p", "-t", address.replace("/", ":", 1), "#{pane_current_path}")

    def made(n):
        view = phone.expect(r"^View " + HOST + r"/work/0\.\d writable", "the new pane opened", after=n)
        return view.split()[1].split("/", 1)[1]

    # Another directory, with Claude, below.
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Where Here \S*/project\|\S*/other\|Home$", "where")
    phone.shot("where")
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^What Shell\|Claude\|Codex$", "what")
    phone.shot("what")
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^Confirm New pane in \S*/other with Claude beside test-pane /project \(bash\)\?$", "the question")
    phone.shot("confirm")
    phone.key("Down")  # Below
    n = len(phone.trace())
    phone.click("select")
    phone.expect(r"^Split 201$", "made", after=n)
    check(splits(relay) == [('{"direction":"v","dir":"' + other + '","start":"claude"}').encode()], f"the split: {splits(relay)}")
    first = made(n)
    wait_for("the stand-in started there", lambda: f"stand-in claude at {other}" in core.tmux_cmd("capture-pane", "-p", "-t", first.replace("/", ":", 1)))
    phone.shot("claude")
    # Home, with the shell. The cursor is on the pane just made, which stands in the other directory.
    time.sleep(2.5)  # one creation in two seconds
    n = len(phone.trace())
    phone.pick("Back")
    phone.expect(r"^Panes: ", "the list", after=n)
    m = len(relay.requests)
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Where Here \S*/other\|\S*/project\|Home$", "where, from the other directory", after=n)
    phone.key("Down", "Down")
    phone.click("select")  # Home
    phone.expect(r"^What Shell\|Claude\|Codex$", "what", after=n)
    phone.click("select")  # Shell
    phone.expect(r"^Confirm New pane in home beside ", "the question", after=n)
    n = len(phone.trace())
    phone.click("select")  # Beside
    phone.expect(r"^Split 201$", "made", after=n)
    check(splits(relay, m) == [b'{"direction":"h","home":true}'], f"the split: {splits(relay, m)}")
    second = made(n)
    wait_for("the pane at home", lambda: path_of(second) == home)
    # Here, with the shell: nothing is sent beyond the direction, and Back from a question asks nothing of the host.
    time.sleep(2.5)
    n = len(phone.trace())
    phone.pick("Back")
    phone.expect(r"^Panes: ", "the list", after=n)
    m = len(relay.requests)
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Where Here", "where", after=n)
    phone.menu(0)  # Back
    time.sleep(1)
    check(not splits(relay, m), f"Back from the question split: {splits(relay, m)}")
    k = len(phone.trace())
    phone.pick_list("+ pane", PANES_MENU_SPLIT)
    phone.expect(r"^Where Here", "where again", after=k)
    phone.click("select")  # Here
    phone.expect(r"^What Shell\|Claude\|Codex$", "what", after=n)
    phone.click("select")  # Shell
    phone.expect(r"^Confirm New pane beside ", "the question as it always was", after=n)
    n = len(phone.trace())
    phone.click("select")  # Beside
    phone.expect(r"^Split 201$", "made", after=n)
    check(splits(relay, m) == [b'{"direction":"h"}'], f"the split: {splits(relay, m)}")
    check(pane_count(core) == 5, f"{pane_count(core)} panes, expected the two and three made")


# --- two tiles ------------------------------------------------------------------------

WIDE = (("midp2", "e90"),)


def tile_menu(phone, split=True):
    """The writable pane's menu while two tiles are open (or, split=False, where a second fits)."""
    return harness.tiled(harness.PANE_MENU[phone.profile], split)


def pane_text(core, target):
    return core.tmux_cmd("capture-pane", "-p", "-t", target)


def ran(text, word):
    """True when a pane's screen holds the word on a row of its own: echo's output, not the line that was typed.
    The texts typed here have no shifted characters: the emulator loses those now and then after a change of screen."""
    return any(row.strip() == word for row in text.split("\n"))


def addr(pane):
    return HOST + "/work/" + pane.replace(".", r"\.")


def split(phone, second="0.1", downs=1):
    """From the first pane's view: Split, then the pick. The picked pane opens beside it, in the second place, with the focus."""
    phone.expect(r"^Tiles 1$", "Split offered on a wide screen")
    n = len(phone.trace())
    phone.pick("Split")
    phone.expect(r"^Split pick$", "the picker", after=n)
    time.sleep(1)
    phone.down(downs)
    phone.click("select")
    phone.expect(r"^Split " + addr("0.0") + " " + addr(second) + "$", "two tiles", after=n)
    phone.expect(r"^work/" + second.replace(".", r"\.") + ": ", "the second pane's rows", after=n)
    phone.expect(r"^Side: ", "the first pane drawn beside it", after=n)
    phone.expect(r"^Tiles 2$", "Unsplit and Arrange on the menu", after=n)
    time.sleep(1)


def two_open(run, name, profile, before=None, **kw):
    core, relay, phone, tok = setup(run, name, profile, before=before or second_pane, **kw)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the first pane")
    return core, relay, phone, tok


def focus(phone, key, pane, word="writable"):
    n = len(phone.trace())
    phone.click(key)
    phone.expect(r"^Focus " + addr(pane) + " " + word + "$", f"the focus on {pane}", after=n)
    time.sleep(1.5)  # the emulator changes screens on a thread of its own: a menu opened at once is the old screen's
    return n


def grids(phone, after=0):
    """The grids measured since the n-th trace line: (columns, rows, width, height)."""
    out = []
    for l in phone.trace()[after:]:
        m = re.match(r"Grid: (\d+)x(\d+) in (\d+)x(\d+)$", l)
        if m:
            out.append(tuple(int(x) for x in m.groups()))
    return out


@test("S40", "Of two tiles only the focused one is typed into; moving the focus sends nothing, and it does not move while an input is on its way",
      "e2e-security", profiles=WIDE)
def s40(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile)
    split(phone)
    # The focus is on the second tile: what is typed lands there and nowhere else.
    m = len(relay.requests)
    reply(phone, "echo b-one")
    wait_for("the output in the second pane", lambda: ran(pane_text(core, "work:0.1"), "b-one"))
    time.sleep(1)
    check("echo b" not in core.pane(), "the text reached the pane beside the focused one")
    sent = inputs(relay, m)
    check(len(sent) == 2 and all("/work/0.1/input" in p for p in sent), f"posted: {sent}")
    # Moving the focus is not an input.
    m = len(relay.requests)
    focus(phone, "k4", "0.0")
    time.sleep(1)
    check(not [r for r in relay.requests[m:] if r["method"] != "GET"], "moving the focus sent something")
    phone.shot("focus-first")
    m = len(relay.requests)
    reply(phone, "echo a-two")
    wait_for("the output in the first pane", lambda: ran(core.pane(), "a-two"))
    time.sleep(1)
    check("echo a" not in pane_text(core, "work:0.1"), "the text reached the pane beside the focused one")
    sent = inputs(relay, m)
    check(len(sent) == 2 and all("/work/0.0/input" in p for p in sent), f"posted: {sent}")
    # A text and its Enter are two requests. While they are on their way the focus cannot move, so
    # the Enter can never reach another pane than its text.
    relay.mode = "slow-input"
    n, m = len(phone.trace()), len(relay.requests)
    reply(phone, "echo c-six")
    time.sleep(1.5)
    phone.click("k6")
    phone.expect(r"^Focus held$", "the focus kept while the input is out", after=n)
    wait_for("the output in the first pane", lambda: ran(core.pane(), "c-six"), 30)
    relay.mode = "normal"
    time.sleep(1)
    sent = inputs(relay, m)
    check(len(sent) == 2 and all("/work/0.0/input" in p for p in sent), f"posted: {sent}")
    check("echo c" not in pane_text(core, "work:0.1"), "half of an input reached the other pane")
    check(not any(l.startswith("Focus " + HOST) for l in phone.trace()[n:]), "the focus moved under an input")
    phone.shot("held")


@test("S45", "A step to the next pane while a text is on its way is ignored: the Enter goes where the text went",
      "e2e-security")
def s45(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, before=second_pane)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the first pane")
    time.sleep(1)
    relay.mode = "slow-input"
    n, m = len(phone.trace()), len(relay.requests)
    reply(phone, "echo s-ten")
    time.sleep(1.5)
    phone.key("Right")  # the next pane, while the text is out and its Enter is still to come
    wait_for("the output in the first pane", lambda: ran(core.pane(), "s-ten"), 30)
    relay.mode = "normal"
    time.sleep(1)
    sent = inputs(relay, m)
    check(len(sent) == 2 and all("/work/0.0/input" in p for p in sent), f"posted: {sent}")
    check("echo s" not in pane_text(core, "work:0.1"), "half of an input reached the next pane")
    check(not any(l.startswith("View " + HOST + "/work/0.1") for l in phone.trace()[n:]), "the view stepped away under an input")
    phone.shot("held")
    # Once it is answered the step works as ever.
    n = len(phone.trace())
    phone.key("Right")
    phone.expect(r"^View " + addr("0.1"), "the next pane, after the answer", after=n)


@test("S41", "A tile the token may only read offers no way to type while it has the focus; the writable one beside it still does",
      "e2e-security", profiles=WIDE)
def s41(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile, write=f"{HOST}/work/0.0")
    phone.expect(r"^Tiles 1$", "Split offered")
    n = len(phone.trace())
    phone.pick("Split")
    phone.expect(r"^Split pick$", "the picker", after=n)
    time.sleep(1)
    phone.key("Down")
    phone.click("select")
    phone.expect(r"^View " + addr("0.1") + " read-only", "the second tile is read-only", after=n)
    phone.expect(r"^work/0\.1: ", "its rows", after=n)
    time.sleep(1)
    n, m = len(phone.trace()), len(relay.requests)
    for key in ("k5", "k0", "k3"):  # Reply, Keys, Image
        phone.click(key)
    time.sleep(1.5)
    said = [l for l in phone.trace()[n:] if re.match(r"(Reply|Keys|Image|Gallery|Camera)", l)]
    check(not said, f"a read-only tile offered input: {said}")
    check(not [r for r in relay.requests[m:] if r["method"] != "GET"], "something was posted from a read-only tile")
    phone.shot("read-only-focused")
    focus(phone, "k4", "0.0")
    n = len(phone.trace())
    phone.click("k5")
    phone.expect(r"^Reply$", "Reply on the writable tile", after=n)
    phone.type("echo w-nine")
    m = len(relay.requests)
    phone.click("right")  # Send
    wait_for("the output in the writable pane", lambda: ran(core.pane(), "w-nine"))
    time.sleep(1)
    check(all("/work/0.0/input" in p for p in inputs(relay, m)), f"posted: {inputs(relay, m)}")
    check("echo w" not in pane_text(core, "work:0.1"), "the read-only pane was typed into")


@test("S42", "The other tile answered by a stranger, then gone: that tile closes with a word, nothing of the stranger is drawn and the focused pane stays",
      "e2e-security", profiles=WIDE)
def s42(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile)
    split(phone)
    focus(phone, "k4", "0.0")
    relay.mode = "lie-pane-side"
    n = len(phone.trace())
    phone.click("k1")  # refresh: the focused tile, then the other
    phone.expect(r"^Stranger %999999 at " + addr("0.1") + ", tile closed$", "the stranger seen", after=n)
    phone.expect(r"^Unsplit " + addr("0.0") + "$", "one tile again", after=n)
    phone.expect(r"^Alert: The other pane is gone", "said", after=n)
    check(not any(l.startswith("work/0.1: ") or l.startswith("Side: ") for l in phone.trace()[n:]), "the stranger's rows were drawn")
    phone.shot("stranger")
    dismiss(phone)
    relay.mode = "normal"
    check(phone.rows()[-1].startswith("$"), f"the focused pane lost its rows: {phone.rows()[-1]!r}")
    # Split again; now the second pane ends on the host.
    n = len(phone.trace())
    phone.expect(r"^Tiles 1$", "Split offered again", after=n - 30)
    phone.pick("Split")
    phone.expect(r"^Split pick$", "the picker", after=n)
    time.sleep(1)
    phone.click("select")  # the cursor is still on the second pane
    phone.expect(r"^Split " + addr("0.0") + " " + addr("0.1") + "$", "two tiles", after=n)
    phone.expect(r"^Side: ", "both drawn", after=n)
    time.sleep(1)
    focus(phone, "k4", "0.0")
    core.tmux_cmd("kill-pane", "-t", "work:0.1")
    time.sleep(1.5)
    n = len(phone.trace())
    phone.click("k1")
    phone.expect(r"^Gone 40[34] at " + addr("0.1") + ", tile closed$", "the pane gone", after=n)
    phone.expect(r"^Alert: The other pane is gone", "said", after=n)
    dismiss(phone)
    phone.shot("gone")
    n = len(phone.trace())
    phone.click("k1")
    phone.expect(r"^work/0\.0: ", "the pane that stands is read as before", after=n)


@test("S43", "A hostile pane as the other tile (a megabyte, bad UTF-8, control characters, a row of four thousand): survived, inside its own tile",
      "e2e-security", profiles=WIDE)
def s43(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile)
    split(phone)
    focus(phone, "k4", "0.0")
    relay.mode = "garbage-side"
    n = len(phone.trace())
    phone.click("k1")
    phone.expect(r"^Side: ", "the hostile rows drawn", after=n)
    time.sleep(2)
    phone.shot("hostile-side")
    side = [l for l in phone.trace()[n:] if l.startswith("Side: ")][-1][6:].split("|")
    mine = phone.rows()
    # The two tiles are a pixel apart in width; rows of one letter are as wide as rows get in this face.
    cols = max(g[0] for g in grids(phone)[-2:])
    runs = [r for r in side if r and set(r) <= set("Wx")]
    check(runs and max(len(r) for r in runs) <= cols, f"a hostile row is wider than its tile's {cols} columns")
    check(not any(c in r for r in side for c in "\x1b\x07\x00\r"), "a control character reached the screen")
    check(not any("WWWW" in r or "xxxx" in r for r in mine), "the hostile pane's rows are in the focused tile")
    check(mine[-1].startswith("$"), f"the focused pane lost its rows: {mine[-1]!r}")
    # Still usable: onto the hostile tile and back.
    focus(phone, "k6", "0.1")
    time.sleep(1)
    phone.shot("hostile-focused")
    focus(phone, "k4", "0.0")
    relay.mode = "normal"
    n = len(phone.trace())
    phone.click("k1")
    phone.expect(r"^work/0\.0: ", "the first pane read again", after=n)


@test("S44", "A split refresh asks for the two panes and nothing else, the focused first, on the paths a relay forwards; a revoked token ends it with one word",
      "e2e-security", profiles=WIDE)
def s44(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile)
    split(phone)
    n, m = len(phone.trace()), len(relay.requests)
    phone.click("k1")
    phone.expect(r"^work/0\.1: ", "the focused tile read", after=n)
    time.sleep(2.5)
    asked = [(r["method"], r["path"]) for r in relay.requests[m:]]
    query = r"\?lines=120&width=400$"
    check(len(asked) == 2 and all(method == "GET" for method, _ in asked), f"asked: {asked}")
    check(re.search(r"^/v1/panes/" + addr("0.1") + query, asked[0][1]) and re.search(r"^/v1/panes/" + addr("0.0") + query, asked[1][1]),
          f"not the focused pane then the other, as a read asks: {asked}")
    allowed = re.compile(r"^/v1/(hosts|panes|inbox|talk|desk)$|^/v1/panes/[^/]+/[^/]+/[^/]+(/(input|answer|files|later|mail|close))?$")
    check(all(allowed.match(r["path"].split("?")[0]) for r in relay.requests), "a path no relay forwards was asked for")
    core.revoke_all()
    n = len(phone.trace())
    phone.click("k1")
    phone.expect(r"^Alert: Token refused\. Enter a new one", "the refusal", after=n)
    time.sleep(2)
    refused = [l for l in phone.trace()[n:] if l.startswith("Alert: ")]
    check(len(refused) == 1, f"said more than once: {refused}")
    check(tok not in "\n".join(phone.trace()), "the token is in the trace")
    phone.shot("refused")


@test("F58", "Two tiles: side by side, one above the other, each with its own grid; 4 and 6 move the focus, the overlay says which; Unsplit; the arrangement is kept",
      "e2e-ui", profiles=WIDE)
def f58(run, name, profile):
    logs = run.logs(name)
    core = Core(run, run.binary, logs).start()
    run.cleanups.append(core.close)
    second_pane(core)
    tok = core.token()
    relay = Relay(core.url, logs, "normal")
    run.cleanups.append(relay.close)
    home = Path(run.tmp) / f"home-{name}-{profile}-{run.device}"
    home.mkdir()
    props = {"Muxway-Server": relay.url, "Muxway-Token": tok}
    phone = Phone(run, name, profile, props, home=home)
    run.cleanups.append(phone.close)
    phone.expect(r"^Panes: .*test-pane-2", "two panes")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the first pane")
    time.sleep(1)
    whole = grids(phone)[-1]
    n = len(phone.trace())
    split(phone)
    phone.shot("tiles-row")
    row = grids(phone, n)
    check(len(row) >= 2, f"two tiles measured {row}")
    for cols, rows, w, h in row[-2:]:
        check(abs(w * 2 + 1 - whole[2]) <= 1 and h == whole[3], f"a tile of a row is {w}x{h} in a screen of {whole[2]}x{whole[3]}")
        check(rows == whole[1] and cols * 2 <= whole[0], f"a tile of a row holds {cols}x{rows}, the screen {whole[0]}x{whole[1]}")
    print(f"    tiles on {phone.device}: one pane {whole[0]}x{whole[1]}, in a row {row[-1][0]}x{row[-1][1]}", flush=True)
    # The overlay: both headers, the focused tile's inverted; its foot says the tile's own grid.
    n = len(phone.trace())
    phone.click("pound")
    phone.expect(r"^Info on: > test-pane-2 \(bash\)", "the overlay names the focused pane", after=n)
    time.sleep(1)
    phone.shot("tiles-row-overlay")
    phone.click("pound")
    phone.expect(r"^Info off", "overlay off", after=n)
    focus(phone, "k4", "0.0")
    phone.shot("tiles-focus-first")
    focus(phone, "k6", "0.1")
    phone.shot("tiles-focus-second")
    # One above the other.
    n = len(phone.trace())
    phone.pick("Arrange", tile_menu(phone))
    phone.expect(r"^Arrange column$", "a column", after=n)
    wait_for("both tiles measured again", lambda: len(grids(phone, n)) >= 2)
    time.sleep(1)
    phone.shot("tiles-column")
    for cols, rows, w, h in grids(phone, n)[-2:]:
        check(w == whole[2] and abs(h * 2 + 1 - whole[3]) <= 1, f"a tile of a column is {w}x{h} in a screen of {whole[2]}x{whole[3]}")
        check(cols == whole[0] and rows * 2 <= whole[1], f"a tile of a column holds {cols}x{rows}, the screen {whole[0]}x{whole[1]}")
    print(f"    tiles on {phone.device}: in a column {grids(phone, n)[-1][0]}x{grids(phone, n)[-1][1]}", flush=True)
    # Unsplit closes the tile without the focus: the second pane stays, alone and whole.
    n = len(phone.trace())
    phone.pick("Unsplit", tile_menu(phone))
    phone.expect(r"^Unsplit " + addr("0.1") + "$", "one tile", after=n)
    wait_for("the pane measured whole again", lambda: grids(phone, n)[-1:] == [whole])
    phone.expect(r"^Tiles 1$", "Split back on the menu", after=n)
    check(not any(l.startswith("Side: ") for l in phone.trace()[n:]), "a tile was still drawn beside it")
    time.sleep(1)
    phone.shot("unsplit")
    # The arrangement is the phone's to keep.
    phone.close()
    phone = Phone(run, name, profile, props, home=home)
    run.cleanups.append(phone.close)
    phone.expect(r"^Panes: .*test-pane-2", "two panes after the restart")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the first pane")
    time.sleep(1)
    n = len(phone.trace())
    split(phone)
    check(all(g[2] == whole[2] for g in grids(phone, n)[-2:]), f"not a column after the restart: {grids(phone, n)}")
    phone.shot("column-kept")


@test("F59", "No Split where two tiles do not fit: the menu is the one it was, and 4 and 6 do nothing new", "e2e-ui", profiles=("midp2",))
def f59(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile)
    time.sleep(2)
    check(not any(re.match(r"Tiles [12]$", l) for l in phone.trace()), "Split was offered on a narrow screen")
    n = len(phone.trace())
    phone.pick("Settings")  # where it always was
    phone.expect(r"^Settings: ", "Settings, by its place on the menu", after=n)
    check(not any(l.startswith(("Split", "Focus")) for l in phone.trace()), "a narrow screen was split")
    phone.shot("narrow")


@test("F60", "A step to the list's neighbour moves the focused tile alone and steps over the pane beside it; the list opens a pane alone",
      "e2e-ui", profiles=WIDE)
def f60(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile, before=three_panes)
    split(phone)
    n = len(phone.trace())
    phone.key("Right")
    phone.expect(r"^View " + addr("0.2"), "the focused tile steps to the third pane", after=n)
    phone.expect(r"^work/0\.2: ", "its rows", after=n)
    phone.expect(r"^Side: ", "the first pane still beside it", after=n)
    time.sleep(1)
    phone.shot("stepped")
    n = len(phone.trace())
    phone.key("Right")  # the next is the pane beside it: stepped over
    phone.expect(r"^View " + addr("0.1"), "over the first pane to the second", after=n)
    phone.expect(r"^work/0\.1: ", "its rows", after=n)
    check(not any(l.startswith("Unsplit") for l in phone.trace()), "a step closed the split")
    time.sleep(1)
    # Back to the list, and a pane from there: alone.
    n = len(phone.trace())
    phone.pick("Back", tile_menu(phone))
    phone.expect(r"^Unsplit ", "Back ends the split", after=n)
    phone.expect(r"^Panes: ", "the list", after=n)
    phone.click("select")
    phone.expect(r"^work/0\.\d: ", "a pane", after=n)
    time.sleep(1.5)
    check(not any(l.startswith(("Side: ", "Split ")) for l in phone.trace()[n:]), "a pane from the list opened beside another")
    phone.shot("alone")

# Direct typing: the keys of a full keyboard go to the focused pane as they are pressed.
DIRECT = {"Muxway-Keyboard": "direct"}


def typed(phone, after=0):
    """What direct typing sent since the n-th trace line: its trace says counts and key names, never the text."""
    return [l[7:] for l in phone.trace()[after:] if l.startswith("Typed: ")]


def direct_open(run, name, profile, **kw):
    core, relay, phone, tok = setup(run, name, profile, props=DIRECT, **kw)
    phone.expect("^" + phone.lp, "the list")
    phone.click("select")
    phone.expect(r"^work/0\.0: ", "the pane")
    phone.expect(r"^Keys menu 2$", "direct typing on a full keyboard")
    time.sleep(1)
    return core, relay, phone, tok


def press(phone, text):
    """Keys on the pane view itself, one by one; no doubled and no shifted characters (see ran)."""
    phone.xdo("type", "--delay", "120", text)


@test("F61", "Direct typing: a command typed on the keyboard runs in the pane, key by key, and the echo comes with the input's own answer",
      "ui", profiles=WIDE)
def f61(run, name, profile):
    core, relay, phone, tok = direct_open(run, name, profile)
    n, m = len(phone.trace()), len(relay.requests)
    press(phone, "echo d-one")
    phone.key("Return")
    wait_for("the command run in the pane", lambda: ran(core.pane(), "d-one"), 20)
    phone.expect(r"^Typed: key Enter to .*, screen$", "the Enter asked for the screen", after=n)
    time.sleep(1.5)
    phone.shot("direct")
    sent = inputs(relay, m)
    check(sent and all("/work/0.0/input" in p for p in sent), f"posted: {sent}")
    gets = [r["path"] for r in relay.requests[m:] if r["method"] == "GET" and "/panes/" in r["path"]]
    check(not gets, f"the echo needed reads of its own: {gets}")
    check(any("d-one" in r for r in phone.rows()), f"the echo is not on the screen: {phone.rows()[-3:]}")
    # The trace says how much and which keys, never the text: what is typed may be a password.
    said = typed(phone, n)
    check(all(re.match(r"(\d+ characters|key [A-Za-z-]+) to ", l) for l in said), f"the trace: {said}")
    check(not any("d-one" in l for l in phone.trace() if not l.startswith(("Rows: ", "Side: ", "work/"))), "the text is in the trace")


def menu_direct(phone, state, tiles=False):
    """The writable pane's menu on a full keyboard: Split (or Unsplit and Arrange), then direct typing's entries."""
    entries = {"direct": ["Shortcuts", "Next pane"] + (["Other pane"] if tiles else []), "shortcuts": ["Direct"]}[state]
    return harness.tiled(harness.PANE_MENU[phone.profile], tiles)[:-1] + entries + ["Exit"]


@test("F62", "Direct typing: Backspace edits what was typed, the joystick sends the arrows and its press Enter",
      "ui", profiles=WIDE)
def f62(run, name, profile):
    core, relay, phone, tok = direct_open(run, name, profile)
    n = len(phone.trace())
    press(phone, "echo e-twoq")
    phone.key("BackSpace", "Return")
    wait_for("the edited command run", lambda: ran(core.pane(), "e-two"), 20)
    time.sleep(1)
    # Up brings the line back from the shell's history; the joystick's press runs it.
    phone.click("dup")
    time.sleep(0.5)
    phone.click("select")
    wait_for("the command run again", lambda: sum(1 for r in core.pane().split("\n") if r.strip() == "e-two") == 2, 20)
    keys = [l.split(" to ")[0][4:] for l in typed(phone, n) if l.startswith("key ")]
    check(keys == ["BSpace", "Enter", "Up", "Enter"], f"keys sent: {keys}")
    phone.shot("history")


@test("F63", "Direct typing: Shortcuts on the menu gives the keys back to the view and sends nothing, Direct takes them again; Next pane steps",
      "ui", profiles=WIDE)
def f63(run, name, profile):
    core, relay, phone, tok = direct_open(run, name, profile, before=second_pane)
    n, m = len(phone.trace()), len(relay.requests)
    phone.pick("Shortcuts", menu_direct(phone, "direct"))
    phone.expect(r"^Keyboard shortcuts here$", "the shortcuts for this view", after=n)
    phone.expect(r"^Keys menu 1$", "Direct offered", after=n)
    time.sleep(1)
    press(phone, "#")
    phone.expect(r"^Info on", "# is the overlay again", after=n)
    phone.shot("shortcuts")
    press(phone, "#")
    time.sleep(1)
    check(not inputs(relay, m) and not typed(phone, n), "a shortcut was typed into the pane")
    n = len(phone.trace())
    phone.pick("Direct", menu_direct(phone, "shortcuts"))
    phone.expect(r"^Keys menu 2$", "the keys the pane's again", after=n)
    time.sleep(1)
    press(phone, "echo f-one")
    phone.key("Return")
    wait_for("the command run", lambda: ran(core.pane(), "f-one"), 20)
    n = len(phone.trace())
    phone.pick("Next pane", menu_direct(phone, "direct"))
    phone.expect(r"^work/0\.1: ", "the next pane", after=n)
    phone.expect(r"^Keys menu 2$", "typed into as well", after=n)


@test("F64", "Keyboard in Settings: Shortcuts keeps the digits the view's, across a restart; a keypad phone is never typed into",
      "ui", profiles=("midp2", ("midp2", "e90")))
def f64(run, name, profile):
    logs = run.logs(name)
    core = Core(run, run.binary, logs).start()
    run.cleanups.append(core.close)
    tok = core.token()
    relay = Relay(core.url, logs, "normal")
    run.cleanups.append(relay.close)
    home = Path(run.tmp) / f"home-{name}-{profile}-{run.device}"
    home.mkdir()
    props = {"Muxway-Server": relay.url, "Muxway-Token": tok, **DIRECT}
    phone = Phone(run, name, profile, props, home=home)
    run.cleanups.append(phone.close)
    open_pane(phone)
    if phone.device not in harness.WIDE_DEVICES:
        # No full keyboard: the keypad's keys stay the view's whatever the setting says.
        time.sleep(1)
        m = len(relay.requests)
        phone.click("pound")
        phone.expect(r"^Info on", "# is the overlay on a keypad")
        check(not any(l.startswith("Keys menu") for l in phone.trace()), "direct typing offered on a keypad")
        check(not inputs(relay, m), "a keypad key was typed into the pane")
        return
    phone.expect(r"^Keys menu 2$", "direct by default")
    n = len(phone.trace())
    phone.pick("Settings", menu_direct(phone, "direct"))
    phone.expect(r"^Settings: ", "settings", after=n)
    phone.key(*(["Down"] * 12), confirm=False)  # server, token, width, refresh, three Text entries, four themes, Direct, then Shortcuts
    phone.shot("settings")
    phone.click("select")
    phone.click("right")  # OK
    phone.expect(r"^Keyboard shortcuts$", "the setting saved", after=n)
    phone.expect(r"^Panes: ", "the list", after=n)
    phone.click("select")
    phone.expect(r"^Keys menu 1$", "Direct only offered", after=n)
    phone.close()
    phone = Phone(run, name, profile, props, home=home)
    run.cleanups.append(phone.close)
    open_pane(phone)
    phone.expect(r"^Keys menu 1$", "the setting kept across a restart")
    time.sleep(1)
    m = len(relay.requests)
    press(phone, "#")
    phone.expect(r"^Info on", "# is the overlay")
    time.sleep(1)
    check(not inputs(relay, m), "a shortcut was typed into the pane")


@test("S46", "Direct typing into a read-only pane: nothing is posted, no block in the corner, the keys stay shortcuts",
      "e2e-security", profiles=WIDE)
def s46(run, name, profile):
    core, relay, phone, tok = setup(run, name, profile, props=DIRECT, write=None)
    phone.expect("^" + phone.lp, "the list")
    phone.click("select")
    phone.expect(r"^View .* read-only", "a read-only view")
    phone.expect(r"^Tiles 1$", "the screen measured")
    time.sleep(1)
    before = core.pane()
    n, m = len(phone.trace()), len(relay.requests)
    press(phone, "echo nope")
    phone.key("Return")
    press(phone, "#")
    phone.expect(r"^Info on", "# is the overlay", after=n)
    time.sleep(1.5)
    phone.shot("read-only")
    check(not [r for r in relay.requests[m:] if r["method"] != "GET"], "something was posted")
    check(not typed(phone, n) and not any(l.startswith("Keys menu") for l in phone.trace()), "direct typing on a read-only pane")
    check(core.pane() == before, "the pane changed")


@test("S47", "Direct typing with two tiles: each run of keys reaches the pane that had the focus, the focus waits for the queue",
      "e2e-security", profiles=WIDE)
def s47(run, name, profile):
    core, relay, phone, tok = two_open(run, name, profile, props=DIRECT)
    split(phone)
    phone.expect(r"^Keys menu 3$", "Other pane on the menu")
    time.sleep(1)
    m = len(relay.requests)
    press(phone, "echo b-one")
    phone.key("Return")
    wait_for("the output in the second pane", lambda: ran(pane_text(core, "work:0.1"), "b-one"), 20)
    check("echo b" not in core.pane(), "the keys reached the tile without the focus")
    sent = inputs(relay, m)
    check(sent and all("/work/0.1/input" in p for p in sent), f"posted: {sent}")
    n = len(phone.trace())
    phone.pick("Other pane", menu_direct(phone, "direct", tiles=True))
    phone.expect(r"^Focus " + addr("0.0") + " writable$", "the focus on the first tile", after=n)
    time.sleep(1.5)
    m = len(relay.requests)
    press(phone, "echo a-two")
    phone.key("Return")
    wait_for("the output in the first pane", lambda: ran(core.pane(), "a-two"), 20)
    check("echo a" not in pane_text(core, "work:0.1"), "the keys reached the tile without the focus")
    sent = inputs(relay, m)
    check(sent and all("/work/0.0/input" in p for p in sent), f"posted: {sent}")
    # Keys still waiting to go hold the focus where they were typed.
    relay.mode = "slow-input"
    n, m = len(phone.trace()), len(relay.requests)
    press(phone, "echo c-six")
    phone.key("Return")
    # Four seconds a request: the text, the Enter and six Lefts outlast the menu's careful pick.
    phone.xdo("key", "--delay", "100", *(["Left"] * 6))
    phone.pick("Other pane", menu_direct(phone, "direct", tiles=True))
    phone.expect(r"^Focus held$", "the focus kept while keys wait", after=n)
    relay.mode = "normal"
    wait_for("the output in the first pane", lambda: ran(core.pane(), "c-six"), 60)
    time.sleep(1)
    sent = inputs(relay, m)
    check(sent and all("/work/0.0/input" in p for p in sent), f"posted: {sent}")
    check("echo c" not in pane_text(core, "work:0.1"), "keys reached the other pane")
    check(not any(l.startswith("Focus " + HOST) for l in phone.trace()[n:]), "the focus moved under the queue")


@test("S48", "Direct typing: keys the table has no name for send nothing; their code is shown, never composed into a sequence",
      "e2e-security", profiles=WIDE)
def s48(run, name, profile):
    core, relay, phone, tok = direct_open(run, name, profile)
    before = core.pane()
    n, m = len(phone.trace()), len(relay.requests)
    for k in ("ctrl+a", "ctrl+c", "Delete", "Insert", "Prior", "Home"):  # F1 and F2 are the emulator's soft keys
        phone.key(k)
    time.sleep(1.5)
    phone.shot("unknown-key")
    check(not inputs(relay, m), f"posted: {inputs(relay, m)}")
    check(not typed(phone, n), f"typed: {typed(phone, n)}")
    check(any(l.startswith("Key ") for l in phone.trace()[n:]), "an unknown key was not shown")
    check(core.pane() == before, "the pane changed")


@test("S49", "Direct typing faster than the link: the queue is bounded, the dropped keys are said once and never sent later",
      "e2e-security", profiles=WIDE)
def s49(run, name, profile):
    core, relay, phone, tok = direct_open(run, name, profile)
    relay.mode = "slow-input"
    n, m = len(phone.trace()), len(relay.requests)
    phone.xdo("key", "--delay", "60", *(["Left"] * 45))
    phone.expect(r"^Typed: full$", "the queue full", after=n)
    phone.expect(r"^Alert: Typing faster than the link", "said", after=n)
    phone.shot("full")
    relay.mode = "normal"
    settled = 0
    def quiet():
        nonlocal settled
        count = len(inputs(relay, m))
        same = count == settled
        settled = count
        return same and count > 0
    wait_for("no more inputs", lambda: time.sleep(4) is None and quiet(), 120)
    sent = inputs(relay, m)
    check(len(sent) <= 34, f"{len(sent)} keys sent, more than the queue holds and the one on its way")
    check(sum(1 for l in phone.trace()[n:] if l == "Typed: full") == 1, "the drop said more than once")
    check(sum(1 for l in phone.trace()[n:] if l.startswith("Alert: Typing faster")) == 1, "the alert came more than once")
    time.sleep(6)
    check(len(inputs(relay, m)) == len(sent), "dropped keys were sent later")


@test("S50", "Direct typing refused in the middle of a burst (403, 429): the queue is emptied, said once, nothing more is posted",
      "e2e-security", profiles=WIDE)
def s50(run, name, profile):
    for status in ("403", "429"):
        core, relay, phone, tok = direct_open(run, name, profile)
        relay.mode = "refuse-input-" + status
        n, m = len(phone.trace()), len(relay.requests)
        phone.xdo("type", "--delay", "40", "echo r-one")
        phone.xdo("key", "--delay", "100", "Return", "Left", "Left", "Return")
        phone.expect(r"^Typed: \d+ dropped, refused$", f"the queue emptied on {status}", after=n, timeout=30)
        time.sleep(5)
        sent = inputs(relay, m)
        check(len(sent) == 2, f"{status}: {len(sent)} inputs posted, the first and the refused one expected")
        alerts = [l for l in phone.trace()[n:] if l.startswith("Alert: ")]
        check(len(alerts) == 1, f"{status}: said {len(alerts)} times: {alerts}")
        check(not ran(core.pane(), "r-one"), f"{status}: the command ran")
        phone.shot("refused-" + status)
        for fn in reversed(run.cleanups):
            fn()
        run.cleanups.clear()




def unit_tests(run, results):
    """Java SE tests of the text helpers: what the screens show and what is sent."""
    root = harness.ROOT
    build = Path(run.tmp) / "unit"
    build.mkdir()
    javac = os.environ.get("JAVA_HOME", "/usr/lib/jvm/java-8-openjdk-amd64") + "/bin/javac"
    cp = f"{root}/lib/midp20.jar:{root}/lib/cldc11.jar"
    start = time.time()
    comp = subprocess.run([javac, "-nowarn", "-cp", cp, "-d", str(build), str(root / "src/muxway/Text.java"),
                           str(root / "src/muxway/Api.java"), str(root / "src/muxway/Picture.java"), str(root / "src/muxway/Prefs.java"),
                           str(root / "src/muxway/Trace.java"), str(root / "src/muxway/Lens.java"), str(root / "src/muxway/Talk.java"),
                           str(root / "src/muxway/ClaudeCode.java"), str(root / "src/muxway/Theme.java"), str(root / "src/muxway/Commands.java"),
                           str(root / "profiles/midp2/muxway/Ui.java"),
                           str(root / "tests/unit/UnitTest.java")], capture_output=True, text=True)
    out = comp.stdout + comp.stderr
    if comp.returncode == 0:
        r = subprocess.run([javac.replace("javac", "java"), "-cp", f"{build}:{cp}", "muxway.UnitTest"],
                           capture_output=True, text=True, timeout=60)
        out = r.stdout + r.stderr
    for line in out.splitlines():
        m = re.match(r"(PASS|FAIL) (\S+)(.*)", line)
        if m:
            results.append({"id": "U06", "test": "U06_" + m.group(2), "title": m.group(2), "kind": "unit",
                            "profile": "java-se", "ok": m.group(1) == "PASS", "message": m.group(3).strip(),
                            "seconds": time.time() - start})
    if not any(r["kind"] == "unit" for r in results):
        results.append({"id": "U06", "test": "U06_compile", "title": "unit tests compile", "kind": "unit",
                        "profile": "java-se", "ok": False, "message": out[-2000:], "seconds": 0})


def secrets_in_logs(run, results):
    found = []
    for path in (run.out / "logs").rglob("*"):
        if path.is_file():
            text = path.read_text(errors="replace")
            found += [f"{path.relative_to(run.out)} ({s[:6]}...)" for s in run.secrets if len(s) > 12 and s in text]
    results.append({"id": "S99", "test": "S99_no_secret_in_any_log", "title": "No token or key in any log",
                    "kind": "e2e-security", "profile": "all", "ok": not found, "message": "; ".join(found),
                    "seconds": 0})


def report(run, results):
    passed = sum(r["ok"] for r in results)
    failed = len(results) - passed
    retried = sum(1 for r in results if r["ok"] and r.get("retried"))
    order = lambda r: (0 if r["kind"] == "e2e-security" else 1 if r["kind"] == "unit" else 2, r["id"], r["profile"])
    results.sort(key=order)
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    md = [f"## Test run {run.out.name}", "",
          f"**{'passed' if not failed else 'failed'}**: {len(results)} tests, {failed} failed"
          f"{f', {retried} passed on retry' if retried else ''}. {when}", "",
          "| Test | Build | Kind | Result | Time |", "|---|---|---|---|---|"]
    for r in results:
        verdict = ("pass on retry" if r.get("retried") else "pass") if r["ok"] else "**FAIL**"
        md.append(f"| {r['test']} | {r['profile']} | {r['kind']} | {verdict} | {r['seconds']:.1f}s |")
    (run.out / "summary.md").write_text("\n".join(md) + "\n")
    cases = []
    for r in results:
        body = (f'<system-out>{sax.escape(r["message"])}</system-out>' if r.get("retried") else "") if r["ok"] else \
            f'<failure message="failed">{sax.escape(r["message"])}</failure>'
        cases.append(f'  <testcase name="{sax.escape(r["test"])} [{r["profile"]}]" classname="muxway-midp" '
                     f'time="{r["seconds"]:.3f}">{body}</testcase>')
    (run.out / "results.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuites tests="{len(results)}" failures="{failed}" errors="0" '
        f'skipped="0">\n <testsuite name="muxway-midp" tests="{len(results)}" failures="{failed}" errors="0" '
        f'skipped="0">\n' + "\n".join(cases) + "\n </testsuite>\n</testsuites>\n")
    # The HTML report: one section per test, its screenshots in order.
    rep = run.out / "report"
    rep.mkdir(exist_ok=True)
    parts = [f"<!doctype html><meta charset=utf-8><title>muxway-midp test run</title><style>"
             "body{background:#000;color:#3f3;font:14px/1.4 monospace;margin:16px}"
             "h1,h2{font-weight:normal;border-bottom:1px solid #3f3}.fail{color:#f33}"
             "img{border:1px solid #3f3;margin:4px;image-rendering:pixelated}pre{white-space:pre-wrap;color:#fa3}"
             f"</style><h1>muxway-midp test run {html.escape(run.out.name)}</h1>"
             f"<p>{len(results)} tests, {failed} failed{f', {retried} passed on retry' if retried else ''}, {when}</p>"]
    for r in results:
        cls = "" if r["ok"] else " class=fail"
        tag = ("PASS ON RETRY" if r.get("retried") else "PASS") if r["ok"] else "FAIL"
        parts.append(f"<h2{cls}>[{tag}] {html.escape(r['test'])} "
                     f"({html.escape(r['profile'])}): {html.escape(r['title'])}</h2>")
        if not r["ok"] or r.get("retried"):
            parts.append(f"<pre>{html.escape(r['message'])}</pre>")
        for shot in run.shots.get((r["test"], r["profile"]), []):
            rel = os.path.relpath(shot, rep)
            parts.append(f'<figure style="display:inline-block"><img src="{html.escape(rel)}" width=226>'
                         f"<figcaption>{html.escape(shot.stem)}</figcaption></figure>")
    (rep / "index.html").write_text("\n".join(parts) + "\n")
    return failed


def run_one(run, t, entry, results):
    """One test on one build, its result appended and printed."""
    profile, run.device = entry if isinstance(entry, tuple) else (entry, None)
    label = f"{profile}@{run.device}" if run.device else profile
    name = f"{t['id']}_{t['fn'].__name__}"
    start = time.time()
    ok, message = True, ""
    try:
        t["fn"](run, name, profile)
    except Exception as e:
        ok = False
        message = f"{e}\n{traceback.format_exc(limit=3)}" if not isinstance(e, Failure) else str(e)
    finally:
        for fn in reversed(run.cleanups):
            try:
                fn()
            except Exception:
                pass
        run.cleanups.clear()
    results.append({"id": t["id"], "test": name, "title": t["title"], "kind": t["kind"],
                    "profile": label, "ok": ok, "message": message, "seconds": time.time() - start})
    print(f"{'PASS' if ok else 'FAIL'} {name} [{label}] {message.splitlines()[0] if message else ''}", flush=True)


def label_of(t, entry):
    profile, device = entry if isinstance(entry, tuple) else (entry, None)
    return f"{t['id']}_{t['fn'].__name__}", f"{profile}@{device}" if device else profile


def last_times(out):
    """Seconds per (test, build) from the newest earlier run's summary; empty when there is none."""
    runs = sorted(p for p in out.parent.glob("*/summary.md") if p.parent != out)
    times = {}
    if runs:
        for line in runs[-1].read_text().splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) > 5 and cells[5].endswith("s"):
                try:
                    times[(cells[1], cells[2])] = float(cells[5][:-1])
                except ValueError:
                    pass
    return times


def shares(jobs, n, times):
    """The jobs in n shares of about equal time: longest first, each to the share with the least so far.
    A test the last run did not have counts 40 seconds."""
    work = sorted(jobs, key=lambda j: -times.get(j[2], 40.0))
    out = [[] for _ in range(n)]
    load = [0.0] * n
    for job in work:
        i = load.index(min(load))
        out[i].append(job)
        load[i] += times.get(job[2], 40.0)
    return [sorted(share) for share in out if share]


def worker(spec_path):
    """One share of a parallel run: its tests in its own process and X display; what the parent needs back
    (results, screenshots, the run's secrets for the log search) goes to a file in the parent's private
    directory, never to the run directory."""
    spec = json.loads(Path(spec_path).read_text())
    run = Run(spec["out"], spec["binary"])
    results = []
    try:
        for ti, ei in spec["jobs"]:
            t = TESTS[ti]
            run_one(run, t, t["profiles"][ei], results)
    finally:
        run.close()
        shots = [[k[0], k[1], [str(p) for p in v]] for k, v in run.shots.items()]
        Path(spec["back"]).write_text(json.dumps({"results": results, "shots": shots, "secrets": run.secrets}))
        os.chmod(spec["back"], 0o600)


def parallel(run, jobs, n):
    """Runs the jobs in n worker processes and gathers what they found into run and the results."""
    private = tempfile.mkdtemp(prefix="mxw-midp-jobs-")
    os.chmod(private, 0o700)
    results = []
    try:
        procs = []
        for k, share in enumerate(shares(jobs, n, last_times(run.out))):
            spec = Path(private) / f"spec-{k}.json"
            back = Path(private) / f"back-{k}.json"
            spec.write_text(json.dumps({"out": str(run.out), "binary": run.binary, "back": str(back),
                                        "jobs": [[ti, ei] for ti, ei, _ in share]}))
            procs.append((subprocess.Popen([sys.executable, "-I", __file__, "--worker", str(spec)]), back, share))
            time.sleep(2)  # the emulators' start-up is the heaviest moment: not all at once
        for proc, back, share in procs:
            proc.wait()
            try:
                got = json.loads(back.read_text())
            except (OSError, ValueError):
                # A worker that died says nothing: each of its tests without a result is a failure.
                got = {"results": [], "shots": [], "secrets": []}
            results += got["results"]
            run.secrets += got["secrets"]
            for test, label, paths in got["shots"]:
                run.shots[(test, label)] = [Path(p) for p in paths]
            done = {(r["test"], r["profile"]) for r in got["results"]}
            for ti, ei, key in share:
                if key not in done:
                    t = TESTS[ti]
                    results.append({"id": t["id"], "test": key[0], "title": t["title"], "kind": t["kind"],
                                    "profile": key[1], "ok": False, "seconds": 0,
                                    "message": f"no result: its worker ended with status {proc.returncode}"})
    finally:
        shutil.rmtree(private, ignore_errors=True)
    return results


def retry(run, results):
    """Each emulator test that failed runs once more, alone, after all the others: on a loaded machine the
    emulator now and then acts on another menu entry than the one it draws. Decided by the owner on
    2026-12-08: a test that passes then counts as passed and says so wherever the run is shown ("pass on
    retry" with the first failure's message); one that fails again is a failure with both messages."""
    failed = [r for r in results if not r["ok"] and r["kind"] != "unit"]
    if not failed:
        return
    print(f"{len(failed)} failed: each once more, alone", flush=True)
    again = Run(run.out, run.binary) if run.xvfb is None else run
    try:
        for r in failed:
            t = next(t for t in TESTS if t["id"] == r["id"] and label_of(t, t["profiles"][0])[0] == r["test"])
            entry = next(e for e in t["profiles"] if label_of(t, e)[1] == r["profile"])
            second = []
            # The first try's screenshots stay in the report, the second's follow them.
            again.shots[(r["test"], r["profile"])] = run.shots.get((r["test"], r["profile"]), [])
            run_one(again, t, entry, second)
            run.shots[(r["test"], r["profile"])] = again.shots[(r["test"], r["profile"])]
            r["retried"] = True
            r["seconds"] += second[0]["seconds"]
            if second[0]["ok"]:
                r["ok"] = True
                r["message"] = "passed on retry; the first run failed: " + r["message"]
            else:
                r["message"] = "failed twice. First: " + r["message"] + "\nSecond: " + second[0]["message"]
    finally:
        if again is not run:
            run.secrets += again.secrets
            again.close()


def workers_default():
    """Three where the machine has the cores for them, one core kept for the rest; one on a small machine."""
    return max(1, min(3, (os.cpu_count() or 1) - 1))


def main():
    args = sys.argv[1:]
    if args and args[0] == "--worker":
        worker(args[1])
        return
    n = workers_default()
    if len(args) > 1 and args[0] == "-j":
        n = max(1, int(args[1]))
        args = args[2:]
    out, binary, only = args[0], args[1], set(args[2:])
    jobs = [(ti, ei, label_of(t, entry)) for ti, t in enumerate(TESTS) if not only or t["id"] in only
            for ei, entry in enumerate(t["profiles"])]
    n = min(n, len(jobs)) or 1
    run = Run(out, binary, display=n == 1)
    results = []
    try:
        unit_tests(run, results)
        if n == 1:
            for ti, ei, _ in jobs:
                run_one(run, TESTS[ti], TESTS[ti]["profiles"][ei], results)
            retry(run, results)
        else:
            print(f"{len(jobs)} emulator tests in {n} workers", flush=True)
            results += parallel(run, jobs, n)
            print(f"{len(run.secrets)} tokens and keys gathered from the workers for the log search", flush=True)
        retry(run, results)
        secrets_in_logs(run, results)
    finally:
        run.close()
    sys.exit(1 if report(run, results) else 0)


if __name__ == "__main__":
    main()
