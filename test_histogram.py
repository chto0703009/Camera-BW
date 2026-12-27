import unittest
import histogram
import bw
import numpy as np


class HistogramTest(unittest.TestCase):
    def test_handles(self):
        for black,white in [(-.1,.85),(.3,1.1),(0,.01)]:
            for power in [.4,.8,1,1.25,2.5]:
                points=histogram.levels(black,power,white)
                np.testing.assert_allclose(bw.render(np.array(points),white,power,black),[0,.5,1])
                self.assertAlmostEqual(histogram.exponent(points[1],black,white),power)

    def test_limits(self):
        self.assertAlmostEqual(histogram.exponent(-1,0,1),.4)
        self.assertAlmostEqual(histogram.exponent(2,0,1),2.5)

    def test_linear_handles(self):
        for black,white in [(-.1,.85),(.3,1.1),(0,.01),(.2,.201),(-.3,6)]:
            for gamma in (.2,.6,1.6):
                for power in [.4,1,1.6,2.5]:
                    points=histogram.levels(black,power,white,gamma)
                    np.testing.assert_allclose(bw.render(np.array(points),white,power,black,gamma),[0,.5,1])
                    self.assertAlmostEqual(histogram.exponent(points[1],black,white,gamma),power)

    def test_compensated_handles(self):
        for strength in (0,25,70,100):
            for gamma in (None,.6):
                for power in (.4,1,2.5):
                    points=histogram.levels(-.05,power,1.3,gamma,strength)
                    tones=bw.render(np.array(points),1.3,power,-.05,gamma,strength)
                    np.testing.assert_allclose(tones,[0,.5,1],atol=2/65535)
                    self.assertAlmostEqual(histogram.exponent(points[1],-.05,1.3,gamma,strength),power)

    def test_soft_handles(self):
        for strength in (0,100):
            for gamma in (None,.2,.6,1.6):
                for power in (.4,1,2.5):
                    mid=histogram.levels(-.05,power,1.3,gamma,strength,True)[1]
                    self.assertAlmostEqual(bw.render(mid,1.3,power,-.05,gamma,strength,True),.5,delta=2/65535)
                    self.assertAlmostEqual(histogram.exponent(mid,-.05,1.3,gamma,strength,True),power)

    def test_soft_clipping(self):
        x=np.linspace(-.2,1.2,14001)
        self.assertEqual(bw.clip_limits(0,1,True),(-.1,1.1))
        for gamma in (None,.6):
            y=bw.render(x,1,film_gamma=gamma,soft=True)
            self.assertTrue(np.all(np.diff(y)>=0))
            np.testing.assert_array_equal(y[[0,-1]],[0,1])
            self.assertGreater(y[1500],0)
            self.assertLess(y[-1501],1)
            np.testing.assert_allclose(y[3000:11001],bw.render(x[3000:11001],1,film_gamma=gamma))
        for point in (-.1,0,.1,.9,1,1.1):
            slopes=np.diff(bw.soft_fraction(point+np.array([-1,0,1])*1e-7))/1e-7
            self.assertAlmostEqual(*slopes,delta=1e-5)
