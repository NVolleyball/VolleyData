"""纯程序化路径的合成边界回归。"""
import unittest

import numpy as np

from vis_clocks import diagnostics, select
from vis_reader import Reader
from vis_sequence import anomalies, match_path, skeleton, summarize, windows


class Alignment(unittest.TestCase):
    def setUp(self):
        points=[[1,0],[1,1],[2,1],[3,1],[0,1],[1,1],[1,2]]
        self.states=skeleton([dict(set=1 if i<4 else 2,rally=i+1,score_after=p) for i,p in enumerate(points)])
        self.obs=[]
    def add(self,t,p,sets=(0,0)):
        self.obs.append(dict(pts=t,points=list(p),sets=list(sets),quality=.95,status='read',frame=str(t)))
    def test_outlier_missing_and_terminal(self):
        for t,p in [(0,[0,0]),(4,[1,0]),(7,[2,0]),(8,[2,0]),(12,[1,1]),(18,[3,1])]:
            self.add(t,p)
        self.add(19,[3,1],(1,0))
        self.add(70,[0,0],(1,0))
        match_path(self.states,self.obs)
        groups,changes=summarize(self.states,self.obs)
        self.assertNotIn(3,changes)
        self.assertIsNone(changes[4]['bracket'])
        self.assertEqual(len(groups[4]),2)
        self.assertEqual(anomalies(self.states,self.obs)[0]['kind'],'possible_score_correction')
        self.assertEqual(self.obs[2]['state'],None)
    def test_global_path_resists_premature_future_score(self):
        for i,p in enumerate([[0,0],[3,1],[1,0],[1,1],[2,1],[3,1]]):
            self.add(i,p)
        match_path(self.states,self.obs)
        self.assertIsNone(self.obs[1]['state'])
        self.assertEqual([o['state'] for o in self.obs[2:]],[1,2,3,4])
    def test_plan_covers_gap_wide_terminal(self):
        self.add(0,[0,0])
        self.add(15,[1,0])
        self.add(40,[2,1])
        self.add(95,[0,0],(1,0))
        match_path(self.states,self.obs)
        result=windows(self.states,self.obs,150)
        for t in (8,25,60,130):
            self.assertTrue(any(a<=t<=b for a,b in result))
    def test_swapped_orientation_and_icon(self):
        from pathlib import Path
        from PIL import Image,ImageFont,ImageDraw
        from vis_sampling import load
        reader=Reader(load(Path(__file__).with_name('layouts')/'vnl_2023_2024_bottom.json'),['USA','JPN'])
        font=ImageFont.truetype('DejaVuSans-Bold.ttf',30)
        for side in ['USA','JPN']:
            im=Image.new('RGB',(920,100),'navy')
            d=ImageDraw.Draw(im)
            for name,(x,y,xx,yy) in reader.profile['fields'].items():
                left=name.startswith('left')
                if name.endswith('points'):
                    d.rectangle((x,y,xx,yy),fill='#e24545')
                val=(side if left else ('USA' if side=='JPN' else 'JPN')) if name.endswith('team') else ('0' if name.endswith('sets') else ('12' if left else '8'))
                d.text((x+8,y),val,font=font,fill='white')
                if name.endswith('team'):
                    d.ellipse((xx-29,3,xx-3,30),fill='yellow')
            o=reader.read(np.asarray(im)[:,:,::-1])
            self.assertEqual(o['points'],[12,8] if side=='USA' else [8,12])
    def test_touching_digits(self):
        from pathlib import Path
        from PIL import Image,ImageFont,ImageDraw
        from vis_sampling import load
        reader=Reader(load(Path(__file__).with_name('layouts')/'vnl_2023_2024_bottom.json'),['USA','ITA'])
        im=Image.new('L',(90,50))
        ImageDraw.Draw(im).text((2,0),'88',font=ImageFont.truetype('DejaVuSans-Bold.ttf',34),fill=255)
        mask=(np.array(im)>128).astype('uint8')
        mask[21,15:35]=1
        ranked=reader.digits(reader.components(mask))
        self.assertEqual(max(ranked,key=ranked.get),88)


class Clocks(unittest.TestCase):
    def rows(self,kind):
        rows=[]
        for i in range(1,101):
            s=1+int(i>50)
            t=i*30
            edit=10 if kind=='edit' and i>=37 else 0
            offset=50+edit+(.004*t if kind=='drift' else 0)
            a=t-60-(7 if kind=='official' and s==2 else 0)
            rows.append(dict(rally=i,set=s,rally_end=t,last_action=a,lo=t+offset-.4,hi=t+offset+.4))
        return rows
    def test_models_and_attribution(self):
        for kind,name in [('flat','constant'),('drift','affine'),('edit','piecewise_constant'),('official','per_set_constant')]:
            rows=self.rows(kind)
            m={clock:select(rows,clock) for clock in ('rally_end','last_action')}
            self.assertEqual(m['last_action']['selected'],name)
            boundary=diagnostics(rows,m)['boundaries']
            if kind in ('edit','official'):
                self.assertIn('possible_video_edit' if kind=='edit' else 'official_action_clock_shift',[r['cause'] for r in boundary])
    def test_no_holdout_leak(self):
        rows=self.rows('official')
        old=select(rows,'last_action')
        for r in rows:
            if r['rally']%5==0:
                r['lo']+=1000
                r['hi']+=1000
        new=select(rows,'last_action')
        for k in ('selected','parameters','training_candidates'):
            self.assertEqual(old[k],new[k])
        self.assertNotEqual(old['test'],new['test'])
        self.assertFalse(set(old['test_rallies']) & set(old['train_rallies']))

if __name__=='__main__':
    unittest.main()
