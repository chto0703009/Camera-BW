# SPDX-License-Identifier: GPL-3.0-or-later
"""Native macOS browser for full-frame positive previews."""
from io import BytesIO
from pathlib import Path
from threading import Thread, Event
import AppKit as A
from Foundation import NSObject, NSMakeRect as box, NSData
import objc
from PIL import Image
from PyObjCTools import AppHelper
import contacts


def image(pixels):
    stream=BytesIO()
    Image.fromarray((pixels>>8).astype('uint8')).save(stream,format='PNG')
    data=stream.getvalue()
    return A.NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data,len(data)))


class ContactPrintView(A.NSView):
    """Render one complete A4 sheet per print page, including a partial last page."""
    def isFlipped(self):
        return True

    def knowsPageRange_(self,unused):
        return True,(1,contacts.page_count(len(self.items)))

    def rectForPage_(self,page):
        return box(0,(page-1)*self.ph,self.pw,self.ph)

    def drawRect_(self,rect):
        first=max(0,int(rect.origin.y/self.ph))
        last=min(contacts.page_count(len(self.items)),int((rect.origin.y+rect.size.height-.001)/self.ph)+1)
        for i in range(first,last):
            start=i*contacts.PAGE
            data,_=contacts.page(self.items[start:start+contacts.PAGE],self.items[0].path.parent.name,
                                 start,len(self.items),self.white)
            image(data).drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                self.rectForPage_(i+1),A.NSZeroRect,A.NSCompositingOperationCopy,1,True,None)


def print_operation(items,white):
    info=A.NSPrintInfo.sharedPrintInfo().copy()
    info.setPaperName_("iso-a4")
    info.setPaperSize_((210*72/25.4,297*72/25.4))
    info.setOrientation_(A.NSPaperOrientationPortrait)
    w,h=info.paperSize()
    area=info.imageablePageBounds()
    # Fit the complete sheet inside the printer's printable area at a uniform scale.
    margin=max(18,area.origin.x,area.origin.y,w-area.origin.x-area.size.width,h-area.origin.y-area.size.height)
    scale=min((w-2*margin)/w,(h-2*margin)/h)
    pw,ph=w*scale,h*scale
    info.setLeftMargin_((w-pw)/2)
    info.setRightMargin_((w-pw)/2)
    info.setTopMargin_((h-ph)/2)
    info.setBottomMargin_((h-ph)/2)
    info.setScalingFactor_(1.0)
    view=ContactPrintView.alloc().initWithFrame_(box(0,0,pw,ph*contacts.page_count(len(items))))
    view.items,view.white,view.pw,view.ph=list(items),white,pw,ph
    op=A.NSPrintOperation.printOperationWithView_printInfo_(view,info)
    op.setJobTitle_(items[0].path.parent.name+" – Camera-BW")
    return op


