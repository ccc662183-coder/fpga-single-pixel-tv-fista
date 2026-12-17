"""Stage 8. Ten-condition paired experiment, desktop viewer and recomputation."""
import sys,os,traceback
from library import *
from widgets import *
from scoreboard import Scoreboard,DeltaBox
from trends import Curves
from metrics import classified
from engine import vm
from PySide6.QtWidgets import (QApplication,QMainWindow,QMessageBox,QHeaderView,QTableWidget,QTableWidgetItem,
 QStackedWidget,QDialog,QScrollArea,QLineEdit,QGridLayout)
from PySide6.QtCore import QThread,QTimer,QUrl,QSignalBlocker
from PySide6.QtGui import QDesktopServices,QKeySequence,QShortcut,QIcon

class Replay(QThread):
    result=Signal(str,bool)
    def __init__(self,s,r):
        super().__init__();self.s=s;self.r=r
    def run(self):
        try:
            h,imgs,raw,y=rerun(self.s,self.r)
            d=output_dir(h['condition']+'_'+h['id'])
            save_rgb(d/'source.png',read(self.s))
            for m,im in imgs.items():save_rgb(d/(m+'.png'),im)
            for m,a in raw.items():vm(d/(m+'_q11.mem'),a,16)
            vm(d/'measurements.mem',y)
            np.savez_compressed(d/'raw.npz',meas=y,**raw)
            h=gated(h,'robust')
            h.update(mode='robust',threshold=TH)
            (d/'case.json').write_text(json.dumps(h,indent=1,ensure_ascii=False),encoding='utf8')
            self.result.emit(str(d),True)
        except Exception:self.result.emit(traceback.format_exc(),False)
def dialog(parent,title,msg):
    QMessageBox.information(parent,title,msg)
def table_view(headers):
    a=QTableWidget(0,len(headers));a.setHorizontalHeaderLabels(headers)
    a.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    a.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    a.verticalHeader().hide();a.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    a.setAlternatingRowColors(True);a.setShowGrid(False)
    a.setStyleSheet("QTableWidget{border:1px solid #d6e0e6;background:white;alternate-background-color:#f2f6f8;selection-background-color:#cdebe6;selection-color:#123142} QHeaderView::section{background:#dce9ed;border:0;padding:6px}")
    return a
def put(tb,i,args):
    for j,t in enumerate(args):
        it=QTableWidgetItem(str(t));it.setTextAlignment(AC)
        tb.setItem(i,j,it)
