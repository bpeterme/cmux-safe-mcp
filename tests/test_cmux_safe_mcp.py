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

# The fake cmux logs each call (argv and the env cmux-safe-mcp passes) and answers
# like the real one: "OK workspace:<n>" for new-workspace, JSON for the list.
FAKE_CMUX = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "cmux.log"), "a") as f:
        f.write(json.dumps({"argv": sys.argv[1:], "ws": os.environ.get("CMUX_WORKSPACE_ID"),
                            "sf": os.environ.get("CMUX_SURFACE_ID"),
                            "quiet": os.environ.get("CMUX_QUIET"), "cwd": os.getcwd()}) + "\\n")
    if os.path.exists(os.path.join(here, "cmux.fail")):
        sys.stderr.write("Error: ERROR: Access denied - only processes started inside cmux can connect\\n")
        sys.exit(1)
    def surface():
        return sys.argv[sys.argv.index("--surface") + 1]
    closed = os.path.join(here, "closed")
    gone = open(closed).read().split() if os.path.exists(closed) else []
    if sys.argv[1] == "new-workspace":
        print("OK workspace:42")
    elif sys.argv[1] == "new-split":
        n = len([l for l in open(os.path.join(here, "cmux.log")) if '"new-split"' in l])
        print(f"OK surface:{99 + n} workspace:1")
    elif sys.argv[1] in ("read-screen", "send", "send-key", "close-surface") and surface() in gone:
        sys.stderr.write("Error: not_found: surface not found\\n")
        sys.exit(1)
    elif sys.argv[1] == "read-screen":
        print(f"screen of {surface()}")
    elif sys.argv[1] == "close-surface":
        open(closed, "a").write(surface() + "\\n")
        print("OK")
    elif sys.argv[1] == "shot":
        out = sys.argv[sys.argv.index("--out") + 1]
        open(out, "wb").write(b"PNGDATA")
        print(f"10x10 7 {out}")
    elif sys.argv[1] == "list-windows" and os.path.exists(os.path.join(here, "windows.json")):
        print(open(os.path.join(here, "windows.json")).read())
    elif sys.argv[1] == "list-workspaces" and "--window" in sys.argv and os.path.exists(
            os.path.join(here, "list-" + sys.argv[sys.argv.index("--window") + 1] + ".json")):
        print(open(os.path.join(here, "list-" + sys.argv[sys.argv.index("--window") + 1] + ".json")).read())
    elif sys.argv[1] == "events":
        print('{"seq": 1}')
        sys.stderr.write("Error: Timed out waiting for a matching event\\n")
        sys.exit(1)
    elif sys.argv[1] == "list-windows":
        print(json.dumps([{"index": 0, "id": "AAAAAAAA-0000-4000-8000-000000000001", "key": True,
                           "workspace_count": 2, "selected_workspace_id": "x"}]))
    elif sys.argv[1] == "new-window":
        print("OK BBBBBBBB-0000-4000-8000-000000000002")
    elif sys.argv[1] == "list-workspaces":
        print(open(os.path.join(here, "list.json")).read())
    elif sys.argv[1] == "list-status":
        status = os.path.join(here, "status.txt")
        print(open(status).read() if os.path.exists(status) else "No status entries")
    elif sys.argv[1:3] == ["todo", "list"] and "--json" in sys.argv:
        todo = os.path.join(here, "todo.json")
        print(open(todo).read() if os.path.exists(todo) else '{"items": []}')
    elif sys.argv[1] == "identify" and os.path.exists(os.path.join(here, "identify.json")):
        print(open(os.path.join(here, "identify.json")).read())
    elif sys.argv[1] == "list-panes":
        layout = os.path.join(here, "panes-layout.json")
        print(open(layout).read() if os.path.exists(layout) else "Error: no layout")
    else:
        print("OK")
    """)

OWN_ID = "11111111-2222-4333-8444-555555555555"


def workspace(ref, title, folder, wid="00000000-0000-0000-0000-000000000000", **kw):
    w = {"ref": ref, "id": wid, "title": title, "custom_color": None, "description": None,
         "current_directory": folder, "pinned": False, "selected": False,
         "latest_conversation_message": "SECRET agent text", "latest_submitted_message": "SECRET prompt",
         "remote": {"state": "disconnected"}}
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
        self.set_list([workspace("workspace:1", "Project A", "/somewhere/a", wid=OWN_ID),
                       workspace("workspace:2", "Project B", "/somewhere/b")])
        self.env = dict(os.environ)
        self.addCleanup(self.restore_env)
        os.environ.pop("CMUX_WORKSPACE_ID", None)
        os.environ["PWD"] = "/nowhere"
        os.environ.pop("CMUX_SURFACE_ID", None)
        os.environ["XDG_STATE_HOME"] = os.path.join(self.t, "state")
        os.environ["CMUX_SAFE_MCP_CONFIG"] = os.path.join(self.t, "config")
        self.write_config()

    def restore_env(self):
        os.environ.clear()
        os.environ.update(self.env)

    def set_list(self, items):
        with open(os.path.join(self.t, "list.json"), "w") as f:
            json.dump({"window_ref": "window:1", "workspaces": items}, f)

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

    def call(self, name, args=None):
        return m.call(m.load_config(), name, args or {})

    def refused(self, name, args=None):
        with self.assertRaises(m.Refused) as cm:
            self.call(name, args)
        return str(cm.exception)


class ListTests(Base):
    def test_only_safe_fields_and_no_agent_messages(self):
        out = self.call("cmux_list")
        self.assertEqual([w["workspace"] for w in out["workspaces"]], ["workspace:1", "workspace:2"])
        self.assertEqual(set(out["workspaces"][0]),
                         {"workspace", "title", "color", "description", "folder", "pinned", "selected"})
        self.assertNotIn("SECRET", json.dumps(out))

    def test_marks_this_session_by_cmux_workspace_id(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        out = self.call("cmux_list")
        self.assertTrue(out["workspaces"][0].get("this_session"))
        self.assertNotIn("this_session", out["workspaces"][1])

    def test_marks_this_session_by_folder_when_unique(self):
        os.environ["PWD"] = "/somewhere/b"
        self.assertTrue(self.call("cmux_list")["workspaces"][1].get("this_session"))

    def test_cmux_gets_no_caller_workspace_and_is_quiet(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.call("cmux_list")
        first = self.calls()[0]
        first.pop("cwd")
        self.assertEqual(first, {"argv": ["list-workspaces", "--json"], "ws": None, "sf": None, "quiet": "1"})

    def test_refused_socket_access_says_what_to_do(self):
        open(os.path.join(self.t, "cmux.fail"), "w").close()
        msg = self.refused("cmux_list")
        self.assertIn("Access denied", msg)
        self.assertIn("choose password mode", msg)


class OpenTests(Base):
    def test_clones_and_opens_named_colored_workspace_without_a_command_by_default(self):
        self.remote("my-org/demo")
        out = self.call("cmux_open", {"repo": "my-org/demo"})
        self.assertEqual((out["repo"], out["workspace"], out["cloned"], out["source"]),
                         ("my-org/demo", "workspace:42", True, "github"))
        self.assertIn(out["color"], m.COLORS)
        path = os.path.join(self.ws, "demo")
        self.assertTrue(os.path.isdir(os.path.join(path, ".git")))
        argv = [c["argv"] for c in self.calls()]
        self.assertEqual(argv[0], ["new-workspace", "--name", "demo", "--cwd", os.path.realpath(path)])
        self.assertEqual(argv[1], ["workspace-action", "--action", "set-color", "--color", out["color"],
                                   "--workspace", "workspace:42"])

    def test_command_comes_from_settings_and_existing_clone_is_reused(self):
        self.write_config(settings="command = cbox")
        self.remote("my-org/demo")
        self.call("cmux_open", {"repo": "my-org/demo"})
        out = self.call("cmux_open", {"repo": "demo", "color": "teal"})
        self.assertEqual((out["cloned"], out["color"]), (False, "Teal"))
        self.assertEqual(self.calls()[-2]["argv"][-2:], ["--command", "cbox"])

    def test_agent_cannot_pass_a_command(self):
        self.assertIn("does not take command", self.refused("cmux_open", {"repo": "my-org/demo", "command": "x"}))

    def test_color_is_stable_and_validated(self):
        self.assertEqual(m.color_value("my-org/demo", None), m.color_value("My-Org/Demo", None))
        self.assertEqual(m.color_value(None, "#c0392b"), "#C0392B")
        with self.assertRaises(m.Refused):
            m.color_value(None, "red; rm -rf ~")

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
        self.call("cmux_select", {"workspace": "workspace:2"})
        self.call("cmux_rename", {"workspace": "workspace:2", "title": "New name"})
        self.call("cmux_color", {"workspace": "workspace:2", "color": "navy"})
        self.call("cmux_color", {"workspace": "workspace:2", "color": None})
        self.call("cmux_describe", {"workspace": "workspace:2", "description": "Ship it"})
        self.call("cmux_describe", {"workspace": "workspace:2", "description": None})
        self.call("cmux_pin", {"workspace": "workspace:2", "pinned": True})
        self.call("cmux_move", {"workspace": "workspace:2", "index": 0})
        w = ["--workspace", "workspace:2"]
        self.assertEqual([c["argv"] for c in self.calls() if c["argv"][0] not in ("list-workspaces", "list-windows")], [
            ["select-workspace"] + w,
            ["workspace-action", "--action", "rename", "--title", "New name"] + w,
            ["workspace-action", "--action", "set-color", "--color", "Navy"] + w,
            ["workspace-action", "--action", "clear-color"] + w,
            ["workspace-action", "--action", "set-description", "--description", "Ship it"] + w,
            ["workspace-action", "--action", "clear-description"] + w,
            ["workspace-action", "--action", "pin"] + w,
            ["reorder-workspace"] + w + ["--index", "0"]])

    def test_windows(self):
        self.assertEqual(self.call("cmux_window_list")["windows"][0]["window"], "AAAAAAAA-0000-4000-8000-000000000001")
        self.assertEqual(self.call("cmux_window_new"), {"window": "BBBBBBBB-0000-4000-8000-000000000002"})
        win = "BBBBBBBB-0000-4000-8000-000000000002"
        self.call("cmux_move", {"workspace": "workspace:2", "window": win})
        self.call("cmux_list", {"window": win})
        argv = [c["argv"] for c in self.calls()]
        self.assertIn(["move-workspace-to-window", "--workspace", "workspace:2", "--window", win], argv)
        self.assertIn(["list-workspaces", "--json", "--window", win], argv)
        self.assertIn("window must be", self.refused("cmux_move", {"workspace": "workspace:2", "window": "--all"}))
        self.assertIn("not both", self.refused("cmux_move", {"workspace": "workspace:2", "window": win, "index": 1}))
        self.assertIn("index must be", self.refused("cmux_move", {"workspace": "workspace:2"}))

    def test_own_workspace_is_found_in_a_window_behind_the_front_one(self):
        front, back = "AAAAAAAA-0000-4000-8000-000000000001", "CCCCCCCC-0000-4000-8000-000000000003"
        with open(os.path.join(self.t, "windows.json"), "w") as f:
            json.dump([{"index": 0, "id": front}, {"index": 1, "id": back}], f)
        with open(os.path.join(self.t, f"list-{front}.json"), "w") as f:
            json.dump({"workspaces": [workspace("workspace:9", "Home", "/somewhere/home")]}, f)
        with open(os.path.join(self.t, f"list-{back}.json"), "w") as f:
            json.dump({"workspaces": [workspace("workspace:1", "Project A", "/somewhere/a", wid=OWN_ID)]}, f)
        self.set_list([workspace("workspace:9", "Home", "/somewhere/home")])  # list-workspaces alone: the front window
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.assertEqual(self.call("cmux_log", {"message": "found"}), {"workspace": "workspace:1", "logged": "found"})
        self.write_config(settings="allow = organize, close")
        self.assertIn("own workspace", self.refused("cmux_close", {"workspace": "workspace:1"}))

    def test_move_refuses_pinned_workspaces(self):
        self.set_list([workspace("workspace:1", "Project A", "/somewhere/a", wid=OWN_ID, pinned=True),
                       workspace("workspace:2", "Project B", "/somewhere/b")])
        self.assertIn("unpin it first", self.refused("cmux_move", {"workspace": "workspace:1", "index": 2}))
        self.assertIn("unpin it first", self.refused("cmux_move", {"workspace": OWN_ID, "index": 2}))
        self.assertFalse([c for c in self.calls() if c["argv"][0] == "reorder-workspace"])
        self.call("cmux_move", {"workspace": "workspace:2", "index": 0})
        self.assertEqual(self.calls()[-1]["argv"], ["reorder-workspace", "--workspace", "workspace:2", "--index", "0"])

    def test_arguments_are_checked(self):
        for args in [{"workspace": "2"}, {"workspace": "workspace:2; ls"}, {"workspace": "--window"},
                     {"workspace": "workspace:2", "title": "-x"}, {"workspace": "workspace:2", "title": "a\nb"},
                     {"workspace": "workspace:2", "title": "x" * 101}, {"workspace": "workspace:2"}]:
            self.refused("cmux_rename", args)
        self.refused("cmux_pin", {"workspace": "workspace:2", "pinned": "yes"})
        for index in [-1, 1000, "0", True, 1.5]:
            self.refused("cmux_move", {"workspace": "workspace:2", "index": index})
        self.assertIn("does not take", self.refused("cmux_select", {"workspace": "workspace:2", "x": 1}))
        self.assertEqual(self.calls(), [])

    def test_unsafe_cmux_commands_are_no_tools(self):
        names = {t["name"] for t in m.tool_specs(m.load_config())}
        for bad in ["cmux_send", "cmux_send_key", "cmux_read_screen", "cmux_close", "cmux_browser",
                    "cmux_pane_focus", "cmux_pane_resize"]:
            self.assertNotIn(bad, names)
        self.assertIn("unknown tool", self.refused("cmux_send", {"text": "rm -rf ~"}))


class OwnWorkspaceTests(Base):
    def test_notify_status_progress_target_this_session(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.call("cmux_notify", {"title": "Done", "body": "Tests pass"})
        self.call("cmux_status", {"value": "tests running"})
        self.call("cmux_status", {"value": None})
        self.call("cmux_progress", {"value": 0.5, "label": "build"})
        self.call("cmux_progress", {"value": None})
        self.call("cmux_log", {"message": "tests pass"})
        own = ["--workspace", "workspace:1"]
        self.assertEqual([c["argv"] for c in self.calls() if c["argv"][0] not in ("list-workspaces", "list-windows")], [
            ["notify", "--title", "Done", "--body", "Tests pass"] + own,
            ["set-status", "agent", "tests running"] + own,
            ["clear-status", "agent"] + own,
            ["set-progress", "0.500", "--label", "build"] + own,
            ["clear-progress"] + own,
            ["log"] + own + ["tests pass"]])

    def test_unknown_own_workspace_is_refused(self):
        self.assertIn("workspace is unknown", self.refused("cmux_notify", {"title": "x"}))
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.refused("cmux_progress", {"value": 2})
        self.refused("cmux_status", {"key": "a b", "value": "x"})
        self.refused("cmux_log", {"message": "two\nlines"})
        self.refused("cmux_log", {"message": "--level error"})

    def test_tab_rename_renames_the_own_tab(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        os.environ["CMUX_SURFACE_ID"] = "surface:7"
        self.assertEqual(self.call("cmux_tab_rename", {"title": "fix login"}), {"tab": "surface:7", "title": "fix login"})
        self.assertEqual(self.calls()[-1]["argv"],
                         ["rename-tab", "--workspace", "workspace:1", "--surface", "surface:7", "fix login"])
        self.refused("cmux_tab_rename", {"title": "--title x"})
        self.assertIn("not a pane this session opened", self.refused("cmux_tab_rename", {"title": "x", "pane": "surface:3"}))
        os.environ.pop("CMUX_SURFACE_ID")
        self.assertIn("pane is unknown", self.refused("cmux_tab_rename", {"title": "x"}))

    def own_folder(self):
        folder = os.path.realpath(os.path.join(self.t, "own"))
        os.makedirs(folder, exist_ok=True)
        subprocess.run(["git", "init", "-q", folder], check=True)
        self.set_list([workspace("workspace:1", "Project A", folder, wid=OWN_ID),
                       workspace("workspace:2", "Project B", "/somewhere/b")])
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        return folder

    def test_todo_acts_on_the_own_checklist_and_never_clears_it(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.call("cmux_todo", {"action": "add", "text": "write tests"})
        self.call("cmux_todo", {"action": "start", "item": 1})
        self.call("cmux_todo", {"action": "check", "item": 1})
        self.call("cmux_todo", {"action": "rm", "item": 2})
        self.assertEqual(self.call("cmux_todo", {"action": "list"})["todo"], "OK")
        own = ["--workspace", "workspace:1"]
        self.assertEqual([c["argv"] for c in self.calls() if c["argv"][0] == "todo"], [
            ["todo", "add", "--origin", "agent"] + own + ["--", "write tests"],
            ["todo", "start"] + own + ["1"], ["todo", "check"] + own + ["1"], ["todo", "rm"] + own + ["2"],
            ["todo", "list"] + own])
        self.assertIn("action must be one of", self.refused("cmux_todo", {"action": "clear"}))
        self.assertIn("item must be", self.refused("cmux_todo", {"action": "check", "item": 0}))
        self.assertIn("item must be", self.refused("cmux_todo", {"action": "check", "item": "1"}))
        self.refused("cmux_todo", {"action": "add", "text": "--state completed"})
        self.refused("cmux_todo", {"action": "add", "text": "x", "item": 1})

    def test_pr_runs_in_the_own_folder_with_a_number_only(self):
        folder = self.own_folder()
        self.call("cmux_pr", {"number": 12})
        self.call("cmux_pr", {"number": None})
        prs = [c for c in self.calls() if c["argv"][0] == "pr"]
        self.assertEqual([c["argv"] for c in prs], [["pr", "12", "--workspace", "workspace:1"],
                                                     ["pr", "clear", "--workspace", "workspace:1"]])
        self.assertEqual(os.path.realpath(prs[0]["cwd"]), folder)
        for bad in ["12", "https://example.com/x", 0, True]:
            self.assertIn("number must be", self.refused("cmux_pr", {"number": bad}))

    def test_flash_and_usage_stay_in_the_own_workspace(self):
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        os.environ["CMUX_SURFACE_ID"] = "surface:7"
        self.call("cmux_flash")
        self.call("cmux_usage")
        self.assertEqual([c["argv"] for c in self.calls() if c["argv"][0] in ("trigger-flash", "top")], [
            ["trigger-flash", "--workspace", "workspace:1", "--surface", "surface:7"],
            ["top", "--workspace", "workspace:1"]])
        self.assertIn("not a pane this session opened", self.refused("cmux_flash", {"pane": "surface:3"}))

    def test_help_runs_only_cmux_help(self):
        self.write_config(settings="allow =")
        out = self.call("cmux_help")
        self.assertIn("cannot run these commands", out["note"])
        self.call("cmux_help", {"topic": "agents"})
        self.assertEqual([c["argv"] for c in self.calls()], [["--help"], ["help", "agents"]])
        for bad in ["send", "--help", "agents --x", 1]:
            self.assertIn("topic must be one of", self.refused("cmux_help", {"topic": bad}))

    def test_close_is_opt_in_and_never_the_own_workspace(self):
        self.assertIn("unknown tool", self.refused("cmux_close", {"workspace": "workspace:2"}))
        self.write_config(settings="allow = organize, close")
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        self.assertIn("own workspace", self.refused("cmux_close", {"workspace": "workspace:1"}))
        self.assertIn("own workspace", self.refused("cmux_close", {"workspace": OWN_ID}))
        self.assertEqual(self.call("cmux_close", {"workspace": "workspace:2"}), {"closed": "workspace:2"})
        self.assertEqual(self.calls()[-1]["argv"], ["close-workspace", "--workspace", "workspace:2"])


LEAD = "surface:7"
PANES = """allow = organize, helpers
            max_panes = 2
            [commands]
            worker = cbox --worker
            shell = zsh"""


class PaneTests(Base):
    def setUp(self):
        super().setUp()
        self.write_config(settings=PANES)
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        os.environ["CMUX_SURFACE_ID"] = LEAD

    def argv(self, cmd):
        return [c["argv"] for c in self.calls() if c["argv"][0] == cmd]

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
        self.assertEqual(out, {"pane": "surface:100", "command": "worker", "label": "fix-12"})
        self.assertEqual(self.argv("new-split"), [["new-split", "right", "--workspace", "workspace:1", "--surface",
                                                   LEAD, "--command", "exec cbox --worker || exit"]])
        self.assertEqual(self.argv("rename-tab"), [["rename-tab", "--workspace", "workspace:1", "--surface",
                                                    "surface:100", "fix-12"]])
        self.assertIn("command must be one of: shell, worker", self.refused("cmux_pane_open", {"command": "rm -rf ~"}))
        self.assertIn("does not take", self.refused("cmux_pane_open", {"command": "worker", "cwd": "/"}))
        self.assertIn("does not take", self.refused("cmux_pane_open", {"command": "worker", "direction": "down"}))

    def test_lead_keeps_full_height_and_half_the_width(self):
        self.write_config(settings=PANES.replace("max_panes = 2", "max_panes = 4"))
        a, b, c, d = (self.call("cmux_pane_open", {"command": "worker"})["pane"] for _ in range(4))
        # First right of the lead, then down in that column, always splitting the tallest pane.
        self.assertEqual([(x[1], x[5]) for x in self.argv("new-split")],
                         [("right", LEAD), ("down", a), ("down", a), ("down", b)])
        self.assertEqual((a, b, c, d), ("surface:100", "surface:101", "surface:102", "surface:103"))
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(f"{a}\n{b}\n{c}\n{d}\n")
        self.call("cmux_pane_open", {"command": "worker"})  # all gone: right of the lead again
        self.assertEqual(self.argv("new-split")[-1][1:6:4], ["right", LEAD])

    def layout(self, lead_width, lead="surface:7"):
        with open(os.path.join(self.t, "panes-layout.json"), "w") as f:
            json.dump({"container_frame": {"width": 1353.55, "height": 1052}, "panes": [
                {"ref": "pane:1", "surface_refs": [lead], "cell_width_points": 8,
                 "pixel_frame": {"width": lead_width, "x": 0}},
                {"ref": "pane:2", "surface_refs": ["surface:100"], "cell_width_points": 8,
                 "pixel_frame": {"width": 1353.55 - lead_width, "x": lead_width}},
                {"ref": "pane:3", "dock_scope": "global", "surface_refs": []}]}, f)

    def test_lead_is_widened_to_lead_width(self):
        self.layout(676.3)
        self.call("cmux_pane_open", {"command": "worker"})
        self.assertEqual(self.argv("list-panes"), [["list-panes", "--workspace", "workspace:1", "--json"]])
        # 60% of 1353.55 is 812.1: 135 points short.
        self.assertEqual(self.argv("resize-pane"), [["resize-pane", "--workspace", "workspace:1", "--pane", "pane:1",
                                                     "-R", "--amount", "135"]])

    def test_lead_is_left_alone_when_wide_enough_or_unknown(self):
        for case in ("wide", "less than a column", "not found", "no layout", "bad json"):
            if case == "wide":
                self.layout(900)
            elif case == "less than a column":
                self.layout(806)
            elif case == "not found":
                self.layout(676.3, lead="surface:55")
            elif case == "no layout":
                os.remove(os.path.join(self.t, "panes-layout.json"))
            else:
                with open(os.path.join(self.t, "panes-layout.json"), "w") as f:
                    f.write('{"panes": 3}')
            p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
            self.assertEqual(self.argv("resize-pane"), [], case)
            self.call("cmux_pane_close", {"pane": p})

    def test_lead_width_setting(self):
        self.write_config(settings=PANES.replace("[commands]", "lead_width = 75\n            [commands]"))
        self.layout(676.3)
        self.call("cmux_pane_open", {"command": "worker"})
        self.assertEqual(self.argv("resize-pane")[0][-1], "338")  # 75% of 1353.55 = 1015.2
        for bad in ("49", "91", "wide"):
            self.write_config(settings=PANES.replace("[commands]", f"lead_width = {bad}\n            [commands]"))
            with self.assertRaises(m.Refused) as cm:
                m.load_config()
            self.assertIn("lead_width must be a number from 50 to 90", str(cm.exception))

    def test_two_columns_of_four_at_most(self):
        self.write_config(settings=PANES.replace("max_panes = 2", "max_panes = 8"))
        p = [self.call("cmux_pane_open", {"command": "worker"})["pane"] for _ in range(8)]
        # Column 1 fills to four, then a second column opens right of the lead.
        self.assertEqual([(x[1], x[5]) for x in self.argv("new-split")],
                         [("right", LEAD), ("down", p[0]), ("down", p[0]), ("down", p[1]),
                          ("right", LEAD), ("down", p[4]), ("down", p[4]), ("down", p[5])])
        self.assertIn("max_panes = 8", self.refused("cmux_pane_open", {"command": "worker"}))
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(p[2] + "\n")  # a pane of column 1 ends: the next one goes there again
        self.call("cmux_pane_open", {"command": "worker"})
        self.assertEqual(self.argv("new-split")[-1][1:6:4], ["down", p[0]])

    def test_two_columns_take_a_third_each(self):
        self.write_config(settings=PANES.replace("max_panes = 2", "max_panes = 8"))
        with open(os.path.join(self.t, "panes-layout.json"), "w") as f:
            json.dump({"container_frame": {"width": 1353.55}, "panes": [
                {"ref": "pane:1", "surface_refs": [LEAD], "pixel_frame": {"width": 812.1, "x": 0}},
                {"ref": "pane:6", "surface_refs": ["surface:104"], "pixel_frame": {"width": 270, "x": 812.1}},
                {"ref": "pane:2", "surface_refs": ["surface:100"], "pixel_frame": {"width": 271.4, "x": 1082.1}}]}, f)
        for _ in range(4):
            self.call("cmux_pane_open", {"command": "worker"})
        self.assertEqual(self.argv("resize-pane"), [])  # one column: the lead is wide enough
        self.assertEqual(self.call("cmux_pane_open", {"command": "worker"})["pane"], "surface:104")
        # A third of 1353.55 is 451.2: the lead gives 360 points, the column next to it gets 181.
        # cmux only grows the pane it names: the lead shrinks by growing the pane across its border.
        self.assertEqual(self.argv("resize-pane"), [
            ["resize-pane", "--workspace", "workspace:1", "--pane", "pane:6", "-L", "--amount", "360"],
            ["resize-pane", "--workspace", "workspace:1", "--pane", "pane:6", "-R", "--amount", "181"]])

    def test_list_names_the_commands(self):
        self.assertEqual(self.call("cmux_pane_list")["commands"], ["shell", "worker"])

    def test_send_key_read_close_act_on_own_panes(self):
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        self.call("cmux_pane_send", {"pane": p, "text": "run the tests"})
        self.call("cmux_pane_send", {"pane": p, "text": "no enter", "enter": False})
        self.call("cmux_pane_key", {"pane": p, "key": "ctrl-c"})
        self.assertEqual(self.call("cmux_pane_read", {"pane": p, "lines": 20})["screen"], f"screen of {p}")
        target = ["--workspace", "workspace:1", "--surface", p]
        self.assertEqual(self.argv("send"), [["send"] + target + ["run the tests"], ["send"] + target + ["no enter"]])
        self.assertEqual(self.argv("send-key"), [["send-key"] + target + ["enter"], ["send-key"] + target + ["ctrl-c"]])
        self.assertIn(["read-screen"] + target + ["--lines", "20"], self.argv("read-screen"))
        self.assertEqual(self.call("cmux_pane_close", {"pane": p}), {"closed": p})
        self.assertEqual(self.argv("close-surface"), [["close-surface"] + target + ["--force"]])
        self.assertEqual(self.call("cmux_pane_list")["panes"], [])

    # The exact cmux argv of every pane tool, checked against the cmux CLI source
    # (docs/cmux-cli-check.md has the matching checklist for a real cmux).
    def test_exact_cmux_argv_per_pane_tool(self):
        p = self.call("cmux_pane_open", {"command": "shell"})["pane"]
        self.assertEqual(self.argv("new-split"), [["new-split", "right", "--workspace", "workspace:1", "--surface",
                                                   LEAD, "--command", "exec zsh || exit"]])
        self.assertEqual(self.argv("rename-tab"), [])  # no label, no rename
        target = ["--workspace", "workspace:1", "--surface", p]
        self.call("cmux_pane_list")
        self.assertEqual(self.argv("read-screen"), [["read-screen"] + target + ["--lines", "1"]])  # still there?
        self.assertEqual(m.KEYS, {"enter": "enter", "escape": "escape", "tab": "tab", "up": "up", "down": "down",
                                  "ctrl-c": "ctrl-c"})
        for key in m.KEYS:
            self.call("cmux_pane_key", {"pane": p, "key": key})
        self.assertEqual(self.argv("send-key"), [["send-key"] + target + [k] for k in m.KEYS.values()])
        self.call("cmux_pane_read", {"pane": p})
        self.assertEqual(self.argv("read-screen")[-1], ["read-screen"] + target + ["--lines", "50"])
        self.call("cmux_pane_close", {"pane": p})
        self.assertEqual(self.argv("close-surface"), [["close-surface"] + target + ["--force"]])
        # No --force on send or send-key: cmux then refuses to type into an agent's half-written prompt.
        self.assertFalse([c for c in self.calls() if c["argv"][0] in ("send", "send-key") and "--force" in c["argv"]])
        # No default targets: cmux gets neither the caller's workspace nor its pane.
        self.assertEqual({(c["ws"], c["sf"]) for c in self.calls()}, {(None, None)})

    def column_layout(self, top="surface:100", bottom="surface:101"):
        """The lead on the left, full height; two panes stacked right of it."""
        with open(os.path.join(self.t, "panes-layout.json"), "w") as f:
            json.dump({"container_frame": {"width": 1353.55, "height": 1052}, "panes": [
                {"ref": "pane:1", "surface_refs": [LEAD], "pixel_frame": {"x": 0, "y": 0, "width": 812.1, "height": 1052}},
                {"ref": "pane:2", "surface_refs": [top], "pixel_frame": {"x": 813.1, "y": 0, "width": 540.4, "height": 525}},
                {"ref": "pane:4", "surface_refs": [bottom], "pixel_frame": {"x": 813.1, "y": 526, "width": 540.4, "height": 526}},
                {"ref": "pane:9", "dock_scope": "global", "surface_refs": []}]}, f)

    def test_swap_takes_two_own_panes(self):
        self.column_layout()
        a = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        b = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        self.assertEqual(self.call("cmux_pane_swap", {"pane": a, "with": b}), {"swapped": [a, b]})
        self.assertEqual(self.argv("swap-pane"), [["swap-pane", "--workspace", "workspace:1", "--pane", "pane:2",
                                                   "--target-pane", "pane:4", "--focus", "false"]])
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_swap", {"pane": a, "with": LEAD}))
        self.assertIn("another pane", self.refused("cmux_pane_swap", {"pane": a, "with": a}))

    def test_focus_acts_on_the_cmux_pane_of_own_panes(self):
        self.column_layout()
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        self.assertEqual(self.call("cmux_pane_focus", {"pane": p}), {"pane": p, "focused": True})
        self.assertEqual(self.argv("focus-pane"), [["focus-pane", "--workspace", "workspace:1", "--pane", "pane:2"]])
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_focus", {"pane": LEAD}))
        os.environ["CMUX_SURFACE_ID"] = "surface:8"  # another session, same workspace
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_focus", {"pane": p}))
        os.environ["CMUX_SURFACE_ID"] = LEAD
        os.remove(os.path.join(self.t, "panes-layout.json"))
        self.assertIn("no pane list", self.refused("cmux_pane_focus", {"pane": p}))
        self.column_layout(top="surface:55")  # cmux does not show the pane
        self.assertIn("does not show surface:100", self.refused("cmux_pane_focus", {"pane": p}))

    # cmux only grows the pane it names: -L/-U on a pane right of or below a divider,
    # -R/-D on one left of or above it. Shrinking grows the pane across the border.
    def test_resize_grows_or_shrinks_through_the_border_cmux_can_move(self):
        self.column_layout()
        top, bottom = (self.call("cmux_pane_open", {"command": "worker"})["pane"] for _ in range(2))
        self.assertEqual((top, bottom), ("surface:100", "surface:101"))
        n = len(self.argv("resize-pane"))
        out = self.call("cmux_pane_resize", {"pane": top, "size": "wider"})
        self.assertEqual(out, {"pane": top, "size": "wider", "amount": 100, "width": 540})
        for pane, size in [(top, "narrower"), (top, "taller"), (top, "shorter"), (bottom, "shorter"),
                           (bottom, "taller")]:
            self.call("cmux_pane_resize", {"pane": pane, "size": size, "amount": 40})
        ws = ["resize-pane", "--workspace", "workspace:1", "--pane"]
        self.assertEqual(self.argv("resize-pane")[n:], [
            ws + ["pane:2", "-L", "--amount", "100"],  # wider: its left border moves left
            ws + ["pane:1", "-R", "--amount", "40"],   # narrower: the lead grows to the right
            ws + ["pane:2", "-D", "--amount", "40"],   # taller: no top border, so the bottom one moves down
            ws + ["pane:4", "-U", "--amount", "40"],   # shorter: the pane below grows up
            ws + ["pane:2", "-D", "--amount", "40"],   # the lower pane shorter: the one above grows down
            ws + ["pane:4", "-U", "--amount", "40"]])  # the lower pane taller: its top border moves up

    def test_resize_never_gives_space_to_others(self):
        self.column_layout(bottom="surface:555")  # the pane below is another session's
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        n = len(self.argv("resize-pane"))
        for size in ("shorter", "taller"):  # the border between them moves either way
            self.assertIn("not this session's", self.refused("cmux_pane_resize", {"pane": p, "size": size}))
        for args in [{"pane": p, "size": "sideways"}, {"pane": p}, {"pane": p, "size": "wider", "amount": 0},
                     {"pane": p, "size": "wider", "amount": 2001}, {"pane": p, "size": "wider", "amount": "5"},
                     {"pane": p, "direction": "left"}]:
            self.refused("cmux_pane_resize", args)
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_resize", {"pane": LEAD, "size": "wider"}))
        with open(os.path.join(self.t, "panes-layout.json"), "w") as f:
            json.dump({"panes": [{"ref": "pane:2", "surface_refs": [p],
                                  "pixel_frame": {"x": 0, "y": 0, "width": 900, "height": 700}}]}, f)
        self.assertIn("no border to move", self.refused("cmux_pane_resize", {"pane": p, "size": "wider"}))
        self.assertEqual(len(self.argv("resize-pane")), n)

    def test_send_refuses_what_cmux_would_type_as_keys(self):
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        n = len(self.calls())
        for text in ["printf 'a\\nb'", "a\\rb", "a\\tb"]:
            self.assertIn("cmux types them as Enter or Tab", self.refused("cmux_pane_send", {"pane": p, "text": text}))
        self.assertEqual(len(self.calls()), n)
        self.call("cmux_pane_send", {"pane": p, "text": "dir C:\\Users"})  # other backslashes pass
        self.assertEqual(self.argv("send")[-1][-1], "dir C:\\Users")

    def test_tab_rename_of_an_own_pane_keeps_the_label(self):
        ref = self.call("cmux_pane_open", {"command": "worker", "label": "a"})["pane"]
        self.call("cmux_tab_rename", {"title": "b", "pane": ref})
        self.assertEqual(self.argv("rename-tab")[-1], ["rename-tab", "--workspace", "workspace:1", "--surface", ref, "b"])
        self.assertEqual(self.call("cmux_pane_list")["panes"][0]["label"], "b")
        os.environ["CMUX_SURFACE_ID"] = "surface:8"
        self.assertIn("not a pane this session opened", self.refused("cmux_tab_rename", {"title": "x", "pane": ref}))

    def test_close_of_a_pane_that_is_already_gone(self):
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(p + "\n")
        self.assertEqual(self.call("cmux_pane_close", {"pane": p}), {"closed": p})
        self.assertEqual(self.call("cmux_pane_list")["panes"], [])

    def test_arguments_are_checked(self):
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        n = len(self.calls())
        for tool, args in [("cmux_pane_send", {"pane": p, "text": "a\nb"}),
                           ("cmux_pane_send", {"pane": p, "text": "\x1b[A"}),
                           ("cmux_pane_send", {"pane": p, "text": "x" * 4001}),
                           ("cmux_pane_send", {"pane": p, "text": "x", "enter": "yes"}),
                           ("cmux_pane_key", {"pane": p, "key": "ctrl-d"}),
                           ("cmux_pane_read", {"pane": p, "lines": 201}),
                           ("cmux_pane_read", {"pane": "surface:1; ls"})]:
            self.refused(tool, args)
        self.assertEqual(len(self.calls()), n)

    def test_other_panes_are_out_of_reach(self):
        p = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        os.environ["CMUX_SURFACE_ID"] = "surface:8"  # another session, same workspace
        for tool, args in [("cmux_pane_send", {"pane": p, "text": "x"}), ("cmux_pane_read", {"pane": p}),
                           ("cmux_pane_key", {"pane": p, "key": "enter"}), ("cmux_pane_close", {"pane": p})]:
            self.assertIn("not a pane this session opened", self.refused(tool, args))
        self.assertIn("not a pane this session opened", self.refused("cmux_pane_read", {"pane": LEAD}))
        self.assertEqual(self.call("cmux_pane_list")["panes"], [])
        del os.environ["CMUX_SURFACE_ID"]
        self.assertIn("pane is unknown", self.refused("cmux_pane_read", {"pane": p}))
        self.assertIn("pane is unknown", self.refused("cmux_pane_open", {"command": "worker"}))
        os.environ["CMUX_SURFACE_ID"] = LEAD  # the same terminal again, e.g. a restarted lead
        self.assertEqual([x["pane"] for x in self.call("cmux_pane_list")["panes"]], [p])

    def test_limit_counts_panes_that_still_exist(self):
        a = self.call("cmux_pane_open", {"command": "worker"})["pane"]
        self.call("cmux_pane_open", {"command": "shell"})
        self.assertIn("max_panes = 2", self.refused("cmux_pane_open", {"command": "worker"}))
        with open(os.path.join(self.t, "closed"), "a") as f:
            f.write(a + "\n")  # its command ended: cmux closed it
        self.call("cmux_pane_open", {"command": "worker"})
        self.assertEqual(self.call("cmux_pane_list")["open"], 2)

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
        self.set_list([workspace("workspace:1", "Project A", self.folder, wid=OWN_ID),
                       workspace("workspace:2", "Project B", "/somewhere/b")])
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        os.environ["CMUX_SURFACE_ID"] = "surface:7"

    def argv(self, cmd):
        return [c["argv"] for c in self.calls() if c["argv"][0] == cmd]

    def test_off_below_show(self):
        self.write_config()
        self.assertIn("unknown tool", self.refused("cmux_show", {"file": "docs/plan.md"}))

    def test_markdown_from_the_own_folder_only(self):
        self.assertEqual(self.call("cmux_show", {"file": "docs/plan.md"}), {"shown": "docs/plan.md"})
        self.assertEqual(self.argv("markdown"), [["markdown", "open", os.path.join(self.folder, "docs", "plan.md"),
                                                  "--workspace", "workspace:1", "--surface", "surface:7",
                                                  "--direction", "right"]])
        for bad in ["../secret.md", "link.md", os.path.join(self.t, "secret.md"), "notes.txt", "nope.md"]:
            self.refused("cmux_show", {"file": bad})
        self.assertEqual(len(self.argv("markdown")), 1)
        self.assertIn("either file", self.refused("cmux_show", {}))
        self.assertIn("either file", self.refused("cmux_show", {"file": "docs/plan.md", "diff": "staged"}))

    def test_diff_runs_in_the_own_folder_without_urls(self):
        self.call("cmux_show", {"diff": "staged"})
        self.call("cmux_show", {"diff": "branch", "base": "origin/main", "title": "my change"})
        own = ["--cwd", self.folder, "--workspace", "workspace:1", "--surface", "surface:7", "--no-focus"]
        self.assertEqual(self.argv("diff"), [["diff", "--source", "staged"] + own,
                                             ["diff", "--source", "branch"] + own +
                                             ["--base", "origin/main", "--title", "my change"]])
        for args in [{"diff": "https://example.com/x.patch"}, {"diff": "branch", "base": "--output=/tmp/x"},
                     {"diff": "branch", "base": "a..b"}, {"diff": "staged", "base": "main"},
                     {"diff": "branch", "base": "a b"}]:
            self.refused("cmux_show", args)
        self.assertEqual(len(self.argv("diff")), 2)

    def test_comments_of_the_own_repo(self):
        self.call("cmux_comments")
        self.call("cmux_comments", {"all": True})
        self.assertEqual(self.argv("comments"), [["comments", "list", "--repo", self.folder],
                                                 ["comments", "list", "--repo", self.folder, "--all"]])

    def test_repo_picks_a_git_repo_inside_a_folder_of_repos(self):
        apps = os.path.realpath(os.path.join(self.t, "apps"))
        os.makedirs(os.path.join(apps, "notes"))
        subprocess.run(["git", "init", "-q", os.path.join(apps, "my-app")], check=True)
        subprocess.run(["git", "init", "-q", os.path.join(self.t, "elsewhere")], check=True)
        self.set_list([workspace("workspace:1", "Apps", apps, wid=OWN_ID)])
        self.assertIn("is not a git repo: give repo", self.refused("cmux_comments"))
        self.call("cmux_comments", {"repo": "my-app"})
        self.call("cmux_show", {"diff": "staged", "repo": "my-app/"})
        self.assertEqual(self.argv("comments")[-1], ["comments", "list", "--repo", os.path.join(apps, "my-app")])
        self.assertEqual(self.argv("diff")[-1][:5], ["diff", "--source", "staged", "--cwd", os.path.join(apps, "my-app")])
        for bad in ["notes", "../elsewhere", os.path.join(self.t, "elsewhere"), "nope", ""]:
            self.assertIn("repo must be", self.refused("cmux_comments", {"repo": bad}), bad)
        self.assertIn("repo is for diff", self.refused("cmux_show", {"file": "x.md", "repo": "my-app"}))

    def test_unknown_folder_is_refused(self):
        self.set_list([workspace("workspace:1", "Project A", None, wid=OWN_ID)])
        self.assertIn("no folder", self.refused("cmux_comments"))


class TrustTests(Base):
    def setUp(self):
        super().setUp()
        self.write_config(settings="allow = terminals messages web history programs")
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID
        os.environ["CMUX_SURFACE_ID"] = "surface:7"

    def argv(self, cmd):
        return [c["argv"] for c in self.calls() if c["argv"][0] == cmd]

    def test_each_tool_needs_its_permission(self):
        self.write_config(settings="allow = web")
        names = {t["name"] for t in m.tool_specs(m.load_config())}
        self.assertEqual({n for n in names if m.TOOL_PERMISSIONS[n]}, {"cmux_browser_open"})
        self.assertIn("unknown tool", self.refused("cmux_screen_read", {"workspace": "workspace:2"}))

    def test_screen_read_reads_one_or_every_terminal(self):
        with open(os.path.join(self.t, "panes-layout.json"), "w") as f:
            json.dump({"panes": [{"ref": "pane:1", "surface_refs": ["surface:20", "surface:21"]},
                                 {"ref": "pane:2", "surface_refs": ["bogus"]}]}, f)
        out = self.call("cmux_screen_read", {"workspace": "workspace:2"})
        self.assertEqual(out["screens"], {"surface:20": "screen of surface:20", "surface:21": "screen of surface:21"})
        self.call("cmux_screen_read", {"workspace": "workspace:2", "surface": "surface:5", "lines": 10})
        self.assertEqual(self.argv("read-screen")[-1],
                         ["read-screen", "--workspace", "workspace:2", "--surface", "surface:5", "--lines", "10"])
        self.refused("cmux_screen_read", {"workspace": "workspace:2", "lines": 500})
        self.refused("cmux_screen_read", {"workspace": "workspace:2", "surface": "--selection"})

    def test_screenshot_comes_back_as_an_image_and_leaves_no_file(self):
        out = self.call("cmux_screenshot")
        self.assertEqual(out["_image"], ("image/png", "UE5HREFUQQ=="))
        path = self.argv("shot")[0][-1]
        self.assertFalse(os.path.exists(path))

    def test_messages_go_to_a_workspace_with_the_sender_title(self):
        self.call("cmux_agent_message", {"workspace": "workspace:2", "text": "tests pass on dev"})
        self.call("cmux_agent_inbox", {"mark_read": True})
        self.assertEqual(self.argv("agent"), [
            ["agent", "message", "workspace:2", "--from", "Project A", "--", "tests pass on dev"],
            ["agent", "inbox", "--surface", "surface:7", "--mark-read"]])
        self.refused("cmux_agent_message", {"workspace": "workspace:2", "text": "-"})

    def test_browser_opens_only_web_addresses(self):
        self.call("cmux_browser_open", {"url": "https://example.com/a?b=c"})
        self.assertEqual(self.argv("browser"), [["browser", "open", "https://example.com/a?b=c", "--workspace",
                                                 "workspace:1", "--focus", "false"]])
        for bad in ["file:///etc/passwd", "javascript:alert(1)", "https://a b", "--help", "surface:3"]:
            self.refused("cmux_browser_open", {"url": bad})

    def test_history_and_activity(self):
        self.call("cmux_history")
        self.call("cmux_history", {"query": "deploy", "limit": 5})
        self.call("cmux_activity", {"kind": "notifications"})
        argv = [c["argv"] for c in self.calls()]
        self.assertIn(["vault", "sessions", "--limit", "20"], argv)
        self.assertIn(["vault", "search", "deploy", "--limit", "5"], argv)
        self.assertIn(["list-notifications"], argv)
        self.assertEqual(self.call("cmux_activity", {"kind": "events"}), {"events": '{"seq": 1}'})
        self.refused("cmux_history", {"query": "--json"})
        self.refused("cmux_activity", {"kind": "send"})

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


AGENT_ITEM = "aaaaaaaa-0000-4000-8000-000000000001"
USER_ITEM = "aaaaaaaa-0000-4000-8000-000000000002"


class SidebarCleanupTests(Base):
    """What a session showed in the sidebar goes when its client goes."""

    def setUp(self):
        super().setUp()
        os.environ["CMUX_WORKSPACE_ID"] = OWN_ID

    def write(self, name, text):
        with open(os.path.join(self.t, name), "w") as f:
            f.write(text)

    def show(self, status="agent=tests running"):
        """The tools a session uses, and what cmux then shows."""
        self.call("cmux_status", {"value": "tests running"})
        self.call("cmux_progress", {"value": 0.5})
        self.call("cmux_todo", {"action": "add", "text": "run tests"})
        self.write("status.txt", status + "\nbuild=compiling\n")
        self.write("todo.json", json.dumps({"items": [
            {"id": AGENT_ITEM, "text": "run tests", "origin": "agent"},
            {"id": USER_ITEM, "text": "run tests", "origin": "user"}]}))

    def record(self, pid=None):
        return os.path.join(self.t, "state", "cmux-safe-mcp", "sidebar", f"{pid or os.getpid()}.json")

    def cleared(self):
        return [c["argv"] for c in self.calls()
                if c["argv"][0] in ("clear-status", "clear-progress") or c["argv"][:2] == ["todo", "rm"]]

    def test_end_clears_status_progress_and_own_items_only(self):
        self.show()
        m.end_sidebar(m.load_config())
        self.assertEqual(self.cleared(), [["clear-status", "agent", "--workspace", OWN_ID],
                                          ["clear-progress", "--workspace", OWN_ID],
                                          ["todo", "rm", "--workspace", OWN_ID, AGENT_ITEM]])
        self.assertFalse(os.path.exists(self.record()))

    def test_a_status_someone_changed_since_stays(self):
        self.show(status="agent=another session's text")
        m.end_sidebar(m.load_config())
        self.assertNotIn("clear-status", [a[0] for a in self.cleared()])

    def test_what_the_session_cleared_itself_is_not_cleared_again(self):
        self.show()
        self.call("cmux_status", {"value": None})
        self.call("cmux_progress", {"value": None})
        self.call("cmux_todo", {"action": "rm", "item": 1})
        before = len(self.cleared())
        m.end_sidebar(m.load_config())
        self.assertEqual(self.cleared()[before:], [["todo", "rm", "--workspace", OWN_ID, AGENT_ITEM]])

    def test_record_stays_when_cmux_refuses_and_the_next_server_sweeps_it(self):
        self.show()
        self.write("cmux.fail", "")
        m.end_sidebar(m.load_config())
        self.assertTrue(os.path.exists(self.record()))
        os.remove(os.path.join(self.t, "cmux.fail"))
        dead = 2 ** 22 + 12345  # above macOS and Linux pid limits
        os.rename(self.record(), self.record(dead))
        live = os.getppid()
        with open(self.record(live), "w") as f:
            json.dump({"workspace": "workspace:2", "status": {"x": "y"}, "progress": True, "todo": []}, f)
        m.sweep_sidebar(m.load_config())
        self.assertFalse(os.path.exists(self.record(dead)))
        self.assertTrue(os.path.exists(self.record(live)))
        self.assertIn(["clear-progress", "--workspace", OWN_ID], self.cleared())
        self.assertNotIn(["clear-progress", "--workspace", "workspace:2"], self.cleared())

    def test_a_bad_record_runs_nothing(self):
        path = self.record(2 ** 22 + 1)
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            json.dump({"workspace": "--socket", "status": {"-x": "y"}, "progress": True, "todo": ["a"]}, f)
        m.sweep_sidebar(m.load_config())
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(path))

    def server(self):
        return subprocess.Popen([sys.executable, SCRIPT], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, env=os.environ)

    def ask_status(self, p):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "cmux_status", "arguments": {"value": "tests running"}}}) + "\n")
        p.stdin.flush()
        self.assertFalse(json.loads(p.stdout.readline())["result"]["isError"])
        self.write("status.txt", "agent=tests running\n")

    def test_server_clears_when_the_client_disconnects(self):
        p = self.server()
        self.ask_status(p)
        p.stdin.close()
        self.assertEqual(p.wait(timeout=30), 0)
        p.stdout.close()
        self.assertEqual(self.cleared(), [["clear-status", "agent", "--workspace", OWN_ID]])

    def test_server_clears_when_it_is_terminated(self):
        p = self.server()
        self.ask_status(p)
        p.terminate()
        p.wait(timeout=30)
        p.stdin.close()
        p.stdout.close()
        self.assertEqual(self.cleared(), [["clear-status", "agent", "--workspace", OWN_ID]])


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
        self.assertIn("workspace:2", out[2]["result"]["content"][0]["text"])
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

    def set_focus(self, workspace_id, workspace_ref="workspace:7"):
        # As cmux 0.65 reports it: the pane in "focused" need not be the one you clicked.
        with open(os.path.join(self.t, "identify.json"), "w") as f:
            json.dump({"bundle_identifier": "com.example.cmux",
                       "focused": {"surface_id": "BBBBBBBB-0000-4000-8000-000000000000",
                                   "surface_ref": "surface:3", "workspace_id": workspace_id,
                                   "workspace_ref": workspace_ref}}, f)

    def run_focused(self):
        err = io.StringIO()
        with unittest.mock.patch("sys.stderr", err):
            return m.main(["csafe", "focused"]), err.getvalue()

    def test_in_front_whichever_pane(self):
        self.set_focus(self.WS.lower())
        self.assertEqual(self.run_focused(), (0, ""))
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv, ["identify", "--json", "--id-format", "both", "--no-caller"])
        self.assertIsNone(self.calls()[-1]["ws"])  # cmux never gets the workspace as a default target

    def test_a_ref_works_too(self):
        os.environ["CMUX_WORKSPACE_ID"] = "workspace:7"
        self.set_focus("CCCCCCCC-0000-4000-8000-000000000000")
        self.assertEqual(self.run_focused()[0], 0)

    def test_other_workspace_shown(self):
        self.set_focus("CCCCCCCC-0000-4000-8000-000000000000", "workspace:8")
        self.assertEqual(self.run_focused(), (1, ""))

    def test_other_app_in_front(self):
        self.set_focus(self.WS)
        self.set_front("com.example.browser")
        self.assertEqual(self.run_focused(), (1, ""))

    def test_cannot_tell(self):
        os.environ.pop("CMUX_WORKSPACE_ID")
        code, err = self.run_focused()
        self.assertEqual(code, 2)
        self.assertIn("CMUX_WORKSPACE_ID is missing", err)
        os.environ["CMUX_WORKSPACE_ID"] = self.WS
        code, err = self.run_focused()            # fake cmux has no identify.json: prints OK, no JSON
        self.assertEqual((code, err.strip()), (2, "✖ cmux identify gave no JSON"))
        self.set_focus(self.WS)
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
