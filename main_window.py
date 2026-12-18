from config import *
from PySide6 import QtCore as C, QtWidgets as Q
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import numpy as np
from cache_manager import Cache
from data_model import nearest
from normalization import normalize,METHODS
from plot_widgets import Map,Lines,bounds,spectrum_paths,pg
from time_selection import parse_times,match
import export_utils

def combo(items):
    c=Q.QComboBox()
    c.addItems(items)
    return c

def button(name,fn):
    b=Q.QPushButton(name)
    b.clicked.connect(lambda: fn())
    return b

def edit(value=''):
    return Q.QLineEdit(str(value))

def check(text,state=False):
    c=Q.QCheckBox(text)
    c.setChecked(state)
    return c

def numbers(field):
    a=[float(v) for v in field.text().replace('，',',').replace(',',' ').split()]
    if not a or not np.isfinite(a).all():raise ValueError('请输入有限数字，多项用逗号隔开')
    return a

def scan(folders):
    result={}
    for root in folders:
        for p in root.iterdir():
            if p.suffix.lower() in ('.xlsx','.csv') and not p.name.startswith('~$') and p.is_file():
                st=p.stat()
                result[str(p)]=(st.st_mtime,st.st_size)
    return result

class Window(Q.QMainWindow):
    ready=C.Signal(str,int,object)
    def __init__(self):
        super().__init__()
        from PySide6.QtGui import QFontDatabase,QFont
        if not QFontDatabase.families():
            import matplotlib
            QFontDatabase.addApplicationFont(str(Path(matplotlib.get_data_path())/'fonts/ttf/DejaVuSans.ttf'))
            Q.QApplication.setFont(QFont('DejaVu Sans',9))
        self.setWindowTitle('Spectrum Viewer   /   CCD')
        self.resize(1440,900)
        self.pool=ThreadPoolExecutor(1)
        self.ready.connect(self.receive,C.Qt.QueuedConnection)
        self.jobs={}
        self.ids={}
        self.cache=Cache()
        self.folders=[]
        self.files={}
        self.ds=[]
        self.maps=[]
        self.locked={}
        self.axis=''
        bar=self.addToolBar('Workspace')
        bar.setMovable(False)
        for label,fn in [('＋ Open Folder',self.folder),('Refresh',self.refresh),('Export Figure',self.figure),('Export Data',self.export),('Reset View',self.reset),('Clear Cache',self.clear_cache)]:
            bar.addWidget(button(label,fn))
        self.status=Q.QLabel('添加文件夹，按 Ctrl 或 Shift 多选实验')
        self.statusBar().addWidget(self.status,1)
        split=Q.QSplitter()
        self.setCentralWidget(split)
        left=Q.QWidget()
        l=Q.QVBoxLayout(left)
        self.search=edit()
        self.search.setPlaceholderText('Search experiments…')
        self.sort=combo(['Name','Modified ↓','Size ↓'])
        self.list=Q.QListWidget()
        self.list.setSelectionMode(Q.QAbstractItemView.ExtendedSelection)
        self.info=Q.QTextBrowser()
        self.info.setMaximumHeight(235)
        for widget in [Q.QLabel('<b>EXPERIMENTS</b>'),self.search,self.sort,self.list,button('Remove folders',self.remove),self.info]:
            l.addWidget(widget,1 if widget is self.list else 0)
        split.addWidget(left)
        center=Q.QSplitter(C.Qt.Vertical)
        split.addWidget(center)
        self.tabs=Q.QTabWidget()
        center.addWidget(self.tabs)
        self.grids=[]
        for title in ['Raw Intensity Map','Normalized Spectrum Map']:
            scroll=Q.QScrollArea()
            scroll.setWidgetResizable(True)
            host=Q.QWidget()
            self.grids.append(Q.QHBoxLayout(host))
            scroll.setWidget(host)
            self.tabs.addTab(scroll,title)
        self.slider=Q.QSlider(C.Qt.Horizontal)
        self.slider.setEnabled(False)
        head=Q.QWidget()
        row=Q.QHBoxLayout(head)
        self.readout=Q.QLabel('Time  /  λ  /  Raw')
        row.addWidget(self.slider,1)
        row.addWidget(self.readout)
        center.addWidget(head)
        bottom=Q.QSplitter()
        self.spec=Lines('Wavelength (nm)')
        self.trace=Lines('Time (s)')
        bottom.addWidget(self.spec)
        bottom.addWidget(self.trace)
        center.addWidget(bottom)
        center.setSizes([500,42,300])
        scroll=Q.QScrollArea()
        scroll.setWidgetResizable(True)
        panel=Q.QWidget()
        scroll.setWidget(panel)
        split.addWidget(scroll)
        f=Q.QFormLayout(panel)
        f.setRowWrapPolicy(Q.QFormLayout.WrapLongRows)
        def section(t):
            a=Q.QLabel(t)
            a.setStyleSheet('color:#075888;font-size:10pt;font-weight:600;padding-top:8px')
            f.addRow(a)
        def field(label,obj):
            f.addRow(label,obj)
            return obj
        section('01   SELECTION')
        self.wave=field('λ  nm',edit('430,500,550,600,650'))
        self.time=field('t  s',edit('0.5'))
        self.time.setToolTip('100, 200:300:10, 550.2   ·   start:end:step (s)')
        self.time.setPlaceholderText('100, 200:300:10, 550')
        self.time.setMaxLength(2000000)
        self.chosen=[]
        self.applied_times=None
        self.hidden=set()
        self.time_palette=field('Time colors',combo(['turbo','viridis','plasma','coolwarm']))
        self.time_palette.currentIndexChanged.connect(self.curves)
        self.normline=check('Normalized curves')
        f.addRow(self.normline)
        f.addRow(button('Apply curves',self.curves))
        f.addRow(button('Clear Selection',self.clear_times),button('Show / hide',self.visibility))
        self.sx=field('Spectrum nm',edit())
        self.sy=field('Intensity',edit())
        for entry in [self.sx,self.sy]:entry.setPlaceholderText('min, max')
        f.addRow(button('Apply spectrum axes',self.spectrum_axes))
        section('02   NORMALIZATION')
        self.method=combo(METHODS)
        f.addRow(self.method)
        self.ref=field('Ref  s',edit(''))
        self.ref.setPlaceholderText('First frame')
        f.addRow(button('Update normalization',self.load))
        section('03   COLOR & COMPARISON')
        self.cmap=combo(MAPS)
        f.addRow(self.cmap)
        self.low=field('Min',edit())
        self.high=field('Max',edit())
        self.lock=check('Lock range across files')
        self.shared=check('Shared color scale',True)
        self.linkx=check('Link time axes',True)
        self.linky=check('Link wavelength axes',True)
        for c in (self.lock,self.shared,self.linkx,self.linky):f.addRow(c)
        f.addRow(button('Set limits',self.manual),button('Auto',self.auto))
        self.which=field('Panel',combo(['All']))
        self.xr=field('X / s',edit())
        self.yr=field('Y / nm',edit())
        for a in (self.xr,self.yr):a.setPlaceholderText('min, max')
        f.addRow(button('Apply map axes',self.axes))
        section('04   IMPORT')
        self.mode=field('Format',combo(['Auto','Wide','CCD']))
        self.header=field('Channel IDs',combo(['Auto','Yes','No']))
        self.axisbtn=button('Wavelength file…',self.choose_axis)
        f.addRow(self.axisbtn)
        f.addRow(button('Auto axis · XLSX / same name',self.auto_axis))
        self.dt=field('Δt  s',edit('.5'))
        self.start=field('Start  s',edit('.5'))
        self.ram=Q.QSpinBox()
        self.ram.setRange(0,32768)
        self.ram.setValue(512)
        f.addRow('RAM cache MB',self.ram)
        f.addRow(button('Reload selection',self.load))
        split.setSizes([260,920,260])
        self.timer=C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.load)
        self.list.itemSelectionChanged.connect(self.changed)
        self.sort.currentIndexChanged.connect(self.populate)
        self.search.textChanged.connect(self.populate)
        self.slider.valueChanged.connect(self.slide)
        self.wave.returnPressed.connect(self.curves)
        self.time.returnPressed.connect(self.curves)
        self.normline.toggled.connect(self.curves)
        self.method.currentIndexChanged.connect(self.load)
        self.ref.returnPressed.connect(self.load)
        self.cmap.currentIndexChanged.connect(self.colors)
        self.tabs.currentChanged.connect(self.colors)
        self.shared.toggled.connect(self.colors)
        self.lock.toggled.connect(self.toggle_lock)
        self.linkx.toggled.connect(self.links)
        self.linky.toggled.connect(self.links)
        demo=ROOT/'synthetic'
        font=QFont('Segoe UI' if 'Segoe UI' in QFontDatabase.families() else 'DejaVu Sans',10)
        Q.QApplication.setFont(font)
        self.setFont(font)
        self.setStyleSheet("""
            QMainWindow, QDialog, QMessageBox, QScrollArea, QSplitter, QStatusBar {
                background-color:#f2f5f9; color:#15253b;
            }
            QLabel, QCheckBox, QMessageBox QLabel {color:#14263d; font-size:10pt;}
            QCheckBox {spacing:7px; padding:3px 0;}
            QToolBar {background:#19334b; spacing:6px; padding:7px;}
            QPushButton {background:#edf5ff; color:#123c67; border:1px solid #adc2d9;
                         font-weight:600; border-radius:5px; padding:6px 8px;}
            QPushButton:hover {background:#d8eaff; border-color:#4578b1;}
            QPushButton:pressed {background:#c3dcf6;}
            QToolBar QPushButton {background:#284962; color:white; border-color:#527089;}
            QToolBar QPushButton:hover {background:#386285;}
            QLineEdit, QComboBox, QSpinBox, QListWidget, QTextBrowser, QAbstractItemView {
                color:#12243a; background:#ffffff; border:1px solid #afc0d2;
                border-radius:4px; padding:5px; selection-background-color:#155e96;
                selection-color:white;
            }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus {border-color:#1268a0;}
            QListWidget::item {padding:7px;}
            QListWidget::item:selected {background:#155e96; color:white;}
            QTabBar::tab {background:#e1e9f2; color:#2b435c; padding:8px 12px;}
            QTabBar::tab:selected {background:white; color:#094f83; font-weight:600;
                                   border-bottom:3px solid #126ca4;}
            QToolTip {background:#17334a; color:white; padding:5px;}
        """)
        self.readout.setStyleSheet('color:#084e72;font-weight:600;')
        self.axisbtn.setMinimumWidth(0)
        self.axisbtn.setSizePolicy(Q.QSizePolicy.Ignored,Q.QSizePolicy.Fixed)
        if demo.exists():self.folders=[demo];self.refresh()

    def submit(self,key,fn):
        old=self.jobs.get(key)
        self.ids[key]=n=self.ids.get(key,0)+1
        if old:old.cancel()
        def work():
            try:result=fn()
            except Exception as e:result=e
            self.ready.emit(key,n,result)
        self.jobs[key]=self.pool.submit(work)

    def receive(self,key,n,obj):
        if n!=self.ids[key]:return
        if isinstance(obj,Exception):
            self.status.setText(str(obj)[:115])
            Q.QMessageBox.warning(self,'Spectrum Viewer',str(obj))
        elif key=='scan':
            self.files=obj
            self.populate()
        elif key=='load':self.display(obj)
        elif key=='paths':self.spec.spectra(*obj)
        else:self.status.setText(str(obj))

    def clear_cache(self):
        self.submit('clear',lambda:self.cache.clear() or 'Cache cleared')

    def closeEvent(self,e):
        self.pool.shutdown(wait=False,cancel_futures=True)
        e.accept()

    def folder(self):
        p=Q.QFileDialog.getExistingDirectory(self,'Add folder',str(ROOT.parent/'example_data'))
        if p:
            if self.folders==[ROOT/'synthetic']:self.folders=[]
            if Path(p) not in self.folders:self.folders.append(Path(p))
            self.refresh()

    def remove(self):
        self.folders=[]
        self.refresh()

    def refresh(self):
        self.submit('scan',partial(scan,self.folders.copy()))

    def selected(self):
        return [i.data(C.Qt.UserRole) for i in self.list.selectedItems()]

    def populate(self,*args):
        keep=set(self.selected())
        k=self.sort.currentIndex()
        self.list.blockSignals(True)
        self.list.clear()
        for p in sorted(self.files,key=lambda p:self.files[p][k-1] if k else Path(p).name.lower(),reverse=k>0):
            if self.search.text().lower() not in Path(p).name.lower():continue
            item=Q.QListWidgetItem(Path(p).name,self.list)
            item.setToolTip(p)
            item.setData(C.Qt.UserRole,p)
            item.setSelected(p in keep)
        self.list.blockSignals(False)
        self.changed()

    def changed(self):
        self.valid=False
        self.ids['load']=self.ids.get('load',0)+1
        self.timer.start(135)

    def choose_axis(self):
        p=Q.QFileDialog.getOpenFileName(self,'Wavelength',filter='Axis (*.csv *.xlsx)')[0]
        if p:
            self.axis=p
            self.axisbtn.setText('Axis: '+Path(p).stem[:14]+'…'+Path(p).suffix)
            self.axisbtn.setToolTip(p)
            self.load()

    def auto_axis(self):
        self.axis=''
        self.axisbtn.setText('Wavelength file…')
        self.axisbtn.setToolTip('Auto: XLSX / same name')
        self.load()

    def load(self,*args):
        self.timer.stop()
        self.ids['load']=self.ids.get('load',0)+1
        paths=self.selected()
        self.valid=False
        if not paths:
            self.display([])
            return
        try:
            cfg=dict(axis=self.axis,dt=numbers(self.dt)[0],start=numbers(self.start)[0],header=self.header.currentText(),mode=self.mode.currentText())
            if cfg['dt']<=0:raise ValueError('Δt 必须大于零')
            ref=numbers(self.ref)[0] if self.ref.text().strip() else None
        except ValueError as e:self.status.setText(str(e));return
        method=self.method.currentIndex()
        limit=self.ram.value()
        self.status.setText('Loading…  '+str(len(paths)))
        if getattr(self,'previous',None)!=(method,ref):
            self.locked.pop(1,None)
        self.previous=method,ref
        def work():
            self.cache.limit=limit
            self.cache.trim()
            result=[]
            for p in paths:
                try:
                    options=cfg.copy()
                    companion=Path(p).parent/'XLSX'/Path(p).with_suffix('.xlsx').name
                    if not options['axis'] and Path(p).suffix.lower()=='.csv' and options['mode']!='Wide' and companion.is_file():
                        options['axis']=str(companion)
                    d=self.cache.get(p,**options)
                    t=d.time[0] if ref is None else ref
                    y=normalize(d,method,t)
                    source=self.cache.hit
                    if options['axis'] and options['mode']!='Wide':
                        source+=' · Axis candidate: '+Path(options['axis']).name
                    result.append((d,y,bounds(d.intensity),bounds(y),d.time[nearest(d.time,t)],source,int(np.isnan(d.intensity).sum()),int(np.isnan(y).sum())))
                except Exception as e:raise ValueError(Path(p).name+'\n'+str(e)) from e
            return result
        self.submit('load',work)

    def display(self,items):
        for g in self.grids:
            while g.count():g.takeAt(0).widget().deleteLater()
        self.ds=items
        self.valid=bool(items)
        self.maps=[[],[]]
        self.which.clear()
        self.which.addItem('All')
        self.slider.setEnabled(bool(items))
        self.info.clear()
        self.hidden.clear()
        self.chosen=[]
        self.applied_times=None
        self.ids['paths']=self.ids.get('paths',0)+1
        self.spec.spectra([],'Raw',[],None,None)
        self.trace.update_data([],'Raw')
        if not items:
            self.status.setText(f'{self.list.count()} files   |   Ctrl / Shift 多选')
            return
        self.names=[]
        notes=[]
        for k,(d,y,raw,norm,ref,hit,missing,bad) in enumerate(items,1):
            name=f'{k} · {Path(d.path).stem}'
            self.names.append(name)
            self.which.addItem(str(k))
            t,w=d.time,d.wavelength
            step=np.diff(t)
            dt='—' if not len(step) else f'{step.min():g}–{step.max():g}'
            notes.append(f'{name}  [{hit}]\n{d.path}\n{t[0]:g}–{t[-1]:g} s × {len(t)}   Δt {dt} s\n{w[0]:g}–{w[-1]:g} nm × {len(w)}\nRaw {np.nanmin(d.intensity):g} … {np.nanmax(d.intensity):g}\n缺失 {missing}  归一化无效 {bad}')
            for m in (0,1):
                desc=METHODS[self.method.currentIndex()]+(f' · ref {ref:g}s' if self.method.currentIndex()<2 else '') if m else 'Raw'
                plot=Map(d,f'#{k}  {Path(d.path).stem[:20]} · {desc}')
                plot.setToolTip(name)
                self.maps[m].append(plot)
                plot.cursor.connect(partial(self.point,d))
                self.grids[m].addWidget(plot)
        self.info.setPlainText('\n\n'.join(notes))
        self.slider.blockSignals(True)
        self.slider.setMaximum(len(items[0][0].time)-1)
        self.slider.blockSignals(False)
        self.colors()
        self.links()
        self.reset()
        self.status.setText(f'{len(items)} experiments   |   缺失 {sum(r[6] for r in items)}   |   归一化无效 {sum(r[7] for r in items)}   |   '+METHODS[self.method.currentIndex()])

        self.curves()

    def links(self,*args):
        for group in self.maps:
            for p in group[1:]:
                p.setXLink(group[0] if self.linkx.isChecked() else None)
                p.setYLink(group[0] if self.linky.isChecked() else None)

    def reset(self):
        for group in self.maps:
            for p in group:p.reset()
            for j,link in enumerate([self.linkx,self.linky]):
                if group and link.isChecked():
                    axes=[(p.x,p.y)[j] for p in group]
                    (group[0].setXRange if not j else group[0].setYRange)(min(a[0] for a in axes),max(a[-1] for a in axes),padding=0)
        for l in [self.spec,self.trace]:l.enableAutoRange()

    def axes(self):
        try:
            for group in self.maps:
                for i,p in enumerate(group,1):
                    if self.which.currentIndex() not in (0,i):continue
                    for field,fn in [(self.xr,p.setXRange),(self.yr,p.setYRange)]:
                        if field.text():
                            a,b=numbers(field)
                            if a>=b:raise ValueError('min < max')
                            fn(a,b,padding=0)
        except ValueError as e:self.status.setText(str(e))

    def manual(self):
        try:
            a,b=numbers(self.low)[0],numbers(self.high)[0]
            if a>=b:raise ValueError('min < max')
            self.locked[self.tabs.currentIndex()]=(a,b)
            self.lock.setChecked(True)
            self.colors()
        except ValueError as e:self.status.setText(str(e))

    def auto(self):
        self.lock.setChecked(False)
        self.locked.clear()
        self.colors()

    def toggle_lock(self,on):
        if not on:self.locked.clear()
        elif self.ds:
            i=self.tabs.currentIndex()
            self.locked[i]=self.locked.get(i,self.maps[i][0].limits)
        self.colors()

    def colors(self,*args):
        if not self.ds:return
        for m,group in enumerate(self.maps):
            ranges=[r[m+2] for r in self.ds]
            both=min(a for a,b in ranges),max(b for a,b in ranges)
            if self.lock.isChecked():self.locked.setdefault(m,both)
            for p,r,lim in zip(group,self.ds,ranges):
                p.set_data(r[1] if m else r[0].intensity,self.locked.get(m,both if self.shared.isChecked() else lim),self.cmap.currentText())
        a,b=self.maps[self.tabs.currentIndex()][0].limits
        self.low.setText(f'{a:.10g}')
        self.high.setText(f'{b:.10g}')

    def point(self,d,t,w,clicked):
        t,w,z=d.point(t,w)
        self.readout.setText(f'{t:g} s   {w:.5f} nm   Raw {z:.8g}')
        if clicked:
            selected={float(t)}
            if clicked==2:
                k=next(i for i,row in enumerate(self.ds) if row[0] is d)
                selected=set(d.time[self.chosen[k]]) if self.chosen else set()
                selected.symmetric_difference_update([float(t)])
            self.time.setText(', '.join(map(str,sorted(selected))))
            self.wave.setText(str(w))
            self.curves()

    def slide(self,j):
        if self.ds:
            self.time.setText(str(self.ds[0][0].time[j]))
            self.curves()

    def clear_times(self):
        self.time.clear()
        self.curves()

    def spectrum_axes(self):
        try:
            for field,axis in [(self.sx,0),(self.sy,1)]:
                if not field.text().strip():
                    self.spec.enableAutoRange(axis=axis)
                    continue
                low,high=numbers(field)
                if low>=high:raise ValueError('Spectrum limits: min < max')
                (self.spec.setXRange if axis==0 else self.spec.setYRange)(low,high,padding=0)
        except ValueError as exc:self.status.setText(str(exc))

    def visibility(self):
        if not self.ds:return
        dialog=Q.QDialog(self)
        dialog.setWindowTitle('Spectrum visibility · selected times (s)')
        layout=Q.QVBoxLayout(dialog)
        listing=Q.QListWidget()
        layout.addWidget(listing)
        for k,ids in enumerate(self.chosen):
            for j in ids:
                item=Q.QListWidgetItem(f'#{k+1}   {self.ds[k][0].time[j]} s',listing)
                item.setData(C.Qt.UserRole,(k,int(j)))
                item.setCheckState(C.Qt.Unchecked if (k,j) in self.hidden else C.Qt.Checked)
        layout.addWidget(button('Show all',lambda:[listing.item(i).setCheckState(C.Qt.Checked) for i in range(listing.count())]))
        layout.addWidget(button('Apply',dialog.accept))
        if dialog.exec():
            self.hidden={tuple(listing.item(i).data(C.Qt.UserRole)) for i in range(listing.count())
                         if listing.item(i).checkState()==C.Qt.Unchecked}
            self.curves()

    def curves(self,*args):
        if not self.ds:return
        try:
            ts=parse_times(self.time.text())
            ws=numbers(self.wave)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        if self.time.text()!=getattr(self,'applied_times',None):
            self.hidden.clear()
        self.applied_times=self.time.text()
        self.chosen=[]
        notes=[]
        for k,row in enumerate(self.ds):
            t=row[0].time
            ids,outside=match(t,ts)
            self.chosen.append(ids)
            if len(outside):
                notes.append(f'#{k+1}: {len(outside)} outside [{t[0]}, {t[-1]}] s (e.g. {outside[0]} s), skipped')
        if len(self.chosen[0]):
            with C.QSignalBlocker(self.slider):
                self.slider.setValue(int(self.chosen[0][0]))
        norm=self.normline.isChecked()
        spec=[];trace=[];pens=[]
        self.owners=[]
        actual=np.unique(np.concatenate([row[0].time[js] for row,js in zip(self.ds,self.chosen)]))
        lo,hi=(actual[0],actual[-1]) if len(actual)>1 else ((actual[0]-.5,actual[0]+.5) if len(actual) else (0,1))
        palette=pg.colormap.get(self.time_palette.currentText(),source='matplotlib')
        for k,(row,ids) in enumerate(zip(self.ds,self.chosen)):
            d,y=row[:2]
            z=y if norm else d.intensity
            t,w=d.time,d.wavelength
            name=self.names[k] if len(self.ds)>1 else ''
            if norm and self.method.currentIndex()<2:
                name+=f' ref {row[4]:g}s'
            colors=palette.mapToQColor((t[ids]-lo)/(hi-lo))
            for j,color in zip(ids,colors):
                if (k,j) not in self.hidden:
                    spec.append((w,z[:,j],f'{name}  {t[j]} s'.strip()))
                    pens.append(color)
                    self.owners.append(k)
            for v in ws:
                i=nearest(w,v)
                trace.append((t,z[i],f'{name} {v:g} → {w[i]:.5f} nm'))
            for group in self.maps:
                group[k].mark_times(t[ids],colors)
                group[k].h.setValue(w[nearest(w,ws[0])])
        label=self.method.currentText() if norm else 'Raw intensity (counts)'
        self.ids['paths']=self.ids.get('paths',0)+1
        args=(spec,label,pens,palette,(lo,hi))
        if len(spec)>12:
            self.spec.spectra([],label,[],None,None)
            self.submit('paths',lambda:(*args,spectrum_paths(spec)))
        else:
            self.spec.spectra(*args)
        self.trace.update_data(trace,label)
        if len(self.chosen[0]):
            self.point(self.ds[0][0],self.ds[0][0].time[self.chosen[0][0]],ws[0],False)
        else:
            self.readout.setText('No selected time in experiment #1')
        summary=f'{len(ts)} requested · {sum(map(len,self.chosen))} spectra · {len(spec)} visible'
        if len(actual):
            summary+=f' · Actual: {actual[0]}'+(f' – {actual[-1]}' if len(actual)>1 else '')+' s'
        if any(row[6] for row in self.ds):
            summary+=f' · Missing: {sum(row[6] for row in self.ds)}'
        if notes:summary='  |  '.join(notes)+'  |  '+summary
        self.status.setText(summary)
        self.status.setToolTip(summary)
        self.wave.setCursorPosition(0)
        self.time.setCursorPosition(0)

    def output(self,fig):
        if not getattr(self,'valid',False):self.status.setText('请先加载有效实验');return
        dialog=Q.QDialog(self)
        form=Q.QFormLayout(dialog)
        kind=combo(['Current map','Spectrum','Time trace']+([] if fig else ['Full raw','Visible raw','Export Selected Spectra']))
        form.addRow('Export',kind)
        if not fig:
            fmt=combo(['CSV','XLSX'])
            normalized=check('Normalized intensity (default: raw)')
            visible=check('Visible Spectrum wavelengths only')
            form.addRow('Wide table',fmt)
            form.addRow(normalized)
            form.addRow(visible)
            def toggles(index):
                for widget in (fmt,normalized,visible):widget.setEnabled(index==5)
            kind.currentIndexChanged.connect(toggles)
            toggles(0)
            if any(len(ids)>1 for ids in self.chosen):
                kind.setCurrentIndex(5)
        size=edit('2400,1400,200')
        if fig:form.addRow('Width, height (px), DPI',size)
        form.addRow(button('Continue',dialog.accept))
        if not dialog.exec():return
        folder=Q.QFileDialog.getExistingDirectory(self,'Output directory')
        if not folder:return
        ext='csv'
        if fig:
            ext,ok=Q.QInputDialog.getItem(self,'Format','Format',['png','pdf','svg'],0,False)
            if not ok:return
        try:
            args=numbers(size)
            idx=kind.currentIndex()
            if idx==5:
                if self.time.text()!=self.applied_times:
                    raise ValueError('Click Apply curves before exporting the edited times.')
                selected=[(row[0],row[1],ids) for row,ids in zip(self.ds,self.chosen)]
                if not any(len(ids) for _,_,ids in selected):
                    raise ValueError('No matching times. Check t s and click Apply curves.')
                window=self.spec.viewRange()[0] if visible.isChecked() else None
                self.submit('export',partial(export_utils.selected_spectra,folder,selected,fmt.currentText().lower(),
                                             normalized.isChecked(),window))
                self.status.setText('Exporting selected spectra…')
                return
            m=self.tabs.currentIndex()
            records=[(r[0],p.z,p.limits,p.viewRange(),r[4]) for r,p in zip(self.ds,self.maps[m])]
            line=self.spec if idx==1 else self.trace
            label=self.method.currentText() if (self.normline.isChecked() if idx in (1,2) else m and idx==0) else 'Raw intensity (counts)'
            if idx==1 and not line.series:raise ValueError('No visible curves. Apply or wait for rendering.')
            self.submit('export',partial(export_utils.save,folder,idx,ext,args,records,line.series,label,self.cmap.currentText(),
                                         self.owners if idx==1 else None))
            self.status.setText('Exporting…')
        except Exception as e:self.status.setText(str(e))

    def figure(self):self.output(True)
    def export(self):self.output(False)

