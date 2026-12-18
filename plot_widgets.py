from config import COLORS
import pyqtgraph as pg
import numpy as np
from PySide6 import QtCore as C
from data_model import edges
from PySide6.QtGui import QFont,QPainterPath

def style_axes(plot):
    for side in ('bottom','left'):
        axis=plot.getAxis(side)
        axis.setTickFont(QFont('Segoe UI',10))
        axis.setTextPen('#192e45')
        axis.setPen('#748aa1')

pg.setConfigOptions(background='w',foreground='#192e45',imageAxisOrder='row-major')

def bounds(a):
    valid=np.isfinite(a)
    if not valid.any():return (0.,1.)
    lo,hi=float(np.nanmin(a)),float(np.nanmax(a))
    return (lo,hi if hi>lo else lo+1)

class Map(pg.PlotWidget):
    cursor=C.Signal(float,float,int)
    def __init__(self,d,title):
        super().__init__()
        style_axes(self)
        self.d=d
        self.setTitle(title,size='11pt',color='#153753')
        self.setLabel('bottom','Time (s)')
        self.setLabel('left','Wavelength (nm)')
        self.setMinimumSize(315,210)
        self.x,self.y=edges(d.time),edges(d.wavelength)
        self.img=pg.ImageItem(autoDownsample=False)
        self.addItem(self.img)
        self.bar=pg.ColorBarItem(values=(0,1),colorMap=pg.colormap.get('viridis'),interactive=False,width=13)
        self.bar.setImageItem(self.img,insert_in=self.plotItem)
        self.v,self.h=[pg.InfiniteLine(angle=a,pen=pg.mkPen('#ffffff',width=1,style=C.Qt.DashLine)) for a in (90,0)]
        for line in (self.v,self.h):self.addItem(line,ignoreBounds=True)
        self.markers=ColoredPaths()
        self.addItem(self.markers,ignoreBounds=True)
        self.markers.setZValue(10)
        self.scene().sigMouseMoved.connect(self.hover)
        self.scene().sigMouseClicked.connect(self.click)
        self.disableAutoRange()
        self.z=None
        self.getViewBox().sigRangeChanged.connect(self.paint_data)
        self.getViewBox().sigResized.connect(self.paint_data)
        self.reset()

    def reset(self):
        self.setRange(xRange=(self.x[0],self.x[-1]),yRange=(self.y[0],self.y[-1]),padding=0)

    def hover(self,pos,clicked=False):
        vb=self.getViewBox()
        if vb.sceneBoundingRect().contains(pos):
            p=vb.mapSceneToView(pos)
            if self.x[0]<=p.x()<=self.x[-1] and self.y[0]<=p.y()<=self.y[-1]:
                self.cursor.emit(p.x(),p.y(),clicked)

    def click(self,event):
        if event.button()==C.Qt.LeftButton:
            self.hover(event.scenePos(),2 if event.modifiers() & C.Qt.ControlModifier else 1)

    def mark_times(self,times,colors):
        self.selected_times=times
        self.time_colors=colors
        self.v.setVisible(len(times)==1)
        if len(times)==1:
            self.v.setValue(times[0])
            self.v.setPen(pg.mkPen(colors[0],width=2))
        paths=[]
        if len(times)>1:
            for t in times:
                path=QPainterPath()
                path.moveTo(t,self.y[0])
                path.lineTo(t,self.y[-1])
                paths.append(path)
        self.markers.replace(paths,colors,outline=True)

    def set_data(self,z,limits,cmap):
        self.z=z
        self.limits=limits
        self.bar.setColorMap(pg.colormap.get(cmap,source='matplotlib'))
        self.bar.setLevels(limits)
        self.paint_data()

    def paint_data(self,*args):
        if self.z is None:return
        # Look up the original channel at each display pixel, including irregular grids.
        vb=self.getViewBox()
        def pixels(e,r,count):
            lo=max(e[0],r[0]);hi=min(e[-1],r[1])
            if hi<=lo:return None
            n=max(1,min(4096,int(count*(hi-lo)/(r[1]-r[0]))))
            centers=lo+(np.arange(n)+.5)*((hi-lo)/n)
            return lo,hi-lo,np.searchsorted(e,centers,side='right').clip(1,len(e)-1)-1
        rx,ry=vb.viewRange()
        a,b=pixels(self.x,rx,vb.width()),pixels(self.y,ry,vb.height())
        self.img.setVisible(a is not None and b is not None)
        if a is None or b is None:return
        x,w,ix=a;y,h,iy=b
        self.img.setImage(self.z[np.ix_(iy,ix)],autoLevels=False,levels=self.limits)
        self.img.setRect(C.QRectF(x,y,w,h))

