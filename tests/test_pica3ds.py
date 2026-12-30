from pathlib import Path
import tempfile
import unittest
from tools import probe_pica3ds as p

class PicaProbeTests(unittest.TestCase):
    def test_guarded_mapping(self):
        f=p.SyntheticFrames()
        self.assertTrue(f.map(None,p.BASE,4))
        self.assertEqual(f.map(None,p.BASE+p.TOP_SIZE,4),f.map(None,p.BASE,4)+p.TOP_SIZE)
        self.assertIsNone(f.map(None,p.BASE-1,4))
        self.assertIsNone(f.map(None,p.BASE+p.TOP_SIZE+p.BOTTOM_SIZE-1,4))
        self.assertIsNone(f.map(None,p.BASE,0))
        self.assertEqual(f.screens[0].stride,960)
        self.assertEqual(f.screens[1].address,p.BASE+p.TOP_SIZE)

    def test_ppm_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"synthetic.ppm"
            path.write_bytes(b"P6\n# fixture\n400 480\n255\n"+bytes([0,128,255,255,128,0])*(400*480//2))
            self.assertEqual(p.validate_ppm(path),(400,480))
            path.write_bytes(b"P6\n400 480\n255\n"+bytes(400*480*3))
            with self.assertRaises(ValueError): p.validate_ppm(path)
            path.write_bytes(b"P6\n400 480\n255\n"+bytes(3))
            with self.assertRaises(ValueError): p.validate_ppm(path)

if __name__=="__main__":
    unittest.main()
