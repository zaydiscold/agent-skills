"""Stage and compare faster zsh startup without touching real profiles."""

import argparse
from pathlib import Path
import os
import statistics
import subprocess
import tempfile
import time

BREW = 'eval "$(/opt/homebrew/bin/brew shellenv)"'
PYENV = '  eval "$(pyenv init --path)"'
GATE = "[[ ! -o interactive && -n ${T3CODE_THREAD_ID:-} && -z ${T3_FULL_INIT:-} ]]"
# Match Apple Silicon brew shellenv zsh, including its leading PATH guard.
BREW_FAST = """if @gate@ && [[ -x /opt/homebrew/bin/brew ]]; then
  if [[ "$PATH:" != /opt/homebrew/bin:/opt/homebrew/sbin:* ]]; then
    export HOMEBREW_PREFIX=/opt/homebrew HOMEBREW_REPOSITORY=/opt/homebrew
    export HOMEBREW_CELLAR=/opt/homebrew/Cellar
    fpath[1,0]=/opt/homebrew/share/zsh/site-functions
    export FPATH
    export PATH="/opt/homebrew/bin:/opt/homebrew/sbin${PATH+:$PATH}"
    if [[ -n ${MANPATH:-} ]]; then
      export MANPATH="${MANPATH%"${MANPATH##*[!:]}"}"
      export MANPATH=":${MANPATH#"${MANPATH%%[!:]*}"}"
    fi
    export INFOPATH="/opt/homebrew/share/info:${INFOPATH:-}"
  fi
else
  @original@
fi""".replace("@gate@", GATE).replace("@original@", BREW)
PYENV_FAST = """  if @gate@ && [[ -x "$PYENV_ROOT/shims/python" && -x "$PYENV_ROOT/shims/python3" ]]; then
    path=("$PYENV_ROOT/shims" "${(@)path:#$PYENV_ROOT/shims}")
  else
  @original@
  fi""".replace("@gate@", GATE).replace("@original@", PYENV)
PROBE = """/usr/bin/env -0
for tool in brew pyenv python python3 git node swift; do
  whence -p "$tool" || exit 1
done"""


def stage(home, dest):
    for filename, before, after in [
        (".zshenv", BREW, BREW_FAST),
        (".zprofile", PYENV, PYENV_FAST),
    ]:
        lines = (home / filename).read_text().splitlines(keepends=True)
        if lines.count(before + "\n") != 1:
            raise ValueError(f"Expected exactly one supported line in {filename}")
        lines[lines.index(before + "\n")] = after + "\n"
        with (dest / filename).open("x") as f:
            f.writelines(lines)
        subprocess.run(["/bin/zsh", "-fn", str(dest / filename)], check=True)


def run(directory, login, cmd, **env):
    return subprocess.check_output(
        ["/bin/zsh", "-lc" if login else "-c", cmd],
        env={**os.environ, "ZDOTDIR": str(directory), **env},
        timeout=15,
    )


def snapshot(directory, login, **env):
    fields = run(directory, login, PROBE, **env).split(b"\0")
    return sorted(x for x in fields if not x.startswith((b"ZDOTDIR=", b"_=")))


def compare(home, dest, trials):
    for login in (True, False):
        args = {"T3CODE_THREAD_ID": "shell-benchmark", "T3_FULL_INIT": ""}
        for case in (
            args,
            {**args, "T3_FULL_INIT": "1"},
            {**args, "T3CODE_THREAD_ID": ""},
        ):
            if snapshot(home, login, **case) != snapshot(dest, login, **case):
                raise ValueError(
                    "Different environment or tool selection. Do not install."
                )
        times = {home: [], dest: []}
        for trial in range(trials):
            for path in [home, dest] if trial % 2 else [dest, home]:
                start = time.perf_counter()
                run(path, login, "true", **args)
                times[path].append(1000 * (time.perf_counter() - start))
        old, new = map(statistics.median, times.values())
        print(
            f"zsh {'-lc' if login else '-c'} {trials} pairs, medians {old:.2f} → {new:.2f} ms ({old / new:.2f}x)"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trials", type=int, choices=range(1, 51), default=15, metavar="1..50"
    )
    parser.add_argument(
        "--stage",
        type=Path,
        help="Keep the two candidate files in a new private directory",
    )
    args = parser.parse_args()
    home = Path(os.environ.get("ZDOTDIR") or Path.home()).resolve()
    if (home / ".zlogin").exists() or any(
        (home / name).exists()
        for name in (".zshenv.zwc", ".zprofile.zwc", ".zlogin.zwc")
    ):
        parser.error(
            "Extra login or compiled startup files require a manual comparison"
        )
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        stage(home, dest)
        compare(home, dest, args.trials)
        if args.stage:
            args.stage.mkdir(mode=0o700)
            for name in (".zshenv", ".zprofile"):
                (args.stage / name).write_bytes((dest / name).read_bytes())
