# SPDX-License-Identifier: GPL-3.0-or-later
"""Rendered HEIF negatives and conservative four-edge perspective correction."""
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import numpy as np
from PIL import Image, ImageOps

EXTENSIONS = ("heic", "heif")


def supported(path):
    return Path(path).suffix.lower()[1:] in EXTENSIONS


def read(path, rotated=False):
    # Use the system HEIF codec, including color management for Display P3.
    path = Path(path).absolute()
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder)/"render.png"
        result = subprocess.run(
            ["/usr/bin/sips", "-m", "/System/Library/ColorSync/Profiles/sRGB Profile.icc",
             "-s", "format", "png", str(path), "--out", str(out)],
            capture_output=True, timeout=90)
        if result.returncode or not out.exists():
            raise ValueError("macOS could not decode this HEIF file.")
        with Image.open(out) as im:
            pixels = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
    # Invert the sRGB transfer curve. This cannot undo phone tone mapping.
    code = np.arange(256, dtype=np.float32)/255
    lut = 65535*np.where(code <= .04045, code/12.92, ((code+.055)/1.055)**2.4)
    signal = sum(weight*lut[pixels[:,:,i]] for i,weight in enumerate((.2126,.7152,.0722)))
    return SimpleNamespace(path=path, heif=True, rotated=rotated,
                           linear=signal[::-1,::-1] if rotated else signal,
                           code_range=(65535,)*4)


