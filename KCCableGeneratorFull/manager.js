'use strict'
const $=id=>document.getElementById(id)
let scope=null,revision=0
let items=[],active='',live=false,serial=0
const node=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n}
function color(value){
 const n=node('span');n.className='dot';n.style.background='#'+value;return n
}
function info(text,error=false){$('info').textContent=text;$('info').className=error?'error':''}
function draw(item){
 const svg=document.querySelector('svg')
 svg.replaceChildren()
 $('view').hidden=!item.path.length
 if(!item.path.length)return
 const p=item.path,all=[...p,...item.leads.flat(),...item.boxes.flat(),...(item.reference||[])]
 const span=[0,1,2].map(i=>{const v=all.map(q=>q[i]);return Math.max(...v)-Math.min(...v)})
 const plane=$('plane').value
 const [a,b]=(plane?[...plane].map(v=>'XYZ'.indexOf(v)):[0,1,2]).sort((i,j)=>span[j]-span[i])
 const mid=i=>Math.min(...all.map(q=>q[i]))+span[i]/2
 const scale=Math.min(400/Math.max(span[a],.01),112/Math.max(span[b],.01))
 const xy=q=>[250+(q[a]-mid(a))*scale,80-(q[b]-mid(b))*scale]
 function add(tag,values,txt=''){
  const n=document.createElementNS(svg.namespaceURI,tag)
  for(const [k,v] of Object.entries(values))n.setAttribute(k,v)
  n.textContent=txt;svg.append(n)
 }
 for(const [lo,hi] of item.boxes){
  const [x,y]=xy(lo),[x2,y2]=xy(hi)
  add('rect',{x,y:y2,width:x2-x,height:y-y2,fill:'#ffded0',stroke:'#ab5730','stroke-dasharray':'4 2'})
 }
 if(item.reference)add('polyline',{points:item.reference.map(xy).join(' '),fill:'none',stroke:'#7893a6','stroke-width':2,'stroke-dasharray':'6 5'})
 for(const lead of item.leads)add('polyline',{points:lead.map(xy).join(' '),fill:'none',stroke:'#e29831','stroke-width':4})
 for(const [stroke,width] of [['#879aab',9],['#'+item.jacket,7]]){
  add('polyline',{points:p.map(xy).join(' '),fill:'none',stroke,'stroke-width':width,'stroke-linejoin':'round'})
 }
 for(const q of item.via){
  const [cx,cy]=xy(q);add('circle',{cx,cy,r:6,fill:'#fff',stroke:'#098579','stroke-width':3})
 }
 for(const [i,q] of [item.leads[0]?.[0]||p[0],item.leads[1]?.[0]||p.at(-1)].entries()){
  const [cx,cy]=xy(q)
  add('circle',{cx,cy,r:12,fill:'#123d56',stroke:'white','stroke-width':2})
  add('text',{x:cx,y:cy+5,fill:'white','text-anchor':'middle'},'AB'[i])
 }
 $('profile').textContent=item.angles.length?'分線轉角　A '+item.angles[0]+'°　B '+item.angles[1]+'°':'主段外被'
 $('projection').textContent='XYZ'[a]+' / '+'XYZ'[b]+' 投影　'+(item.reference?'虛線為原路徑 '+item.before.toFixed(2)+' mm，縮短 '+(item.before-item.length).toFixed(2)+' mm':'')+(item.via.length?'白點為必經位置　':'')+(item.obstacles?'淡橘為避障外框':'')+'　線徑僅示意'
}
function show(row){
 $('detail').hidden=!row||!!row.error;$('empty').hidden=!!row&&!row.error
 $('empty').textContent=row?.error||'沒有相符的線束。'
 if(!row||row.error)return
 $('title').textContent=row.name
 $('part').textContent=row.parts.join(' → ')
 $('buttons').hidden=!live
 draw(row)
 $('spec').replaceChildren()
 for(const [k,v] of [['總軸長 mm',row.length?.toFixed(2)??'—'],['外被 Ø mm',row.od],['單芯 Ø mm',row.wire],['避障實體',row.obstacles]]){
  const d=node('div');d.append(node('small',k),node('b',v));$('spec').append(d)
 }
 $('pins').replaceChildren(...row.pins.map(([a,b],i)=>{
  const d=node('div');d.append(color(row.colors[i]),(i+1)+'　'+a+' → '+b);return d
 }))
 for(const [i,d] of (row.leadDimensions||[]).entries()){
  const line=node('p','AB'[i]+' L1（模型展開） '+d.length.toFixed(2)+' mm｜芯線（孔位 / mm） '+
   d.cores.map(c=>c.pin+' / '+c.length.toFixed(2)).join('，'))
  $('pins').append(line)
 }
 $('viaTitle').textContent='必經點 '+row.via.length+'　'+(row.via.length?'XYZ（mm）':'')
 $('points').replaceChildren(...row.via.map((q,i)=>node('div',(i+1)+'　'+q.map(v=>v.toFixed(2)).join(', '))))
}
function render(){
 const key=$('search').value.trim().toLowerCase(),mode=$('filter').value
 const list=items.filter(r=>(!mode||r.mode===mode)&&[r.name,...(r.parts||[])].join(' ').toLowerCase().includes(key))
 if(!list.some(r=>r.key===active)){active='';document.body.classList.remove('reading')}
 $('count').textContent='顯示 '+list.length+' / '+items.length+' 條已生成線束'+(list.length?'':' · 無相符資料')
 $('rows').replaceChildren(...list.map(r=>{
  const b=node('button'),line=node('div')
  b.className='item';b.setAttribute('aria-pressed',r.key===active)
  b.append(color(r.jacket||'8899AA'),node('strong',r.name))
  line.className='bar muted'
  line.append(node('span',r.error||r.mode+(r.visible?'':' · 已隱藏')),node('span',r.length==null?'':r.length.toFixed(2)+' mm'))
  b.append(line)
  b.onclick=()=>{revision++;active=r.key;render();document.body.classList.add('reading');document.querySelector('article').scrollTop=0;if(innerWidth<=680){window.scrollTo(0,0);$('back').focus({preventScroll:true})}else if(live&&!r.error)$('locate').focus({preventScroll:true})}
  return b
 }))
 show(list.find(r=>r.key===active))
 if(list.length&&!active)$('empty').textContent='請從清單選擇線束。'
}
async function send(action){
 const reply=await window.adsk.fusionSendData(action,JSON.stringify({key:active}))
 const body=typeof reply==='string'?JSON.parse(reply):reply
 if(!body||body.error)throw Error(body?.error||'請重新整理。')
 return body
}
async function refresh(){
 const id=++serial,at=revision,requested=active
 live=!!window.adsk?.fusionSendData
 $('mode').textContent=live?'Fusion':'尚未連線'
 try{
  if(!live)throw Error('未連上 Fusion。請從線束管理重新開啟，或按重新整理。')
  const data=await Promise.race([send('list'),new Promise((_,reject)=>setTimeout(()=>reject(Error('讀取逾時，請重新整理。')),8000))])
  if(!Array.isArray(data.items))throw Error('清單格式錯誤，請重新整理。')
  if(id!==serial)return
  const identity=items.find(r=>r.key===active)?.identity
  const matches=identity?data.items.filter(r=>r.identity===identity):[]
  const switched=data.changed||(scope&&data.scope!==scope)
  scope=data.scope
  if(switched){active='';$('search').value='';$('filter').value='';document.body.classList.remove('reading')}
  else if(matches.length===1)active=matches[0].key
  else if(at===revision&&requested&&requested===active&&data.selected)active=data.selected
  else if(!data.items.some(r=>r.key===active)){
   active='';document.body.classList.remove('reading')
  }
  $('doc').textContent=data.document;items=data.items;render()
  if(data.selected&&innerWidth>680)$('rows').querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'})
  info(!items.length?'此組立尚無已生成線束。草稿請至「快速出線」載入。':!active&&items.length?'請從清單重新選擇線束。':live?'顯示上次儲存的線束資料。修改或移動後，請重新整理清單。':'此頁顯示兩筆離線試算範例。從 Fusion 的「線束管理」開啟可選取及編輯實際線束。')
 }catch(e){if(id===serial){items=[];render();$('doc').textContent='';info('讀取失敗：'+e.message,true)}}
}
for(const [key,action] of [['toggle','toggle'],['locate','select'],['edit','edit']])$(key).onclick=async()=>{
 try{if(!active||!items.some(r=>r.key===active&&!r.error))throw Error('請重新選擇線束。');await send(action);info(action==='toggle'?'已切換顯示，不會刪除線束。':action==='edit'?'請在 Fusion 確認編輯，完成後重新整理。':'已選取線束元件。')}
 catch(e){info(e.message,true)}
}
$('back').onclick=()=>{document.body.classList.remove('reading');$('rows').querySelector('[aria-pressed=true]')?.focus()}
$('reload').onclick=refresh
$('filter').onchange=$('search').oninput=render
$('plane').onchange=()=>draw(items.find(r=>r.key===active))
window.fusionJavaScriptHandler={handle(action){if(action==='refresh')refresh();return 'OK'}}
refresh()
window.addEventListener('load',()=>{if(!live&&window.adsk?.fusionSendData)refresh()})
setTimeout(()=>{if(!live&&window.adsk?.fusionSendData)refresh()},650)
