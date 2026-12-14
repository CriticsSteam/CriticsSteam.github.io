(function(){
const CS=window.CS=window.CS||{};CS.celebs=CS.celebs||[];
const PRE=/\/games\//.test(location.pathname)?'../':'';
// tiny on-demand script loader (works on GitHub Pages and from file://)
const _ld={};
// A failed / timed-out / empty load is never cached: the next call starts a fresh request.
function loadScript(src,check,ms){if(!_ld[src])_ld[src]=new Promise((ok,no)=>{const s=document.createElement('script');let done=false,t=0;
 const fail=m=>{if(done)return;done=true;clearTimeout(t);delete _ld[src];s.remove();no(new Error(m+' '+src))};
 if(ms)t=setTimeout(()=>fail('timeout'),ms);
 s.onload=()=>{if(done)return;if(check&&!check()){fail('empty');return}done=true;clearTimeout(t);ok()};
 s.onerror=()=>fail('load');s.src=src;s.async=true;document.head.appendChild(s)});return _ld[src]}
// Russian plural: plural(5,'пост','поста','постов') -> 'постов'
function plural(n,one,few,many){n=Math.abs(n)%100;const d=n%10;if(n>10&&n<20)return many;if(d===1)return one;if(d>=2&&d<=4)return few;return many}
window.csPlural=plural;
// random post: the id list is loaded only when the button is used
document.querySelectorAll('.rnd').forEach(b=>b.addEventListener('click',()=>{const pre=b.dataset.pre||'';
 const go=()=>{const r=CS.random||[];if(!r.length)return;const id=r[Math.floor(Math.random()*r.length)];location.href=pre+'post/'+id+'.html'};
 if(CS.random)go();else loadScript(b.dataset.src||(pre+'data/random.js')).then(go).catch(()=>{location.href=pre+'archive.html'})}));
// archive: static first page + whole-archive filters / full-text search on demand
const ag=document.getElementById('ag');
if(ag){
 const PAGE=+ag.dataset.page||48;
 const q=document.getElementById('q'),c=document.getElementById('cnt'),more=document.getElementById('more'),reset=document.getElementById('filtReset');
 const era=document.getElementById('vkEra');
 const M=['января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря'];
 const st={f:'all',y:'all',s:'all',q:''};
 let list=null,shown=ag.children.length,mode='static',tok=0,moreBusy=false;
 const esc=t=>String(t==null?'':t).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#x27;'})[ch]);
 const norm=t=>(t||'').toLowerCase().replace(/ё/g,'е').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
 const rd=d=>{if(!d)return'';const p=d.split('-');return (+p[2])+' '+M[+p[1]-1]+' '+p[0]};
 const LOAD_MS=30000;
 const archData=()=>loadScript(ag.dataset.arch,()=>!!window.CS_ARCHIVE,LOAD_MS).then(()=>window.CS_ARCHIVE);
 const idxData=()=>loadScript(ag.dataset.idx,()=>!!window.CS_SEARCH,LOAD_MS).then(()=>window.CS_SEARCH);
 // load error: clear message + retry button (status line under the counter)
 let errBox=null;
 function hideError(){if(errBox)errBox.style.display='none'}
 function showError(what,retry){
  if(!errBox){errBox=document.createElement('p');errBox.className='nt load-err';errBox.id='loadErr';errBox.setAttribute('role','alert');
   errBox.innerHTML='<span></span> <button type="button" class="ghost sm" id="loadRetry">Повторить</button>';(c||ag).insertAdjacentElement('afterend',errBox)}
  errBox.firstChild.textContent='Не удалось загрузить '+what+'. Проверьте соединение и попробуйте ещё раз.';
  errBox.style.display='';const b=errBox.querySelector('button');b.onclick=()=>{hideError();retry()};
  if(c)c.textContent='Ошибка загрузки';
 }
 function cardHTML(r,A){
  const [id,t,d,prim,rubs,date,views,video,img,imgf,cover]=r;const lbl=esc(A.rub[prim]||prim);const vid=video?' vid':'';let media;
  if(img){const ext=(imgf==='w'||imgf==='W')?'.webp':'.jpg',th=(imgf==='w'||imgf==='j');
   const src=img+(th?'t':'')+ext,ss=(th?img+'t'+ext+' 640w, ':'')+img+ext+' 1600w';
   media='<div class="cimg'+vid+'"><img loading="lazy" class="picimg" src="'+esc(src)+'" srcset="'+esc(ss)+'" sizes="(max-width:800px) 100vw, 420px" alt="'+esc(t)+'"></div>';}
  else media='<div class="cover'+vid+'"><span class="lbl">'+lbl+'</span><p class="q">'+esc(cover)+'</p></div>';
  const src=id.slice(0,2)==='vk'?'vk':'tg';
  return '<a class="card" data-r="'+esc(rubs)+'" data-y="'+date.slice(0,4)+'" data-s="'+src+'" href="post/'+id+'.html">'+media+'<div class="cb"><span class="lbl">'+lbl+'</span><span class="badge-src '+src+'">'+(src==='vk'?'ВК':'TG')+'</span><h3>'+esc(t)+'</h3><p>'+esc(d)+'</p><span class="mt">'+rd(date)+(views?' · '+esc(views)+' 👁':'')+'</span></div></a>';
 }
 const active=()=>st.f!=='all'||st.y!=='all'||st.s!=='all'||!!st.q;
 function syncUI(){
  document.querySelectorAll('.chip[data-f]').forEach(x=>x.classList.toggle('on',x.dataset.f===st.f));
  document.querySelectorAll('.chip[data-y]').forEach(x=>x.classList.toggle('on',x.dataset.y===st.y));
  document.querySelectorAll('.chip[data-s]').forEach(x=>x.classList.toggle('on',x.dataset.s===st.s));
  if(era)era.hidden=st.s!=='vk';if(reset)reset.hidden=!active();
  const u=new URL(location.href);[['q',st.q],['r',st.f],['y',st.y],['src',st.s]].forEach(([k,v])=>{if(v&&v!=='all')u.searchParams.set(k,v);else u.searchParams.delete(k)});
  if(u.hash==='#vk')u.hash='';history.replaceState(null,'',u);
 }
 function count(total){if(!c)return;const n=list?list.length:total;
  c.textContent=(active()?'Найдено: '+n+' '+plural(n,'публикация','публикации','публикаций'):'Показано '+Math.min(shown,n)+' из '+n)+(active()&&n?' · показано '+Math.min(shown,n):'');}
 function renderMore(A){const part=list.slice(shown,shown+PAGE);ag.insertAdjacentHTML('beforeend',part.map(i=>cardHTML(A.posts[i],A)).join(''));shown+=part.length;
  if(more)more.hidden=shown>=list.length;count();}
 async function run(){
  const my=++tok;syncUI();
  if(!active()&&mode==='static'){count(+(c&&c.dataset.total)||0);return}
  if(c)c.textContent='Загрузка…';hideError();
  const words=norm(st.q).split(' ').filter(Boolean);let A,IDX=null,what='архив';
  try{A=await archData();if(words.length){what='поисковый индекс';IDX=await idxData()}}
  catch(e){if(my===tok)showError(what,run);return}
  if(my!==tok)return;
  const out=[];const P=A.posts;
  for(let i=0;i<P.length;i++){const r=P[i];
   if(st.f!=='all'&&(' '+r[4]+' ').indexOf(' '+st.f+' ')<0)continue;
   if(st.y!=='all'&&r[5].slice(0,4)!==st.y)continue;
   if(st.s!=='all'&&r[0].slice(0,2)!==st.s)continue;
   if(IDX){const h=IDX[i];let ok=true;for(const w of words){if(h.indexOf(w)<0){ok=false;break}}if(!ok)continue}
   out.push(i)}
  list=out;mode='dynamic';shown=0;ag.innerHTML='';
  if(!out.length){ag.innerHTML='<p class="nt empty">Ничего не нашлось. Попробуйте другое слово или <button type="button" class="ghost sm" id="emptyReset">сбросьте фильтры</button>.</p>';const er=document.getElementById('emptyReset');if(er)er.onclick=resetAll;if(more)more.hidden=true;count();return}
  renderMore(A);
 }
 function resetAll(){st.f='all';st.y='all';st.s='all';st.q='';if(q)q.value='';run()}
 if(c)c.dataset.total=(c.textContent.match(/из (\d+)/)||[0,0])[1];
 document.querySelectorAll('.chip[data-f]').forEach(b=>b.addEventListener('click',()=>{st.f=b.dataset.f;run()}));
 document.querySelectorAll('.chip[data-y]').forEach(b=>b.addEventListener('click',()=>{st.y=b.dataset.y;run()}));
 document.querySelectorAll('.chip[data-s]').forEach(b=>b.addEventListener('click',()=>{st.s=b.dataset.s;run()}));
 if(reset)reset.addEventListener('click',resetAll);
 let qt=0;if(q){q.addEventListener('input',()=>{clearTimeout(qt);qt=setTimeout(()=>{st.q=q.value.trim();run()},180)});
  q.addEventListener('focus',()=>{archData().catch(()=>{});idxData().catch(()=>{})},{once:true});}
 // "Показать ещё": one load at a time; a filter/query change (new tok) makes a pending result stale
 async function loadMore(){
  if(moreBusy)return;moreBusy=true;const my=tok;more.setAttribute('aria-busy','true');hideError();
  try{const A=await archData();if(my!==tok)return;
   if(!list){list=A.posts.map((_,i)=>i);mode='dynamic'}renderMore(A)}
  catch(e){if(my===tok)showError('архив',loadMore)}
  finally{moreBusy=false;more.removeAttribute('aria-busy')}
 }
 if(more)more.addEventListener('click',e=>{e.preventDefault();loadMore()});
 const params=new URLSearchParams(location.search);
 st.q=(params.get('q')||'').trim();if(q)q.value=st.q;
 const r0=params.get('r')||'all';st.f=r0;
 const y0=params.get('y')||'all';st.y=/^\d{4}$/.test(y0)?y0:'all';
 const s0=params.get('src')||(location.hash==='#vk'?'vk':'all');st.s=(s0==='vk'||s0==='tg')?s0:'all';
 function start(){
  if(st.f==='all')return run();
  archData().then(A=>{if(A.alias&&A.alias[st.f])st.f=A.alias[st.f];run()},()=>{syncUI();showError('архив',start)});
 }
 start();
}
// free filter
const fl=document.getElementById('fl');
if(fl){let y='all';const q=document.getElementById('fq');const run=()=>{const s=q.value.toLowerCase();fl.querySelectorAll('.fg').forEach(el=>{el.style.display=((y=='all'||el.dataset.y==y)&&el.textContent.toLowerCase().includes(s))?'':'none'})};
 document.querySelectorAll('.chip[data-fy]').forEach(b=>b.onclick=()=>{document.querySelectorAll('.chip[data-fy]').forEach(x=>x.classList.remove('on'));b.classList.add('on');y=b.dataset.fy;run()});q.oninput=run;}
// quiz
const qz=document.getElementById('quiz');
if(qz){const pool=CS.celebs.filter(c=>c.quote);const names=[...new Set(CS.celebs.map(c=>c.celeb))];
 const sh=a=>a.map(v=>[Math.random(),v]).sort((a,b)=>a[0]-b[0]).map(v=>v[1]);
 let qs=sh(pool).slice(0,10),i=0,sc=0;const $=id=>document.getElementById(id);
 function show(){if(i>=qs.length)return fin();const c=qs[i];$('qn').textContent=(i+1)+'/'+qs.length;$('qs').textContent='Счёт: '+sc;$('qg').textContent='Обзор на «'+c.game+'» · '+c.verdict;$('qq').textContent='«'+c.quote+'»';$('qr').innerHTML='';
  const opts=sh([c.celeb,...sh(names.filter(n=>n!==c.celeb)).slice(0,3)]);$('qo').innerHTML='';
  opts.forEach(o=>{const b=document.createElement('button');b.textContent=o;b.onclick=()=>{[...$('qo').children].forEach(x=>{x.disabled=true;if(x.textContent==c.celeb)x.classList.add('ok')});if(o==c.celeb)sc++;else b.classList.add('bad');
   $('qr').innerHTML=(o==c.celeb?'<b>Верно!</b>':'<b>Мимо.</b> Это был(а) '+c.celeb+'.')+(c.note?'<p class="nt">🔎 '+c.note+'</p>':'')+'<img src="'+PRE+c.img+'" alt=""><button class="btn" id="nx">'+(i<qs.length-1?'Дальше →':'Результат')+'</button> <a class="ghost sm" href="'+PRE+(c.post||('post/tg-'+c.id+'.html'))+'">пост</a>';$('nx').onclick=()=>{i++;show()};$('qs').textContent='Счёт: '+sc};$('qo').appendChild(b)})}
 function fin(){$('qo').innerHTML='';$('qq').textContent='';$('qg').textContent='';const t='Я угадал(а) '+sc+' из '+qs.length+' знаменитостей в квизе Критиков Steam 🎮 '+location.href;
  $('qr').innerHTML='<div class="final"><b>'+sc+'/'+qs.length+'</b><p>'+(sc>=8?'Легендарный критик.':sc>=5?'Улавливаете вайб.':'Третья волна отписок близко 😅')+'</p><div class="cta" style="justify-content:center"><button class="btn" id="cp">Скопировать результат</button><a class="ghost" target="_blank" href="https://t.me/share/url?url='+encodeURIComponent(location.href)+'&text='+encodeURIComponent('Я угадал(а) '+sc+' из '+qs.length+' в квизе Критиков Steam')+'">Поделиться в Telegram</a><button class="ghost" onclick="location.reload()">Ещё раз</button></div></div>';
  $('cp').onclick=()=>{navigator.clipboard&&navigator.clipboard.writeText(t);$('cp').textContent='Скопировано ✓'}}
 show();}
// quote cards
function wrap(ctx,t,x,y,w,lh){const words=t.split(' ');let line='',lines=[];for(const wd of words){const tt=line?line+' '+wd:wd;if(ctx.measureText(tt).width>w&&line){lines.push(line);line=wd}else line=tt}lines.push(line);lines.forEach((l,k)=>ctx.fillText(l,x,y+k*lh));return lines.length}
document.querySelectorAll('[data-card]').forEach(b=>b.addEventListener('click',async()=>{const c=CS.celebs.find(x=>x.id==b.dataset.card);if(!c)return;const pre=location.pathname.includes('/post/')?'../':'';
 const cv=document.createElement('canvas');cv.width=cv.height=1080;const x=cv.getContext('2d');await document.fonts.ready;
 const img=new Image();img.src=pre+c.img;await new Promise(r=>{img.onload=r;img.onerror=r});
 x.fillStyle='#0a0c10';x.fillRect(0,0,1080,1080);
 if(img.naturalWidth){const h=1080*img.naturalHeight/img.naturalWidth;x.globalAlpha=.35;x.drawImage(img,0,0,1080,h);x.globalAlpha=1}
 const g=x.createLinearGradient(0,200,0,1080);g.addColorStop(0,'#0a0c1000');g.addColorStop(.45,'#0a0c10f2');x.fillStyle=g;x.fillRect(0,0,1080,1080);
 x.fillStyle='#d4ff4f';x.font='600 26px "JetBrains Mono",monospace';x.fillText('ОБЗОР ЗНАМЕНИТОСТИ · '+c.verdict.toUpperCase(),80,120);
 const fs=c.quote.length>220?40:c.quote.length>120?50:60;x.fillStyle='#f2ede4';x.font='italic 400 '+fs+'px Fraunces,Georgia,serif';const n=wrap(x,'«'+c.quote+'»',80,330,920,fs*1.3);
 x.font='900 54px Fraunces,Georgia,serif';x.fillText(c.celeb,80,Math.min(330+n*fs*1.3+60,940));x.fillStyle='#66c0f4';x.font='600 30px Manrope,sans-serif';x.fillText('про «'+c.game+'»',80,Math.min(330+n*fs*1.3+110,990));
 x.fillStyle='#9aa3ad';x.font='600 24px "JetBrains Mono",monospace';x.fillText('t.me/criticssteam',80,1040);x.textAlign='right';x.fillText('КРИТИКИ STEAM',1000,1040);
 const a=document.createElement('a');a.download='criticssteam-'+c.id+'.png';a.href=cv.toDataURL('image/png');a.click()}));
})();