class MainWindow(QMainWindow):
    def __init__(self,lib=None):
        super().__init__();self.setStyleSheet(STYLE);self.setWindowIcon(QIcon(iconpic()))
        self.setWindowTitle('单像素成像 · 雨雾实验室人员检测  |  Stage 8 · 推荐设置')
        self.resize(1440,884)
        self.lib=lib or Library()
        self.job=None;self.key='F039'
        self.co=Drop({c:caption(c) for c in LEVELS},245)
        self.co.setCurrentIndex(5)
        self.co.setMaximumWidth(332)
        self.co.setToolTip('选择雨雾强度。Ctrl + ↑ 或 ↓ 切换档位。')
        self.fixed=L(f'平滑空场复核    ·    统一阈值 {TH:.2f}','pill')
        self.fixed.setToolTip('推荐设置已固定，四路共用同一判定规则。')
        self.topbuttons=[B(n,lambda _,i=i:self.tab(i),'tab') for i,n in enumerate(['图像对比','十组结果','逐帧明细','示例照片'])]
        for b in self.topbuttons:b.setCheckable(True)
        top=panel(H(V(L('雨雾实验室 · 人员检测','title'),L('STAGE 8    /    RGB 128 × 128    /    S8V6','smalltop'),gap=1),None,*self.topbuttons,None,
                    B('说明',self.guide,'onDark'),B('导出数据',self.export,'onDark'),B('保存画面',self.snap,'primary'),gap=8,margin=(19,10,18,10)),'top')
        self.model_name=L('YOLOX-S','hint')
        tools=panel(H(L('雨雾强度','head'),self.co,
            B('‹',lambda:self.shift(-1),'arrow','上一档'),B('›',lambda:self.shift(1),'arrow','下一档'),
            None,self.model_name,self.fixed,gap=10,margin=10))
        self.pages=QStackedWidget()
        self.tabs=[]
        for _ in range(4):
            p=QWidget();p.setObjectName('body');self.tabs.append(p);self.pages.addWidget(p)
        from gallery import Gallery
        self.gallery=Gallery(self.tabs[3], self.pick)
        self.head=L('','head');self.pos=L('');self.truth=L('','pill')
        self.filters=Drop({'all':'浏览全部','positive':'标注有人','negative':'标注无人','solo':'仅 TV-FISTA 检出','rev':'ISTA 检出、FISTA 漏报','miss':'FISTA 漏报'},174)
        self.jump=QLineEdit();self.jump.setPlaceholderText('编号 F008');self.jump.setFixedWidth(100)
        self.jump.returnPressed.connect(self.locate)
        self.prev=B('‹',lambda:self.step(-1),'arrow');self.next=B('›',lambda:self.step(1),'arrow')
        self.cards={m:ImagePanel(m) for m in METHODS}
        for c in self.cards.values():
            c.opened.connect(self.enlarge);c.moved.connect(self.pan);c.magnify.connect(self.magnify)
        self.boxes=QCheckBox('检测框');self.boxes.setChecked(True)
        self.zoom=Drop({1:'全图',2:'局部 2×',4:'局部 4×'},100);self.zoom.setMaximumWidth(125)
        self.hash=L('','mono');self.replay=B('复算并导出本帧',self.rerun)
        self.board=Scoreboard();self.diff=DeltaBox()
        self.tabs[0].setLayout(V(H(self.head,self.truth,None,self.jump,self.filters,self.prev,self.pos,self.next),
            H(*self.cards.values(),gap=11),H(self.hash,None,self.boxes,self.zoom,B('原图与雨雾',self.compare_weather),B('放大对比',self.enlarge),self.replay),
            H(self.board,self.diff,gap=11),gap=8))
        self.tabs[0].layout().setStretch(1,1)
        self.wide=Scoreboard(True);self.wide.setMaximumHeight(228)
        self.lines=[Curves('recall','人员检出率'),Curves('accuracy','整体准确率')]
        for c in self.lines:c.selected.connect(self.pick)
        self.table=table_view(['组别','平均 T','雨丝数','反投影检出率','反投影准确率','ISTA 检出率','ISTA 准确率','FISTA 检出率','FISTA 准确率'])
        self.table.setMinimumHeight(153)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.cellDoubleClicked.connect(lambda i,j:self.pick(list(LEVELS)[i]))
        self.tabs[1].setLayout(V(self.wide,H(*self.lines),self.table,gap=8))
        self.listing=table_view(['照片','机位','人数','输入得分','反投影','TV-ISTA','TV-FISTA','FISTA 判定','PSNR (dB)','SSIM'])
        self.listing.cellDoubleClicked.connect(self.visit)
        self.tabs[2].setLayout(V(L('每行对应当前组的一张原图。中间四列为检测得分，末两列为 TV-FISTA 画质。双击查看详情。','hint'),self.listing))
        self.footer=L('','hint')
        self.credit=L('','hint')
        body=QWidget();body.setObjectName('body');body.setMinimumSize(1090,712)
        body.setLayout(V(tools,self.pages,H(self.footer,None,self.credit),gap=9,margin=(16,9,16,7)))
        area=QScrollArea();area.setWidgetResizable(True);area.setWidget(body);area.setFrameShape(QFrame.Shape.NoFrame)
        root=QWidget();root.setLayout(V(top,area,gap=0));self.setCentralWidget(root)
        for cb in (self.co,self.filters):cb.currentIndexChanged.connect(self.refresh)
        self.boxes.stateChanged.connect(self.frame);self.zoom.currentIndexChanged.connect(self.frame)
        for key,fn in [('Left',lambda:self.step(-1)),('Right',lambda:self.step(1)),('Ctrl+S',self.snap),('Ctrl+Up',lambda:self.shift(-1)),('Ctrl+Down',lambda:self.shift(1))]:
            short=QShortcut(QKeySequence(key),self);short.activated.connect(fn)
        self.topbuttons[0].setVisible(self.lib.has_images)
        self.replay.setVisible(self.lib.can_replay)
        self.tab(0 if self.lib.has_images else 1)
    def tab(self,n):
        if n==0 and not self.lib.has_images:n=1
        self.model_name.setVisible(n!=3)
        self.fixed.setVisible(n!=3)
        self.pages.setCurrentIndex(n)
        for i,b in enumerate(self.topbuttons):b.setChecked(i==n)
        self.refresh()
    def shift(self,n):
        self.co.setCurrentIndex((self.co.currentIndex()+n)%10)
    def pick(self,c):self.co.setCurrentIndex(self.co.findData(c))
    def refresh(self,*args):
        self.c=self.co.currentData()
        self.groups=self.lib.views['robust']
        self.rows=self.groups[self.c]
        allow_fp=any(r['truth']==0 and r['m']['fista']['score']>=TH for r in self.rows)
        with QSignalBlocker(self.filters):
            col=self.filters.findData('false')
            if col<0 and allow_fp:self.filters.addItem('FISTA 误报','false')
            if col>=0 and not allow_fp:
                if self.filters.currentData()=='false':self.filters.setCurrentIndex(0)
                self.filters.removeItem(col)
        self.view=[r for r in self.rows if classified(r,TH,self.filters.currentData())]
        self.idx=next((i for i,r in enumerate(self.view) if r['id']==self.key),0)
        if self.view:self.key=self.view[self.idx]['id']
        self.footer.setText('同一批 100 张照片，按整组统计。  Ctrl + ↑ ↓ 切换强度，← → 翻页。')
        self.credit.setText('FBK TeV · LAB   /   数字雨雾模拟   /   定点软件复算')
        if self.lib.has_images:
            self.frame()
        else:
            self.footer.setText('FBK 同一批 100 张照片，按整组统计。图像恢复方法见 README。')
        if self.pages.currentIndex()==3:
            self.gallery.condition=self.c
            self.gallery.draw()
            self.footer.setText('示例照片仅供查看。导出数据始终对应 FBK 十组实验。')
            self.credit.setText('RHC · CC BY 4.0')
        self.board.set_stats(self.rows,TH,self.c+'   /   整组结果')
        self.diff.set_stats(self.rows,TH,'ista')
        if self.pages.currentIndex()==1:
            stats={c:{m:aggregate(rows,m,TH) for m in METHODS} for c,rows in self.groups.items()}
            self.wide.set_stats(self.rows,TH,self.c+'   /   '+'平滑空场复核')
            for q in self.lines:q.refresh(stats,self.c)
            totals=[sum(g[m]['fp'] for g in stats.values()) for m in METHODS[1:]]
            if any(totals):
                self.footer.setText('十组累计误报次数    反投影 %d    TV-ISTA %d    TV-FISTA %d    ·    各组复用同一批照片' % tuple(totals))
            self.table.setRowCount(10)
            for i,(c,g) in enumerate(stats.items()):
                put(self.table,i,[c,str(LEVELS[c]['t'])+'%',LEVELS[c]['streaks']]+[show(g[m][v]) for m in METHODS[1:] for v in ('recall','accuracy')])
            self.table.selectRow(self.co.currentIndex())
        if self.pages.currentIndex()==2:
            self.listing.setRowCount(len(self.rows))
            for i,r in enumerate(self.rows):
                v=r['m']['fista']
                put(self.listing,i,[r['id'],r['camera'],r['count']]+[show(r['m'][m]['score'],'.4f') for m in METHODS]+[outcome(r['truth'],v['score']>=TH),pretty_psnr(v),show(v['ssim'],'.4f')])
            self.listing.selectRow(int(self.key[1:])-1)
    def locate(self):
        s=self.jump.text().strip().lower().lstrip('f')
        if not s.isascii() or not s.isdigit() or not 1<=int(s)<=100:return dialog(self,'照片编号','输入 F001 至 F100。')
        self.visit(int(s)-1);self.jump.clear()
    def visit(self,i,*args):
        if not self.lib.has_images:
            r=self.rows[i]
            scores='\n'.join(f"{ABBR[m]}    {r['m'][m]['score']:.6f}    {outcome(r['truth'],r['m'][m]['score']>=TH)}" for m in METHODS)
            return dialog(self, self.c+' / '+r['id'], scores+'\n\n测量 SHA-256\n'+r['meas_sha'])
        self.filters.setCurrentIndex(0);self.key=self.rows[i]['id'];self.tab(0)
    def step(self,n):
        if self.pages.currentIndex()==3:return self.gallery.step(n)
        if not self.view or self.pages.currentIndex()!=0:return
        self.idx=(self.idx+n)%len(self.view);self.key=self.view[self.idx]['id'];self.frame()
    def frame(self,*args):
        r=self.view[self.idx] if self.view else None
        self.current=r
        if r:
            self.head.setText(f"{self.c}    /    {r['id']}    /    机位 {r['camera']}    /    房间标注 {r['count']} 人")
            self.truth.setText('标注有人' if r['truth'] else '标注无人')
            self.pos.setText(f'{self.idx+1} / {len(self.view)}')
            self.hash.setText('25%    ·    3 × 4,096    ·    Y SHA-256   '+r['meas_sha'][:16]+'…')
            imgs=self.lib.images(self.c,r['id'])
        else:
            self.head.setText('本组无符合条件的图像');self.truth.clear();self.pos.setText('0 / 0');self.hash.clear()
        for m,c in self.cards.items():
            c.zoom=self.zoom.currentData();c.display_boxes=self.boxes.isChecked()
            c.put(imgs[m] if r else None,r['m'][m] if r else None,r['truth'] if r else None,TH)
        for b in [self.prev,self.next,self.replay]:b.setEnabled(bool(r) and (b!=self.replay or not self.job))
    def pan(self,x,y):
        if self.zoom.currentIndex():
            for c in self.cards.values():c.center=(x,y);c.update()
    def magnify(self,n):
        self.zoom.setCurrentIndex(max(0,min(2,self.zoom.currentIndex()+n)))
    def compare_weather(self):
        if not self.current:return
        d=QDialog(self);d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen));d.setWindowTitle('同一张照片 · 原图与十档雨雾');d.resize(1060,668)
        grid=QGridLayout()
        for j,c in enumerate(['source',*LEVELS]):
            x=read(self.lib.source[self.key]) if j==0 else self.lib.images(c,self.key)['input']
            tile=L('');tile.setAlignment(AC);tile.setPixmap(QPixmap.fromImage(qpic(x)).scaled(178,178))
            b=B('原始照片' if not j else f"{c}   T {LEVELS[c]['t']}%")
            if j:b.clicked.connect(lambda _,v=c:(self.pick(v),d.accept()))
            else:b.setEnabled(False)
            grid.addWidget(panel(V(tile,b,margin=5)),j//4,j%4)
        tip=L('点击组别查看对应重建。\\nT 为数字透射率均值。\\n其余参数见说明。'.replace('\\n','\n'),'hint')
        grid.addWidget(tip,2,3);d.setLayout(grid);d.exec()
    def enlarge(self):
        if not self.current:return
        d=QDialog(self);d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen));d.setWindowTitle('四路对比   /   '+self.c+'   /   '+self.key)
        g=QGridLayout();cards=[]
        for j,m in enumerate(METHODS):
            c=ImagePanel(m);c.display_boxes=self.boxes.isChecked();c.zoom=self.zoom.currentData()
            c.center=self.cards[m].center;c.put(self.lib.images(self.c,self.key)[m],self.current['m'][m],self.current['truth'],TH)
            g.addWidget(c,j//2,j%2);cards.append(c)
        def move(x,y):
            for v in cards:v.center=(x,y);v.update()
        def size(n):
            for v in cards:v.zoom=max(1,min(8,v.zoom*2**n));v.update()
        for c in cards:c.moved.connect(move);c.magnify.connect(size);c.opened.connect(d.accept)
        d.setLayout(g);d.resize(1150,940);d.setWindowState(Qt.WindowState.WindowMaximized);d.exec()
    def guide(self):
        if self.pages.currentIndex()==3:
            return dialog(self,'示例照片','RHC v1 · Pardamean 等，2020，CC BY 4.0。此页只演示图像与重建，不参与 FBK 统计。详见 examples/README.md。')
        dialog(self,'实验口径',f'100 张来自 FBK LAB 的不同时刻。50 张有人，50 张无人。每组复用同一批照片。\n\n'
            f'T 是模拟平均透射率。雨丝、亮度和模糊随档位变化。左侧为加雨雾后、测量前的输入。未进行真实光学采集。\n\n'
            f'三种重建共用 25% 测量。YOLOX-S 对各路独立检测，按每机位 15 张空场图做平滑空场复核。四路统一阈值为 {TH:.2f}。统计涵盖整组 100 张照片，不受浏览筛选影响。\n\n'
            f'按房间有无人计分，不计人数和定位精度。空场参考可能晚于被测帧。仅限研究教学。')
    def export(self):
        d=output_dir('十组对照')
        write_csv(d/'十组汇总.csv',summary(self.groups,'robust',TH))
        write_csv(d/'逐帧明细.csv',flatten(self.groups,'robust',TH))
        self.reveal(d)
    def reveal(self,d):
        self.footer.setText('已导出到 '+str(d))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
    def snap(self):
        d=output_dir(self.c+'_'+self.key);p=d/'对比画面.png'
        if not self.grab().save(str(p)):return dialog(self,'保存失败',str(p))
        self.reveal(d)
    def rerun(self):
        if self.job or not self.current:return
        s=self.lib.source[self.key];old=self.lib.data[self.c][int(self.key[1:])-1]
        self.job=Replay(s,old);self.replay.setEnabled(False);self.replay.setText('复算中…')
        self.job.result.connect(self.done);self.job.finished.connect(self.clear_job);self.job.start()
    def done(self,msg,ok):
        if ok:self.reveal(Path(msg))
        else:dialog(self,'复算未通过',msg)
    def clear_job(self):
        self.job.deleteLater();self.job=None;self.replay.setText('复算并导出本帧');self.replay.setEnabled(bool(self.current))
    def closeEvent(self,event):
        if self.job is not None and self.job.isRunning():
            event.ignore();self.footer.setText('请等单帧复算结束后关闭。');return
        self.lib.close();event.accept()
def launch():
    app=QApplication.instance() or QApplication(sys.argv)
    app.setStyle('Fusion');app.setStyleSheet(STYLE)
    win=MainWindow();app.setWindowIcon(win.windowIcon())
    screen=app.primaryScreen().availableGeometry()
    if screen.height()<930 or screen.width()<1460:win.showMaximized()
    else:win.show()
    return app.exec()
if __name__=='__main__':sys.exit(launch())
