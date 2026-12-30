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


class AutoFrameTests(unittest.TestCase):
    def test_landscape_with_border(self):
        from types import SimpleNamespace
        image=np.zeros((1600,1000),np.float32)
        image[250:1350,150:850]=63000
        image[280:1320,180:820]=12000
        image[310,250]=1000
        for data in (image,image.T,image[::-1,::-1]):
            scan=SimpleNamespace(linear=data,heif=True)
            result=heif.auto_frame(scan)
            self.assertEqual(result.linear.shape,(728,1128))
            expected=data[236:1364,136:864] if data.shape==image.shape else data[136:864,236:1364]
            np.testing.assert_array_equal(result.linear,np.rot90(expected) if data.shape==image.shape else expected)
            self.assertIs(scan.linear,data)

    def test_missing_outer_edge(self):
        d=np.zeros((800,600),np.float32)
        d[:700,120:480]=60000
        self.assertIsNone(heif.film_bounds(d))
        self.assertIsNone(heif.film_bounds(np.ones_like(d)*50000))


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

    def test_phone_scan_with_wide_margins_and_small_rotation(self):
        im=Image.new("L",(1134,2016),0)
        ImageDraw.Draw(im).polygon([(236,485),(846,480),(853,1392),(243,1397)],fill=1)
        d=np.asarray(im,dtype=np.float32)
        d[:420]=d[1470:]=1
        for array in (d,d.T,d[::-1,::-1]):
            result=heif.rectify(array)
            self.assertIsNotNone(result)
            for view in (result,result.T,result[:,::-1],result.T[:,::-1]):
                edge=(view[80:-80]>.5).argmax(axis=1)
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
            sheet=root/'proof.pdf'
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
