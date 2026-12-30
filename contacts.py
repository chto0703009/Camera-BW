# SPDX-License-Identifier: GPL-3.0-or-later
"""RAW and HEIF proofs and grayscale PDF contact sheets."""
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

COLS,ROWS=4,9
PAGE=COLS*ROWS
DPI=340
A4=tuple(round(mm*DPI/25.4) for mm in (210,297))
LAYOUT="a4-portrait-36"
TW,TH=540,360
CW,CH=648,418
LEFT,TOP=163,144
SCHEMA='camera-bw.contacts.1'
LEGACY_SCHEMA='camera41.contacts.1'


@dataclass
class Proof:
    path: Path
    pixels: np.ndarray | None
    error: str=''
    stamp: tuple=()
    rotated: bool=False
    plain: bool=False

    @property
    def caption(self):
        return ("No auto · " if self.plain else "")+self.path.name


def rotate_proof(item):
    """Turn a full frame without resampling or changing its filename or order."""
    if item is None:
        return item
    pixels=None if item.pixels is None else item.pixels[::-1, ::-1]
    return replace(item, pixels=pixels, rotated=not item.rotated)


def raw_files(folder):
    def key(p):
        return [int(s) if s.isdecimal() else s for s in re.split(r'(\d+)',p.name.casefold())]
    return sorted((p for p in Path(folder).iterdir() if not p.name.startswith('.')
                   and (is_raw(p) or heif.supported(p)) and p.is_file()),key=key)


def stamp(path):
    stat=path.stat()
    return (stat.st_size,stat.st_mtime_ns)


def phone_preview(c,perspective,straighten,soft,compensation):
    """Use the suggested film base for this proof only."""
    cells,_=bw.suggest_base(c)
    if cells is None:
        return None
    d=bw.density(bw.transmission(c,bw.base(c,cells)))
    if perspective:
        corrected=heif.rectify(d)
        if corrected is not None:
            d=corrected
    angle=bw.frame_angle(d) if straighten else 0
    d=bw.straighten(d,angle)
    rect=bw.suggest_crop(d,angle)
    if rect is None:
        return None
    end,median=bw.estimate_tones(d,rect)
    power=bw.auto_midtones(median,end,soft=soft,compensation=compensation)
    im=Image.fromarray(bw.region(d,rect))
    im.thumbnail((TW,TH),Image.Resampling.BOX)
    pixels=bw.render(np.asarray(im),end,power,soft=soft,compensation=compensation)
    return np.rint(65535*pixels).astype(np.uint16)


def preview(c,**settings):
    return _preview(c,**settings)[0]


def plain_positive(c):
    """Invert the decoded luminance without estimating film or tone settings."""
    im=Image.fromarray(c.linear.astype("float32",copy=False))
    im.thumbnail((TW,TH),Image.Resampling.BOX)
    linear=np.clip(np.asarray(im)/65535,0,1)
    srgb=np.where(linear<=.0031308,12.92*linear,1.055*linear**(1/2.4)-.055)
    return np.rint(65535*(1-srgb)).astype(np.uint16)


def _preview(c,*,auto_frame=True,perspective=True,straighten=True,soft=True,compensation=100):
    if auto_frame and getattr(c,"heif",False):
        framed=heif.auto_frame(c)
        if framed is not c:
            c=framed
            try:
                pixels=phone_preview(c,perspective,straighten,soft,compensation)
            except ValueError:
                pixels=None
            if pixels is not None:
                return pixels,False
        return plain_positive(c),True
    # Sum linear Bayer samples, then downsample transmission before the logarithm.
    signal=sum(bw.planes(c))
    im=Image.fromarray(signal.astype('float32',copy=False))
    im.thumbnail((TW,TH),Image.Resampling.BOX)
    t=np.asarray(im)
    h,w=t.shape
    # Ignore borders for endpoint estimation only. Keep the entire frame.
    y,x=int(h*.06),int(w*.06)
    inside=t[y:h-y,x:w-x]
    high=np.percentile(inside,99.7)
    if high<=1:
        raise ValueError('Insufficient signal')
    d=-np.log10(np.maximum(t,1.)/high)
    span=max(.25,bw.adaptive_white(d[y:h-y,x:w-x],upper=99.7))
    power=bw.auto_midtones(float(np.median(d[y:h-y,x:w-x])),span)
    return np.rint(65535*np.clip(d/span,0,1)**power).astype(np.uint16),False


def proof(path,**settings):
    try:
        version=stamp(path)
        pixels,plain=_preview(bw.read(path),**settings)
        if version!=stamp(path):
            raise ValueError('File changed during loading')
        return Proof(path,pixels,stamp=version,plain=plain)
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


