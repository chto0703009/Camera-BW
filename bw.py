# SPDX-License-Identifier: GPL-3.0-or-later
"""Two-point B&W inversion from the original visible RGGB mosaic."""
from pathlib import Path
import math
import os
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from functools import lru_cache
import numpy as np
import tifffile
from camerabw import heif
from PIL import Image
from camerabw.exposure import (decode, POSITIONS, CHANNELS, FAIL_FRACTION,
                                 MIN_SIGNAL, PASS_MARGIN, format_shutter)

GRAY = Path('/System/Library/ColorSync/Profiles/Generic Gray Gamma 2.2 Profile.icc')


def read(path, rotated=False):
    if heif.supported(path):
        return heif.read(path,rotated)
    c = decode(path, preserve_negative=True)
    # Convert the probe's black-corrected linear fractions back to signed sensor DN.
    for i, (r, k) in enumerate(POSITIONS):
        c.linear[r::2, k::2] *= c.code_range[i]
    if rotated:
        c.linear = c.linear[::-1, ::-1]
    c.rotated = rotated
    return c


def site_positions(c):
    """Locate R, G1, G2, B after a physical 180 degree flip, including odd edges."""
    if not getattr(c, 'rotated', False):
        return POSITIONS
    h,w=c.linear.shape
    return tuple(((h-1-r)%2,(w-1-k)%2) for r,k in POSITIONS)


def sample_cells(rect):
    """Only sample complete Bayer cells inside a visible-pixel selection."""
    x,y,a,b=rect
    return (x+1)//2,(y+1)//2,a//2,b//2


def planes(c, rect=None, data=None):
    data = c.linear if data is None else data
    h, w = np.array(c.linear.shape)//2
    x, y, a, b = rect or (0, 0, w, h)
    if not (0 <= x < a <= w and 0 <= y < b <= h):
        raise ValueError("Keep the selection inside the image.")
    return [data[2*y+r:2*b:2, 2*x+k:2*a:2] for r,k in site_positions(c)]


def match(c, ref):
    if not math.isclose(c.seconds, ref.seconds, rel_tol=1e-6):
        raise ValueError(f"Scan {shutter_text(c.seconds)}, reference {shutter_text(ref.seconds)}. "
                         "Rescan FB+F at the same shutter speed as the negative.")
    known = c.aperture is not None and ref.aperture is not None
    if (c.body != ref.body or c.linear.shape != ref.linear.shape or c.iso != ref.iso or
            (known and not math.isclose(c.aperture, ref.aperture, rel_tol=1e-6))):
        raise ValueError("The FB+F reference must match the camera, image size, ISO, shutter speed and aperture.")
    if c.sha256 == ref.sha256:
        raise ValueError("This is the same image. Select the film edge in the preview.")
    return known


# Nominal camera dial values, shortest to longest. EXIF times may be rounded.
SHUTTERS = tuple(1/n for n in (8000,6400,5000,4000,3200,2500,2000,1600,1250,1000,
    800,640,500,400,320,250,200,160,125,100,80,60,50,40,30,25,20,15,13,10,8,6,5,4)) + (
    .3,.4,.5,.6,.8,1,1.3,1.6,2,2.5,3.2,4,5,6,8,10,13,15,20,25,30)


def shutter_text(t):
    return f"{t:g} s" if t>.251 else format_shutter(t)


