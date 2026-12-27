# SPDX-License-Identifier: GPL-3.0-or-later
"""Interactive density levels and a linear histogram of rendered output."""
from threading import Event, Thread
from PyObjCTools import AppHelper
import math
import bw
import numpy as np
import AppKit as A
import objc
from Foundation import NSMakeRect as box


def levels(black,power,white,film_gamma=None,compensation=0,soft=False):
    if soft:
        # Locate 50% gray even when it falls in a rounded shoulder.
        lo,hi=bw.clip_limits(black,white,True)
        target=bw.gray_input(compensation)
        for _ in range(40):
            mid=(lo+hi)/2
            if bw.render(mid,white,power,black,film_gamma,soft=True)<target:
                lo=mid
            else:
                hi=mid
        return black,(lo+hi)/2,white
    target=bw.gray_input(compensation)
    if film_gamma is None:
        return black,black+(white-black)*target**(1/power),white
    scale=math.log(10)/film_gamma
    mid=math.log1p(math.expm1(scale*(white-black))*target**(bw.OUTPUT_GAMMA/power))/scale
    return black,black+mid,white


def exponent(value,black,white,film_gamma=None,compensation=0,soft=False):
    fraction=float(bw.render(value,white,1,black,film_gamma,soft=soft))
    target=bw.gray_input(compensation)
    fraction=min(target**(1/2.5),max(target**(1/.4),fraction))
    return math.log(target)/math.log(fraction)


def histogram_data(data,rect,white):
    low,high=-.3,max(.8,white*1.25)
    crop=bw.region(data,rect)
    counts=np.zeros(700,dtype=np.int64)
    for row in range(0,len(crop),256):
        band=np.clip(crop[row:row+256],low,high)
        counts+=np.histogram(band,bins=700,range=(low,high))[0]
    return low,high,np.sqrt(counts/max(1,counts.max()))


def output_counts(crop,tones,cancel=None):
    """Count the high byte of each rounded 16-bit pixel, as in TIFF export."""
    counts=np.zeros(256,dtype=np.int64)
    for y in range(0,len(crop),128):
        if cancel is not None and cancel.is_set():
            return None
        values=bw.render(crop[y:y+128],*tones)
        codes=np.rint(values*65535).astype(np.uint16)
        counts+=np.bincount((codes>>8).ravel(),minlength=256)
    return counts


