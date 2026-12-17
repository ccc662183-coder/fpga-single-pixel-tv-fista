"""Offline desktop and replay test. Launch from the supplied folder."""
import os,sys
os.environ['QT_QPA_PLATFORM']='windows'
os.environ['QT_SCALE_FACTOR']='1'
from app import *
from PySide6.QtTest import QTest
from engine import load_mem
def test(snap):
    app=QApplication([]);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    lib=Library()
    win=MainWindow(lib);win.resize(1410,902);win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True);win.show();app.processEvents()
    assert win.co.count()==10 and len(win.view)==100
    assert TH==.02 and set(win.lib.views)=={"robust"} and not win.findChildren(QSlider)
    assert all(b.text() not in ("高召回","原始设置","推荐设置") for b in win.findChildren(QPushButton))
    win.tab(3);app.processEvents()
    gallery=win.gallery
    assert gallery.choice.count()==12
    gallery.filter.setCurrentIndex(1)
    assert gallery.choice.count()==144
    for _ in range(144):
        assert not gallery.pictures[0][1].pixmap().isNull()
        win.step(1)
    gallery.filter.setCurrentIndex(0)
    for c in LEVELS:
        win.pick(c)
        for _ in range(12):
            assert all(not label.pixmap().isNull() and not box.isHidden() for box,label in gallery.pictures)
            win.step(1)
    gallery.buttons["W06"].click();app.processEvents()
    assert win.c=="W06" and gallery.buttons["W06"].isChecked()
    if snap:
        snap.mkdir(parents=True,exist_ok=True)
        assert win.grab().save(str(snap/"gallery.png"))
    assert win.topbuttons[0].isHidden()==(not lib.has_images)
    if not lib.has_images:
        for c in LEVELS:
            win.pick(c);win.tab(1);app.processEvents()
            assert win.table.rowCount()==10 and win.table.columnCount()==9
            assert win.table.item(list(LEVELS).index(c),7).text()==show(win.board.summary["fista"]["recall"])
            win.tab(2);app.processEvents()
            assert win.listing.rowCount()==100 and win.listing.item(99,0).text()=="F100"
        win.pick("W06");win.tab(1);app.processEvents()
        if snap:assert win.grab().save(str(snap/"levels.png"))
    else:
        win.tab(0)
        start=win.key
        for c in LEVELS:
            win.pick(c);app.processEvents();assert win.c==c and win.key==start and win.current['condition']==c
            assert len(win.rows)==100
            win.tab(1);app.processEvents()
            assert win.table.rowCount()==10 and win.table.item(list(LEVELS).index(c),7).text()==show(win.board.summary['fista']['recall'])
            win.tab(0)
        assert win.table.columnCount()==9 and win.lines[1].signal_name=='accuracy'
        assert win.filters.findData('false')==-1 and len(win.view)==100 and not win.wide.has_fp
        assert win.table.item(0,8).text()=='98.0%'
        for j in range(win.filters.count()):
            win.filters.setCurrentIndex(j);app.processEvents()
            assert len(win.rows)==100
            if win.view:win.step(1)
        win.filters.setCurrentIndex(0);win.tab(2);win.visit(38);win.pick('W06')
        assert win.key=='F039' and win.groups is lib.views['robust']
        win.shift(1);assert win.c=='W07';win.shift(-1);assert win.c=='W06'
    import app as gui,tempfile
    with tempfile.TemporaryDirectory() as temp:
        directory=Path(temp)
        original=gui.output_dir
        gui.output_dir=lambda label:directory
        win.reveal=lambda path:None
        win.export()
        gui.output_dir=original
        for name,expected in [('十组汇总','十组结果'),('逐帧明细','千帧明细')]:
            assert (directory/(name+'.csv')).read_bytes()==(ROOT/'reports'/(expected+'.csv')).read_bytes()
    if not lib.has_images:
        if '--replay' in sys.argv:raise RuntimeError("Install FBK assets before replay")
        win.close()
        print("PASS public GUI, all 10 groups, 1000 details, 144 originals, 120 comparisons, both CSV exports")
        return
    win.magnify(1);win.pan(55,60);win.magnify(-1);win.boxes.click();win.boxes.click()
    def capture(name):
        app.processEvents()
        if snap:
            snap.mkdir(parents=True,exist_ok=True);assert win.grab().save(str(snap/(name+'.png')))
    for name,tab in [('compare',0),('levels',1),('detail',2)]:
        win.tab(tab);capture(name)
    win.tab(0)
    for fn in (win.compare_weather,win.enlarge):
        def dismiss():
            dlg=next((d for d in app.topLevelWidgets() if isinstance(d,QDialog) and d.isVisible()),None)
            if dlg is not None:
                if snap:dlg.grab().save(str(snap/(fn.__name__+'.png')))
                dlg.accept()
        QTimer.singleShot(300,dismiss);fn()
    if '--replay' in sys.argv:
        for co,idx in [('W01',0),('W06',7),('W10',64)]:
            r=lib.data[co][idx];rerun(lib.source[r['id']],r);print('PASS replay',co,r['id'])
    win.close();print('PASS GUI 10 groups, filters, stats, threshold, source preview, zoom')
if __name__=='__main__':
    test(Path(sys.argv[1]) if len(sys.argv)>1 else None)
