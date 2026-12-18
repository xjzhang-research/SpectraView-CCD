import hashlib,json,tempfile,os
from pathlib import Path
from collections import OrderedDict
import numpy as np
from data_model import Spectrum
from data_loader import read

def stamp(p):
    p=Path(p).resolve()
    st=p.stat()
    return [str(p),st.st_mtime_ns,st.st_size]

class Cache:
    # Only used by the serial worker.
    def __init__(self,root=None):
        self.root=Path(root or Path(__file__).resolve().parent/'.cache')/'SpectrumViewer'/'cache'
        self.root.mkdir(parents=True,exist_ok=True)
        self.mem=OrderedDict()
        self.limit=512
        self.hit=''

    def clear(self):
        self.mem.clear()
        for p in self.root.glob('sv-*.npz'):
            p.unlink()

    def trim(self):
        while self.mem and sum(x.nbytes for d in self.mem.values() for x in d.arrays)>self.limit*1048576:
            self.mem.popitem(last=False)

    def get(self,path,**cfg):
        cfg={'mode':'Auto','axis':'','dt':.5,'start':.5,'header':'Auto',**cfg}
        if cfg['axis']:cfg['axis']=str(cfg['axis'])
        def signature():
            return json.dumps([3,stamp(path),cfg,stamp(cfg['axis']) if cfg.get('axis') else None],sort_keys=True)
        meta=signature()
        key=hashlib.sha256(meta.encode()).hexdigest()
        target=self.root/f'sv-{key}.npz'
        d=self.mem.pop(key,None)
        self.hit='RAM'
        if d is None and target.exists():
            try:
                with np.load(target,allow_pickle=False) as a:
                    if str(a['meta'])==meta:
                        d=Spectrum(str(path),a['wavelength'],a['time'],a['intensity'])
                        self.hit='NPZ'
            except Exception:
                d=None
        if d is None:
            d=read(path,**cfg)
            self.hit='Source'
            if signature()!=meta:
                raise ValueError('读取期间文件改变，请刷新')
            try:
                with tempfile.NamedTemporaryFile(dir=self.root,delete=False) as f:
                    np.savez(f,meta=meta,wavelength=d.wavelength,time=d.time,intensity=d.intensity)
                os.replace(f.name,target)
            except OSError:
                self.hit='RAM only'
        self.mem[key]=d
        self.trim()
        return d

