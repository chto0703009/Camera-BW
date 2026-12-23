# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, camera-independent DNGs that exercise the shipped LibRaw helper."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import tifffile
import bw


def write_dng(path, levels=((512,),), aperture=8, iso=100):
    levels=np.asarray(levels,dtype='<u2')
    rows,cols=levels.shape
    image=np.tile(levels,(384//rows,768//cols))
    for j,density in enumerate((0,.30,1,2)):
        image[:,j*192:(j+1)*192]+=round(4000*10**(-density))
    tags=[(271,'s',0,'Test'),(272,'s',0,'RGGB Probe'),(50706,'B',4,(1,4,0,0)),
          (50707,'B',4,(1,1,0,0)),(50708,'s',0,'Test RGGB Probe'),
          (33421,'H',2,(2,2)),(33422,'B',4,(0,1,1,2)),
          (50713,'H',2,(rows,cols)),(50714,'H',levels.size,levels.ravel().tolist()),
          (50717,'I',1,16383),(50721,'2i',9,tuple(v for k in range(9) for v in (int(k%4==0),1))),
          (50778,'H',1,21),(34664,'I',1,0)]
    tifffile.imwrite(path,image,byteorder='<',photometric=32803,metadata=None,
                     extratags=[(*t,False) for t in tags])
    # tifffile reserves the EXIF pointer tag. Patch its placeholder with the
    # offset of a little-endian EXIF IFD containing shutter, optional f-number and ISO.
    with tifffile.TiffFile(path) as tif:
        pointer=tif.pages[0].tags[34664].offset
    start=path.stat().st_size
    count=2+int(aperture is not None)
    data=start+2+count*12+4
    with path.open('r+b') as f:
        f.seek(pointer)
        f.write(struct.pack('<HHII',34665,4,1,start))
        f.seek(start)
        f.write(struct.pack('<H',count))
        f.write(struct.pack('<HHII',33434,5,1,data))
        if aperture is not None:
            f.write(struct.pack('<HHII',33437,5,1,data+8))
        f.write(struct.pack('<HHII',34855,3,1,iso))
        f.write(struct.pack('<III',0,1,25))
        if aperture is not None:
            f.write(struct.pack('<II',aperture,1))
    return path


class RawIntegration(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def test_density(self):
        for levels in (((512,),),((512,512),(512,512)),((420,510),(600,700)),((400,650),),((400,),(650,))):
            with self.subTest(levels=levels):
                c=bw.read(write_dng(self.folder/'scan.dng',levels))
                np.testing.assert_allclose(c.linear[:,:192],4000,atol=.001)
                f=bw.base(c,(10,10,75,170))
                d=bw.density(bw.transmission(c,f))
                for j,expected in enumerate((0,.30,1,2)):
                    np.testing.assert_allclose(d[:,j*192+10:(j+1)*192-10],expected,atol=.0002)

    def test_manual_lens(self):
        scan=bw.read(write_dng(self.folder/'manual.dng',aperture=None))
        ref=bw.read(write_dng(self.folder/'ref.dng'))
        self.assertIsNone(scan.aperture)
        self.assertEqual(ref.aperture,8)
        self.assertFalse(bw.match(scan,ref))
        self.assertFalse(bw.match(ref,scan))
        ref2=bw.read(write_dng(self.folder/'other.dng',aperture=11))
        with self.assertRaisesRegex(ValueError,'aperture'):
            bw.match(ref,ref2)
        with self.assertRaisesRegex(ValueError,'exposure metadata'):
            bw.read(write_dng(self.folder/'bad.dng',iso=0))

    def test_unsupported_tile(self):
        with self.assertRaisesRegex(ValueError,'Black level pattern'):
            bw.read(write_dng(self.folder/'tile.dng',((10,20),(30,40),(50,60),(70,80))))
