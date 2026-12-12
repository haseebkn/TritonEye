"""Render the provisional HH/HV comparison locally with no remote assets."""

from __future__ import annotations

import base64
import json
from typing import Any

import numpy as np

from agents.public_cache import publish_once, read_metadata

ORDER = ("Probable vessel", "Possible vessel", "Uncertain")
Row = dict[str, Any]


def render(cases: list[Row], images: dict[str, np.ndarray[Any, Any]]) -> bytes:
    """Preserve the native samples and pixel offsets of each 81 x 81 crop."""
    if not cases or len({c["object_id"] for c in cases}) != len(cases):
        raise ValueError("Expected distinct comparison cases")

    def priority(c: Row) -> tuple[int, bool, str]:
        label = c["classification"]
        rank = ORDER.index(label) if label in ORDER else len(ORDER)
        return rank, c["confidence"] == "low", c["object_id"]

    cards = []
    for case in sorted(cases, key=priority):
        x, y = case["xy"]
        source = images[case["image_id"]]
        if source.shape != (2, 512, 512) or not (30 <= x < 482 and 30 <= y < 482):
            raise ValueError("Expected in-support centre and two native bands")
        left, top = [max(0, min(i - 40, 431)) for i in (x, y)]
        crop = source[:, top : top + 81, left : left + 81]
        if not np.isfinite(crop).all() or (crop <= -60).any():
            raise ValueError("Invalid backscatter in review crop")
        pixels = base64.b64encode(crop.astype("<f4").tobytes()).decode("ascii")
        cards.append(dict(case, left=left, top=top, pixels=pixels))
    payload = json.dumps(cards, allow_nan=False).replace("<", r"\u003c")
    return _HTML.replace("__CARDS__", payload).encode()


