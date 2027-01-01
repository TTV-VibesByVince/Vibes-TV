/* Star Jar: a star for every sub. Vibe TV keeps the stars and picks the winner
   (starjar.py); this draws them, on a see-through canvas over the whole page.

     StarJar.mount(element, { muted, lite })      StarJar.update(message)

   Messages: "starjar" is how things are (the look, every star). "starjar_do" is
   something to play: add, draw, clear, back (an undo), show, hide, say, board, test.
   They play one at a time. Nothing at all is drawn while the stars are hidden. */
const StarJar = (() => {
"use strict";
const TAU=Math.PI*2,STAGE=960*540;
let W=960,H=540,FAR=900,cv,c,main,opts={},look={set:'stars',images:[],style:'full',aura:1,names:true,secs:6,sound:false,volume:.6};
let set='stars',style='full',force=1,dim=0,K=1,on=false;
let truth=[],stars=[],queue=[],mode=null,winner=null,banner=null,board=null,confetti=[],demo=false;
let T=0,last=0,until=-1,veil=0,running=false;
const pics={};

/* ── the icons ── */
const P=f=>{const p=new Path2D();f(p);return p};
const poly=(p,a,r)=>{const n=a.length;if(!r){a.forEach((q,i)=>i?p.lineTo(q[0],q[1]):p.moveTo(q[0],q[1]));p.closePath();return}
 p.moveTo((a[n-1][0]+a[0][0])/2,(a[n-1][1]+a[0][1])/2);for(let i=0;i<n;i++){const q=a[i],z=a[(i+1)%n];p.arcTo(q[0],q[1],(q[0]+z[0])/2,(q[1]+z[1])/2,r)}p.closePath()};
const heart=(p,x,y,s,rot)=>{const h=new Path2D();h.moveTo(0,1);h.bezierCurveTo(-.55,.55,-1.1,.15,-1.05,-.4);h.bezierCurveTo(-1,-.95,-.25,-1.05,0,-.45);h.bezierCurveTo(.25,-1.05,1,-.95,1.05,-.4);h.bezierCurveTo(1.1,.15,.55,.55,0,1);h.closePath();
 p.addPath(h,new DOMMatrix().translate(x,y).rotate(rot).scale(s))};
const star=P(p=>poly(p,[...Array(10)].map((_,i)=>{const a=-Math.PI/2+i*TAU/10,r=i%2?.52:1.08;return[Math.cos(a)*r,Math.sin(a)*r+.06]}),.13));
const SHAPES={
 star:[[star]],
 heart:[[P(p=>heart(p,0,0,.95,0))]],
 clover:[[P(p=>{for(let i=0;i<4;i++){const a=i*Math.PI/2+Math.PI/4;heart(p,Math.cos(a)*.56,Math.sin(a)*.56-.08,.5,i*90+135)}})],[P(p=>{p.moveTo(.02,-.02);p.quadraticCurveTo(.1,.7,.42,1.05)})]],
 pumpkin:[[P(p=>{p.ellipse(0,.15,1.02,.82,0,0,TAU)})],[P(p=>{p.moveTo(-.02,-.67);p.quadraticCurveTo(.02,-1,.28,-1.05)}),'#5dff7a'],
  [P(p=>{poly(p,[[-.55,.02],[-.36,-.3],[-.17,.02]]);poly(p,[[.55,.02],[.36,-.3],[.17,.02]]);p.moveTo(-.62,.34);p.lineTo(-.4,.56);p.lineTo(-.2,.42);p.lineTo(0,.62);p.lineTo(.2,.42);p.lineTo(.4,.56);p.lineTo(.62,.34)}),'#ffe44d']],
 ghost:[[P(p=>{p.moveTo(-.78,.95);p.lineTo(-.78,-.2);p.bezierCurveTo(-.78,-1.35,.78,-1.35,.78,-.2);p.lineTo(.78,.95);p.quadraticCurveTo(.58,.55,.39,.85);p.quadraticCurveTo(.2,1.1,0,.8);p.quadraticCurveTo(-.2,1.1,-.39,.85);p.quadraticCurveTo(-.58,.55,-.78,.95)})],
  [P(p=>{p.ellipse(-.27,-.25,.1,.17,0,0,TAU);p.moveTo(.37,-.25);p.ellipse(.27,-.25,.1,.17,0,0,TAU);p.moveTo(.13,.2);p.ellipse(0,.2,.13,.16,0,0,TAU)})]],
 flake:[[P(p=>{for(let i=0;i<6;i++){const a=i*TAU/6-Math.PI/2,x=Math.cos(a),y=Math.sin(a);p.moveTo(0,0);p.lineTo(x*1.05,y*1.05);for(const[d,l]of[[.45,.3],[.74,.26]])for(const s of[-1,1]){p.moveTo(x*d,y*d);p.lineTo(x*d+Math.cos(a+s*.85)*l,y*d+Math.sin(a+s*.85)*l)}}})]],
 snowman:[[P(p=>{p.moveTo(.62,.5);p.arc(0,.5,.62,0,TAU);p.moveTo(.42,-.38);p.arc(0,-.38,.42,0,TAU)})],[P(p=>{p.moveTo(-.5,-.74);p.lineTo(.5,-.74);p.moveTo(-.3,-.74);p.lineTo(-.3,-1.2);p.lineTo(.3,-1.2);p.lineTo(.3,-.74)}),'#ff4d6d'],[P(p=>{p.moveTo(0,-.36);p.lineTo(.26,-.28)}),'#ff9a3d'],[P(p=>{for(const[x,y]of[[-.15,-.5],[.15,-.5],[0,.32],[0,.62]]){p.moveTo(x+.02,y);p.arc(x,y,.02,0,TAU)}})]],
 tree:[[P(p=>poly(p,[[0,-.95],[.42,-.38],[.22,-.38],[.64,.18],[.36,.18],[.84,.76],[-.84,.76],[-.36,.18],[-.64,.18],[-.22,-.38],[-.42,-.38]],.05))],[P(p=>{p.moveTo(-.14,.78);p.lineTo(-.14,1.08);p.lineTo(.14,1.08);p.lineTo(.14,.78)}),'#ff9a3d'],
  [P(p=>{for(const[x,y]of[[-.1,-.2],[.2,.02],[-.28,.42],[.12,.5],[.48,.58]]){p.moveTo(x+.04,y);p.arc(x,y,.04,0,TAU)}}),'#ff4d8d']]
};
const RAIN=['#ff2e4d','#ff8a1f','#ffe530','#35ff69','#22e6ff','#4a7dff','#a64dff','#ff4fd8'];
const SETS={mine:{sh:['star'],col:RAIN,one:'star',many:'stars',title:'STAR WINNER'},
 stars:{sh:['star'],col:RAIN,one:'star',many:'stars',title:'STAR WINNER'},
 hearts:{sh:['heart'],col:['#ff2e63','#ff5fa8','#ff3b3b','#ff8ad0','#d05cff'],one:'heart',many:'hearts',title:'HEART WINNER'},
 clovers:{sh:['clover'],col:['#35ff69','#a2ff3d','#19ffa3','#ffd93b'],one:'clover',many:'clovers',title:'LUCKY WINNER'},
 spooky:{sh:['pumpkin','ghost'],col:['#ff8a1f','#e9f3ff','#ff6a13','#c79bff'],one:'treat',many:'treats',title:'SPOOKY WINNER'},
 winter:{sh:['flake','snowman','tree'],col:['#7fe9ff','#eaf6ff','#35ff69'],one:'snowflake',many:'snowflakes',title:'WINTER WINNER'}};

const rnd=(a,b)=>a+Math.random()*(b-a),clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)),ease=x=>1-Math.pow(1-x,3),back=x=>{const k=1.3;return 1+(k+1)*Math.pow(x-1,3)+k*Math.pow(x-1,2)};
const cache={};
const mix=(h,t,k)=>{const f=x=>[1,3,5].map(i=>parseInt(x.slice(i,i+2),16)),a=f(h),b=f(t);return'rgb('+a.map((v,i)=>Math.round(v+(b[i]-v)*k)).join()+')'};
function solid(sh,col,lit){const z=260,o=document.createElement('canvas');o.width=o.height=z;const g=o.getContext('2d'),R=62,both=style==='both';g.translate(z/2,z/2);g.lineJoin=g.lineCap='round';
 const at=f=>{g.save();f();g.restore()},line=(q,k,w)=>{g.strokeStyle=k;g.save();g.scale(R,R);g.lineWidth=w/R;g.stroke(q);g.restore()},area=(q,k)=>{g.fillStyle=k;g.save();g.scale(R,R);g.fill(q);g.restore()};
 const body=SHAPES[sh][0][0],lines=sh==='flake';
 const grad=()=>{const q=g.createRadialGradient(-.22,-.3,.05,0,0,1.15);if(both){q.addColorStop(0,mix(col,'#000000',.45));q.addColorStop(1,mix(col,'#000000',.68))}else{q.addColorStop(0,mix(col,'#ffffff',.72));q.addColorStop(.38,mix(col,'#ffffff',.18));q.addColorStop(1,mix(col,'#000000',.12))}return q};
 if(!lit){at(()=>{if(lines)line(body,mix(col,'#0b0918',.72),12);else{area(body,mix(col,'#0b0918',.8));line(body,mix(col,'#0b0918',.6),5)}});return o}
 for(const[b,a]of[[48,.7],[24,.85],[8,1]])at(()=>{g.globalAlpha=a;g.shadowColor=col;g.shadowBlur=b;line(body,col,lines?13:7);if(!lines&&!both)area(body,col)});
 if(lines)line(body,mix(col,'#ffffff',.55),7);else{area(body,grad());line(body,both?'#ffffff':mix(col,'#ffffff',.45),both?3:4)}
 SHAPES[sh].slice(1).forEach(([q,cc],i)=>at(()=>{const dark=mix(col,'#000000',.82);
  if(sh==='pumpkin'&&i===1){g.shadowColor='#ffe44d';g.shadowBlur=10;line(q,'#4a1500',9);area(q,'#fff27a')}
  else if(sh==='ghost')area(q,both?'#ffffff':dark);
  else if(sh==='snowman'&&i===0){g.shadowColor=cc;g.shadowBlur=10;area(q,cc);line(q,cc,6)}
  else if(sh==='snowman'&&i===2)line(q,both?'#ffffff':'#1c2238',7);
  else{g.shadowColor=cc||col;g.shadowBlur=8;line(q,cc||col,sh==='tree'&&i===1?9:7)}}));
 return o}
