"""Sample simultaneous RSS for one job's process tree and, where available, macOS memory pressure.

RSS sums count shared pages in each process: a conservative job-memory proxy,
not exclusive physical footprint. This watchdog never targets unrelated PIDs.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import time


def sample(root):
    raw=subprocess.check_output(['ps','-axo','pid=,ppid=,rss='],text=True)
    all_rows={}
    for line in raw.splitlines():
        pid,ppid,rss=map(int,line.split());all_rows[pid]=(ppid,rss*1024)
    selected={root}
    while True:
        more={pid for pid,(ppid,_) in all_rows.items() if ppid in selected}
        if more<=selected:break
        selected|=more
    rss={str(pid):all_rows[pid][1] for pid in selected if pid in all_rows}
    def probe(args):
        # memory_pressure and vm_stat are macOS tools; on Linux (DANA) they are recorded as unavailable.
        try:
            p=subprocess.run(args,capture_output=True,text=True)
        except FileNotFoundError:
            return None
        return p.stdout.strip() if p.returncode==0 else None
    pressure=probe(['sysctl','-n','kern.memorystatus_vm_pressure_level'])
    return dict(time_unix=time.time(),root_alive=root in all_rows,
        process_rss_bytes=rss,simultaneous_tree_rss_bytes=sum(rss.values()),
        pressure_level=int(pressure) if pressure else None,
        pressure_query=probe(['memory_pressure','-Q']),
        swap_usage=probe(['sysctl','-n','vm.swapusage']),vm_stat=probe(['vm_stat']))


def watch(root,out,ceiling,interval):
    out=Path(out);stop=out/'memory-monitor.stop'
    peak=0;samples=0;levels=set();violation=False
    with (out/'memory-samples.jsonl').open('w') as f:
        while not stop.exists():
            row=sample(root);f.write(json.dumps(row)+'\n');f.flush();samples+=1
            peak=max(peak,row['simultaneous_tree_rss_bytes']);levels.add(row['pressure_level'])
            if not row['root_alive']:break
            if row['simultaneous_tree_rss_bytes']>ceiling:
                violation=True
                (out/'memory-limit-exceeded.json').write_text(json.dumps(row,indent=2))
                # Tell the runner to stop its own worker pool and fail the run.
                os.kill(root,signal.SIGUSR1)
                break
            time.sleep(interval)
    (out/'memory-summary.json').write_text(json.dumps(dict(samples=samples,
        peak_simultaneous_tree_rss_bytes=peak,configured_ceiling_bytes=ceiling,
        ceiling_exceeded=violation,pressure_levels=sorted(v for v in levels if v is not None),
        measurement='Sampled simultaneous sum of process RSS for runner and descendants, including monitor; shared resident pages can be counted more than once. Not sum of separate lifetime peaks.',
        interval_seconds=interval),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pid',type=int,required=True)
    p.add_argument('--out',required=True);p.add_argument('--ceiling',type=int,required=True)
    p.add_argument('--interval',type=float,default=2)
    a=p.parse_args();watch(a.pid,a.out,a.ceiling,a.interval)