_HTML = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TritonEye · HH/HV review</title>
<style>
*{box-sizing:border-box}
body{background:#eff4f4;color:#163338;margin:0;font:15px/1.45 system-ui,sans-serif}
main{max-width:1150px;margin:auto;padding:18px}
header,nav,section,.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header,.row{justify-content:space-between}
header{border-bottom:1px solid #bfd1d1;padding-bottom:12px}
header strong{font-size:18px;letter-spacing:-.5px}
header span{color:#815311;background:#fff1cf;padding:4px 12px;border-radius:20px}
nav{margin:16px 0}
button,select{border:1px solid #afc8ca;background:white;color:#163338;
border-radius:7px;font:inherit;padding:7px 10px;cursor:pointer;max-width:100%}
button:hover,select:hover{border-color:#00716b}
#next{background:#006960;color:white;border-color:transparent}
#counter{margin-right:auto;font-variant-numeric:tabular-nums;color:#41656a}
article{display:grid;gap:16px;grid-template-columns:minmax(0,1fr) 304px}
aside,.plots{border-radius:12px;overflow:hidden}
.plots{background:#102830;color:#f2fafb;padding:14px}
.plots select{font-size:13px;background:#193a43;color:white;border-color:#54747b}
label{cursor:pointer}
input{accent-color:#45d5bb}
section{font-size:13px;gap:15px;justify-content:center}
.bands{display:grid;grid-template-columns:1fr 1fr;margin:12px 0;gap:10px}
figure{margin:0;min-width:0}
figcaption{display:flex;justify-content:space-between;padding:0 5px;font-size:14px}
output{font-variant-numeric:tabular-nums;color:#bbdcdf}
canvas{display:block;width:100%;cursor:crosshair}
.key{color:#ffcc66}
#peak{color:#65f6e6}
#sample{display:block;text-align:center;font-size:13px;margin-top:10px}
aside{background:white;border:1px solid #d0dede;padding:18px}
h1{margin:4px 0;font-size:23px;line-height:1.18}
h2{font-size:12px;color:#326963;margin:16px 0 4px;
letter-spacing:.8px;text-transform:uppercase}
p{margin:4px 0}
#scene,footer{color:#476469;font-size:13px}
#object{font:600 14px ui-monospace,monospace;color:#006960}
#note{border-left:3px solid #e8a541;padding-left:10px;margin-top:14px;font-size:14px}
#note:empty{display:none}
footer{margin:14px 0;max-width:100ch}
@media(max-width:900px){article{grid-template-columns:1fr}}
@media(max-width:590px){.bands{grid-template-columns:1fr}main{padding:10px}}
</style>
<main>
<header><strong>TritonEye &nbsp; / &nbsp; Sentinel-1 review</strong>
<span>Provisional AI annotations · Unverified</span></header>
<nav aria-label="Case navigation">
<select id="pick" aria-label="Choose object"></select>
<span id="counter"></span>
<button id="prev">← Previous</button><button id="next">Next →</button>
</nav>
<article>
<div class="plots">
<div class="row">
<select id="stage" aria-label="Shoreline filter stage">
<option value="raw">Before filtering</option>
<option value="filtered">After filtering</option></select>
<label><input type="checkbox" id="marks" checked> Overlays</label>
<select id="scale" aria-label="Backscatter display range">
<option value="-32">−32 to +8 dB</option>
<option value="-40">−40 to 0 dB</option>
<option value="-15">−15 to +25 dB</option></select>
</div>
<div class="bands">
<figure><figcaption><b>HH</b><output id="hh"></output></figcaption>
<canvas id="a" width="800" height="800" aria-label="HH backscatter"></canvas></figure>
<figure><figcaption><b>HV</b><output id="hv"></output></figcaption>
<canvas id="b" width="800" height="800" aria-label="HV backscatter"></canvas></figure>
</div>
<section><span class="key">▭ Claude extent</span><span id="peak"></span></section>
<output id="sample"></output>
</div>
<aside aria-live="polite">
<div class="row"><span id="object"></span><small id="confidence"></small></div>
<h1 id="label"></h1><p id="scene"></p>
<h2>Before filtering</h2><p id="before"></p>
<h2>After filtering</h2><p id="after"></p>
<h2>Other explanations</h2><p id="alt"></p>
<p id="note"></p>
</aside>
</article>
<footer>Each panel shows 81 × 81 native pixels in radar geometry. Columns increase
rightward and rows downward from zero. Point at either panel to read both bands.
The display clips brightness to the selected range. Numeric σ⁰ values remain
unchanged. A one-to-one pairing within 10 pixels cannot establish vessel identity.
Contains modified Copernicus Sentinel data.</footer>
</main>
<script id="cases" type="application/json">__CARDS__</script>
<script>
'use strict';
const el = id => document.getElementById(id);
const cards = JSON.parse(el('cases').textContent);
const pick = el('pick'), stage = el('stage');
const size = 81, count = size*size, edge = 64, step = 8.75;
let item, values;
cards.forEach((c,i) => pick.add(new Option(
  c.object_id + '  ·  ' + c.classification, i)));

function inspect(x,y){
  const i = (y-item.top)*size + x-item.left;
  el('sample').textContent = 'Column ' + x + '   ·   Row ' + y;
  el('hh').textContent = values[i].toFixed(2) + ' dB';
  el('hv').textContent = values[count+i].toFixed(2) + ' dB';
}

function plot(id,band,match){
  const ctx = el(id).getContext('2d');
  const lo = Number(el('scale').value);
  ctx.clearRect(0,0,800,800);
  const tmp = document.createElement('canvas');
  tmp.width = tmp.height = size;
  const buf = tmp.getContext('2d');
  const img = buf.createImageData(size,size);
  for(let i=0; i<count; i++){
    const v = (values[i+band*count]-lo)*255/40;
    img.data.set([v,v,v,255],4*i);
  }
  buf.putImageData(img,0,0);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(tmp,edge,30,step*size,step*size);
  ctx.fillStyle = '#bbdcdf';
  ctx.font = '26px system-ui';
  for(let i=0;i<size;i+=20){
    const offset = (i+.5)*step;
    ctx.textAlign = 'center';
    ctx.fillText(item.left+i,edge+offset,776);
    ctx.textAlign = 'right';
    ctx.fillText(item.top+i,55,38+offset);
  }
  if(!el('marks').checked) return;
  const [x,y,r,b] = item.bbox;
  ctx.lineWidth = 4;
  ctx.shadowColor = 'black';
  ctx.shadowBlur = 4;
  ctx.strokeStyle = '#ffcc66';
  ctx.strokeRect(edge+(x-item.left)*step,30+(y-item.top)*step,
                 (r-x)*step,(b-y)*step);
  if(match){
    const [u,v] = match.xy;
    ctx.strokeStyle = '#65f6e6';
    ctx.beginPath();
    ctx.arc(edge+(u-item.left+.5)*step,30+(v-item.top+.5)*step,13,0,2*Math.PI);
    ctx.stroke();
  }
  ctx.shadowBlur = 0;
}

function draw(){
  const match = item[stage.value];
  el('peak').textContent = match ? '○ Paired peak' : 'No paired peak';
  el('peak').parentElement.style.visibility =
    el('marks').checked ? 'visible' : 'hidden';
  plot('a',0,match);
  plot('b',1,match);
  inspect(...item.xy);
}

function show(i){
  pick.selectedIndex = (i+cards.length)%cards.length;
  item = cards[pick.selectedIndex];
  const bytes = Uint8Array.from(atob(item.pixels), c => c.charCodeAt(0));
  const data = new DataView(bytes.buffer);
  values = Array.from({length:count*2},(_,n) => data.getFloat32(n*4,true));
  el('counter').textContent = (pick.selectedIndex+1) + ' of ' + cards.length;
  el('object').textContent = item.object_id;
  el('label').textContent = item.classification;
  el('confidence').textContent = item.confidence + ' confidence';
  el('scene').textContent = item.image_id.replaceAll('_',' ') + ' · ' +
    item.date + ' · Centre [' + item.xy.join(', ') + ']';
  const describe = p => 'Peak [' + p.xy.join(', ') + '] · ' +
    p.distance_px.toFixed(2) + ' px away';
  el('before').textContent = item.raw ? describe(item.raw) +
    (item.raw_neighbors>1 ? ' · ' + item.raw_neighbors + ' peaks in range' : '')
    : 'No paired peak';
  el('after').textContent = item.filtered ? describe(item.filtered)
    : item.raw ? 'Withheld · ' + item.raw.reason.replaceAll('_',' ')
    : 'No paired peak';
  el('alt').textContent = item.alternative;
  el('note').textContent = item.note || '';
  draw();
}
for(const id of ['a','b']){
  el(id).onpointermove = e => {
    const box = el(id).getBoundingClientRect();
    const x = Math.floor(((e.clientX-box.left)*800/box.width-edge)/step);
    const y = Math.floor(((e.clientY-box.top)*800/box.height-30)/step);
    if(x>=0 && x<size && y>=0 && y<size) inspect(x+item.left,y+item.top);
  };
  el(id).onpointerleave = () => inspect(...item.xy);
}
pick.onchange = () => show(pick.selectedIndex);
stage.onchange = el('scale').onchange = el('marks').onchange = draw;
el('prev').onclick = () => show(pick.selectedIndex-1);
el('next').onclick = () => show(pick.selectedIndex+1);
show(0);
</script>
</html>
"""


def main() -> None:
    from agents.hh_hv_review_audit import OUTPUT, _images

    review = json.loads(read_metadata(OUTPUT / "cases.json"))
    page = render(review["cases"], _images())
    publish_once(OUTPUT / "cases.html", page)


if __name__ == "__main__":
    main()