function picture(url,col,lit){const im=pics[url]||(pics[url]=Object.assign(new Image(),{src:url}));if(!im.complete||!im.naturalWidth)return null;
 const z=260,o=document.createElement('canvas');o.width=o.height=z;const g=o.getContext('2d'),k=150/Math.max(im.naturalWidth,im.naturalHeight),w=im.naturalWidth*k,h=im.naturalHeight*k;
 if(lit){g.shadowColor=col;for(const b of[40,16]){g.shadowBlur=b;g.drawImage(im,(z-w)/2,(z-h)/2,w,h)}g.shadowBlur=0}else g.globalAlpha=.3;g.drawImage(im,(z-w)/2,(z-h)/2,w,h);return o}
function sprite(sh,col,lit){if(sh[0]==='/'){const k=sh+col+lit;if(cache[k])return cache[k];const o=picture(sh,col,lit);if(o)return cache[k]=o;sh='star'}const k=style+sh+col+lit;if(cache[k])return cache[k];if(style!=='hollow')return cache[k]=solid(sh,col,lit);if(cache[k])return cache[k];const z=260,o=document.createElement('canvas');o.width=o.height=z;const g=o.getContext('2d'),R=62;g.translate(z/2,z/2);g.lineJoin=g.lineCap='round';
 const pass=(w,color,al,blur,only)=>{for(const[p,cc]of SHAPES[sh]){g.save();g.globalAlpha=al;const k2=cc||col;g.strokeStyle=color||k2;g.shadowColor=k2;g.shadowBlur=blur;g.scale(R,R);g.lineWidth=w/R;g.stroke(p);g.restore()}};
 if(lit){pass(11,null,.55,46);pass(9,null,.9,24);pass(7,null,1,10);pass(3,'#fff',.92,0)}
 else{pass(8,'#1d1a33',1,0);pass(6,null,.3,0);pass(2,'#fff',.14,0)}
 return cache[k]=o}