def spectrum_paths(series):
    return [pg.arrayToQPath(x,y,connect='finite') for x,y,_ in series]


class ColoredPaths(pg.GraphicsObject):
    """One scene item for a large group of independent paths."""
    def __init__(self):
        super().__init__()
        self.rect=C.QRectF()
        self.parts=[]
        self.setAcceptedMouseButtons(C.Qt.NoButton)

    def replace(self,paths,colors,outline=False):
        self.prepareGeometryChange()
        self.parts=[(pg.mkPen(color,width=1.5 if outline else 1),path) for color,path in zip(colors,paths)]
        self.outline=outline
        self.rect=C.QRectF()
        for path in paths:
            self.rect=self.rect.united(path.boundingRect().adjusted(-1e-9,-1e-9,1e-9,1e-9))
        self.informViewBoundsChanged()
        self.update()

    def boundingRect(self):
        return self.rect

    def paint(self,painter,*args):
        if getattr(self,'outline',False):
            painter.setPen(pg.mkPen((255,255,255,165),width=3))
            for _,path in self.parts:
                painter.drawPath(path)
        for pen,path in self.parts:
            painter.setPen(pen)
            painter.drawPath(path)


class Lines(pg.PlotWidget):
    def __init__(self,xlabel):
        super().__init__()
        style_axes(self)
        self.setLabel('bottom',xlabel)
        self.showGrid(x=True,y=True,alpha=.15)
        self.legend=self.addLegend(offset=(8,6),labelTextSize='10pt',labelTextColor='#11283e',brush=pg.mkBrush(255,255,255,244),pen=pg.mkPen('#bac9d8'),verSpacing=0)
        self.lines=[]
        self.series=[]
        self.setMinimumHeight(160)
        self.batch=None
        self.time_bar=None

    def spectra(self,series,label,colors,cmap,levels,paths=None):
        if self.batch is not None:
            self.removeItem(self.batch)
            self.batch=None
        if self.time_bar is not None:
            self.time_bar.hide()
        self.legend.setVisible(paths is None)
        if paths is None:
            self.update_data(series,label)
            for line,color in zip(self.lines,colors):
                line.setPen(pg.mkPen(color,width=1.5))
            return
        self.update_data([],label)
        self.series=series
        self.batch=ColoredPaths()
        self.batch.replace(paths,colors)
        self.addItem(self.batch)
        if self.time_bar is None:
            self.time_bar=pg.ColorBarItem(values=levels,width=10,label='Time (s)',colorMap=cmap,
                                          interactive=False,colorMapMenu=False)
            self.time_bar.setImageItem([],insert_in=self.plotItem)
        self.time_bar.setColorMap(cmap)
        self.time_bar.setLevels(levels)
        self.time_bar.show()

    def update_data(self,series,label):
        self.series=series
        self.setLabel('left',label)
        if len(self.lines)!=len(series):
            self.clear()
            self.legend.clear()
            self.lines=[self.plot(pen=pg.mkPen(COLORS[i%len(COLORS)],width=1.4)) for i in range(len(series))]
            for curve,(_,_,name) in zip(self.lines,series):self.legend.addItem(curve,name)
        for line,(_,text),(x,y,name) in zip(self.lines,self.legend.items,series):
            line.setData(x,y,connect='finite')
            shown=name
            if len(name)>40:
                shown=name[:15]+'…'+name[-21:]
            text.setText(shown, color='#11283e', size='10pt')
            text.setToolTip(name)
        self.legend.updateSize()

