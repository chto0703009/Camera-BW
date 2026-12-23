# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import numpy as np
import tifffile
from pypdf import PdfReader
import contacts as c


class ContactTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)

    def test_order_and_filter(self):
        for name in ('Scan_10.CR2','Scan_2.cr2','JPEG.jpg','.hidden.dng','scan.txt'):
            (self.folder/name).touch()
        self.assertEqual([p.name for p in c.raw_files(self.folder)],['Scan_2.cr2','Scan_10.CR2'])

    def test_uncropped(self):
        mosaic=np.full((120,200),3000,dtype='float32')
        mosaic[:20]*=.25
        mosaic[-10:]*=1.5
        a=c.preview(SimpleNamespace(linear=mosaic))
        self.assertEqual(a.shape,(60,100))
        self.assertEqual(a.dtype,np.uint16)
        self.assertGreater(a[0,10],a[-1,10])

    def test_multipage(self):
        items=[]
        for i in range(37):
            path=self.folder/f'Bild_{i}.CR2'
            path.touch()
            items.append(c.Proof(path,np.full((180,120),i*1500,dtype='uint16'),stamp=c.stamp(path)))
        out=self.folder/'sheet.pdf'
        c.save(out,items)
        reader=PdfReader(out)
        self.assertEqual(len(reader.pages),2)
        for page in reader.pages:
            self.assertAlmostEqual(float(page.mediabox.width)*25.4/72,210,places=3)
            self.assertAlmostEqual(float(page.mediabox.height)*25.4/72,297,places=3)
            self.assertEqual(page["/Resources"]["/XObject"]["/Sheet"]["/BitsPerComponent"],16)
        items[2].path.unlink()
        items[3].path.write_bytes(b'changed')
        restored=c.reopen(out,self.folder)
        self.assertEqual(len(restored),37)
        for i,item in enumerate(restored):
            if i in (2,3):
                self.assertIsNone(item.pixels)
            else:
                np.testing.assert_array_equal(item.pixels,items[i].pixels)
        with self.assertRaises(FileExistsError):
            c.save(out,items)

    def test_rotate_and_reopen(self):
        path=self.folder/'negative.CR2'
        path.touch()
        pixels=np.arange(35,dtype=np.uint16).reshape(5,7)
        proof=c.Proof(path,pixels,stamp=c.stamp(path))
        turned=c.rotate_proof(proof)
        np.testing.assert_array_equal(turned.pixels,np.rot90(pixels,2))
        np.testing.assert_array_equal(c.rotate_proof(turned).pixels,pixels)
        self.assertIsNone(c.rotate_proof(None))
        self.assertIsNone(c.rotate_proof(c.Proof(path,None)).pixels)
        dest=self.folder/'rotated.pdf'
        c.save(dest,[turned])
        loaded=c.reopen(dest,self.folder)[0]
        self.assertTrue(loaded.rotated)
        self.assertFalse(c.rotate_proof(loaded).rotated)
        self.assertEqual(loaded.path,path)
        np.testing.assert_array_equal(loaded.pixels,turned.pixels)

    def test_pdf_only_and_legacy_jpeg(self):
        path=self.folder/'Ångström.CR2'
        path.touch()
        item=c.Proof(path,np.full((180,120),54000,dtype='uint16'),stamp=c.stamp(path),rotated=True)
        for suffix in ('jpg','tif'):
            with self.assertRaises(ValueError):
                c.save(self.folder/f'contact.{suffix}',[item])
        data,desc=c.page([item],"Test",0,1)
        old=self.folder/'legacy.jpg'
        c.Image.fromarray((data>>8).astype('uint8')).save(old,quality=95,comment=desc.encode('ascii'))
        restored=c.reopen(old,self.folder)[0]
        self.assertTrue(restored.rotated)
        self.assertLess(abs(int(restored.pixels[50,50])-54000),512)

    def test_sheet_background(self):
        path=self.folder/'negative.CR2'
        path.touch()
        pixels=np.arange(360*540,dtype='uint16').reshape(360,540)
        item=c.Proof(path,pixels,stamp=c.stamp(path))
        for white in (False,True):
            out=self.folder/f'{white}.pdf'
            c.save(out,[item],**({'white':True} if white else {}))
            page=next(c._pages(out))[2]()
            self.assertEqual(page[0,0],65535 if white else 0)
            self.assertGreater(np.ptp(page[:100]),45000)
            self.assertGreater(np.ptp(page[490:560]),45000)
            restored=c.reopen(out,self.folder)[0]
            self.assertEqual(restored.path,path)
            np.testing.assert_array_equal(restored.pixels,pixels)

    def test_portrait_a4_boundaries(self):
        self.assertEqual([c.page_count(n) for n in (1,36,37,72,73)],[1,1,2,2,3])
        self.assertEqual(c.tile(35),(2107,3488))
        source=self.folder/'negative.CR2'
        source.touch()
        proof=c.Proof(source,np.zeros((360,540),dtype='uint16'),stamp=c.stamp(source))
        out=self.folder/'a4.pdf'
        c.save(out,[proof]*37,white=True)
        pages=list(c._pages(out))
        self.assertEqual(len(pages),2)
        last=pages[-1][2]()
        self.assertEqual(last.shape,(3976,2811))
        self.assertEqual(last[150,170],0)
        self.assertEqual(last[150,825],65535)
        self.assertEqual(len(c.reopen(out,self.folder)),37)

    def test_legacy_six_column_sheet(self):
        import json
        source=self.folder/'old.CR2'
        source.touch()
        records=[[source.name,list(c.stamp(source)),[360,540]]]*36
        data=np.zeros((2686,3524),dtype='uint16')
        data[2228:2588,2927:3467]=1234
        out=self.folder/'old.tif'
        tifffile.imwrite(out,data,metadata=None,description=json.dumps(dict(schema=c.SCHEMA,items=records)))
        loaded=c.reopen(out,self.folder)
        self.assertEqual(len(loaded),36)
        self.assertTrue(np.all(loaded[-1].pixels==1234))

    def test_numeric_filename(self):
        for name in ('a1²3.cr2','a1²10.cr2','a2.cr2'):
            (self.folder/name).touch()
        self.assertEqual([p.name for p in c.raw_files(self.folder)],['a1²3.cr2','a1²10.cr2','a2.cr2'])

    def test_pdf_replacement(self):
        from unittest.mock import patch
        path=self.folder/'roll.pdf'
        path.write_bytes(b'old')
        proof=c.Proof(self.folder/'sample.CR2',np.zeros((360,540),dtype='uint16'))
        with patch.object(c,'_write_pdf',side_effect=OSError('full')):
            with self.assertRaises(OSError):
                c.save(path,[proof],replace=True)
        self.assertEqual(path.read_bytes(),b'old')
        c.save(path,[proof],replace=True)
        self.assertEqual(len(PdfReader(path).pages),1)
