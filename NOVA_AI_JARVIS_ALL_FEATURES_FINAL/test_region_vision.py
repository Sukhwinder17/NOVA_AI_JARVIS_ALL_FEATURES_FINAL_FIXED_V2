"""Geometry tests for region capture; no screen capture or API requests."""
import unittest
from PyQt6.QtCore import QRect
from core.region_vision import crop_bounds

class RegionTests(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(crop_bounds(QRect(10, 20, 100, 50), 800, 600, 800, 600), (10,20,100,50))
    def test_hidpi(self):
        self.assertEqual(crop_bounds(QRect(10, 20, 100, 50), 800, 600, 1600, 1200), (20,40,200,100))
    def test_clip(self):
        self.assertEqual(crop_bounds(QRect(790, 590, 20, 20), 800, 600, 800, 600), (790,590,10,10))
    def test_fractional(self):
        self.assertEqual(crop_bounds(QRect(1, 1, 3, 3), 800, 600, 1000, 750), (1,1,4,4))

if __name__ == "__main__":
    unittest.main()
