"""Tests for cmux-safe-mcp, with a fake cmux CLI and local git "remotes".

Run: python3 -m unittest discover -s tests   (or: bash tests/run.sh)
"""
import importlib.machinery, importlib.util, io, json, os, shutil, subprocess, sys, tempfile, textwrap, unittest, unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "cmux-safe-mcp")


def load():
    loader = importlib.machinery.SourceFileLoader("cmux_safe_mcp", SCRIPT)
    spec = importlib.util.spec_from_loader("cmux_safe_mcp", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


m = load()


def ident(kind, digit):
    return f"{kind}_" + str(digit) * 32


def new_id(kind, n):
    """The id the fake cmux gives the n-th pane split's pane, tab or terminal."""
    return f"{kind}_{0xa0 + n:032x}"


WS1, WS2, WS_NEW = ident("ws", 1), ident("ws", 2), ident("ws", 4)
OWN_ID = "11111111-2222-4333-8444-555555555555"  # CMUX_WORKSPACE_ID: WS1's key
LEAD, OWN_TAB, OWN_TERM = ident("pane", 7), ident("tab", 7), ident("term", 7)
SCREEN = ident("screen", 5)
WIN = ident("win", 3)

# The fake cmux logs each call (argv without --json, and the env cmux-safe-mcp
# passes) and answers like cmux 2.0: JSON from the files a test writes, a change
# as {"revision", "value"}, errors as JSON on stderr.
FAKE_CMUX = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    args = sys.argv[1:]
    js = args[:1] == ["--json"]
    args = args[1:] if js else args
    with open(os.path.join(here, "cmux.log"), "a") as f:
        f.write(json.dumps({"argv": args, "json": js, "ws": os.environ.get("CMUX_WORKSPACE_ID"),
                            "sf": os.environ.get("CMUX_SURFACE_ID"), "term": os.environ.get("CMUX_TUI_TERMINAL_ID"),
                            "quiet": os.environ.get("CMUX_QUIET"), "cwd": os.getcwd()}) + "\\n")
    def read(name, default=None):
        p = os.path.join(here, name)
        return open(p).read() if os.path.exists(p) else default
    def fail(code, msg, status=1):
        sys.stderr.write(json.dumps({"code": code, "message": msg, "retryable": False}) + "\\n")
        sys.exit(status)
    def change(value):
        print(json.dumps({"generation": "g", "replayed": False, "revision": "1", "value": value}))
    if os.path.exists(os.path.join(here, "cmux.fail")):
        fail("app.transport", "ERROR: Access denied - only processes started inside cmux can connect")
    closed = (read("closed") or "").split()
    if len(args) > 1 and args[1] in closed and args[0] in ("pane", "terminal", "tab"):
        fail("selector.not_found", "no " + args[0] + " matches " + args[1])
    scope, rest = args[0], args[2:]
    if args[:2] == ["workspace", "list"]:
        print(read("list.json"))
    elif args[:2] == ["workspace", "create"]:
        change({"workspace_id": "%s", "kind": "terminal"})
    elif args[:3] == ["workspace", "focused", "show"]:
        print(read("focused.json") or fail("selector.not_found", "no workspace is focused"))
    elif scope == "workspace" and rest[:2] == ["status", "list"]:
        print(read("status.json", '[{"entries": []}]'))
    elif scope == "workspace" and rest[:2] == ["checklist", "list"]:
        print(read("checklist.json", '[{"items": []}]'))
    elif args[:2] == ["window", "list"]:
        print(read("windows.json", "[]"))
    elif args[:2] == ["window", "screenshot"]:
        out = args[args.index("--out") + 1]
        open(out, "wb").write(b"PNGDATA")
        print(json.dumps({"ran": True, "result": {"path": out}}))
    elif args[:2] == ["terminal", "list"]:
        print(read("agents.json" if "--agents" in args else "terminal-list.json", "[]"))
    elif scope in ("terminal", "tab") and rest == ["show"]:
        data = json.loads(read(scope + "s.json", "{}"))
        print(json.dumps(data[args[1]]) if args[1] in data else fail("selector.not_found", "no " + scope))
    elif scope == "pane" and rest == ["show"]:
        print(json.dumps({"id": args[1], "screen_id": "%s", "focused": False}))
    elif scope == "pane" and rest[:1] == ["split"] and rest[1:2] in (["--right"], ["--down"]):
        n = len([l for l in open(os.path.join(here, "cmux.log")) if '"split", "--' in l])
        change({"kind": "terminal", "pane_id": "pane_%%032x" %% (0xa0 + n), "tab_id": "tab_%%032x" %% (0xa0 + n),
                "terminal_id": "term_%%032x" %% (0xa0 + n), "screen_id": "%s", "workspace_id": "%s"})
    elif scope == "pane" and rest == ["close"]:
        open(os.path.join(here, "closed"), "a").write(args[1] + "\\n")
        change({})
    elif scope == "screen" and rest == ["layout", "export"]:
        print(read("layout.json") or json.dumps({"root": {"kind": "leaf", "pane_id": "%s"}}))
    elif scope == "terminal" and rest[:2] == ["screen", "read"]:
        print("screen of " + args[1])
    elif args[:3] == ["git", "comments", "list"]:
        print(json.dumps({"comments": [{"filePath": "a.py", "message": "why?"}], "root": args[-1]}))
    elif scope == "events":
        print('{"seq": 1}')
        print('{"timed_out": true, "type": "timeout"}')
        sys.exit(124)
    elif scope == "identify":
        print(read("identify.json") or "OK")
    else:
        change({}) if js else print("OK")
    """ % (WS_NEW, SCREEN, SCREEN, WS1, LEAD))


def workspace(wid, title, folder, key="00000000-0000-0000-0000-000000000000", **kw):
    """A row of cmux's workspace list --tree; the tab names stand for what cmux
    shows of each workspace beyond its metadata."""
    tabs = [{"id": ident("tab", 9), "content_kind": "terminal", "content_id": ident("term", 9), "cwd": folder,
             "name": "SECRET agent text"}] if folder else []
    w = {"id": wid, "name": title, "extra": {"key": key, "color": None, "name_source": "user"}, "pinned": False,
         "focused": False, "created_by": {"agent": "SECRET creator"}, "session_id": "session_" + "0" * 32,
         "panes": [{"id": ident("pane", 9), "screen_id": SCREEN, "tabs": tabs}]}
    w.update(kw)
    return w


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.ws = os.path.join(self.t, "ws")
        self.remotes = os.path.join(self.t, "remotes")
        os.makedirs(self.ws)
        self.cmux = os.path.join(self.t, "cmux")
        with open(self.cmux, "w") as f:
            f.write(FAKE_CMUX)
        os.chmod(self.cmux, 0o755)
        self.set_list([workspace(WS1, "Project A", "/somewhere/a", key=OWN_ID),
                       workspace(WS2, "Project B", "/somewhere/b")])
        self.own_terminal("/somewhere/a")
        self.env = dict(os.environ)
        self.addCleanup(self.restore_env)
        for k in ("CMUX_WORKSPACE_ID", "CMUX_SURFACE_ID", "CMUX_TUI_TERMINAL_ID"):
            os.environ.pop(k, None)
        os.environ["PWD"] = "/nowhere"
        os.environ["XDG_STATE_HOME"] = os.path.join(self.t, "state")
        os.environ["CMUX_SAFE_MCP_CONFIG"] = os.path.join(self.t, "config")
        self.write_config()

    def restore_env(self):
        os.environ.clear()
        os.environ.update(self.env)

    def write_json(self, name, data):
        with open(os.path.join(self.t, name), "w") as f:
            json.dump(data, f)

    def set_list(self, items):
        self.write_json("list.json", items)

    def own_terminal(self, cwd):
        """What cmux knows of the session's own terminal: its tab, that tab's pane."""
        self.write_json("terminals.json", {OWN_TERM: {"id": OWN_TERM, "tab_id": OWN_TAB, "cwd": cwd}})
        self.write_json("tabs.json", {OWN_TAB: {"id": OWN_TAB, "pane_id": LEAD, "content_id": OWN_TERM}})

    def in_cmux(self):
        """The environment of a session started in WS1's terminal."""
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        os.environ["CMUX_TUI_TERMINAL_ID"] = OWN_TERM

    def write_config(self, settings="", sources=None, folder=None):
        sources = sources if sources is not None else f"""
            [github]
            repos = my-org/*, someone/notes
            clone = {self.remotes}/{{repo}}.git
            """
        with open(os.environ["CMUX_SAFE_MCP_CONFIG"], "w") as f:
            f.write(textwrap.dedent(f"""\
                [settings]
                folder = {folder or self.ws}
                cmux   = {self.cmux}
                {settings}
                """) + textwrap.dedent(sources))

    def remote(self, repo):
        path = os.path.join(self.remotes, repo + ".git")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", path], check=True)
        return path

    def calls(self):
        try:
            with open(os.path.join(self.t, "cmux.log")) as f:
                return [json.loads(l) for l in f]
        except FileNotFoundError:
            return []

    def argv(self, *start):
        """The argv of the calls that start with these words."""
        return [c["argv"] for c in self.calls() if c["argv"][:len(start)] == list(start)]

    def changes(self):
        """The calls that change something: no lookups."""
        reads = (["workspace", "list"], ["window", "list"], ["terminal", "list"])
        return [c["argv"] for c in self.calls() if c["argv"][:2] not in reads and c["argv"][2:] != ["show"]
                and c["argv"][-2:] != ["layout", "export"] and c["argv"][2:4] not in (["status", "list"],
                                                                                      ["checklist", "list"])]

    def call(self, name, args=None):
        return m.call(m.load_config(), name, args or {})

    def refused(self, name, args=None):
        with self.assertRaises(m.Refused) as cm:
            self.call(name, args)
        return str(cm.exception)


class ListTests(Base):
    def test_only_safe_fields_and_no_tab_names(self):
        out = self.call("cmux_list")
        self.assertEqual([w["workspace"] for w in out["workspaces"]], [WS1, WS2])
        self.assertEqual(set(out["workspaces"][0]), set(m.LIST_FIELDS))
        self.assertEqual(out["workspaces"][0]["folder"], "/somewhere/a")
        self.assertNotIn("SECRET", json.dumps(out))

    def test_marks_this_session_by_cmux_workspace_id(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID.upper()  # cmux sets it in capitals
        out = self.call("cmux_list")
        self.assertTrue(out["workspaces"][0].get("this_session"))
        self.assertNotIn("this_session", out["workspaces"][1])

    def test_marks_this_session_by_folder_when_unique(self):
        os.environ["PWD"] = "/somewhere/b"
        self.assertTrue(self.call("cmux_list")["workspaces"][1].get("this_session"))

    def test_cmux_gets_no_caller_and_is_quiet(self):
        self.in_cmux()
        os.environ["CMUX_SURFACE_ID"] = "AAAAAAAA-0000-4000-8000-000000000000"
        self.call("cmux_list")
        first = self.calls()[0]
        first.pop("cwd")
        self.assertEqual(first, {"argv": ["workspace", "list", "--tree"], "json": True, "ws": None, "sf": None,
                                 "term": None, "quiet": "1"})

    def test_one_window(self):
        self.write_json("windows.json", [{"id": WIN, "workspaces": [WS2], "workspace": WS2, "key_window": True}])
        self.assertEqual([w["workspace"] for w in self.call("cmux_list", {"window": WIN})["workspaces"]], [WS2])
        self.assertIn("no cmux window", self.refused("cmux_list", {"window": ident("win", 6)}))
        self.assertIn("window must be", self.refused("cmux_list", {"window": "window:1"}))

    def test_refused_socket_access_says_what_to_do(self):
        open(os.path.join(self.t, "cmux.fail"), "w").close()
        msg = self.refused("cmux_list")
        self.assertIn("cmux workspace list failed: ERROR: Access denied", msg)
        self.assertIn('"socketControlMode": "automation"', msg)


class OpenTests(Base):
    def test_clones_and_opens_named_colored_workspace_without_a_command_by_default(self):
        self.remote("my-org/demo")
        out = self.call("cmux_open", {"repo": "my-org/demo"})
        self.assertEqual((out["repo"], out["workspace"], out["cloned"], out["source"]),
                         ("my-org/demo", WS_NEW, True, "github"))
        self.assertIn(out["color"], m.COLORS)
        path = os.path.join(self.ws, "demo")
        self.assertTrue(os.path.isdir(os.path.join(path, ".git")))
        self.assertEqual(self.argv(), [["workspace", "create", "--name", "demo", "--cwd", os.path.realpath(path)],
                                       ["workspace", WS_NEW, "update", "--color", out["color"]]])

    def test_command_comes_from_settings_and_existing_clone_is_reused(self):
        self.write_config(settings="command = cbox")
        self.remote("my-org/demo")
        self.call("cmux_open", {"repo": "my-org/demo"})
        out = self.call("cmux_open", {"repo": "demo", "color": "Cyan"})
        self.assertEqual((out["cloned"], out["color"]), (False, "cyan"))
        self.assertEqual(self.argv("workspace", "create")[-1][-2:], ["--shell", 'cbox; exec "${SHELL:-/bin/zsh}" -l'])

    def test_agent_cannot_pass_a_command(self):
        self.assertIn("does not take command", self.refused("cmux_open", {"repo": "my-org/demo", "command": "x"}))

    def test_color_is_stable_and_validated(self):
        self.assertEqual(m.color_value("my-org/demo", None), m.color_value("My-Org/Demo", None))
        self.assertEqual(m.color_value(None, "#c0392b"), "#C0392B")
        for bad in ("red; rm -rf ~", "Crimson", "--clear-color"):
            with self.assertRaises(m.Refused):
                m.color_value(None, bad)

    def test_refuses_repos_outside_the_patterns_and_odd_names(self):
        for repo in ["evil/demo", "my-org/../x", "my-org/-x", "my-org/demo.git", "my-org/a b", "my-org//x",
                     "/my-org/x", "my-org/x/", "-x", ".x", "", 7]:
            self.refused("cmux_open", {"repo": repo})
        self.assertEqual(self.calls(), [])
        self.assertEqual(os.listdir(self.ws), [])

    def test_existing_folder_of_another_repo_is_left_alone(self):
        other = self.remote("my-org/other")
        subprocess.run(["git", "clone", "-q", other, os.path.join(self.ws, "demo")], check=True,
                       stderr=subprocess.DEVNULL)
        os.makedirs(os.path.join(self.ws, "plain"))
        self.assertIn("exists and is not a clone of", self.refused("cmux_open", {"repo": "my-org/demo"}))
        self.refused("cmux_open", {"repo": "my-org/plain"})
        self.assertEqual(self.calls(), [])

    def test_bare_name_with_two_owners_in_one_source_asks_unless_cloned(self):
        self.remote("my-org/notes")
        theirs = self.remote("someone/notes")
        self.assertIn("could be my-org/notes or someone/notes", self.refused("cmux_open", {"repo": "notes"}))
        subprocess.run(["git", "clone", "-q", theirs, os.path.join(self.ws, "notes")], check=True,
                       stderr=subprocess.DEVNULL)
        self.assertEqual(self.call("cmux_open", {"repo": "notes"})["repo"], "someone/notes")

    def test_bare_name_without_a_fixed_owner_asks_for_one(self):
        self.write_config(sources=f"""
            [any]
            repos = */app
            clone = {self.remotes}/{{repo}}.git
            """)
        self.assertIn("no repos setting fixes the owner", self.refused("cmux_open", {"repo": "app"}))

    def test_same_repo_on_two_hosts_takes_the_first_that_has_it(self):
        gl = os.path.join(self.t, "gitlab")
        self.write_config(sources=f"""
            [github]
            repos = my-org/*
            clone = {self.remotes}/{{repo}}.git
            [gitlab]
            repos = my-org/*
            clone = {gl}/{{repo}}.git
            """)
        os.makedirs(os.path.join(gl, "my-org"))
        subprocess.run(["git", "init", "-q", "--bare", os.path.join(gl, "my-org", "tool.git")], check=True)
        out = self.call("cmux_open", {"repo": "tool"})
        self.assertEqual((out["source"], out["repo"]), ("gitlab", "my-org/tool"))
        self.assertIn("could not clone — github:", self.refused("cmux_open", {"repo": "missing"}))
        self.assertIn("source must be one of", self.refused("cmux_open", {"repo": "tool", "source": "x"}))

    def test_gitlab_subgroups_open_into_their_last_part(self):
        self.write_config(sources=f"""
            [gitlab]
            repos = my-group/*
            clone = {self.remotes}/{{repo}}.git
            """)
        self.remote("my-group/sub/app")
        out = self.call("cmux_open", {"repo": "my-group/sub/app"})
        self.assertEqual(out["folder"], m.tilde(os.path.join(self.ws, "app")))
        self.assertTrue(os.path.isdir(os.path.join(self.ws, "app", ".git")))


class WorkspaceToolTests(Base):
    def test_actions_map_to_fixed_cmux_commands(self):
        self.call("cmux_select", {"workspace": WS2})
        self.call("cmux_rename", {"workspace": WS2, "title": "New name"})
        self.call("cmux_color", {"workspace": WS2, "color": "blue"})
        self.call("cmux_color", {"workspace": WS2, "color": None})
        self.call("cmux_describe", {"workspace": WS2, "description": "Ship it"})
        self.call("cmux_describe", {"workspace": WS2, "description": None})
        self.call("cmux_pin", {"workspace": WS2, "pinned": True})
        self.call("cmux_pin", {"workspace": WS2, "pinned": False})
        self.call("cmux_move", {"workspace": WS2, "index": 0})
        w = ["workspace", WS2]
        self.assertEqual(self.changes(), [
            w + ["focus"], w + ["rename", "New name"], w + ["update", "--color", "blue"], w + ["update", "--clear-color"],
            w + ["update", "--description", "Ship it"], w + ["update", "--clear-description"], w + ["pin"],
            w + ["unpin"], w + ["move", "--index", "0"]])

    def test_windows(self):
        self.write_json("windows.json", [{"id": WIN, "workspaces": [WS1, WS2], "workspace": WS2, "key_window": True}])
        self.assertEqual(self.call("cmux_window_list")["windows"],
                         [{"window": WIN, "workspaces": 2, "selected_workspace": WS2, "front": True}])
        self.call("cmux_move", {"workspace": WS2, "window": WIN})
        self.call("cmux_move", {"workspace": WS2, "window": "new"})
        self.assertEqual(self.changes(), [["workspace", "move-to-window", "--target", WS2, "--window", WIN],
                                          ["workspace", "move-to-new-window", "--target", WS2]])
        self.assertIn("window must be", self.refused("cmux_move", {"workspace": WS2, "window": "--all"}))
        self.assertIn("not both", self.refused("cmux_move", {"workspace": WS2, "window": WIN, "index": 1}))
        self.assertIn("index must be", self.refused("cmux_move", {"workspace": WS2}))

    def test_move_refuses_pinned_workspaces(self):
        self.set_list([workspace(WS1, "Project A", "/somewhere/a", key=OWN_ID, pinned=True),
                       workspace(WS2, "Project B", "/somewhere/b")])
        self.assertIn("unpin it first", self.refused("cmux_move", {"workspace": WS1, "index": 2}))
        self.assertFalse(self.argv("workspace", WS1, "move"))
        self.call("cmux_move", {"workspace": WS2, "index": 0})
        self.assertEqual(self.calls()[-1]["argv"], ["workspace", WS2, "move", "--index", "0"])

    def test_arguments_are_checked(self):
        for args in [{"workspace": "2"}, {"workspace": "workspace:2"}, {"workspace": WS2 + "; ls"},
                     {"workspace": "--window"}, {"workspace": "focused"}, {"workspace": "name:Project B"},
                     {"workspace": OWN_ID}, {"workspace": WS2, "title": "-x"}, {"workspace": WS2, "title": "a\nb"},
                     {"workspace": WS2, "title": "x" * 101}, {"workspace": WS2}]:
            self.refused("cmux_rename", args)
        self.refused("cmux_pin", {"workspace": WS2, "pinned": "yes"})
        for index in [-1, 1000, "0", True, 1.5]:
            self.refused("cmux_move", {"workspace": WS2, "index": index})
        self.assertIn("does not take", self.refused("cmux_select", {"workspace": WS2, "x": 1}))
        self.assertEqual(self.calls(), [])

    def test_unsafe_cmux_commands_are_no_tools(self):
        names = {t["name"] for t in m.tool_specs(m.load_config())}
        for bad in ["cmux_send", "cmux_send_key", "cmux_read_screen", "cmux_close", "cmux_browser",
                    "cmux_pane_focus", "cmux_pane_resize", "cmux_pr", "cmux_usage", "cmux_window_new"]:
            self.assertNotIn(bad, names)
        self.assertIn("unknown tool", self.refused("cmux_send", {"text": "rm -rf ~"}))


class OwnWorkspaceTests(Base):
    def test_notify_status_progress_log_target_this_session(self):
        self.in_cmux()
        self.call("cmux_notify", {"title": "Done", "body": "Tests pass"})
        self.call("cmux_status", {"value": "tests running"})
        self.call("cmux_status", {"value": None})
        self.call("cmux_progress", {"value": 0.5, "label": "build"})
        self.call("cmux_progress", {"value": None})
        self.call("cmux_log", {"message": "tests pass"})
        own = ["workspace", WS1]
        self.assertEqual(self.changes(), [
            ["notify", "--title", "Done", "--body", "Tests pass", "--workspace", WS1],
            own + ["status", "set", "agent", "tests running"], own + ["status", "clear", "agent"],
            own + ["progress", "set", "0.500", "--label", "build"], own + ["progress", "clear"],
            own + ["log", "append", "tests pass"]])

    def test_unknown_own_workspace_is_refused(self):
        self.assertIn("workspace is unknown", self.refused("cmux_notify", {"title": "x"}))
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.refused("cmux_progress", {"value": 2})
        self.refused("cmux_status", {"key": "a b", "value": "x"})
        self.refused("cmux_log", {"message": "two\nlines"})
        self.refused("cmux_log", {"message": "--level error"})

    def test_tab_rename_renames_the_own_tab(self):
        self.in_cmux()
        self.assertEqual(self.call("cmux_tab_rename", {"title": "fix login"}), {"tab": OWN_TAB, "title": "fix login"})
        self.assertEqual(self.changes(), [["tab", OWN_TAB, "rename", "fix login"]])
        self.refused("cmux_tab_rename", {"title": "--name x"})
        self.assertIn("not a pane this session opened", self.refused("cmux_tab_rename", {"title": "x", "pane": LEAD}))
        os.environ.pop("CMUX_TUI_TERMINAL_ID")
        self.assertIn("pane is unknown", self.refused("cmux_tab_rename", {"title": "x"}))

    def test_todo_acts_on_the_own_checklist_by_number_and_never_clears_it(self):
        self.in_cmux()
        self.write_json("checklist.json", [{"items": [
            {"id": ident("chk", 1), "text": "user item", "origin": "user", "state": "todo"},
            {"id": ident("chk", 2), "text": "write tests", "origin": "agent", "state": "todo"}]}])
        self.call("cmux_todo", {"action": "add", "text": "write tests"})
        self.call("cmux_todo", {"action": "start", "item": 2})
        self.call("cmux_todo", {"action": "check", "item": 2})
        self.call("cmux_todo", {"action": "uncheck", "item": 2})
        self.call("cmux_todo", {"action": "rm", "item": 2})
        self.assertEqual(self.call("cmux_todo", {"action": "list"})["todo"],
                         [{"item": 1, "text": "user item", "state": "todo"},
                          {"item": 2, "text": "write tests", "state": "todo"}])
        own, item = ["workspace", WS1, "checklist"], ident("chk", 2)
        self.assertEqual(self.changes(), [
            own + ["add", "write tests", "--origin", "agent"], own + ["update", item, "--state", "in_progress"],
            own + ["update", item, "--state", "done"], own + ["update", item, "--state", "todo"],
            own + ["remove", item]])
        self.assertIn("action must be one of", self.refused("cmux_todo", {"action": "clear"}))
        self.assertIn("item must be", self.refused("cmux_todo", {"action": "check", "item": 0}))
        self.assertIn("item must be", self.refused("cmux_todo", {"action": "check", "item": "1"}))
        self.assertIn("there is no item 3", self.refused("cmux_todo", {"action": "check", "item": 3}))
        self.refused("cmux_todo", {"action": "add", "text": "--state done"})
        self.refused("cmux_todo", {"action": "add", "text": "x", "item": 1})

    def test_flash_takes_the_own_pane_or_an_opened_one(self):
        self.in_cmux()
        self.call("cmux_flash")
        self.assertEqual(self.changes(), [["pane", "flash-focused", "--target", LEAD]])
        self.assertIn("not a pane this session opened", self.refused("cmux_flash", {"pane": ident("pane", 3)}))

    def test_help_runs_only_cmux_help(self):
        self.write_config(settings="allow =")
        out = self.call("cmux_help")
        self.assertIn("cannot run these commands", out["note"])
        self.call("cmux_help", {"topic": "agents"})
        self.assertEqual(self.argv(), [["--help"], ["help", "agents"]])
        for bad in ["send", "--help", "agents --x", "chief", 1]:
            self.assertIn("topic must be one of", self.refused("cmux_help", {"topic": bad}))

    def test_close_is_opt_in_and_never_the_own_workspace(self):
        self.assertIn("unknown tool", self.refused("cmux_close", {"workspace": WS2}))
        self.write_config(settings="allow = organize, close")
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.assertIn("own workspace", self.refused("cmux_close", {"workspace": WS1}))
        self.assertEqual(self.call("cmux_close", {"workspace": WS2}), {"closed": WS2})
        self.assertEqual(self.calls()[-1]["argv"], ["workspace", WS2, "close"])


PANES = """allow = organize, helpers
            max_panes = 2
            [commands]
            worker = cbox --worker
            shell = zsh"""
P1, P2, P3, P4 = (new_id("pane", n) for n in range(1, 5))


def leaf(pane):
    return {"kind": "leaf", "pane_id": pane, "tab_ids": []}


def split(n, direction, first, second, ratio=0.5):
    return {"kind": "split", "split_id": ident("split", n), "direction": direction, "ratio": ratio,
            "first": first, "second": second}


class PaneTests(Base):
    def setUp(self):
        super().setUp()
        self.write_config(settings=PANES)
        self.in_cmux()

    def open(self, command="worker", **kw):
        return self.call("cmux_pane_open", dict(command=command, **kw))["pane"]

    def splits(self):
        """(where, the pane split) of each pane split."""
        return [(c[3], c[1]) for c in self.argv("pane") if c[2:3] == ["split"] and c[3] in ("--right", "--down")]

    def set_layout(self, root):
        self.write_json("layout.json", {"root": root, "screen_id": SCREEN})

    def test_off_unless_allowed_and_needs_commands(self):
        self.write_config()
        names = {t["name"] for t in m.tool_specs(m.load_config())}
        self.assertFalse({n for n in names if n.startswith("cmux_pane")})
        self.assertIn("unknown tool", self.refused("cmux_pane_open", {"command": "worker"}))
        self.write_config(settings="allow = helpers")
        with self.assertRaises(m.Refused) as cm:
            m.load_config()
        self.assertIn("helpers needs a command", str(cm.exception))

    def test_open_runs_only_a_named_command_next_to_the_own_pane(self):
        out = self.call("cmux_pane_open", {"command": "worker", "label": "fix-12"})
        self.assertEqual(out, {"pane": P1, "command": "worker", "label": "fix-12"})
        self.assertEqual(self.argv("pane", LEAD, "split"), [["pane", LEAD, "split", "--right", "--shell",
                                                            "exec cbox --worker || exit"]])
        self.assertEqual(self.argv("tab", new_id("tab", 1)), [["tab", new_id("tab", 1), "rename", "fix-12"]])
        self.assertIn("command must be one of: shell, worker", self.refused("cmux_pane_open", {"command": "rm -rf ~"}))
        self.assertIn("does not take", self.refused("cmux_pane_open", {"command": "worker", "cwd": "/"}))
        self.assertIn("does not take", self.refused("cmux_pane_open", {"command": "worker", "direction": "down"}))

    def test_lead_keeps_full_height(self):
        self.write_config(settings=PANES.replace("max_panes = 2", "max_panes = 4"))
        a, b, c, d = (self.open() for _ in range(4))
        # First right of the lead, then down in that column, always splitting the tallest pane.
        self.assertEqual(self.splits(), [("--right", LEAD), ("--down", a), ("--down", a), ("--down", b)])
        self.assertEqual((a, b, c, d), (P1, P2, P3, P4))
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(f"{a}\n{b}\n{c}\n{d}\n")
        self.open()  # all gone: right of the lead again
        self.assertEqual(self.splits()[-1], ("--right", LEAD))

    def test_lead_gets_lead_width(self):
        self.set_layout(split(1, "horizontal", leaf(LEAD), leaf(P1)))
        self.open()
        self.assertEqual(self.argv("pane", LEAD, "split", "ratio"),
                         [["pane", LEAD, "split", "ratio", "set", "--split", ident("split", 1), "--ratio", "0.600"]])
        self.write_config(settings=PANES.replace("[commands]", "lead_width = 75\n            [commands]"))
        self.open()
        self.assertEqual(self.argv("pane", LEAD, "split", "ratio")[-1][-1], "0.750")
        for bad in ("49", "91", "wide"):
            self.write_config(settings=PANES.replace("[commands]", f"lead_width = {bad}\n            [commands]"))
            with self.assertRaises(m.Refused) as cm:
                m.load_config()
            self.assertIn("lead_width must be a number from 50 to 90", str(cm.exception))

    def test_layout_of_others_is_left_alone(self):
        other = ident("pane", 6)
        for root in (split(1, "horizontal", leaf(LEAD), split(2, "vertical", leaf(P1), leaf(other))),  # not all ours
                     split(1, "vertical", leaf(LEAD), leaf(P1)),  # below, not beside
                     split(1, "horizontal", leaf(P1), leaf(LEAD)),  # the lead on the right
                     {"kind": "split"}):
            self.set_layout(root)
            p = self.open()
            self.call("cmux_pane_close", {"pane": p})
        self.assertEqual(self.argv("pane", LEAD, "split", "ratio"), [])

    def test_two_columns_of_four_at_most_take_a_third_each(self):
        self.write_config(settings=PANES.replace("max_panes = 2", "max_panes = 8"))
        p = [self.open() for _ in range(4)]
        col1 = split(3, "vertical", leaf(p[0]), split(4, "vertical", leaf(p[1]), leaf(p[2])))
        self.set_layout(split(1, "horizontal", split(2, "horizontal", leaf(LEAD), leaf(new_id("pane", 5))), col1))
        p += [self.open() for _ in range(4)]
        # Column 1 fills to four, then a second column opens right of the lead.
        self.assertEqual(self.splits(), [("--right", LEAD), ("--down", p[0]), ("--down", p[0]), ("--down", p[1]),
                                         ("--right", LEAD), ("--down", p[4]), ("--down", p[4]), ("--down", p[5])])
        ratio = ["pane", LEAD, "split", "ratio", "set", "--split"]
        self.assertEqual(self.argv("pane", LEAD, "split", "ratio")[-2:],
                         [ratio + [ident("split", 2), "--ratio", "0.500"], ratio + [ident("split", 1), "--ratio", "0.667"]])
        self.assertIn("max_panes = 8", self.refused("cmux_pane_open", {"command": "worker"}))
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(p[2] + "\n")  # a pane of column 1 ends: the next one goes there again
        self.open()
        self.assertEqual(self.splits()[-1], ("--down", p[0]))

    def test_list_names_the_commands(self):
        self.assertEqual(self.call("cmux_pane_list")["commands"], ["shell", "worker"])

    # The exact cmux argv of every pane tool (docs/cmux-cli-check.md has the
    # matching checklist for a real cmux).
    def test_exact_cmux_argv_per_pane_tool(self):
        p = self.open("shell")
        term, tab = new_id("term", 1), new_id("tab", 1)
        self.assertEqual([a for a in self.argv("tab") if "rename" in a], [])  # no label, no rename
        self.call("cmux_pane_list")
        self.assertEqual(self.argv("pane", p, "show"), [["pane", p, "show"]])  # still there?
        self.call("cmux_pane_send", {"pane": p, "text": "run the tests"})
        self.assertEqual(m.KEYS, {"enter": "enter", "escape": "escape", "tab": "tab", "up": "up", "down": "down",
                                  "ctrl-c": "ctrl+c"})
        for key in m.KEYS:
            self.call("cmux_pane_key", {"pane": p, "key": key})
        self.assertEqual(self.call("cmux_pane_read", {"pane": p, "lines": 20})["screen"], f"screen of {term}")
        self.call("cmux_pane_read", {"pane": p})
        self.call("cmux_tab_rename", {"pane": p, "title": "b"})
        self.call("cmux_pane_focus", {"pane": p})
        self.assertEqual(self.call("cmux_pane_close", {"pane": p}), {"closed": p})
        t = ["terminal", term]
        self.assertEqual([a for a in self.changes() if a[:2] != ["pane", LEAD]], [
            t + ["send", "--text", "run the tests", "--wait", "none"],
            *[t + ["keys", k] for k in m.KEYS.values()],
            t + ["screen", "read", "--lines", "20"], t + ["screen", "read", "--lines", "50"],
            ["tab", tab, "rename", "b"], ["pane", p, "focus"], ["pane", p, "close"], t + ["close"]])
        self.assertEqual(self.call("cmux_pane_list")["panes"], [])
        # No --force: cmux then refuses to type into an agent that waits on a question.
        self.assertFalse([c for c in self.calls() if "--force" in c["argv"]])
        # No default targets: cmux gets neither the caller's workspace nor its terminal.
        self.assertEqual({(c["ws"], c["sf"], c["term"]) for c in self.calls()}, {(None, None, None)})

    def test_swap_takes_two_own_panes(self):
        a, b = self.open(), self.open()
        self.assertEqual(self.call("cmux_pane_swap", {"pane": a, "with": b}), {"swapped": [a, b]})
        self.assertEqual(self.changes()[-1], ["pane", a, "swap", "--other-workspace", WS1, "--other-screen", SCREEN,
                                              "--other-pane", b])
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_swap", {"pane": a, "with": LEAD}))
        self.assertIn("another pane", self.refused("cmux_pane_swap", {"pane": a, "with": a}))

    def test_resize_moves_the_divider_next_to_the_pane(self):
        top, bottom = self.open(), self.open()
        self.set_layout(split(1, "horizontal", leaf(LEAD), split(2, "vertical", leaf(top), leaf(bottom), 0.5), 0.6))
        self.assertEqual(self.call("cmux_pane_resize", {"pane": top, "size": "wider"}),
                         {"pane": top, "size": "wider", "share": 50})
        for pane, size in [(top, "narrower"), (top, "taller"), (top, "shorter"), (bottom, "taller"),
                           (bottom, "shorter")]:
            self.call("cmux_pane_resize", {"pane": pane, "size": size, "amount": 20})
        s1, s2 = ["--split", ident("split", 1), "--ratio"], ["--split", ident("split", 2), "--ratio"]
        self.assertEqual([a[-4:] for a in self.argv("pane") if a[2:4] == ["split", "ratio"]][-6:], [
            s1 + ["0.500"],  # wider: the lead gives 10 of its 60
            s1 + ["0.800"],  # narrower: the lead takes 20
            s2 + ["0.700"],  # taller: the top pane takes 20 from the one below
            s2 + ["0.300"],
            s2 + ["0.300"],  # the lower pane taller: the divider moves up
            s2 + ["0.700"]])
        self.write_json("layout.json", {"root": split(1, "horizontal", leaf(LEAD), leaf(top), 0.85)})
        self.assertEqual(self.call("cmux_pane_resize", {"pane": top, "size": "narrower", "amount": 40})["share"], 10)

    def test_resize_never_gives_space_to_others(self):
        p = self.open()
        self.set_layout(split(1, "horizontal", leaf(LEAD), split(2, "vertical", leaf(p), leaf(ident("pane", 6)))))
        n = len(self.calls())
        for size in ("shorter", "taller"):  # the divider between them moves either way
            self.assertIn("not this session's", self.refused("cmux_pane_resize", {"pane": p, "size": size}))
        for args in [{"pane": p, "size": "sideways"}, {"pane": p}, {"pane": p, "size": "wider", "amount": 0},
                     {"pane": p, "size": "wider", "amount": 41}, {"pane": p, "size": "wider", "amount": "5"},
                     {"pane": p, "direction": "left"}]:
            self.refused("cmux_pane_resize", args)
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_resize", {"pane": LEAD, "size": "wider"}))
        self.set_layout(leaf(p))
        self.assertIn("no divider to move", self.refused("cmux_pane_resize", {"pane": p, "size": "wider"}))
        self.assertFalse([c for c in self.calls()[n:] if c["argv"][2:4] == ["split", "ratio"]])

    def test_close_of_a_pane_that_is_already_gone(self):
        p = self.open()
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(p + "\n")
        self.assertEqual(self.call("cmux_pane_close", {"pane": p}), {"closed": p})
        self.assertEqual(self.call("cmux_pane_list")["panes"], [])

    def test_arguments_are_checked(self):
        p = self.open()
        n = len(self.calls())
        for tool, args in [("cmux_pane_send", {"pane": p, "text": "a\nb"}),
                           ("cmux_pane_send", {"pane": p, "text": "\x1b[A"}),
                           ("cmux_pane_send", {"pane": p, "text": "--force"}),
                           ("cmux_pane_send", {"pane": p, "text": "x" * 4001}),
                           ("cmux_pane_send", {"pane": p, "text": "x", "enter": False}),
                           ("cmux_pane_key", {"pane": p, "key": "ctrl-d"}),
                           ("cmux_pane_read", {"pane": p, "lines": 201}),
                           ("cmux_pane_read", {"pane": "surface:1"}),
                           ("cmux_pane_read", {"pane": "caller"}),
                           ("cmux_pane_read", {"pane": p + "; ls"})]:
            self.refused(tool, args)
        self.assertEqual(len(self.calls()), n)
        self.call("cmux_pane_send", {"pane": p, "text": "printf 'a\\nb'"})  # cmux types a backslash as it is
        self.assertEqual(self.calls()[-1]["argv"][-3], "printf 'a\\nb'")

    def test_other_panes_are_out_of_reach(self):
        p = self.open()
        os.environ["CMUX_TUI_TERMINAL_ID"] = ident("term", 8)  # another session, same workspace
        for tool, args in [("cmux_pane_send", {"pane": p, "text": "x"}), ("cmux_pane_read", {"pane": p}),
                           ("cmux_pane_key", {"pane": p, "key": "enter"}), ("cmux_pane_close", {"pane": p}),
                           ("cmux_pane_focus", {"pane": p}), ("cmux_tab_rename", {"pane": p, "title": "x"})]:
            self.assertIn("not a pane this session opened", self.refused(tool, args))
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_read", {"pane": LEAD}))
        self.assertEqual(self.call("cmux_pane_list")["panes"], [])
        del os.environ["CMUX_TUI_TERMINAL_ID"]
        self.assertIn("pane is unknown", self.refused("cmux_pane_read", {"pane": p}))
        self.assertIn("pane is unknown", self.refused("cmux_pane_open", {"command": "worker"}))
        os.environ["CMUX_TUI_TERMINAL_ID"] = OWN_TERM  # the same terminal again, e.g. a restarted lead
        self.assertEqual([x["pane"] for x in self.call("cmux_pane_list")["panes"]], [p])

    def test_limit_counts_panes_that_still_exist(self):
        a = self.open()
        self.open("shell")
        self.assertIn("max_panes = 2", self.refused("cmux_pane_open", {"command": "worker"}))
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(a + "\n")  # its command ended: cmux closed it
        self.open()
        self.assertEqual(self.call("cmux_pane_list")["open"], 2)

    def test_records_of_old_cmux_are_dropped(self):
        os.makedirs(os.path.join(self.t, "state", "cmux-safe-mcp"))
        self.write_json(os.path.join("state", "cmux-safe-mcp", "panes.json"), {
            "surface:100": {"owner": "surface:7", "workspace": "workspace:1"}})
        self.assertEqual(self.call("cmux_pane_list")["open"], 0)

    def test_settings_problems(self):
        for settings, want in [("allow = helpers\nmax_panes = 0\n[commands]\nw = x", "max_panes must be"),
                               ("allow = helpers\nmax_panes = 9\n[commands]\nw = x", "from 1 to 8"),
                               ("allow = helpers\n[commands]\nW! = x", "[commands] w!: a name"),
                               ("allow = helpers\n[commands]\nw =", "[commands] w must be one command")]:
            self.write_config(settings=settings)
            with self.assertRaises(m.Refused) as cm:
                m.load_config()
            self.assertIn(want, str(cm.exception), settings)


class ShowTests(Base):
    def setUp(self):
        super().setUp()
        self.write_config(settings="allow = show")
        self.folder = os.path.realpath(os.path.join(self.t, "own"))
        os.makedirs(os.path.join(self.folder, "docs"))
        subprocess.run(["git", "init", "-q", self.folder], check=True)
        with open(os.path.join(self.folder, "docs", "plan.md"), "w") as f:
            f.write("# plan\n")
        with open(os.path.join(self.t, "secret.md"), "w") as f:
            f.write("secret\n")
        os.symlink(os.path.join(self.t, "secret.md"), os.path.join(self.folder, "link.md"))
        with open(os.path.join(self.folder, "notes.txt"), "w") as f:
            f.write("x\n")
        self.own_terminal(self.folder)
        self.in_cmux()

    def test_off_below_show(self):
        self.write_config()
        self.assertIn("unknown tool", self.refused("cmux_show", {"file": "docs/plan.md"}))

    def test_markdown_from_the_own_folder_only(self):
        self.assertEqual(self.call("cmux_show", {"file": "docs/plan.md"}), {"shown": "docs/plan.md"})
        self.assertEqual(self.argv("browser"), [["browser", "open-markdown-file", "--target", LEAD, "--path",
                                                 os.path.join(self.folder, "docs", "plan.md")]])
        for bad in ["../secret.md", "link.md", os.path.join(self.t, "secret.md"), "notes.txt", "nope.md"]:
            self.refused("cmux_show", {"file": bad})
        self.assertEqual(len(self.argv("browser")), 1)
        self.assertIn("either file", self.refused("cmux_show", {}))
        self.assertIn("either file", self.refused("cmux_show", {"file": "docs/plan.md", "diff": True}))
        self.assertIn("diff must be true", self.refused("cmux_show", {"diff": "staged"}))

    def test_diff_viewer_of_the_own_folder(self):
        self.assertEqual(self.call("cmux_show", {"diff": True}), {"shown": "diff", "repo": m.tilde(self.folder)})
        self.assertEqual(self.argv("browser"), [["browser", "open-diff-viewer", "--target", LEAD, "--path", self.folder]])

    def test_without_its_terminal_the_viewer_opens_where_cmux_puts_it(self):
        os.environ.pop("CMUX_TUI_TERMINAL_ID")
        self.set_list([workspace(WS1, "Project A", self.folder, key=OWN_ID)])
        self.call("cmux_show", {"diff": True})
        self.assertEqual(self.argv("browser"), [["browser", "open-diff-viewer", "--path", self.folder]])

    def test_comments_of_the_own_repo(self):
        self.assertEqual(self.call("cmux_comments"), {"comments": [{"filePath": "a.py", "message": "why?"}]})
        self.assertEqual(self.argv("git"), [["git", "comments", "list", "--root", self.folder]])

    def test_repo_picks_a_git_repo_inside_a_folder_of_repos(self):
        apps = os.path.realpath(os.path.join(self.t, "apps"))
        os.makedirs(os.path.join(apps, "notes"))
        subprocess.run(["git", "init", "-q", os.path.join(apps, "my-app")], check=True)
        subprocess.run(["git", "init", "-q", os.path.join(self.t, "elsewhere")], check=True)
        self.own_terminal(apps)
        self.assertIn("is not a git repo: give repo", self.refused("cmux_comments"))
        self.call("cmux_comments", {"repo": "my-app"})
        self.call("cmux_show", {"diff": True, "repo": "my-app/"})
        self.assertEqual(self.argv("git")[-1], ["git", "comments", "list", "--root", os.path.join(apps, "my-app")])
        self.assertEqual(self.argv("browser")[-1][-1], os.path.join(apps, "my-app"))
        for bad in ["notes", "../elsewhere", os.path.join(self.t, "elsewhere"), "nope", ""]:
            self.assertIn("repo must be", self.refused("cmux_comments", {"repo": bad}), bad)
        self.assertIn("repo is for diff", self.refused("cmux_show", {"file": "x.md", "repo": "my-app"}))

    def test_unknown_folder_is_refused(self):
        os.environ.pop("CMUX_TUI_TERMINAL_ID")
        self.set_list([workspace(WS1, "Project A", None, key=OWN_ID)])
        self.assertIn("no folder", self.refused("cmux_comments"))


AGENTS = [{"name": "alpha", "terminal": ident("term", 2), "harness": "claude", "status": "idle",
           "workspace_id": WS2, "workspace": "Project B", "title": "fix", "last_reply": "SECRET reply"},
          {"name": None, "terminal": ident("term", 3), "harness": "codex", "status": "working",
           "workspace_id": WS2, "workspace": "Project B", "title": "docs", "last_reply": "SECRET reply"}]


class TrustTests(Base):
    def setUp(self):
        super().setUp()
        self.write_config(settings="allow = terminals messages web history programs")
        self.in_cmux()

    def test_each_tool_needs_its_permission(self):
        self.write_config(settings="allow = web")
        names = {t["name"] for t in m.tool_specs(m.load_config())}
        self.assertEqual({n for n in names if m.TOOL_PERMISSIONS[n]}, {"cmux_browser_open"})
        self.assertIn("unknown tool", self.refused("cmux_screen_read", {"workspace": WS2}))

    def test_screen_read_reads_one_or_every_terminal(self):
        self.write_json("terminal-list.json", [{"id": ident("term", 2)}, {"id": ident("term", 3)}, {"id": "bogus"}])
        out = self.call("cmux_screen_read", {"workspace": WS2})
        self.assertEqual(out["screens"], {ident("term", 2): "screen of " + ident("term", 2),
                                          ident("term", 3): "screen of " + ident("term", 3)})
        self.assertEqual(self.argv("terminal", "list"), [["terminal", "list", "--workspace", WS2]])
        self.call("cmux_screen_read", {"workspace": WS2, "terminal": ident("term", 5), "lines": 10})
        self.assertEqual(self.calls()[-1]["argv"], ["terminal", ident("term", 5), "screen", "read", "--lines", "10"])
        self.refused("cmux_screen_read", {"workspace": WS2, "lines": 500})
        self.refused("cmux_screen_read", {"workspace": WS2, "terminal": "--selection"})

    def test_screenshot_comes_back_as_an_image_and_leaves_no_file(self):
        out = self.call("cmux_screenshot")
        self.assertEqual(out["_image"], ("image/png", "UE5HREFUQQ=="))
        path = self.argv("window", "screenshot")[0][-1]
        self.assertFalse(os.path.exists(path))

    def test_messages_go_to_the_agent_of_a_workspace_with_the_sender_title(self):
        self.write_json("agents.json", AGENTS[:1])
        self.assertEqual(self.call("cmux_agent_message", {"workspace": WS2, "text": "tests pass on dev"})["to"], "alpha")
        self.write_json("agents.json", AGENTS)
        self.assertIn("several agents run there — give agent, one of: alpha (claude), " + ident("term", 3) + " (codex)",
                      self.refused("cmux_agent_message", {"workspace": WS2, "text": "x"}))
        self.call("cmux_agent_message", {"workspace": WS2, "text": "x", "agent": ident("term", 3)})
        self.assertIn("no such agent", self.refused("cmux_agent_message", {"workspace": WS2, "text": "x",
                                                                           "agent": "beta"}))
        self.assertIn("no agent runs in", self.refused("cmux_agent_message", {"workspace": WS1, "text": "x"}))
        self.call("cmux_agent_inbox", {"mark_read": True})
        self.assertEqual(self.argv("agent"), [
            ["agent", "message", "alpha", "--from", "Project A", "--", "tests pass on dev"],
            ["agent", "message", ident("term", 3), "--from", "Project A", "--", "x"],
            ["agent", "inbox", OWN_TERM, "--ack"]])
        for bad in [{"workspace": WS2, "text": "-"}, {"workspace": WS2, "text": "x", "agent": "--all"}]:
            self.refused("cmux_agent_message", bad)

    def test_browser_opens_only_web_addresses(self):
        self.call("cmux_browser_open", {"url": "https://example.com/a?b=c"})
        self.assertEqual(self.argv("browser"), [["browser", "open", "https://example.com/a?b=c", "--workspace", WS1]])
        for bad in ["file:///etc/passwd", "javascript:alert(1)", "https://a b", "--help", "surface:3"]:
            self.refused("cmux_browser_open", {"url": bad})

    def test_history_and_activity(self):
        self.assertIn("query is missing", self.refused("cmux_history"))
        self.call("cmux_history", {"query": "deploy", "limit": 5})
        self.call("cmux_activity", {"kind": "notifications"})
        self.assertEqual(self.argv("agent") + self.argv("notification"), [
            ["agent", "search", "deploy", "-n", "5"],
            ["notification", "list", "--limit", "100"]])
        self.assertEqual(self.call("cmux_activity", {"kind": "events"})["events"].splitlines()[0], '{"seq": 1}')
        self.write_json("agents.json", AGENTS)
        out = self.call("cmux_activity", {"kind": "agents"})
        self.assertEqual(out["agents"][0], {"name": "alpha", "harness": "claude", "status": "idle",
                                            "workspace": "Project B", "title": "fix"})
        self.assertNotIn("SECRET", json.dumps(out))
        self.refused("cmux_history", {"query": "--json"})
        self.refused("cmux_activity", {"kind": "processes"})

    def test_instructions_say_when_screens_are_readable(self):
        self.assertIn("read any terminal", m.instructions(m.load_config()))
        self.write_config()
        self.assertIn("cannot type into terminals or read them", m.instructions(m.load_config()))

    def test_screenshot_over_the_protocol_is_image_content(self):
        p = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, timeout=30, env=os.environ,
                           input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                             "params": {"name": "cmux_screenshot"}}) + "\n")
        content = json.loads(p.stdout)["result"]["content"][0]
        self.assertEqual((content["type"], content["mimeType"], content["data"]), ("image", "image/png", "UE5HREFUQQ=="))


