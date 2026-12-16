"""Renderer for the cached current-season ranking demo."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def render_ranking_demo(rankings: dict[str, Any], athletes: list[dict[str, Any]], output: str | Path) -> Path:
    payload = json.dumps({"rankings": rankings, "athletes": athletes}, ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/")
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Biathlon rankings demo</title>
<style>
:root {{ color-scheme:light; --bg:#F4F7F8; --panel:#FFF; --text:#17252D; --muted:#63747C; --line:#D7E1E5; --accent:#087E8B; --gold:#D9A441; --blue:#2D6CDF; --red:#D95D39 }}
@media(prefers-color-scheme:dark){{:root{{color-scheme:dark;--bg:#17252D;--panel:#213640;--text:#F4F7F8;--muted:#B4C4CA;--line:#405761;--accent:#55B7C0;--gold:#F0C867;--blue:#7EA7F2;--red:#F08B6E}}}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,sans-serif}} main{{max-width:1000px;margin:auto;padding:28px 20px 60px}} h1,h2,p{{margin:0}} h1{{font-size:clamp(28px,5vw,44px);letter-spacing:-.04em}} h2{{font-size:18px;margin-bottom:12px}} .muted{{color:var(--muted)}} .hero{{display:flex;justify-content:space-between;gap:18px;align-items:end;border-bottom:1px solid var(--line);padding-bottom:20px;margin-bottom:18px}} .panel{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:16px}} .controls{{display:flex;flex-wrap:wrap;gap:10px;align-items:end}} label{{display:grid;gap:4px;font-size:12px;color:var(--muted)}} select,input,button{{font:inherit;color:var(--text);background:var(--panel);border:1px solid var(--line);border-radius:7px;padding:7px 9px}} button{{cursor:pointer}} .tabs{{display:flex;gap:6px;margin-bottom:12px}} .tabs button.active{{background:var(--accent);color:#fff;border-color:var(--accent)}} table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{padding:7px 6px;border-bottom:1px solid var(--line);text-align:left}} th{{color:var(--muted);font-weight:500}} td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}} tr.selected{{background:color-mix(in srgb,var(--accent) 12%,transparent)}} .search-results{{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}} .search-results button{{font-size:12px}} .notice{{font-size:12px;color:var(--muted);margin-top:8px}} @media(max-width:650px){{.hero{{display:block}}.hero form{{margin-top:14px}}.table-wrap{{overflow-x:auto}}table{{min-width:620px}}}}
</style></head><body><main>
<section class="hero"><div><p class="muted">IBU World Cup · current season snapshot</p><h1>Rankings</h1><p id="season" class="muted"></p></div><form id="search"><label for="query">Search cached athletes</label><input id="query" placeholder="Name or IBU ID"><button type="submit">Search</button><div id="search-results" class="search-results" aria-live="polite"></div></form></section>
<section class="panel"><div class="controls"><label>Season<select id="season-select"></select></label><label>Gender<select id="gender"><option value="men">Men</option><option value="women">Women</option></select></label><label>View<select id="view"><option value="official">Official standings</option><option value="form">Form</option></select></label><label id="form-mode-label" hidden>Form mode<select id="form-mode"><option value="combined">Combined</option><option value="result">Result rank</option><option value="course">Course time</option><option value="shooting">Shooting</option></select></label></div></section>
<section class="panel"><h2 id="heading"></h2><div class="table-wrap"><table><thead id="head"></thead><tbody id="body"></tbody></table></div><p class="notice">This is a cached snapshot. Official standings are based on the current season; form values follow the same five-race window as <code>biathlon form</code>.</p></section>
</main><script>
const DATA={payload}, rankings=DATA.rankings, athletes=DATA.athletes||[]; let gender='men', view='official', formMode='combined', seasonId=rankings.season_id; const seasonSelect=document.querySelector('#season-select'); Object.values(rankings.seasons||{{}}).forEach(snapshot=>seasonSelect.add(new Option(snapshot.season_label,snapshot.season_id))); if(!seasonSelect.options.length)seasonSelect.add(new Option(rankings.season_label,rankings.season_id));
function esc(value){{const node=document.createElement('span');node.textContent=value??'—';return node.innerHTML}} function selectedId(){{return new URLSearchParams(location.search).get('athlete')||''}}
function render(){{
 const selected=selectedId(), snapshot=(rankings.seasons&&rankings.seasons[seasonId])||rankings, group=snapshot[gender], form=document.querySelector('#form-mode-label');
 document.querySelector('#season').textContent=`Season ${{snapshot.season_label}} · top 25`; form.hidden=view!=='form';
 const title=view==='official'?'Official World Cup standings':`Form · ${{formMode}}`;
 document.querySelector('#heading').textContent=`${{gender==='men'?'Men':'Women'}} · ${{title}}`;
 const head=document.querySelector('#head'),body=document.querySelector('#body');
 if(view==='official'){{
  head.innerHTML='<tr><th class="num">Rank</th><th>Athlete</th><th>Nation</th><th>Age</th><th class="num">Total</th><th class="num">Sprint</th><th class="num">Pursuit</th><th class="num">Individual</th><th class="num">MassStart</th></tr>';
  body.innerHTML=(group.official||[]).slice(0,25).map(item=>`<tr class="${{item.athlete_id===selected?'selected':''}}"><td class="num">${{item.rank??'—'}}</td><td>${{esc(item.name)}}</td><td>${{esc(item.nationality)}}</td><td>${{item.age??'—'}}</td><td class="num">${{item.points??'—'}}</td>${{['SPRINT','PURSUIT','INDIVIDUAL','MS'].map(key=>`<td class="num">${{item.disciplines?.[key]?.points??'—'}}</td>`).join('')}}</tr>`).join('');
 }}else{{
  const rows=group.form?.[formMode]||[];
  if(formMode==='combined'){{
   const columns=[['result','Result'],['course','Course'],['shooting','Shooting']];
   head.innerHTML='<tr><th class="num">Rank</th><th>Athlete</th><th>Nation</th><th class="num">WC rank</th>'+columns.map(([,label])=>`<th class="num">${{label}}</th>`).join('')+columns.map(([,label])=>`<th class="num">${{label}} season</th>`).join('')+'</tr>';
   body.innerHTML=rows.map((item,index)=>`<tr class="${{item.ibu_id===selected?'selected':''}}"><td class="num">${{index+1}}</td><td>${{esc(item.name)}}</td><td>${{esc(item.nat)}}</td><td class="num">${{item.wc_rank??'—'}}</td>${{columns.map(([key])=>`<td class="num">${{typeof item[key]==='number'?item[key].toFixed(1):'—'}}</td>`).join('')}}${{columns.map(([key])=>`<td class="num">${{typeof item[key+'_season']==='number'?item[key+'_season'].toFixed(1):'—'}}</td>`).join('')}}</tr>`).join('')||'<tr><td colspan="10" class="muted">Form is cached for the current season only.</td></tr>';
  }}else{{
   head.innerHTML='<tr><th class="num">Rank</th><th>Athlete</th><th>Nation</th><th class="num">WC rank</th><th class="num">Current</th><th class="num">Season</th></tr>';
   body.innerHTML=rows.map((item,index)=>`<tr class="${{item.ibu_id===selected?'selected':''}}"><td class="num">${{index+1}}</td><td>${{esc(item.name)}}</td><td>${{esc(item.nat)}}</td><td class="num">${{item.wc_rank??'—'}}</td><td class="num">${{typeof item.current_form==='number'?item.current_form.toFixed(1):'—'}}</td><td class="num">${{typeof item.season_form==='number'?item.season_form.toFixed(1):'—'}}</td></tr>`).join('')||'<tr><td colspan="6" class="muted">Form is cached for the current season only.</td></tr>';
  }}
 }}
}}
seasonSelect.addEventListener('change',event=>{{seasonId=event.target.value;render()}});document.querySelector('#gender').addEventListener('change',event=>{{gender=event.target.value;render()}});document.querySelector('#view').addEventListener('change',event=>{{view=event.target.value;render()}});document.querySelector('#form-mode').addEventListener('change',event=>{{formMode=event.target.value;render()}});document.querySelector('#search').addEventListener('submit',event=>{{event.preventDefault();const q=document.querySelector('#query').value.toLowerCase().trim(),container=document.querySelector('#search-results'),matches=athletes.filter(item=>`${{item.name}} ${{item.athlete_id}} ${{item.nationality}}`.toLowerCase().includes(q)).slice(0,10);container.replaceChildren();if(!matches.length){{const message=document.createElement('span');message.className='muted';message.textContent='No cached athletes found';container.append(message);return}}matches.forEach(item=>{{const button=document.createElement('button');button.type='button';button.dataset.id=item.athlete_id;button.textContent=`${{item.name}} · ${{item.nationality}}`;button.addEventListener('click',()=>{{const athlete=athletes.find(candidate=>candidate.athlete_id===button.dataset.id);if(athlete?.gender==='men'||athlete?.gender==='women'){{gender=athlete.gender;document.querySelector('#gender').value=gender}}history.replaceState(null,'',`?athlete=${{encodeURIComponent(button.dataset.id)}}`);render()}});container.append(button)}})}});render();
</script></body></html>'''
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    return path