(function(){
  const stage=document.getElementById('heroStage');
  if(!stage) return;
  const reduce=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fine=window.matchMedia('(pointer:fine)').matches;
  const layers=[...stage.querySelectorAll('[data-depth]')];
  let tx=0,ty=0,cx=0,cy=0,tickOn=false;
  // parallax loop runs only while the pointer moves the scene, stops when settled
  function tick(){
    cx+=(tx-cx)*0.07; cy+=(ty-cy)*0.07;
    if(!reduce){
      stage.style.transform='rotateX('+(-cy*5).toFixed(3)+'deg) rotateY('+(cx*6.5).toFixed(3)+'deg)';
      layers.forEach(el=>{
        const d=parseFloat(el.dataset.depth)||0;
        el.style.transform='translate3d('+(-cx*d*42).toFixed(2)+'px,'+(-cy*d*30).toFixed(2)+'px,0)';
      });
    }
    if(Math.abs(tx-cx)+Math.abs(ty-cy)>0.0005 && !document.hidden) requestAnimationFrame(tick); else tickOn=false;
  }
  const kick=()=>{if(!tickOn){tickOn=true;requestAnimationFrame(tick)}};
  if(!reduce && fine){
    stage.addEventListener('mousemove',e=>{
      const r=stage.getBoundingClientRect();
      const w=r.width||1,h=r.height||1;
      tx=((e.clientX-r.left)/w-0.5)*2;
      ty=((e.clientY-r.top)/h-0.5)*2;
      kick();
    });
    stage.addEventListener('mouseleave',()=>{tx=0;ty=0;kick()});
  }

  const cv=document.getElementById('heroParts');
  if(!cv) return;
  const ctx=cv.getContext('2d');
  const scv=document.getElementById('heroStars'); const S=scv?scv.getContext('2d'):ctx;
  const dots=[];
  function resize(){
    const r=stage.getBoundingClientRect();
    const dpr=Math.min(window.devicePixelRatio||1,2);
    cv.width=Math.floor(r.width*dpr); cv.height=Math.floor(r.height*dpr);
    cv.style.width=r.width+'px'; cv.style.height=r.height+'px';
    ctx.setTransform(dpr,0,0,dpr,0,0);
    if(scv){scv.width=cv.width;scv.height=cv.height;scv.style.width=r.width+'px';scv.style.height=r.height+'px';S.setTransform(dpr,0,0,dpr,0,0);}
  }
  function spawn(){
    const r=stage.getBoundingClientRect();
    const narrow=r.width<700;
    dots.length=0;
    const nBlue=narrow?12:20;
    const nEmber=narrow?10:16;
    for(let i=0;i<nBlue;i++){
      dots.push({
        kind:'blue',
        x:Math.random()*r.width,
        y:Math.random()*r.height,
        r:0.5+Math.random()*1.8,
        a:0.08+Math.random()*0.2,
        vx:(-0.12+Math.random()*0.24),
        vy:-0.08-Math.random()*0.16,
        w:0.4+Math.random()*1.2,
        ph:Math.random()*Math.PI*2
      });
    }
    for(let i=0;i<nEmber;i++){
      dots.push({
        kind:'ember',
        x:r.width*0.42+Math.random()*r.width*0.58,
        y:Math.random()*r.height,
        r:1+Math.random()*2.2,
        a:0.28+Math.random()*0.45,
        vx:(-0.06+Math.random()*0.14),
        vy:-0.22-Math.random()*0.38,
        w:0.5+Math.random()*1.4,
        ph:Math.random()*Math.PI*2
      });
    }
  }
  function draw(ts){
    const r=stage.getBoundingClientRect();
    if(!r.width){requestAnimationFrame(draw);return;}
    ctx.clearRect(0,0,r.width,r.height); if(scv) S.clearRect(0,0,r.width,r.height);
    const t=(ts||0)/1000;
    for(const d of dots){
      if(d.kind==='star'){
        const al=reduce?d.a:d.a*(0.55+0.45*Math.sin(t*d.tw+d.ph));
        S.fillStyle='rgba('+d.c+','+al.toFixed(3)+')';
        S.beginPath();S.arc(d.x,d.y,d.r,0,Math.PI*2);S.fill();
        if(d.big){
          const L=d.r*5;S.strokeStyle='rgba('+d.c+','+(al*0.45).toFixed(3)+')';S.lineWidth=0.6;
          S.beginPath();S.moveTo(d.x-L,d.y);S.lineTo(d.x+L,d.y);S.moveTo(d.x,d.y-L);S.lineTo(d.x,d.y+L);S.stroke();
          const g=S.createRadialGradient(d.x,d.y,0,d.x,d.y,d.r*4);g.addColorStop(0,'rgba('+d.c+','+(al*0.35).toFixed(3)+')');g.addColorStop(1,'rgba('+d.c+',0)');
          S.fillStyle=g;S.beginPath();S.arc(d.x,d.y,d.r*4,0,Math.PI*2);S.fill();
        }
        continue;
      }
      if(!reduce){d.x+=d.vx+Math.sin((t+d.ph)*d.w)*0.16;
      d.y+=d.vy;}
      if(d.y<-10){d.y=r.height+8;d.x=(d.kind==='ember'?r.width*0.42:0)+Math.random()*(d.kind==='ember'?r.width*0.58:r.width)}
      if(d.x<-8)d.x=r.width+8;
      if(d.x>r.width+8)d.x=-8;
      if(d.kind==='ember'){
        const g=ctx.createRadialGradient(d.x,d.y,0,d.x,d.y,d.r*3.2);
        g.addColorStop(0,'rgba(255,220,140,'+d.a+')');
        g.addColorStop(0.45,'rgba(232,180,80,'+(d.a*0.5)+')');
        g.addColorStop(1,'rgba(232,180,80,0)');
        ctx.fillStyle=g;
        ctx.beginPath();ctx.arc(d.x,d.y,d.r*3.2,0,Math.PI*2);ctx.fill();
      }else{
        ctx.beginPath();
        ctx.fillStyle='rgba(102,192,244,'+d.a+')';
        ctx.arc(d.x,d.y,d.r,0,Math.PI*2);
        ctx.fill();
      }
    }
    if(!reduce && running()) requestAnimationFrame(draw); else drawing=false;
  }
  // particles pause in a background tab and while the hero is scrolled out of view;
  // with prefers-reduced-motion they are drawn once, without movement
  let visible=true,drawing=false;
  const running=()=>visible&&!document.hidden;
  const start=()=>{if(!drawing&&running()){drawing=true;requestAnimationFrame(draw)}};
  if('IntersectionObserver' in window){new IntersectionObserver(es=>{visible=es[0].isIntersecting;start()}).observe(stage)}
  document.addEventListener('visibilitychange',start);
  resize(); spawn();
  window.addEventListener('resize',()=>{resize();spawn();if(reduce){drawing=false;start()}});
  start();
})();

