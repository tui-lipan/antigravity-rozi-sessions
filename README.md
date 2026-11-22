# Antigravity conversations for rozi

A [rozi](https://github.com/tui-lipan/rozi) extension that tells rozi which conversation each
[Antigravity CLI](https://antigravity.google) (`agy`) pane is in. When rozi restores a session, each
of those panes reopens its conversation with `agy --conversation <id>` instead of starting a new
one.

It follows the conversation the pane shows: a `/clear` or a resumed conversation is picked up within
a poll. rozi keeps reading the pane's state from its screen, so the extension adds no rows of its
own.

## Requirements

- rozi 0.1.2 or newer, on every host that runs `agy`.
- Linux, or macOS with `lsof` (installed by default).
- Python 3.10 or newer as `python3`.

Windows is not supported: rozi cannot see which process a Windows pane runs.

## Install

```bash
rozi extensions install https://github.com/tui-lipan/antigravity-rozi-sessions
```

The service runs beside `agy` on each host with an attached session, so remote panes work too.

## Settings

Set these in `config.toml`:

```toml
[extensions.antigravity-rozi-sessions]
poll_seconds = 2
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `poll_seconds` | `2` | Seconds between looks at the Antigravity panes of the session on screen. |

## How it works

While `agy` has a conversation open, it holds `presence/<conversation-id>.lock` open in its state
directory. Every few seconds the service lists the panes where rozi detects Antigravity, finds the
lock held by each pane's foreground process group, and reports that conversation with
`rozi agents report --agent antigravity --native-session <id>`. It reads which file the process holds
open, never the file itself.

Only panes of the session on screen are checked. A conversation changed in a session you have not
looked at since is picked up when you switch back to it.

## Check it

1. Run `agy` in a pane of a named session and send a prompt.
2. Stop the session's server, for example by restarting the machine, then
   [restore the session](https://github.com/tui-lipan/rozi/blob/master/docs/sessions.md#resurrection).
3. The pane runs `agy --conversation <id>` and shows the earlier turn.

`rozi extensions logs antigravity-rozi-sessions` shows any report rozi refused.

## Development

```bash
python3 -m unittest discover tests -p 'test_*.py'
rozi extensions check .
```

## License

MPL-2.0