class PermissionTests(Base):
    def names(self, settings=""):
        self.write_config(settings=settings)
        return {t["name"] for t in m.tool_specs(m.load_config())}

    def test_every_tool_has_a_permission(self):
        self.assertEqual(set(m.TOOL_PERMISSIONS), {t[0] for t in m.TOOLS})
        self.assertTrue(set(m.TOOL_PERMISSIONS.values()) - {None} <= set(m.PERMISSIONS))
        self.assertEqual(set(m.PERMISSION_TEXT), set(m.PERMISSIONS))
        self.assertEqual(set(m.RISK_TEXT), set(m.RISKY))

    def test_what_is_allowed_is_exactly_what_is_listed(self):
        always = {n for n, p in m.TOOL_PERMISSIONS.items() if p is None}
        self.assertEqual(self.names("allow ="), always)
        for p in m.PERMISSIONS:
            extra = "organize, close" if p == "close" else p
            cmds = "\n[commands]\nworker = cbox" if p == "helpers" else ""
            want = always | {n for n, q in m.TOOL_PERMISSIONS.items() if q in extra.replace(",", " ").split()}
            self.assertEqual(self.names(f"allow = {extra}{cmds}"), want, p)

    def test_no_allow_line_means_organize(self):
        self.assertEqual(m.load_config()["allow"], {"organize"})
        self.assertIn("cmux_list", self.names())
        self.assertNotIn("cmux_show", self.names())

    def test_close_needs_organize(self):
        self.assertNotIn("cmux_close", self.names("allow = close"))
        self.assertIn("cmux_close", self.names("allow = organize, close"))

    def test_unknown_names_say_how_to_fix(self):
        for settings, want in [("allow = everything", "allow = everything is unknown"),
                               ("allow = panes", "easiest: csafe setup"),
                               ("level = trust", "[settings] level is unknown"),
                               ("allow = helpers", "run csafe setup")]:
            self.write_config(settings=settings)
            with self.assertRaises(m.Refused) as cm:
                m.load_config()
            self.assertIn(want, str(cm.exception), settings)

    def test_instructions_say_when_terminals_are_readable(self):
        self.write_config(settings="allow = terminals")
        self.assertIn("read any terminal", m.instructions(m.load_config()))
        self.write_config()
        self.assertIn("cannot type into terminals or read them", m.instructions(m.load_config()))

    def check(self, *flags):
        return subprocess.run([sys.executable, SCRIPT, "check", *flags], capture_output=True, text=True,
                              timeout=30, env=os.environ).stdout

    def test_check_says_in_words_what_the_agent_may_do(self):
        self.write_config(settings="allow = organize, show, terminals, web")
        out = self.check()
        self.assertLessEqual(len(out.splitlines()), 4, out)
        self.assertIn("✔ ready: 2 workspaces", out)
        self.assertIn("the agent may: notify you, see and organize your workspaces, show you files", out)
        self.assertIn("⚠ also: read any terminal, open web pages", out)
        self.assertNotIn("cmux_list", out)
        out = self.check("-v")
        self.assertIn("allow: organize, show, terminals, web", out)
        self.assertIn("cmux_list", out)
        self.write_config(settings="allow =")
        self.assertNotIn("⚠", self.check())

    def test_check_says_when_commands_are_set_but_panes_are_off(self):
        self.write_config(settings="allow = organize\n[commands]\nworker = cbox")
        self.assertIn("ℹ [commands] is set, but helper panes are off: add helpers to allow", self.check())
        self.write_config(settings="allow = organize, helpers\n[commands]\nworker = cbox")
        self.assertNotIn("helper panes are off", self.check())
        self.write_config(settings="allow = organize")
        self.assertNotIn("helper panes are off", self.check())