/* ── where each star goes: the emptiest of 60 places. They shrink as the jar fills, so every sub is always there ── */
const ROOM=n=>clamp(Math.sqrt(55*(W*H/STAGE)/Math.max(1,n)),.3,1);
function freeSpot(tier){const m=tier===3?75:42;let best=null,bd=-1;for(let i=0;i<60;i++){const x=rnd(m,W-m),y=rnd(tier===3?70:48,H-58);let d=1e9;for(const s of stars){const e=Math.hypot(s.x-x,(s.y-y)*1.3)/(s.tier===3&&tier===3?4:s.tier===3||tier===3?1.45:1);if(e<d)d=e}d=Math.min(d,(x-20)*1.6,(W-20-x)*1.6);if(d>bd){bd=d;best=[x,y]}}return best}
function dress(s){const S=SETS[set],own=set==='mine'&&look.images.length?look.images:null,sh=own||S.sh;s.i=s.n%sh.length;s.shape=sh[s.i];s.col=!own&&sh.length>1?S.col[(s.i+(Math.floor(s.n/sh.length)%2)*sh.length)%S.col.length]:S.col[s.n%S.col.length]}
function make([id,name,tier],delay){const[x,y]=freeSpot(tier),fresh=delay!==undefined,s={id,name,tier,n:Math.abs(id),x,y,born:fresh?T+delay:-99,lit:fresh?T+delay+.35:-99,ph:rnd(0,9),per:rnd(5,9)};dress(s);stars.push(s);return s}
/* the jar as Vibe TV has it: new stars find a place, the others stay where they are */
function sync(list){const want=new Map(list.map(s=>[s[0],s]));stars=stars.filter(s=>want.has(s.id));const have=new Map(stars.map(s=>[s.id,s]));for(const s of list){const h=have.get(s[0]);if(h)h.name=s[1];else make(s)}}

/* ── light ── */
function glow(s){const t=T-s.lit;if(t<0)return 0;if(t<.75)return[.9,.1,.8,.15,1,.4,1.1][Math.floor(t/.108)%7];if(t<5)return 1.12+.1*Math.sin(t*5);return (style==='hollow'?.62:.84)+(style==='hollow'?.5:.28)*Math.exp(-(t-5)*1.4)+.06*Math.sin(t*1.7+s.ph)}
const hsl=(h,l,a)=>`hsla(${((h%360)+360)%360},100%,${l}%,${a})`,hash=n=>{const x=Math.sin(n*127.1+311.7)*43758.5453;return x-Math.floor(x)};
function halo(){if(cache.halo)return cache.halo;const z=400,o=document.createElement('canvas');o.width=o.height=z;const g=o.getContext('2d');g.translate(z/2,z/2);const q=g.createConicGradient(0,0,0);for(let n=0;n<=12;n++)q.addColorStop(n/12,hsl(n*30,62,1));g.fillStyle=q;g.fillRect(-z/2,-z/2,z,z);g.globalCompositeOperation='destination-in';const m=g.createRadialGradient(0,0,20,0,0,135);m.addColorStop(0,'rgba(0,0,0,1)');m.addColorStop(.4,'rgba(0,0,0,.6)');m.addColorStop(.7,'rgba(0,0,0,.16)');m.addColorStop(1,'rgba(0,0,0,0)');g.fillStyle=m;g.fillRect(-z/2,-z/2,z,z);return cache.halo=o}
function orb(x,y,z,h,a){const g=c.createRadialGradient(x,y,0,x,y,z);g.addColorStop(0,hsl(h,94,a));g.addColorStop(.22,hsl(h,72,a*.7));g.addColorStop(1,hsl(h,60,0));c.fillStyle=g;c.fillRect(x-z,y-z,z*2,z*2)}

