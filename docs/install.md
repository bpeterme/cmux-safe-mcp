# Install and set up

Needs macOS with cmux 2.0, `python3` and `git` (both come with the Command Line
Tools). There are no other dependencies; the server is one file.

## Homebrew (recommended)

```sh
brew tap bpeterme/cmux-safe-mcp
brew install bpeterme/cmux-safe-mcp/cmux-safe-mcp
csafe version
```

`csafe` is the short name Homebrew adds for `cmux-safe-mcp`: use it for
`setup`, `check` and `help`. MCP clients start the full name.

## Manual

```sh
curl -fsSL -o ~/.local/bin/cmux-safe-mcp \
  https://raw.githubusercontent.com/bpeterme/cmux-safe-mcp/main/cmux-safe-mcp
chmod +x ~/.local/bin/cmux-safe-mcp
ln -s cmux-safe-mcp ~/.local/bin/csafe     # the short name
```

With a manual install, use the full path (`/Users/<you>/.local/bin/cmux-safe-mcp`)
as the command in the MCP entries below.

**Switching to Homebrew?** Remove the old file or symlink first, so it doesn't
shadow the Homebrew one: `rm ~/.local/bin/cmux-safe-mcp`. Then set the command
in your MCP entries to plain `cmux-safe-mcp`.

## 1. Settings

Run `csafe setup`: it asks for everything and creates
`~/.config/cmux-safe-mcp/config`. Or write it yourself (see
[`config.example`](../config.example)):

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

**Helper agents** (box 3): let the agent open panes beside its own, for
example one worker agent per task.

```ini
[settings]
allow     = organize, helpers
max_panes = 4                  # panes open at once on this Mac (1-8, default 4)
lead_width = 60                # the agent's pane keeps this % of the width next to one column (50-90, default 60)

[commands]                     # what a pane may run; the agent picks a name
worker       = cbox
codex-worker = cbox codex      # another agent: say which in the name
```

A name that says which agent it starts (`codex-worker`) lets the agent pick
without asking you.

A pane runs its command with `exec`: it closes when the command ends. Only the
session that opened a pane can type into it, read it or close it; a session
restarted in the same terminal gets its panes back. The cmux calls behind the
pane tools, and a checklist to try them on your Mac: [`cmux-cli-check.md`](cmux-cli-check.md).

**Choose the commands with care:** the agent types into these panes. A command
like `cbox` gives it another agent in a container. A shell (`zsh`) or a host
`claude` without permission prompts gives it your Mac. A bare name like `app` is
enough when a pattern fixes the owner (`my-user/*` → `my-user/app`). When a
repo is on several hosts, the first host that has it wins. Clones use your own
git and ssh setup.

Keep this file where your agent cannot write it. For cbox, `~/.config` is not
visible in containers.

## 2. Let it reach cmux

Workspaces, panes and terminals work through cmux's session daemon. Windows,
the viewers (`cmux_show`), the browser and screenshots need the cmux app's
socket, which by default accepts no one. cmux has no switch for it in its
settings window: open its settings file (cmux: Settings > Developer > Settings
File, `~/.config/cmux-next/cmux-next.json`) and add

```json
"automation": { "socketControlMode": "automation" }
```

`cmuxOnly` is not enough: it refuses an MCP server that runs in the background
(cbox's relay, for example).

Check from a terminal that is *not* cmux (e.g. Terminal.app):

```sh
csafe check
```

## 3. Add it to your MCP client

- **Claude Code:** `claude mcp add cmux -- cmux-safe-mcp`
- **cbox:** in `~/.config/claudebox/mcp.json`:
  ```json
  { "mcpServers": { "cmux": { "command": "cmux-safe-mcp" } } }
  ```
  cbox starts it on the Mac when the agent connects; the container only gets
  the tools.