def film_bounds(signal):
    """Locate a bright film border against a dark holder, before FB+F."""
    h,w=signal.shape
    if min(h,w)<160:
        return None
    peak=np.percentile(signal[::max(1,h//500),::max(1,w//500)],99)
    if peak<64:
        return None

    def edge(view):
        n,m=view.shape
        rows=view[np.linspace(.08*n,.92*n,400).astype(int),:int(.46*m)]
        k=max(2,round(.0015*m))
        bright=rows>.22*peak
        hit=bright[:,:-k] & bright[:,k:]
        x=hit.argmax(axis=1)
        # Reject isolated reflections and edges lacking a dark outer margin.
        valid=hit.any(axis=1) & (x>=2*k)
        i=np.arange(len(x))
        valid &= (rows[i,np.maximum(0,x-16*k)]<.10*peak)
        central=valid[130:270]
        if central.mean()<.80:
            return None
        median=np.median(x[130:270][central])
        keep=valid & (abs(x-median)<.045*m)
        if keep[130:270].mean()<.75:
            return None
        return int(np.percentile(x[keep],2))

    sides=[edge(v) for v in (signal,signal[:,::-1],signal.T,signal.T[:,::-1])]
    if None in sides:
        return None
    l,r,t,b=sides
    margin=round(.02*min(w-l-r,h-t-b))
    return max(0,l-margin),max(0,t-margin),min(w,w-r+margin),min(h,h-b+margin)


def auto_frame(scan):
    """Return a lossless landscape view, retaining the original for opt-out."""
    bounds=film_bounds(scan.linear)
    if bounds is None:
        return scan
    x,y,r,b=bounds
    pixels=scan.linear[y:b,x:r]
    if pixels.shape[0]>pixels.shape[1]:
        pixels=np.rot90(pixels)
    return SimpleNamespace(**{**vars(scan),"linear":pixels})


def edge_line(view):
    """Fit x = slope*y + offset to sustained base-to-image transitions."""
    n,m = view.shape
    y = np.linspace(.22*n,.78*n,min(n//2,420)).astype(int)
    k = max(2,round(.002*m))
    # Phone scans may include a wide surround, especially along the long axis.
    # Search deeper only behind a dark surround to avoid interior scene edges.
    surround = np.median(view[y,:max(1,round(.04*m))]) > .3
    strip = view[y,:round((.36 if surround else .30)*m)]
    hit = ((np.abs(strip[:,:-4*k]) < .07) & (np.abs(strip[:,k:-3*k]) < .07)
           & (strip[:,2*k:-2*k] > .10) & (strip[:,3*k:-k] > .10)
           & (strip[:,4*k:] > .10))
    valid = hit.any(axis=1)
    if valid.mean() < .65:
        return None
    x = hit.argmax(axis=1) + 2*k
    # Score candidate lines from widely separated pairs to resist dust and lettering.
    ids = np.flatnonzero(valid)
    samples = ids[np.linspace(0,len(ids)-1,32).astype(int)]
    a,b = np.triu_indices(len(samples),10)
    i,j = samples[a],samples[b]
    slope = (x[j]-x[i])/(y[j]-y[i])
    offset = x[i]-slope*y[i]
    err = np.abs(slope[:,None]*y+offset[:,None]-x)
    tol = max(2,.003*m)
    votes = (err < tol) & valid
    keep = votes[votes.sum(axis=1).argmax()]
    if keep.mean() < .62 or np.ptp(y[keep]) < .44*n:
        return None
    s,t = np.polyfit(y[keep],x[keep],1)
    if abs(s) > .33 or np.median(np.abs(s*y[keep]+t-x[keep])) > tol*.55:
        return None
    return s,t


def corners(d):
    h,w = d.shape
    if min(h,w) < 160:
        return None
    lines = [edge_line(v) for v in (d,d[:,::-1],d.T,d.T[:,::-1])]
    if None in lines:
        return None
    left,(s,t),top,(u,v) = lines
    right,bottom = (-s,w-1-t),(-u,h-1-v)
    def cross(vertical,horizontal):
        a,b = vertical
        c,e = horizontal
        x = (a*e+b)/(1-a*c)
        return x,c*x+e
    quad = np.array([cross(left,top),cross(right,top),cross(right,bottom),cross(left,bottom)])
    relative = quad/[w,h]
    if np.any((relative < .002) | (relative > .998)):
        return None
    # A rotated frame with wide margins can be outside Crop's search area.
    # Require consistent tilt on at least three edges before correcting it.
    slopes = np.array([left[0],right[0],-top[0],-bottom[0]])
    tilt = np.median(slopes)
    rotated = abs(tilt) >= .002 and np.count_nonzero(abs(slopes-tilt) < .0035) >= 3
    skew = max(abs(left[0]-right[0]),abs(top[0]-bottom[0]),
               abs(sum(p[0] for p in (left,right,top,bottom))/2))
    if skew < .006 and not rotated:
        return None
    return quad


def rectify(d):
    """Map a supported quadrilateral to a rectangle with estimated aspect ratio."""
    quad = corners(d)
    if quad is None:
        return None
    h,w = d.shape
    lengths = np.linalg.norm(np.roll(quad,-1,axis=0)-quad,axis=1)
    if np.max(lengths/np.roll(lengths,2)) > 1.45:
        return None
    width,height = (lengths[:2]+lengths[2:])/2
    # Keep a visible film border. Avoid synthetic corners by checking the
    # inverse projection over the complete output before resampling.
    for margin in (.06,.04,.02,.01,.004,0):
        ow,oh = round(width*(1+2*margin)),round(height*(1+2*margin))
        dx,dy = width/2,height/2
        rows = []
        for (i,j),(u,v) in zip(((-1,-1),(1,-1),(1,1),(-1,1)),quad+.5):
            x,y = ow/2+i*dx,oh/2+j*dy
            rows.extend([[x,y,1,0,0,0,-u*x,-u*y],[0,0,0,x,y,1,-v*x,-v*y]])
        coeff = np.linalg.solve(rows,(quad+.5).ravel())
        matrix = np.append(coeff,1).reshape(3,3)
        p = matrix @ np.array([[0,ow,ow,0],[0,0,oh,oh],[1,1,1,1]])
        if np.all(p[2]>0) and np.all(p[:2]>=0) and np.all(p[:2]/p[2] <= [[w],[h]]):
            im = Image.fromarray(d.astype('float32',copy=False))
            return np.asarray(im.transform((ow,oh),Image.Transform.PERSPECTIVE,
                                          tuple(coeff),Image.Resampling.BICUBIC))
    return None