function aura(r,a,sd){if(a<=0)return;c.save();c.globalCompositeOperation='lighter';c.lineCap='round';c.lineJoin='round';
 c.save();c.rotate(T*.25+sd);c.globalAlpha=clamp(a*force*(.58+.08*Math.sin(T*1.3+sd)));const z=400*r/62*.95;c.drawImage(halo(),-z/2,-z/2,z,z);c.restore();
 const N=7;for(let n=0;n<N;n++){const w=hash(n+sd*3),sway=.22*Math.sin(T*(.5+w*.3)+n*2.1),b=n/N*TAU+T*.13+sd*1.7+sway,len=1.35+w*.75,h=n/N*360+T*12+sd*40,br=a*(.72+.28*Math.sin(T*(.8+w*.5)+n*1.9+sd)),far=.5+.24*w+.1*Math.sin(T*.7+n*1.3);
  const at=(u,k)=>{const wide=.19*Math.sin(Math.PI*Math.min(1,u*1.05))*(.65+.35*Math.sin(T*.9+n*2.7+u*3)),ra=r*(.86+far*Math.pow(u,1.25)+.11*Math.sin(u*6.5-T*(1+w*.5)+n*2.3)*(.4+u)+wide*k),an=b+u*len+.1*Math.sin(u*5+T*.8+n);return[Math.cos(an)*ra,Math.sin(an)*ra]};
  const grad=(l,m)=>{m=Math.min(1,m*force);const g=c.createConicGradient(b-.3,0,0),e=(len+.5)/TAU;g.addColorStop(0,hsl(h,l,0));g.addColorStop(e*.3,hsl(h,l,m));g.addColorStop(e*.62,hsl(h+42,l,m*.85));g.addColorStop(e*.97,hsl(h+75,l,0));g.addColorStop(1,hsl(h,l,0));return g};
  const run=(k,back)=>{for(let q=0;q<=20;q++){const p=at((back?20-q:q)/20,k);q||back?c.lineTo(p[0],p[1]):c.moveTo(p[0],p[1])}};
  c.globalAlpha=clamp(br);
  for(const[k,m]of[[1,.4],[.35,.34]]){c.beginPath();run(-1);run(k,1);c.closePath();c.fillStyle=grad(56,m);c.fill()}
  c.strokeStyle=grad(54,.13);c.lineWidth=r*.3;c.beginPath();run(0);c.stroke();
  for(const[k,lw,l,m]of[[1,.07,58,.5],[1,.026,80,.9],[-1,.022,70,.4]]){c.strokeStyle=grad(l,m);c.lineWidth=Math.max(.5,r*lw);c.beginPath();run(k);c.stroke()}
  if(n%3===0){const u=.5+.25*Math.sin(T*.45+n*2+sd),p=at(u,1);orb(p[0],p[1],r*(.2+.06*Math.sin(T*2+n)),h+30,Math.min(1,br*.8*force))}}
 for(let n=0;n<6;n++){const q=T*(.16+.1*hash(n+sd))+hash(n*3+sd),age=q%1,run=Math.floor(q),an=hash(n*7+run*13+sd)*TAU+age*.9,d=r*(1.1+age*.55);orb(Math.cos(an)*d,Math.sin(an)*d,r*(.05+.05*hash(n+run)),an/TAU*360+T*20,a*Math.sin(Math.PI*age)*.8)}
 c.restore()}
const TILE=300,TR=66,tiles=[];let tilesAt=-1;
function auraTile(v){if(T!==tilesAt){tilesAt=T;tiles.forEach(t=>t.fresh=0)}let t=tiles[v];if(!t){const o=document.createElement('canvas');o.width=o.height=TILE;t=tiles[v]={o,g:o.getContext('2d')}}
 if(!t.fresh){t.fresh=1;c=t.g;c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.globalCompositeOperation='source-over';c.clearRect(0,0,TILE,TILE);c.translate(TILE/2,TILE/2);aura(TR,1,v+1);c=main}return t.o}

