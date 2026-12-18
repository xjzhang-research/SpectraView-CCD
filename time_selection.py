"""Requested seconds and actual frame indices. No intensity interpolation."""
import re
from decimal import Decimal, InvalidOperation
import numpy as np


def parse_times(text):
    text=text.strip().replace('，',',').replace('：',':')
    if not text:
        return np.empty(0)
    values=[]
    try:
        for token in re.sub(r'\s*:\s*',':',text).replace(',',' ').split():
            fields=[Decimal(x) for x in token.split(':')]
            if not all(np.isfinite(float(x)) and abs(x.as_tuple().exponent)<1000 for x in fields):
                raise ValueError('Time must be finite')
            if len(fields)==1:
                values.append(float(fields[0]))
            elif len(fields)==3:
                start,end,step=fields
                if step<=0 or start>end:
                    raise ValueError('Require start ≤ end and step > 0')
                if (end-start)/step >= 100000-len(values):
                    raise ValueError('Too many requests (maximum 100000)')
                n=int((end-start)//step)+1
                values.extend(float(start+i*step) for i in range(n))
            else:
                raise ValueError('Use seconds or start:end:step')
    except InvalidOperation:
        raise ValueError('Use 100, 200:300:10, 550.5') from None
    if not values:
        raise ValueError('Enter a time or Clear Selection')
    return np.unique(values)


def match(axis, requested):
    outside=(requested<axis[0]) | (requested>axis[-1])
    valid=requested[~outside]
    right=np.searchsorted(axis,valid).clip(0,len(axis)-1)
    left=np.maximum(right-1,0)
    indices=np.where(valid-axis[left]<=axis[right]-valid,left,right)
    return np.unique(indices),requested[outside]

