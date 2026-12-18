from dataclasses import dataclass
import numpy as np

def nearest(axis, value):
    return int(np.argmin(np.abs(axis-value)))

def edges(x):
    if len(x)==1:
        return np.array([x[0]-.25,x[0]+.25])
    mid=(x[1:]+x[:-1])/2
    return np.r_[2*x[0]-mid[0],mid,2*x[-1]-mid[-1]]

@dataclass(frozen=True)
class Spectrum:
    path: str
    wavelength: np.ndarray
    time: np.ndarray
    intensity: np.ndarray  # [channel, frame]

    def __post_init__(self):
        if self.intensity.shape!=(len(self.wavelength),len(self.time)):
            raise ValueError('波长、时间与光强矩阵尺寸不匹配')
        for x in (self.wavelength,self.time):
            if not len(x) or not np.isfinite(x).all() or not (np.diff(x)>0).all():
                raise ValueError('轴为空、存在缺失、重复或未按顺序排列')
        if np.isinf(self.intensity).any() or np.isnan(self.intensity).all():
            raise ValueError('光强全部缺失或包含无穷值')
        for x in self.arrays:
            x.flags.writeable=False

    @property
    def arrays(self):
        return self.wavelength,self.time,self.intensity

    def point(self,t,w):
        j=nearest(self.time,t)
        i=nearest(self.wavelength,w)
        return self.time[j],self.wavelength[i],self.intensity[i,j]