def tile(i,layout=LAYOUT):
    if layout=="a4-portrait":
        return 109+(i%4)*574,222+(i//4)*450
    if layout is None:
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
    big,small,number=font(46,True),font(30),font(30,True)
    page_no=offset//PAGE+1
    right=w-LEFT
    draw.text((LEFT,42),fit(draw,folder,big,w-2*LEFT-1140),font=big,fill=title)
    summary=f'Camera-BW    /    {offset+1}–{offset+len(items)} of {total}     /     Page {page_no} of {page_count(total)}'
    draw.text((right,56),summary,anchor='ra',font=small,fill=subtitle)
    draw.line((LEFT,115,right,115),fill=index,width=2)
    records=[]
    for i,item in enumerate(items):
        x,y=tile(i)
        draw.text((x,y+4+TH),f'{offset+i+1:02}',font=number,fill=index)
        gap=max(68,round(draw.textlength(str(offset+i+1),font=number))+18)
        draw.text((x+gap,y+4+TH),fit(draw,item.caption,small,TW-gap),font=small,fill=filename)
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
    return data,json.dumps(dict(schema=SCHEMA,layout=LAYOUT,items=records,plain=[i for i,it in enumerate(items) if it.plain],rotated=items[0].rotated))


def _write_pdf(stream,items,white):
    from pypdf import PdfWriter
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                               NameObject as Name, NumberObject as Number, TextStringObject)

    writer=PdfWriter()
    writer.pdf_header="%PDF-1.5"  # 16-bit image components
    folder=items[0].path.parent.name
    writer.add_metadata({"/Title":folder+" – Contact sheet","/Creator":"Camera-BW"})
    profile=DecodedStreamObject()
    profile.set_data(bw.GRAY.read_bytes())
    profile[Name("/N")]=Number(1)
    color=ArrayObject([Name("/ICCBased"),writer._add_object(profile)])
    width,height=210*72/25.4,297*72/25.4
    content=DecodedStreamObject()
    content.set_data(f"q {width:.6f} 0 0 {height:.6f} 0 0 cm /Sheet Do Q".encode("ascii"))
    drawing=writer._add_object(content)
    for offset in range(0,len(items),PAGE):
        data,desc=page(items[offset:offset+PAGE],folder,offset,len(items),white)
        image=DecodedStreamObject()
        image.set_data(data.astype(">u2",copy=False).tobytes())
        image=image.flate_encode()
        image.update({Name("/Type"):Name("/XObject"),Name("/Subtype"):Name("/Image"),
                      Name("/Width"):Number(A4[0]),Name("/Height"):Number(A4[1]),
                      Name("/ColorSpace"):color,Name("/BitsPerComponent"):Number(16)})
        sheet=writer.add_blank_page(width,height)
        objects=DictionaryObject({Name("/Sheet"):writer._add_object(image)})
        sheet[Name("/Resources")]=DictionaryObject({Name("/XObject"):objects})
        sheet[Name("/Contents")]=drawing
        # Keep filenames, stamps and orientation alongside the actual image.
        sheet[Name("/CameraBW")]=TextStringObject(desc)
    writer.write(stream)


def save(path,items,*,white=False,replace=False):
    if not items or any(item is None for item in items):
        raise ValueError('Wait for all previews before saving.')
    path=Path(path)
    if path.suffix.lower()!='.pdf':
        raise ValueError('Choose a PDF filename.')
    with bw.output_file(path,replace) as stream:
        _write_pdf(stream,items,white)


def _pdf_pages(path):
    from pypdf import PdfReader
    error='Choose a contact sheet created with Save PDF in Camera-BW.'
    with path.open('rb') as stream:
        reader=PdfReader(stream)
        for sheet in reader.pages:
            desc=sheet.get("/CameraBW")
            if not isinstance(desc,str):
                raise ValueError(error)
            image=sheet["/Resources"]["/XObject"]["/Sheet"]
            size=image.get("/Width"),image.get("/Height")
            if size!=A4 or image.get("/BitsPerComponent")!=16 or image.get("/Filter")!="/FlateDecode":
                raise ValueError(error)
            def pixels(image=image):
                raw=image.get_data()
                if len(raw)!=A4[0]*A4[1]*2:
                    raise ValueError(error)
                return np.frombuffer(raw,dtype=">u2").reshape(A4[::-1]).astype(np.uint16)
            yield desc,A4[::-1],pixels


def _pages(path):
    if Path(path).suffix.lower()=='.pdf':
        yield from _pdf_pages(Path(path))
        return
    # Retain read access to JPEG and TIFF sheets from earlier versions.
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
        layout=info.get('layout')
        if layout is None:
            valid=len(dimensions)==2 and dimensions[0]<=2686 and dimensions[1]<=3524
        elif layout=='a4-portrait':
            valid=dimensions==(3508,2480)
        else:
            valid=layout==LAYOUT and dimensions==A4[::-1]
        if not valid or not 1<=len(info.get('items',[]))<=(28 if layout=='a4-portrait' else PAGE):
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
            x,y=tile(i,layout)
            x+=(TW-pw)//2
            y+=(TH-ph)//2
            pixels=data[y:y+ph,x:x+pw].copy()
            if pixels.shape!=(ph,pw):
                raise ValueError('Incomplete contact sheet.')
            items.append(Proof(source,pixels,stamp=tuple(version),rotated=rotated,plain=i in info.get("plain",[])))
    if not any(item.pixels is not None for item in items):
        raise ValueError('No matching originals. Choose the correct source folder or rebuild the sheet.')
    return items