def scan_advice(seconds, margins, clipped, weak=False, uneven=False):
    """Report a trial shutter with unchanged light, ISO and aperture."""
    i=int(np.argmin(margins))
    margin=margins[i]
    current=shutter_text(seconds)
    detail=f"{CHANNELS[i]} headroom {margin:.3f} EV"
    def trial(n):
        pos=min(range(len(SHUTTERS)),key=lambda j: abs(math.log2(SHUTTERS[j]/seconds)))
        target=seconds*2**(n/3)
        if abs(math.log2(SHUTTERS[pos]/seconds))<.14 and 0<=pos+n<len(SHUTTERS):
            target=SHUTTERS[pos+n]
        return target
    def change(n):
        target=trial(n)
        return f"{current} → {shutter_text(target)} ({n/3:+.2f} EV). Recheck FB+F."
    if max(clipped)>=FAIL_FRACTION:
        j=int(np.argmax(clipped))
        # Saturation conceals the peak. Offer a test step, never an exact correction.
        return "warning",f"{CHANNELS[j]} clipped {100*clipped[j]:.3f}%. Try a shorter scan. "+change(-3 if clipped[j]>.1 else -2)
    if uneven:
        return "warning","Uneven FB+F. Select a uniform clear patch before judging scan exposure."
    if margin<PASS_MARGIN:
        if not weak and max(clipped)==0:
            return "caution",f"{detail}. No clipping in FB+F. {shutter_text(trial(-1))} would give more headroom."
        return "warning",f"{detail}. Shorten scan. "+change(-1)
    if weak:
        if margin<1+PASS_MARGIN+.10:
            return "warning","Weak channel with limited headroom. Check the light and FB+F selection."
        return "warning","Very weak FB+F. Check the sample and light, then try a longer scan. "+change(3)
    # Reserve 0.10 EV beyond the pass limit for a predicted increase.
    steps=min(6,math.floor(3*(margin-PASS_MARGIN-.10)))
    while steps>0:
        candidate=seconds*2**(steps/3)
        nominal=trial(steps)
        if margin-math.log2(max(candidate,nominal)/seconds)>=PASS_MARGIN:
            break
        steps-=1
    if steps==1 and max(clipped)==0:
        return "ok",f"{current} looks good. {shutter_text(trial(1))} is optional (+⅓ EV). {detail}."
    if steps>0:
        return "longer",f"{detail}. Try a longer scan. "+change(steps)
    return "ok",f"Keep {current}. {detail}. No channel exceeds the clipping threshold."


def check_base(c,rect):
    if getattr(c,"heif",False):
        x,y,a,b=rect
        patch=c.linear[2*y:2*b,2*x:2*a]
        if min(patch.shape)<16:
            raise ValueError("Select a larger film edge sample.")
        lo,med,hi=np.percentile(patch,[5,50,95])
        if med<64 or hi-lo>.25*med:
            raise ValueError("Select a clear, even film edge.")
        clipped=hi>=65534
        message="HEIF · Bright sample may be clipped." if clipped else "HEIF · Film base measured."
        return np.full(4,med),("caution" if clipped else "ok"),message,"Rendered luminance · RAW exposure advice unavailable."
    values,margins,clipped=[],[],[]
    weak=uneven=False
    # Flat field changes levels, never saturation. Judge clipping, headroom and
    # signal strength on the sensor values and FB+F on the corrected values.
    measured=planes(c,rect,getattr(c,"sensor",None))
    for p,q,limit in zip(planes(c,rect),measured,c.code_range):
        if min(p.shape)<8:
            raise ValueError("Select a larger area on the film edge.")
        lo,med,hi=np.percentile(p,[5,50,95],method="hazen")
        signal,peak=np.percentile(q,[50,99.9],method="hazen")
        weak |= signal < limit*MIN_SIGNAL
        uneven |= hi-lo > .25*max(med,1) and signal>=limit*MIN_SIGNAL
        clipped.append(float(np.mean(q>=limit)))
        margins.append(math.log2(float(limit)/max(1.,float(peak))))
        values.append(float(med))
    if max(values)<=0:
        raise ValueError("No usable light signal. Check the light source and FB+F selection.")
    state,msg=scan_advice(c.seconds,margins,clipped,weak,uneven)
    if weak or uneven or max(clipped)>=FAIL_FRACTION:
        raise ValueError(msg)
    details="FB+F headroom (EV)    "+"    ".join(f"{ch} {m:.3f}" for ch,m in zip(CHANNELS,margins))
    if getattr(c,"white_level_fallback",False):
        details+="    ·    White level reference"
    return np.array(values),state,msg,details


def base(c,rect):
    return check_base(c,rect)[0]


def weights(f):
    return np.array([f[0], f[1]+f[2], f[3]]) / sum(f)


