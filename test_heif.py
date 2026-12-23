# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
import tempfile
import unittest
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import bw
import contacts
from camerabw import heif


def frame():
    im=Image.new("L",(1400,1000),224)
    ImageDraw.Draw(im).polygon([(125,104),(1300,52),(1230,940),(65,862)],fill=119)
    return im


class PerspectiveTests(unittest.TestCase):
    def test_quad(self):
        d=(224-np.asarray(frame(),dtype=np.float32))/160
        for array in (d,d.T,d[::-1,::-1]):
            result=heif.rectify(array)
            self.assertIsNotNone(result)
            for view in (result,result.T,result[:,::-1],result.T[:,::-1]):
                edge=(view[80:-80]>.3).argmax(axis=1)
                self.assertGreater(edge.min(),5)
                self.assertLessEqual(np.ptp(edge),2)
            self.assertIsNone(heif.rectify(result))

    def test_unsupported_geometry(self):
        d=np.zeros((1000,1400),np.float32)
        d[75:-75,120:-120]=1
        self.assertIsNone(heif.rectify(d))
        d=(224-np.asarray(frame(),dtype=np.float32))/160
        d[:300]=0
        self.assertIsNone(heif.rectify(d))
        self.assertIsNone(heif.rectify(np.ones_like(d)))

    @unittest.skipUnless(Path('/usr/bin/sips').exists(),'macOS HEIF codec')
    def test_system_decode_base_and_sheet(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            src=root/'frame.png'
            frame().convert('RGB').save(src)
            p=root/'Frame.HEIC'
            subprocess.run(['/usr/bin/sips','-s','format','heic',str(src),'--out',str(p)],
                           check=True,capture_output=True)
            c=bw.read(p)
            area,_=bw.suggest_base(c)
            f=bw.base(c,area)
            d=bw.density(bw.transmission(c,f))
            self.assertIsNotNone(heif.rectify(d))
            np.testing.assert_array_equal(bw.read(p,True).linear,c.linear[::-1,::-1])
            other=root/'Frame2.heif'
            other.write_bytes(p.read_bytes())
            self.assertEqual(len(contacts.raw_files(root)),2)
            sheet=root/'proof.jpg'
            contacts.save(sheet,[contacts.rotate_proof(contacts.proof(other))])
            item=contacts.reopen(sheet,root)[0]
            self.assertTrue(item.rotated)
            self.assertEqual(item.path,other)

class CompensationTests(unittest.TestCase):
    def test_strength(self):
        x=np.linspace(0,1,65536)
        y=bw.compensate(x,100)
        self.assertTrue(np.all(np.diff(y)>=0))
        self.assertEqual((y[0],y[-1]),(0,1))
        self.assertAlmostEqual(y[32768],.625,places=2)
        self.assertIs(bw.compensate(x,0),x)
        np.testing.assert_allclose(bw.compensate(x,37),.63*x+.37*y)
        for value in (-1,101):
            with self.assertRaises(ValueError):
                bw.compensate(x,value)