class SetupTests(Base):
    def setup(self, *answers):
        said, answers = [], list(answers)
        code = m.setup_cmd(ask=lambda prompt: (said.append(prompt), answers.pop(0))[1], say=said.append)
        self.assertEqual(answers, [], "unused answers")
        return code, "\n".join(said)

    def settings(self):
        with open(os.environ["CMUX_SAFE_MCP_CONFIG"]) as f:
            return f.read()

    def test_the_screen_lists_permissions_with_risks_and_settings(self):
        code, out = self.setup("")
        self.assertEqual(code, 0, out)
        for want in ("What may the agent do in cmux?", "   1 [x] See and organize your workspaces",
                     "   3 [ ] Start helper agents in panes beside it", "  Riskier, only if you need them:",
                     "⚠ may see passwords and tokens on screen", "  10 Repos the agent may open",
                     "github: my-org/*, someone/notes", "  14 Helper panes at once", "60 %",
                     "Type a number to change it, Enter to save:", "✔ saved"):
            self.assertIn(want, out)

    def test_numbers_switch_permissions_and_comments_stay(self):
        with open(os.environ["CMUX_SAFE_MCP_CONFIG"], "a") as f:
            f.write("# my comment\n")
        code, out = self.setup("2", "5", "1", "")
        self.assertEqual(code, 0, out)
        self.assertEqual(m.load_config()["allow"], {"show", "terminals"})
        self.assertIn("# my comment", self.settings())
        self.assertIn("⚠ also: read any terminal", out)
        code, out = self.setup("")
        self.assertEqual(self.settings().count("allow ="), 1)

    def test_close_brings_organize_and_organize_off_takes_close(self):
        self.setup("1", "4", "")
        self.assertEqual(m.load_config()["allow"], {"organize", "close"})
        self.setup("1", "")
        self.assertEqual(m.load_config()["allow"], set())

    def test_helpers_ask_for_a_command_when_none_is_set(self):
        code, out = self.setup("3", "cbox", "")
        cfg = m.load_config()
        self.assertEqual((cfg["allow"], cfg["commands"]), ({"organize", "helpers"}, {"worker": "cbox"}))
        self.write_config()
        code, out = self.setup("3", "", "")
        self.assertIn("helpers need a command", out)
        self.assertEqual(m.load_config()["allow"], {"organize"})

    def test_settings_rows_ask_for_a_value_and_check_it(self):
        code, out = self.setup("12", "cbox", "14", "9", "14", "6", "15", "75", "11", "relative", "")
        self.assertEqual(code, 0, out)
        cfg = m.load_config()
        self.assertEqual((cfg["command"], cfg["max_panes"], cfg["lead_width"]), ("cbox", 6, 75))
        self.assertIn("Helper panes at once: 1 to 8 — kept as it was", out)
        self.assertIn("Folder for repos: an absolute path", out)
        self.setup("12", "none", "")
        self.assertEqual(m.load_config()["command"], "")
        self.assertNotIn("command", self.settings())

    def test_repos_keep_change_remove_and_add_hosts(self):
        code, out = self.setup("10", "my-user/*", "gitlab", "my-group/*", "")
        self.assertEqual(code, 0, out)
        cfg = m.load_config()
        self.assertEqual([(n, src["repos"]) for n, src in cfg["sources"]],
                         [("github", "my-user/*"), ("gitlab", "my-group/*")])
        self.assertEqual(cfg["sources"][1][1]["clone"], "git@gitlab.com:{repo}.git")
        self.setup("10", "none", "", "codeberg", "me/*", "git@codeberg.org:{repo}.git", "")
        cfg = m.load_config()
        self.assertEqual([(n, src["clone"]) for n, src in cfg["sources"]],
                         [("gitlab", "git@gitlab.com:{repo}.git"), ("codeberg", "git@codeberg.org:{repo}.git")])
        self.assertNotIn("[github]", self.settings())
        code, out = self.setup("10", "not a pattern", "", "", "")
        self.assertIn("kept as it was", out)

    def test_first_run_creates_the_file(self):
        os.remove(os.environ["CMUX_SAFE_MCP_CONFIG"])
        code, out = self.setup("10", "github", "my-user/*", "")
        self.assertIn("none yet", out)
        cfg = m.load_config()
        self.assertEqual((cfg["allow"], cfg["sources"][0][0]), ({"organize"}, "github"))

    def test_unknown_settings_are_dropped_and_said(self):
        self.write_config(settings="level = trust\ntrust = screens")
        code, out = self.setup("")
        self.assertEqual(code, 0, out)
        self.assertIn("dropped settings cmux-safe-mcp doesn't know: level, trust", out)
        self.assertNotIn("level", self.settings())

    def test_a_linked_settings_file_stays_a_link(self):
        real = os.path.join(self.t, "dotfiles", "config")
        os.makedirs(os.path.dirname(real))
        shutil.move(os.environ["CMUX_SAFE_MCP_CONFIG"], real)
        os.chmod(real, 0o600)
        os.symlink(real, os.environ["CMUX_SAFE_MCP_CONFIG"])
        code, out = self.setup("2", "")
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.islink(os.environ["CMUX_SAFE_MCP_CONFIG"]))
        with open(real) as f:
            self.assertIn("allow = organize, show", f.read())
        self.assertEqual(os.stat(real).st_mode & 0o777, 0o600)
        self.assertEqual(os.listdir(os.path.dirname(real)), ["config"])

    def test_a_broken_result_is_never_saved(self):
        self.write_config(settings="max_panes = lots")
        before = self.settings()
        code, out = self.setup("")
        self.assertEqual(code, 1)
        self.assertIn("not saved", out)
        self.assertEqual(self.settings(), before)

    def test_setup_needs_a_terminal(self):
        p = subprocess.run([sys.executable, SCRIPT, "setup"], capture_output=True, text=True, timeout=30,
                           env=os.environ, stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 1)
        self.assertIn("run it in a terminal", p.stdout)