def transmission(c, f, rgb=None):
    """One grayscale sample per site, with local weighting in smooth areas."""
    f=np.asarray(f,dtype=np.float32)
    if f.shape!=(4,) or not np.all(np.isfinite(f) & (f>0)):
        raise ValueError("Check all four FB+F channel levels.")
    if getattr(c,"heif",False):
        return c.linear/f[0]
    weights4=f/f.sum()
    if rgb is not None:
        w=np.asarray(rgb,dtype=float)
        if w.shape!=(3,) or not np.isfinite(w).all() or w.min()<0 or not np.isclose(w.sum(),100):
            raise ValueError("Enter three nonnegative weights that add up to 100.")
        weights4=np.array([w[0],*(w[1]*f[1:3]/f[1:3].sum()),w[2]],dtype=np.float32)/100

    # Keep the actual measurement at each position. The local estimate uses
    # a symmetric 1:2:1 kernel on each axis, giving equal spatial support
    # to each Bayer phase before applying the signal weights.
    positions=site_positions(c)
    out=np.empty(c.linear.shape,dtype=np.float32)
    h=out.shape[0]
    for start in range(0,h,256):
        stop=min(start+256,h)
        rows=c.linear[max(0,start-1):min(h,stop+1)]
        raw=np.pad(rows,((int(start==0),int(stop==h)),(1,1)),mode='reflect')
        scaled=np.empty_like(raw,dtype=np.float32)
        for (r,k),base,weight in zip(positions,f,weights4):
            sl=np.s_[1-r::2,1-k::2]
            scaled[sl]=raw[sl]*(weight/base)
        across=(scaled[:,:-2]+scaled[:,2:])*.5+scaled[:,1:-1]
        mean=(across[:-2]+across[2:])*.5+across[1:-1]
        site=out[start:stop]
        for (r,k),base in zip(positions,f):
            site[r::2,k::2]=raw[1+r:-1:2,1+k:-1:2]/base
        # Fade out smoothing at fine detail. Above 2% local contrast use
        # the original normalized photosite, including one-pixel features.
        delta=site-mean
        blend=np.clip((np.abs(delta)/np.maximum(np.abs(mean),.001)-.005)/.015,0,1)
        np.copyto(site,mean+blend*delta,where=blend<1)
    return out


def density(t):
    return -np.log10(np.maximum(t, 1e-6))


def region(d, rect):
    x,y,a,b = rect
    return d[y:b,x:a]


def density_samples(d, rect):
    # Exclude the outer 5% of the crop, then use 4x4 medians to suppress isolated dust.
    p = region(d, rect)
    h,w = p.shape
    if min(h,w)<32:
        raise ValueError("The crop is too small.")
    y,x = h//20,w//20
    a,b = (h-2*y)//4,(w-2*x)//4
    tiles = p[y:y+4*a,x:x+4*b].reshape(a,4,b,4)
    return np.median(tiles, axis=(1,3))


def adaptive_white(samples, upper=99.9):
    """Limit a sparse highlight tail while retaining broad bright areas."""
    median, p95, p99, peak = np.percentile(samples,[50,95,99,upper])
    # Allow one more midtone-to-highlight interval above p95. Leave some
    # headroom even on flat frames and never go below the top 1% boundary.
    limit = max(p99, p95 + max(.10, p95 - median))
    return float(min(peak,limit))


def estimate_tones(d, rect):
    samples=density_samples(d,rect)
    endpoint = adaptive_white(samples)
    if not .01 < endpoint < 5.99:
        raise ValueError("Unable to estimate the white point. Check FB+F and crop out black borders.")
    return endpoint,float(np.median(samples))


def estimate(d,rect):
    return estimate_tones(d,rect)[0]


def auto_midtones(median,white,black=0.,film_gamma=None,soft=False,compensation=0):
    """Balance the automatic exponent against the HEIF curve’s midtone lift."""
    if median is None or not black < median < white:
        return 1.
    tone=float(_invert(median,white,1.,black,film_gamma,soft))
    if not 0 < tone < 1:
        return 1.
    power=float(np.clip(math.log(.5)/math.log(tone),.72,1.35))
    # Keep one quarter of the suggested lift without changing darkening.
    if power<1:
        power=1-(1-power)*.25
    if compensation:
        # The reference HEIF uses 1.25 at full compensation. Ease the
        # correction out for dark frames and when compensation is reduced.
        weight=compensation/100 * float(np.clip((tone-.20)/.20,0,1))
        power+=weight*max(0.,1.25-power)
    return round(power,2)