const labels=new Map();
function label(s){const col=s.tier===3?'#ffffff':s.col,k=s.name+col;let l=labels.get(k);if(l)return l;if(labels.size>900)labels.clear();const o=document.createElement('canvas'),g=o.getContext('2d'),f='600 26px "Segoe UI",Arial,sans-serif';g.font=f;o.width=Math.ceil(g.measureText(s.name).width)+12;o.height=42;g.font=f;g.textAlign='center';g.lineJoin='round';g.lineWidth=7;g.strokeStyle='rgba(5,3,16,.85)';g.strokeText(s.name,o.width/2,30);g.fillStyle=col;g.fillText(s.name,o.width/2,30);labels.set(k,l=o);return l}
const tags=[];
function drawStar(s){let L=glow(s),x=s.x,y=s.y,a=1,sc=ease(clamp((T-s.born)/.5))*K,spin=0;if(T<s.born)return;
 const cyc=(T+s.ph)%s.per;if(cyc<.95)spin=ease(cyc/.95)*Math.PI*2;
 y+=Math.sin(T*1.1+s.ph)*8*K;x+=Math.sin(T*.7+s.ph*2)*3*K;let lab=1,rot=Math.sin(T*.9+s.ph)*.06;
 if(mode){const t=T-mode.t;
  if(mode.k==='draw'){if(t>.4&&t<11.6){L=1.35;if(t<4.9)spin=T*14+s.ph}
   const f=back(clamp((t-1.1-(s.n%5)*.05)/2.2)),out=ease(clamp((t-12.4)/1));const tx=s.cx,ty=s.cy;x+=(tx-x)*f*(1-out);y+=(ty-y)*f*(1-out);lab=1-clamp((t-1.1)/.4)+clamp((t-12.6)/.8);
   if(t>3.8){const d=clamp((t-3.8)/1.1);if(s!==winner)a=1-.97*d;else{x+=(W/2-x)*d*(1-out);y+=(H/2-152-y)*d*(1-out);sc*=1+(1.9/K-1)*d*(1-out);spin=t<4.9?spin:0}if(t>12.4&&s!==winner)a=.03+.97*out}}
  else if(mode.k==='back'){const f=1-ease(clamp((t-s.go*3)/1.2));x+=Math.cos(s.an)*FAR*f;y+=Math.sin(s.an)*FAR*f;sc*=1-.7*f;L=Math.max(L,1.1*(1-f));spin=f*9;lab=1-f}
  else if(mode.k==='clear'){if(t>.2)L=1.35;if(t>1)spin=T*16+s.ph;if(t>2.6){const f=clamp((t-2.6-s.go)/1.1),e=f*f;x+=Math.cos(s.an)*FAR*e;y+=Math.sin(s.an)*FAR*e;sc*=1-.85*e;a=1-clamp((f-.45)/.55)}lab=1-clamp((t-2.3)/.3)}}
 if(dim&&s!==winner&&y<120)a*=1-.8*dim*clamp((120-y)/45);const r=(s.tier>1?33:25)*sc;if(r<=0||a<=.005)return;
 c.save();c.globalAlpha=a;c.translate(x,y);if(s.tier===3){if(s===winner)aura(r,clamp(L)*a,s.n+1);else{const z3=TILE*r/TR;c.save();c.rotate(s.ph);c.globalCompositeOperation='lighter';c.globalAlpha=clamp(L)*a;c.drawImage(auraTile(s.n%6),-z3/2,-z3/2,z3,z3);c.restore()}c.globalAlpha=a}c.rotate(rot);const sx=Math.cos(spin);c.scale(Math.abs(sx)<.1?.1:sx,1);
 const z=260*r/62,b=s.tier===3?1.15:s.tier===2?1.35:1;
 if(L*b<1)c.drawImage(sprite(s.shape,s.col,0),-z/2,-z/2,z,z);c.globalCompositeOperation='lighter';const full=style!=='hollow';if(full)c.globalCompositeOperation='source-over';let q=L*b;while(q>.01){if(full&&q<L*b)c.globalCompositeOperation='lighter';c.globalAlpha=a*Math.min(1,q)*(q<L*b?(full?.4:.75):1);c.drawImage(sprite(s.shape,s.col,1),-z/2,-z/2,z,z);q-=1}c.restore();
 if(lab>.02&&look.names)tags.push([s,x,y+r*(s.tier===3?1.5:1.2),a*clamp(lab)*(.6+.4*clamp(L))])}
function drawTags(){const f=.5*clamp(K*1.08,.62,1);for(const[s,x,y,a]of tags){const l=label(s);c.globalAlpha=a;c.drawImage(l,x-l.width*f/2,y-1,l.width*f,l.height*f)}c.globalAlpha=1;tags.length=0}
function neonText(t,x,y,size,al,glowc){c.save();c.globalAlpha=al;c.font=`800 ${size}px "Segoe UI",Arial,sans-serif`;c.textAlign='center';const w=c.measureText(t).width,g=c.createLinearGradient(x-w/2,0,x+w/2,0);RAIN.forEach((k,i)=>g.addColorStop(((i/8)+(T*.15))%1,k));c.shadowColor=glowc;c.shadowBlur=22;c.fillStyle=g;c.fillText(t,x,y);c.shadowBlur=0;c.lineWidth=.6;c.strokeStyle='rgba(255,255,255,.75)';c.strokeText(t,x,y);c.restore()}

