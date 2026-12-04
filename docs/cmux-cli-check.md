# cmux CLI check for the pane tools

The pane tools (`allow = helpers`) call the cmux CLI with the exact arguments
below. The tests pin them with a fake cmux (`PaneTests` in
`tests/test_cmux_safe_mcp.py`); this page checks them against a real cmux.

## What each tool runs

`<ws>` is the session's workspace ref (`workspace:N`), `<own>` its own pane
(`CMUX_SURFACE_ID`), `<p>` a pane the session opened (`surface:N`).

| Tool | cmux call |
|------|-----------|
| `cmux_pane_open` (first pane) | `new-split right --workspace <ws> --surface <own> --command "exec <command> \|\| exit"` |
| `cmux_pane_open` (more panes) | `new-split down --workspace <ws> --surface <tallest pane of the column> --command ...`: up to 4 per column; the fifth pane starts a second column with `new-split right` from the session's pane |
| `cmux_pane_open` (then) | `list-panes --workspace <ws> --json`; one column: if the session's pane is narrower than `lead_width` % of `container_frame.width`, `resize-pane --workspace <ws> --pane <its pane> -R --amount <points short>`; two columns: the session's pane and then the column next to it to a third each, `-R` to grow, `-L` to shrink |
| `cmux_pane_open` (with `label`) | then `rename-tab --workspace <ws> --surface <p> <label>` |
| `cmux_pane_send` | `send --workspace <ws> --surface <p> <text>`, then `send-key ... enter` (unless `enter` is false) |
| `cmux_pane_key` | `send-key --workspace <ws> --surface <p> enter\|escape\|tab\|up\|down\|ctrl-c` |
| `cmux_pane_read` | `read-screen --workspace <ws> --surface <p> --lines <1-200>` |
| `cmux_pane_close` | `close-surface --workspace <ws> --surface <p> --force` |
| `cmux_pane_focus` | `list-panes --workspace <ws> --json` to find the pane `pane:N` that holds `<p>`, then `focus-pane --workspace <ws> --pane <pane:N>` |
| `cmux_pane_resize` | the same lookup; `wider`/`taller`: `resize-pane --workspace <ws> --pane <pane:N> -L` (or `-U`) when it has a left (top) border, else `-R` (`-D`); `narrower`/`shorter`: the same border, but the pane across it grows toward it (`-R`/`-D` on the pane left of or above it, `-L`/`-U` on the one right of or below it); `--amount <1-2000>`; then `list-panes` again for the new size |
| `cmux_todo` | `todo add --origin agent --workspace <ws> -- <text>`; `todo start\|check\|uncheck\|rm --workspace <ws> <n>`; `todo list --workspace <ws>` |
| `cmux_pr` | `pr <n> --workspace <ws>`, run in the workspace's folder or the `repo` in it (cmux calls `gh` there); `pr clear --workspace <ws>` |
| `cmux_flash` | `trigger-flash --workspace <ws> --surface <own or p>` |
| `cmux_usage` | `top --workspace <ws>` (no `--processes`) |
| `cmux_help` | `--help`; `help <topic>` (topic from a fixed list). Both only print, before cmux connects; never `<command> --help`, which some commands pass on to the program they start |
| (session end) | `list-status --workspace <ws>`, then `clear-status <key> --workspace <ws>` for each key that still shows this session's text; `clear-progress --workspace <ws>`; `todo list --workspace <ws> --json --id-format both`, then `todo rm --workspace <ws> <item id>` for items with origin `agent` and a text this session added. `<ws>` is the workspace id when cmux gave one |
| `cmux_tab_rename` | `rename-tab --workspace <ws> --surface <own or p> <title>` |
| `cmux_show` (file) | `markdown open <absolute path in the own folder> --workspace <ws> --surface <own> --direction right` |
| `cmux_show` (diff) | `diff --source unstaged\|staged\|branch --cwd <own folder or repo in it> --workspace <ws> --surface <own> --no-focus [--base <ref>] [--title <t>]` |
| `cmux_comments` | `comments list --repo <own folder or repo in it> [--all]` |
| `cmux_window_list`, `cmux_window_new` | `list-windows --json`; `new-window` (prints `OK <window id>`) |
| `cmux_move` (window) | `move-workspace-to-window --workspace <ws> --window <id>` |
| `cmux_pane_swap` | `list-panes` lookup for both, then `swap-pane --workspace <ws> --pane <pane:N> --target-pane <pane:M> --focus false` |
| `cmux_screen_read` | `list-panes --workspace <ws> --json` (without surface), then `read-screen --workspace <ws> --surface <s> --lines <1-200>` per terminal |
| `cmux_screenshot` | `shot --format png --max-width 1600 --out <temp file>`; the server reads and deletes the file |
| `cmux_agent_message` | `agent message <ws> --from <own workspace title> -- <text>` |
| `cmux_agent_inbox` | `agent inbox --surface <own> [--mark-read]` |
| `cmux_browser_open` | `browser open <http(s) url> --workspace <ws> --focus false` (no `--surface`: cmux browser loads the URL into that surface, and a terminal is no browser) |
| `cmux_history` | `vault sessions --limit <n>`; `vault search <query> --limit <n>` |
| `cmux_activity` | `top --all --processes`; `list-notifications`; `events --limit 100 --timeout 2 --no-ack --no-heartbeat` |
| `cmux_move` | `list-workspaces --json` (pinned ones are refused), then `reorder-workspace --workspace <ws> --index <0-999>` |
| (every pane tool) | `read-screen --workspace <ws> --surface <p> --lines 1` to see if a pane still exists |

