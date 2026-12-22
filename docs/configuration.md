# Configuration

ACP is configured through `ACP.sublime-settings` (**Preferences -> Package Settings -> ACP -> Settings**). All settings are optional - sensible defaults come from `modules/config.py`.

## Settings reference

### Agents

```jsonc
"commands": [
    { "title": "Kiro", "cmd": "kiro-cli", "args": ["acp"] },
    { "title": "Pi",   "cmd": "pi-acp",   "env": { "PI_PERMISSION_LEVEL": "low" } },
    { "title": "Droid","cmd": "droid",    "args": ["exec", "--output-format", "acp"],
      "model": "custom:OpenRouter-0" }
]
```

Each entry launches one ACP agent:

| Key      | Purpose                                                     |
| -------- | ----------------------------------------------------------- |
| `title`  | Name shown in the agent-selection quick panel               |
| `cmd`    | Executable to spawn                                         |
| `args`   | Extra arguments (e.g. the `acp` subcommand)                 |
| `env`    | Extra environment variables for the subprocess              |
| `model`  | Model to request at session start                           |
| `auth`   | Set `false` to skip the authentication step                 |

With more than one entry, a quick panel lets you pick; a single entry is auto-selected.

### Prompts and context

| Setting                            | Default     | Purpose                                                                                                                          |
| ---------------------------------- | ----------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `session_prompt`                   |             | Custom session prompt prepended to agent session                                                                                 |
| `attach_selection`                 | `false`     | Attach current selection as context: `false`, `"text"` (`@path:line-line`) or `"embedded"` (content blocks)                      |
| `embedded_context`                 | `false`     | Embed files for `@path` / `@path:10-20` mentions when the agent advertises `embeddedContext`                                     |
| `embedded_context_max_bytes`       | `65536`     | Byte ceiling for one embedded block; larger files are sent as `resource_link`                                                    |
| `embedded_context_max_total_bytes` | `131072`    | Byte ceiling for all embedded blocks of one prompt                                                                               |
| `context_usage`                    | `true`      | Show context token usage in the status bar (e.g. `ctx 27% (53k/200k)`)                                                           |
| `git_turn_summary`                 | `"counts"`  | Turn-end git summary: `"diff"` (filenames + patches), `"counts"` (filenames + change counts), `false` (off). `true` = `"counts"` |
| `git_turn_checkpoints`             | `false`     | Save worktree and index state after each daemon turn under `refs/acp/checkpoints/`; keeps the latest 100 refs.                   |
| `git_guitool_checkpoints`          | `false`     | Open checkpoint comparisons with `git difftool -g -d` instead of a Sublime diff tab                                              |
| `turn_end_flash`                   | `true`      | Desktop toast (never focus steal) when an agent turn ends                                                                        |
| `prompt_flash`                     | `true`      | Desktop toast for permission prompts and elicitation questions                                                                   |
| `notify_command`                   | `""`        | External notification program run instead of the system toast; the message is appended as its last argument                      |
| `actions`                          | (see below) | Custom quick actions shown in the prompt panel                                                                                   |

`actions` entries appear as ready-made prompts for selected text via the command palette -> *ACP: Actions*. The selected text is always attached to an action prompt, independent of the `attach_selection` setting: as a fenced block, or as embedded content when `attach_selection` is `"embedded"`:

```jsonc
"actions": [
    { "title": "Explain",  "prompt": "Explain in simple terms" },
    { "title": "Summarize","prompt": "Summarize with key points" }
]
```

Checkpoints saved by `git_turn_checkpoints` can be browsed with **ACP: Checkpoint Diff** (command palette): pick a checkpoint to open a read-only tab showing `git diff` against its turn baseline (or prior checkpoint). Set `git_guitool_checkpoints` to `true` to use the configured Git diff `guitool` instead. Untracked files Git cannot read - typically locked by another application - are skipped so the rest of the checkpoint is still saved; untracked files over 1 MB, more than 200 per checkpoint, or beyond 10 MB total are omitted too, so unignoring a large directory cannot flood Git.

