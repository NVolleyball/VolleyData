'use strict';

const occlusionProbes = new Map();

window.renderOccludedJumps = function renderOccludedJumps(clip, variant) {
  const panel = $('occluded-events');
  panel.replaceChildren();
  const candidates = occlusionProbes.get(clip.id) || [];
  if (!candidates.length) {
    const cell = panel.insertRow().insertCell();
    cell.colSpan = 5;
    cell.textContent = '本片没有达到筛查条件的遮挡腾空候选。';
  }
  for (const candidate of candidates) {
    const {mot_id:mid, start, peak, end} = candidate;
    const player = [...variant.players,...variant.unassigned].find(p=>p.states[peak]?.mot_id===mid);
    const corrected = player?.events.some(e=>e.status==='corrected' && e.takeoff<=peak && e.landing>=peak);
    const row = panel.insertRow();
    row.insertCell().textContent = 'D'+mid;
    row.insertCell().textContent = 'f'+start+'–'+end;
    const action = button('f'+peak, () => {
      selected = player?.id || null;
      if (selected?.startsWith('U')) {
        $('unknown').checked = true;
        $('unassigned').value = selected;
      } else {
        $('unassigned').value = '';
      }
      seek(peak);
      draw();
    });
    action.dataset.peak = peak;
    row.insertCell().append(action);
    row.insertCell().textContent = (player?.id || '未归属')+' · '+(corrected?'有通过的校正事件':'腾空待核，未校正');
    row.insertCell().textContent = candidate.gate_reasons.join(' / ') || '未记录通过的接地证据';
  }
};

window.renderTriage = function renderTriage(index) {
  function locate(cid, target) {
    return button(target.label, async () => {
      try {
        await selectClip(cid, target.frame);
        if (c.id !== cid) return;
        if (target.method) switchMethod(target.method);
        if (target.slot) {
          selected = target.slot;
          if (selected.startsWith('U')) {
            $('unknown').checked = true;
            $('unassigned').value = selected;
          }
          draw();
        }
        if (target.window) {
          $('window').value = String(c.windows.findIndex(w => w.id === target.window));
        }
        $('viewer').scrollIntoView({block:'start'});
      } catch (error) {
        $('error').textContent = error.message;
      }
    });
  }
  for (const clip of index.clips) {
    occlusionProbes.set(clip.id, clip.occluded_jumps || []);
    const row = $('triage').insertRow();
    const [start, end] = clip.main_shot;
    row.insertCell().append(locate(clip.id, {label:clip.id, frame:start}));
    row.insertCell().textContent = clip.status;
    row.insertCell().textContent = 'f' + start + '–' + end;
    row.insertCell().textContent = clip.accepted.join(' / ') + '（共 ' + clip.windows + '）';
    row.insertCell().textContent = String(clip.disagreements);
    row.insertCell().textContent = clip.unknown.join(' / ');
    const links = row.insertCell();
    for (const target of clip.focus) links.append(locate(clip.id, target));
  }
};