class ConfigTests(Base):
    def test_problems_name_the_line_to_fix(self):
        cases = [("bogus = 1", "", "[settings] bogus is unknown"),
                 ("allow = send", "", "allow = send is unknown"),
                 ("", "[gh]\nrepos = my-org", "is not an owner/name pattern"),
                 ("", "[gh]\nrepos = a/*\nclone = git@x:fixed.git", "clone must contain {repo}"),
                 ("", "[gh]\nrepos = a/*\ncommand = rm", "[gh] command is unknown"),
                 ("", "[gh]\n", "repos is missing"),
                 ("", "[GH]\nrepos = a/*", "a name may only contain")]
        for settings, sources, want in cases:
            self.write_config(settings=settings, sources=sources)
            with self.assertRaises(m.Refused) as cm:
                m.load_config()
            self.assertIn(want, str(cm.exception), (settings, sources))

    def test_folder_must_be_absolute(self):
        self.write_config(folder="relative/path")
        with self.assertRaises(m.Refused) as cm:
            m.load_config()
        self.assertIn("folder must be an absolute path", str(cm.exception))

    def test_missing_settings_file(self):
        os.environ["CMUX_SAFE_MCP_CONFIG"] = os.path.join(self.t, "nope")
        with self.assertRaises(m.Refused) as cm:
            m.load_config()
        self.assertIn("no settings file", str(cm.exception))


