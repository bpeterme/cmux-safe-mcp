# cmux-safe-mcp — instructions for Claude

An MCP server with only the safe parts of cmux, for agents that must not control
the user's terminal (e.g. agents in cbox containers). One file, `cmux-safe-mcp`,
Python stdlib only. cbox runs it on the Mac through its host MCP relay
(`~/.config/claudebox/mcp.json`); any other MCP client can run it too.

It follows the same standards as the companyon apps (claudebox, flux,
claudedot), but it is a standalone tool, not one of them: it must keep working
without cbox, and nothing in it may depend on cbox.

## Safety rules — never weaken without the user's explicit OK

1. **Permissions decide what an agent may do** (`allow =`, ticked in
   `csafe setup`; see `PERMISSIONS` and `docs/plans/setup.md`; OK'd by
   the user 2026-12-04, replacing the five levels). Every tool has an entry in
   `TOOL_PERMISSIONS`: `None` (always on: only the session's own sidebar entry
   and own tab, plus `cmux_help`, cmux's static help text, OK'd 2026-12-04) or
   the one permission it needs. Each permission stands alone:
   - `organize` (default): reads workspace metadata (title, folder, color),
     never content; labels and arranges any workspace.
   - `show`: shows the *user* content from the session's own folder; the agent
     never gets the content back.
   - `helpers`: the pane tools. They act only on panes this server opened for
     the calling session (owner = its `CMUX_TUI_TERMINAL_ID`, recorded in the
     state file), never on the session's own pane or anyone else's. Layout exception:
     after opening a pane the server may widen the session's own pane to
     `lead_width`, and `cmux_pane_resize` may make it wider or narrower when it
     resizes a pane next to it (OK'd 2026-11-17 and 2026-11-29). No other
     session's pane ever gives or takes space. Keys are a fixed list.
   - `close`: closes a workspace, never the session's own; also needs `organize`.
   - `RISKY` (`terminals`, `messages`, `web`, `history`, `programs`): setup and
     check mark them with ⚠ and their risk.
   **Never, whatever is allowed:** typing into or pasting into terminals the
   session didn't open, running a command the agent picks (`sudo`, `rpc`,
   hooks, automation, `--command` with its text), writing settings or config,
   browser automation (eval, type, click, cookies, storage), ssh/mosh/vm/remotes.
   A new tool that fits no permission, or moves a command between them, needs
   the user's OK.
2. **Start commands come only from the settings** (`[settings] command =` for
   workspaces, a name from `[commands]` for panes), never from a tool argument.
3. **Every tool maps to fixed cmux argv lists**: no shell. Values from the agent
   are checked before use: cmux ids by regex (`ws_`, `pane_`, …), text without control
   characters, never starting with `-`, length limits.
4. **`cmux_list` passes on only `LIST_FIELDS`.** cmux also reports the latest
   messages of agents in each workspace; those never leave this server.
5. **No default targets:** drop every `CMUX_*` variable but `CMUX_SOCKET_PATH`
   when calling cmux, and name each object by its id.
6. **Destructive permissions are off by default** (`close`). Close never
   closes the agent's own workspace. Open panes are capped (`max_panes`),
   counting only panes that still exist.

## Working mode

- Before implementing, check consistency with the existing code: names, style,
  structure, approach.
- User-friendliness over technical thinking: every error says what to do next.
- After every fix or feature, decide which tests to add or change, and add them.
- English only, US spelling, in code, comments, docs, commits and errors.
- No personal data in code, tests or docs: no real usernames, paths, workspace
  titles or ids. Use placeholders (`my-user/*`, `/somewhere/a`).
- Keep it one file, stdlib only, runnable with the macOS system Python (3.9+).

## Tests

- `bash tests/run.sh`: a fake `cmux` and local git repos, so no cmux is needed.
- While iterating, run single tests:
  `python3 -B -m unittest tests.test_cmux_safe_mcp.OpenTests -v`.
  Before each commit, run the tests that cover the change. Run the full suite
  once, right before pushing. Never push with failures.
- CI: GitHub Actions (macOS with Python 3.9 and 3.x, Ubuntu with 3.x). Inside cbox,
  read CI through `$WARDEN_GITHUB_API` with curl and jq; `gh` stays logged out.

## Git workflow (same as the companyon apps)

- **Session start:** `git fetch origin`, make sure you are on `dev`, pull.
- **All commits go to `dev`.** Never commit on `main`, whatever the size.
- **Commit locally, push once:** at session end, or when the user asks. Never
  end a session with unpushed commits. After the push, check CI; reproduce a
  failure locally and push the fix with the next push, never a push just to
  debug.
- **Changelog:** with every commit that changes what users see or do, add one
  plain-language line to the top section of `CHANGELOG.md` (no relative links:
  that section becomes the release notes). The first such commit after a
  release opens `## <today's date>`; later ones go under it until the release.
  Never `## Unreleased`, never a rename: the release takes its version from
  that date, so the merge into `main` needs no new commit and no extra CI run.
- **Commit messages:** a type prefix (`feat:`, `fix:`, `test:`, `ci:`, `docs:`),
  one topic per commit.
- **Identity:** every commit is by `bpeterme` with the noreply email (GitHub
  refuses pushes that expose the user's real email). Set it through the
  environment for each git command that creates commits (commit, merge, rebase):
  ```sh
  export GIT_AUTHOR_NAME=bpeterme GIT_COMMITTER_NAME=bpeterme \
    GIT_AUTHOR_EMAIL=48397193+bpeterme@users.noreply.github.com \
    GIT_COMMITTER_EMAIL=48397193+bpeterme@users.noreply.github.com
  ```
  Not `git -c user.name=...`: the container sets `GIT_AUTHOR_NAME` and friends,
  and they override `-c`. Check with `git --no-pager log --format='%an <%ae>' -1`
  before pushing. Never edit the git config.
- **Merging into `main` only when the user asks:**
  `git merge --no-ff dev -m "Merge dev: <summary>"`, push `main`, switch back to
  `dev`. Never fast-forward. Never merge `main` back into `dev`; `main` having
  more commits (the merges) is normal.
- Never skip hooks, never force-push, never rewrite pushed history.

## Commands for the user's Mac

- The user runs them in their own terminal: no `!` prefix.
- Use `git --no-pager` for `log`, `diff` and `show`: no pager to quit.
- Commits made on the Mac need the same identity `export` as above.

## Releases

Every push to `main` releases automatically (`.github/workflows/release.yml`,
same as claudebox): once the Test workflow passes, it tags `YYYY.MM.DD.N`
(the date of the changelog's top heading, never below a released version),
creates the GitHub release and updates the formula in the tap
`bpeterme/homebrew-cmux-safe-mcp`. Never ask the user to tag by hand.

- The version lives only in the tag: the source keeps `VERSION = "dev"`, and
  the formula replaces it (`HEAD-<sha>` for `brew install --HEAD`).
- `Formula/cmux-safe-mcp.rb` here is head-only; the release adds `url` and
  `sha256` before `license "MIT"` and rewrites the test. Keep those lines as
  they are (a test checks them).
- PyPI (`uvx`) only if other users show up.
