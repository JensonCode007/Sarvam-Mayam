"""HTML for one scene: the picture, the page citation and the caption.

Elements carry data-at (seconds on the video clock) and data-fx. The script in
render.py turns those into animations, so nothing here runs on its own.
"""
import re
from html import escape

LINE = 60


def cues(text, start, duration, pauses=()):
    """Split narration into caption lines.

    Timing is estimated from the length of each line, then moved to the nearest pause in the voice.
    Pauses are the seconds, from the start of the narration, at which speech starts again.
    """
    lines = []
    for sentence in re.split(r"(?<=[.!?।])\s+", " ".join(text.split())):
        # Even lines, so a long sentence never leaves one word alone at the end.
        parts = -(-len(sentence) // LINE)
        words, line = sentence.split(" "), ""
        for word in words:
            if line and parts > 1 and len(line) + len(word) / 2 >= len(sentence) / parts:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        if line:
            lines.append(line)
    total = sum(map(len, lines)) or 1
    result = []
    for line in lines:
        length = duration * len(line) / total
        result.append(dict(start=round(start, 3), end=round(start + length, 3), text=line))
        start += length
    if result:
        first = result[0]["start"]
        for line, after in zip(result, result[1:]):
            near = [first + p for p in pauses if abs(first + p - after["start"]) < .8
                    and line["start"] + .4 < first + p < after["end"] - .4]
            if near:
                line["end"] = after["start"] = round(min(near, key=lambda t: abs(t - after["start"])), 3)
    return result


def caption(lines):
    html = []
    for n, cue in enumerate(lines):
        words = cue["text"].split(" ")
        total, at, spans = len(cue["text"]) or 1, cue["start"], []
        for word in words:
            spans.append(f'<span data-fx="say" data-at="{at:.3f}">{escape(word)}</span>')
            at += (cue["end"] - cue["start"]) * (len(word) + 1) / total
        until = f' data-until="{cue["end"]:.3f}"' if n < len(lines) - 1 else ""
        html.append(f'<p data-fx="show" data-at="{cue["start"]:.3f}"{until}>{" ".join(spans)}</p>')
    return f'<div class="caption">{"".join(html)}</div>'


def spread(count, start, duration):
    """Bring items in over the first three quarters of the narration."""
    return [start + .3 + i * duration * .75 / max(count, 1) for i in range(count)]


def steps(items, unit, times, end):
    html = []
    for i, (item, at) in enumerate(zip(items, times)):
        until = times[i + 1] if i + 1 < len(times) else end + 1
        if i:
            html.append(f'<svg class="arrow" viewBox="0 0 24 34" aria-hidden="true"><path pathLength="1" '
                        f'data-fx="draw" data-at="{at - .25:.3f}" d="M12 2 V31 M4 22 L12 31 L20 22"/></svg>')
        html.append(f'<div class="step" data-fx="rise" data-at="{at:.3f}"><i data-fx="show" '
                    f'data-at="{at:.3f}" data-until="{until:.3f}"></i><b data-fx="flip" data-at="{at:.3f}" '
                    f'data-until="{until:.3f}">{escape(item["label"])}</b></div>')
    return f'<div class="steps">{"".join(html)}</div>'


def bars(items, unit, times, end):
    top = max(i["value"] for i in items)
    html = []
    for item, at in zip(items, times):
        value = f'{item["value"]:,g}' if item["value"] < 1e6 else f'{item["value"]:,.0f}'
        gap = "" if unit.startswith("%") else " "
        html.append(f'<div class="bar{" focus" if item["focus"] else ""}"><span data-fx="rise" data-at="{at:.3f}">'
                    f'{escape(item["label"])}</span><b data-fx="show" data-at="{at + .5:.3f}">'
                    f'{escape(value + (gap + unit if unit else ""))}</b><div><u data-fx="grow" data-at="{at:.3f}" '
                    f'style="width:{100 * item["value"] / top:.2f}%"></u></div></div>')
    return f'<div class="bars">{"".join(html)}</div>'


def compare(items, unit, times, end):
    html = []
    for group in dict.fromkeys(i["group"] for i in items):
        pairs = [(i, t) for i, t in zip(items, times) if i["group"] == group]
        focus = " focus" if any(i["focus"] for i, _ in pairs) else ""
        rows = "".join(f'<li data-fx="rise" data-at="{t:.3f}">{escape(i["label"])}</li>' for i, t in pairs)
        html.append(f'<div class="side{focus}"><h2 data-fx="rise" data-at="{pairs[0][1] - .15:.3f}">'
                    f'{escape(group)}</h2><ul>{rows}</ul></div>')
    return f'<div class="compare">{"".join(html)}</div>'


def points(items, unit, times, end):
    rows = "".join(f'<li data-fx="rise" data-at="{t:.3f}">{escape(i["label"])}</li>'
                   for i, t in zip(items, times))
    return f'<ul class="points">{rows}</ul>'


def quote(source, start, duration):
    return (f'<div class="sheet" lang="en" data-fx="rise" data-at="{start:.3f}"><p>{escape(source["before"])} '
            f'<mark data-fx="sweep" data-at="{start + .4:.3f}" data-for="{max(duration * .7, .5):.3f}">'
            f'{escape(source["quote"])}</mark> {escape(source["after"])}</p></div>')


def picture(scene, start, duration):
    visual, items = scene["visual"], scene["visual"]["items"]
    if visual["kind"] == "quote" and scene["source"]:
        return quote(scene["source"], start, duration)
    if not items:
        return ""
    draw = {"steps": steps, "bars": bars, "compare": compare}.get(visual["kind"], points)
    return draw(items, visual["unit"], spread(len(items), start, duration), start + duration)


STYLE = """
@font-face{font-family:"Anek Latin";src:url("anek-latin.woff2") format("woff2");font-weight:100 800;font-stretch:75% 125%}
*{box-sizing:border-box}
body,h1,h2,p,ul{margin:0;padding:0}ul{list-style:none}
body{background:#15161a;color:#fff;font:400 34px/1.3 "Anek Latin","Noto Sans",sans-serif}
main,section{position:absolute;inset:0;background:#15161a}
/* The bottom 270px stay empty: players put their controls there. The caption also
   leaves room on the right for a column of buttons. */
section{display:flex;flex-direction:column;padding:44px 44px 270px}
header{display:flex;justify-content:space-between;gap:32px;font-size:25px;color:#a3a6b1}
header span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
header span:last-child{flex:none}
h1,h2,.points li,.bar b{font-stretch:75%;font-weight:700;letter-spacing:-.01em}
h1{font-size:72px;line-height:1.02;margin-top:18px}
.stage{flex:1;min-height:0;overflow:hidden;display:flex;flex-direction:column;justify-content:center;padding:22px 0}
.stage>*{flex:none}
.caption{position:relative;height:160px;flex:none;margin-right:88px}
.caption p{position:absolute;inset:0;font-size:40px;font-weight:600;line-height:1.28;color:#8d909c}
.steps{display:flex;flex-direction:column;align-items:center;gap:8px}
.step{position:relative;width:100%;min-height:104px;display:flex;align-items:center;border:2px solid #6d707c;padding:16px 26px;font-size:39px;line-height:1.12}
.step i{position:absolute;inset:-2px;background:#ffd93b}
.step b{position:relative;font-weight:600}
.arrow{flex:none;height:34px;fill:none;stroke:#a3a6b1;stroke-width:3}
.arrow path{stroke-dasharray:1;stroke-dashoffset:1}
.bars{display:grid;gap:30px}
.bar{display:grid;grid-template-columns:1fr auto;gap:8px 24px;align-items:end;font-size:35px;line-height:1.15}
.bar div{grid-column:1/-1}
.bar u{display:block;height:40px;background:#6d707c;transform-origin:0 50%}
.bar b{font-size:50px;line-height:1}
.bar.focus u{background:#ffd93b}.bar.focus b{color:#ffd93b}
.compare{display:grid;gap:40px}
.side{border-top:4px solid #6d707c;padding-top:16px}
.side h2{font-size:54px;line-height:1.1;margin-bottom:10px}
.side li{padding:7px 0;font-size:39px;line-height:1.2}
.side.focus{border-color:#ffd93b}.side.focus h2{color:#ffd93b}
.points{display:grid;gap:26px}
.points li{font-size:68px;line-height:1.05}
.sheet{background:#fff;color:#15161a;padding:36px 38px;font:400 35px/1.4 "EB Garamond",serif;letter-spacing:0}
.sheet mark{color:inherit;background:linear-gradient(#ffd93b,#ffd93b) no-repeat 0 0/0% 100%}
:is(h1,.step,.points li,.side h2,.side li,.bar span):not(:lang(en)){line-height:1.35;letter-spacing:0}
"""

# Every animation has a fixed delay on the video clock, so any frame can be drawn on its own.
SCRIPT = """
const play=(el,frames,at,ms)=>el.animate(frames,{delay:at*1000,duration:ms,fill:'both',easing:'cubic-bezier(.2,.7,.2,1)'});
const until=(el,frames,at)=>el.animate(frames,{delay:at*1000,duration:1,fill:'forwards'});
for(const el of document.querySelectorAll('[data-fx]')){
  const at=Number(el.dataset.at),end=el.dataset.until;
  switch(el.dataset.fx){
    case 'show':play(el,[{opacity:0},{opacity:1}],at,120);if(end)until(el,[{opacity:1},{opacity:0}],Number(end));break;
    case 'say':play(el,[{color:'#8d909c'},{color:'#ffffff'}],at,90);break;
    case 'flip':play(el,[{color:'#ffffff'},{color:'#15161a'}],at,120);until(el,[{color:'#15161a'},{color:'#ffffff'}],Number(end));break;
    case 'rise':play(el,[{opacity:0,transform:'translateY(18px)'},{opacity:1,transform:'none'}],at,420);break;
    case 'grow':play(el,[{transform:'scaleX(0)'},{transform:'scaleX(1)'}],at,700);break;
    case 'draw':play(el,[{strokeDashoffset:1},{strokeDashoffset:0}],at,300);break;
    case 'sweep':el.animate([{backgroundSize:'0% 100%'},{backgroundSize:'100% 100%'}],{delay:at*1000,duration:Number(el.dataset.for)*1000,fill:'both'});
  }
}
// Long labels and scripts with tall letters shrink until they fit their box.
const shrink=(el,fits,apply)=>{for(let z=1;z>=.5;z-=.05){apply(z);if(fits())return}el.style.overflowWrap='anywhere'};
const fit=()=>{for(const section of document.querySelectorAll('section')){
  if(!section.offsetHeight)continue;
  for(const [el,size,room] of [[section.querySelector('h1'),72,section.matches('.custom')?155:224],...[...section.querySelectorAll('.caption p')].map(p=>[p,40,160])])
    shrink(el,()=>el.scrollHeight<=room&&el.scrollWidth<=el.clientWidth,z=>{el.style.fontSize=size*z+'px'});
  const stage=section.querySelector('.stage'),picture=stage.firstElementChild;
  const words=[...stage.querySelectorAll('.step,.bar>span,.side,li')];
  if(picture)shrink(picture,()=>picture.getBoundingClientRect().height<=stage.clientHeight-44&&
    words.every(el=>el.scrollWidth<=el.clientWidth+3),z=>{picture.style.zoom=z});
}};
fit();document.fonts.ready.then(fit);
"""
