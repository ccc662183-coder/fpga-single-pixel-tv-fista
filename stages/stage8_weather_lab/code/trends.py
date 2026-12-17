from widgets import *
from library import LEVELS
class Curves(QWidget):
    selected=Signal(str)
    def __init__(self,key,title):
        super().__init__();self.signal_name=key;self.cap=title;self.setMinimumSize(380,200)
        self.setCursor(HAND);self.stats={};self.focus='W01'
    def refresh(self,stats,co):
        self.stats=stats;self.focus=co;self.update()
    def mousePressEvent(self,e):
        x=int(round((e.position().x()-52)*9/(self.width()-88)))
        if 0<=x<10:self.selected.emit(list(LEVELS)[x])
    def paintEvent(self,e):
        p=QPainter(self)
        try:self.draw(p)
        finally:p.end()
    def draw(self,p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        rounded(p,.5,.5,w-1,h-1,'white',10,BORDER)
        label(p,(16,5,w-170,26),self.cap,14,INK,True)
        label(p,(w-185,5,169,26),'点击横轴切换组别',12,SOFT,False,AR)
        if not self.stats:return
        y0=71;dy=h-108;dx=(w-88)/9
        maximum=max(item[m][self.signal_name] for item in self.stats.values() for m in METHODS)
        top=1 if self.signal_name=='recall' else max(.05,min(1.,np.ceil(maximum*10)/10))
        for j in range(5):
            y=y0+dy*(1-j/4)
            line(p,48,y,w-22,y,'#e1e9ee')
            label(p,(1,y-10,43,20),f'{j/4*top:.1%}' if top<1 else f'{j/4*top:.0%}',10,SOFT,False,AR)
        for j,c in enumerate(self.stats):
            x=52+j*dx
            if c==self.focus:
                rounded(p,x-14,y0-4,28,dy+9,'#dff3ed',4)
            label(p,(x-19,y0+dy+7,38,22),c,11,INK if c==self.focus else SOFT,c==self.focus,AC)
        styles=[Qt.PenStyle.DashLine,Qt.PenStyle.DotLine,Qt.PenStyle.DashDotLine,Qt.PenStyle.SolidLine]
        for i,m in enumerate(METHODS):
            color=COLORS[m]
            lx=13+i*(w-18)/4
            line(p,lx,46,lx+16,46,color,2,styles[i])
            label(p,(lx+19,34,(w-18)/4-19,24),ABBR[m]+' '+format(self.stats[self.focus][m][self.signal_name],'.0%'),11,color,True)
            points=[(52+j*dx,y0+dy*(1-v[m][self.signal_name]/top)) for j,v in enumerate(self.stats.values())]
            for a,b in zip(points,points[1:]):line(p,*a,*b,color,2.3 if m=='fista' else 1.7,styles[i])
            for a,b in points:dot(p,a,b,4.6-i*.65,color)
