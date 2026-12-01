"""验证长视频时间轴、尾窗、恢复及预处理；不依赖模型或 GPU。"""
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from stream_analytics import iter_windows, recover, export


class StreamTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2] / 'experiments'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix='20261201_temporal_events_stream_test_', dir=root)
        self.root = Path(self.temp.name)
        self.video = self.root / 'synthetic.avi'
        writer = cv2.VideoWriter(str(self.video), cv2.VideoWriter_fourcc(*'MJPG'), 25, (64, 48))
        for i in range(61):
            writer.write(np.full((48, 64, 3), i*3, np.uint8))
        writer.release()

    def tearDown(self):
        self.temp.cleanup()

    def test_windows_and_one_frame_tail(self):
        windows = list(iter_windows(self.video, 0, 61, 30))
        self.assertEqual([(m['start_frame'], m['end_frame_exclusive']) for m, _ in windows], [(0,30),(30,60),(60,61)])
        self.assertEqual(windows[-1][0]['sample_frames'], [60]*16)
        for meta, frames in windows:
            self.assertEqual(len(frames), 16)
            self.assertEqual(frames[0].shape, (224,224,3))
            self.assertLess(abs(float(frames[0].mean())-meta['start_frame']*3), 3)
        resumed = list(iter_windows(self.video, 30, 61, 30))
        self.assertEqual(resumed[0][0], windows[1][0])
        np.testing.assert_array_equal(resumed[0][1], windows[1][1])

    def test_decode_failure_is_not_success(self):
        with self.assertRaisesRegex(ValueError, '提前解码结束'):
            list(iter_windows(self.video, 60, 65, 30))

    def test_resume_partial_line_and_reject_gap(self):
        path = self.root/'windows.jsonl'
        row = {'start_frame':0, 'end_frame_exclusive':30}
        path.write_text(json.dumps(row)+'\n'+ '{"start_frame":')
        self.assertEqual(recover(path, 0, 61, 30), [row])
        self.assertTrue(path.read_bytes().endswith(b'\n'))
        path.write_text(json.dumps(dict(start_frame=1,end_frame_exclusive=31))+'\n')
        with self.assertRaisesRegex(ValueError, '不连续'):
            recover(path, 0, 61, 30)

    def test_export_preserves_short_tail_and_state_changes(self):
        rows=[]
        for start,end,state in [(0,30,'PLAY'),(30,60,'PLAY'),(60,61,'NO_PLAY')]:
            rows.append(dict(start_frame=start,end_frame_exclusive=end,start_seconds=start/25,end_seconds=end/25,
                             state=state,confidence=1,p_no_play=state=='NO_PLAY',p_play=state=='PLAY',p_service=0))
        durations=export(rows,self.root,25)
        self.assertAlmostEqual(sum(durations.values()),61/25)
        segments=json.loads((self.root/'segments.json').read_text())['segments']
        self.assertEqual(len(segments),2)
        self.assertEqual(segments[-1]['end_seconds'],61/25)


if __name__ == '__main__':
    unittest.main()