class ContactWindow(NSObject):
    @objc.python_method
    def build(self,owner):
        self.owner=owner
        self.items=[]
        self.page=0
        self.selected=None
        self.loading=self.writing=self.rotated=False
        self.stop=Event()
        self.win=A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            box(0,0,1032,680),A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable|
            A.NSWindowStyleMaskMiniaturizable|A.NSWindowStyleMaskResizable,A.NSBackingStoreBuffered,False)
        self.win.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenPrimary)
        self.win.setContentMinSize_((1032,620))
        self.win.setTitle_("Camera-BW  ·  Contact sheet")
        self.win.setReleasedWhenClosed_(False)
        self.win.setDelegate_(self)
        def add(v,x,y,w,h):
            v.setFrame_(box(x,y,w,h))
            self.win.contentView().addSubview_(v)
            return v
        def button(name,action,x,y,w):
            return add(A.NSButton.buttonWithTitle_target_action_(name,self,action+":"),x,y,w,32)
        def label(name,x,y,w,size,bold=False):
            v=A.NSTextField.labelWithString_(name)
            v.setFont_((A.NSFont.boldSystemFontOfSize_ if bold else A.NSFont.systemFontOfSize_)(size))
            v.setLineBreakMode_(A.NSLineBreakByTruncatingMiddle)
            return add(v,x,y,w,24)
        self.folderButton=button("Choose folder…","folder",12,637,190)
        self.restore=button("Open sheet…","restore",204,637,130)
        self.heading=label("Previews",345,639,211,15,True)
        self.printButton=button("Print A4…","printSheet",564,637,124)
        self.printButton.setKeyEquivalent_("p")
        self.printButton.setKeyEquivalentModifierMask_(A.NSEventModifierFlagCommand)
        self.printButton.setToolTip_("Print all previews on portrait A4 sheets.")
        self.rotateButton=button("Rotate 180°","rotateAll",688,637,126)
        self.rotateButton.setToolTip_("Turn all previews and carry this orientation into conversion. Click again to undo. Original files stay unchanged.")
        self.stopButton=button("Stop","cancel",814,637,75)
        self.saveButton=button("Save PDF…","save",889,637,133)
        self.saveButton.setKeyEquivalent_("s")
        self.saveButton.setKeyEquivalentModifierMask_(A.NSEventModifierFlagCommand)
        self.saveButton.setToolTip_("Save all pages as one PDF. Reopen it with Open sheet…")
        self.tiles=[]
        for i in range(12):
            x=16+(i%4)*252
            y=482-(i//4)*184
            tile=button("","pick",x,y,244)
            tile.setFrame_(box(x,y,244,152))
            tile.setTag_(i)
            tile.setIgnoresMultiClick_(False)
            tile.setBordered_(False)
            tile.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
            name=label("",x,y-26,244,12)
            name.setAlignment_(A.NSTextAlignmentCenter)
            self.tiles.append((tile,name))
        self.msg=label("Choose a folder of RAW or HEIF negatives, or open a saved sheet and locate its source folder.",21,57,745,13)
        self.whitePrint=add(A.NSButton.checkboxWithTitle_target_action_("White print background",None,None),780,57,235,24)
        self.whitePrint.setAutoresizingMask_(A.NSViewMinXMargin)
        self.whitePrint.setToolTip_("Use white paper behind the previews to save ink when printing.")
        self.prev=button("Previous","previous",12,14,104)
        self.count=label("",123,16,120,13)
        self.count.setAlignment_(A.NSTextAlignmentCenter)
        self.next=button("Next","next",250,14,90)
        self.choice=label("Double-click a preview to open its original file.",357,16,318,13,True)
        self.applyButton=button("Apply Auto","applyAuto",681,14,126)
        self.applyButton.setToolTip_("Recalculate all previews from unchanged originals. Save PDF to keep the result.")
        self.applyButton.setAutoresizingMask_(A.NSViewMinXMargin)
        self.convert=button("Open for conversion","convert",809,14,213)
        self.convert.setKeyEquivalent_("\r")
        for v in self.win.contentView().subviews():
            x,y=v.frame().origin
            if y>=637:
                mask=A.NSViewMinYMargin
                if v==self.heading:
                    mask|=A.NSViewWidthSizable
                elif x>=564:
                    mask|=A.NSViewMinXMargin
                v.setAutoresizingMask_(mask)
        self.msg.setAutoresizingMask_(A.NSViewWidthSizable)
        self.choice.setAutoresizingMask_(A.NSViewWidthSizable)
        self.convert.setAutoresizingMask_(A.NSViewMinXMargin)
        self.win.center()
        self.refresh()

    def windowDidResize_(self,notification):
        if not hasattr(self,"tiles"):
            return
        width,height=self.win.contentView().bounds().size
        dx,dy=(width-24)/4,(height-128)/3
        for i,(tile,label) in enumerate(self.tiles):
            x=16+(i%4)*dx
            y=114+(2-i//4)*dy
            tile.setFrame_(box(x,y,dx-8,dy-32))
            label.setFrame_(box(x,y-26,dx-8,24))

    @objc.python_method
    def show(self):
        self.win.makeKeyAndOrderFront_(None)
        self.refresh()

    @objc.python_method
    def message(self,s):
        self.msg.setStringValue_(s)
        self.msg.setToolTip_(s)

    @objc.python_method
    def controls(self):
        idle=not (self.loading or self.writing)
        self.folderButton.setEnabled_(idle)
        self.restore.setEnabled_(idle)
        self.rotateButton.setEnabled_(bool(self.items) and not self.writing)
        self.stopButton.setEnabled_(self.loading and not self.stop.is_set())
        self.prev.setEnabled_(self.page>0)
        self.next.setEnabled_((self.page+1)*12<len(self.items))
        self.convert.setEnabled_(self.selected is not None and not self.owner.busy and not self.writing)
        self.saveButton.setEnabled_(idle and any(it and it.pixels is not None for it in self.items))
        self.printButton.setEnabled_(self.saveButton.isEnabled())
        self.applyButton.setEnabled_(self.saveButton.isEnabled())
        self.count.setStringValue_(f"Page {self.page+1} of {(len(self.items)+11)//12}" if self.items else "No files")

    @objc.python_method
    def refresh(self):
        for i,(tile,label) in enumerate(self.tiles):
            n=self.page*12+i
            hide=n>=len(self.items)
            label.setHidden_(hide)
            tile.setHidden_(hide)
            if hide:
                continue
            item=self.items[n]
            valid=item is not None and item.pixels is not None
            tile.setEnabled_(valid)
            tile.setImagePosition_(A.NSImageOnly if valid else A.NSNoImage)
            tile.setImage_(image(item.pixels) if valid else None)
            tile.setTitle_("" if valid else ("Unavailable" if item else "Loading…"))
            tile.setToolTip_((item.error or item.path.name) if item else None)
            label.setStringValue_(f"{n+1:02}    {item.caption}" if item else f"{n+1:02}")
            label.setTextColor_(A.NSColor.controlAccentColor() if n==self.selected else A.NSColor.labelColor())
            tile.setState_(int(n==self.selected))
        self.choice.setStringValue_(self.items[self.selected].path.name if self.selected is not None
                                    else "Double-click a preview to open its original file.")
        self.controls()

    def rotateAll_(self,s):
        self.rotated=not self.rotated
        self.items=[contacts.rotate_proof(item) for item in self.items]
        self.refresh()
        self.message("All previews rotated 180°. Save the sheet to keep this orientation." if self.rotated
                     else "Restored the original sheet orientation.")

    def previous_(self,s):
        self.page-=1
        self.selected=None
        self.refresh()

    def next_(self,s):
        self.page+=1
        self.selected=None
        self.refresh()

    def pick_(self,s):
        index=12*self.page+s.tag()
        event=A.NSApplication.sharedApplication().currentEvent()
        if (self.selected==index and event is not None
                and event.type() in (A.NSEventTypeLeftMouseDown,A.NSEventTypeLeftMouseUp)
                and event.clickCount()==2):
            self.convert_(s)
            return
        self.selected=index
        self.refresh()

    def convert_(self,s):
        if self.selected is None or self.owner.busy or self.writing:
            return
        item=self.items[self.selected]
        try:
            if contacts.stamp(item.path)!=item.stamp:
                raise ValueError("This file has changed. Rebuild the contact sheet.")
        except (OSError,ValueError) as error:
            self.message(str(error))
            return
        self.win.orderOut_(None)
        self.owner.win.makeKeyAndOrderFront_(None)
        self.owner.open_path(item.path,item.rotated)

    @objc.python_method
    def chooseFolder(self,title):
        panel=A.NSOpenPanel.openPanel()
        panel.setCanChooseDirectories_(True)
        panel.setCanChooseFiles_(False)
        panel.setPrompt_(title)
        if panel.runModal()==A.NSModalResponseOK:
            return Path(panel.URL().path())

    def folder_(self,s):
        folder=self.chooseFolder("Choose folder")
        if folder:
            self.start(folder)

    @objc.python_method
    def start(self,folder):
        try:
            paths=contacts.raw_files(folder)
        except OSError as e:
            self.message(str(e))
            return
        if not paths:
            self.message("No supported image files in this folder.")
            return
        self.stop.clear()
        self.rotated=False
        self.items=[None]*len(paths)
        self.selected=None
        self.page=0
        self.heading.setStringValue_(f"{folder.name}   ·   {len(paths)} image files")
        self.buildPreviews(paths)

    def applyAuto_(self,s):
        if self.loading or self.writing or not self.items:
            return
        self.stop.clear()
        self.buildPreviews([item.path for item in self.items],tuple(self.items))

    @objc.python_method
    def buildPreviews(self,paths,previous=None):
        self.loading=True
        self.message("Building previews…")
        self.refresh()
        # Snapshot the controls on the main thread once per sheet.
        w=self.owner
        settings=dict(auto_frame=bool(w.autoFrame.state()),perspective=bool(w.perspective.state()),
                      straighten=bool(w.level.state()),soft=bool(w.soft.state()),
                      compensation=round(w.compSlider.doubleValue()) if w.compCheck.state() else 0)
        def work():
            skipped=0
            for n,path in enumerate(paths):
                if self.stop.is_set():
                    break
                if previous and previous[n].pixels is None:
                    skipped+=1
                    continue
                item=contacts.proof(path,**settings)
                if previous and (item.pixels is None or item.stamp!=previous[n].stamp):
                    skipped+=1
                    continue
                AppHelper.callAfter(self.received,n,item)
            if previous:
                AppHelper.callAfter(self.autoFinished,skipped)
            else:
                AppHelper.callAfter(self.finished)
        Thread(target=work,daemon=True).start()

    @objc.python_method
    def autoFinished(self,skipped):
        self.loading=False
        self.refresh()
        note="Stopped. Remaining previews unchanged." if self.stop.is_set() else "Auto applied."
        self.message(f"{note} {skipped} skipped. Save PDF to keep updated previews.")

    @objc.python_method
    def received(self,n,item):
        self.items[n]=contacts.rotate_proof(item) if self.rotated else item
        self.message(f"Processed {n+1} of {len(self.items)}    ·    {item.path.name}")
        if n//12==self.page:
            self.refresh()

    @objc.python_method
    def finished(self):
        self.loading=False
        self.items=[i for i in self.items if i is not None]
        self.page=min(self.page,max(0,(len(self.items)-1)//12))
        errors=sum(it.pixels is None for it in self.items)
        prefix="Stopped. " if self.stop.is_set() else ""
        self.message(f"{prefix}{len(self.items)} processed, {errors} unavailable. Estimated positives only. Double-click a preview to open its original.")
        self.refresh()

    def cancel_(self,s):
        self.stop.set()
        self.message("Stopping after the current file…")
        self.controls()

    def restore_(self,s):
        panel=A.NSOpenPanel.openPanel()
        panel.setAllowedFileTypes_(["pdf","tif","tiff","jpg","jpeg"])
        if panel.runModal()!=A.NSModalResponseOK:
            return
        path=Path(panel.URL().path())
        folder=self.chooseFolder("Locate original source folder")
        if folder:
            self.task(lambda:contacts.reopen(path,folder),self.restored,"Reading saved previews…")

    @objc.python_method
    def restored(self,items):
        self.rotated=items[0].rotated
        self.items=items
        self.page=0
        self.selected=None
        self.stop.clear()
        self.heading.setStringValue_(f"{items[0].path.parent.name}   ·   Saved contact sheet")
        self.finished()

    @objc.python_method
    def backgroundSelector(self,panel):
        accessory=A.NSView.alloc().initWithFrame_(box(0,0,330,44))
        title=A.NSTextField.labelWithString_("Background")
        title.setFrame_(box(8,11,100,22))
        accessory.addSubview_(title)
        menu=A.NSPopUpButton.alloc().initWithFrame_pullsDown_(box(108,7,212,30),False)
        menu.addItemsWithTitles_(["Black","White (save ink)"])
        menu.selectItemAtIndex_(0)
        menu.setAccessibilityLabel_("Contact sheet background")
        accessory.addSubview_(menu)
        panel.setAccessoryView_(accessory)
        return menu

    def printSheet_(self,s):
        if not self.printButton.isEnabled():
            return
        try:
            op=print_operation(self.items,bool(self.whitePrint.state()))
            op.runOperation()
        except Exception as error:
            self.message(str(error))

    def save_(self,s):
        panel=A.NSSavePanel.savePanel()
        background=self.backgroundSelector(panel)
        panel.setAllowedFileTypes_(["pdf"])
        suffix="_Contact_Sheet_180" if self.rotated else "_Contact_Sheet"
        panel.setNameFieldStringValue_(self.items[0].path.parent.name+suffix+".pdf")
        count=contacts.page_count(len(self.items))
        panel.setMessage_(f"One PDF · {count} portrait A4 {'page' if count==1 else 'pages'}")
        if panel.runModal()==A.NSModalResponseOK:
            path=Path(panel.URL().path())
            white=background.indexOfSelectedItem()==1
            items=list(self.items)
            replace=path.exists()
            self.task(lambda:contacts.save(path,items,white=white,replace=replace),
                      lambda _:self.message(f"Saved   ·   {path}"),"Saving PDF…")

    @objc.python_method
    def task(self,fn,done,msg):
        self.writing=True
        self.controls()
        self.message(msg)
        def finish(result,error):
            self.writing=False
            if error is not None:
                self.message(str(error))
            else:
                done(result)
            self.controls()
        def work():
            try:
                result=fn()
            except Exception as exc:
                AppHelper.callAfter(finish,None,exc)
            else:
                AppHelper.callAfter(finish,result,None)
        Thread(target=work,daemon=True).start()

    def windowShouldClose_(self,s):
        if self.writing:
            return False
        self.stop.set()
        return True
