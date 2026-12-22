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
