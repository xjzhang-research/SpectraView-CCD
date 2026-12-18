from pathlib import Path
import numpy as np
import pandas as pd
from data_model import Spectrum

def table(path,axis=False):
    if Path(path).suffix.lower()=='.xlsx':
        from python_calamine import CalamineWorkbook
        with CalamineWorkbook.from_path(str(path)) as book:
            sheet=book.get_sheet_by_index(0)
            if sheet.width*sheet.height>45000000:
                raise ValueError('请选择单个实验文件')
            return pd.DataFrame(sheet.to_python(skip_empty_area=False)).replace('',np.nan)
    return pd.read_csv(path,header=None,encoding='utf-8-sig',skip_blank_lines=False,
                       low_memory=False,float_precision='round_trip',usecols=[0] if axis else None)

def channel_header(row):
    v=pd.to_numeric(row,errors='coerce').to_numpy(float)
    return np.array_equal(v,np.arange(len(v)))

def read(path,mode='Auto',axis='',dt=.5,start=.5,header='Auto'):
    f=table(path)
    label=str(f.iat[0,0]).strip().lower()
    if mode=='Auto':
        mode='Wide' if label.startswith(('wave','波长','lambda','λ','nm')) or pd.isna(f.iat[0,0]) else 'CCD'
    if mode=='Wide':
        names=f.iloc[0,1:].astype(str).str.strip().str.lower()
        mask=~names.isin(['bare_si','dark','baresi','bare si'])
        times=names[mask].str.replace(r'(?<=\d)\s*s$','',regex=True).to_numpy(float)
        wave=f.iloc[1:,0].to_numpy(float)
        data=f.iloc[1:,1:].loc[:,mask].to_numpy(float)
    else:
        if not axis:
            raise ValueError('原始 CCD 需要选择波长文件（首列为波长），或手动指定 Wide 格式')
        if pd.isna(f.iat[0,-1]) and f.iloc[:,-1].isna().all():
            f=f.iloc[:,:-1]
        has=header=='Yes' or (header=='Auto' and channel_header(f.iloc[0]))
        data=f.iloc[int(has):].to_numpy(float).T
        if Path(axis).suffix.lower()=='.csv':
            first=pd.read_csv(axis,header=None,nrows=1).iloc[0].dropna()
            if len(first)>1 and channel_header(first):
                raise ValueError('选作波长的文件是原始 CCD 通道表。请点 Auto axis 使用 XLSX 子目录下的同名工作簿，或选择首列为 Wavelength 的文件。')
        col=table(axis,True).iloc[:,0]
        if str(col.iloc[0]).strip().lower().startswith(('wave','波长','lambda','λ','nm')):
            col=col.iloc[1:]
        wave=col.to_numpy(float)
        if len(wave)!=len(data):
            raise ValueError(f'波长文件 {len(wave)} 行，CCD {len(data)} 通道')
        times=start+np.arange(data.shape[1])*dt
    if len(wave)>1 and np.all(np.diff(wave)<0):
        wave,data=wave[::-1],data[::-1]
    if len(times)>1 and np.all(np.diff(times)<0):
        times,data=times[::-1],data[:,::-1]
    return Spectrum(str(path),wave,times,np.ascontiguousarray(data))