DEFAULT_FILM_GAMMA = .60
MIN_FILM_GAMMA, MAX_FILM_GAMMA = .20, 1.60
OUTPUT_GAMMA = 2.2


# Gray Gamma 2.2 output values, fitted to IMG_2074 and Valoi 915.
# The table holds 65536 big-endian unsigned 16-bit samples from black to white.
@lru_cache(maxsize=1)
def _heif_curve():
    return np.fromfile(Path(__file__).parent/'assets/heif-915.u16be',dtype=">u2").astype(float)/65535


def compensate(tones, strength):
    if not strength:
        return tones
    if not 0 <= strength <= 100:
        raise ValueError("HEIF compensation must be between 0 and 100 percent.")
    index=np.rint(np.clip(tones,0,1)*65535).astype(np.uint16)
    return tones+(strength/100)*(_heif_curve()[index]-tones)


@lru_cache(maxsize=101)
def gray_input(strength):
    """Tone before compensation that will appear as middle gray."""
    if not strength:
        return .5
    x=np.linspace(0,1,65536)
    return float(np.interp(.5,compensate(x,strength),x))


SOFT_WIDTH = .10  # fraction of the selected density span on either side of each point


def clip_limits(black,white,soft=False):
    margin=SOFT_WIDTH*(white-black) if soft else 0
    return black-margin,white+margin


def soft_fraction(x):
    """Round both corners of the unit ramp, preserving its central 80%."""
    # The correction has slope -1/2 at each corner and vanishes to sixth
    # order at the joins, keeping the toe smooth even at low output powers.
    r=np.minimum(1,np.abs(np.minimum(x,1-x))/SOFT_WIDTH)
    lift=(SOFT_WIDTH/8)*(1-r)**6*(1+2*r)
    return np.clip(x,0,1)+np.where(x<.5,lift,-lift)


def render(d, endpoint, power=1.0, black=0.0, film_gamma=None, compensation=0, soft=False):
    tones=_invert(d,endpoint,power,black,film_gamma,soft)
    return compensate(tones,compensation)


def _invert(d, endpoint, power, black, film_gamma, soft=False):
    """Map net density between the chosen black and white points."""
    if not black < endpoint or not power > 0:
        raise ValueError("Black point must be below white point and exponent must be positive.")
    if soft:
        fraction=soft_fraction((np.asarray(d,dtype=np.float64)-black)/(endpoint-black))
        if film_gamma is None:
            return fraction**power
    if film_gamma is None:
        return np.clip((d-black)/(endpoint-black),0,1)**power
    if not MIN_FILM_GAMMA <= film_gamma <= MAX_FILM_GAMMA:
        raise ValueError("Film gamma must be between 0.20 and 1.60.")
    # Convert density to relative exposure, then normalize in exposure space.
    # expm1 retains precision for closely spaced black and white points.
    scale=np.log(10)/film_gamma
    net=fraction*(endpoint-black) if soft else np.clip(np.asarray(d,dtype=np.float64),black,endpoint)-black
    exposure=np.expm1(net*scale)/np.expm1((endpoint-black)*scale)
    return exposure**(power/OUTPUT_GAMMA)


FORMATS = {"TIFF 16-bit": ("tif","tiff"), "TIFF 8-bit": ("tif","tiff"), "JPEG": ("jpg","jpeg")}


@contextmanager
def output_file(path,replace=False):
    """Only replace an approved destination after the new file closes successfully."""
    if replace:
        with TemporaryDirectory(dir=path.parent,prefix=".Camera-BW-") as directory:
            staged=Path(directory)/path.name
            with staged.open("xb") as stream:
                yield stream
            os.replace(staged,path)
    else:
        with path.open("xb") as stream:
            try:
                yield stream
            except Exception:
                path.unlink(missing_ok=True)
                raise


