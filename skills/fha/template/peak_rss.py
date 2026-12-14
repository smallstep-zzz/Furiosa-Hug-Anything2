"""Run a command and record the peak RSS of its whole process tree (GiB).

Usage: python3 peak_rss.py --out peak.json -- <command...>
Samples every 0.5 s with `ps` (stdlib only). Writes {"peak_gib", "samples", "exit"} to --out.
It measures; it does not decide. Compare peak_gib with the memory limit yourself.
"""
import argparse, json, subprocess, sys, time


def tree_rss_kib(root):
    rows = subprocess.run(['ps', '-eo', 'pid=,ppid=,rss='], capture_output=True, text=True).stdout.split('\n')
    kids, rss = {}, {}
    for row in rows:
        parts = row.split()
        if len(parts) != 3:
            continue
        pid, ppid, kib = map(int, parts)
        kids.setdefault(ppid, []).append(pid)
        rss[pid] = kib
    total, stack = 0, [root]
    while stack:
        pid = stack.pop()
        total += rss.get(pid, 0)
        stack.extend(kids.get(pid, []))
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--interval', type=float, default=0.5)
    ap.add_argument('cmd', nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ['--'] else a.cmd
    if not cmd:
        sys.exit('peak_rss: 실행할 명령이 없습니다')
    proc = subprocess.Popen(cmd)
    peak, samples = 0, 0
    while proc.poll() is None:
        peak = max(peak, tree_rss_kib(proc.pid))
        samples += 1
        time.sleep(a.interval)
    peak = max(peak, tree_rss_kib(proc.pid))
    result = {'peak_gib': round(peak / 2**20, 2), 'samples': samples, 'exit': proc.returncode, 'cmd': cmd}
    with open(a.out, 'w') as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result))
    sys.exit(proc.returncode)


if __name__ == '__main__':
    main()
