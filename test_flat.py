# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from types import SimpleNamespace
import unittest
import numpy as np
import bw
from camerabw import flat as ff

BASE=np.array([3000,6000,6100,4000.])


def falloff(h,w,strength=.4):
    """Off-centre light falloff with a slightly different shape in each channel."""
    y,x=np.mgrid[:h,:w]
    light=np.empty((h,w))
    for i,(r,k) in enumerate(bw.POSITIONS):
        d=((x-.45*w)/w)**2+((y-.6*h)/h)**2
        light[r::2,k::2]=(1-strength*(1+.1*i)*d)[r::2,k::2]
    return light


def capture(scene,sha,levels=BASE,**kw):
    h,w=scene.shape
    linear=np.tile(np.reshape(levels,(2,2)),((h+1)//2,(w+1)//2))[:h,:w]*scene
    values=dict(path=Path(sha+'.CR2'),linear=linear.astype('float32'),code_range=np.ones(4)*12000,
                body='A',seconds=.04,iso=100,aperture=8,sha256=sha,rotated=False)
    return SimpleNamespace(**(values|kw))


class FlatField(unittest.TestCase):
    def setUp(self):
        self.light=falloff(1201,1801)
        noise=np.random.default_rng(1).normal(1,.01,self.light.shape)
        self.flat=ff.build(capture(self.light*noise,'flat',BASE*1.5,seconds=.02))
        self.scene=np.ones(self.light.shape)
        self.scene[200:1000,300:1500]=.1

    def test_restores_density(self):
        for rotated in (False,True):
            scan=capture(self.scene*self.light,'scan')
            clean=capture(self.scene,'clean')
            if rotated:
                for c in (scan,clean):
                    c.linear,c.rotated=c.linear[::-1,::-1],True
            def result(c):
                f=bw.base(c,(10,10,60,60))
                return bw.density(bw.transmission(c,f))
            expected=result(clean)
            before=np.abs(result(scan)-expected).max()
            self.assertTrue(ff.apply(scan,self.flat))
            after=np.abs(result(scan)-expected).max()
            self.assertGreater(before,.04)
            self.assertLess(after,.003)

    def test_apply_twice_and_remove(self):
        scan=capture(self.light,'scan')
        original=scan.linear
        ff.apply(scan,self.flat)
        once=scan.linear
        ff.apply(scan,self.flat)
        np.testing.assert_array_equal(scan.linear,once)
        ff.remove(scan)
        self.assertIs(scan.linear,original)
        self.assertIsNone(scan.flat)

    def test_saturation_uses_sensor_values(self):
        # Clipped at the brightest part of the light. The correction lowers
        # those values and must not hide the clipping.
        scan=capture(self.light,'scan')
        scan.linear[560:760,700:900]=12000
        ff.apply(scan,self.flat)
        self.assertLess(scan.linear[660,800],12000)
        with self.assertRaisesRegex(ValueError,'clipped'):
            bw.base(scan,(350,280,450,380))
        # Headroom matches the uncorrected scan at the same place.
        plain=capture(self.light,'scan')
        corrected=capture(self.light,'scan')
        ff.apply(corrected,self.flat)
        rect=(10,10,60,60)
        self.assertEqual(bw.check_base(plain,rect)[3],bw.check_base(corrected,rect)[3])

    def test_rejects_unusable_flats(self):
        cases=[(self.light,BASE*2.1,'clipped'),(self.light,BASE*.02,'too dark'),
               (self.scene,BASE,'dark areas'),(np.where(self.scene<1,.85,1),BASE,'not blank')]
        for scene,levels,message in cases:
            with self.subTest(message=message),self.assertRaisesRegex(ValueError,message):
                ff.build(capture(scene,'x',levels))

    def test_match(self):
        for change in (dict(body='B'),dict(aperture=11),dict(linear=np.zeros((10,10)))):
            with self.assertRaisesRegex(ValueError,'must match'):
                ff.apply(capture(self.light,'scan',**change),self.flat)
        self.assertFalse(ff.apply(capture(self.light,'scan',aperture=None),self.flat))
        self.assertTrue(ff.apply(capture(self.light,'scan',iso=200,seconds=1),self.flat))
        with self.assertRaisesRegex(ValueError,'same image'):
            ff.apply(capture(self.light,'flat'),self.flat)
        self.assertTrue(ff.apply(capture(self.light,'flat'),self.flat,same=True))
