# cmux CLI check

Every tool calls the cmux 2.0 CLI with the exact arguments below. The tests
pin them with a fake cmux (`tests/test_cmux_safe_mcp.py`); this page checks
them against a real cmux.

## What each tool runs

cmux 2.0's CLI is `cmux [--json] <scope> <id> <action>`, each object named by
its id: `ws_…`, `win_…`, `screen_…`, `pane_…`, `tab_…`, `term_…`, `split_…`,
`chk_…` (32 hex digits after the `_`). `<ws>` is the session's workspace
(found by `CMUX_WORKSPACE_ID`, the workspace's `extra.key`), `<own>` its own
pane (from `CMUX_TUI_TERMINAL_ID`: `terminal <t> show` → `tab <tab> show` →
`pane_id`), `<p>` a pane the session opened and `<t>` its terminal. Lookups
use `--json`; a change answers `{"revision", "value"}`.

| Tool | cmux call |
|------|-----------|
| `cmux_list` | `workspace list --tree`; with a window, `window list` for its `workspaces` |
| `cmux_open` | `workspace create --name <name> --cwd <folder> [--shell "<command>; exec \"${SHELL:-/bin/zsh}\" -l"]`, then `workspace <id> update --color <color>` |
| `cmux_select` | `workspace <w> focus` |
| `cmux_rename` | `workspace <w> rename <title>` |
| `cmux_color`, `cmux_describe` | `workspace <w> update --color <c>\|--clear-color`, `--description <d>\|--clear-description` |
| `cmux_pin` | `workspace <w> pin\|unpin` |
| `cmux_move` | index: `workspace list --tree` (pinned ones are refused), then `workspace <w> move --index <0-999>`; window: `workspace move-to-window --target <w> --window <win>`; new window: `workspace move-to-new-window --target <w>` |
| `cmux_window_list` | `window list` |
| `cmux_close` | `workspace <w> close` (never `<ws>`) |
| `cmux_notify` | `notify --title <t> [--body <b>] --workspace <ws>` |
| `cmux_status` | `workspace <ws> status set <key> <value>`; `status clear <key>` |
| `cmux_progress` | `workspace <ws> progress set <0.000-1.000> [--label <l>]`; `progress clear` |
| `cmux_log` | `workspace <ws> log append <message>` |
| `cmux_todo` | `workspace <ws> checklist add <text> --origin agent`; `checklist list`; `checklist update <chk> --state in_progress\|done\|todo`; `checklist remove <chk>` |
| `cmux_flash` | `pane flash-focused --target <own or p>` |
| `cmux_tab_rename` | `tab <own tab or p's tab> rename <title>` |
| `cmux_help` | `--help`; `help <scope>` (scope from a fixed list). Both only print |
| `cmux_show` (file) | `browser open-markdown-file --target <own> --path <absolute path in the own folder>` |
| `cmux_show` (diff) | `browser open-diff-viewer --target <own> --path <own folder or repo in it>` |
| `cmux_comments` | `git comments list --root <own folder or repo in it>` |
| `cmux_pane_open` | first pane: `pane <own> split --right --shell "exec <command> \|\| exit"`; more: `pane <tallest pane of the column> split --down --shell ...`, up to 4 per column, then a second column from `<own>` |
| `cmux_pane_open` (then) | `tab <new tab> rename <label>` with a label; `screen <s> layout export`, then `pane <own> split ratio set --split <split> --ratio <r>`: one column, the split right of `<own>` gets `lead_width`/100; two, 0.5 and 0.667. Only splits with `<own>` on the left and only the session's panes on the right |
| `cmux_pane_send` | `terminal <t> send --text <text> --wait none` (no `--force`) |
| `cmux_pane_key` | `terminal <t> keys enter\|escape\|tab\|up\|down\|ctrl+c` |
| `cmux_pane_read` | `terminal <t> screen read --lines <1-200>` |
| `cmux_pane_focus` | `pane <p> focus` |
| `cmux_pane_resize` | `screen <s> layout export`; the nearest split above `<p>` in that direction, refused if any pane under it is not the session's; `pane <p> split ratio set --split <split> --ratio <0.1-0.9>` |
| `cmux_pane_swap` | `pane <p> swap --other-workspace <ws> --other-screen <s> --other-pane <q>` |
| `cmux_pane_close` | `pane <p> close`, then `terminal <t> close` (a closed pane leaves its terminal running) |
| (every pane tool) | `pane <p> show` to see if a pane still exists |
| (session end) | `workspace <ws> status list`, then `status clear <key>` for each key that still shows this session's text; `progress clear`; `checklist list`, then `checklist remove <chk>` for items with origin `agent` and a text this session added |
| `cmux_screen_read` | `terminal list --workspace <w>`, then `terminal <t> screen read --lines <1-200>` per terminal |
| `cmux_screenshot` | `window screenshot --out <temp file>`; the server reads and deletes the file |
| `cmux_agent_message` | `terminal list --agents` (the agents in `<w>`; never their `last_reply`), then `agent message <name or term> --from <own workspace title> -- <text>` |
| `cmux_agent_inbox` | `agent inbox <own terminal> [--ack]` |
| `cmux_browser_open` | `browser open <http(s) url> --workspace <ws>` |
| `cmux_history` | `agent ls --all`; `agent search <query> -n <n>` |
| `cmux_activity` | `terminal list --agents` (name, harness, status, workspace, title only); `notification list --limit 100`; `events --timeout 2 --no-heartbeats` (exit 124 at the timeout is fine) |

## Checked on the Mac (2026-12-17, cmux 2.0.0)

- The session daemon answers `workspace`, `pane`, `tab` and `terminal`
  commands without the app, also with cmux-safe-mcp's reduced environment.
- The app's socket (`~/.local/state/cmux-next/cmux.sock`) answers `window`,
  `identify`, `browser` and the app actions only with
  `automation.socketControlMode` = `automation` in
  `~/.config/cmux-next/cmux-next.json`; `cmuxOnly` refuses even a cmux terminal.
- `terminal send --text` types a backslash as it is: `a\nb` stays one line.
- Key names use `+`: `ctrl+c`; `ctrl-c` is refused.
- `pane split --ratio 0.4` gives the new pane 0.4.
- `--shell 'exec <cmd> || exit'` runs the command; the pane goes when it ends.
- `pane close` leaves the terminal running without a tab.
- `open <file> --workspace` is refused (`--workspace` is only for URLs), hence
  the viewer actions for `cmux_show`.
- With cmux's own browser switched off, `browser open` opens the default
  browser instead.

## Checklist on the Mac

Still to confirm on a real cmux. Run in a cmux terminal, one line at a time,
and compare with the comment. Replace the ids with the ones the line above
prints.

```sh
cmux --json terminal show "$CMUX_TUI_TERMINAL_ID"                                # tab_id of this terminal
cmux --json tab tab_… show                                                       # pane_id: this session's pane
P=pane_…
cmux pane flash-focused --target "$P"                                            # this pane flashes
cmux browser open-markdown-file --target "$P" --path "$PWD/README.md"            # a markdown viewer opens next to this pane
cmux browser open-diff-viewer --target "$P" --path "$PWD"                        # the diff viewer of this repo opens
cmux --json window list                                                          # each window: id, workspaces
cmux workspace move-to-new-window --target ws_…                                  # another workspace moves to a new window
cmux workspace move-to-window --target ws_… --window win_…                       # and back
cmux window screenshot --out /tmp/shot.png && ls -l /tmp/shot.png                # a picture of the front window
cmux --json workspace create --name check --cwd "$HOME" --shell 'pwd; exec "${SHELL:-/bin/zsh}" -l'   # the new workspace prints your home folder
cmux workspace ws_… update --description "a test" && cmux --json workspace list  # extra.description reads "a test"
cmux --json terminal list --agents                                               # agents with name and terminal
cmux agent message <name> --from check -- "hello"                                # the agent there gets it
cmux agent inbox "$CMUX_TUI_TERMINAL_ID"                                         # this terminal's messages
cmux agent ls --all                                                              # agent sessions
```

If a line does not do what its comment says, note the line and cmux's output:
the tool that uses that call needs a fix.

## Checklist for the permissions (dev-branch test)

Run `csafe setup` in a Mac terminal and tick all nine boxes (helpers asks for
a command: `cbox`). Enter saves and runs check: five risky ones in one ⚠ line.
Then start a new agent session in a cmux workspace. When its folder holds
several repos, give `repo` (e.g. `cmux-safe-mcp`) to `cmux_show` diff and
`cmux_comments`. Ask the agent to call each tool and compare:

| Call | Expected |
|------|----------|
| `cmux_tab_rename` title `permissions test` | this session's tab reads `permissions test` |
| `cmux_todo` add `step one`, list, start 1, check 1, rm 1 | the item shows up in the sidebar checklist, goes in progress, done, gone |
| `cmux_flash` | this session's pane flashes |
| `cmux_window_list`, `cmux_move` window = `new`, then the old window's id | the workspace moves to a new window and back |
| `cmux_list` window = a window's id | only that window's workspaces |
| `cmux_show` file = a markdown file | a viewer opens next to this session's pane |
| `cmux_show` diff = true | the diff viewer opens |
| `cmux_comments` (leave a comment in the diff viewer first) | the comment with file and lines |
| `cmux_pane_open` twice, `cmux_pane_swap`, `cmux_pane_resize`, `cmux_pane_close` | the two panes trade places, one gets wider, both close |
| `cmux_screen_read` workspace = another workspace | the last lines of each terminal there |
| `cmux_screenshot` | the agent sees a picture of the front cmux window; no file left in `$TMPDIR` |
| `cmux_agent_message` to a workspace running an agent | the message arrives there |
| `cmux_agent_inbox` | messages sent to this session |
| `cmux_browser_open` url `https://example.com` | a browser tab (cmux's, or your default browser when cmux's is off) |
| `cmux_history`, then query = a word from an old session | session list; matches |
| `cmux_activity` agents, notifications, events | each returns within a few seconds; agents without their replies |

Then untick everything in `csafe setup`: a new session has only the always-on
tools (`cmux_notify`, `cmux_status`, `cmux_progress`, `cmux_log`,
`cmux_tab_rename`, `cmux_todo`, `cmux_flash`, `cmux_help`).

With the settings file linked into a dotfiles repo, `ls -l` still shows the
link after setup saves, and `git diff` in the dotfiles repo shows only the
changed lines.
