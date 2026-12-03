# cmux-safe-mcp

An MCP server with only the safe parts of [cmux](https://cmux.com): your agent
can list, open, arrange and label workspaces and tell you when it's done, but
it can never type into your terminals or run a command of its choice. You pick
how far it goes, from only its own sidebar entry up to running a team: panes
with commands you named, which only it drives. Reading other terminals and the
like stays off unless you name it.

Made for agents you don't want at your keyboard, like an agent in a container
([cbox](https://github.com/bpeterme/claudebox)) or any agent with its
permission prompts turned off.

## Why

cmux can be scripted through its CLI, and existing cmux MCP servers expose all
of it: `send`, `send-key`, `read-screen`, the browser, `respawn-pane`. Any one
of these lets an agent run commands on your Mac, or read what other projects
show in their terminals. None of those servers can switch tools off.

cmux-safe-mcp offers a short, fixed list of actions instead. Every action maps
to one fixed cmux command, and the agent only fills in checked values: a
workspace ref, a title, a color.

## Levels

You choose how far the agent may go. Each level adds to the one before.
Pick it in a menu, which also writes it into your settings (through a link,
e.g. into your dotfiles, the link stays):

```sh
cmux-safe-mcp level        # the menu; or straight away: cmux-safe-mcp level 3
```

| Level | The agent may |
|-------|---------------|
| `signal` | write only to its own sidebar entry: notifications, status, progress, log |
| `arrange` (default) | + see workspace titles, folders and colors (never what's in them), open your repos, label and arrange workspaces |
| `show` | + show *you* files and diffs from its own folder |
| `team` | + open panes that run a command you named, and type into, read and close only those |
| `trust` | + only the extras you pick, each with its risk (below) |

In the settings this is one line, `level = arrange`.

**`trust`** turns on nothing by itself: pick the extras you trust the agent
with. The menu asks; or name them: `cmux-safe-mcp level 5 screens urls`. Each
one gives the agent something the levels below never do. In the settings:

```ini
[settings]
level = trust
trust = screens, urls      # kept, but ignored, at the lower levels
```

| Group | Tools | The risk |
|-------|-------|----------|
| `screens` | `cmux_screen_read` (any terminal), `cmux_screenshot` (the front cmux window) | Whatever is on screen: tokens, `env` output, other projects' work |
| `messages` | `cmux_agent_message`, `cmux_agent_inbox` | It can talk an agent with more rights into doing something |
| `urls` | `cmux_browser_open` (a page in a new browser pane; no clicking, typing or reading it) | Data can leave your Mac in the address |
| `history` | `cmux_history` (cmux's agent sessions, and a search in them) | Other agents' transcripts |
| `activity` | `cmux_activity` (all processes, all notifications, recent cmux events) | Process names, other projects' notification text |

## Tools

| Tool | Level | What it does |
|------|-------|--------------|
| `cmux_notify` | signal | Shows you a notification ("tests pass", "needs your input") |
| `cmux_status`, `cmux_progress`, `cmux_log` | signal | A short status, a progress bar or a log line in the agent's own sidebar entry |
| `cmux_todo` | signal | Adds, starts, checks, unchecks, removes or lists items of the checklist in the agent's own sidebar entry (never clears it: your items are there too) |
| `cmux_pr` | signal | Links a pull request in the agent's own sidebar entry, by number. cmux looks it up with your `gh`, in the agent's own folder (or `repo`, a git repo inside it), so only that repo's PRs work |
| `cmux_flash` | signal | Flashes the agent's own tab, or a pane it opened |
| `cmux_usage` | signal | CPU and memory of the agent's own workspace, per pane, without process lists |
| `cmux_tab_rename` | signal | Renames the agent's own tab, or the tab of a pane it opened |
| `cmux_list` | arrange | All workspaces: ref, title, color, description, folder, pinned, selected; `this_session` marks the agent's own |
| `cmux_open` | arrange | Opens a repo in a new workspace named after it, colored, in `~/Workspace/<name>`. Clones it first when missing |
| `cmux_select` | arrange | Switches to a workspace |
| `cmux_rename`, `cmux_color`, `cmux_describe`, `cmux_pin`, `cmux_move` | arrange | Labels and arranges workspaces; `cmux_move` puts one at a place in the sidebar (not pinned ones: they stay at the top) |
| `cmux_window_list`, `cmux_window_new` | arrange | Lists cmux windows, opens a new one; `cmux_list` takes a window, `cmux_move` moves a workspace to one |
| `cmux_close` | arrange | Closes a workspace. **Off** unless your settings also say `allow = close`; never the agent's own |
| `cmux_show` | show | Shows you a markdown file, or a git diff (unstaged, staged or against a branch), from the agent's own folder in a viewer next to its pane; for a folder of several repos, `repo` picks one inside it. Never a file outside that folder, never a URL; the agent doesn't get the content back |
| `cmux_comments` | show | The review comments you left in cmux's diff viewer for the agent's own repo (or `repo` inside its folder) |
| `cmux_pane_open`, `cmux_pane_list` | team | Opens a pane that runs a command you named in `[commands]`: the first right of the agent's own, more stacked in that column (up to 4), then a second column of up to 4. The agent's pane keeps its full height and `lead_width` percent of the width; with two columns, it and each column get a third; lists the panes it opened and the command names |
| `cmux_pane_send`, `cmux_pane_key`, `cmux_pane_read`, `cmux_pane_close` | team | Types a line, presses a key (Enter, Escape, Tab, Up, Down, Ctrl-C), reads the screen, closes — only in panes this session opened |
| `cmux_pane_swap` | team | Swaps the places of two panes this session opened |
| `cmux_pane_focus`, `cmux_pane_resize` | team | Puts the keyboard focus on a pane, or makes it wider, narrower, taller or shorter — only panes this session opened; the agent's own pane may give or take the space, no other session's |

**Never offered, at any level:** typing or pasting into any terminal the agent
did not open itself (its own included), running a command of its choice (new
workspaces and panes run only commands from *your* settings), sudo, hooks,
automation, raw socket calls, changing settings, browser automation (scripts,
clicks, cookies), or ssh.

**Not passed on:** cmux's workspace list also holds the latest messages of
agents in each workspace. `cmux_list` leaves them out.

## Install

Needs macOS with cmux, `python3` and `git` (both come with the Command Line
Tools). There are no other dependencies; the server is one file.

### Homebrew (recommended)

```sh
brew tap bpeterme/cmux-safe-mcp
brew install bpeterme/cmux-safe-mcp/cmux-safe-mcp
cmux-safe-mcp version
```

### Manual

```sh
curl -fsSL -o ~/.local/bin/cmux-safe-mcp \
  https://raw.githubusercontent.com/bpeterme/cmux-safe-mcp/main/cmux-safe-mcp
chmod +x ~/.local/bin/cmux-safe-mcp
```

With a manual install, use the full path (`/Users/<you>/.local/bin/cmux-safe-mcp`)
as the command in the MCP entries below.

**Switching to Homebrew?** Remove the old file or symlink first, so it doesn't
shadow the Homebrew one: `rm ~/.local/bin/cmux-safe-mcp`. Then set the command
in your MCP entries to plain `cmux-safe-mcp`.

### 1. Settings

Create `~/.config/cmux-safe-mcp/config` (see [`config.example`](config.example)):

```ini
[settings]
folder  = ~/Workspace          # where repos go
command = cbox                 # optional: what each opened workspace runs (cbox, claude, …)

[github]                       # a git host; the first one is tried first
repos   = my-user/*, my-org/app

[gitlab]
repos   = my-group/*           # * also covers subgroups
clone   = git@gitlab.com:{repo}.git
```

`repos` is the list of what the agent may open.

**A team of agents** (`level = team`): let the agent open panes beside its
own, for example one worker agent per task.

```ini
[settings]
level     = team
max_panes = 4                  # panes open at once on this Mac (1-8, default 4)
lead_width = 60                # the agent's pane keeps this % of the width next to one column (50-90, default 60)

[commands]                     # what a pane may run; the agent picks a name
worker    = cbox
```

`allow = panes`, the old way to say `level = team`, works until 2027-03-31.

A pane runs its command with `exec`: it closes when the command ends. Only the
session that opened a pane can type into it, read it or close it; a session
restarted in the same terminal gets its panes back. The cmux calls behind the
pane tools, and a checklist to try them on your Mac: `docs/cmux-cli-check.md`.

**Choose the commands with care:** the agent types into these panes. A command
like `cbox` gives it another agent in a container. A shell (`zsh`) or a host
`claude` without permission prompts gives it your Mac. A bare name like `app` is
enough when a pattern fixes the owner (`my-user/*` → `my-user/app`). When a
repo is on several hosts, the first host that has it wins. Clones use your own
git and ssh setup.

Keep this file where your agent cannot write it. For cbox, `~/.config` is not
visible in containers.

### 2. Let it reach cmux

By default, cmux only accepts processes started in its own terminals. An MCP
server that runs in the background (cbox's relay, for example) is refused. In
cmux's settings, choose **password mode** and set a password: the cmux CLI
then uses the saved password by itself.

Check from a terminal that is *not* cmux (e.g. Terminal.app):

```sh
cmux-safe-mcp check
```

### 3. Add it to your MCP client

- **Claude Code:** `claude mcp add cmux -- cmux-safe-mcp`
- **cbox:** in `~/.config/claudebox/mcp.json`:
  ```json
  { "mcpServers": { "cmux": { "command": "cmux-safe-mcp" } } }
  ```
  cbox starts it on the Mac when the agent connects; the container only gets
  the tools.

## Tips: when agents use a tool

Some tools come with a tip that tells agents *when* to use them, e.g. that
`cmux_log` is for finished milestones, not chatter. The tip is added to the
tool's description. Tips are habits, not limits: they never let an agent do
more. To change them, add a `[tips]` section to the settings:

```ini
[tips]
# a line replaces the shipped tip
cmux_log    = Log only commits and pushes, e.g. after PR #12.
# empty: no tip for this tool
cmux_notify =
```

Any tool may get a tip; tools you don't list keep the shipped one. `all = off`
(alone in the section) turns every tip off. In `[tips]`, `#` is part of the
tip: put comments on their own line. Agents get the tips in the server's
instructions, which they always see, and at the end of each tool's
description. `cmux-safe-mcp check -v` prints the tips agents see.

## Which workspace is "its own"?

cmux sets `CMUX_WORKSPACE_ID` and `CMUX_SURFACE_ID` in its terminals. An agent
started from a cmux terminal passes them on; so does cbox, per session, even
when several sessions share a container. Without it, cmux-safe-mcp takes the one workspace whose folder is the
folder the client started in. If neither works, the agent can still list and
arrange workspaces, but not notify you, set its status or write to its log.

## Tests

```sh
bash tests/run.sh
```

The tests use a fake `cmux` and local git repos, so they run anywhere (also on
Linux CI).

## License

MIT
