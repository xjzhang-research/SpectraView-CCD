from pathlib import Path
from datetime import datetime
import numpy as np
from data_model import edges

def save(folder,kind,ext,size,records,series,label,cmap,owners=None):
    path=Path(folder)/datetime.now().strftime('Spectrum_%Y%m%d_%H%M%S_%f')
    path.mkdir()
    if ext=='csv':
        if kind in (1,2):
            import pandas as pd
            for i,(x,y,name) in enumerate(series):
                owner=owners[i] if owners is not None else i//(len(series)//len(records))
                pd.DataFrame({'Wavelength (nm)' if kind==1 else 'Time (s)':x,label+' '+name:y}).to_csv(path/f'{i+1:03d}_{Path(records[owner][0].path).stem}.csv',index=False,encoding='utf-8-sig')
        else:
            for i,(d,z,_,view,ref) in enumerate(records,1):
                w,t,x=d.arrays
                if kind==0:x=z
                if kind==4:
                    (a,b),(l,h)=view
                    u=(w>=l)&(w<=h);v=(t>=a)&(t<=b)
                    if not u.any() or not v.any():raise ValueError('当前范围无采样点')
                    w,t,x=w[u],t[v],x[np.ix_(u,v)]
                np.savetxt(path/f'{i}_{Path(d.path).stem}.csv',np.c_[w,x],delimiter=',',fmt='%.17g',comments='',header='Wavelength,'+','.join(map(str,t)))
    else:
        from matplotlib.figure import Figure
        import matplotlib as mpl
        W,H,dpi=map(int,size)
        if min(W,H,dpi)<=0 or W*H>100000000:raise ValueError('检查图像尺寸和 DPI')
        fig=Figure(figsize=(W/dpi,H/dpi),dpi=dpi,layout='constrained')
        if kind:
            ax=fig.subplots()
            for x,y,name in series:ax.plot(x,y,label=name,lw=1)
            ax.set(xlabel='Wavelength (nm)' if kind==1 else 'Time (s)',ylabel=label)
            if len(records)==1:ax.set_title(Path(records[0][0].path).stem,fontsize=10)
            ax.legend(fontsize=7)
        else:
            for ax,(d,z,(lo,hi),view,ref) in zip(fig.subplots(1,len(records),squeeze=False)[0],records):
                im=ax.pcolormesh(edges(d.time),edges(d.wavelength),z,cmap=mpl.colormaps[cmap].with_extremes(bad='white'),vmin=lo,vmax=hi,rasterized=True)
                ax.set(xlabel='Time (s)',ylabel='Wavelength (nm)',xlim=view[0],ylim=view[1])
                ax.set_title(Path(d.path).stem+(f' / ref {ref:g}s' if 'ref' in label else ''),fontsize=8)
                fig.colorbar(im,ax=ax,label=label)
        fig.savefig(path/('Spectrum.'+ext),dpi=dpi)
    return str(path)



def _wide_xlsx(path,headers,values):
    """Stream numeric cells with round-trip decimal literals; missing cells stay blank."""
    from io import BytesIO
    from zipfile import ZipFile, ZIP_DEFLATED
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    book=Workbook()
    book.active.title='Spectra'
    template=BytesIO()
    book.save(template)
    sheet='xl/worksheets/sheet1.xml'
    columns=[get_column_letter(i+1) for i in range(len(headers))]
    with ZipFile(template) as source,ZipFile(path,'x',compression=ZIP_DEFLATED,compresslevel=3) as dest:
        for key in source.namelist():
            if key!=sheet:
                dest.writestr(key,source.read(key))
        with dest.open(sheet,'w',force_zip64=True) as stream:
            stream.write(b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">')
            for col,label in zip(columns,headers):
                stream.write(f'<c r="{col}1" t="inlineStr"><is><t>{label}</t></is></c>'.encode())
            stream.write(b'</row>')
            for i,row in enumerate(values,2):
                cells=''.join(f'<c r="{col}{i}"><v>{float(v)!r}</v></c>'
                              for col,v in zip(columns,row) if v==v)
                stream.write(f'<row r="{i}">{cells}</row>'.encode())
            stream.write(b'</sheetData></worksheet>')


def selected_spectra(folder,records,ext='csv',normalized=False,window=None):
    """One independent wide table per experiment; records reference loaded arrays."""
    import pandas as pd
    jobs=[]
    for d,norm,indices in records:
        if not len(indices):
            continue
        w=d.wavelength
        lo,hi=(0,len(w)) if window is None else (w.searchsorted(window[0]),w.searchsorted(window[1],side='right'))
        if hi<=lo:
            raise ValueError(f'No visible wavelength channels in {Path(d.path).name}')
        if ext=='xlsx' and (len(indices)>16383 or hi-lo>1048575):
            raise ValueError('Excel sheet limit exceeded. Choose CSV.')
        jobs.append((d,norm,indices,lo,hi))
    if not jobs:
        raise ValueError('Select spectra and click Apply curves first.')
    path=Path(folder)/datetime.now().strftime('Selected_%Y%m%d_%H%M%S_%f')
    path.mkdir()
    for i,(d,norm,indices,lo,hi) in enumerate(jobs,1):
        name='Normalized' if normalized else 'Raw'
        target=path/f'{i:03d}_{Path(d.path).stem}_{name}.{ext}'
        headers=['Wavelength']+[f'{float(t)} s' for t in d.time[indices]]
        z=norm if normalized else d.intensity
        values=np.column_stack((d.wavelength[lo:hi],z[lo:hi,indices]))
        if ext=='xlsx':
            _wide_xlsx(target,headers,values)
        else:
            pd.DataFrame(values,columns=headers).to_csv(target,index=False,mode='x',encoding='utf-8',float_format='%.17g')
    return str(path)