function write(t,x,y,size,al,col,weight=600){c.save();c.globalAlpha=al;c.textAlign='center';c.font=weight+' '+size+'px "Segoe UI",Arial,sans-serif';c.lineJoin='round';c.lineWidth=size/4;c.strokeStyle='rgba(5,3,16,.85)';c.strokeText(t,x,y);c.fillStyle=col;c.fillText(t,x,y);c.restore()}
function fit(t,size,room,weight=800){c.font=weight+' '+size+'px "Segoe UI",Arial,sans-serif';return Math.min(size,size*room/Math.max(1,c.measureText(t).width))}
function card(w,h,v){c.beginPath();c.roundRect(-w/2,-h/2,w,h,24);c.fillStyle='rgba(8,4,24,.95)';c.globalAlpha=v;c.fill();const g=c.createConicGradient(T*1.4,0,0);RAIN.slice(0,7).forEach((q,i)=>g.addColorStop(i/7,q));g.addColorStop(1,RAIN[0]);c.strokeStyle=g;for(const[lw,al]of[[16,.1],[9,.2],[3,1]]){c.globalAlpha=v*al;c.lineWidth=lw;c.stroke()}c.globalAlpha=v}
function burst(x,y,n){const col=set==='stars'||set==='mine'?RAIN:SETS[set].col;for(let i=0;i<n;i++){const a=rnd(0,TAU),v=rnd(120,680);confetti.push({x,y,vx:Math.cos(a)*v,vy:Math.sin(a)*v-rnd(120,340),r:rnd(0,6),vr:rnd(-9,9),w:rnd(5,11),h:rnd(3,6),k:col[i%col.length],l:rnd(2,3.4)})}}
const nice=n=>n.toLocaleString()+' '+(n===1?SETS[set].one:SETS[set].many);

/* ── sound: made here, unless you picked your own files ── */
let ac=null,riser=null;const files={};
function audio(){if(opts.muted||!look.sound||!look.volume)return null;try{ac=ac||new AudioContext();if(ac.state==='suspended')ac.resume().catch(()=>{})}catch(e){return null}return ac}
function load(url){if(!url||files[url]!==undefined||opts.muted)return;files[url]=null;fetch(url).then(r=>r.ok?r.arrayBuffer():Promise.reject()).then(b=>new OfflineAudioContext(1,1,44100).decodeAudioData(b)).then(b=>files[url]=b).catch(()=>{})}
function own(url,v){const a=audio();if(!a||!files[url])return null;const s=a.createBufferSource(),g=a.createGain();g.gain.value=v*look.volume;s.buffer=files[url];s.connect(g).connect(a.destination);s.start();return{stop(){g.gain.setTargetAtTime(0,a.currentTime,.06);s.stop(a.currentTime+.4)}}}
function tone(f,at,len,v,type='sine',to){const a=audio();if(!a)return null;const t=a.currentTime+at,o=a.createOscillator(),g=a.createGain();o.type=type;o.frequency.setValueAtTime(f,t);if(to)o.frequency.exponentialRampToValueAtTime(to,t+len);g.gain.setValueAtTime(0,t);g.gain.linearRampToValueAtTime(v*look.volume,t+(to?len*.85:.02));g.gain.exponentialRampToValueAtTime(.0005,t+len);o.connect(g).connect(a.destination);o.start(t);o.stop(t+len+.05);return o}
const sfx={
 star(tier,at){(tier===3?[880,1108,1320,1760,2093]:tier===2?[660,880,1108,1320]:[528,660,880]).forEach((f,i)=>tone(f,at+i*.08,.65,tier===3?.2:tier===2?.16:.12))},
 rise(len){sfx.stop();riser=own(look.riser,.85);if(riser)return;const os=[[110,880],[165,1320],[220,1760]].map(([f,to],i)=>tone(f,0,len,.07-i*.015,'triangle',to)).filter(Boolean);for(let t=0,g=.34;t<len;t+=g,g=Math.max(.07,g*.93))tone(520+t/len*900,t,.09,.05);riser={stop(){os.forEach(o=>{try{o.stop()}catch(e){}})}}},
 stop(){if(riser){try{riser.stop()}catch(e){}riser=null}},
 win(){sfx.stop();if(own(look.fanfare,.9))return;[[523,0,.16],[659,.14,.16],[784,.28,.16],[1047,.42,1.3],[784,.42,1.3],[659,.42,1.3],[1319,.62,1.2]].forEach(([f,t,l])=>{tone(f,t,l,.13,'triangle');tone(f*2,t,l,.03)})}
};

