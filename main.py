# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from io import BytesIO
from pathlib import Path
from threading import Thread
import numpy as np
from PIL import Image
import AppKit as A
import objc
from Foundation import NSMakeRect as box, NSObject, NSData
from PyObjCTools import AppHelper
import bw
from app_info import NAME, VERSION
from histogram import BWHistogram, histogram_data
from contact_window import ContactWindow
from camerabw import heif, flat as flatfield


class Canvas(A.NSView):
    def isFlipped(self):
        return True

    def drawRect_(self, rect):
        A.NSColor.colorWithWhite_alpha_(.105,1).setFill()
        A.NSRectFill(self.bounds())
        if self.picture is None:
            return
        A.NSBezierPath.clipRect_(self.bounds())
        self.picture.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
            self.area, A.NSZeroRect, A.NSCompositingOperationSourceOver,1,True,None)
        if self.edges:
            A.NSGraphicsContext.saveGraphicsState()
            A.NSBezierPath.clipRect_(self.area)
            A.NSColor.systemTealColor().setStroke()
            for start,end in self.edges:
                A.NSBezierPath.strokeLineFromPoint_toPoint_(start,end)
            A.NSGraphicsContext.restoreGraphicsState()
        if self.mark:
            frame=A.NSBezierPath.bezierPathWithRect_(box(*self.mark))
            A.NSColor.blackColor().setStroke()
            frame.setLineWidth_(3)
            frame.stroke()
            A.NSColor.systemYellowColor().setStroke()
            frame.setLineWidth_(1.6)
            frame.stroke()

    @objc.python_method
    def point(self,e):
        p=self.convertPoint_fromView_(e.locationInWindow(),None)
        x,y=self.area.origin
        w,h=self.area.size
        return min(max(p.x,x),x+w),min(max(p.y,y),y+h)

    @objc.python_method
    def zoomAt(self,e,factor):
        if not self.owner.mode or self.owner.busy or self.pan is not None:
            return
        zoom=min(16,max(1,self.zoom*factor))
        if zoom!=self.zoom:
            self.zoom=zoom
            p=self.convertPoint_fromView_(e.locationInWindow(),None)
            self.fit(p,p)
            if self.start:
                self.mouseDragged_(e)

    def scrollWheel_(self,e):
        if e.momentumPhase():
            return
        delta=e.scrollingDeltaY() if e.hasPreciseScrollingDeltas() else 24*e.deltaY()
        self.zoomAt(e,2**max(-1,min(1,delta/100)))

    def magnifyWithEvent_(self,e):
        self.zoomAt(e,1+e.magnification())

    def mouseDown_(self,e):
        if self.owner.mode and not self.owner.busy:
            if e.modifierFlags() & A.NSEventModifierFlagOption:
                self.pan=self.convertPoint_fromView_(e.locationInWindow(),None)
                self.moved=False
            else:
                self.start=self.point(e)

    def mouseDragged_(self,e):
        if self.pan is not None:
            p=self.convertPoint_fromView_(e.locationInWindow(),None)
            self.fit(self.pan,p)
            self.pan=p
            self.moved=True
        elif self.start:
            a,b=self.start
            x,y=self.point(e)
            self.mark=(min(x,a),min(y,b),abs(x-a),abs(y-b))
            self.setNeedsDisplay_(True)

    def mouseUp_(self,e):
        if self.pan is not None:
            self.pan=None
            if not self.moved:
                self.zoom=1
                self.center=(.5,.5)
                self.fit()
            return
        if not self.start:
            return
        self.mouseDragged_(e)
        self.start=None
        x,y,w,h=self.mark
        a,b=self.area.origin
        sx,sy=self.area.size
        _,_,W,H=self.owner.selection_frame()
        rect=tuple(round(v) for v in ((x-a)*W/sx,(y-b)*H/sy,(x+w-a)*W/sx,(y+h-b)*H/sy))
        self.owner.selected(rect)

    @objc.python_method
    def fit(self,anchor=None,destination=None):
        if self.picture is None:
            return
        width,height=self.bounds().size
        iw,ih=self.picture.size()
        scale=min(width/iw,height/ih)*self.zoom
        w,h=iw*scale,ih*scale
        old=self.area
        # Keep the image point under the gesture fixed. On resize retain the center.
        cx,cy=self.center
        if anchor is not None:
            cx=(anchor.x-old.origin.x)/old.size.width
            cy=(anchor.y-old.origin.y)/old.size.height
        dx,dy=destination if destination is not None else (width/2,height/2)
        def origin(offset,view,image):
            # Allow panning on either axis at every scale. Keep a strip in reach.
            visible=min(32.0,view/2,image/2)
            return min(view-visible,max(visible-image,offset))
        x,y=origin(dx-cx*w,width,w),origin(dy-cy*h,height,h)
        self.area=box(x,y,w,h)
        self.center=((width/2-x)/w,(height/2-y)/h)
        if self.owner.mode:
            self.owner.zoomHelp.setStringValue_(
                f"{self.zoom:.2f}×    Scroll or pinch to zoom    ·    ⌥ drag to pan    ·    ⌥ click to fit")
        if old is not None:
            sx,sy=w/old.size.width,h/old.size.height
            def project(x,y):
                return (self.area.origin.x+(x-old.origin.x)*sx,
                        self.area.origin.y+(y-old.origin.y)*sy)
            if self.mark:
                x,y,mw,mh=self.mark
                self.mark=(*project(x,y),mw*sx,mh*sy)
            if self.edges:
                self.edges=[(project(*a),project(*b)) for a,b in self.edges]
            if self.start:
                self.start=project(*self.start)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def show(self,im):
        if not self.owner.mode or not self.owner.resizingPreview:
            self.edges=self.mark=self.start=self.pan=None
            self.zoom=1
            self.center=(.5,.5)
        stream=BytesIO()
        im.save(stream,format="PNG",compress_level=1)
        data=stream.getvalue()
        self.picture=A.NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data,len(data)))
        self.fit()


