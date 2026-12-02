"""自动起落与接地窗口的关键行为；不使用真实三例标注作期望值。"""
import unittest
import numpy as np
from auto_grounding import detect,estimate_anchor,reconstruct_track


DETECT={'context_seconds':.2,'min_seconds':.2,'max_seconds':1.2,'min_foot_lift_body':.08,
        'min_hip_lift_body':.06,'max_lift_body':.85,'max_fit_rmse_body':.06,'min_fit_gain':.35,
        'contact_threshold':.5,'min_low_contact_fraction':.35,'separation_seconds':.12}
GROUND={'lower_foot_strength':20,'contact_strength':2,'anchor_seconds':.2,'anchor_huber_m':.15,
        'anchor_max_rmse_m':.25,'max_ground_speed_m_s':8}
FILTER={'order':5,'cutoff_hz':1.3,'gap_fill_max_frames':3,'edge_pad_frames':20}


def sample(fps=25):
    n=3*fps;a=fps;b=round(1.7*fps);t=(np.arange(n)-a)/(b-a)
    hump=np.where((t>0)&(t<1),4*t*(1-t),0)
    q=t[:,None]*np.array([.1,.12])+hump[:,None]*np.array([.3,.4])
    world=np.zeros((n,2,2));world[:,:,0]=np.arange(n)[:,None]/fps;world[:,1,1]=.2
    uv=world*100+100
    contact=np.full((n,4),.8);contact[a+1:b]=.2
    return {'q':q,'fps':fps,'segment':np.zeros(n,int),'hip_conf':np.ones(n),
            'contact':contact,'uv':uv,'world':world,'height':200,'lo':0,'hi':n-1,'id':1},a,b


class AutomaticTests(unittest.TestCase):
    def test_find_complete_arc_at_two_frame_rates(self):
        for fps in [25,30]:
            tr,a,b=sample(fps);events,_=detect(tr,DETECT)
            self.assertEqual(len(events),1)
            self.assertLessEqual(abs(events[0]['a']-a),1)
            self.assertLessEqual(abs(events[0]['b']-b),1)

    def test_linear_motion_or_contact_alone_is_not_jump(self):
        tr,_,_=sample();tr['q']=np.arange(len(tr['q']))[:,None]*np.array([[.01,.02]])
        tr['contact'][:]=.1
        self.assertEqual(detect(tr,DETECT)[0],[])

    def test_no_pair_crosses_missing_or_identity_segment(self):
        tr,a,b=sample();m=(a+b)//2;tr['q'][m]=np.nan;tr['segment'][m]=-1
        for e in detect(tr,DETECT)[0]:self.assertFalse(e['a']<m<e['b'])
        tr,a,b=sample();tr['segment'][m:]=1
        for e in detect(tr,DETECT)[0]:self.assertFalse(e['a']<m<e['b'])

    def test_joint_vertical_offset_does_not_change_boundaries(self):
        tr,_,_=sample();first=detect(tr,DETECT)[0]
        tr['q']+=np.array([100.,-40.]);second=detect(tr,DETECT)[0]
        self.assertEqual([(e['a'],e['b']) for e in first],[(e['a'],e['b']) for e in second])

    def test_anchor_uses_ground_only_and_refuses_missing(self):
        tr,a,b=sample();raw=tr['world'][:,0];air=np.zeros(len(raw),bool);air[a+1:b]=True
        anchor,info=estimate_anchor(raw,tr,a,-1,air,GROUND)
        np.testing.assert_allclose(anchor,raw[a],atol=1e-10)
        self.assertTrue(all(f<=a for f in info['frames']))
        raw[a-4:a+1]=np.nan
        anchor,info=estimate_anchor(raw,tr,a,-1,air,GROUND)
        self.assertIsNone(anchor)

    def test_long_gap_is_retained_and_support_weights_sum_to_one(self):
        tr,a,b=sample();tr['world'][5:12]=np.nan;tr['uv'][5:12]=np.nan
        result=reconstruct_track(tr,[],GROUND,FILTER)
        self.assertTrue(all(x is None for x in result['corrected'][5:12]))
        self.assertTrue(all(abs(sum(w)-1)<1e-8 for w in result['weights'] if w))


if __name__=='__main__':unittest.main()