AGENT_ITEM, USER_ITEM = ident("chk", 1), ident("chk", 2)


class SidebarCleanupTests(Base):
    """What a session showed in the sidebar goes when its client goes."""

    def setUp(self):
        super().setUp()
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID

    def shows(self, status=("agent", "tests running")):
        self.write_json("status.json", [{"workspace_id": WS1, "entries": [
            {"key": status[0], "text": status[1]}, {"key": "build", "text": "compiling"}]}])

    def show(self, status=("agent", "tests running")):
        """The tools a session uses, and what cmux then shows."""
        self.call("cmux_status", {"value": "tests running"})
        self.call("cmux_progress", {"value": 0.5})
        self.call("cmux_todo", {"action": "add", "text": "run tests"})
        self.shows(status)
        self.write_json("checklist.json", [{"workspace_id": WS1, "items": [
            {"id": AGENT_ITEM, "text": "run tests", "origin": "agent", "state": "todo"},
            {"id": USER_ITEM, "text": "run tests", "origin": "user", "state": "todo"}]}])

    def record(self, pid=None):
        return os.path.join(self.t, "state", "cmux-safe-mcp", "sidebar", f"{pid or os.getpid()}.json")

    def cleared(self):
        return [c["argv"] for c in self.calls() if c["argv"][2:4] in (["status", "clear"], ["progress", "clear"],
                                                                      ["checklist", "remove"])]

    def test_end_clears_status_progress_and_own_items_only(self):
        self.show()
        m.end_sidebar(m.load_config())
        own = ["workspace", WS1]
        self.assertEqual(self.cleared(), [own + ["status", "clear", "agent"], own + ["progress", "clear"],
                                          own + ["checklist", "remove", AGENT_ITEM]])
        self.assertFalse(os.path.exists(self.record()))

    def test_a_status_someone_changed_since_stays(self):
        self.show(status=("agent", "another session's text"))
        m.end_sidebar(m.load_config())
        self.assertNotIn("status", [a[2] for a in self.cleared()])

    def test_what_the_session_cleared_itself_is_not_cleared_again(self):
        self.show()
        self.call("cmux_status", {"value": None})
        self.call("cmux_progress", {"value": None})
        self.call("cmux_todo", {"action": "rm", "item": 1})
        before = len(self.cleared())
        m.end_sidebar(m.load_config())
        self.assertEqual(self.cleared()[before:], [["workspace", WS1, "checklist", "remove", AGENT_ITEM]])

    def test_record_stays_when_cmux_refuses_and_the_next_server_sweeps_it(self):
        self.show()
        open(os.path.join(self.t, "cmux.fail"), "w").close()
        m.end_sidebar(m.load_config())
        self.assertTrue(os.path.exists(self.record()))
        os.remove(os.path.join(self.t, "cmux.fail"))
        dead = 2 ** 22 + 12345  # above macOS and Linux pid limits
        os.rename(self.record(), self.record(dead))
        live = os.getppid()
        with open(self.record(live), "w") as f:
            json.dump({"workspace": WS2, "status": {"x": "y"}, "progress": True, "todo": []}, f)
        m.sweep_sidebar(m.load_config())
        self.assertFalse(os.path.exists(self.record(dead)))
        self.assertTrue(os.path.exists(self.record(live)))
        self.assertIn(["workspace", WS1, "progress", "clear"], self.cleared())
        self.assertNotIn(["workspace", WS2, "progress", "clear"], self.cleared())

    def test_a_bad_record_runs_nothing(self):
        for n, rec in enumerate([{"workspace": "--socket", "status": {"-x": "y"}, "progress": True, "todo": ["a"]},
                                 {"workspace": "workspace:1", "progress": True}]):  # a record of cmux before 2.0
            path = self.record(2 ** 22 + 1 + n)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                json.dump(rec, f)
        m.sweep_sidebar(m.load_config())
        self.assertEqual(self.calls(), [])
        self.assertEqual(os.listdir(os.path.dirname(path)), [])

    def server(self):
        return subprocess.Popen([sys.executable, SCRIPT], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, env=os.environ)

    def ask_status(self, p):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "cmux_status", "arguments": {"value": "tests running"}}}) + "\n")
        p.stdin.flush()
        self.assertFalse(json.loads(p.stdout.readline())["result"]["isError"])
        self.shows()

    def test_server_clears_when_the_client_disconnects(self):
        p = self.server()
        self.ask_status(p)
        p.stdin.close()
        self.assertEqual(p.wait(timeout=30), 0)
        p.stdout.close()
        self.assertEqual(self.cleared(), [["workspace", WS1, "status", "clear", "agent"]])

    def test_server_clears_when_it_is_terminated(self):
        p = self.server()
        self.ask_status(p)
        p.terminate()
        p.wait(timeout=30)
        p.stdin.close()
        p.stdout.close()
        self.assertEqual(self.cleared(), [["workspace", WS1, "status", "clear", "agent"]])