### Embedded context

Agents that advertise `promptCapabilities.embeddedContext` accept file content inside the `session/prompt` request itself, so the plugin can send bytes instead of a path the agent has to read. Two settings use this:

- `attach_selection: "embedded"` sends the selection's file content as a `resource` block. The prompt still carries the `@path:10-20` reference, so the agent knows where the content came from. For files open with unsaved changes the live buffer text is sent, which is the content an agent's `fs/read_text_file` request cannot see. Untitled views fall back to a fenced code block.
- `embedded_context: true` embeds files for `@path` and `@path:10-20` mentions typed in the prompt. Unresolved mentions are logged and left as plain text.

Content that cannot be embedded degrades instead of failing: files over `embedded_context_max_bytes`, binaries and exhausted per-turn budgets are sent as a `resource_link` (URI, name, MIME type, size) so the agent can still read them on its own. Agents without `embeddedContext` receive exactly the same prompt text as before - the blocks are dropped before sending, and `attach_selection: "embedded"` behaves like `"text"`.

The output view lists what was actually attached under `**Attached:**` with file links (such as `[modules/rpc.py](modules/rpc.py#L1276-L1291)`), and the debug log records the block shape of every prompt (`prompt blocks: text, resource`).

Flash settings never take focus. A turn that ends (or a prompt that blocks while the agent works) never raises a window: the owning window gets a desktop toast named after its project folder (only while more than one window is open), and a prompt panel stays queued until you focus that window. Nothing is sent while another Sublime window has focus; on Windows the toast is also skipped while you are looking at the owning window itself. macOS and Linux cannot read which application is frontmost, so they still notify there - a redundant toast beats a missed one.

| Platform | Toast                                                                                                         | Sound                                                                                                               |
| -------- | ------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Windows  | native toast through the WinRT API, registered as `Sublime.Text.ACP.Notifier`; the taskbar button flashes too | `Notification.Default` for turn end, `Notification.Reminder` for prompts (audible even with the "No Sounds" scheme) |
| macOS    | Notification Center banner                                                                                    | `default` for turn end, `Glass` for prompts                                                                         |
| Linux    | `notify-send` with the package icon                                                                           | the desktop's own notification sound                                                                                |

Focus Assist / Do Not Disturb suppresses toasts and their sound on Windows; the taskbar flash is then the only signal.

#### Custom notification program

`notify_command` replaces all three platform helpers above with a program of your choice:

```jsonc
// notify: ntfy publish mytopic "ACP: Kiro replied · myproject"
"notify_command": "ntfy publish mytopic",

// explicit argv, no shell-style splitting; {message} positions the text
"notify_command": ["C:\\Tools\\ntfy.exe", "publish", "mytopic", "{message}"],
```

A string is split shell-style, so quote paths containing spaces; a list is used verbatim. The message is appended as the last argument unless an argument contains `{message}`, and `{kind}` expands to `turn_end` or `prompt`. Substitution is a single pass, so braces inside the message itself are never expanded. The command is spawned without a shell, so message text cannot be interpreted as a command, and a non-zero exit is logged rather than falling back to a toast. The Windows taskbar flash is unaffected.

### Timeouts

| Setting                     | Default | Purpose                                                                                                                                                                                                                                                  |
| --------------------------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `daemon_idle_timeout`       | `900`   | Seconds of inactivity before an idle daemon shuts down (`0` = never)                                                                                                                                                                                     |
| `timeout`                   | `600`   | Seconds to wait for *any* agent output before cancelling a turn. The clock resets on every streamed text, thought, tool call, or file edit - long multi-edit turns won't be cut off.                                                                     |
| `permission_prompt_timeout` | `300`   | Hard cap in seconds for an open permission prompt before it is denied (`0` = wait forever). Prompts queue per window.                                                                                                                                    |
| `cache_ttl`                 | `300`   | Seconds before the `@`-completions file cache expires (`0` = always refresh)                                                                                                                                                                             |
| `session_list_limit`        | `10`    | Max sessions shown by *ACP: Switch Session* (`session/list`, filtered by cwd)                                                                                                                                                                            |
| `session_replay_on_switch`  | `false` | Replay full conversation history into the output view when switching sessions (via `session/load`). `false` = only show a "switched" notice. Thoughts/tool calls follow `thoughts`/`tool_calls`; view is cleared with a session header plus turn divider |