/* ── what plays, one at a time ── */
const DRAW=13.6,CLEAR=4.4,BACK=2.6;
function wear(l){if(!l)return;const was=JSON.stringify([set,look.images]);look=l;style=l.style;force=l.aura;set=SETS[l.set]?l.set:'stars';load(l.riser);load(l.fanfare);l.images.forEach(u=>pics[u]||(pics[u]=Object.assign(new Image(),{src:u})));if(was!==JSON.stringify([set,look.images]))stars.forEach(dress)}
const hold=secs=>{until=Math.max(until,T+secs)};
const PLAY={
 starjar(m){on=m.on;demo=false;wear(m.look);if(!on)until=-1;sync(real());K=ROOM(stars.length)},
 add(m){const gap=Math.min(.22,3/m.stars.length),start=veil<.5?.45:0;let rung=0;m.stars.forEach((s,i)=>{if(stars.some(o=>o.id===s[0]))return;make(s,start+i*gap);if(rung++<12)sfx.star(s[2],start+i*Math.max(gap,.1)+.3)});
  if(m.why)banner={t:T,name:m.name,msg:m.why+' and gets '+nice(m.stars.length)};hold(Math.max(look.secs,m.stars.length*gap+2.5))},
 show(){stars.forEach((s,i)=>s.lit=T+.2+i*1.6/stars.length);if(!stars.length)banner={t:T,name:'',msg:'No stars yet. The next sub gets the first one'};hold(Math.max(look.secs,stars.length?0:4.6))},
 hide(){until=T;banner=board=null},
 say(m){banner={t:T,name:m.name,msg:m.why};stars.forEach(s=>{if(s.name===m.name)s.lit=T+.3});hold(4.6)},
 board(m){if(!m.rows.length)return PLAY.show();board={t:T,rows:m.rows,total:m.total};mode={k:'board',t:T,len:12};hold(12)},
 draw(m){winner=stars.find(s=>s.id===m.winner)||make([m.winner,m.name,1]);banner=null;stars.forEach(s=>{const q=rnd(0,TAU),d=Math.sqrt(Math.random())*Math.min(170,60+stars.length);s.cx=W/2+Math.cos(q)*d*1.4*Math.min(1,W/960);s.cy=H/2+Math.sin(q)*d});mode={k:'draw',t:T,len:DRAW,count:m.count,name:m.name};hold(DRAW+1.5);setTimeout(()=>mode&&mode.k==='draw'&&sfx.rise(4.3),500)},
 clear(){if(!stars.length)return;banner=null;stars.forEach(s=>{s.an=Math.atan2(s.y-H/2,s.x-W/2)+rnd(-.4,.4);s.go=rnd(0,.35)});mode={k:'clear',t:T,len:CLEAR};hold(CLEAR);setTimeout(()=>mode&&mode.k==='clear'&&sfx.rise(2.2),900)},
 back(m){sync(m.stars);const ids=new Set(m.ids);stars.forEach(s=>{s.an=Math.atan2(s.y-H/2,s.x-W/2)+rnd(-.4,.4);s.go=ids.has(s.id)?rnd(0,.35):-9});mode={k:'back',t:T,len:BACK};hold(Math.max(look.secs,BACK+2))},
 test(m){demo=true;stars=[];m.stars.forEach(s=>make(s));K=ROOM(stars.length);if(m.what==='add'||m.what==='gift')PLAY.add({stars:m.add,name:m.name,why:m.why});else PLAY[m.what](m)}
};
/* the real jar, without the stars that are still waiting to fly in (queued, or in the message about to play) */
const real=m=>{const wait=new Set([...queue,m||{}].flatMap(q=>q.do==='add'?q.stars.map(x=>x[0]):[]));return truth.filter(x=>!wait.has(x[0]))};
const busy=()=>mode||(banner&&T-banner.t<2.2&&queue.length&&queue[0].do!=='hide');
function pump(){while(queue.length&&!busy()){const m=queue.shift();if(demo&&m.do!=='test'){demo=false;stars=[];sync(real(m))}wear(m.look);PLAY[m.type==='starjar'?'starjar':m.do]?.(m)}}
function update(m){
 if(m.type==='starjar')truth=m.stars;                                  // kept as it arrives, so the jar is right whatever was playing
 else if(m.do==='add')truth=truth.concat(m.stars);
 else if(m.do==='clear')truth=[];
 else if(m.do==='back')truth=m.stars;
 if(m.type==='starjar')queue=queue.filter(q=>q.type!=='starjar');      // only the newest counts
 queue.push(m);
 if(queue.length>20)queue=[{type:'starjar',on,look:m.look||look}];      // hidden in OBS for a while: catch up, don't replay it all
 if(!running&&cv){running=true;last=performance.now();requestAnimationFrame(loop)}
}

/* ── drawing ── */
function size(){const w=cv.clientWidth,h=cv.clientHeight;if(!w||!h)return false;const d=Math.min(2,devicePixelRatio||1),pw=Math.round(w*d),ph=Math.round(h*d);
 if(cv.width!==pw||cv.height!==ph){cv.width=pw;cv.height=ph;const nw=w>=h?960:540,nh=nw*h/w;stars.forEach(s=>{s.x*=nw/W;s.y*=nh/H});W=nw;H=nh;FAR=Math.hypot(W,H)*.82}return true}