def export(path, d, rect, endpoint, power, turns, black=0.0, fmt="TIFF 16-bit", film_gamma=None, compensation=0, *, replace=False, soft=False):
    path=Path(path)
    if fmt not in FORMATS or path.suffix.lower()[1:] not in FORMATS[fmt]:
        raise ValueError("Choose a filename matching the selected format.")
    dtype=np.uint16 if fmt=="TIFF 16-bit" else np.uint8
    view=np.rot90(region(d,rect),turns)
    pixels=np.empty(view.shape,dtype=dtype)
    for y in range(0,len(view),256):
        tones=render(view[y:y+256],endpoint,power,black,film_gamma,compensation,soft)
        pixels[y:y+256]=np.rint(tones*np.iinfo(dtype).max)
    profile=GRAY.read_bytes()
    with output_file(path,replace) as stream:
        if fmt=="JPEG":
            Image.fromarray(pixels).save(stream,format="JPEG",quality=95,dpi=(360,360),icc_profile=profile)
            return
        tifffile.imwrite(stream,pixels,photometric='minisblack',resolution=(360,360),
                         resolutionunit='INCH',iccprofile=profile,metadata=None)


def inset_crop(rect, shape, angle=0, bounds=None):
    """Intersect with film limits and inverse-map corners to exclude rotation fill."""
    h,w=shape
    x,y,a,b=rect
    l,t,r,u=bounds or (0,0,w,h)
    x,y,a,b=max(0,x,l),max(0,y,t),min(w,a,r),min(h,b,u)
    if angle:
        c=math.cos(math.radians(angle))
        s=math.sin(math.radians(angle))
        # Pillow's inverse transform maps x,y to c*x-s*y, s*x+c*y about centre.
        # Limit only sides crossing the original image, with 2 px for bicubic support.
        xs=(x-w/2,a-w/2)
        ys=(y-h/2,b-h/2)
        def limits(n, offsets):
            lo=(2-n/2-min(offsets))/c+n/2
            hi=(n/2-2-max(offsets))/c+n/2
            return math.ceil(lo),math.floor(hi)
        x0,x1=limits(w,[-s*v for v in ys])
        y0,y1=limits(h,[s*v for v in xs])
        x,y,a,b=max(x,x0),max(y,y0),min(a,x1),min(b,y1)
    if min(a-x,b-y)<32:
        raise ValueError("Too little of the selection falls inside the image. Draw a larger frame.")
    return x,y,a,b


