"""用本机字库识别六个字段。连通域与 VIS 两队字母词表共同约束队名。"""
import itertools

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def normalized(mask):
    y, x = np.nonzero(mask)
    if not len(x):
        return None
    trimmed = mask[y.min():y.max()+1, x.min():x.max()+1]
    h, w = trimmed.shape
    return cv2.resize(trimmed.astype(np.float32), (20, 30), interpolation=cv2.INTER_AREA), w/h


class Reader:
    def __init__(self, profile, teams):
        self.profile = profile
        self.teams = teams
        self.templates = {}
        for char in sorted(set('0123456789' + ''.join(teams))):
            bank, aspects = [], []
            for name in profile['fonts']:
                font = ImageFont.truetype(name, 44)
                im = Image.new('L', (80,80))
                ImageDraw.Draw(im).text((4,2), char, font=font, fill=255)
                glyph, aspect = normalized(np.asarray(im)>130)
                bank.append(glyph)
                aspects.append(aspect)
            if char == '1':
                # 无底衬线的转播字形。去掉字体基线处的横脚后重新归一。
                for name in profile['fonts']:
                    im = Image.new('L',(80,80))
                    ImageDraw.Draw(im).text((4,2), char, font=ImageFont.truetype(name,44), fill=255)
                    mask = np.asarray(im)>130
                    bottom = np.where(mask)[0].max()
                    glyph, aspect = normalized(mask[:bottom-5])
                    bank.append(glyph)
                    aspects.append(aspect)
            self.templates[char] = (np.stack(bank), np.array(aspects))

    def scores(self, mask, chars):
        glyph, aspect = normalized(mask)
        result = {}
        for c in chars:
            bank, aspects = self.templates[c]
            difference = np.abs(bank-glyph).mean(axis=(1,2))
            penalty = .12*np.minimum(1.5, abs(np.log(aspect/aspects)))
            result[c] = float(1-(difference+penalty).min())
        return result

    @staticmethod
    def components(mask):
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        chars = []
        for i in range(1,n):
            x,y,w,h,area = stats[i]
            if 14 <= h <= 36 and 2 <= w <= 54 and area >= 26:
                chars.append((x, (labels[y:y+h,x:x+w]==i).astype(np.uint8)))
        return sorted(chars,key=lambda p:p[0])

    def digits(self, chars):
        if not 1 <= len(chars) <= 2:
            return {}
        variants = [[m for _,m in chars]]
        if len(chars)==1:
            mask = chars[0][1]
            h,w = mask.shape
            if w > h*.87:
                # 接触字形中间的最窄墨迹列，同时保留单字假设。
                lo, hi = max(2,int(.27*w)), int(.74*w)
                ink=mask.sum(axis=0)
                notch=lo+int(ink[lo:hi].argmin())
                left=right=notch
                while left>lo and ink[left-1]<=ink[notch]+1:
                    left-=1
                while right<hi-1 and ink[right+1]<=ink[notch]+1:
                    right+=1
                variants.append([mask[:,:left],mask[:,right+1:]])
        candidates = {}
        for masks in variants:
            options = [sorted(self.scores(m,'0123456789').items(),key=lambda x:-x[1])[:2] for m in masks]
            for comb in itertools.product(*options):
                word = ''.join(c for c,_ in comb)
                if len(word)>1 and word[0]=='0':
                    continue
                similarity = min(score for _,score in comb)
                candidates[int(word)] = max(similarity,candidates.get(int(word),0))
        return candidates

    def team(self, chars):
        scores = {}
        for i in range(len(chars)-2):
            window = chars[i:i+3]
            if any(not -2 <= x2-x1-m1.shape[1] <= 12 for (x1,m1),(x2,_) in zip(window,window[1:])):
                continue
            for team in self.teams:
                score = np.mean([self.scores(m,[c])[c] for (_,m),c in zip(window,team)])
                scores[team] = max(float(score),scores.get(team,0))
        return scores

    def read(self, im):
        values, confidence = {}, {}
        for name,(x,y,xx,yy) in self.profile['fields'].items():
            patch = im[y:yy,x:xx]
            if name.endswith('points'):
                b,g,r = cv2.split(patch.astype(np.int16))
                if ((r-b>55)&(r-g>45)&(r>120)).mean()<.46:
                    return {'status':'hidden'}
            mask = (np.min(patch,axis=2)>156)&(np.ptp(patch,axis=2)<80)
            chars = self.components(mask.astype(np.uint8))
            is_team = name.endswith('team')
            candidates = self.team(chars) if is_team else self.digits(chars)
            ranked = sorted(candidates.items(),key=lambda item:-item[1])
            val, sim = ranked[0] if ranked else (None,0)
            margin = sim - (ranked[1][1] if len(ranked)>1 else 0)
            confidence[name] = {'similarity':round(sim,4),'margin':round(margin,4)}
            values[name] = val
        valid = all(c['similarity'] >= self.profile['min_team_similarity' if k.endswith('team') else 'min_digit_similarity']
                    and (k.endswith('team') or c['margin']>=self.profile['min_digit_margin'])
                    for k,c in confidence.items())
        valid = valid and values['left_team']!=values['right_team']
        result = dict(status='read' if valid else 'uncertain', fields=values, confidence=confidence)
        if valid:
            sides = ('left','right') if values['left_team']==self.teams[0] else ('right','left')
            result.update(points=[values[s+'_points'] for s in sides], sets=[values[s+'_sets'] for s in sides],
                          quality=min(c['similarity'] for c in confidence.values()))
        return result

    def learn_digits(self, paths):
        """在粗扫中无监督估计字形中心，用印刷字体的一对一最优指派命名。"""
        from scipy.optimize import linear_sum_assignment
        samples = []
        for path in paths[::3]:
            im = cv2.imread(str(path))
            patches = []
            for side in ['left_points','right_points']:
                x,y,xx,yy = self.profile['fields'][side]
                patch = im[y:yy,x:xx]
                b,g,r = cv2.split(patch.astype(np.int16))
                if ((r-b>55)&(r-g>45)&(r>120)).mean() < .58:
                    break
                patches.append(patch)
            if len(patches)!=2:
                continue
            for patch in patches:
                mask = ((patch.min(axis=2)>156)&(np.ptp(patch,axis=2)<80)).astype(np.uint8)
                for _,m in self.components(mask):
                    glyph,aspect = normalized(m)
                    if .17 < aspect < 1:
                        samples.append(np.r_[glyph.ravel(),np.repeat(aspect,60)])
        if len(samples)<150:
            return []
        cv2.setRNGSeed(2023)
        # 窄体 1 的左右抗锯齿差异会独占多个簇，按宽高比分层后分别聚类。
        arr=np.array(samples,np.float32)
        narrow=arr[:,-1]<.47
        if min(narrow.sum(), (~narrow).sum()) < 20:
            return []
        def cluster(data,k):
            _, labels, centers = cv2.kmeans(data,k,None,
                (cv2.TERM_CRITERIA_MAX_ITER+cv2.TERM_CRITERIA_EPS,60,.01),8,cv2.KMEANS_PP_CENTERS)
            return centers,np.bincount(labels.ravel(),minlength=k)
        thin,thin_counts=cluster(arr[narrow],2)
        wide,wide_counts=cluster(arr[~narrow],9)
        centers=np.concatenate([wide,thin])
        counts=np.r_[wide_counts,thin_counts]
        costs = []
        for center in centers:
            glyph, aspect = center[:600].reshape(30,20),center[-1]
            costs.append([min(np.abs(glyph-g).mean()+.12*abs(np.log(aspect/a))
                              for g,a in zip(*self.templates[c])) for c in '0123456789'])
        codes=np.array([0,2,3,4,5,6,7,8,9])
        rows, digits = linear_sum_assignment(np.array(costs)[:9,codes])
        learned = []
        for i,j in list(zip(rows,codes[digits]))+[(9,1),(10,1)]:
            n=int(counts[i])
            if costs[i][j]>.39 or n<5:
                continue
            c=str(j)
            glyph,aspect=centers[i,:600].reshape(30,20),centers[i,-1]
            bank,aspects=self.templates[c]
            self.templates[c]=(np.concatenate((bank,glyph[None])),np.append(aspects,aspect))
            learned.append(dict(digit=c,count=n,font_distance=float(costs[i][j])))
        return learned