function frame(dt){
 c.setTransform(cv.width/W,0,0,cv.width/W,0,0);c.clearRect(0,0,W,H);
 if(mode&&(mode.k==='draw'||mode.k==='board')){const t=T-mode.t,v=mode.k==='draw'?clamp((t-3.6)/.8)*(1-clamp((t-12.1)/.6)):clamp(t/.5)*(1-clamp((t-11.4)/.6));if(v){c.fillStyle='rgba(6,3,20,'+.55*v+')';c.fillRect(0,0,W,H)}}
 K+=(ROOM(stars.length)-K)*Math.min(1,dt*3);dim=banner?ease(clamp((T-banner.t)/.4))*(1-clamp((T-banner.t-4)/.5)):0;
 for(const s of stars)if(s!==winner&&s.tier===3)drawStar(s);for(const s of stars)if(s!==winner&&s.tier<3)drawStar(s);drawTags();
 const z=Math.min(1,W/640);
 if(mode){const t=T-mode.t;
  if(mode.k==='draw'){const v=ease(clamp((t-4.9)/.5))*(1-clamp((t-12)/.6));
   if(v>0){c.save();c.translate(W/2,H/2+50);const k=(.9+.1*v)*z;c.scale(k,k);card(580,190,v);c.textAlign='center';c.fillStyle='#d9ccff';c.font='600 16px "Segoe UI",Arial,sans-serif';c.fillText(SETS[set].title.split('').join('\u200a\u200a'),0,-46);neonText(mode.name,0,20,fit(mode.name,58,520),v,winner.col);c.globalAlpha=v;c.fillStyle='#b9add9';c.font='500 15px "Segoe UI",Arial,sans-serif';c.fillText(nice(mode.count)+' in the draw',0,62);c.restore()}
   if(t>5&&!mode.b){mode.b=1;burst(W/2,H/2,190);sfx.win()}}
  else if(mode.k==='board'&&board){const v=ease(clamp(t/.5))*(1-clamp((t-11.4)/.6)),n=board.rows.length,h=96+n*34;c.save();c.translate(W/2,H/2);const k=(.92+.08*v)*Math.min(z,(H-40)/h);c.scale(k,k);card(440,h,v);neonText('TOP '+SETS[set].many.toUpperCase(),0,-h/2+44,26,v,'#a78bfa');c.globalAlpha=v;
   board.rows.forEach(([name,count],i)=>{const y=-h/2+84+i*34,a=v*clamp((t-.3-i*.07)/.3);c.globalAlpha=a;c.font='600 19px "Segoe UI",Arial,sans-serif';c.textAlign='left';c.fillStyle=RAIN[i%RAIN.length];c.fillText((i+1)+'.',-190,y);c.fillStyle='#fff';c.fillText(name.length>24?name.slice(0,23)+'…':name,-150,y);c.textAlign='right';c.fillStyle='#d9ccff';c.fillText(count.toLocaleString(),190,y)});c.restore()}
  if(t>mode.len){if(mode.k==='clear')stars=[];if(mode.k==='draw')sfx.stop();mode=winner=board=null;if(!demo&&!queue.length)sync(truth)}}
 if(winner){drawStar(winner);drawTags()}
 for(const f of confetti){f.l-=dt;f.vy+=520*dt;f.vx*=1-.9*dt;f.x+=f.vx*dt;f.y+=f.vy*dt;f.r+=f.vr*dt;if(f.l<=0)continue;c.save();c.globalAlpha=clamp(f.l);c.translate(f.x,f.y);c.rotate(f.r);c.fillStyle=f.k;c.fillRect(-f.w/2,-f.h/2,f.w,f.h);c.restore()}if(confetti.length)confetti=confetti.filter(f=>f.l>0&&f.y<H+30);
 if(banner){const t=T-banner.t,v=ease(clamp(t/.4))*(1-clamp((t-4)/.5));if(t>4.6)banner=null;else{if(banner.name)neonText(banner.name,W/2,58+(1-v)*-14,fit(banner.name,44,W*.8),v,'#a78bfa');write(banner.msg,W/2,banner.name?84:60,fit(banner.msg,banner.name?16:22,W*.9,600),v,'#f0e6ff')}}
}
function loop(now){
 // 60 pictures a second while something happens, 30 while the stars only float
 if(now-last<(!(opts.lite||LITE)&&(mode||banner||confetti.length)?13:30))return requestAnimationFrame(loop);
 const dt=Math.min(.12,(now-last)/1000||0);last=now;T+=dt;
 if(!size()){last=now;return setTimeout(()=>requestAnimationFrame(loop),500)}
 pump();
 const show=T<until||mode||confetti.length||(on&&look.always&&!demo);
 if(demo&&!show&&veil<=0){demo=false;stars=[];sync(real());if(on&&look.always)return requestAnimationFrame(loop)}
 veil=clamp(veil+(show?dt/.35:-dt/.5));cv.style.opacity=veil;
 if(veil<=0&&!show&&!queue.length){c.setTransform(1,0,0,1,0,0);c.clearRect(0,0,cv.width,cv.height);banner=null;running=false;return}      // asleep until the next message
 frame(dt);requestAnimationFrame(loop)
}
function mount(el,o={}){opts=o;cv=document.createElement('canvas');cv.className='starjar';cv.setAttribute('aria-hidden','true');cv.style.cssText='position:fixed;inset:0;width:100%;height:100%;pointer-events:none;opacity:0;z-index:'+(o.z??0);el.prepend(cv);c=main=cv.getContext('2d')}
return {mount,update,get showing(){return veil>0},get running(){return running},get count(){return stars.length}};
})();