class ProtocolTests(Base):
    def rpc(self, *msgs):
        p = subprocess.run([sys.executable, SCRIPT], input="".join(json.dumps(x) + "\n" for x in msgs),
                           capture_output=True, text=True, timeout=30, env=os.environ)
        return [json.loads(l) for l in p.stdout.splitlines()]

    def test_initialize_list_call_and_errors(self):
        out = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                       {"jsonrpc": "2.0", "method": "notifications/initialized"},
                       {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                       {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "cmux_list"}},
                       {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                        "params": {"name": "cmux_send", "arguments": {"text": "x"}}},
                       {"jsonrpc": "2.0", "id": 5, "method": "bogus"})
        self.assertEqual([r["id"] for r in out], [1, 2, 3, 4, 5])
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "cmux-safe-mcp")
        self.assertIn("cmux_open", [t["name"] for t in out[1]["result"]["tools"]])
        self.assertFalse(out[2]["result"]["isError"])
        self.assertIn(WS2, out[2]["result"]["content"][0]["text"])
        self.assertTrue(out[3]["result"]["isError"])
        self.assertEqual(out[4]["error"]["code"], -32601)

    def test_bad_settings_show_up_as_tool_errors(self):
        self.write_config(settings="bogus = 1")
        out = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "cmux_list"}})
        self.assertTrue(out[0]["result"]["isError"])
        self.assertIn("bogus is unknown", out[0]["result"]["content"][0]["text"])

    def test_help_lists_the_commands(self):
        for arg in ("help", "--help", "-h"):
            p = subprocess.run([sys.executable, SCRIPT, arg], capture_output=True, text=True, timeout=30, env=os.environ)
            self.assertEqual(p.returncode, 0)
            for want in ("csafe setup ", "csafe check -v", "Settings: "):
                self.assertIn(want, p.stdout)
            self.assertNotIn("[settings]", p.stdout)
        p = subprocess.run([sys.executable, SCRIPT, "bogus"], capture_output=True, text=True, timeout=30, env=os.environ)
        self.assertEqual(p.returncode, 2)

    def test_check_command(self):
        p = subprocess.run([sys.executable, SCRIPT, "check"], capture_output=True, text=True, timeout=30,
                           env=os.environ)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("2 workspaces", p.stdout)


