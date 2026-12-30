from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
import bw
import numpy as np
from pathlib import Path
import tifffile


def fixture():
    f=np.array([3000,6000,6100,4000])
    c=SimpleNamespace(linear=np.tile(f.reshape(2,2),(100,100)).astype('float32'),
                      code_range=np.ones(4)*12000,body='A',seconds=.04,iso=100,aperture=8,sha256='a')
    return c,f


class Inversion(unittest.TestCase):
    def test_base_density(self):
        c,f=fixture()
        np.testing.assert_equal(bw.base(c,(0,0,50,50)),f)
        c.linear[100:]*=.1
        t=bw.transmission(c,f)
        np.testing.assert_allclose(t,bw.transmission(c,f,100*bw.weights(f)),rtol=1e-6)
        self.assertAlmostEqual(bw.estimate(bw.density(t),(0,0,200,200)),1,places=5)
        np.testing.assert_allclose(bw.render(bw.density(t),1)[::100,0],[0,1],atol=1e-6)

    def test_native_sites(self):
        c,f=fixture()
        c.linear*=.8
        c.linear[100,100:102]=[.2*f[0],.4*f[1]]
        c.linear[101,100:102]=[.1*f[2],.6*f[3]]
        t=bw.transmission(c,f)
        self.assertEqual(t.shape,c.linear.shape)
        np.testing.assert_allclose(t[100:102,100:102],[[.2,.4],[.1,.6]],atol=1e-6)
        np.testing.assert_allclose(t[:40],.8,atol=1e-6)

    def test_full_rotation_and_stripe_boundaries(self):
        c,f=fixture()
        for h,w in ((512,300),(513,301),(514,301),(513,300)):
            c.rotated=False
            c.linear=np.tile(f.reshape(2,2),((h+1)//2,(w+1)//2))[:h,:w].astype('float32')
            c.linear*=np.random.default_rng(42).uniform(.485,.515,(h,w))
            t=bw.transmission(c,f)
            self.assertEqual(t.shape,(h,w))
            c.rotated=True
            c.linear=c.linear[::-1,::-1]
            np.testing.assert_allclose(bw.transmission(c,f),t[::-1,::-1],atol=1e-6)

    def test_channel_weights_in_flat_regions(self):
        c,f=fixture()
        c.linear[::2,::2]*=.998
        np.testing.assert_allclose(bw.transmission(c,f),1-.002*f[0]/sum(f),atol=1e-6)
        self.assertEqual(bw.sample_cells((1,5,39,49)),(1,3,19,24))

    def test_native_export(self):
        c,f=fixture()
        c.linear[1::2,:]*=.25
        d=bw.density(bw.transmission(c,f))
        with TemporaryDirectory() as folder:
            out=Path(folder)/"native.tif"
            bw.export(out,d,(0,0,200,200),1,1,0)
            a=tifffile.imread(out)
            self.assertEqual(a.shape,c.linear.shape)
            self.assertTrue(np.all(a[::2]<2))
            self.assertTrue(np.all(a[1::2]>39000))

    def test_adaptive_highlights(self):
        samples=np.linspace(.1,.7,10000)
        normal=np.percentile(samples,99.9)
        self.assertAlmostEqual(bw.adaptive_white(samples),normal)
        samples[-50:]=1.7
        white=bw.adaptive_white(samples)
        self.assertGreaterEqual(white,np.percentile(samples,99))
        self.assertLess(white,1.)
        samples[-500:]=1.7
        self.assertAlmostEqual(bw.adaptive_white(samples),1.7)

    def test_compensated_midtones(self):
        for white in (.662,.805):
            self.assertEqual(bw.auto_midtones(.323,white,soft=True,compensation=100),1.25)
        levels=[bw.auto_midtones(.323,.805,compensation=k) for k in (0,50,100)]
        self.assertTrue(levels[0]<levels[1]<levels[2])
        self.assertEqual(bw.auto_midtones(.1,1,compensation=100),bw.auto_midtones(.1,1))

    def test_auto_midtones(self):
        self.assertEqual(bw.auto_midtones(.5,1),1)
        self.assertEqual(bw.auto_midtones(.01,1),.93)
        self.assertEqual(bw.auto_midtones(.99,1),1.35)
        self.assertEqual(bw.auto_midtones(None,1),1)
        for gamma in (None,.6):
            power=bw.auto_midtones(.43,.9,.03,gamma,True)
            before=bw.render(.43,.9,1,.03,gamma,soft=True)
            after=bw.render(.43,.9,power,.03,gamma,soft=True)
            self.assertGreater(after,before)
            self.assertLess(after,.5)

    def test_estimated_white(self):
        d=np.full((100,100),1.0,dtype=np.float32)
        d[:50]=.5
        rect=(0,0,100,100)
        end=bw.estimate(d,rect)
        self.assertAlmostEqual(end,1.0)
        self.assertAlmostEqual(float(bw.render(d,end)[0,0]),.5)

    def test_rejections(self):
        c,f=fixture()
        ref,_=fixture()
        ref.iso=200
        with self.assertRaises(ValueError): bw.match(c,ref)
        c.linear[:]=12000
        with self.assertRaises(ValueError): bw.base(c,(0,0,100,100))
        with self.assertRaises(ValueError): bw.estimate(np.zeros((100,100)),(0,0,100,100))

    def test_tiff(self):
        with TemporaryDirectory() as folder:
            p=Path(folder)/"test.tif"
            d=np.linspace(0,1,4096).reshape(128,32)
            bw.export(p,d,(0,0,32,128),1,1,1)
            with tifffile.TiffFile(p) as tif:
                page=tif.pages[0]
                self.assertEqual(page.bitspersample,16)
                self.assertEqual(page.samplesperpixel,1)
                self.assertEqual(page.tags[34675].value,bw.GRAY.read_bytes())
                np.testing.assert_equal(page.asarray(),np.rint(np.rot90(d)*65535))
            with self.assertRaises(FileExistsError): bw.export(p,d,(0,0,32,128),1,1,1)

    def test_suggest_crop(self):
        for d in (np.zeros((800,1200)),np.ones((800,1200))):
            self.assertIsNone(bw.suggest_crop(d))
        d[0:30]=d[-50:]=0
        d[:,:30]=d[:,-90:]=0
        for img in (d,d.T):
            x,y,a,b=bw.suggest_crop(img)
            self.assertTrue(np.all(img[y:b,x:a]==1))
            self.assertEqual(max(a-x,b-y)*2,min(a-x,b-y)*3)
            self.assertGreater((a-x)*(b-y),.75*img.size)

    def test_skew(self):
        d=np.zeros((1000,1500),dtype='float32')
        d[50:950,75:1425]=.5
        self.assertEqual(bw.frame_angle(d),0)
        self.assertIs(bw.straighten(d,0),d)
        self.assertEqual(bw.frame_angle(np.ones_like(d)),0)
        for degrees in (.44,-.7,1.3):
            tilted=bw.straighten(d,-degrees)
            angle=bw.frame_angle(tilted)
            self.assertAlmostEqual(angle,degrees,delta=.05)
            corrected=bw.straighten(tilted,angle)
            rect=bw.suggest_crop(corrected)
            self.assertIsNotNone(rect)
            self.assertGreater(bw.region(corrected,rect).min(),.48)

    def test_inset_only_crossed_edges(self):
        shape=(800,1200)
        bounds=(21,32,1150,770)
        self.assertEqual(bw.inset_crop((-50,90,900,900),shape,0,bounds),(21,90,900,770))
        rect=(120,100,1000,700)
        self.assertEqual(bw.inset_crop(rect,shape,3,bounds),rect)
        with self.assertRaises(ValueError):
            bw.inset_crop((0,0,50,45),shape,0,bounds)

    def test_rotation_fill_never_in_crop(self):
        for shape in ((801,1200),(1200,801)):
            h,w=shape
            for angle in (-3,-.44,.44,3):
                d=bw.straighten(np.ones(shape,dtype='float32'),angle)
                for rect in ((0,0,w,h),(0,0,w//2,h//2),(w//2,h//2,w,h)):
                    safe=bw.inset_crop(rect,shape,angle)
                    self.assertTrue(np.all(bw.region(d,safe)==1))
                    self.assertEqual(bw.inset_crop(safe,shape,angle),safe)

    def test_one_missing_edge(self):
        d=np.zeros((800,1200))
        d[40:760,:1120]=.6
        for turns in range(4):
            img=np.rot90(d,turns)
            rect=bw.suggest_crop(img)
            self.assertIsNotNone(rect)
            self.assertTrue(np.all(bw.region(img,rect)==.6))

    def test_black_point(self):
        d=np.array([-.25,0,.25,.5,.75,1,1.25])
        np.testing.assert_array_equal(bw.render(d,1),np.clip(d,0,1))
        np.testing.assert_allclose(bw.render(d,1,2,.25),[0,0,0,1/9,4/9,1,1])
        np.testing.assert_allclose(bw.render(d,1,black=-.25),[0,.2,.4,.6,.8,1,1])
        for invalid in (1,1.1):
            with self.assertRaises(ValueError):
                bw.render(d,1,black=invalid)

    def test_black_export(self):
        d=np.linspace(-.2,1.2,256*256).reshape(256,256)
        with TemporaryDirectory() as folder:
            p=Path(folder)/"black.tif"
            bw.export(p,d,(10,20,210,220),1,.8,1,.1)
            expected=np.clip((d[20:220,10:210]-.1)/.9,0,1)**.8
            np.testing.assert_array_equal(tifffile.imread(p),np.rint(np.rot90(expected)*65535))

    def test_scan_bracket(self):
        for speed,ev,frac,state in [(50,1.67063,0,"longer"),(40,1.32676,0,"longer"),
                (30,.98716,0,"ok"),(25,.65463,0,"ok"),(20,.32705,0,"caution"),
                (15,-.00892,.0039203,"warning")]:
            status,message=bw.scan_advice(1/speed,[2,ev+.01,ev,1.9],[0,0,frac,0])
            self.assertEqual(status,state)
            self.assertIn("1/25 s",message)
            self.assertIn("G2",message)

    def test_optional_one_third_stop(self):
        state,msg=bw.scan_advice(1/25,[1,.85,.82,1],[0]*4)
        self.assertEqual(state,"ok")
        self.assertIn("1/25 s looks good. 1/20 s is optional",msg)
        for flag in ("weak","uneven"):
            self.assertEqual(bw.scan_advice(1/25,[.82]*4,[0]*4,**{flag:True})[0],"warning")
        state,msg=bw.scan_advice(1/25,[.82]*4,[0,0,bw.FAIL_FRACTION,0])
        self.assertEqual(state,"warning")
        self.assertIn("clipped",msg)

    def test_scan_check(self):
        c,f=fixture()
        c.linear[1::2,::2]=9500
        values,state,msg,details=bw.check_base(c,(0,0,100,100))
        self.assertIn('G2',msg)
        self.assertEqual(state,'ok')
        c.linear[1,0]=12000
        with self.assertRaisesRegex(ValueError,'clipped.*shorter'):
            bw.base(c,(0,0,100,100))
        c.linear[:]=0
        with self.assertRaisesRegex(ValueError,'light signal'):
            bw.base(c,(0,0,100,100))
        ref,_=fixture()
        ref.seconds=.05
        with self.assertRaisesRegex(ValueError,'1/25 s.*1/20 s'):
            bw.match(c,ref)

    def test_scan_dark_and_uneven(self):
        c,_=fixture()
        c.linear[:]=20
        with self.assertRaisesRegex(ValueError,'longer'):
            bw.base(c,(0,0,100,100))
        c.linear[:100]=3500
        with self.assertRaisesRegex(ValueError,'Uneven'):
            bw.base(c,(0,0,100,100))

    def test_base_rectangle(self):
        c,_=fixture()
        c.linear=np.full((1200,1800),7000,dtype=np.float32)
        c.linear[80:-80,120:-120]=2400
        c.linear[:80,600:1200]=13000
        c.linear[-80:,600:1200]=4000
        rect,edges=bw.suggest_base(c)
        self.assertGreaterEqual(len(edges),3)
        self.assertIsNotNone(rect)
        self.assertTrue(all(np.all(p==7000) for p in bw.planes(c,rect)))
        self.assertTrue(bw.uniform_base(bw.base_spread(c,rect)))

    def test_base_requires_support(self):
        c,_=fixture()
        c.linear=np.full((1200,1800),7000,dtype=np.float32)
        self.assertEqual(bw.suggest_base(c),(None,None))
        c.linear[80:-80,120:-120]=2400
        # The total signal is constant but individual red and blue planes vary.
        c.linear[::4,::2]+=600
        c.linear[1::4,1::2]-=600
        self.assertEqual(bw.suggest_base(c),(None,None))

    def test_base_local_defect(self):
        c,_=fixture()
        c.linear[::2,::2][:8,:8]*=.8
        stats=bw.base_spread(c,(0,0,100,100))
        self.assertLess(stats[0,0],.035)
        self.assertFalse(bw.uniform_base(stats))

    def test_eight_bit_exports(self):
        from PIL import Image
        d=np.linspace(0,1,4096).reshape(128,32)
        with TemporaryDirectory() as folder:
            for fmt,name in [('JPEG','test.jpeg'),('TIFF 8-bit','test.tif')]:
                p=Path(folder)/name
                bw.export(p,d,(0,0,32,128),1,1,1,0,fmt)
                with Image.open(p) as im:
                    self.assertEqual(im.mode,'L')
                    self.assertEqual(im.info['icc_profile'],bw.GRAY.read_bytes())
                    np.testing.assert_allclose(np.asarray(im),np.rint(np.rot90(d)*255),atol=2 if fmt=='JPEG' else 0)

    def test_linear_inversion(self):
        d=np.linspace(-.2,1.3,301)
        relative=np.clip((d-.1)/.9,0,1)
        np.testing.assert_array_equal(bw.render(d,1,1,.1),relative)
        for gamma in (.2,.6,1.6):
            expected=((10**(.9*relative/gamma)-1)/(10**(.9/gamma)-1))**(1/2.2)
            actual=bw.render(d,1,1,.1,gamma)
            self.assertTrue(np.all(np.diff(actual)>=0))
            np.testing.assert_allclose(actual,expected,atol=1e-10)
        for gamma in (0,-1,float('nan')):
            with self.assertRaises(ValueError):
                bw.render(d,1,film_gamma=gamma)

    def test_linear_formats(self):
        from PIL import Image
        d=np.tile(np.linspace(.05,1,512),(96,1))
        expected=np.rot90(bw.render(d,1,.95,.02,.6))
        with TemporaryDirectory() as folder:
            for fmt,name in [('TIFF 16-bit','a.tif'),('TIFF 8-bit','b.tif'),('JPEG','c.jpg')]:
                path=Path(folder)/name
                bw.export(path,d,(0,0,512,96),1,.95,1,.02,fmt,.6)
                with Image.open(path) as im:
                    scale=65535 if fmt=='TIFF 16-bit' else 255
                    np.testing.assert_allclose(np.asarray(im),np.rint(expected*scale),atol=2 if fmt=='JPEG' else 0)
                    self.assertEqual(im.info['icc_profile'],bw.GRAY.read_bytes())

    def test_safe_replace(self):
        from unittest.mock import patch
        with TemporaryDirectory() as folder:
            out=Path(folder)/"photo.tif"
            out.write_bytes(b"old")
            args=(out,np.ones((32,32)),(0,0,32,32),1,1,0)
            with patch.object(tifffile,'imwrite',side_effect=OSError("full")):
                with self.assertRaises(OSError):
                    bw.export(*args,replace=True)
            self.assertEqual(out.read_bytes(),b"old")
            self.assertEqual(list(out.parent.iterdir()),[out])
            bw.export(*args,replace=True)
            self.assertTrue(np.all(tifffile.imread(out)==65535))