class BWHistogram(A.NSView):
    @objc.python_method
    def configure(self,owner):
        self.owner=owner
        self.source=self.drag=self.bars=None
        self.output=False
        self.job=self.output_key=self.counts=None
        self.density_tip="Drag the black, gray or white handle to set shadows, midtones or highlights. Double-click gray to reset the exponent to 1."
        self.setToolTip_(self.density_tip)
        self.setAccessibilityLabel_("Net density histogram")

    @objc.python_method
    def cancelOutput(self):
        if self.job is not None:
            self.job.set()
        self.job=self.output_key=self.counts=None

    @objc.python_method
    def updateOutput(self,crop,key,tones):
        if self.output_key==key:
            return
        self.cancelOutput()
        self.output_key=key
        step=max(1,int(np.sqrt(crop.size/150000)))
        self.counts=output_counts(crop[::step,::step],tones)
        if step==1:
            return
        # While dragging, display sampled pixels. Replace with exact counts
        # once the controls settle. Discard outdated results on the UI thread.
        job=self.job=Event()
        def finish(counts):
            if self.job is job:
                self.counts=counts
                self.job=None
                self.setNeedsDisplay_(True)
        def work():
            if not job.wait(.15):
                counts=output_counts(crop,tones,job)
                if counts is not None:
                    AppHelper.callAfter(finish,counts)
        Thread(target=work,daemon=True).start()

    @objc.python_method
    def refresh(self,data,rect,black,power,white,film_gamma=None,compensation=0,soft=False,output=False):
        if self.output!=output:
            self.output=output
            self.drag=None
            self.setToolTip_("Rendered grayscale values, 0 to 255. Adjust tones using the sliders." if output else self.density_tip)
            self.setAccessibilityLabel_("Output histogram" if output else "Net density histogram")
        if output:
            tones=(white,power,black,film_gamma,compensation,soft)
            self.updateOutput(bw.region(data,rect),(id(data),tuple(rect),tones),tones)
            self.setNeedsDisplay_(True)
            return
        self.cancelOutput()
        self.points=levels(black,power,white,film_gamma,compensation,soft)
        self.limits=bw.clip_limits(black,white,soft)
        if self.source is not data or self.rect!=rect or (self.drag is None and white>=self.high):
            self.source,self.rect=data,rect
            self.low,self.high,self.bars=histogram_data(data,rect,white)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def positions(self):
        width=self.bounds().size.width-20
        return [10+width*(v-self.low)/(self.high-self.low) for v in self.points]

    def drawRect_(self,rect):
        def gray(v):
            return A.NSColor.colorWithWhite_alpha_(v,1)
        gray(.11).setFill()
        A.NSRectFill(self.bounds())
        if self.output:
            if self.counts is None:
                return
            bars=self.counts/max(1,self.counts.max())
        else:
            bars=self.bars
        if bars is None:
            return
        gray(.22).setFill()
        width=self.bounds().size.width-20
        for x in np.linspace(10,width+10,5):
            A.NSRectFill(box(x,26,1,77))
        for y in (45,64,83):
            A.NSRectFill(box(10,y,width,1))
        path=A.NSBezierPath.bezierPath()
        path.moveToPoint_((10,26))
        for i,v in enumerate(bars):
            y=26+75*float(v)
            if self.output:
                path.lineToPoint_((10+i*width/256,y))
                path.lineToPoint_((10+(i+1)*width/256,y))
            else:
                path.lineToPoint_((10+(i+.5)*width/len(bars),y))
        path.lineToPoint_((width+10,26))
        path.closePath()
        gray(.78).setFill()
        path.fill()
        if self.output:
            attrs={A.NSFontAttributeName:A.NSFont.systemFontOfSize_(10),A.NSForegroundColorAttributeName:gray(.86)}
            for i,label in enumerate(("0","64","128","192","255")):
                text=A.NSString.stringWithString_(label)
                x=10+i*width/4-text.sizeWithAttributes_(attrs).width/2
                text.drawAtPoint_withAttributes_((x,1),attrs)
            if self.job is not None:
                A.NSString.stringWithString_("Sampling…").drawAtPoint_withAttributes_((18,89),attrs)
            return
        xs=self.positions()
        left,right=np.clip((np.asarray(self.limits)-self.low)*width/(self.high-self.low),0,width)
        A.NSColor.colorWithWhite_alpha_(0,.48).setFill()
        A.NSRectFillUsingOperation(box(10,26,left,77),A.NSCompositingOperationSourceOver)
        A.NSRectFillUsingOperation(box(10+right,26,width-right,77),A.NSCompositingOperationSourceOver)
        ramp=A.NSGradient.alloc().initWithStartingColor_endingColor_(gray(0),gray(1))
        ramp.drawInRect_angle_(box(10,17,width,8),0)
        for i,x in enumerate(xs):
            fill=gray((.01,.5,1)[i])
            edge=A.NSColor.systemTealColor() if i==self.drag else gray(1 if i==0 else .08)
            edge.setFill()
            A.NSRectFill(box(x-1,18,2,85))
            fill.setFill()
            A.NSRectFill(box(x-.5,18,1,85))
            mark=A.NSBezierPath.bezierPath()
            for j,(dx,y) in enumerate(((0,18),(-7,10),(-7,2),(7,2),(7,10))):
                (mark.lineToPoint_ if j else mark.moveToPoint_)((x+dx,y))
            mark.closePath()
            mark.fill()
            edge.setStroke()
            mark.setLineWidth_(1.5)
            mark.stroke()

    def mouseDown_(self,event):
        if self.output or self.owner.busy or self.owner.mode or self.bars is None:
            return
        x=self.convertPoint_fromView_(event.locationInWindow(),None).x
        xs=self.positions()
        self.drag=min(range(3),key=lambda i:abs(xs[i]-x))
        self.offset=xs[self.drag]-x if abs(xs[self.drag]-x)<=9 else 0
        if self.drag==1 and event.clickCount()==2:
            self.drag=None
            self.owner.power.setDoubleValue_(1)
            self.owner.adjust_(self.owner.power)
        else:
            self.mouseDragged_(event)

    def mouseDragged_(self,event):
        w=self.owner
        if self.drag is None or w.busy or w.mode:
            return
        x=self.convertPoint_fromView_(event.locationInWindow(),None).x+self.offset
        v=self.low+(self.high-self.low)*min(1,max(0,(x-10)/(self.bounds().size.width-20)))
        control=(w.black,w.power,w.end)[self.drag]
        if self.drag==1:
            v=exponent(v,w.black.doubleValue(),w.end.doubleValue(),w.film_gamma(),w.compensation(),bool(w.soft.state()))
        elif self.drag==2:
            v=max(w.black.doubleValue()+.001,v)
        control.setDoubleValue_(min(control.maxValue(),max(control.minValue(),v)))
        w.adjust_(control)

    def mouseUp_(self,event):
        if self.output:
            return
        self.drag=None
        if self.points[2]>=self.high:
            self.owner.preview()
        self.setNeedsDisplay_(True)