class TipsTests(Base):
    def tips(self, text):
        with open(os.environ["CMUX_SAFE_MCP_CONFIG"], "a") as f:
            f.write("\n[tips]\n" + textwrap.dedent(text))

    def described(self):
        return {t["name"]: t["description"] for t in m.tool_specs(m.load_config())}

    def test_shipped_tips_follow_the_fixed_description(self):
        d = self.described()
        self.assertTrue(d["cmux_log"].startswith("Adds one line to the log"))
        self.assertTrue(d["cmux_log"].endswith(" Tip: " + m.TIPS["cmux_log"]))
        self.assertIn("Tip: Once per occasion", d["cmux_notify"])
        self.assertNotIn("Tip:", d["cmux_select"])
        self.assertIn("Tip:", {t["name"]: t["description"] for t in m.tool_specs(None)}["cmux_log"])

    def test_user_lines_replace_or_drop_a_tip(self):
        self.tips("""\
            cmux_log    = Log only commits and pushes.
            cmux_notify =
            cmux_select = Only when the user asks.
            """)
        d = self.described()
        self.assertTrue(d["cmux_log"].endswith(" Tip: Log only commits and pushes."))
        self.assertNotIn("Tip:", d["cmux_notify"])
        self.assertTrue(d["cmux_select"].endswith(" Tip: Only when the user asks."))
        self.assertIn("Tip: Keep it current", d["cmux_status"])  # not listed: the shipped tip stays

    def test_hash_belongs_to_the_tip(self):
        self.tips("""\
            # comments go on their own line
            cmux_log = Log merges, e.g. PR #12 ; and pushes
            """)
        self.assertTrue(self.described()["cmux_log"].endswith(" Tip: Log merges, e.g. PR #12 ; and pushes"))
        self.assertEqual(m.load_config()["folder"], os.path.realpath(self.ws))  # other sections keep inline comments

    def initialize(self):
        p = subprocess.run([sys.executable, SCRIPT], input=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n",
            capture_output=True, text=True, timeout=30, env=os.environ)
        return json.loads(p.stdout)["result"]["instructions"]

    def test_instructions_carry_the_tips_of_the_tools_on_offer(self):
        # Clients that defer tool descriptions still show the server's instructions.
        text = self.initialize()
        self.assertTrue(text.startswith(m.NOTE))
        self.assertIn("- cmux_log: " + m.TIPS["cmux_log"], text)
        self.assertNotIn("- cmux_pane_open:", text)  # panes are off: no tip for them
        self.tips("cmux_notify =\ncmux_log = Log only pushes.\n")
        text = self.initialize()
        self.assertIn("- cmux_log: Log only pushes.", text)
        self.assertNotIn("cmux_notify", text)
        self.write_config(settings=PANES)
        self.assertIn("- cmux_pane_open: Close the panes you opened", self.initialize())
        self.tips("all = off\n")
        self.assertEqual(self.initialize(), m.NOTE)

    def test_all_off_drops_every_tip(self):
        self.tips("all = off\n")
        self.assertFalse([n for n, d in self.described().items() if "Tip:" in d])

    def test_tip_problems_name_the_line_to_fix(self):
        for text, msg in [("all = on\n", "all can only be off"),
                          ("all = off\ncmux_log = x\n", "remove it, or remove cmux_log"),
                          ("cmux_typo = x\n", "cmux_typo is not a tool"),
                          ("cmux_log = " + "x" * 301 + "\n", "one line of up to 300"),
                          ("cmux_log = first\n  second\n", "one line of up to 300")]:
            self.write_config()
            self.tips(text)
            with self.assertRaises(m.Refused) as cm:
                m.load_config()
            self.assertIn(msg, str(cm.exception), text)

    def test_check_shows_the_tips_agents_see(self):
        self.tips("cmux_notify =\n")
        p = subprocess.run([sys.executable, SCRIPT, "check", "-v"], capture_output=True, text=True, timeout=30,
                           env=os.environ)
        self.assertIn("tips: what agents see", p.stdout)
        self.assertIn("  cmux_log: " + m.TIPS["cmux_log"], p.stdout)
        self.assertNotIn("cmux_notify:", p.stdout)
        self.write_config()
        self.tips("all = off\n")
        p = subprocess.run([sys.executable, SCRIPT, "check", "-v"], capture_output=True, text=True, timeout=30,
                           env=os.environ)
        self.assertIn("tips: none ([tips] all = off)", p.stdout)