def film_bounds(d):
    """Propose an inner frame in Bayer cells. Leave acceptance to the operator."""
    h,w=d.shape
    if min(h,w)<128:
        return None

    def edge(view):
        # Look for clear base followed by sustained density on many scan lines.
        n,m=view.shape
        lines=view[n//8:7*n//8:max(1,n//512), :int(.14*m)]
        k=max(3,round(.002*m))
        blocks=lines[:,:lines.shape[1]//k*k].reshape(len(lines),-1,k)
        profile=np.median(blocks,axis=2)
        clear=(profile>-.09)&(profile<.06)
        dark=profile>.09
        hit=clear[:,:-4] & dark[:,2:-2] & dark[:,3:-1] & dark[:,4:]
        valid=hit.any(axis=1)
        if valid.mean()<.4:
            return None
        offsets=(hit[valid].argmax(axis=1)+1)*k
        if np.percentile(offsets,80)-np.percentile(offsets,20)>.035*m:
            return None
        # A corner can protrude past the central edge. Require support on
        # neighbouring lines, so individual scratches do not force a large inset.
        boundary=np.percentile(offsets,95)
        for group in np.array_split(offsets, min(16,len(offsets))):
            local=np.median(group)
            if local <= boundary+.025*m:
                boundary=max(boundary,local)
        return int(boundary)+max(2*k,round(.004*m))

    margins=[edge(v) for v in (d,d[:,::-1],d.T,d.T[:,::-1])]
    if margins.count(None)>1:
        return None
    # When one edge is off-sensor, keep a small guard on that side.
    l,r,t,b=[v if v is not None else max(2,round(.004*m))
             for v,m in zip(margins,(w,w,h,h))]
    return l,t,w-r,h-b


def suggest_crop(d,angle=0):
    bounds=film_bounds(d)
    if bounds is None:
        return None
    l,t,a,b=inset_crop(bounds,d.shape,angle)
    width,height=a-l,b-t
    # Snap near-35mm frames inward only. Preserve other formats.
    if abs(max(width,height)/min(width,height)/1.5-1)<.03:
        x,y=(3,2) if width>=height else (2,3)
        scale=min(width//x,height//y)
        l+=(width-x*scale)//2
        t+=(height-y*scale)//2
        width,height=x*scale,y*scale
    return l,t,l+width,t+height


def frame_angle(d):
    """Estimate clockwise film skew in degrees from clear-to-dense transitions."""
    if min(d.shape)<128:
        return 0.0
    angles=[]
    for view,sign in zip((d,d[:,::-1],d.T,d.T[:,::-1]),(-1,1,1,-1)):
        n,m=view.shape
        y=np.arange(n//10,9*n//10,max(1,n//650))
        p=view[y,:int(.14*m)]
        k=max(1,round(.0014*m))
        clear=(p[:,:-2*k]<.06)&(p[:,:-2*k]>-.09)
        hit=clear & (p[:,k:-k]>.09) & (p[:,2*k:]>.09)
        valid=hit.any(axis=1)
        x=hit.argmax(axis=1).astype(float)
        keep=valid
        # Reject perforations, dust and unrelated subject edges.
        for _ in range(5):
            if keep.mean()<.45 or np.ptp(y[keep])<.55*n:
                break
            slope,b=np.polyfit(y[keep],x[keep],1)
            err=np.abs(x-slope*y-b)
            keep=valid & (err<max(2,.0007*m,2.5*np.median(err[keep])))
        else:
            if keep.mean()>=.45 and np.median(err[keep])<max(1.5,.0015*m):
                angles.append(math.degrees(math.atan(sign*slope)))
    if len(angles)<3:
        return 0.0
    median=float(np.median(angles))
    if not .05<=abs(median)<=3 or sum(abs(a-median)<.20 for a in angles)<3:
        return 0.0
    return median


def straighten(d,angle):
    """Rotate a float density image once, keeping the original coordinate extent."""
    if not angle:
        return d
    from PIL import Image
    image=Image.fromarray(d.astype('float32',copy=False))
    return np.asarray(image.rotate(angle, resample=Image.Resampling.BICUBIC,fillcolor=0.0))


def _base_edge(view):
    """Fit the clear-to-image transition in local coordinates, from outside in."""
    n,m=view.shape
    # Combine adjacent scan lines to suppress grain and small edge markings.
    stride=max(1,n//180)
    rows=np.arange(n//10,9*n//10-stride,stride)
    band=max(10,int(.14*m))
    data=view[rows[0]:rows[-1]+stride,:band].reshape(len(rows),stride,band)
    profiles=np.median(data,axis=1)
    clear=(profiles>.88)&(profiles<1.10)
    hits=clear[:,:-5] & clear[:,1:-4] & clear[:,2:-3] & (profiles[:,4:-1]<.84) & (profiles[:,5:]<.84)
    ok=hits.any(axis=1)
    positions=hits.argmax(axis=1)+3
    if ok.mean()<.27:
        return None
    # Vote for a line across the edge. Restrict tilt to small scanning errors.
    y=rows+stride/2
    tol=max(2,m*.004)
    best=0
    for slope in np.linspace(-.06,.06,49):
        intercepts=(positions-slope*y)[ok]
        bins=np.rint(intercepts/tol).astype(int)
        counts=np.bincount(bins-bins.min())
        center=(counts.argmax()+bins.min())*tol
        mask=ok & (np.abs(positions-slope*y-center)<tol)
        if mask.sum()>best:
            best=mask.sum()
            chosen=mask
    if best<.27*len(rows) or np.ptp(y[chosen])<.36*n:
        return None
    slope,offset=np.polyfit(y[chosen],positions[chosen],1)
    if abs(slope)>.06 or not 1<offset+slope*n/2<.14*m:
        return None
    return float(slope),float(offset)


def _base_candidates(signal, phone=False):
    """Return an estimated frame and ranked clear border rectangles."""
    h,w=signal.shape
    if min(h,w)<96:
        return None,[]
    views=(signal,signal[:,::-1],signal.T,signal.T[:,::-1])
    # Estimate the common bright plateau from separate sides, not the brightest pixel.
    levels=[np.percentile(v[len(v)//6:5*len(v)//6,:max(6,v.shape[1]//12)],85)
            for v in views]
    anchor=float(np.median(levels))
    if anchor<1:
        return None,[]
    norm=signal/anchor
    sides=(norm,norm[:,::-1],norm.T,norm.T[:,::-1])
    if phone and min(h,w)>=160:
        lines=[heif.edge_line(density(v)) for v in sides]
        if sum(line is not None for line in lines)<3:
            # A dark holder can dominate the side strips after auto framing.
            # Retry with a bright percentile, retaining all sample checks.
            bright=float(np.percentile(signal,99))
            if bright>anchor:
                sides=tuple(v/bright for v in views)
                lines=[heif.edge_line(density(v)) for v in sides]
    else:
        lines=[_base_edge(v) for v in sides]
    if sum(line is not None for line in lines)<3:
        return None,[]
    # Missing edges are omitted. Only an observed edge may supply a sample.
    candidates=[]
    outline=[]
    for i,(v,line) in enumerate(zip(sides,lines)):
        if not line:
            continue
        n,m=v.shape
        slope,offset=line
        def xy(u,z):
            return ((z,u),(w-z,u),(u,z),(u,h-z))[i]
        outline.append((xy(0,offset),xy(n,offset+slope*n)))
        for j in range(13):
            start=round(n*(.13+.05*j))
            stop=start+round(n*.14)
            end=int(min(offset+slope*start,offset+slope*stop))-max(2,round(.003*m))
            if end<6:
                continue
            block=v[start:stop,:end]
            low,high=np.percentile(block,[5,95],axis=0)
            good=(low>.88)&(high<1.09)&((high-low)<.13)
            good[:max(1,round(.002*m))]=False
            runs=np.flatnonzero(np.diff(np.r_[False,good,False]))
            for a,b in runs.reshape(-1,2):
                pad=max(1,(b-a)//8)
                a,b=int(a+pad),int(b-pad)
                if b-a<4:
                    continue
                patch=block[:,a:b]
                lo,med,hi=np.percentile(patch,[1,50,99])
                if lo<.87 or hi>1.10 or hi-lo>.15:
                    continue
                x,y=xy(start,a)
                r,t=xy(stop,b)
                rect=(min(x,r),min(y,t),max(x,r),max(y,t))
                score=(hi-lo)+.45*abs(1-med)+.28/(b-a)
                candidates.append((score,rect))
    return outline, sorted(candidates)



def base_spread(c,rect):
    """Pixel CV, tile-mean CV and worst tile deviation, separately per Bayer plane."""
    stats=[]
    for p in planes(c,rect):
        h,w=p.shape
        if min(h,w)<8:
            raise ValueError("Select a larger area on the film edge.")
        mean=max(float(np.mean(p)),1.)
        # Keep every sample, including partial tiles at the far edges.
        ys=np.linspace(0,h,h//8+1,dtype=int)
        xs=np.linspace(0,w,w//8+1,dtype=int)
        totals=np.add.reduceat(np.add.reduceat(p,ys[:-1],axis=0,dtype=float),xs[:-1],axis=1)
        means=totals/np.outer(np.diff(ys),np.diff(xs))
        stats.append((float(np.std(p))/mean,float(np.std(means))/mean,
                      float(np.max(np.abs(means/mean-1)))))
    return np.array(stats)


def uniform_base(stats):
    return bool(np.all(stats<=np.array([.035,.013,.04])))


def suggest_base(c):
    """Find a single intact, low-variation area outside the estimated image."""
    raw=planes(c)
    step=max(1,max(raw[0].shape)//1000)
    signal=sum(p[::step,::step] for p in raw)
    lines,candidates=_base_candidates(signal,getattr(c,"heif",False))
    if not candidates:
        return None,None
    best=None
    for _,coords in candidates:
        rect=tuple(int(a*step) for a in coords)
        x,y,a,b=rect
        if min(a-x,b-y)<8 or (a-x)*(b-y)<256:
            continue
        stats=base_spread(c,rect)
        if not uniform_base(stats):
            continue
        try:
            check_base(c,rect)
        except ValueError:
            continue
        pixel,spatial,_=stats.max(axis=0)
        score=pixel+spatial+0.20/math.sqrt((a-x)*(b-y))
        if best is None or score<best[0]:
            best=(score,rect)
    if not best:
        return None,None
    return best[1],[tuple((x*step,y*step) for x,y in edge) for edge in lines]
