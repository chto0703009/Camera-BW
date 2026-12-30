# SPDX-License-Identifier: GPL-3.0-or-later
"""Build docs/Camera-BW-User-Guide.pdf from README.md, VERSION and docs/Example-903.png.

Usage: .venv/bin/python tools/build_user_guide.py [output.pdf]
"""
import html
import math
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT/'VERSION').read_text().strip()
W, H = A4
INK, TEAL, MUTED = '#19242C', '#006D69', '#50606A'
BULLETS = {'**Green**': '#13704A', '**Orange**': '#BB6000', '**Red**': '#B5332A'}

# Page theme, text size, space between paragraphs and README sections.
PAGES = [
    ('GETTING STARTED', 9.8, 8, ('Getting started', 'Resize and full screen', 'Quick start')),
    ('FILM BASE AND FRAMING', 10.3, 9, ('Suggested film base plus fog', 'Straightening and cropping')),
    ('FLAT FIELD', 11.5, 10, ('Flat field',)),
    ('TONES AND DENSITY', 11.5, 13, ('Interactive histogram',)),
    ('INVERSION', 11.5, 12, ('Black and white points', 'Inversion method')),
    ('FULL RESOLUTION', 11.5, 15, ('RAW processing', 'Example 903')),
    ('DEVELOPMENT AND DISTRIBUTION', 11.5, 15, ('Development', 'About', 'Universal disk image')),
    ('SCAN EXPOSURE', 12, 15, ('Scan exposure check',)),
    ('CONTACT SHEETS', 10.8, 12, ('Contact sheets',)),
]
# The cover replaces these sections with its own text.
OMITTED = {'Why Camera-BW?', 'Photographing the negative'}


def read_sections():
    """Return README sections by heading. Fail if one has no place in the guide."""
    intro, *parts = re.split(r'^## ', (ROOT/'README.md').read_text(), flags=re.M)
    sections = {}
    for part in parts:
        heading, text = part.split('\n', 1)
        sections[heading] = text.splitlines()
    # The opening paragraph replaces the installer link, which only suits the web page.
    start = sections['Getting started']
    intro_text = [line for line in intro.splitlines()[1:] if not line.startswith('[![')]
    scans = start.index('### Supported scans')
    sections['Getting started'] = intro_text + [
        'Open the DMG and drag Camera-BW into Applications. For first-launch approval, see Install.txt in the disk image.',
        ''
    ] + start[scans+1:]
    placed = {name for page in PAGES for name in page[3]} | OMITTED
    if placed != set(sections):
        raise ValueError(f'Update PAGES. README and guide differ: {sorted(placed ^ set(sections))}')
    return sections


def markup(text):
    def link(m):
        name, target = m.groups()
        # Relative links work on GitHub only.
        if not target.startswith(('mailto:', 'https:')):
            return name
        return f'<a color="{TEAL}" href="{target}"><u>{name}</u></a>'
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', link, html.escape(text))
    text = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', text)
    return re.sub(r'`([^`]+)`', r'<font name="Courier">\1</font>', text)


