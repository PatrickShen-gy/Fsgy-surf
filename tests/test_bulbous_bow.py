import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import fsgy_surf
from bulbous_bow import BulbPolynomial, fit_product
from bonjean_calculation import MeshSlicer, submerged_properties


class BulbPolynomialTests(unittest.TestCase):
    def setUp(self):
        self.model = BulbPolynomial(np.array([1., 0., -.75, 0., -.25, 0.]),
                                    np.array([4., 0., -2., .5, -.25, .125]))

    def test_values_and_refit(self):
        x = [0., .5, .5, -.5, .5, 1.]
        y = [0., 0., 1., 1., -1., 0.]
        expected = [4., 3.1875, 1.892578125, 1.892578125, .896484375, 0.]
        np.testing.assert_allclose(self.model.evaluate(x, y), expected, atol=1e-12, rtol=0)

        axis = np.linspace(-1., 1., 9)
        x, y = (a.ravel() for a in np.meshgrid(axis, axis))
        fitted = fit_product(x, y, self.model.evaluate(x, y))
        np.testing.assert_allclose(fitted.alpha, self.model.alpha, atol=1e-10, rtol=0)
        np.testing.assert_allclose(fitted.beta, self.model.beta, atol=1e-10, rtol=0)
        self.assertAlmostEqual(fitted.evaluate(.33, -.42), self.model.evaluate(.33, -.42), places=10)

    def test_unequal_and_isolated_scales(self):
        scaled = self.model.scaled(1.25, 2., .5)
        np.testing.assert_allclose(scaled.alpha, [1., 0., -.1875, 0., -.015625, 0.])
        np.testing.assert_allclose(scaled.beta, [5., 0., -10., 5., -5., 5.])
        self.assertAlmostEqual(scaled.evaluate(1., .5), 2.36572265625, places=10)

        x = np.array([.2, -.5, .75])
        y = np.array([-1., .5, .75])
        for length, beam, draft in [(1., 1., 1.), (1.25, 1., 1.), (1., 2., 1.),
                                    (1., 1., .5), (1.25, 2., .5)]:
            scaled = self.model.scaled(length, beam, draft)
            np.testing.assert_allclose(scaled.evaluate(beam*x, draft*y),
                                       length*self.model.evaluate(x, y), atol=1e-10, rtol=0)

    def test_single_product_and_imperfect_parent(self):
        axis = np.linspace(-1., 1., 9)
        x, y = (a.ravel() for a in np.meshgrid(axis, axis))
        data = self.model.evaluate(x, y) + .25*x**2*y
        fitted = fit_product(x, y, data)
        self.assertGreater(np.linalg.norm(fitted.evaluate(x, y)-data), .1)
        for x, y in [([.1, .55], [-.7, .2]), ([-.3, .7], [-.2, .8]), ([0., .8], [-.8, .4])]:
            grid = fitted.evaluate(np.array(x)[:, None], np.array(y)[None, :])
            self.assertAlmostEqual(np.linalg.det(grid), 0., places=12)

    def test_sections_at_pointed_and_flat_ends(self):
        vertices = [[0., -1., 0.], [0., 1., 0.], [0., 0., 2.], [2., 0., 1.]]
        faces = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]
        slicer = MeshSlicer(vertices, faces)
        self.assertAlmostEqual(slicer.section(0.).area, 2.)
        self.assertAlmostEqual(slicer.section(1.).area, .5)
        tip = slicer.section(2.)
        self.assertTrue(tip.is_empty)
        self.assertEqual(submerged_properties(tip, 2.)['area_m2'], 0.)
        with self.assertRaises(ValueError):
            slicer.section(2.1)
