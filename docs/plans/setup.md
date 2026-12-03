# Plan: one setup, permissions in plain words

Status: built on `dev` (2026-12-04), not yet tried on a Mac. Replaces the five levels
(signal, arrange, show, team, trust), which were never released: their names
said nothing to a user, and `trust =` added a second idea on top.

## Goal

One command sets everything up, in words anyone understands:

```
$ cmux-safe-mcp setup

What may the agent do in cmux?
Always on: notify you and show its progress in its own sidebar entry.
   1 [x] See and organize your workspaces
   2 [ ] Show you files and code changes next to it
   3 [ ] Start helper agents in panes beside it
   4 [ ] Close workspaces (never its own)
  Riskier, only if you need them:
   5 [ ] Read any terminal          ⚠ may see passwords and tokens on screen
   6 [ ] Message other agents       ⚠ could talk them into doing things
   7 [ ] Open web pages             ⚠ could send data out in the address
   8 [ ] Read past agent sessions   ⚠ sees other projects' conversations
   9 [ ] See all running programs   ⚠ sees other projects' notifications too

Settings:
  10 Repos the agent may open       github: my-user/*
  11 Folder for repos               ~/Workspace
  12 What a new workspace runs      cbox
  13 What a helper pane runs        cbox
  14 Helper panes at once           4
  15 Width the agent's pane keeps   60 %

Type a number to change it, Enter to save:
```

- A box number switches it on or off; a settings number asks for the new
  value (Enter keeps it). Enter on its own saves, then runs `check`.
- Each box stands alone: what is ticked is exactly what is allowed. Ticking 4
  also ticks 1 (the agent picks the workspace to close from the list).
  Ticking 3 asks what a helper pane runs when none is set.
- No settings file yet: the same screen with defaults (box 1 on).
- Saving writes through links (e.g. into a dotfiles repo), keeps the file's
  permissions and comments, and only saves text that loads.
- The cmux path, clone URLs of other hosts and `[tips]` stay file-only.

## In the settings file

One line: `allow = organize, show, helpers`. The names:

| Name | Box | Tools |
|---|---|---|
| (always) | | notify, status, progress, log, tab_rename, todo, pr, flash, usage |
| `organize` | 1 | list, open, select, move, rename, color, describe, pin, window_list, window_new |
| `show` | 2 | show, comments |
| `helpers` | 3 | pane_open, pane_list, pane_send, pane_key, pane_read, pane_focus, pane_resize, pane_swap, pane_close |
| `close` | 4 | close (also needs `organize`) |
| `terminals` | 5 ⚠ | screen_read, screenshot |
| `messages` | 6 ⚠ | agent_message, agent_inbox |
| `web` | 7 ⚠ | browser_open |
| `history` | 8 ⚠ | history |
| `programs` | 9 ⚠ | activity |

No `allow` line: `organize` only, as before.

## Never, whatever is ticked

Typing into terminals the agent didn't open, running a command it picks,
changing settings, browser automation, ssh.

## Help

```
Usage:
  cmux-safe-mcp setup                 Set up what the agent may do, and where
  cmux-safe-mcp check [-v]            Test the settings and the connection to cmux (-v: details)
  cmux-safe-mcp version               Show version
  cmux-safe-mcp help                  This help

Settings: ~/.config/cmux-safe-mcp/config (all options: README)
```

## Not kept

No compatibility with the level settings or `allow = panes`: one user so far
(2026-12-04). `setup` drops settings it doesn't know when it saves, and says so.
