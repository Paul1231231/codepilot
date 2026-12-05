# Milestone 2 verification

Date: 2026-12-05. Scope: isolated execution and runtime proof, not just green checks.

## Docker image

```
codepilot-agent:dev        987 MB
claude --version           2.1.308
python3 --version          3.11.2
uv --version               0.13.13
```

The image installs Claude Code, Python, uv, git, jq, and ripgrep on
`node:22-bookworm-slim`. The container runs as the host uid/gid with all
capabilities dropped and `no-new-privileges`.

A minimal auth probe returned `DOCKER_OK` in 927 ms with model
`deepseek-v4.1-flash-1017`.

## Docker agent run

Run `20261205T075317Z-...-f607b5`:

- status `verified`
- isolation `docker`
- check environment `docker` (acceptance check inside the container, 0.162s)
- DeepSeek only
- one `codepilot-worker` spawned and completed
- PStack loaded from the mounted plugin: `pstack 0.15.51` at `/pstack`,
  source `pstack@inline`
- zero permission denials

The guard hook was also executed directly inside the image:

```
printf '{"tool_name":"Bash","tool_input":{"command":"sudo true"}}' | docker run ...
codepilot guard: sudo is not allowed
guard_exit=2
```

## Browser verification

Demo app: a counter with `#count` and `#inc`. The spec clicked twice and expected 2.

```
VERIFIED  http://127.0.0.1:8765/
  PASS  goto: navigated
  PASS  click: clicked #inc
  PASS  click: clicked #inc
  PASS  expect_text: saw "2" in #count
  PASS  screenshot: .../count-two.png
```

The screenshot was inspected: it shows `2` with the Increment button.

## Browser gate inside an agent run

Run `20261205T080559Z-...-6ee666` changed the counter to start at 1 and add 2.
The run had **no unit checks**; the browser gate was the only acceptance evidence.

- status `verified`
- 26 turns, DeepSeek only
- one worker spawned and completed
- `expect_text #count 1` passed before clicks
- two clicks passed
- `expect_text #count 5` passed
- screenshot `browser/count-five.png` inspected: it shows `5`
- zero console errors, zero page errors
- diff: `0 -> 1` and `+ 1 -> + 2`

Feature map verification also passed against the agent worktree, with
`defaults.steps` (`goto /`) merged ahead of the feature steps.

## Failure cases found by these experiments

1. Docker credentials appeared in argv and reports because the runner used
   `-e NAME=value`. Switched to pass-by-name only; a test asserts the token never
   appears in argv.
2. Feature-map merging replaced `defaults.steps` instead of appending them, so the
   browser opened a blank page. Fixed and covered by a test.
3. Acceptance checks ran on the host in Docker mode. Moved to a separate container
   with the same mount and limits.

## Known gaps

- Browser verification runs on the host, not inside the Docker image.
- No video capture, network trace, or CPU/memory profile.
- Feature maps are JSON only; no generator or schema validator.
- No parallel workers or evaluation suite yet.
- Nothing is pushed or merged.