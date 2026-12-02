"""遮挡缺帧不得被折叠成相邻帧；重现身份不得被强行改号。"""
import unittest
from mot_frontend import split_observations


class SegmentsTest(unittest.TestCase):
    def test_gap_and_reappearance(self):
        rows = [{'mot_id': 2, 'frame': f} for f in [8, 3, 4, 7, 11]]
        rows += [{'mot_id': 5, 'frame': f} for f in [3, 4]]
        segments, rejected = split_observations(rows)
        self.assertEqual([(s['mot_id'], [r['frame'] for r in s['rows']]) for s in segments],
                         [(2, [3, 4]), (2, [7, 8]), (5, [3, 4])])
        self.assertEqual([r['frame'] for r in rejected[0]['rows']], [11])

    def test_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            split_observations([{'mot_id': 2, 'frame': 1}] * 2)


if __name__ == '__main__':
    unittest.main()