## Checked against the cmux source (2026-11-17)

Checked in `CLI/cmux.swift`, `CLI/CMUXCLI+Paste.swift` and
`Packages/macOS/CmuxTerminal/.../TerminalSurface+Input.swift` of
`manaflow-ai/cmux` (main). The docs page (cmux.com/docs/api) lists only
`send`, `send-key` and `new-split`.

- All six commands take `--workspace` and `--surface`.
- `close-surface --force` exists (sent as `force` to `surface.close`).
- Key names: `enter`, `escape`, `tab`, `up`, `down` and `ctrl-c` are all in
  cmux's key table (it also accepts `esc`, `ctrl+c` and others).
- `new-split` prints `OK surface:N workspace:N`; `--command` runs the
  command in a shell that stays open, hence `exec ... || exit`.
- `rename-tab` takes the title as the last argument (or `--title`).
- `focus-pane` and `resize-pane` take a pane (`pane:N`), not a surface.
- `resize-pane` only grows the pane it names (`ResizeDirection.swift`,
  `ExternalTreeNode+SplitGeometry.swift` in `Packages/macOS/CmuxPanes`): `-R`/`-D`
  work on a pane that is the first (left/top) child of a split, `-L`/`-U` on the
  second, and move that split's divider so the pane grows. Anything else fails
  with `no adjacent border`. The divider stays between 10% and 90%. Checked
  2026-11-29. `pixel_frame.y` counts from the top: wider, narrower, taller and
  shorter all moved by the asked amount on the Mac (2026-11-29).
- `reorder-workspace` reports success for a pinned workspace but leaves it at
  the top (seen on the Mac 2026-11-29).
- `read-screen --lines N` returns the last N lines, scrollback included.
- `send` and `send-key` without `--force` refuse to type into an agent
  prompt that holds a draft or an open question. The pane tools never pass
  `--force`, so this check applies to them.
- `send` turns the two characters `\n` and `\r` into Enter and `\t` into
  Tab, and offers no way to escape them. `cmux_pane_send` therefore refuses
  text that contains them.

## Checklist on the Mac

Run these in a cmux terminal, one at a time, and compare with the expected
result in the comment. In the `WS=` and `P=` lines, replace `workspace:3` and
`surface:7` with the refs the command just above prints.