class Guide:
    def __init__(self, path):
        for name, file in (('A', 'Arial'), ('B', 'Arial Bold')):
            pdfmetrics.registerFont(TTFont(name, f'/System/Library/Fonts/Supplemental/{file}.ttf'))
        pdfmetrics.registerFontFamily('A', normal='A', bold='B')
        self.c = Canvas(str(path), pagesize=A4)
        self.c.setTitle(f'Camera-BW {VERSION} | User Guide')
        self.c.setAuthor('Christer Törnkvist')
        self.number = 0

    def label(self, x, y, text, size=10, font='B', color=INK):
        self.c.setFont(font, size)
        self.c.setFillColor(HexColor(color))
        self.c.drawString(x, y, text)

    def paragraph(self, x, y, text, size, leading):
        """Draw below y and return the new position."""
        p = Paragraph(text, ParagraphStyle('p', fontName='A', fontSize=size, leading=leading,
                                           textColor=HexColor(INK)))
        _, height = p.wrap(W-50-x, 800)
        p.drawOn(self.c, x, y-height)
        return y-height

    def page(self, theme):
        self.number += 1
        key = f'page{self.number}'
        self.c.bookmarkPage(key)
        self.c.addOutlineEntry(theme.capitalize(), key)
        self.label(50, 798, 'CAMERA-BW    /    USER GUIDE', 9, 'B', TEAL)
        self.label(519, 798, f'{self.number:02} / {len(PAGES)+1:02}', 9, 'B', MUTED)
        self.c.setStrokeColor(HexColor('#C2D0D0'))
        self.c.setLineWidth(1)
        for y in (783, 54):
            self.c.line(50, y, W-50, y)
        self.label(50, 34, f'Camera-BW   •   {VERSION}', 9, 'A', MUTED)
        self.label(W-50-pdfmetrics.stringWidth(theme, 'B', 8), 34, theme, 8, 'B', TEAL)

    def cover(self):
        self.page('PHOTOGRAPHING THE NEGATIVE')
        self.c.drawImage(str(ROOT/'assets/Camera-BW.png'), W-124, 692, 72, 72, mask='auto')
        self.label(50, 726, 'Camera-BW', 34)
        self.label(51, 701, f'User Guide    /    Version {VERSION}', 14, 'A', TEAL)
        def body(y, text):
            self.paragraph(50, y, text, 11.6, 16.5)
        body(677, 'Camera-BW turns a RAW or HEIF photograph of a black-and-white film negative into a positive image. It measures the clear, developed film to establish black, then lets you adjust shadows, midtones and highlights before saving a grayscale TIFF or JPEG.')
        self.label(50, 600, 'Leave a little film around the image', 18, 'B', TEAL)
        body(587, 'Frame the shot slightly wider than the exposed image. Include a clean strip of clear film along at least one edge. This strip provides the <b>film base plus fog (FB+F)</b> reference. Keeping all four edges visible also helps Camera-BW straighten and crop the image.')
        self.c.drawImage(str(ROOT/'docs/Example-903.png'), (W-370)/2, 267, 370, 248)
        self.label(50, 246, 'Frame 903, turned 180°. Teal lines mark the image edges and the yellow rectangle the FB+F sample.', 10, 'A', MUTED)
        self.label(50, 211, 'If the photograph has no usable film border', 16, 'B', TEAL)
        body(198, 'For HEIF, retake the photo with clear edges. For RAW, photograph clear film from the same roll at the same settings. Fill the central half with clear film and choose <b>Separate FB+F…</b>.')
        self.label(50, 124, 'Holder and light source', 16, 'B', TEAL)
        body(111, 'A VALOI film holder with a CS-LITE set to white light is one example. The lamp model is optional. What matters is stable, even illumination. Keep the film flat and the camera parallel to it.')
        self.c.showPage()

    def code(self, y, lines):
        height = 20+17*len(lines)
        self.c.setFillColor(HexColor('#EAF2F1'))
        self.c.roundRect(50, y-height, W-100, height, 5, fill=1, stroke=0)
        for i, line in enumerate(lines):
            self.label(66, y-22-i*17, line, 11, 'Courier')
        return y-height-16

    def text(self, theme, size, gap, names, sections):
        self.page(theme)
        y = 757
        for n, name in enumerate(names):
            y -= 27 if n else 24
            self.label(50, y, name, 17 if n else 24, 'B', TEAL if n else INK)
            y -= 12 if n else 20
            block = None
            for line in sections[name]:
                line = line.rstrip('\\')
                if line.startswith('```'):
                    if block is not None:
                        y = self.code(y, block)
                    block = [] if block is None else None
                elif block is not None:
                    block.append(line)
                elif line:
                    x = 50
                    if re.match(r'\d\. |- ', line):
                        bullet, line = line.split(' ', 1)
                        color = next((v for k, v in BULLETS.items() if line.startswith(k)), TEAL)
                        self.label(51, y-size, '•' if bullet == '-' else bullet, size, 'B', color)
                        x = 76
                    y = self.paragraph(x, y, markup(line), size, size*1.41)-gap
        if theme == 'FLAT FIELD':
            y = self.flat_field(y)
        elif theme == 'TONES AND DENSITY':
            y = self.histogram(y)
        if y <= 58:
            raise ValueError(f'{theme} does not fit on one page. Reduce its text size in PAGES.')
        self.c.showPage()

    def flat_field(self, y):
        """Schematic: scan with falloff, blank light source, corrected scan."""
        bottom = y-150
        yy, xx = np.mgrid[:408, :600]
        light = 1-1.1*((xx/599-.4)**2+((407-yy)/407-.6)**2)
        picture = np.where((xx >= 96) & (xx < 504) & (yy >= 84) & (yy < 324), .45, .95)
        for k, (name, v) in enumerate((('Scan', light*picture), ('Flat field', light*.95), ('Corrected', picture))):
            x = 50+k*172.5
            image = Image.fromarray((v*255).round().astype('uint8'))
            self.c.drawImage(ImageReader(image), x, bottom, 150, 102)
            self.label(x, bottom-16, name, 10, 'B', TEAL)
            if k < 2:
                self.label(x+156, bottom+46, '÷='[k], 16, 'B', MUTED)
        return bottom-24

    def histogram(self, y):
        c = self.c
        c.setFillColor(HexColor('#1D2326'))
        c.rect(50, y-105, 495, 81, fill=1, stroke=0)
        c.setFillColor(HexColor('#ACB7B7'))
        for x in range(475):
            height = sum(a*math.exp(-((x-m)/s)**2) for a, m, s in ((48, 330, 72), (23, 115, 78), (9, 235, 75)))
            c.rect(60+x, y-85, 1.1, height, fill=1, stroke=0)
        c.setStrokeColor(HexColor('#FFFFFF'))
        for x, color in ((107, '#111111'), (272, '#818181'), (483, '#FFFFFF')):
            c.setFillColor(HexColor(color))
            c.line(x, y-86, x, y-28)
            c.circle(x, y-94, 6, stroke=1, fill=1)
        self.label(50, y-128, 'Drag the black, gray and white handles to adjust the positive.', 10, 'A', MUTED)
        return y-128


def build(path):
    sections = read_sections()
    part = path.with_suffix('.part')
    try:
        guide = Guide(part)
        guide.cover()
        for theme, size, gap, names in PAGES:
            guide.text(theme, size, gap, names, sections)
        guide.c.save()
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    print(path, guide.number, 'pages')


if __name__ == '__main__':
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT/'docs/Camera-BW-User-Guide.pdf')
