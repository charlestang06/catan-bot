"""Offline Chromium fixture for frame ordering, resource visibility, and offer terms."""
import argparse
import json

import capture as m
from playwright.sync_api import sync_playwright
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--chromium-executable")
args=parser.parse_args()
base,frame=m.readers()
html="""<base href="https://example.invalid/"><input type=range value=0 max=44>
<svg class="hexGrid" viewBox="-10 -10 40 25" width=400 height=250>
<g class="hexagon-group land" transform="translate(0,0)"><polygon points="-4,-2 0,-4 4,-2 4,2 0,4 -4,2" fill="#32a"/></g>
<g class="hexagon-group land" transform="translate(8.660254,0)"><polygon points="-4,-2 0,-4 4,-2 4,2 0,4 -4,2" fill="#e2e"/></g>
<image href="/assets/robber-fixture.webp" x="-1" y="-1" width="2" height="2"/></svg>
<div id="score-panels"><section id="score-orange"><span aria-label="3 resources">3</span><span title="2 Victory Points">2</span>
<span aria-label="0 development cards">0</span></section></div>
<div class="eventsTab"></div><section>Opponent hidden hand: PRIVATEVALUE</section>"""
def actor(i):
 return '<span class="logText playerName" style="color:'+['orange','blue'][i-1]+'">PrivateHandle'+str(i)+'</span>'
def words(x):return '<span class="logText">'+x+'</span>'
def use(i):return '<svg><use href="#settlement-def-'+['orange','blue'][i-1]+'"/></svg>'
def resource(x):return '<img src="/assets/'+x+'_icon-fixture.png">'
def row(*xs):return '<div class=eventMsg>'+''.join(xs)+'</div>'
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=args.chromium_executable)
 page=b.new_page()
 page.route('**/*',lambda route:route.abort())
 page.set_content(html)
 raw=page.evaluate(frame,0);f,history=m.append_frame(raw,[],0)
 assert f['scoreboard']==[{'color':'orange','seat':None,'victoryPoints':2,'resourceCount':3,'developmentCount':0}]
 assert f['robber']==[0,0] and f['ownHand'] is None
 oldrows=f['rawEventRows']
 for i in [1,2]:
  markup=row(actor(i),words(' built a '),use(i))
  page.evaluate('''([at,html])=>{document.querySelector("input").value=at;
    document.querySelector(".eventsTab").insertAdjacentHTML("beforeend",html);}''',[i,markup])
  raw=page.evaluate(frame,oldrows);f,history=m.append_frame(raw,history,i);oldrows=f['rawEventRows']
  assert f['addedEvents']==[['build',i,'settlement']]
 markup=row(actor(1),words(' offered '),resource('ore'),words(' to '),actor(2),words(' for '),resource('brick'))
 markup+=row(actor(2),words(' stole '),resource('wheat'),words(' from '),actor(1))
 page.evaluate('''(html)=>{document.querySelector("input").value=3;
    document.querySelector(".eventsTab").insertAdjacentHTML("beforeend",html);
    document.querySelector("image").setAttribute("x",7.660254)}''',markup)
 raw=page.evaluate(frame,oldrows);f,history=m.append_frame(raw,history,3)
 assert f['robber']==[2,0] and f['offers']==[{'row':2,'kind':'offer','actor':1,'target':2,'give':['ore'],'receive':['brick']}]
 assert f['addedEvents']==[['other',1],['rob',2,1]] and 'wheat' not in json.dumps(f)
 assert not any(x in json.dumps(f) for x in ('PrivateHandle','PRIVATEVALUE'))
 assert f['scoreboard'][0]['seat']==1
 try:m.append_frame({'at':4,'log':[]},history,4)
 except m.CaptureError:pass
 else:raise AssertionError('future/history leak check')
 b.close()
print('PASS offline rendered Chromium DOM: chronological pre/post delta, robber movement, public scoreboard, positive offer terms, seat mapping, private-card masking, prefix rejection')