(function(){
  const box=document.getElementById('filters'), btn=document.getElementById('filtToggle'), rows=document.getElementById('chipRows');
  if(!btn||!rows) return;
  const KEY='cs-archive-tags';
  const apply=on=>{
    rows.hidden=!on;
    btn.setAttribute('aria-expanded', on?'true':'false');
    btn.textContent=on?'Свернуть теги':'Показать теги';
    try{localStorage.setItem(KEY,on?'1':'0')}catch(e){}
  };
  let on=true;
  try{on=localStorage.getItem(KEY)!=='0'}catch(e){}
  try{
    const q=new URLSearchParams(location.search).get('tags');
    if(q==='off'||q==='0') on=false;
    if(q==='on'||q==='1') on=true;
  }catch(e){}
  apply(on);
  btn.addEventListener('click',()=>apply(rows.hidden));
})();
(function(){
  const drops=[...document.querySelectorAll('.nav-drop')];
  if(!drops.length) return;
  const fine=window.matchMedia('(pointer:fine)').matches;
  drops.forEach(d=>{
    const btn=d.querySelector('.nav-drop-btn');
    const tog=e=>{e.preventDefault();e.stopPropagation();
      const open=d.classList.toggle('open');
      if(btn) btn.setAttribute('aria-expanded', open?'true':'false');
    };
    if(btn) btn.addEventListener('click',tog);
    if(!fine){
      const a=d.querySelector('.nav-drop-t');
      if(a) a.addEventListener('click',e=>{
        if(!d.classList.contains('open')){e.preventDefault();d.classList.add('open');if(btn)btn.setAttribute('aria-expanded','true')}
      });
    }
  });
  document.addEventListener('click',e=>{
    drops.forEach(d=>{if(!d.contains(e.target)) {d.classList.remove('open'); const b=d.querySelector('.nav-drop-btn'); if(b)b.setAttribute('aria-expanded','false')}});
  });

// click-to-load video embeds (YouTube / VK / Telegram), no autoload
document.querySelectorAll('.vfacade').forEach(el=>{
  el.addEventListener('click',()=>{
    const kind=el.dataset.vkind, src=el.dataset.vsrc;
    const wrap=document.createElement('div');
    wrap.className='video-frame';
    if(kind==='yt'||kind==='vk'){
      const ifr=document.createElement('iframe');
      ifr.className='emb';
      ifr.src=src;
      ifr.allow='accelerometer;autoplay;clipboard-write;encrypted-media;gyroscope;picture-in-picture;fullscreen';
      ifr.allowFullscreen=true;
      ifr.setAttribute('loading','lazy');
      ifr.referrerPolicy='strict-origin-when-cross-origin';
      wrap.appendChild(ifr);
      el.replaceWith(wrap);
      return;
    }
    if(kind==='tg'){
      const s=document.createElement('script');
      s.async=true;
      s.src='https://telegram.org/js/telegram-widget.js?22';
      s.setAttribute('data-telegram-post',src);
      s.setAttribute('data-width','100%');
      wrap.appendChild(s);
      const a=document.createElement('a');
      a.href='https://t.me/'+src; a.target='_blank'; a.rel='noopener';
      a.className='ghost sm'; a.textContent='Открыть в Telegram →';
      wrap.appendChild(a);
      el.replaceWith(wrap);
    }
  });
});
})();
// keyboard / a11y: Escape closes the mobile menu and nav dropdowns; burger reports its state
(function(){
  const bg=document.querySelector('.burger');
  const sync=()=>{if(bg)bg.setAttribute('aria-expanded',document.body.classList.contains('menu')?'true':'false')};
  if(bg){bg.setAttribute('aria-controls','nav');sync();bg.addEventListener('click',()=>setTimeout(sync,0))}
  document.addEventListener('keydown',e=>{
    if(e.key!=='Escape')return;
    if(document.body.classList.contains('menu')){document.body.classList.remove('menu');sync();if(bg)bg.focus()}
    document.querySelectorAll('.nav-drop.open').forEach(d=>{d.classList.remove('open');const b=d.querySelector('.nav-drop-btn');if(b)b.setAttribute('aria-expanded','false')});
  });
})();

