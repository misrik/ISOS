"""Справжні скріншоти: команди виконуються в новому вікні macOS Terminal, вікно знімається screencapture."""
import os
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).parent


def osa(script: str) -> str:
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True).stdout.strip()


def shot(name: str, commands: list[str], cwd: str, cols: int = 150, rows: int = 40, out_dir: Path | None = None,
         title: str = "zsh", timeout: int = 900, pre: list[str] | None = None) -> Path:
    out_dir = out_dir or HERE / "png"
    out_dir.mkdir(exist_ok=True)
    work = HERE / "run" / name
    work.mkdir(parents=True, exist_ok=True)
    flag = work / "done"
    flag.unlink(missing_ok=True)
    lines = ["#!/bin/zsh", f"printf '\\e[8;{rows};{cols}t'", f"printf '\\e]0;{title}\\a'", f"cd {cwd}", "clear", "printf '\\e[?25l'",
             # той самий PROMPT, що в інтерактивному zsh користувача (~/.zshrc)
             "PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)",
             'p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }'] + list(pre or [])
    for c in commands:
        lines.append("p " + "'" + c.replace("'", "'\\''") + "'")
    # після команд – звичайний інтерактивний zsh з порожнім рядком запрошення (як після ручного запуску)
    lines += [f"echo $$ > {flag}", "export SHELL_SESSIONS_DISABLE=1", "printf '\\e[?25h'", "exec zsh -i"]
    script = work / "lab.command"            # .command Terminal виконує завжди
    script.write_text("\n".join(lines) + "\n")
    os.chmod(script, 0o755)
    subprocess.run(["open", "-a", "Terminal", str(script)], check=True)
    time.sleep(2.5)
    wid = osa('tell application "Terminal" to id of front window')
    t0 = time.time()
    while not flag.exists() and time.time() - t0 < timeout:
        time.sleep(1)
    time.sleep(4)          # Terminal may redraw late when the CPU is busy
    png = out_dir / f"{name}.png"
    subprocess.run(["screencapture", "-x", "-o", f"-l{wid}", str(png)], check=True)
    try:
        pid = flag.read_text().strip()
        subprocess.run(["kill", "-HUP", pid], capture_output=True)
    except Exception:
        pass
    time.sleep(1)
    osa(f'tell application "Terminal" to close (every window whose id is {wid})')
    print(f"{name}: {png}", flush=True)
    return png
