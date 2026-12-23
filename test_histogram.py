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
