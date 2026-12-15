import argparse
import subprocess
import sys
from concurrent.futures.thread import ThreadPoolExecutor


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("commands")
    a = ap.parse_args()

    cmds = [c for c in open(a.commands).read().splitlines() if c.strip()]

    def run(cmd):
        p = subprocess.run(
            ["bash", "-o", "pipefail", "-c", cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True
        )

        return cmd, p.returncode, p.stderr[-2000:]

    failed = 0

    with ThreadPoolExecutor(a.jobs) as pool:
        for cmd, code, err in pool.map(run, cmds):
            if code:
                failed += 1
                print(f"FAILED ({code}): {cmd[:300]}\n{err}", file=sys.stderr)

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()