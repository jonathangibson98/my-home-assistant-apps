#!/usr/bin/env python3
"""Cut a new add-on version when a merge changed an add-on but did not bump its version.

Runs after every push to main. For each add-on folder (a folder with a config.yaml that has a slug):
  * only docs changed (*.md)            -> nothing, no release
  * code changed and `version` changed  -> nothing, you already bumped it
  * code changed, same `version`        -> patch version bump + a CHANGELOG line, pushed to main
Prints `bumped=<slug,slug>` for the workflow, which then starts the image build.
"""
import datetime
import os
import re
import subprocess
import sys


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout


def show(rev, path):
    r = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


VER = re.compile(r'^(version:\s*)(["\']?)(\d+)\.(\d+)(?:\.(\d+))?\2\s*$', re.M)


def version_of(text):
    m = VER.search(text or "")
    return None if not m else (m.group(3), m.group(4), m.group(5) or "0")


def main():
    before = os.environ.get("BEFORE", "").strip()
    if not before or set(before) == {"0"}:
        before = "HEAD~1"
    try:
        changed = git("diff", "--name-only", before, "HEAD").split()
        subjects = [s for s in git("log", "--format=%s", f"{before}..HEAD").splitlines() if s][:5]
    except subprocess.CalledProcessError:
        print("bumped=")
        return
    bumped = []
    for cfg in sorted(p for p in git("ls-files").split() if p.count("/") == 1 and p.endswith("/config.yaml")):
        folder = cfg.rsplit("/", 1)[0]
        text = open(cfg, encoding="utf-8").read()
        if not re.search(r"^slug:", text, re.M):
            continue
        code = [f for f in changed if f.startswith(folder + "/") and not f.endswith(".md")]
        if not code:
            continue
        old = version_of(show(before, cfg))
        now = version_of(text)
        if now is None or old != now:   # new add-on, or the version was already changed by hand
            continue
        new = f"{now[0]}.{now[1]}.{int(now[2]) + 1}"
        text = VER.sub(lambda m: f'{m.group(1)}{m.group(2)}{new}{m.group(2)}', text, count=1)
        open(cfg, "w", encoding="utf-8").write(text)
        log = f"{folder}/CHANGELOG.md"
        if os.path.exists(log):
            lines = [f"- {re.sub(r'[\r\n]+', ' ', s)}" for s in subjects] or ["- Updated files."]
            entry = f"## {new} - {datetime.date.today().isoformat()}\n\n" + "\n".join(lines) + "\n\n"
            body = open(log, encoding="utf-8").read()
            m = re.search(r"^## ", body, re.M)
            body = body[:m.start()] + entry + body[m.start():] if m else body.rstrip("\n") + "\n\n" + entry
            open(log, "w", encoding="utf-8").write(body)
        slug = (re.search(r"^slug:\s*[\"']?([\w-]+)", text, re.M) or [None, folder])[1]
        bumped.append((slug, new, folder))
        print(f"{folder}: {'.'.join(now)} -> {new}", file=sys.stderr)
    if bumped:
        git("add", "-A")
        msg = "chore(release): " + ", ".join(f"{s} {v}" for s, v, _ in bumped) + " [automatic]"
        git("-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", msg)
    print("bumped=" + ",".join(s for s, _, _ in bumped))


main()
