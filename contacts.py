# SPDX-License-Identifier: GPL-3.0-or-later
"""Full-frame RAW proofs and grayscale JPEG or TIFF contact sheets."""
from dataclasses import dataclass, replace
from pathlib import Path
import json
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import tifffile
from camerabw.exposure import is_raw
from camerabw import heif
import bw

COLS,ROWS=4,7
PAGE=COLS*ROWS
A4=(2480,3508)  # 210 × 297 mm at 300 ppi
TW,TH=540,360
CW,CH=574,450
LEFT,TOP=109,222
SCHEMA='camera-bw.contacts.1'
LEGACY_SCHEMA='camera41.contacts.1'


@dataclass
class Proof:
    path: Path
    pixels: np.ndarray | None
    error: str=''
    stamp: tuple=()
    rotated: bool=False


def rotate_proof(item):
    """Turn a full frame without resampling or changing its filename or order."""
    if item is None:
        return item
    pixels=None if item.pixels is None else item.pixels[::-1, ::-1]
    return replace(item, pixels=pixels, rotated=not item.rotated)


def raw_files(folder):
    def key(p):
        return [int(s) if s.isdigit() else s for s in re.split(r'(\d+)',p.name.casefold())]
    return sorted((p for p in Path(folder).iterdir() if not p.name.startswith('.')
                   and (is_raw(p) or heif.supported(p)) and p.is_file()),key=key)


def stamp(path):
    stat=path.stat()
    return (stat.st_size,stat.st_mtime_ns)


def preview(c):
    # Sum linear Bayer samples, then downsample transmission before the logarithm.
    signal=sum(bw.planes(c))
    im=Image.fromarray(signal.astype('float32',copy=False))
    im.thumbnail((TW,TH),Image.Resampling.BOX)
    t=np.asarray(im)
    h,w=t.shape
    # Ignore borders for endpoint estimation only. Keep the entire frame.
    y,x=int(h*.06),int(w*.06)
    inside=t[y:h-y,x:w-x]
    low,high=np.percentile(inside,[.3,99.7])
    if high<=1:
        raise ValueError('Insufficient signal')
    low=max(1.,low)
    span=max(.25,float(np.log10(high/low)))
    d=-np.log10(np.maximum(t,1.)/high)
    return np.rint(65535*np.clip(d/span,0,1)).astype(np.uint16)


def proof(path):
    try:
        version=stamp(path)
        pixels=preview(bw.read(path))
        if version!=stamp(path):
            raise ValueError('File changed during loading')
        return Proof(path,pixels,stamp=version)
    except Exception as exc:
        return Proof(path,None,str(exc) or 'Unable to read image')


def font(size,bold=False):
    name='Arial Bold.ttf' if bold else 'Arial.ttf'
    try:
        return ImageFont.truetype('/System/Library/Fonts/Supplemental/'+name,size)
    except OSError:
        return ImageFont.load_default(size=size)


def fit(draw,text,f,width):
    if draw.textlength(text,font=f)<=width:
        return text
    n=len(text)//2
    while n>1 and draw.textlength(text[:n]+'…'+text[-n:],font=f)>width:
        n-=1
    return text[:n]+'…'+text[-n:]


