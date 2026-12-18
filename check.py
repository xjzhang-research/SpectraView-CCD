import os,sys,tempfile,time,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
os.environ['QT_QPA_PLATFORM']='offscreen'
from main_window import *
from data_loader import read
from PySide6.QtTest import QTest
import pandas as pd,psutil

def make(w,t):
    return 200+100*np.cos(w[:,None]/20+t[None,:]/7)+np.exp(-((w[:,None]-550)/18)**2)*t[None,:]
def frame(w,t,x):
    return pd.DataFrame(x,index=pd.Index(w,name='Wavelength'),columns=t)
def samples():
    p=ROOT/'synthetic'
    p.mkdir(exist_ok=True)
    w=np.arange(400.,701.)
    t=np.arange(.5,151,.5)
    x=make(w,t)
    x[0,0]=0;x[5,5]=np.nan
    if not (p/'A.csv').exists():
        frame(w,t,x).to_csv(p/'A.csv')
        w2=np.linspace(0,1,266)**1.2*330+380
        frame(w2,t[:170],make(w2,t[:170])).to_excel(p/'B.xlsx')
        raw=p/'raw'
        raw.mkdir(exist_ok=True)
        pd.DataFrame(x.T).to_csv(raw/'CCD.csv',index=False)
        pd.DataFrame({'Wavelength':w}).to_csv(raw/'axis.csv',index=False)
    d=read(p/'A.csv')
    np.testing.assert_equal(d.intensity,x)
    r=read(p/'raw/CCD.csv',axis=p/'raw/axis.csv')
    np.testing.assert_equal(r.intensity,x)
    b=read(p/'B.xlsx')
    np.testing.assert_allclose(b.intensity,make(b.wavelength,b.time))
    assert b.intensity.shape==(266,170) and nearest(w,549.7)==150
    with np.errstate(all='ignore'):
        for k,v in enumerate([x/x[:,0,None],(x-x[:,0,None])/x[:,0,None],x/np.nanmax(x),x/np.nanmax(x,axis=0)]):
            v[~np.isfinite(v)]=np.nan
            np.testing.assert_allclose(normalize(d,k,.5),v,atol=1e-12)
    np.testing.assert_equal(d.intensity,x)
    return p

def wait(fn):
    start=time.perf_counter()
    while not fn():
        app.processEvents()
        time.sleep(.003)
        assert time.perf_counter()-start<90
    app.processEvents()

p=samples()
print('formats and math ok')
app=Q.QApplication([])
errors=[]
sys.excepthook=lambda *a:(errors.append(str(a[1])),sys.__excepthook__(*a))
Q.QMessageBox.warning=lambda *a:errors.append(a[-1])
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    c=Cache(root)
    f=root/'data.csv'
    shutil.copy(p/'A.csv',f)
    d=c.get(f)
    c.mem.clear()
    np.testing.assert_equal(c.get(f).intensity,d.intensity)
    assert c.hit=='NPZ'
    f.write_text('Wavelength,1,2\n500,3,4\n')
    assert c.get(f).intensity[0,0]==3 and c.hit=='Source'
    win=Window()
    win.cache=c
    win.show()
    wait(lambda:win.list.count()==2 or errors)
    win.list.item(0).setSelected(True)
    wait(lambda:win.ds or errors)
    assert not errors,errors
    plot=win.maps[0][0]
    pos=plot.mapFromScene(plot.getViewBox().mapViewToScene(C.QPointF(50,550)))
    QTest.mouseClick(plot.viewport(),C.Qt.LeftButton,C.Qt.NoModifier,pos)
    app.processEvents()
    i=nearest(d.wavelength,float(win.wave.text()))
    j=nearest(d.time,float(win.time.text()))
    assert abs(i-150)<3 and abs(j-99)<2,(i,j)
    np.testing.assert_equal(win.trace.series[0][1],d.intensity[i])
    np.testing.assert_equal(win.spec.series[0][1],d.intensity[:,j])
    win.slider.setValue(30)
    assert plot.v.value()==d.time[30]
    win.low.setText('0');win.high.setText('500');win.manual()
    win.list.item(1).setSelected(True)
    wait(lambda:len(win.ds)==2 or errors)
    assert not errors,errors
    assert win.maps[0][1].limits==(0,500)
    win.tabs.setCurrentIndex(1)
    app.processEvents()
    print('GUI click, slider and comparison ok')
    for ext in ['png','pdf','csv']:
        export_utils.save(tmp,0,ext,[900,600,100],[(d,d.intensity,(0,500),[[1,100],[400,700]],0)],[],'Raw','viridis')
    print('export ok')
    w=np.linspace(380,800,2048);t=np.arange(1,3001)*.5
    frame(w,t,make(w,t)).to_csv(f,float_format='%.17g')
    import gc
    gc.collect()
    proc=psutil.Process()
    rss=lambda:round(proc.memory_info().rss/2**20,1)
    print('before MiB',rss())
    clock=time.perf_counter
    start=clock()
    timer=C.QTimer();ticks=[]
    timer.timeout.connect(lambda:ticks.append(clock()))
    timer.start(20)
    win.folders=[root];win.refresh()
    wait(lambda:win.list.count()==1)
    win.list.item(0).setSelected(True)
    win.load()
    wait(lambda:win.ds and win.ds[0][0].intensity.shape==(2048,3000) or errors)
    assert not errors,errors
    print('cold GUI s',clock()-start,'ticks',len(ticks),'max gap',max(np.diff(ticks)),'rss',rss())
    assert len(ticks)>2
    c.mem.clear()
    start=clock()
    a=c.get(f)
    print('NPZ s',clock()-start,c.hit)
    assert c.hit=='NPZ'
    start=clock()
    win.load()
    wait(lambda:win.valid or errors)
    print('RAM switch s',clock()-start)
    other=root/'other.csv'
    shutil.copy(f,other)
    c.get(other,mode='Auto')
    win.files[str(other)]=(other.stat().st_mtime,other.stat().st_size)
    win.populate()
    start=clock()
    QTest.mouseClick(win.list.viewport(),C.Qt.LeftButton,C.Qt.NoModifier,win.list.visualItemRect(win.list.item(1)).center())
    print('switch selection', [Path(s).name for s in win.selected()])
    win.load()
    wait(lambda:win.valid or errors)
    assert Path(win.ds[0][0].path)==other,win.ds[0][0].path
    print('second experiment switch s',clock()-start,win.ds[0][5])
    assert not errors,errors
    widget=win.maps[1][0]
    start=clock()
    widget.paint_data();widget.grab()
    print('paint ms',(clock()-start)*1000,'size',widget.width(),widget.height(),'rss',rss())
    print('peak',proc.memory_info().peak_wset/2**20)
    win.list.item(0).setSelected(True)
    win.load()
    win.list.clearSelection()
    win.list.item(1).setSelected(True)
    win.load()
    wait(lambda:win.valid or errors)
    assert len(win.ds)==1 and Path(win.ds[0][0].path)==other
    print('rapid selection ok')
    win.close()
    assert not errors,errors
print('PASS')
