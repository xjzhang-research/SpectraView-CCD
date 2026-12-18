"""Run from spectrum_viewer: python check_multi.py (offscreen)."""
import os,sys,time,tempfile
from pathlib import Path
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM']='offscreen'
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from main_window import Window, Q, C, bounds, export_utils
from PySide6.QtTest import QTest
from data_model import Spectrum
from data_loader import read
from time_selection import parse_times,match

import numpy as np
import pandas as pd
from openpyxl import load_workbook

app=Q.QApplication([])
errors=[]
sys.excepthook=lambda *args:(errors.append(args[1]),sys.__excepthook__(*args))
Q.QMessageBox.warning=lambda *args:errors.append(RuntimeError(args[-1]))
win=Window()
win.show()
def wait(fn):
    start=time.perf_counter()
    while not fn():
        app.processEvents()
        time.sleep(.003)
        if errors:raise errors[0]
        assert time.perf_counter()-start<20
    app.processEvents()
app.processEvents()
win.timer.stop()
w=np.linspace(385.11,851.123,2048)
t=np.arange(.5,801,.5)
x=1000.2+np.sin(w[:,None]/23)*t[None,:]
x[3,2]=np.nan
raw=x.copy()
d=Spectrum('synthetic.csv',w,t,x)
y=x/np.nanmax(x)
win.display([(d,y,bounds(x),bounds(y),.5,'synthetic',1,1)])
app.processEvents()
plot=win.maps[0][0]
cases={'550':[550],'100, 200, 300':[100,200,300],'100:500:20':list(range(100,501,20)),
       '100, 200:300:10, 550':[100,*range(200,301,10),550],'0.5:100:0.5':list(np.arange(.5,100.5,.5))}
def apply(text,n):
    win.time.setText(text)
    win.curves()
    wait(lambda:len(win.spec.series)==n)
with tempfile.TemporaryDirectory() as tmp,patch.object(win.cache,'get',side_effect=AssertionError('cache read')),patch.object(plot,'paint_data',side_effect=AssertionError('repaint')):
    for text,times in cases.items():
        tic=time.perf_counter()
        apply(text,len(times))
        win.spec.grab()
        print(text,len(times),'curves, ms',round((time.perf_counter()-tic)*1000))
        ids=np.searchsorted(t,times)
        np.testing.assert_array_equal(win.chosen[0],ids)
        for group in win.maps:
            np.testing.assert_array_equal(group[0].selected_times,times)
            assert len(group[0].markers.parts)==(len(times) if len(times)>1 else 0)
        for i,(xx,yy,name) in enumerate(win.spec.series):
            np.testing.assert_array_equal(xx,w)
            np.testing.assert_array_equal(yy,x[:,ids[i]])
            assert name.endswith(f'{float(times[i])} s')
            if len(times)<=12:
                assert win.spec.legend.items[i][1].text.endswith(f'{float(times[i])} s')
                color=win.spec.lines[i].opts['pen'].color()
            else:
                assert win.spec.time_bar.isVisible()
                color=win.spec.batch.parts[i][0].color()
            assert color==plot.time_colors[i]==win.maps[1][0].time_colors[i]
        path=Path(export_utils.selected_spectra(tmp,[(d,y,ids)]))
        frame=pd.read_csv(next(path.glob('*.csv')),dtype=str).astype(float)
        np.testing.assert_equal(frame.to_numpy(),np.column_stack((w,x[:,ids])))
        excel=Path(export_utils.selected_spectra(tmp,[(d,y,ids)],'xlsx'))
        loaded=read(next(excel.glob('*.xlsx')))
        np.testing.assert_array_equal(loaded.time,t[ids])
        np.testing.assert_allclose(loaded.intensity,x[:,ids],rtol=1e-14,equal_nan=True)
    apply('550.2, 550.0, 550.25, 550.2, 9999',1)
    assert 'outside' in win.status.text() and win.chosen[0].tolist()==[1099]
    apply('100,200,300',3)
    with patch.object(Q.QDialog,'exec',return_value=1),patch.object(Q.QFileDialog,'getExistingDirectory',return_value=tmp):
        win.export()
        wait(lambda:win.jobs['export'].done() and 'Selected_' in win.status.text())
        assert next(Path(win.status.text()).glob('*_Raw.csv')).exists()
    win.hidden.add((0,399))
    win.curves()
    assert len(win.spec.series)==2
    win.normline.setChecked(True)
    np.testing.assert_equal(win.spec.series[0][1],y[:,199])
    win.sx.setText('450,600')
    win.sy.setText('0,1')
    win.spectrum_axes()
    np.testing.assert_allclose(win.spec.viewRange(),[[450,600],[0,1]])
    for ext in ['csv','xlsx']:
        path=Path(export_utils.selected_spectra(tmp,[(d,y,win.chosen[0])],ext))
        file=next(path.glob('*.'+ext))
        headers=pd.read_csv(file,nrows=0) if ext=='csv' else pd.read_excel(file,nrows=0)
        assert list(headers)==['Wavelength','100.0 s','200.0 s','300.0 s']
        if ext=='xlsx':
            book=load_workbook(file,read_only=True)
            rows=book.active.values
            assert tuple(next(rows))==('Wavelength','100.0 s','200.0 s','300.0 s')
            np.testing.assert_equal(np.array(list(rows)),np.column_stack((w,x[:,[199,399,599]])))
            book.close()
        again=read(file)
        np.testing.assert_allclose(again.intensity,x[:,[199,399,599]],rtol=1e-14)
        print(ext,'round trip + wide headers OK')
    out=Path(export_utils.selected_spectra(tmp,[(d,y,win.chosen[0])],'csv',True,win.spec.viewRange()[0]))
    np.testing.assert_equal(pd.read_csv(next(out.glob('*.csv')),dtype=str).astype(float).to_numpy()[:,1:],y[(w>=450)&(w<=600)][:,[199,399,599]])
    def click(v,ctrl=False):
        pos=plot.mapFromScene(plot.getViewBox().mapViewToScene(C.QPointF(v,550)))
        QTest.mouseClick(plot.viewport(),C.Qt.LeftButton,C.Qt.ControlModifier if ctrl else C.Qt.NoModifier,pos)
        app.processEvents()
    click(250)
    assert len(win.chosen[0])==1
    click(620,True)
    assert len(win.chosen[0])==2
    np.testing.assert_equal(parse_times(win.time.text()),t[win.chosen[0]])
    click(620,True)
    assert len(win.chosen[0])==1
    win.clear_times()
    assert not win.spec.series and not plot.v.isVisible() and not plot.markers.parts
    np.testing.assert_equal(raw,x)
win.close()
assert not errors,errors
print('PASS')

