"""Bounded worker-local Parquet buffers; only committed part metadata crosses IPC."""
from collections import defaultdict
from pathlib import Path
from .data import write_parquet, sha


class PartSink:
    def __init__(self, out, job, buffer_rows=65536):
        if buffer_rows<1:raise ValueError('Positive buffer row count required')
        self.out=Path(out);self.job=job;self.limit=buffer_rows
        self.buffers=defaultdict(list);self.parts=[];self.counts=defaultdict(int)
        self.sequences=defaultdict(int);self.pending=0;self.peak_buffered_rows=0

    def append(self,table,row):
        self.buffers[table].append(row);self.pending+=1
        self.peak_buffered_rows=max(self.peak_buffered_rows,self.pending)
        if self.pending>=self.limit:
            self.flush(max(self.buffers,key=lambda k:len(self.buffers[k])))

    def flush(self,table):
        rows=self.buffers[table]
        if not rows:return
        folder=self.out/table;folder.mkdir(exist_ok=True)
        p=folder/f'part-{self.job:05d}-{self.sequences[table]:05d}.parquet'
        temp=p.with_suffix('.pending')
        write_parquet(temp,rows);temp.replace(p)
        self.parts.append(dict(table=table,path=str(p.relative_to(self.out)),rows=len(rows),
                               bytes=p.stat().st_size,sha256=sha(p)))
        self.counts[table]+=len(rows);self.sequences[table]+=1
        self.pending-=len(rows);self.buffers[table]=[]

    def close(self):
        for name in sorted(self.buffers):self.flush(name)
        return dict(parts=self.parts,rows=dict(self.counts),peak_buffered_rows=self.peak_buffered_rows)
