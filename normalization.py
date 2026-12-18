import numpy as np
from data_model import nearest
METHODS=['I / I(ref)','ΔI / I(ref)','I / global max','I / frame max']

def normalize(d,method,reference):
    x=d.intensity
    if method<2:
        j=nearest(d.time,reference)
        den=x[:,j:j+1]
    elif method==2:
        den=np.nanmax(x)
    else:
        den=np.fmax.reduce(x,axis=0)
    with np.errstate(all='ignore'):
        y=np.divide(x,den,out=np.full_like(x,np.nan),where=den!=0)
        if method==1:
            y-=1
        y[~np.isfinite(y)]=np.nan
    return y

