"""验证拥挤场景关联的唯一性、歧义拒绝与输入空缺。"""
import unittest
from vnl_wham import associate


class AssociationTests(unittest.TestCase):
    def test_unique_mapping_with_reversed_order(self):
        poses = [[0, 0, 20, 40], [50, 0, 70, 40]]
        matches = associate(poses, poses[::-1], .2, .05)
        self.assertEqual([(m['pose_index'], m['mot_index']) for m in matches], [(0, 1), (1, 0)])
        self.assertTrue(all(m['accepted'] for m in matches))

    def test_ambiguous_overlap_is_not_an_identity(self):
        box = [0, 0, 20, 40]
        self.assertFalse(associate([box], [box, box], .2, .05)[0]['accepted'])
        self.assertFalse(associate([box, box], [box], .2, .05)[0]['accepted'])

    def test_empty_or_disjoint_has_no_accepted_match(self):
        self.assertEqual(associate([], [[0, 0, 1, 1]], .2, .05), [])
        self.assertEqual(associate([[0, 0, 1, 1]], [], .2, .05), [])
        self.assertFalse(associate([[0, 0, 1, 1]], [[5, 5, 6, 6]], .2, .05)[0]['accepted'])


if __name__ == '__main__':
    unittest.main()
