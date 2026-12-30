"""The same counter with three paint strategies. Try n then q, each with Enter."""

import sys
import time


def main(mode):
    if mode not in ("efficient", "wasteful", "delayed"):
        raise SystemExit(2)
    jobs = 7
    print("Jobs: 7", end="", flush=True)
    for line in sys.stdin:
        if line.strip() == "q":
            break
        if line.strip() == "n":
            jobs += 1
            prefix = "\x1b[1;7H" if mode != "wasteful" else "\x1b[2J\x1b[HJobs: "
            print(prefix + str(jobs), end="", flush=True)
            if mode == "delayed":
                time.sleep(0.060)
                print(f"\x1b[2J\x1b[HJobs: {jobs}", end="", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