### Thoughts

The `thoughts` setting controls how agent thinking chunks are surfaced:

| Value        | Behavior                                   |
| ------------ | ------------------------------------------ |
| `"enabled"`  | Rendered in the output view as blockquotes |
| `"disabled"` | Dropped entirely                           |

### Tool calls

The `tool_calls` setting controls whether agent tool call results are surfaced in the output view:

| Value        | Behavior                                                                  |
| ------------ | ------------------------------------------------------------------------- |
| `"enabled"`  | Each completed/failed tool call renders as a one-line markdown task item  |
| `"disabled"` | Tool call results are not rendered                                        |

Task items stream inline as the agent reports each tool finishing, for example `` - [x] **read** `Read modules/rpc.py` ``. Failed calls render unchecked and italic, for example `` - [ ] *execute* `pytest` ``, and append a one-line error summary. Non-terminal statuses are not shown.

### Output view

| Setting          | Default | Purpose                                                                                            |
| ---------------- | ------- | -------------------------------------------------------------------------------------------------- |
| `font_size`      | `null`  | Font size (points) for the ACP scratch output views; `null`/unset = global font size               |
| `turn_dividers`  | `true`  | Append markdown dividers (`---`) after each agent turn                                             |
| `turn_signature` | `true`  | Append an invisible `<!-- [HH:MM:SS] Duration: HH:MM:SS -->` comment at the end of each agent turn |

### Permissions

Controls automatic approval/rejection of agent tool calls and host-filesystem operations (see [permissions.md](permissions.md)):

```jsonc
"permissions": {
    "auto_allow": ["read*"],
    "auto_reject": [],
    "sensitive_globs": [".env", "*.pem", "*key*", "secrets.*"]
}
```

Patterns are fnmatch-style globs against tool kinds. `fs/read_text_file` maps to kind `read_file`; `fs/write_text_file` maps to kind `write_file`. Unmatched writes **prompt** in daemon mode but are **denied** in one-shot mode. Reads matching `sensitive_globs` (basename or full path) always **prompt** in daemon mode and are **denied** in one-shot mode, even when `auto_allow` matches.

### Autocomplete file filtering

Extra ignore rules for `@` path completions, applied on top of your `.gitignore` files:

```jsonc
"ignore": {
    "folders": [".git", ".venv", "node_modules"],
    "extensions": [".pyc", ".so", ".exe"]
}
```

Use `allow` to bring specific paths back into `@` completions. It overrides `.gitignore`, the `ignore` setting, and the hidden-file/folder filter:

```jsonc
"allow": {
    "folders": ["build"],
    "extensions": [".min.js"],
    "patterns": [".env", "**/*.local"]
}
```

- `folders` are exact directory names matched at any depth; a match includes the whole subtree.
- `extensions` match file suffixes (a leading dot is optional).
- `patterns` are gitignore-style globs matched against every path segment; a trailing `/` restricts a pattern to directories. Matching a directory includes its subtree.

Files inside an ignored directory are only reachable when that directory (or one of its ancestors) is allowed too, because the walker prunes ignored directories before visiting their files.

### Debugging

| Setting | Default | Purpose                                                                                                                 |
| ------- | ------- | ----------------------------------------------------------------------------------------------------------------------- |
| `debug` | `false` | Log agent stderr / JSON-RPC traffic to the dedicated ACP Log output panel (`View > Output > ACP Log`; never auto-shown) |

## Related docs

- [daemon.md](daemon.md) - daemon lifecycle governed by `timeout`/`daemon_idle_timeout`
- [permissions.md](permissions.md) - permission pipeline behind `auto_allow`/`auto_reject`
- [completions.md](completions.md) - completions behind `cache_ttl`/`ignore`/`allow`