class FocusedTests(Base):
    """csafe focused: exit 0 only when the session's workspace is shown and cmux is in front."""
    WS = "AAAAAAAA-1111-4222-8333-444444444444"
    SHOWN = ident("ws", 7)

    def setUp(self):
        super().setUp()
        bin_dir = os.path.join(self.t, "bin")
        os.makedirs(bin_dir)
        self.front = os.path.join(self.t, "front")
        with open(os.path.join(bin_dir, "lsappinfo"), "w") as f:
            f.write(textwrap.dedent(f"""\
                #!/bin/sh
                [ "$1" = front ] && {{ echo 'ASN:0x0-0x1:'; exit 0; }}
                [ -e "{self.front}" ] && printf '    bundleID="%s"\\n' "$(cat "{self.front}")"
                """))
        os.chmod(os.path.join(bin_dir, "lsappinfo"), 0o755)
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]
        self.set_front("com.example.cmux")
        os.environ["CMUX_WORKSPACE_ID"] = self.WS

    def set_front(self, bundle):
        with open(self.front, "w") as f:
            f.write(bundle)

    def set_focus(self, key, app=True):
        """The workspace cmux shows (its key is what CMUX_WORKSPACE_ID holds), and the app's bundle id."""
        self.write_json("focused.json", {"id": self.SHOWN, "name": "x", "extra": {"key": key}})
        if app:
            self.write_json("identify.json", {"bundle_id": "com.example.cmux", "socket_path": "/somewhere/s"})

    def run_focused(self):
        err = io.StringIO()
        with unittest.mock.patch("sys.stderr", err):
            return m.main(["csafe", "focused"]), err.getvalue()

    def test_in_front(self):
        self.set_focus(self.WS.lower())
        self.assertEqual(self.run_focused(), (0, ""))
        self.assertEqual([c["argv"] for c in self.calls()], [["workspace", "focused", "show"], ["identify"]])
        self.assertIsNone(self.calls()[-1]["ws"])  # cmux never gets the workspace as a default target

    def test_a_workspace_id_works_too(self):
        os.environ["CMUX_WORKSPACE_ID"] = self.SHOWN
        self.set_focus("CCCCCCCC-0000-4000-8000-000000000000".lower())
        self.assertEqual(self.run_focused()[0], 0)

    def test_other_workspace_shown(self):
        self.set_focus("cccccccc-0000-4000-8000-000000000000")
        self.assertEqual(self.run_focused(), (1, ""))

    def test_other_app_in_front(self):
        self.set_focus(self.WS.lower())
        self.set_front("com.example.browser")
        self.assertEqual(self.run_focused(), (1, ""))

    def test_cannot_tell(self):
        os.environ.pop("CMUX_WORKSPACE_ID")
        code, err = self.run_focused()
        self.assertEqual(code, 2)
        self.assertIn("CMUX_WORKSPACE_ID is missing", err)
        os.environ["CMUX_WORKSPACE_ID"] = self.WS
        code, err = self.run_focused()            # nothing focused
        self.assertEqual(code, 2)
        self.set_focus(self.WS.lower(), app=False)
        code, err = self.run_focused()            # the app is not reachable: prints OK, no JSON
        self.assertEqual((code, err.strip()), (2, "✖ cmux identify gave no JSON"))
        self.set_focus(self.WS.lower())
        os.remove(self.front)                     # lsappinfo says nothing
        code, err = self.run_focused()
        self.assertEqual(code, 2)
        self.assertIn("which app is in front", err)
        open(os.path.join(self.t, "cmux.fail"), "w").close()
        self.assertEqual(self.run_focused()[0], 2)


class VersionTests(Base):
    # The Homebrew formula replaces this exact text; a source without it fails `brew install`.
    PLACEHOLDER = 'VERSION = "dev"'

    def released(self, version):
        """A copy of the script with the placeholder replaced, as the formula does."""
        with open(SCRIPT) as f:
            source = f.read()
        path = os.path.join(self.t, "cmux-safe-mcp")
        with open(path, "w") as f:
            f.write(source.replace(self.PLACEHOLDER, f'VERSION = "{version}"'))
        return path

    def version_of(self, script):
        return subprocess.run([sys.executable, script, "version"], capture_output=True, text=True,
                              timeout=30).stdout.strip()

    def server_version_of(self, script):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        p = subprocess.run([sys.executable, script], input=json.dumps(msg) + "\n", capture_output=True,
                           text=True, timeout=30, env=os.environ)
        return json.loads(p.stdout)["result"]["serverInfo"]["version"]

    def test_source_has_the_placeholder_once(self):
        with open(SCRIPT) as f:
            self.assertEqual(f.read().count(self.PLACEHOLDER), 1)
        self.assertEqual(m.VERSION, "dev")

    def test_formula_and_release_workflow_match(self):
        # release.yml rewrites exact lines of the formula; if one drifts, the tap gets a broken formula.
        def read(*parts):
            with open(os.path.join(ROOT, *parts)) as f:
                return f.read()
        formula = read("Formula", "cmux-safe-mcp.rb")
        release = read(".github", "workflows", "release.yml")
        self.assertIn(f"inreplace \"cmux-safe-mcp\", '{self.PLACEHOLDER}',", formula)
        head_test = 'assert_match "cmux-safe-mcp HEAD-", shell_output("#{bin}/cmux-safe-mcp version")'
        for line in ('  license "MIT"', head_test):
            self.assertEqual(formula.count(line), 1, line)
            self.assertIn(line, release)

    def test_formula_installs_the_short_name(self):
        with open(os.path.join(ROOT, "Formula", "cmux-safe-mcp.rb")) as f:
            formula = f.read()
        self.assertIn('bin.install_symlink "cmux-safe-mcp" => "csafe"', formula)
        self.assertIn("csafe setup", formula)

    def test_help_in_sections_and_unknown_command_in_one_line(self):
        for arg in ("help", "-h", "--help"):
            p = subprocess.run([sys.executable, SCRIPT, arg], capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0)
            self.assertTrue(p.stdout.startswith("csafe — "))
            for part in ("Setup and checks", "csafe check -v", "As an MCP server", "Settings: ", "Docs: https://"):
                self.assertIn(part, p.stdout)
        p = subprocess.run([sys.executable, SCRIPT, "chek"], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertEqual(p.stderr, "✖ Unknown command: chek  (see csafe help)\n")

    def test_script_is_executable(self):
        # A manual install or a repo copy runs it directly; Homebrew sets the bit itself.
        self.assertTrue(os.access(SCRIPT, os.X_OK), "chmod +x cmux-safe-mcp and git update-index --chmod=+x")

    def test_unreleased_source_says_dev(self):
        self.assertEqual(self.version_of(SCRIPT), "cmux-safe-mcp dev")
        self.assertEqual(self.server_version_of(SCRIPT), "dev")

    def test_release_version_is_used_everywhere(self):
        for version in ("2026.01.02.3", "HEAD-abc1234"):
            script = self.released(version)
            self.assertEqual(self.version_of(script), f"cmux-safe-mcp {version}")
            self.assertEqual(self.server_version_of(script), version)


if __name__ == "__main__":
    unittest.main()