class Window(NSObject):
    @objc.python_method
    def build(self):
        self.win=A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            box(0,0,1030,700),A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable|
            A.NSWindowStyleMaskMiniaturizable|A.NSWindowStyleMaskResizable,A.NSBackingStoreBuffered,False)
        self.win.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenPrimary)
        self.win.setContentMinSize_((900,680))
        self.resizingPreview=False
        self.win.setTitle_(f"{NAME}  ·  Black & White     {VERSION}")
        self.win.setReleasedWhenClosed_(False)
        self.win.setDelegate_(self)
        self.controls=[]
        self.busy=False
        self.c=self.d=self.mode=self.f=None
        def add(v,x,y,w,h):
            v.setFrame_(box(x,y,w,h))
            self.win.contentView().addSubview_(v)
            return v
        def text(s,x,y,w,h=22,size=13,bold=False):
            v=A.NSTextField.wrappingLabelWithString_(s)
            v.setFont_((A.NSFont.boldSystemFontOfSize_ if bold else A.NSFont.systemFontOfSize_)(size))
            return add(v,x,y,w,h)
        def btn(name,sel,x,y,w):
            v=A.NSButton.buttonWithTitle_target_action_(name,self,sel+":")
            self.controls.append(v)
            return add(v,x,y,w,32)
        def slider(y,lo,hi,val):
            v=A.NSSlider.sliderWithValue_minValue_maxValue_target_action_(val,lo,hi,self,"adjust:")
            self.controls.append(v)
            return add(v,758,y,248,24)
        icon=A.NSImage.alloc().initWithContentsOfFile_(str(Path(__file__).parent/"assets"/"Camera-BW.icns"))
        self.header_icon=add(A.NSImageView.alloc().init(),14,652,42,42)
        self.header_icon.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
        self.header_icon.setImage_(icon or A.NSApplication.sharedApplication().applicationIconImage())
        self.title=text("Black & white negative",63,654,675,30,19,True)
        self.title.setMaximumNumberOfLines_(1)
        self.title.setLineBreakMode_(A.NSLineBreakByTruncatingMiddle)
        self.scan=text("Scan exposure  ·  Select FB+F to check the shutter speed.",18,628,720,24,13,True)
        self.headroom=text("Keep the light, ISO and aperture fixed when changing shutter speed.",18,607,720,21,12)
        self.canvas=add(Canvas.alloc().initWithFrame_(box(0,0,720,393)),18,209,720,393)
        self.canvas.owner=self
        self.canvas.area=self.canvas.picture=self.canvas.start=None
        self.hint=text("Open a RAW or HEIF negative",210,358,450,42,18,True)
        self.hint.setTextColor_(A.NSColor.whiteColor())
        self.status=text("Open a negative, then select a clear area of developed film to measure film base plus fog (FB+F).",18,5,720,44)
        self.hist=add(BWHistogram.alloc().initWithFrame_(box(0,0,720,108)),18,89,720,108)
        self.hist.configure(self)
        self.zoomHelp=text("",18,163,720,24,13)
        self.zoomHelp.setHidden_(True)
        self.histMode=add(A.NSPopUpButton.alloc().initWithFrame_pullsDown_(box(0,0,174,30),False),564,17,174,30)
        self.histMode.addItemsWithTitles_(["Histogram · Density","Histogram · Output"])
        self.histMode.setAccessibilityLabel_("Histogram mode")
        self.histMode.setToolTip_("Show net film density or rendered output. This does not change inversion or export.")
        self.histMode.setTarget_(self)
        self.histMode.setAction_("adjust:")
        self.histMode.setHidden_(True)
        self.controls.append(self.histMode)
        row=add(A.NSView.alloc().initWithFrame_(box(0,0,720,34)),18,50,720,34)
        def field(view,x,width,mask=0):
            view.setFrame_(box(x,2,width,30))
            view.setAutoresizingMask_(mask)
            row.addSubview_(view)
            return view
        self.method=field(A.NSPopUpButton.alloc().initWithFrame_pullsDown_(box(0,0,180,30),False),0,180)
        self.method.addItemsWithTitles_(["Density","Linear inversion"])
        self.method.setAccessibilityLabel_("Inversion method")
        self.method.setTarget_(self)
        self.method.setAction_("adjust:")
        self.gammaLabel=field(A.NSTextField.labelWithString_("Film gamma   0.60"),192,122)
        self.gammaLabel.setFrame_(box(192,8,122,19))
        self.filmGamma=field(A.NSSlider.sliderWithValue_minValue_maxValue_target_action_(
            bw.DEFAULT_FILM_GAMMA,bw.MIN_FILM_GAMMA,bw.MAX_FILM_GAMMA,self,"adjust:"),318,283,A.NSViewWidthSizable)
        self.filmGamma.setAccessibilityLabel_("Film gamma")
        self.filmGamma.setToolTip_("Slope of the film density curve. Higher values brighten most midtones.")
        self.gammaReset=field(A.NSButton.buttonWithTitle_target_action_("Reset gamma",self,"resetGamma:"),605,115,A.NSViewMinXMargin)
        self.controls.extend((self.method,self.filmGamma,self.gammaReset))
        self.compRow=add(A.NSView.alloc().initWithFrame_(box(0,0,720,32)),18,85,720,32)
        self.compRow.setHidden_(True)
        row=self.compRow
        self.compCheck=field(A.NSButton.checkboxWithTitle_target_action_("HEIF compensation",self,"adjust:"),4,180)
        self.compCheck.setState_(1)
        self.compCheck.setToolTip_("Apply the tone curve fitted to Valoi 915 after inversion. Clear to compare.")
        self.compSlider=field(A.NSSlider.sliderWithValue_minValue_maxValue_target_action_(
            100,0,100,self,"adjust:"),192,460,A.NSViewWidthSizable)
        self.compSlider.setAccessibilityLabel_("HEIF compensation strength in percent")
        self.compLabel=field(A.NSTextField.labelWithString_("100%"),658,58,A.NSViewMinXMargin)
        self.compLabel.setFrame_(box(658,8,58,19))
        self.compLabel.setAlignment_(A.NSTextAlignmentRight)
        self.controls.extend((self.compCheck,self.compSlider))
        self.hist.setHidden_(True)
        text("1   Negative and film base",760,654,260,26,16,True)
        self.open=btn("Open scan…","open",752,612,116)
        self.contacts=btn("Contact sheet…","contacts",868,612,144)
        self.browser=None
        self.ref=btn("Separate FB+F…","ref",752,577,130)
        self.ref.setToolTip_("Open a separate FB+F RAW taken with the same camera settings and light.")
        self.flat=None
        self.flatButton=btn("Flat field…","flat",882,577,130)
        self.flatButton.setToolTip_("Correct uneven light with a RAW of the bare light source. Use the same camera, lens, focus, aperture and light.")
        self.perspective=A.NSButton.checkboxWithTitle_target_action_("Auto perspective",self,"perspectiveChanged:")
        self.perspective.setState_(1)
        self.perspective.setToolTip_("Use four film edges after FB+F. Switching resets the crop and straightening.")
        add(self.perspective,760,578,148,30)
        self.autoFrame=A.NSButton.checkboxWithTitle_target_action_("Auto frame",self,"frameChanged:")
        self.autoFrame.setState_(1)
        self.autoFrame.setToolTip_("Keep the film border and a small margin, then orient for landscape. Switch before selecting FB+F.")
        add(self.autoFrame,908,578,110,30)
        self.controls.append(self.autoFrame)
        self.controls.append(self.perspective)
        self.pick=btn("Select FB+F in image","pick",752,542,260)
        self.info=text("Use an unmarked film edge or a reference shot with the same lighting and exposure.",760,466,250,72,12)
        text("2   Frame",760,436,95,25,16,True)
        self.level=A.NSButton.checkboxWithTitle_target_action_("Straighten",self,"levelChanged:")
        self.level.setState_(1)
        add(self.level,855,438,155,25)
        self.controls.append(self.level)
        self.crop=btn("Crop","crop",752,399,88)
        self.accept=btn("Use crop","accept",752,364,260)
        self.useBase=btn("Use FB+F","accept",752,506,260)
        self.spread=text("",760,465,250,40,12)
        self.suggestion=None
        self.reset=btn("Reset","reset",840,399,76)
        self.rotate=btn("Turn 90°","rotate",916,399,96)
        text("3   Positive",760,340,250,24,16,True)
        self.blackReset=btn("Reset black","resetBlack",888,337,124)
        self.blackLabel=text("Black point    ΔD 0.000",760,316,250)
        self.black=slider(292,-.3,.6,0)
        self.black.setToolTip_("Set the shadow threshold. Soft clipping rounds the transition. Zero uses the measured FB+F.")
        self.powerlabel=text("Midtones",760,262,178)
        self.autoMid=btn("Auto","autoMidtones",938,260,74)
        self.autoMid.setToolTip_("Estimate midtones again using the current black and white points.")
        self.power=slider(237,.4,2.5,1)
        self.endlabel=text("White point  ·  net density",760,206,250)
        self.end=slider(178,.01,4,1)
        self.soft=A.NSButton.checkboxWithTitle_target_action_("Soft clipping",self,"adjust:")
        self.soft.setState_(1)
        self.soft.setToolTip_("Ease into black and white over 10% of the density range on each side of both points.")
        add(self.soft,760,139,126,25)
        self.controls.append(self.soft)
        self.toneReset=btn("Reset tones","resetTones",888,136,124)
        self.toneReset.setToolTip_("Restore black to FB+F and estimate white and midtones for this crop.")
        self.stats=text("Grayscale  ·  Gray Gamma 2.2",760,69,250,60,12)
        self.outputFormat=add(A.NSPopUpButton.alloc().initWithFrame_pullsDown_(box(0,0,150,30),False),752,36,150,30)
        self.outputFormat.addItemsWithTitles_(list(bw.FORMATS))
        self.outputFormat.setToolTip_("Choose grayscale TIFF or JPEG (quality 95).")
        self.controls.append(self.outputFormat)
        self.save=btn("Save…","save",902,36,110)
        self.sidebar=[]
        for view in self.win.contentView().subviews():
            x,y=view.frame().origin
            if x>=752:
                # Keep related controls together, with extra space between groups.
                self.sidebar.append((view,x,y))
            elif view==self.histMode:
                view.setAutoresizingMask_(A.NSViewMinXMargin)
            elif view==self.canvas:
                view.setAutoresizingMask_(A.NSViewWidthSizable|A.NSViewHeightSizable)
            elif view==self.hint:
                view.setAutoresizingMask_(A.NSViewMinXMargin|A.NSViewMaxXMargin|A.NSViewMinYMargin|A.NSViewMaxYMargin)
            elif view==self.header_icon:
                view.setAutoresizingMask_(A.NSViewMinYMargin)
            else:
                view.setAutoresizingMask_(A.NSViewWidthSizable|(A.NSViewMinYMargin if y>600 else 0))
        self.update()
        self.win.center()

    def windowDidResize_(self,notification):
        if not hasattr(self,"sidebar"):
            return
        width,height=self.win.contentView().bounds().size
        for v,x,y in self.sidebar:
            fraction=1 if y>=466 else .67 if y>=364 else .33 if y>=136 else 0
            v.setFrameOrigin_((x+width-1030,y+round((height-700)*fraction)))
        self.hist.setNeedsDisplay_(True)
        self.canvas.fit()
        self.schedulePreview()

    def windowDidChangeBackingProperties_(self,notification):
        if hasattr(self,"sidebar"):
            self.schedulePreview()

    @objc.python_method
    def schedulePreview(self):
        if self.c is not None:
            NSObject.cancelPreviousPerformRequestsWithTarget_selector_object_(self,"resizePreview:",None)
            self.performSelector_withObject_afterDelay_("resizePreview:",None,.15)

    def resizePreview_(self,s):
        if self.c is not None and not self.mode and not self.busy and self.win.isVisible():
            self.resizingPreview=True
            try:
                self.preview()
            finally:
                self.resizingPreview=False

    @objc.python_method
    def update(self):
        phone=getattr(self.c,"heif",False)
        self.ref.setHidden_(phone)
        self.flatButton.setHidden_(phone)
        self.flatButton.setTitle_("Flat field…" if self.flat is None else "Remove flat field")
        self.perspective.setHidden_(not phone)
        self.autoFrame.setHidden_(not phone)
        self.pick.setTitle_("Cancel FB+F" if self.mode=="FB+F" else "Select FB+F in image")
        for v in self.controls:
            ready=(v in (self.open,self.contacts) or (self.c is not None and v in (self.ref,self.pick,self.crop,self.reset,self.rotate))
                   or (self.d is not None and not self.mode))
            if v in (self.compCheck,self.compSlider):
                ready=phone and self.d is not None and not self.mode and (v==self.compCheck or bool(self.compCheck.state()))
            if v==self.autoFrame:
                ready=phone and self.mode in (None,"FB+F") and self.f is None
            if v==self.perspective:
                ready=phone and (not self.mode or (self.mode=="FB+F" and self.f is None))
            if v==self.flatButton:
                ready=self.c is not None and not phone and not self.mode
            if v==self.method:
                ready=not self.mode
            if v in (self.filmGamma,self.gammaReset):
                ready=not self.mode and self.film_gamma() is not None
            if v==self.level:
                ready=self.d is not None
            if v==self.useBase:
                ready=self.mode=="FB+F" and self.suggestion is not None
                v.setHidden_(not ready)
                self.spread.setHidden_(not ready)
                self.info.setHidden_(ready)
            if v==self.accept:
                ready=self.mode=="the crop" and self.suggestion is not None
                v.setHidden_(not ready)
            v.setEnabled_(ready and not self.busy)
        for label,control in ((self.gammaLabel,self.filmGamma),(self.compLabel,self.compSlider)):
            label.setEnabled_(control.isEnabled())
            label.setTextColor_(A.NSColor.labelColor() if control.isEnabled() else A.NSColor.disabledControlTextColor())
        if self.browser is not None:
            self.browser.controls()

    @objc.python_method
    def run(self,fn,done,reference=False):
        self.busy=True
        self.update()
        self.status.setStringValue_("Working…")
        def finish(result,error):
            self.busy=False
            try:
                if error: raise error
                done(result)
            except Exception as exc:
                if reference:
                    self.scan_error(str(exc))
                self.status.setStringValue_(str(exc))
            self.update()
        def work():
            try: result=fn()
            except Exception as error: AppHelper.callAfter(finish,None,error)
            else: AppHelper.callAfter(finish,result,None)
        Thread(target=work,daemon=True).start()

    @objc.python_method
    def choose(self,reference=False):
        p=A.NSOpenPanel.openPanel()
        p.setAllowedFileTypes_(["cr2","cr3","nef","arw","dng","orf","rw2","raf","pef"]+([] if reference else list(heif.EXTENSIONS)))
        if p.runModal()==A.NSModalResponseOK:
            return Path(p.URL().path())

    def open_(self,s):
        path=self.choose()
        if path:
            self.open_path(path)

    def contacts_(self,s):
        if self.browser is None:
            self.browser=ContactWindow.alloc().init()
            self.browser.build(self)
        self.browser.show()

    @objc.python_method
    def open_path(self,path,rotated=False):
        flat=self.flat
        def work():
            c=bw.read(path,rotated)
            note=""
            if flat is not None and not getattr(c,"heif",False):
                try:
                    note=self.flat_note(flat,flatfield.apply(c,flat))
                except ValueError as error:
                    note=f"Flat field not applied. {error}"
            return c,note
        def done(result):
            c,note=result
            self.loaded(c,rotated)
            if note:
                self.status.setStringValue_(note+" Select FB+F.")
        self.run(work,done)

    @objc.python_method
    def flat_note(self,flat,known):
        note=f"Flat field {flat.path.name} corrects up to {flat.falloff:.2f} EV of falloff."
        return note if known else note+" Aperture unknown. Check that both shots used the same setting."

    def flat_(self,s):
        scan=self.c
        rotated=getattr(scan,"rotated",False)
        if self.flat is not None:
            def removed(_):
                self.flat=None
                self.loaded(scan,rotated)
                self.status.setStringValue_("Flat field removed. Select FB+F again.")
            self.run(lambda:flatfield.remove(scan),removed)
            return
        path=self.choose(reference=True)
        if path:
            self.apply_flat(path)

    @objc.python_method
    def apply_flat(self,path):
        scan=self.c
        def work():
            flat=flatfield.build(bw.read(path))
            return flat,flatfield.apply(scan,flat)
        def done(result):
            self.flat,known=result
            self.loaded(scan,getattr(scan,"rotated",False))
            self.status.setStringValue_(self.flat_note(self.flat,known)+" Select FB+F again.")
        self.run(work,done)

    def frameChanged_(self,s):
        if self.phoneSource is not None and self.f is None:
            self.loaded(self.phoneSource,self.phoneSource.rotated)

    @objc.python_method
    def loaded(self,c,rotated=False):
        phone=getattr(c,"heif",False)
        self.phoneSource=c if phone else None
        if phone and self.autoFrame.state():
            c=heif.auto_frame(c)
        self.c=c
        self.compRow.setHidden_(not phone)
        shift=33 if phone else 0
        self.hist.setFrameOrigin_((18,89+shift))
        width,height=self.win.contentView().bounds().size
        self.canvas.setFrame_(box(18,209+shift,width-310,height-307-shift))
        self.scan.setToolTip_(None)
        self.scan.setTextColor_(A.NSColor.labelColor())
        self.scan.setStringValue_("Scan exposure  ·  Select FB+F to check the shutter speed.")
        self.headroom.setStringValue_("Keep the light, ISO and aperture fixed when changing shutter speed.")
        self.headroom.setToolTip_(None)
        self.corrected=self.uncorrected=None
        if getattr(c,"heif",False):
            self.scan.setStringValue_("HEIF · Select a clear film edge for FB+F.")
            self.headroom.setStringValue_("Rendered luminance · RAW exposure advice unavailable.")
            self.title.setStringValue_(f"{c.path.name}     ·     HEIF")
        else:
            lens="Aperture unknown" if c.aperture is None else f"f/{c.aperture:g}"
            self.title.setStringValue_(f"{c.path.name}     ·     ISO {c.iso:g}     {lens}     {bw.shutter_text(c.seconds)}")
        self.title.setToolTip_(str(c.path))
        self.source_rect=self.full=self.rect=(0,0,c.linear.shape[1],c.linear.shape[0])
        self.turns=0
        self.thumbnail_key=self.thumbnail=None
        self.original=self.pending=self.suggestion=None
        self.angle=self.pending_angle=0.0
        self.f=self.d=self.mode=None
        self.black.setDoubleValue_(0)
        self.blackLabel.setStringValue_("Black point    ΔD 0.000")
        self.power.setDoubleValue_(1)
        self.info.setStringValue_("Select a clear, even film edge for FB+F. Avoid lettering and perforations.")
        self.stats.setStringValue_("Grayscale  ·  Gray Gamma 2.2")
        self.endlabel.setStringValue_("White point  ·  net density")
        self.powerlabel.setStringValue_("Midtones")
        self.hint.setHidden_(True)
        self.negative=Image.fromarray(np.sqrt(np.clip(sum(bw.planes(c))/float(sum(c.code_range)),0,1))*255)
        self.preview()
        if phone and c is not self.phoneSource:
            self.select("FB+F")
            return
        self.status.setStringValue_("Select FB+F. The negative is rotated 180° as on the contact sheet." if rotated else "Select FB+F. The full negative appears in the original sensor orientation for sampling.")
        if getattr(c,"heif",False):
            note="Full scan."
            if self.autoFrame.state():
                note="Film border unclear · Full scan retained."
            self.status.setStringValue_(note+" Select FB+F on a clear film edge.")
        self.update()

    def ref_(self,s):
        path=self.choose(reference=True)
        if path:
            self.measure_base(path=path)

    @objc.python_method
    def measure_base(self,rect=None,path=None):
        scan,angle=self.c,self.angle
        phone=getattr(scan,"heif",False)
        perspective=phone and bool(self.perspective.state())
        def work():
            known=True
            if path is not None:
                ref=bw.read(path)
                known=bw.match(scan,ref)
                if getattr(scan,"flat",None) is not None:
                    # Blank film may serve as both flat field and FB+F.
                    flatfield.apply(ref,scan.flat,same=True)
                h,w=scan.linear.shape
                area=(w//4,h//4,3*w//4,3*h//4)
            else:
                ref,area=scan,rect
            result=bw.check_base(ref,bw.sample_cells(area))
            original=bw.density(bw.transmission(scan,result[0]))
            if phone:
                processed=heif.rectify(original) if perspective else None
            else:
                processed=bw.straighten(original,angle)
            return result,original,processed,known
        source=path.name if path else "film edge"
        self.run(work,lambda args:self.setbase(source,*args),reference=True)

    @objc.python_method
    def scan_error(self,message):
        self.scan.setTextColor_(A.NSColor.systemRedColor())
        self.scan.setStringValue_("Scan  ·  "+message)
        self.scan.setToolTip_(message)
        self.headroom.setStringValue_("Sample rejected. Previous FB+F still active." if self.f is not None
                                      else "Sample rejected. Select a valid FB+F area or reference.")

    @objc.python_method
    def setbase(self,source,result,original,processed,known):
        f,state,message,details=result
        colors={"ok":A.NSColor.systemGreenColor(), "longer":A.NSColor.systemOrangeColor(),
                "caution":A.NSColor.systemOrangeColor(), "warning":A.NSColor.systemRedColor()}
        self.scan.setTextColor_(colors[state])
        self.scan.setStringValue_("Scan  ·  "+message)
        if not known:
            self.headroom.setStringValue_("Aperture unknown. Check that the scan and FB+F used the same aperture.")
            self.headroom.setToolTip_(details)
            self.scan.setTextColor_(A.NSColor.systemOrangeColor())
        else:
            self.headroom.setStringValue_(details)
            self.headroom.setToolTip_(None)
        self.scan.setToolTip_(message+" If you change shutter speed, keep the light, ISO and aperture fixed and recheck FB+F.")
        self.f=f
        self.thumbnail_key=None
        self.original=original
        if getattr(self.c,"heif",False):
            self.scan.setToolTip_(message)
            self.uncorrected=self.original
            self.corrected=processed
            self.apply_perspective()
            return
        self.d=processed
        r,g,b=bw.weights(f)*100
        self.info.setStringValue_(f"FB+F  ·  {source}\nR {r:.2f} %   G {g:.2f} %   B {b:.2f} %\nFull resolution · "
                                  +("Flat field corrected" if getattr(self.c,"flat",None) is not None else "Local RAW weights"))
        self.estimate_white()

    def perspectiveChanged_(self,s):
        if self.uncorrected is None:
            self.status.setStringValue_("Select FB+F to check perspective." if s.state() else "Perspective off. Select FB+F.")
            return
        if s.state() and self.corrected is None:
            data=self.uncorrected
            def ready(result):
                self.corrected=result
                self.apply_perspective()
            self.run(lambda:heif.rectify(data),ready)
            return
        self.apply_perspective()

    @objc.python_method
    def apply_perspective(self):
        enabled=self.perspective.state()
        active=enabled and self.corrected is not None
        self.d=self.original=self.corrected if active else self.uncorrected
        self.full=self.rect=(0,0,self.d.shape[1],self.d.shape[0])
        self.angle=0.0
        self.thumbnail_key=None
        state="Perspective correction applied" if active else ("Aligned or edges unclear · unchanged" if enabled else "Perspective off")
        self.info.setStringValue_(f"FB+F  ·  Film edge\nHEIF  ·  sRGB luminance\n{state}")
        self.estimate_white(note=state+". Check the frame before cropping. FB+F uses the uncorrected image.")

    @objc.python_method
    def selection_frame(self):
        return self.source_rect if self.mode=="FB+F" else self.full

    def pick_(self,s):
        self.select("FB+F")

    def levelChanged_(self,s):
        if self.mode=="the crop":
            self.mode=None
        self.select("the crop")

    def crop_(self,s):
        self.select("the crop")

    @objc.python_method
    def select(self,mode):
        self.mode=None if self.mode==mode else mode
        self.suggestion=self.pending=None
        self.pending_angle=0.0
        scan,data=self.c,self.original
        level=bool(self.level.state())
        if self.mode=="FB+F":
            self.run(lambda:bw.suggest_base(scan),self.base_ready)
        elif self.mode=="the crop" and data is not None:
            def work():
                angle=bw.frame_angle(data) if level else 0.0
                pending=bw.straighten(data,angle)
                return angle,pending,bw.suggest_crop(pending,angle)
            self.run(work,self.crop_ready)
        else:
            self.show_selection()

    @objc.python_method
    def base_ready(self,result):
        cells,edges=result
        if cells:
            self.suggestion=tuple(2*v for v in cells)
            edges=[tuple((2*x,2*y) for x,y in edge) for edge in edges]
        self.show_selection(edges=edges)

    @objc.python_method
    def crop_ready(self,result):
        self.pending_angle,self.pending,self.suggestion=result
        rotation="No reliable tilt detected. " if self.level.state() else ""
        if self.pending_angle:
            direction="counterclockwise" if self.pending_angle>0 else "clockwise"
            rotation=f"Straightening {abs(self.pending_angle):.2f}° {direction}. "
        self.show_selection(rotation=rotation)

    @objc.python_method
    def show_selection(self,edges=None,rotation=""):
        mode=self.mode
        self.preview()
        self.status.setStringValue_(f"Drag a rectangle to select {mode}. Click the same button again to cancel." if self.mode else "Selection canceled.")
        if self.suggestion:
            x,y,a,b=self.suggestion
            _,_,w,h=self.selection_frame()
            canvas=self.canvas
            u,v=canvas.area.origin
            sx,sy=canvas.area.size
            canvas.mark=(u+x*sx/w,v+y*sy/h,(a-x)*sx/w,(b-y)*sy/h)
            canvas.setNeedsDisplay_(True)
            if self.mode=="FB+F":
                canvas.edges=[tuple((u+px*sx/w,v+py*sy/h) for px,py in line) for line in edges]
                stats=bw.base_spread(self.c,bw.sample_cells(self.suggestion))
                cv=stats[:,0]*100
                self.useBase.setTitle_(f"Use FB+F  ·  {a-x} × {b-y}")
                self.spread.setStringValue_(
                    f"Pixel CV (%)    R {cv[0]:.2f}    G1 {cv[1]:.2f}\n"
                    f"G2 {cv[2]:.2f}    B {cv[3]:.2f}    Tile CV ≤ {100*stats[:,1].max():.2f}%")
                if getattr(self.c,"heif",False):
                    self.spread.setStringValue_(f"Luminance CV ≤ {cv.max():.2f}%  ·  Tile CV ≤ {100*stats[:,1].max():.2f}%")
                self.spread.setToolTip_("CV is standard deviation divided by mean. Tile CV measures variation across local averages.")
                self.status.setStringValue_("Teal lines mark the image edges. Check the yellow FB+F sample, then choose Use FB+F or draw a different rectangle.")
                self.update()
                return
            self.accept.setTitle_(f"Use crop  ·  {a-x} × {b-y}")
            self.status.setStringValue_(rotation+"The yellow frame includes a safety margin. Choose Use crop, drag a new frame or click Crop to cancel.")
        elif self.mode=="FB+F":
            self.status.setStringValue_("No reliable uniform border sample. Draw a rectangle on a clear film edge.")
        elif self.mode=="the crop":
            self.status.setStringValue_(rotation+"Draw a crop. Automatic cropping requires FB+F and at least three distinct film edges.")
        self.update()

    def accept_(self,s):
        if self.mode in ("the crop","FB+F") and self.suggestion is not None:
            self.selected(self.suggestion)

    @objc.python_method
    def selected(self,rect):
        try:
            if self.mode=="FB+F":
                self.measure_base(rect=rect)
            elif self.mode:
                x,y,a,b=rect
                if min(a-x,b-y)<32: raise ValueError("Select a larger area.")
                pending,angle=self.pending,self.pending_angle
                manual=rect!=self.suggestion
                _,_,width,height=self.full
                def work():
                    bounds=bw.film_bounds(pending) if manual and pending is not None else None
                    return bw.inset_crop(rect,(height,width),angle,bounds)
                def accepted(adjusted):
                    self.d,self.angle,self.rect=pending,angle,adjusted
                    note=""
                    if adjusted!=rect:
                        l,t,r,u=adjusted
                        note=f"Auto inset (px)  ·  left {l-x}   right {a-r}   top {t-y}   bottom {b-u}."
                    self.estimate_white(note=note)
                self.run(work,accepted)
        except ValueError as e:
            if self.mode=="FB+F":
                self.scan_error(str(e))
            self.suggestion=None
            self.update()
            self.status.setStringValue_(str(e)+" Try drawing the selection again.")

    def reset_(self,s):
        self.angle=0.0
        self.d=self.original
        self.rect=self.full
        self.estimate_white()

    def rotate_(self,s):
        self.mode=self.pending=None
        self.turns=(self.turns-1)%4
        self.preview()
        self.update()
        self.status.setStringValue_("Image rotated 90° clockwise.")

    def resetTones_(self,s):
        self.black.setDoubleValue_(0)
        self.power.setDoubleValue_(1)
        self.hist.source=None
        self.estimate_white(reset=True)

    @objc.python_method
    def estimate_white(self,reset=False,note=""):
        self.mode=self.pending=None
        data,rect=self.d,self.rect
        if data is None:
            self.preview()
            self.update()
            self.status.setStringValue_("Select FB+F to preview the positive.")
            return
        def work():
            try:
                end,median=bw.estimate_tones(data,rect)
                msg="Tones reset to the original values for this crop." if reset else "White point and midtones estimated from the crop. Drag the black, gray or white handles below the histogram to adjust tones."
            except ValueError as e:
                end,median=1.0,None
                msg=str(e)+" Temporary white point set to 1.0."
            return end,median,msg,histogram_data(data,rect,end)
        def ready(result):
            end,self.toneMedian,msg,hist=result
            self.end.setMaxValue_(max(3.0,end*1.25))
            self.end.setDoubleValue_(end)
            self.set_auto_midtones()
            self.hist.source,self.hist.rect=data,rect
            self.hist.low,self.hist.high,self.hist.bars=hist
            self.preview()
            self.status.setStringValue_(note or msg)
        self.run(work,ready)

    @objc.python_method
    def set_auto_midtones(self):
        power=bw.auto_midtones(self.toneMedian,self.end.doubleValue(),self.black.doubleValue(),
                               self.film_gamma(),bool(self.soft.state()),self.compensation())
        self.power.setDoubleValue_(power)

    def autoMidtones_(self,s):
        self.set_auto_midtones()
        self.preview()
        self.status.setStringValue_("Midtones estimated. Drag the gray handle to fine-tune.")

    def resetBlack_(self,s):
        self.black.setDoubleValue_(0)
        self.preview()
        self.status.setStringValue_("Black point reset to FB+F. White point and midtones are unchanged.")

    @objc.python_method
    def compensation(self):
        if getattr(self.c,"heif",False) and self.compCheck.state():
            return round(self.compSlider.doubleValue())
        return 0

    @objc.python_method
    def film_gamma(self):
        return round(self.filmGamma.doubleValue(),2) if self.method.indexOfSelectedItem()==1 else None

    def resetGamma_(self,s):
        self.filmGamma.setDoubleValue_(bw.DEFAULT_FILM_GAMMA)
        self.adjust_(self.filmGamma)

    def adjust_(self,s):
        if s in (self.compCheck,self.compSlider):
            self.compLabel.setStringValue_(f"{round(self.compSlider.doubleValue())}%")
            self.update()
        if s in (self.method,self.filmGamma):
            self.gammaLabel.setStringValue_(f"Film gamma   {self.filmGamma.doubleValue():.2f}")
            self.update()
            if self.c is None:
                return
        self.preview()
        if s==self.black:
            self.status.setStringValue_("Check the Black percentage for clipped shadows. Reset black returns to FB+F.")

    @objc.python_method
    def preview(self):
        scale=self.win.backingScaleFactor()
        target=tuple(max(1,round(v*scale)) for v in self.canvas.bounds().size)
        hidden=bool(self.mode) or self.d is None
        self.hist.setHidden_(hidden)
        self.zoomHelp.setHidden_(not self.mode)
        self.histMode.setHidden_(hidden)
        self.status.setFrameSize_((self.hist.frame().size.width-(0 if hidden else 180),44))
        if hidden:
            self.hist.cancelOutput()
        if self.d is None:
            self.hist.source=None
        if self.mode:
            im=self.negative
            if self.mode=="the crop" and self.original is not None and self.original is self.corrected:
                im=Image.fromarray(255*np.clip(10**(-.5*self.original),0,1))
            if self.mode=="the crop" and self.pending_angle:
                im=im.rotate(self.pending_angle,resample=Image.Resampling.BICUBIC)
        elif self.d is None:
            im=self.negative if self.rect==self.full else self.negative.crop(tuple(round(v/2) for v in self.rect))
        else:
            d=bw.region(self.d,self.rect)
            e,p=self.end.doubleValue(),self.power.doubleValue()
            limit=min(.6,e-.001)
            black=min(self.black.doubleValue(),limit)
            self.black.setMaxValue_(limit)
            self.black.setDoubleValue_(black)
            soft=bool(self.soft.state())
            low,high=bw.clip_limits(black,e,soft)
            self.hist.refresh(self.d,self.rect,black,p,e,self.film_gamma(),self.compensation(),soft,self.histMode.indexOfSelectedItem()==1)
            self.blackLabel.setStringValue_(f"Black point    ΔD {black:.3f}")
            self.endlabel.setStringValue_(f"White point    ΔD {e:.3f}")
            self.powerlabel.setStringValue_(f"Midtone exponent    {p:.2f}")
            h,w=d.shape
            if self.turns%2: w,h=h,w
            # Keep only a display-sized image between slider updates. Compute
            # clipping on all sites, and only when its threshold changes.
            key=(id(self.d),self.rect,self.turns,target)
            if self.thumbnail_key!=key:
                im=Image.fromarray(d)
                im.thumbnail(target[::-1] if self.turns%2 else target,Image.Resampling.BILINEAR)
                self.thumbnail=np.rot90(np.asarray(im),self.turns)
                self.thumbnail_key=key
                self.last_black=self.last_white=None
            if self.last_black!=low:
                self.pct_black=100*np.count_nonzero(d<=low)/d.size
                self.last_black=low
            if self.last_white!=high:
                self.pct_white=100*np.count_nonzero(d>=high)/d.size
                self.last_white=high
            self.stats.setStringValue_(f"{w} × {h} px   ·   Gray Gamma 2.2\nBlack {self.pct_black:.2f} %   White {self.pct_white:.2f} %")
            pixels=bw.render(self.thumbnail,e,p,black,self.film_gamma(),self.compensation(),soft)
            self.canvas.show(Image.fromarray(np.rint(pixels*255).astype('uint8')))
            return
        if not self.mode and self.turns:
            im=im.transpose([None,Image.Transpose.ROTATE_90,Image.Transpose.ROTATE_180,Image.Transpose.ROTATE_270][self.turns])
        if not self.mode:
            im=im.copy()
            im.thumbnail(target,Image.Resampling.BILINEAR)
        self.canvas.show(im.convert('L'))

    def save_(self,s):
        p=A.NSSavePanel.savePanel()
        fmt=str(self.outputFormat.titleOfSelectedItem())
        extensions=bw.FORMATS[fmt]
        p.setAllowedFileTypes_(list(extensions))
        gamma=self.film_gamma()
        suffix="_BW" if gamma is None else f"_BW_linear_{gamma:.2f}"
        soft=bool(self.soft.state())
        if soft:
            suffix+="_soft"
        if self.compensation():
            suffix+=f"_HEIF_{self.compensation()}"
        p.setNameFieldStringValue_(self.c.path.stem+suffix+"."+extensions[0])
        if p.runModal()==A.NSModalResponseOK:
            path=Path(p.URL().path())
            replace=path.exists()
            args=(path,self.d,self.rect,self.end.doubleValue(),self.power.doubleValue(),self.turns,self.black.doubleValue(),fmt,gamma,self.compensation())
            self.run(lambda:bw.export(*args,replace=replace,soft=soft),lambda _:self.status.setStringValue_(f"Saved  ·  {path}"))

    def showAbout_(self,sender):
        credits=A.NSAttributedString.alloc().initWithString_(
            "Christer Törnkvist\nChrister@borgasundsfotografiska.se\nGNU General Public License v3 (GPL 3)")
        A.NSApplication.sharedApplication().orderFrontStandardAboutPanelWithOptions_({
            "ApplicationName":NAME,
            "ApplicationVersion":VERSION,
            "Version":"",
            "Credits":credits,
        })

    def windowShouldClose_(self,s):
        if self.busy or (self.browser is not None and self.browser.writing):
            return False
        if self.browser is not None:
            self.browser.stop.set()
            self.browser.win.orderOut_(None)
        return True

    def applicationShouldTerminate_(self,app):
        return A.NSTerminateCancel if self.busy or (self.browser is not None and self.browser.writing) else A.NSTerminateNow

    def applicationShouldTerminateAfterLastWindowClosed_(self,app):
        return True


if __name__=="__main__":
    app=A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    owner=Window.alloc().init()
    owner.build()
    app.setDelegate_(owner)
    menu=A.NSMenu.alloc().init()
    appmenu=A.NSMenu.alloc().initWithTitle_(NAME)
    menu.addItemWithTitle_action_keyEquivalent_(NAME,None,"").setSubmenu_(appmenu)
    appmenu.addItemWithTitle_action_keyEquivalent_(f"About {NAME}","showAbout:","").setTarget_(owner)
    appmenu.addItem_(A.NSMenuItem.separatorItem())
    appmenu.addItemWithTitle_action_keyEquivalent_(f"Quit {NAME}","terminate:","q")
    viewmenu=A.NSMenu.alloc().initWithTitle_("View")
    menu.addItemWithTitle_action_keyEquivalent_("View",None,"").setSubmenu_(viewmenu)
    fullscreen=viewmenu.addItemWithTitle_action_keyEquivalent_("Toggle Full Screen","toggleFullScreen:","f")
    fullscreen.setKeyEquivalentModifierMask_(A.NSEventModifierFlagControl|A.NSEventModifierFlagCommand)
    app.setMainMenu_(menu)
    if len(sys.argv)>1 and sys.argv[1]=="--check-sheet":
        import contacts
        browser=ContactWindow.alloc().init()
        browser.build(owner)
        owner.browser=browser
        items=contacts.reopen(Path(sys.argv[2]),Path(sys.argv[3]))
        browser.restored(items)
        browser.win.setContentSize_((1152,760))
        assert browser.tiles[0][0].frame().size.width==274
        assert browser.win.collectionBehavior() & A.NSWindowCollectionBehaviorFullScreenPrimary
        browser.pick_(browser.tiles[0][0])
        assert browser.convert.isEnabled()
        browser.rotateButton.performClick_(None)
        assert browser.rotated!=items[0].rotated and browser.selected==0
        assert np.array_equal(browser.items[0].pixels,items[0].pixels[::-1,::-1])
        selected=browser.items[browser.selected]
        assert selected.rotated==browser.rotated
        owner.loaded(bw.read(selected.path,selected.rotated),selected.rotated)
        raw=bw.read(selected.path)
        source=owner.phoneSource or owner.c
        assert np.array_equal(source.linear,raw.linear[::-1,::-1] if selected.rotated else raw.linear)
        assert owner.c.path==selected.path and owner.d is None and owner.rect==owner.full
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"check.pdf"
            contacts.save(out,browser.items)
            restored=contacts.reopen(out,selected.path.parent)
            assert len(restored)==len(items) and restored[0].rotated==selected.rotated
            assert all(np.array_equal(a.pixels,b.pixels) for a,b in zip(restored,browser.items))
        print("Contact sheet OK",len(items),selected.path.name)
    elif len(sys.argv)>1 and sys.argv[1]=="--check":
        owner.loaded(bw.read(Path(sys.argv[2])))
        assert owner.win.styleMask() & A.NSWindowStyleMaskResizable
        assert owner.win.collectionBehavior() & A.NSWindowCollectionBehaviorFullScreenPrimary
        def wait_for_processing():
            import time
            deadline=time.monotonic()+120
            while owner.busy:
                if time.monotonic()>deadline:
                    raise RuntimeError("Processing timed out")
                A.NSRunLoop.currentRunLoop().runUntilDate_(A.NSDate.dateWithTimeIntervalSinceNow_(.01))
        if owner.phoneSource is not None and owner.c is not owner.phoneSource:
            assert owner.mode=="FB+F" and owner.f is None
        else:
            owner.pick_(None)
        wait_for_processing()
        owner.win.setContentSize_((1150,760))
        assert owner.canvas.bounds().size.width==owner.hist.bounds().size.width==840
        if owner.suggestion:
            x,y,r,b=owner.suggestion
            area=owner.canvas.area
            np.testing.assert_allclose(owner.canvas.mark,(
                area.origin.x+area.size.width*x/owner.full[2],
                area.origin.y+area.size.height*y/owner.full[3],
                area.size.width*(r-x)/owner.full[2],
                area.size.height*(b-y)/owner.full[3]))
        if sys.argv[4]=="auto":
            assert owner.useBase.isEnabled() and not owner.useBase.isHidden()
            print(owner.suggestion,owner.spread.stringValue())
            owner.accept_(None)
        else:
            owner.selected(tuple(map(int,sys.argv[4].split(","))))
        wait_for_processing()
        if getattr(owner.c,"heif",False):
            assert owner.ref.isHidden() and not owner.perspective.isHidden()
            assert not owner.compRow.isHidden() and owner.compensation()==100
            owner.compSlider.setDoubleValue_(42)
            owner.adjust_(owner.compSlider)
            owner.compCheck.performClick_(None)
            assert owner.compensation()==0 and not owner.compSlider.isEnabled()
            owner.compCheck.performClick_(None)
            assert owner.compensation()==42 and owner.compSlider.isEnabled()
            owner.compSlider.setDoubleValue_(100)
            owner.adjust_(owner.compSlider)
            corrected=owner.d
            owner.perspective.performClick_(None)
            wait_for_processing()
            assert owner.d is owner.uncorrected and owner.d.shape==owner.c.linear.shape
            owner.perspective.performClick_(None)
            wait_for_processing()
            assert owner.d is corrected
        else:
            assert owner.compRow.isHidden() and owner.compensation()==0
            assert owner.d.shape==owner.c.linear.shape
        owner.crop_(None)
        wait_for_processing()
        if sys.argv[5]=="auto":
            assert owner.accept.isEnabled() and not owner.accept.isHidden()
            print(owner.suggestion,owner.pending_angle)
            owner.accept_(None)
        else:
            owner.selected(tuple(map(int,sys.argv[5].split(","))))
        wait_for_processing()
        owner.rotate_(None)
        owner.rotate_(None)
        assert owner.save.isEnabled()
        automatic=owner.power.doubleValue()
        before=(owner.rect,owner.angle,owner.turns,owner.hist.points,owner.hist.high)
        base=owner.f.copy()
        owner.black.setDoubleValue_(-.1)
        owner.power.setDoubleValue_(.75)
        owner.end.setDoubleValue_(owner.end.maxValue())
        owner.adjust_(owner.end)
        owner.toneReset.performClick_(None)
        wait_for_processing()
        assert before==(owner.rect,owner.angle,owner.turns,owner.hist.points,owner.hist.high)
        assert owner.power.doubleValue()==automatic and owner.black.doubleValue()==0
        owner.power.setDoubleValue_(1.5)
        owner.autoMid.performClick_(None)
        assert owner.power.doubleValue()==automatic
        assert np.array_equal(base,owner.f)
        print(owner.scan.stringValue(),owner.headroom.stringValue())
        print(owner.info.stringValue(),owner.stats.stringValue())
        assert owner.soft.state()
        owner.soft.performClick_(None)
        assert not owner.soft.state()
        if "--hard" not in sys.argv:
            owner.soft.performClick_(None)
            assert owner.soft.state()
        if "--black" in sys.argv:
            owner.black.setDoubleValue_(float(sys.argv[sys.argv.index("--black")+1]))
            owner.adjust_(owner.black)
            print(owner.blackLabel.stringValue(),owner.stats.stringValue())
        assert owner.film_gamma() is None and not owner.filmGamma.isEnabled()
        assert not owner.gammaLabel.isEnabled() and not owner.gammaReset.isEnabled()
        if "--linear" in sys.argv:
            owner.method.selectItemAtIndex_(1)
            owner.adjust_(owner.method)
            assert owner.film_gamma()==.60 and owner.filmGamma.isEnabled() and owner.gammaLabel.isEnabled()
            owner.filmGamma.setDoubleValue_(.85)
            owner.adjust_(owner.filmGamma)
            assert owner.film_gamma()==.85
            owner.gammaReset.performClick_(None)
            assert owner.film_gamma()==.60
        if "--output-hist" in sys.argv:
            import time
            owner.histMode.selectItemAtIndex_(1)
            owner.adjust_(owner.histMode)
            deadline=time.monotonic()+60
            while owner.hist.job is not None:
                if time.monotonic()>deadline:
                    raise RuntimeError("Output histogram timed out")
                A.NSRunLoop.currentRunLoop().runUntilDate_(A.NSDate.dateWithTimeIntervalSinceNow_(.01))
            assert owner.hist.counts.sum()==bw.region(owner.d,owner.rect).size
            np.save(Path(sys.argv[3]).with_suffix(".npy"),owner.hist.counts)
            owner.histMode.selectItemAtIndex_(0)
            owner.adjust_(owner.histMode)
            assert not owner.hist.output and owner.hist.counts is None
        assert owner.outputFormat.titleOfSelectedItem()=="TIFF 16-bit"
        for fmt in (bw.FORMATS if "--formats" in sys.argv else ["TIFF 16-bit"]):
            owner.outputFormat.selectItemWithTitle_(fmt)
            out=Path(sys.argv[3])
            if fmt=="TIFF 8-bit":
                out=out.with_name(out.stem+"_8.tif")
            elif fmt=="JPEG":
                out=out.with_suffix(".jpg")
            bw.export(out,owner.d,owner.rect,owner.end.doubleValue(),owner.power.doubleValue(),owner.turns,owner.black.doubleValue(),str(owner.outputFormat.titleOfSelectedItem()),owner.film_gamma(),owner.compensation(),soft=bool(owner.soft.state()))
    else:
        owner.win.makeKeyAndOrderFront_(None)
        app.activateIgnoringOtherApps_(True)
        AppHelper.runEventLoop()