/* Image fallback: if a post/card picture fails (network error, empty or corrupt file),
   retry once with the other size from its srcset, then once more with a cache-busting
   query; after that it is marked .img-fail (alt text stays visible). Capture phase,
   because error events do not bubble; also covers cards rendered later by the archive.
   Pictures that already failed before this script ran (eager images) are retried too. */
(()=>{
  const name=u=>(u||'').split('?')[0].split('/').pop();
  const retry=i=>{
    const n=+(i.dataset.retry||0);if(n>=2){i.classList.add('img-fail');return}
    i.dataset.retry=n+1;
    const cur=name(i.currentSrc||i.src);
    const cands=(i.getAttribute('srcset')||'').split(',').map(s=>s.trim().split(/\s+/)[0]).filter(Boolean);
    let next=cands.find(u=>name(u)!==cur)||i.getAttribute('src');
    if(n===1)next=(i.getAttribute('src')||next).split('?')[0]+'?r='+Date.now();
    i.removeAttribute('srcset');i.removeAttribute('sizes');i.src=next;
  };
  addEventListener('error',e=>{const i=e.target;if(i instanceof HTMLImageElement&&i.classList.contains('picimg'))retry(i)},true);
  document.querySelectorAll('img.picimg').forEach(i=>{if(i.complete&&i.naturalWidth===0&&(i.currentSrc||i.src))retry(i)});
})();
