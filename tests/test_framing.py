"""Camera formats and black borders."""
import unittest

import framing


def shape(w, h, borders=(0, 0, 0, 0), display=None, **setting):
    return framing.picture(w, h, display or w/h, borders, setting)


class PictureFormat(unittest.TestCase):
    def test_automatic_and_manual_formats(self):
        # A 4:3 camera stretched between side borders, as recorded by goggles.
        goggles = shape(1280, 720, (40, 0, 40, 0))
        self.assertEqual((goggles['camera'], goggles['recorded']), ('4:3', 1.6667))
        self.assertAlmostEqual(goggles['actual'], 4/3, 3)
        self.assertEqual(shape(1280, 720)['camera'], 'source')
        self.assertAlmostEqual(shape(1280, 720, camera='4:3')['actual'], 4/3, 3)
        self.assertAlmostEqual(shape(1280, 720, camera='5:4')['actual'], 1.25)
        # A clean pillarbox already shows the right shape.
        pillar = shape(1280, 720, (160, 0, 160, 0))
        self.assertEqual((pillar['camera'], pillar['actual']), ('source', 1.3333))
        self.assertEqual(shape(720, 576)['camera'], '4:3')
        self.assertEqual(shape(720, 576, display=16/9)['camera'], 'source')
        self.assertEqual(shape(1280, 720, (40, 0, 40, 0), trim=False)['borders'], [0]*4)

    def test_invalid_settings(self):
        for bad in ({'camera': '4:0'}, {'camera': '9:1'}, {'camera': '4/3'}, {'camera': 1},
                    {'trim': 1}, {'zoom': 2}, []):
            with self.assertRaises(ValueError):
                framing.check_setting(bad)

    def test_borders_need_a_sharp_edge(self):
        def profile(column):
            columns = bytes(column(x) for x in range(200))
            return columns*16+bytes([90]*100+[0]*100)*16
        bars = profile(lambda x: 0 if x < 10 or x >= 188 else 80)
        self.assertEqual(framing.find_borders([bars]*12, 200, 100), (10, 0, 12, 0))
        menu = profile(lambda x: 80)
        self.assertEqual(framing.find_borders([bars]*10+[menu]*2, 200, 100), (10, 0, 12, 0))
        night = profile(lambda x: min(80, x//2))
        black = bytes(200*32)
        for frames in ([night]*12, [black]*12, []):
            self.assertEqual(framing.find_borders(frames, 200, 100), (0, 0, 0, 0))


if __name__ == '__main__':
    unittest.main()