def tile(i,legacy=False):
    if legacy:
        # Original six-column Camera-BW and Camera-41 sheets.
        return 57+(i%6)*574,118+(i//6)*422
    return LEFT+(i%COLS)*CW,TOP+(i//COLS)*CH


def page_count(total):
    return (total+PAGE-1)//PAGE


def page(items,folder,offset,total,white=False):
    w,h=A4
    labels=Image.new('L',(w,h),255 if white else 0)
    title,subtitle,index,filename,missing=(0,52,60,0,65) if white else (248,187,170,247,200)
    draw=ImageDraw.Draw(labels)
    big,small,number=font(45,True),font(29),font(29,True)
    page_no=offset//PAGE+1
    draw.text((LEFT,60),fit(draw,folder,big,w-2*LEFT-420),font=big,fill=title)
    draw.text((w-LEFT,60),f"Page {page_no} / {page_count(total)}",anchor='ra',font=big,fill=title)
    draw.text((LEFT,130),f'Camera-BW    /    CONTACT SHEET    /    {offset+1}–{offset+len(items)} of {total}',font=small,fill=subtitle)
    draw.line((LEFT,185,w-LEFT,185),fill=index,width=2)
    draw.line((LEFT,h-136,w-LEFT,h-136),fill=index,width=2)
    draw.text((LEFT,h-114),'Camera-BW',font=number,fill=subtitle)
    draw.text((w-LEFT,h-114),f'{page_no} / {page_count(total)}',font=small,fill=subtitle,anchor='ra')
    records=[]
    for i,item in enumerate(items):
        x,y=tile(i)
        draw.text((x,y+10+TH),f'{offset+i+1:02}',font=number,fill=index)
        gap=max(68,round(draw.textlength(str(offset+i+1),font=number))+18)
        draw.text((x+gap,y+10+TH),fit(draw,item.path.name,small,TW-gap),font=small,fill=filename)
        if item.pixels is None:
            draw.text((x+TW//2,y+TH//2),'Preview unavailable',font=small,fill=missing,anchor='mm')
        records.append([item.path.name,list(item.stamp),list(item.pixels.shape) if item.pixels is not None else []])
    data=np.asarray(labels).astype('uint16')*257
    for i,item in enumerate(items):
        if item.pixels is not None:
            x,y=tile(i)
            ph,pw=item.pixels.shape
            x+=(TW-pw)//2
            y+=(TH-ph)//2
            data[y:y+ph,x:x+pw]=item.pixels
    return data,json.dumps(dict(schema=SCHEMA,layout="a4-portrait",items=records,rotated=items[0].rotated))


def save(path,items,*,white=False):
    if not items or any(item is None for item in items):
        raise ValueError('Wait for all previews before saving.')
    path=Path(path)
    if path.suffix.lower() in ('.jpg','.jpeg'):
        created=[]
        try:
            for n,offset in enumerate(range(0,len(items),PAGE),1):
                dest=path if n==1 else path.with_name(f"{path.stem}_{n:02}{path.suffix}")
                data,desc=page(items[offset:offset+PAGE],items[0].path.parent.name,offset,len(items),white)
                with dest.open('xb') as stream:
                    created.append(dest)
                    Image.fromarray((data>>8).astype('uint8')).save(
                        stream,format='JPEG',quality=95,dpi=(300,300),
                        icc_profile=bw.GRAY.read_bytes(),comment=desc.encode('ascii'))
        except Exception:
            for dest in created:
                dest.unlink(missing_ok=True)
            raise
        return
    if path.suffix.lower() not in ('.tif','.tiff'):
        raise ValueError('Choose a JPEG or TIFF filename.')
    profile=bw.GRAY.read_bytes()
    with path.open('xb') as stream:
        try:
            with tifffile.TiffWriter(stream,bigtiff=len(items)>5000) as writer:
                for offset in range(0,len(items),PAGE):
                    data,desc=page(items[offset:offset+PAGE],items[0].path.parent.name,offset,len(items),white)
                    writer.write(data,photometric='minisblack',metadata=None,description=desc,
                                 resolution=(300,300),resolutionunit='INCH',iccprofile=profile)
        except Exception:
            path.unlink(missing_ok=True)
            raise


def _pages(path):
    if Path(path).suffix.lower() in ('.jpg','.jpeg'):
        with Image.open(path,formats=['JPEG']) as im:
            if im.mode!='L':
                raise ValueError('Choose an original Camera-BW JPEG contact sheet.')
            yield im.info.get('comment'),im.size[::-1],lambda: np.asarray(im,dtype=np.uint16)*257
    else:
        with tifffile.TiffFile(path) as tif:
            for pg in tif.pages:
                if pg.dtype!=np.uint16:
                    raise ValueError('Choose an original Camera-BW TIFF contact sheet.')
                yield pg.description,pg.shape,pg.asarray


def reopen(path,folder):
    """Match only filenames in the explicitly chosen RAW folder."""
    sources={p.name:p for p in raw_files(folder)}
    items=[]
    for description,dimensions,read_page in _pages(path):
        info=json.loads(description or '{}')
        if not isinstance(info,dict) or info.get('schema') not in (SCHEMA,LEGACY_SCHEMA):
            raise ValueError('Choose an original Camera-BW contact sheet.')
        legacy='layout' not in info
        if legacy:
            valid=len(dimensions)==2 and dimensions[0]<=2686 and dimensions[1]<=3524
        else:
            valid=info['layout']=='a4-portrait' and dimensions==A4[::-1]
        if not valid or not 1<=len(info.get('items',[]))<=(36 if legacy else PAGE):
            raise ValueError('Invalid contact sheet dimensions or image count.')
        # Version 0.8.1 only recorded the rotation in the suggested filename.
        rotated=info.get('rotated',Path(path).stem.lower().endswith('_contact_sheet_180'))
        if type(rotated) is not bool or (items and items[0].rotated!=rotated):
            raise ValueError('Inconsistent contact sheet orientation.')
        data=read_page()
        for i,(name,version,shape) in enumerate(info['items']):
            if Path(name).name!=name or not (is_raw(name) or heif.supported(name)):
                raise ValueError('Invalid source filename in contact sheet.')
            source=sources.get(name)
            if source is None or list(stamp(source))!=version or not shape:
                items.append(Proof(Path(folder)/name,None,'Missing or changed file. Rebuild the sheet.',rotated=rotated))
                continue
            ph,pw=shape
            if not (0<ph<=TH and 0<pw<=TW):
                raise ValueError('Invalid thumbnail dimensions.')
            x,y=tile(i,legacy)
            x+=(TW-pw)//2
            y+=(TH-ph)//2
            pixels=data[y:y+ph,x:x+pw].copy()
            if pixels.shape!=(ph,pw):
                raise ValueError('Incomplete contact sheet.')
            items.append(Proof(source,pixels,stamp=tuple(version),rotated=rotated))
    if not any(item.pixels is not None for item in items):
        raise ValueError('No matching originals. Choose the correct source folder or rebuild the sheet.')
    return items