```sh
cmux list-workspaces                                                            # the selected line has this workspace's ref
WS=workspace:3
cmux new-split right --workspace "$WS" --surface "$CMUX_SURFACE_ID" --command "exec zsh || exit"   # a pane opens; prints OK surface:N workspace:N
P=surface:7
cmux --json list-panes --workspace "$WS"                                       # container_frame.width and each pane's pixel_frame.width, in points
cmux resize-pane --workspace "$WS" --pane pane:1 -R --amount 100              # use your pane's ref from above: its right edge moves about 100 points
cmux resize-pane --workspace "$WS" --pane pane:1 -L --amount 100              # and back: -L moves the right edge left
cmux resize-pane --workspace "$WS" --pane pane:2 -L --amount 100              # the new pane's ref from list-panes: its left border moves left, it gets wider
cmux resize-pane --workspace "$WS" --pane pane:2 -R --amount 100              # fails: no adjacent border (cmux only grows the pane it names)
cmux new-split down --workspace "$WS" --surface "$P" --command "exec zsh || exit"         # a pane below the new one
cmux --json list-panes --workspace "$WS"                                       # the lower pane has the larger pixel_frame.y: y counts from the top
cmux close-surface --workspace "$WS" --surface surface:9 --force               # use the ref new-split printed
cmux focus-pane --workspace "$WS" --pane pane:2                               # the cursor is in the new pane
cmux focus-pane --workspace "$WS" --pane pane:1                               # and back in yours
cmux new-split down --workspace "$WS" --surface "$P" --command "exec zsh || exit"         # a second pane opens below it; yours keeps its full height
cmux close-surface --workspace "$WS" --surface surface:8 --force               # use the ref it printed; the first pane is full height again
cmux rename-tab --workspace "$WS" --surface "$P" cli-check                      # the new pane's tab reads cli-check
cmux send --workspace "$WS" --surface "$P" "echo hello"                         # echo hello typed, not run
cmux send-key --workspace "$WS" --surface "$P" enter                            # it runs: hello
cmux send-key --workspace "$WS" --surface "$P" up                               # echo hello is back on the prompt
cmux send-key --workspace "$WS" --surface "$P" escape                           # no error
cmux send-key --workspace "$WS" --surface "$P" ctrl-c                           # the prompt line is dropped (^C)
cmux send --workspace "$WS" --surface "$P" "ech"                                # ech typed
cmux send-key --workspace "$WS" --surface "$P" tab                              # completes to echo (or lists matches)
cmux send-key --workspace "$WS" --surface "$P" down                             # no error
cmux send-key --workspace "$WS" --surface "$P" ctrl-c                           # the prompt is empty again
cmux send --workspace "$WS" --surface "$P" 'echo a\nb'                          # runs "echo a" at once: why pane_send refuses \n
cmux read-screen --workspace "$WS" --surface "$P" --lines 5                     # the last 5 lines of the pane
cmux close-surface --workspace "$WS" --surface "$P" --force                     # the pane closes
cmux read-screen --workspace "$WS" --surface "$P" --lines 1                     # fails: surface not found
```

If a line does not do what its comment says, note the line and cmux's output:
the pane tool that uses that call needs a fix.

## Checklist for the permissions (dev-branch test)

Run `csafe setup` in a Mac terminal and tick all nine boxes (helpers
asks for a command: `cbox`). Enter saves and runs check: five risky ones in one
⚠ line. Then start a new agent session in a cmux workspace. When its folder
holds several repos, give `repo` (e.g. `cmux-safe-mcp`) to `cmux_pr`,
`cmux_show` diff and `cmux_comments`. Ask the agent to call each tool and
compare:

| Call | Expected |
|------|----------|
| `cmux_tab_rename` title `permissions test` | this session's tab reads `permissions test` |
| `cmux_todo` add `step one`, list, start 1, check 1, rm 1 | the item shows up in the sidebar checklist, goes in progress, done, gone |
| `cmux_pr` number = the open PR, then null | the sidebar shows the PR, then it's gone |
| `cmux_flash` | this session's tab flashes |
| `cmux_usage` | CPU/memory lines for **this workspace only**, no process rows |
| `cmux_window_list`, `cmux_window_new`, `cmux_move` workspace + window | a new window opens; the workspace moves there |
| `cmux_list` window = the new window's id | only that window's workspaces |
| `cmux_show` file = a markdown file | a viewer opens right of this session's pane |
| `cmux_show` diff = unstaged, then branch with base `main` | a diff viewer opens each time |
| `cmux_comments` (leave a comment in the diff viewer first) | the comment with file and lines |
| `cmux_pane_open` twice, `cmux_pane_swap` | the two panes trade places |
| `cmux_screen_read` workspace = another workspace | the last lines of each terminal there |
| `cmux_screenshot` | the agent sees a picture of the front cmux window; no file left in `$TMPDIR` |
| `cmux_agent_message` to a workspace running an agent | the message arrives there |
| `cmux_agent_inbox` | messages sent to this session |
| `cmux_browser_open` url `https://example.com` | a new browser pane in this workspace, not focused |
| `cmux_history`, then query = a word from an old session | session list; matches |
| `cmux_activity` processes, notifications, events | each returns within a few seconds; events: the events of those 2 seconds, or "no events in the last 2 seconds" |
| `cmux_window_new`, then any own-workspace tool (e.g. `cmux_log`) | still works while the new window is in front |

Then untick everything in `csafe setup`: a new session has only the
nine always-on tools (`cmux_notify`, `cmux_status`, `cmux_progress`,
`cmux_log`, `cmux_tab_rename`, `cmux_todo`, `cmux_pr`, `cmux_flash`,
`cmux_usage`).

With the settings file linked into a dotfiles repo, `ls -l` still shows the
link after setup saves, and `git diff` in the dotfiles repo shows only the
changed lines.
