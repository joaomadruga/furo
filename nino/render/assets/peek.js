
(function(){
'use strict';
var NS='http://www.w3.org/2000/svg';
var N=120;                          // pontos por parte
var GROUND=50, PY=6;                // chão (âncora do squash) e pivô (centro de massa)
var R=42, W=11, A0=0.32, EY=22;     // raio do corpo, espessura única do olho, azimute dos olhos (rad), altura dos olhos
var INK='#121212';
var PALETTE=['#F0822A','#F2B824','#62BD45','#19B79A','#2E8EEA','#7B55E6','#DE4592','#E5412F'];
var TAU=Math.PI*2, RAD=Math.PI/180;

/* =====================================================================
   MODELO DE MOVIMENTO — um só, mesmas constantes para todos os slots
   - clipes: keyframes com cubic-bezier por trecho (pose do corpo)
   - ponte: 0.35 s da pose atual até o início do clipe novo
   - mola crítica (ζ = 1): transformações e tampa (ω = 14), troca de silhueta (ω = 10)
   - suavização exponencial: olhar (14% do erro por frame a 60 fps)
   - tweens fixos: expressão 0.28 s, piscada 0.26 s
   ===================================================================== */
var T_BLINK=0.26, T_CLOSE=0.117, T_EXPR=0.28, T_BRIDGE=0.35;
var BRIDGE=[0.4,0,0.2,1], EXPR=[0.4,0.06,0.18,1], INOUT=[0.42,0,0.58,1], SNAP=[0.8,0,0.25,1];
var SPIN=[0.25,0.1,0,1];            // giro de 360°: ~295° nos primeiros 0.6 s, assenta longo
var W_MORPH=14, W_SWAP=10;          // ω das molas
var YAW_MAX=26, PITCH_MAX=10;       // limites 3D
var GAZE_X=2.9, GAZE_Y=2.3;         // quanto o corpo acompanha o olhar (u)
function QOUT(u){return 1-(1-u)*(1-u)}   // subida balística (gravidade constante)
function QIN(u){return u*u}              // queda balística

function clamp(x){return x<0?0:x>1?1:x}
function clampA(x,a){return x<-a?-a:x>a?a:x}
function lerp(a,b,k){return a+(b-a)*k}
function ease3(x){return x<0.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2}   // easeInOutCubic
function bez(t,c){
  if(t<=0)return 0;if(t>=1)return 1;
  function Y(u,a,b){var k=1-u;return 3*k*k*u*a+3*k*u*u*b+u*u*u}
  var u=t;
  for(var i=0;i<8;i++){
    var k=1-u,e=Y(u,c[0],c[2])-t,d=3*k*k*c[0]+6*k*u*(c[2]-c[0])+3*u*u*(1-c[2]);
    if(Math.abs(e)<1e-6||Math.abs(d)<1e-6)break;
    u=Math.min(1,Math.max(0,u-e/d));
  }
  return Y(u,c[1],c[3]);
}
// mola crítica: v += (-2ζω·v - ω²·(x - alvo))·h ; x += v·h ; h ≤ 1/120 s ; ζ = 1
function springStep(s,omega,dt){
  var d=Math.min(dt,0.1),n=Math.max(1,Math.ceil(d*120)),h=d/n;
  for(var i=0;i<n;i++){s.v+=(-2*omega*s.v-omega*omega*(s.x-s.t))*h;s.x+=s.v*h;}
}
function gazeStep(g,target,dt){return g+(target-g)*(1-Math.pow(0.86,60*dt))}
// trilha de keyframes: [[t, valor, curva do trecho que CHEGA neste keyframe (padrão INOUT)], ...]
function tk(tr,t){
  var n=tr.length;
  if(t<=tr[0][0])return tr[0][1];
  if(t>=tr[n-1][0])return tr[n-1][1];
  for(var i=1;i<n;i++)if(t<tr[i][0]){
    var a=tr[i-1],b=tr[i],u=(t-a[0])/(b[0]-a[0]),e=b[2]||INOUT;
    return a[1]+(b[1]-a[1])*(typeof e==='function'?e(u):bez(u,e));
  }
  return tr[n-1][1];
}
function rng32(seed){var a=seed>>>0;return function(){a=(a+0x6D2B79F5)|0;var t=Math.imul(a^(a>>>15),1|a);t=(t+Math.imul(t^(t>>>7),61|t))^t;return ((t^(t>>>14))>>>0)/4294967296;}}

/* ---------- amostragem de formas ---------- */
var tmpPath=document.getElementById('tmpPath');
function sample(d){
  tmpPath.setAttribute('d',d);
  var L=tmpPath.getTotalLength(),out=new Array(N);
  for(var i=0;i<N;i++){var p=tmpPath.getPointAtLength(L*i/N);out[i]=[p.x,p.y];}
  return out;
}
function circ(cx,cy,r){var o=new Array(N);for(var i=0;i<N;i++){var a=-Math.PI/2+TAU*i/N;o[i]=[cx+r*Math.cos(a),cy+r*Math.sin(a)];}return o;}
function scl(p,k){return p.map(function(q){return [q[0]*k,GROUND+(q[1]-GROUND)*k]})}
function capsule(x0,y0,x1,y1,r){
  var dx=x1-x0,dy=y1-y0,L=Math.sqrt(dx*dx+dy*dy),ux=dx/L,uy=dy/L,nx=uy*r,ny=-ux*r,mx=(x0+x1)/2,my=(y0+y1)/2;
  return 'M'+(mx+nx)+' '+(my+ny)+' L'+(x1+nx)+' '+(y1+ny)+' A'+r+' '+r+' 0 0 1 '+(x1-nx)+' '+(y1-ny)+
         ' L'+(x0-nx)+' '+(y0-ny)+' A'+r+' '+r+' 0 0 1 '+(x0+nx)+' '+(y0+ny)+' Z';
}

/* ---------- formas: sempre 2 partes (body + lid), mesma contagem de pontos ---------- */
var SH={};
(function(){
  function shift(p){return p.map(function(q){return [q[0]-60,q[1]-52]})}
  function stub(x,y){return sample(capsule(x-1,y,x+1,y,2))}
  SH.pot={
    body:sample('M0 -6 L36 -6 Q42 -6 42 0 L42 6 L50 6 Q57 6 57 13 Q57 20 50 20 L42 20 L42 34 Q42 50 26 50 L-26 50 Q-42 50 -42 34 L-42 20 L-50 20 Q-57 20 -57 13 Q-57 6 -50 6 L-42 6 L-42 0 Q-42 -6 -36 -6 Z'),
    lid: sample('M0 -46 C5 -46 9 -42 9 -37.5 C9 -35.5 8.3 -33.8 7 -32.4 C24 -31 39 -24 42 -15 C43 -12 41 -10 38 -10 L-38 -10 C-41 -10 -43 -12 -42 -15 C-39 -24 -24 -31 -7 -32.4 C-8.3 -33.8 -9 -35.5 -9 -37.5 C-9 -42 -5 -46 0 -46 Z')
  };
  SH.hat={
    body:shift(sample('M60 13 C72 12 82 21 82 34 C89 25 110 29 109 49 C108 61 100 67 89 67 L88 91 C88 99 83 102 76 102 L44 102 C37 102 32 99 32 91 L31 67 C20 67 12 61 11 49 C10 29 31 25 38 34 C38 21 48 13 60 13 Z')),
    lid:stub(0,31)
  };
  SH.cloche={
    body:shift(sample('M60 28 C65 28 69 31 69 36 C69 39 68 41 66 42 C89 45 105 63 106 87 L111 88 C117 88 117 101 111 102 L9 102 C3 101 3 88 9 88 L14 87 C15 63 31 45 54 42 C52 41 51 39 51 36 C51 31 55 28 60 28 Z')),
    lid:stub(0,22)
  };
  SH.pan={
    body:shift(sample('M42 32 C59 32 72 42 76 58 L110 56 C117 56 120 61 120 66 C120 71 117 76 110 76 L77 77 C73 92 59 102 42 102 C22 102 6 87 6 67 C6 47 22 32 42 32 Z')),
    lid:stub(-19,16)
  };
  SH.bottle={
    body:scl(sample('M0 -4 C8 -4 14.4 -2.4 18.4 2 C21.8 6 23.4 11 23.4 17 L22.8 43.4 C22.8 48 20.2 50 15.6 50 L-15.6 50 C-20.2 50 -22.8 48 -22.8 43.4 L-23.4 17 C-23.4 11 -21.8 6 -18.4 2 C-14.4 -2.4 -8 -4 0 -4 Z'),1.16),
    lid: scl(sample('M0 -44 L7.2 -44 C9.8 -44 11 -42.8 11 -40.4 L11 -35.6 C11 -33.6 10 -32.6 8.4 -32.3 L8.8 0 C8.8 2 7.4 3 5.2 3 L-5.2 3 C-7.4 3 -8.8 2 -8.8 0 L-8.4 -32.3 C-10 -32.6 -11 -33.6 -11 -35.6 L-11 -40.4 C-11 -42.8 -9.8 -44 -7.2 -44 Z'),1.16)
  };
  SH.dot={body:circ(0,14,8),lid:circ(0,14,5)};   // glifo do loading (ponto de raio 0.19 R)
})();
SH.hole=SH.paper=SH.bolt=SH.hat;
var DOT_Y=14, DOT_R=8, DOT_GAP=22.7;

/* =====================================================================
   OLHOS — uma forma-base: traço de ponta redonda, espessura W = 11 sempre.
   A expressão muda só a espinha (4 pontos de controle de uma cúbica), a escala uniforme do
   olho inteiro e o afastamento. Olho direito; o esquerdo é o espelho.
   [x0,y0, c1x,c1y, c2x,c2y, x3,y3, escala, afastamento]
   O neutro tem duas parametrizações com o mesmo desenho (cápsula 11 x 24):
   L = reta de cima a baixo; F = traço dobrado (sobe e desce), que abre em arco sem girar.
   ===================================================================== */
var K43=4/3;
var EXP={
  'oL':[0,-6.5, 0,-6.5/3, 0,6.5/3, 0,6.5, 1, 0],
  'oF':[0,6.5, 0,6.5-K43*13, 0,6.5-K43*13, 0,6.5, 1, 0],
  'd': [0,0, 0,0, 0,0, 0,0, 1, 0],                                    // ponto: disco de 11
  '^': [-6.7,3.35, -6.7,3.35-K43*6.7, 6.7,3.35-K43*6.7, 6.7,3.35, 1, 1.3], // feliz: semicírculo de raio 6.7 (24.4 x 17.7)
  '-': [-4.6,-0.8, -4.6/3,-0.8+K43*1.6, 4.6/3,-0.8+K43*1.6, 4.6,-0.8, 1, 0], // sonolento: corda 9.2, barriga 1.6 (20.2 x 11)
  'c': [1.9,-6.75, 1.9-K43*3.85,-2.25, 1.9-K43*3.85,2.25, 1.9,6.75, 1, 0]  // apertado "> <": curva de 14.9 x 24.5
};
var WIDE=1.3;                                   // arregalado: o neutro inteiro x1.3 (única exceção de peso)
var KIND={'^':'F','-':'F','c':'L'};
var BLINKABLE={'o':1,'w':1,'d':1};
function isOW(n){return n==='o'||n==='w'}
var STY={
 marks:{n:'Marks',W:10.5,cx:2,cy:-3,g:12.5,thin:8.2},
 dots:{n:'Dots',W:9.4,cx:2,cy:3,g:18,dot:13.5,thin:8.5},
 cut:{n:'Cut-outs',W:11,cx:2,cy:-7,g:11.5,thin:9,page:1},
 one:{n:'One hole',W:11,cx:2,cy:-2,g:0,dot:33,page:1,one:1},
 soft:{n:'Soft eyeballs',W:9,cx:2,cy:-3,g:14,dot:11,thin:8,ball:1}};
function shapeOf(name,vr,st){var q=shape0(name,vr),S=STY[st];q[10]=11;q[11]=isOW(name)?0:1;
  if(S.dot&&isOW(name)){q=EXP.d.slice();q[8]=name==='w'?(S.one?1.15:1.22):1;q[10]=S.dot;q[11]=0;}
  if(!isOW(name)&&S.thin){q[10]=S.thin;if(name==='^'){q[0]=q[2]=-7.6;q[4]=q[6]=7.6;}if(name==='-')q=[-7,-.5,-2.7,1.5,2.7,1.5,7,-.5,1,0,8.4,1];}
  if(S.one&&!isOW(name)){q=(name==='^'?[-13.5,-3,-7,8,7,8,13.5,-3,1,0]:[-8,0,-3,0,3,0,8,0,1,0]).concat([11,1]);}
  return q;}
function shape0(name,vr){
  if(!isOW(name))return EXP[name].slice();
  var q=EXP[vr==='F'?'oF':'oL'].slice();if(name==='w')q[8]=WIDE;return q;
}
function f2(x){return (Math.round(x*100)/100)}
// traço pela cúbica, amostrado (junta redonda: a dobra do neutro F fica igual a uma ponta redonda)
var EYE_SEG=18;
function spinePath(g,c){
  var x0=g*c[0],y0=c[1],x1=g*c[2],y1=c[3],x2=g*c[4],y2=c[5],x3=g*c[6],y3=c[7];
  if(Math.abs(x0-x3)+Math.abs(y0-y3)+Math.abs(x1-x0)+Math.abs(y1-y0)+Math.abs(x2-x0)+Math.abs(y2-y0)<0.02)return 'M'+f2(x0)+' '+f2(y0)+'h0.01';
  var d='M'+f2(x0)+' '+f2(y0);
  for(var i=1;i<=EYE_SEG;i++){var t=i/EYE_SEG,k=1-t,a=k*k*k,b=3*k*k*t,e=3*k*t*t,f=t*t*t;
    d+='L'+f2(a*x0+b*x1+e*x2+f*x3)+' '+f2(a*y0+b*y1+e*y2+f*y3);}
  return d;
}
// olho no cilindro de raio R (yaw/pitch em rad)
function eyeOnPot(a,yaw,pitch){
  return {
    x:R*(Math.sin(a)*Math.cos(yaw)+Math.cos(a)*Math.cos(pitch)*Math.sin(yaw)),
    y:EY+R*Math.cos(a)*Math.sin(pitch),
    sx:Math.cos(a+yaw)/Math.cos(a),          // = cos(α+ψ)/0.949 para α = ±0.32; vale 1 de frente em qualquer expressão
    sy:Math.cos(pitch),
    rot:Math.atan(Math.tan(pitch)*Math.sin(yaw))/RAD,
    visible:Math.cos(a+yaw)>=0.05
  };
}

/* =====================================================================
   CLIPES — pose = {x, y, yaw, pitch, roll, spin, ysp, zoom, sx, sy, gw}
   yaw > 0 olha para a direita; pitch < 0 olha para cima; roll > 0 anti-horário;
   spin = mortal (no plano); ysp = giro completo em yaw; gw = peso do olhar (1 em repouso, 0.55 em gesto)
   ===================================================================== */
var CH=['x','y','yaw','pitch','roll','spin','ysp','zoom','sx','sy','gw'];
var DEF={x:0,y:0,yaw:0,pitch:0,roll:0,spin:0,ysp:0,zoom:1,sx:1,sy:1,gw:1};
var ANG={yaw:1,pitch:1,roll:1,spin:1,ysp:1};
var TH={x:0.63,y:0.63,yaw:4,pitch:4,roll:4,spin:4,ysp:4,zoom:0.02,sx:0.02,sy:0.02,gw:0.05};   // emenda: acima disso entra ponte
function poseAt(clip,t,out){for(var i=0;i<CH.length;i++){var c=CH[i],tr=clip.tr[c];out[c]=tr?tk(tr,t):DEF[c];}return out;}
function GW(a,b,dur){return [[0,1],[a,1],[a+T_BRIDGE,0.55,BRIDGE],[b-T_BRIDGE,0.55],[b,1,BRIDGE],[dur,1]]}
function sqTracks(tr,list){tr.sx=list.map(function(q){return [q[0],q[1]]});tr.sy=list.map(function(q){return [q[0],q[2]]});}

// flutuação contínua: relógio de 4.0 s
var F_YAW =[[0,0],[0.90,0],[1.62,-8.7],[2.49,5.7],[3.46,0],[4,0]];
var F_ROLL=[[0,0],[0.90,0],[1.62,-2.5],[2.49,1.7],[3.46,0],[4,0]];
var F_ZOOM=[[0,1],[1.61,1.067],[3.84,1],[4,1]];
var F_BOB =[[0,0],[2,1],[4,0]];      // 0..1 → translação vertical de +2.5 a -2.5 u; a tampa usa a mesma curva 0.4 s depois
var BOB=2.5, LID_BREATH=2.2, LID_LAG=0.4, LID_MAX=11;

var CL={};
// --- slot 0: estados com os números do Grok ---
CL.look=function(){               // working: olhar ±20° com pausas de 0.58 e 0.60 s
  return {name:'look',dur:2.7,col0:true,col:[1.05,2.12],bl:[0.36,2.5],tr:{
    yaw:  [[0,0],[0.42,-20,SNAP],[1.0,-20],[1.5,20,SNAP],[2.1,20],[2.55,0,SNAP],[2.7,0]],
    x:    [[0,0],[0.42,-4.2,SNAP],[1.0,-4.2],[1.5,4.2,SNAP],[2.1,4.2],[2.55,0,SNAP],[2.7,0]],
    pitch:[[0,0],[0.42,-3,SNAP],[1.0,-3],[1.5,2,SNAP],[2.1,2],[2.55,0,SNAP],[2.7,0]],
    gw:GW(0,2.7,2.7)}};
};
CL.spin=function(){               // working: giro de 360° em yaw em 1.5 s
  return {name:'spin',dur:2.0,col0:true,col:[0.75],tr:{
    ysp:[[0,0],[0.15,0],[1.65,360,SPIN],[2.0,360]],
    gw:GW(0,2.0,2.0)},
    ev:function(t,o){o.eye=t>=1.5?'^':'o';}};
};
CL.done=function(){               // quique de 0.92 s com squash + 5 saltos decrescentes
  var O=0.92,G=1100,hops=[[0.41,11.2],[0.99,11.4],[1.43,8.8],[1.69,5.4],[1.87,3.3]],y=[[0,0]],land=[];
  hops.forEach(function(h){var d=Math.sqrt(2*h[1]/G);y.push([O+h[0]-d,0],[O+h[0],-h[1],QOUT],[O+h[0]+d,0,QIN]);land.push(O+h[0]+d);});
  y.push([3.19,0]);
  var tr={y:y,
    pitch:[[0,0],[0.3,-10],[3.19,-10]],
    roll:[[0,0],[O+0.2,0],[O+0.41,6],[O+0.99,-8],[O+1.43,4],[O+1.69,-2],[O+1.95,0],[3.19,0]],
    gw:[[0,1],[T_BRIDGE,0.55,BRIDGE],[3.19,0.55]]};
  sqTracks(tr,[[0,1,1],[0.24,1.12,0.88],[0.46,0.93,1.09],[0.68,1.04,0.97],[0.92,1,1],
    [O+0.223,1.06,0.95],[O+0.31,0.98,1.08],[O+0.41,1,1.04],[O+0.553,1,1.05],[O+0.60,1.06,0.95],[O+0.70,1.02,0.985],
    [O+0.802,1.06,0.95],[O+0.89,0.98,1.08],[O+0.99,1,1.04],[O+1.134,1,1.05],[O+1.18,1.06,0.95],[O+1.26,1.045,0.96],
    [O+1.345,0.985,1.06],[O+1.43,1,1.03],[O+1.5565,1,1.03],[O+1.574,1.035,0.965],[O+1.63,0.99,1.03],[O+1.69,1,1.02],
    [O+1.79,1.02,0.98],[O+1.87,1,1.01],[O+1.9475,1,1.01],[O+1.99,1.03,0.96],[O+2.27,1,1]]);
  return {name:'done',dur:3.19,col0:true,col:land,tr:tr,ev:function(t,o){o.eye='^';}};
};
CL.idle=function(){return {name:'idle',dur:1.7,col0:true,col:[0.85],tr:{}};};
CL.blocked=function(){            // "não" com a cabeça + recuo
  var yw=[[0,0],[0.39,26],[0.75,-14],[0.87,14],[1.05,-9],[1.30,14],[1.76,0],[2.12,0]];
  return {name:'blocked',dur:2.12,col0:true,col:[1.15],tr:{
    yaw:yw,
    x:yw.map(function(k){return [k[0],-0.19*k[1]]}),
    zoom:[[0,1],[1.15,0.83],[2.12,1]],
    gw:GW(0,2.12,2.12)},
    ev:function(t,o){o.eye=(t>=0.47&&t<1.61)?'c':'o';}};
};
// --- slot 1: fervendo — pressão sobe, a tampa bate e salta ---
CL.boil=function(){
  return {name:'boil',dur:3.8,bl:[3.05],tr:{
    zoom: [[0,1],[0.3,1],[1.5,1.03],[1.75,1,SNAP],[3.8,1]],
    pitch:[[0,0],[0.3,0],[0.7,4],[1.5,4],[1.72,-10,SNAP],[2.3,-10],[2.7,0],[3.8,0]],
    gw:GW(0,3.1,3.8)},
    ev:function(t,o){
      o.eye=t<0.45?'o':t<1.5?'c':t<2.05?'w':t<2.75?'^':'o';
      if(t>=0.4&&t<1.5){var w=(t-0.4)/1.1,ph=Math.floor((t-0.4)/0.16)%2;o.ly=ph?1.2+4.3*w:0;o.lr=(ph?1:-1)*(1+3*w);}
      else if(t>=1.5&&t<1.9){o.ly=11;o.lr=9;}
    }};
};
// --- slot 2: pensando — encolhe com pontinhos orbitando, olha de um lado para o outro ---
CL.think=function(){
  return {name:'think',dur:4.6,bl:[0.72,2.52],tr:{
    yaw:  [[0,0],[0.3,0],[0.75,-20,SNAP],[1.35,-20],[1.9,20,SNAP],[2.55,20],[3.0,-12,SNAP],[3.4,-12],[3.75,0,SNAP],[4.6,0]],
    roll: [[0,0],[0.3,0],[0.75,4,SNAP],[1.35,4],[1.9,-4,SNAP],[2.55,-4],[3.0,2.5,SNAP],[3.4,2.5],[3.75,0,SNAP],[4.6,0]],
    x:    [[0,0],[0.3,0],[0.75,-2.5,SNAP],[1.35,-2.5],[1.9,2.5,SNAP],[2.55,2.5],[3.0,-1.5,SNAP],[3.4,-1.5],[3.75,0,SNAP],[4.6,0]],
    pitch:[[0,0],[0.45,-8],[3.4,-8],[3.75,0],[4.6,0]],
    gw:GW(0,4.15,4.6)},
    ev:function(t,o){o.k=t<3.5?1:0;o.eye=(t>=3.5&&t<4.15)?'^':'o';}};
};
// --- slot 3: agacha, pula, mortal de 360° rígido, pousa com squash, balança ---
CL.flip=function(){
  var tr={
    y:    [[0,0],[0.30,0],[0.70,-54,QOUT],[1.10,0,QIN],[3.6,0]],
    spin: [[0,0],[0.36,0],[1.04,360],[3.6,360]],
    pitch:[[0,0],[0.26,6],[0.36,0],[3.6,0]],
    roll: [[0,0],[1.9,0],[2.2,-10],[2.8,10],[3.25,0],[3.6,0]],
    yaw:  [[0,0],[1.9,0],[2.2,20],[2.8,-20],[3.25,0],[3.6,0]],
    x:    [[0,0],[1.9,0],[2.2,5],[2.8,-5],[3.25,0],[3.6,0]],
    gw:GW(0,3.6,3.6)};
  sqTracks(tr,[[0,1,1],[0.26,1.10,0.90],[0.30,1.10,0.90],[0.36,0.95,1.08],[0.52,1,1],[1.0,1,1],[1.10,0.97,1.05],
    [1.18,1.12,0.88],[1.40,0.93,1.09],[1.62,1.04,0.97],[1.86,1,1],[3.6,1,1]]);
  return {name:'flip',dur:3.6,bl:[2.22],tr:tr,
    ev:function(t,o){
      o.eye=t<0.04?'o':t<0.30?'-':t<1.10?'o':t<1.9?'^':'o';
      if(t>=1.12&&t<1.26){o.ly=9;o.lr=5;}
    }};
};
// --- slot 4: transformações — panela → A → B → panela (chapéu/frigideira, cloche/garrafa) ---
function gesture(tr,name,t0){
  function add(ch,keys){tr[ch]=(tr[ch]||[[0,DEF[ch]]]).concat(keys);}
  if(name==='pan'){
    add('y',[[t0,0],[t0+0.25,-13,QOUT],[t0+0.5,0,QIN],[t0+0.75,-13,QOUT],[t0+1.0,0,QIN]]);
    add('roll',[[t0,0],[t0+0.25,9],[t0+0.5,0],[t0+0.75,-9],[t0+1.0,0]]);
  }else if(name==='hat'){
    add('roll',[[t0,0],[t0+0.28,7],[t0+0.78,-7],[t0+1.1,0]]);
  }else{
    add('roll',[[t0,0],[t0+0.28,-10],[t0+0.78,10],[t0+1.1,0]]);
    add('x',[[t0,0],[t0+0.28,3],[t0+0.78,-3],[t0+1.1,0]]);
  }
}
CL.morph=function(n){
  var pair=[['paper','bolt'],['paper','bolt']][n%2],dir=n%2?-1:1;
  var tr={yaw:[[0,0],[0.3,0],[0.62,18*dir,SNAP],[0.9,18*dir],[1.3,0],[5.4,0]],gw:[[0,1],[0.55,1],[0.9,0.55,BRIDGE],[4.2,0.55],[4.55,1,BRIDGE],[5.4,1]]};
  gesture(tr,pair[0],1.2);gesture(tr,pair[1],2.75);
  return {name:'morph',dur:5.4,bl:[0.58,4.95],tr:tr,
    ev:function(t,o){o.m=(t>=0.9&&t<3.9)?1:0;o.shape=t<2.4?pair[0]:pair[1];o.pop=0.055;o.al=(t>=1.2&&t<2.25)?1:0;o.eye=(t>=3.9&&t<4.5)?'^':'o';}};
};
// --- slot 5: loading — a panela vira um ponto; volta par: "..." ; volta ímpar: anel ---
CL.load=function(n){
  var mode=n%2;
  return {name:'load',dur:4.0,bl:[0.48],tr:{
    yaw:[[0,0],[0.2,0],[0.5,-16,SNAP],[0.8,-16],[1.2,0],[4,0]],
    gw:[[0,1],[0.45,1],[0.8,0.55,BRIDGE],[3.3,0.55],[3.65,1,BRIDGE],[4,1]]},
    ev:function(t,o){
      o.m=(t>=0.8&&t<3.0)?1:0;o.shape='dot';
      var on=(t>=1.05&&t<(mode===0?2.75:2.45))?1:0;
      if(mode===0)o.e3=on;else o.rg=on;
      o.gt=t-1.05;
      o.eye=(t>=3.0&&t<3.6)?'^':'o';
    }};
};

CL.hole=function(){          // nino: melts into a hole, peeks out from inside, pops back up
  var tr={
    y:  [[0,0],[0.24,-5],[0.5,0],[3.36,0],[3.72,-30,QOUT],[4.08,0,QIN],[5.4,0]],
    yaw:[[0,0],[1.35,0],[1.75,-26,SNAP],[2.15,-26],[2.65,26,SNAP],[3.0,26],[3.3,0],[5.4,0]],
    gw:GW(0,5.0,5.4)};
  sqTracks(tr,[[0,1,1],[0.24,0.95,1.08],[0.46,1.06,0.94],[0.62,1,1],[3.3,1,1],[3.44,0.95,1.08],[3.72,1,1],[4.0,0.98,1.04],[4.14,1.10,0.90],[4.34,0.95,1.07],[4.56,1.03,0.98],[4.8,1,1],[5.4,1,1]]);
  return {name:'hole',dur:5.4,bl:[2.4,4.9],tr:tr,ev:function(t,o){o.m=(t>=0.28&&t<3.3)?1:0;o.shape='hole';o.al=(t>=1.0&&t<3.05)?1:0;o.eye=(t>=3.3&&t<4.7)?'w':'o';o.lr=(t>3.72&&t<4.1)?10:0;}};
};
CL.quiet=function(){         // slow news day: settles, naps, one look up, back to sleep
  var tr={pitch:[[0,0],[0.8,5],[3.3,5],[3.6,-2],[4.3,-2],[4.8,5],[6.6,5],[7.2,0]],roll:[[0,0],[0.9,-3],[3.3,-3],[3.7,1],[4.3,1],[4.9,-3],[6.6,-3],[7.2,0]],yaw:[[0,0],[3.3,0],[3.6,-14],[4.2,-14],[4.7,0],[7.2,0]],gw:GW(0,6.8,7.2)};
  sqTracks(tr,[[0,1,1],[0.9,1.035,0.965],[1.9,1.02,0.98],[2.9,1.035,0.965],[3.6,1,1],[4.2,1,1],[5.0,1.035,0.965],[5.9,1.02,0.98],[6.5,1.035,0.965],[7.2,1,1]]);
  return {name:'quiet',dur:7.2,bl:[3.95],tr:tr,ev:function(t,o){o.eye=(t>=0.35&&t<3.3)||(t>=4.45&&t<6.6)?'-':'o';}};
};
var UNUSED_SLOTS=[
  {color:true,off:0.0,order:['look','spin','done','idle','blocked','idle']},
  {off:0.5,order:['boil']},
  {off:1.3,order:['think']},
  {off:0.2,order:['flip']},
  {off:0.4,order:['morph']},
  {off:1.6,order:['load']}
];

var SLOTS=[],ALL=['idle','load','spin','flip','think','done','blocked','boil','quiet','hole','morph'];SLOTS.push({st:'marks',kind:'big',off:0,order:ALL},{st:'marks',kind:'chat',off:0,order:ALL});
/* ---------- DOM ---------- */
function el(n,a,parent){var e=document.createElementNS(NS,n);for(var k in a)e.setAttribute(k,a[k]);if(parent)parent.appendChild(e);return e;}
function hex(c){return [parseInt(c.substr(1,2),16),parseInt(c.substr(3,2),16),parseInt(c.substr(5,2),16)]}
var PAL=PALETTE.map(hex);
var row=document.getElementById('row');
SLOTS.forEach(function(s,si){s.eyeInk='#fff';
  var svg=el('svg',{viewBox:s.kind==='big'?'-80 -106 160 172':'-60 -60 120 120'},document.getElementById(s.kind+'-'+s.st));if(s.kind==='word'){svg.setAttribute('x',1600-62*6.05);svg.setAttribute('y',452-58.5*6.05);svg.setAttribute('width',726);svg.setAttribute('height',726);svg.setAttribute('overflow','visible');}else if(s.kind==='chat'){svg.setAttribute('width',30);svg.setAttribute('height',30);svg.setAttribute('overflow','visible');}
  var ink=s.color?PALETTE[0]:INK;
  s.svg=svg;
  s.clipEl=el('path',{},el('clipPath',{id:'cp'+si},el('defs',{},svg)));
  s.root=el('g',{fill:ink,stroke:'none'},svg);
  s.extra=el('g',{},s.root);
  s.orb=[];for(var i=0;i<8;i++)s.orb.push(el('circle',{r:0},s.extra));
  s.side=[el('circle',{r:0},s.extra),el('circle',{r:0},s.extra)];
  s.ring=el('path',{fill:'none',stroke:ink,'stroke-linecap':'round','stroke-linejoin':'round',d:''},s.extra);
  s.ch=el('g',{},s.root);
  s.artGroup=el('g',{},s.ch);s.art=[];
  s.body=el('path',{},s.ch);
  s.lid=el('path',{},s.ch);
  var ec='#fff',eg=el('g',{'clip-path':'url(#cp'+si+')'},s.ch);
  s.eyes=[-1,1].map(function(sgn){return {sgn:sgn,w:STY[s.st].ball?el('ellipse',{fill:ec},eg):null,q:STY[s.st].ball?el('circle',{fill:'currentColor'},eg):null,h:STY[s.st].ball?el('circle',{fill:ec},eg):null,p:el('path',{fill:'none',stroke:ec,'stroke-width':W,'stroke-linecap':'round','stroke-linejoin':'round'},eg)};});
  if(STY[s.st].one)s.eyes[1].off=true;

  // estado
  s.i=si;s.rng=rng32(977+si*7919);s.n=0;s.now=0;
  s.seq=function(n){return CL[s.order[n%s.order.length]](Math.floor(n/s.order.length));};
  s.clip=s.seq(0);s.ct=s.off;s.cp=s.off;s.br=null;
  s.pose=poseAt(s.clip,s.ct,{});
  s.tg={};targets(s);
  var o=s.tg;
  s.sp={};['m','sw','ly','lr','k','e3','rg','al'].forEach(function(k){s.sp[k]={x:o[k]||0,v:0,t:o[k]||0};});
  s.sp.sw.x=s.sp.sw.t=1;
  s.shName=o.shape||'pot';s.shTo=SH[s.shName];s.shFrom=s.shTo;
  s.fT=s.bT=s.rng()*4;
  s.gx=0;s.gy=0;
  s.auto={x:0,y:0,next:0.4+1.2*s.rng(),away:false,side:s.rng()<0.5?-1:1};
  s.eye={st:s.st,want:o.eye,name:o.eye,vr:'L',cur:shapeOf(o.eye,'L',s.st),from:shapeOf(o.eye,'L',s.st),to:shapeOf(o.eye,'L',s.st),t:T_EXPR,bt:-1,lid:0,pend:false,
         next:0.6+1.6*s.rng(),last:-9,align:-1,dbl:false};
  s.ci=0;s.cf=PAL[0];s.cc=PAL[0];s.cq=T_EXPR;
  s.dbg={};
});
function targets(s){
  var o=s.tg;o.eye='o';o.m=0;o.shape=null;o.pop=0;o.ly=0;o.lr=0;o.k=0;o.e3=0;o.rg=0;o.gt=0;o.al=0;
  if(s.clip.ev)s.clip.ev(s.ct,o);
}

/* ---------- ponteiro: os olhos seguem o cursor enquanto ele está sobre a página ---------- */
var ptr={on:false,x:0,y:0};
function rects(){SLOTS.forEach(function(s){var r=s.svg.getBoundingClientRect();s.rc={cx:r.left+r.width/2,cy:r.top+r.height/2,w:r.width||132};});}
rects();
window.addEventListener('resize',rects);
window.addEventListener('pointermove',function(e){ptr.on=true;ptr.x=e.clientX;ptr.y=e.clientY;});
window.addEventListener('pointerdown',function(e){ptr.on=true;ptr.x=e.clientX;ptr.y=e.clientY;});
function ptrOff(){ptr.on=false;}
document.documentElement.addEventListener('pointerleave',ptrOff);
document.addEventListener('mouseleave',ptrOff);
window.addEventListener('blur',ptrOff);
window.addEventListener('pointerup',function(e){if(e.pointerType==='touch')ptrOff();});
window.addEventListener('pointercancel',ptrOff);

/* ---------- troca de estado: sempre parte da pose atual ---------- */
function play(s,clip,carry){
  var to=poseAt(clip,0,{}),need=false;
  for(var i=0;i<CH.length;i++){var c=CH[i],d=to[c]-s.pose[c];
    if(ANG[c])d-=360*Math.round(d/360);            // rotação pelo caminho curto
    if(Math.abs(d)>TH[c])need=true;
    to[c]=s.pose[c]+d;}
  s.clip=clip;s.ct=need?0:(carry||0);s.cp=-1;
  s.br=need?{t:carry||0,from:poseAt({tr:{}},0,{}),to:to}:null;
  if(need)for(i=0;i<CH.length;i++)s.br.from[CH[i]]=s.pose[CH[i]];
  if(clip.col0)nextColor(s);
}
function nextColor(s){if(!s.color)return;s.cf=s.cc;s.ci=(s.ci+1)%PAL.length;s.cq=0;}
function advance(s,dt){
  var guard=0;
  if(s.br){
    s.br.t+=dt;
    if(s.br.t<T_BRIDGE){var k=bez(s.br.t/T_BRIDGE,BRIDGE),b=s.br;for(var i=0;i<CH.length;i++){var c=CH[i];s.pose[c]=b.from[c]+(b.to[c]-b.from[c])*k;}return;}
    s.ct=s.br.t-T_BRIDGE;s.br=null;
  }else s.ct+=dt;
  while(s.ct>=s.clip.dur&&guard++<4){
    var carry=s.ct-s.clip.dur;s.n++;
    play(s,s.seq(s.n),carry);
    if(s.br){advance(s,0);return;}
  }
  poseAt(s.clip,s.ct,s.pose);
}
function setShape(s,name){
  s.previousShape=s.shName;
  if(s.sp.m.x<0.02){s.shTo=SH[name];s.shFrom=s.shTo;s.sp.sw.x=1;s.sp.sw.v=0;}
  else{var w=ease3(clamp(s.sp.sw.x)),A=s.shFrom,B=s.shTo,f={body:new Array(N),lid:new Array(N)};
    for(var i=0;i<N;i++){f.body[i]=[lerp(A.body[i][0],B.body[i][0],w),lerp(A.body[i][1],B.body[i][1],w)];f.lid[i]=[lerp(A.lid[i][0],B.lid[i][0],w),lerp(A.lid[i][1],B.lid[i][1],w)];}
    s.shFrom=f;s.shTo=SH[name];s.sp.sw.x=0;s.sp.sw.v=0;}
  s.shName=name;
}

/* ---------- olhos: expressão (0.28 s) e piscada (0.26 s) ---------- */
function startMorph(e){
  var to=e.want,leave=e.name,from=e.cur.slice(),vr=e.vr;
  if(isOW(to)){if(!isOW(leave))vr=KIND[leave]||'L';}
  else if(KIND[to]&&isOW(leave)&&e.t>=T_EXPR&&vr!==KIND[to]){vr=KIND[to];from=shapeOf(leave,vr,e.st);}   // troca de parametrização: mesmo desenho
  e.vr=vr;e.from=from;e.to=shapeOf(to,vr,e.st);e.name=to;e.t=0;e.pend=false;
}
function blinkOk(s){var e=s.eye;return e.bt<0&&e.t>=T_EXPR&&!e.pend&&s.now-(e.changed||0)>=0.5&&BLINKABLE[e.name]&&s.sp.m.x<0.02;}
function startBlink(s){
  var e=s.eye;e.bt=0;e.lid=0;e.last=s.now;
  if(!e.dbl&&s.rng()<0.10){e.dbl=true;e.next=s.now+0.30;}           // piscada dupla
  else{e.dbl=false;e.next=s.now+1.5+1.7*Math.pow(s.rng(),2);}        // 1.5 a 3.2 s, média ~2.1 s
}
function eyeStep(s,dt){
  var e=s.eye,want=s.tg.eye;
  if(want!==e.want){e.changed=s.now;e.next=s.now+1.5+1.7*s.rng();e.want=want;if(e.bt>=0)e.pend=true;else startMorph(e);}
  if(e.align>=0&&s.now>=e.align){e.align=-1;if(blinkOk(s)&&s.now-e.last>=1.5)startBlink(s);}
  else if(s.now>=e.next){if(blinkOk(s))startBlink(s);else if(e.dbl){e.dbl=false;e.next=e.last+1.5+1.7*Math.pow(s.rng(),2);}else e.next=s.now+0.2;}
  if(e.bt>=0){
    e.bt+=dt;
    if(e.bt>=T_BLINK){e.bt=-1;e.lid=0;if(e.pend)startMorph(e);}
    else e.lid=e.bt<T_CLOSE?bez(e.bt/T_CLOSE,INOUT):1-bez((e.bt-T_CLOSE)/(T_BLINK-T_CLOSE),INOUT);
  }else if(e.t<T_EXPR){
    e.t=Math.min(T_EXPR,e.t+dt);
    var k=bez(e.t/T_EXPR,EXPR);
    for(var i=0;i<12;i++)e.cur[i]=e.from[i]+(e.to[i]-e.from[i])*k;
  }
}
// olhar autônomo (sem cursor): olhadas de lado com pausa, depois volta ao centro
function autoLook(s,idleW){
  var a=s.auto;
  if(s.now<a.next)return;
  if(!a.away){a.side=s.rng()<0.75?-a.side:a.side;a.x=a.side*(0.55+0.22*s.rng());a.y=-0.2+0.7*s.rng();a.next=s.now+0.45+0.45*s.rng();a.away=true;}
  else{a.x=-0.12+0.24*s.rng();a.y=-0.1+0.3*s.rng();a.next=s.now+1.3+1.3*s.rng();a.away=false;}
  if(idleW>0.5)s.eye.align=s.now+0.2;       // pisca no fim do giro de cabeça
}

/* ---------- um passo de simulação ---------- */
function step(s,dt){
  s.now+=dt;
  var cp=s.cp;
  advance(s,dt);
  targets(s);
  var o=s.tg,cl=s.clip,i;
  if(!s.br){
    if(cl.bl)for(i=0;i<cl.bl.length;i++)if(cl.bl[i]>cp&&cl.bl[i]<=s.ct)s.eye.align=s.now;
    if(cl.col)for(i=0;i<cl.col.length;i++)if(cl.col[i]>cp&&cl.col[i]<=s.ct)nextColor(s);
    s.cp=s.ct;
  }
  if(o.shape&&o.shape!==s.shName)setShape(s,o.shape);
  var sp=s.sp;
  sp.m.t=o.m;sp.ly.t=o.ly;sp.lr.t=o.lr;sp.k.t=o.k;sp.e3.t=o.e3;sp.rg.t=o.rg;sp.sw.t=1;
  springStep(sp.m,W_MORPH,dt);springStep(sp.ly,W_MORPH,dt);springStep(sp.lr,W_MORPH,dt);
  springStep(sp.k,W_MORPH,dt);springStep(sp.e3,W_MORPH,dt);springStep(sp.rg,W_MORPH,dt);
  springStep(sp.sw,W_SWAP,dt);sp.al.t=o.al;springStep(sp.al,W_MORPH,dt);
  var m=clamp(sp.m.x);
  s.fT+=dt*(1-m);s.bT+=dt;            // o gesto de fundo roda a (1 - m); a flutuação vertical nunca para
  var idleW=clamp((s.pose.gw-0.55)/0.45),tx,ty;
  autoLook(s,idleW);
  if(ptr.on){tx=clampA((ptr.x-s.rc.cx)/(2*s.rc.w),1);ty=clampA(-(ptr.y-s.rc.cy)/(2*s.rc.w),1);}
  else{tx=s.auto.x*idleW;ty=s.auto.y*idleW;}
  s.gx=gazeStep(s.gx,tx,dt);s.gy=gazeStep(s.gy,ty,dt);
  eyeStep(s,dt);
  if(s.color&&s.cq<T_EXPR){s.cq=Math.min(T_EXPR,s.cq+dt);var ck=bez(s.cq/T_EXPR,EXPR),cb=PAL[s.ci];
    s.cc=[lerp(s.cf[0],cb[0],ck),lerp(s.cf[1],cb[1],ck),lerp(s.cf[2],cb[2],ck)];}
}

/* ---------- desenho ---------- */
function f1(x){return (Math.round(x*10)/10)}
var SIN26=Math.sin(YAW_MAX*RAD),SIN10=Math.sin(PITCH_MAX*RAD);
function draw(s){
  var p=s.pose,sp=s.sp,o=s.tg,i;
  var m=clamp(sp.m.x),up=1-m,gw=p.gw,idleW=clamp((gw-0.55)/0.45),gmag=Math.min(1,Math.abs(s.gx));
  var ft=s.fT%4,bt=s.bT%4,b01=tk(F_BOB,bt),l01=tk(F_BOB,(s.bT+4-LID_LAG)%4),k=clamp(sp.k.x);
  // pose composta: clipe + olhar + flutuação
  var yaw=clampA(p.yaw+gw*YAW_MAX*s.gx+tk(F_YAW,ft)*idleW*(1-gmag),YAW_MAX)*up;
  var pitch=clampA(p.pitch-gw*PITCH_MAX*s.gy,PITCH_MAX)*up;
  var roll=p.roll+tk(F_ROLL,ft)*idleW*(1-gmag)*up;
  var X=p.x+gw*GAZE_X*s.gx*up, Y=p.y+BOB*(1-2*b01)-gw*GAZE_Y*s.gy*up-2*k;
  var pop=o.pop*(Math.sin(Math.PI*m)+Math.sin(Math.PI*clamp(sp.sw.x)));          // um único inchaço por transformação, sem segunda oscilação
  var S=p.zoom*(1+(tk(F_ZOOM,bt)-1)*up)*(1+pop)*(1-0.35*k);
  var psi=(yaw+p.ysp)*RAD,th=pitch*RAD;
  var G=STY[s.st],cfg=[G.cx,G.cy,G.g,G.W,0];
  var sx=p.sx,sy=p.sy,wm=ease3(Math.min(1,m/0.62)),wsw=ease3(clamp(sp.sw.x));
  var q=Math.sin(yaw*RAD)/SIN26;
  var lidDy=-Math.max(0,sp.ly.x)-LID_BREATH*l01*up;
  var hk=1,db='',dbe=[];
  var e3=clamp(sp.e3.x),rgw=clamp(sp.rg.x),ringOn=rgw>0.015&&m>.5,env=[0,0,0];
  if(e3>0.001)for(i=0;i<3;i++){var ph=(o.gt/1.4-i*.18)%1;if(ph<0)ph+=1;if(ph>.5)ph-=1;env[i]=Math.exp(-ph*ph/.045)*e3;}
  var base=PEEK,dest=GOAL[s.shName]||PEEK,prev=GOAL[s.previousShape]||dest;
  var isDot=s.shName==='dot';
  var max=Math.max(base.length,dest.length,prev.length);
  var dep=DEPTH,cs=Math.cos(psi),sn=Math.sin(psi);
  for(var j=0;j<max;j++){
    var part=base[j],b=dest[j],a=prev[j],path=s.art[j];
    if(!path){path=el('path',{},s.artGroup);s.art.push(path);}
    var white=part&&part.white, pd='',partVis=1,dd=part?dep.parts[j]:null;
    // slab parts are extruded: front face to back face in layers (one flat color = solid volume)
    var layers=dd&&dd[0]==='slab'&&!white&&Math.abs(sn)>0.02?Math.max(2,Math.ceil(2*dd[2]*Math.abs(sn)/.5)+1):1;
    for(var L=0;L<layers;L++){
    var zl=layers>1?-1+2*L/(layers-1):(dd&&dd[0]==='slab'&&white?1:0);
    for(i=0;i<N;i++){
      var v=part?part.points[i]:[0,14],v1=a?a.points[i]:[0,14],v2=b?b.points[i]:[0,14];
      var tx=isDot?DOT_R*Math.cos(-Math.PI/2+TAU*i/N):lerp(v1[0],v2[0],wsw);
      var ty=isDot?DOT_Y+DOT_R*Math.sin(-Math.PI/2+TAU*i/N):lerp(v1[1],v2[1],wsw);
      var xx=v[0],yy=v[1];
      var rh=j===1?bodyN(xx,yy)-1:0;
      if(j===1){var tw=clamp(rh/.2),ta=(sp.lr.x*1.3+(p.roll+q*3)*-0.5)*RAD*tw*tw*(3-2*tw),ex=xx+22,ey=yy-24;xx=-22+ex*Math.cos(ta)-ey*Math.sin(ta);yy=24+ex*Math.sin(ta)+ey*Math.cos(ta);}
      if(part){var pj=proj3(xx,yy,part,dd,dep.pivot,cs,sn,zl);xx=pj[0];yy=pj[1];partVis=pj[2];}
      if(j===1){var nb=bodyN(xx,yy),cap=1+(rh>0?2.2*rh:rh);if(nb>cap){xx=2+(xx-2)*cap/nb;yy=-1.5+(yy+1.5)*cap/nb;}}   // the tail's root never lifts off the body
      xx=lerp(xx,tx,wm);yy=lerp(yy,ty,wm);
      xx*=sx;yy=GROUND+(yy-GROUND)*sy;
      if(isDot&&e3>.001){var gs=lerp(1,.84+.22*env[1],e3);xx*=gs;yy=DOT_Y+(yy-DOT_Y)*gs-3.3*env[1];}
      pd+=(i?'L':'M')+f2(xx)+' '+f2(yy);
    }
    pd+='Z';
    }
    if(white&&dd&&dd[0]==='slab'&&cs<0.05)partVis=0;
    path.setAttribute('d',pd);
    var soft=isDot||s.shName==='hole'?0:5*wm;path.setAttribute('stroke',layers>1||soft>.05?'currentColor':'none');path.setAttribute('stroke-width',Math.max(layers>1?.12:0,soft).toFixed(2));path.setAttribute('stroke-linejoin','round');
    path.setAttribute('fill',white?'white':'currentColor');
    path.setAttribute('opacity',ringOn?0:(white?1-wm:1)*partVis);
    if(!white)db+=pd;
  }
  for(j=max;j<s.art.length;j++)s.art[j].setAttribute('d','');
  s.clipEl.setAttribute('d',db);
  s.ch.setAttribute('transform','translate('+f2(X)+','+f2(Y+PY)+') rotate('+f2(p.spin-roll)+') scale('+S.toFixed(4)+') translate(0,'+(-PY)+')');
  s.extra.setAttribute('transform','translate('+f2(X)+','+f2(Y)+')');
  var E=s.eye,c=E.cur,BL=[0,0,0,0,0,0,0,0];
  var close=clamp(m/.45),eyeScale=cfg[3]/11,al=clamp(sp.al.x)*(m>.6?1:0),ink=G.page?(s.page||'#fff'):s.eyeInk;
  var eyeRadius=39.7,A1=Math.asin(cfg[2]/eyeRadius),eyeLid=Math.max(E.lid,close);
  for(i=0;i<2;i++){
    var eye=s.eyes[i],g=eye.sgn,aa=G.one?0:g*(A1+c[9]*eyeScale/eyeRadius);
    var pr={x:cfg[0]+eyeRadius*(Math.sin(aa)*Math.cos(psi)+Math.cos(aa)*Math.cos(th)*Math.sin(psi))*(G.one&&!p.ysp?.72:1),
      y:cfg[1]+eyeRadius*Math.cos(aa)*Math.sin(th),sx:Math.cos(aa+psi)/Math.cos(aa),sy:Math.cos(th),rot:Math.atan(Math.tan(th)*Math.sin(psi))/RAD};
    var vis=Math.cos(aa+psi)>=.05&&m<.45&&!ringOn&&!eye.off,sw=c[10],cc=c,by=1,sz=c[8]*eyeScale;
    if(eyeLid>.02){
      if(G.dot)by=lerp(1,.16,eyeLid);
      else{var h=lerp(24,.42*11,eyeLid),hl;
        if(h>=11){hl=(h-11)/2;BL[0]=BL[2]=BL[4]=BL[6]=0;BL[1]=-hl;BL[3]=-hl/3;BL[5]=hl/3;BL[7]=hl;}
        else{hl=(11-h)/2;BL[1]=BL[3]=BL[5]=BL[7]=0;BL[0]=-hl;BL[2]=-hl/3;BL[4]=hl/3;BL[6]=hl;sw=h;}cc=BL;}
    }
    var line=c[11];
    if(al>.01&&!eye.off){vis=true;by=1;                 // seen inside the hole, or as the two headlines of the page
      if(s.shName==='hole'){cc=shapeOf('o','L',s.st);sw=cc[10];line=0;var a2=p.yaw*RAD+aa*1.1;pr={x:2+36*Math.sin(a2)*(G.one?1:1.05),y:41,sx:Math.max(.3,Math.cos(a2)),sy:1,rot:0};sz=eyeScale*(G.one?.42:.56)*al;if(E.lid>0)by=1-.8*E.lid;}
      else{line=1;var lw=(g<0?17:11)*al;cc=[-lw,0,-lw/3,0,lw/3,0,lw,0];sw=8*Math.min(1,al*1.5);sz=1;pr={x:g<0?1:-5,y:g<0?-10:6,sx:1,sy:1,rot:0};if(al<.05)vis=false;}
    }
    var tf='translate('+f2(pr.x*sx)+','+f2(GROUND+(pr.y-GROUND)*sy)+') rotate('+f2(pr.rot)+') scale('+(pr.sx*sz).toFixed(4)+','+(pr.sy*sz*by).toFixed(4)+')',V=vis?'visible':'hidden';
    if(eye.w){var op=1-clamp(line/.55),ks=clamp((line-.3)/.5),bs=11/9,pq=op>.3?clamp((op-.3)/.45):0,px=Math.sin(psi)*7.5,py=Math.sin(th)*20;
      [eye.w,eye.q,eye.h].forEach(function(n){n.setAttribute('visibility',vis&&op>.02?'visible':'hidden');n.setAttribute('transform',tf);});
      eye.w.setAttribute('rx',f2(13*bs*lerp(.75,1,op)));eye.w.setAttribute('ry',f2(14.6*bs*op));eye.q.setAttribute('r',f2(8.8*bs*pq));eye.q.setAttribute('cx',f2(px));eye.q.setAttribute('cy',f2(py));
      eye.h.setAttribute('r',f2(3*bs*pq));eye.h.setAttribute('cx',f2(px+4));eye.h.setAttribute('cy',f2(py-4.6));sw*=ks;if(ks<.02)V='hidden';}
    eye.p.setAttribute('visibility',V);eye.p.setAttribute('stroke',ink);
    eye.p.setAttribute('d',spinePath(G.one?1:g,cc));eye.p.setAttribute('stroke-width',f2(sw));eye.p.setAttribute('transform',tf);
    dbe.push({x:pr.x,y:pr.y,fx:pr.sx,fy:pr.sy,es:c[8],rot:pr.rot,sw:sw*eyeScale,vis:vis});
  }
  // extras: órbita (pensando), pontinhos e anel (loading)
  var oa=TAU*s.ct/1.4;
  for(i=0;i<8;i++){var c8=s.orb[i];
    if(k>0.004){var ang=-Math.PI/2+TAU*i/8,big=Math.pow(Math.max(0,Math.cos(ang-oa)),5),orr=54*(0.82+0.18*k);
      c8.setAttribute('cx',f1(orr*Math.cos(ang)));c8.setAttribute('cy',f1(PY-2+orr*Math.sin(ang)));c8.setAttribute('r',f2((2.7+4.6*big)*k));}
    else c8.setAttribute('r',0);}
  for(i=0;i<2;i++){var cs=s.side[i],j=i*2;
    if(e3>0.001&&!ringOn){cs.setAttribute('cx',f2((i?1:-1)*DOT_GAP*e3));cs.setAttribute('cy',f2(DOT_Y-3.3*env[j]));
      cs.setAttribute('r',f2(DOT_R*lerp(1,0.84+0.22*env[j],e3)));cs.setAttribute('fill-opacity',lerp(1,0.5+0.5*env[j],ease3(clamp((e3-0.6)/0.4))).toFixed(3));}
    else cs.setAttribute('r',0);}
  if(ringOn){var a0=TAU*o.gt/0.78-Math.PI/2,span=TAU*(0.66+0.14*Math.sin(TAU*o.gt/1.56))*rgw,RR=13*rgw,dstr='';
    for(i=0;i<=48;i++){var aa=a0+span*i/48;dstr+=(i?'L':'M')+(RR*Math.cos(aa)).toFixed(2)+' '+(DOT_Y+RR*Math.sin(aa)).toFixed(2);}
    s.ring.setAttribute('d',dstr);s.ring.setAttribute('stroke-width',lerp(2*DOT_R,7.6,rgw).toFixed(2));}
  else s.ring.setAttribute('d','');
  if(s.color)s.root.setAttribute('fill','rgb('+Math.round(s.cc[0])+','+Math.round(s.cc[1])+','+Math.round(s.cc[2])+')');
  // medição (sem efeito visual)
  var d=s.dbg;d.t=s.now;d.clip=s.clip.name;d.ct=s.ct;d.bridge=s.br?s.br.t:-1;d.x=X;d.y=Y;d.yaw=yaw;d.ysp=p.ysp;d.pitch=pitch;d.roll=roll;d.spin=p.spin;
  d.scale=S;d.sx=sx;d.sy=sy;d.m=m;d.wm=wm;d.sw=sp.sw.x;d.k=k;d.expr=E.name;d.morph=E.t<T_EXPR;d.lid=E.lid;d.blink=E.bt;d.eyes=dbe;
  d.gap=4-lidDy;d.handle=15*hk;d.gx=s.gx;d.gy=s.gy;d.gw=gw;d.py=p.y;d.pzoom=p.zoom;d.ly=sp.ly.x;d.lr=sp.lr.x;
}

function tick(dt){
  dt=Math.min(Math.max(dt,0),0.1);
  for(var i=0;i<SLOTS.length;i++){step(SLOTS[i],dt);draw(SLOTS[i]);}
}

var paused=false,DEPTH={pivot:2,parts:[['rev'],['slab',0,5]]};
function proj3(x,y,part,d,pv,cs,sn,zl){
  var cx=part.cx-pv,lx=x-part.cx,ly=y-part.cy,cz=d[1]||0,psi=Math.atan2(sn,cs),X0=pv+cx*cs+cz*sn;
  if(d[0]==='rev')return [X0+lx,y,1];
  if(d[0]==='surf'){var R=d[2],a=Math.asin(Math.max(-1,Math.min(1,cx/R))),c=Math.cos(a+psi);
    return [pv+R*Math.sin(a+psi)+lx*Math.max(0,c),y,c>0.05?1:0];}
  if(d[0]==='cyl'){var an=d[2]*RAD,ax=Math.sin(an),ay=-Math.cos(an),t=lx*ax+ly*ay,u=lx*Math.cos(an)+ly*Math.sin(an);
    var px=ax*cs,py=ay,nl=Math.hypot(px,py)||1;            // axis foreshortens, radius stays: a cylinder
    return [X0+t*px+u*(-py/nl),part.cy+t*py+u*(px/nl),1];}
  return [X0+lx*cs+zl*d[2]*sn,y,1];
}
function mesh(d){var pts=sample(d),k,area=0;for(k=0;k<N;k++){var q=pts[(k+1)%N];area+=pts[k][0]*q[1]-q[0]*pts[k][1];}if(area<0)pts.reverse();
  var f=0;for(k=1;k<N;k++)if(pts[k][1]<pts[f][1])f=k;pts=pts.slice(f).concat(pts.slice(0,f));var cx=0,cy=0;pts.forEach(function(p){cx+=p[0]/N;cy+=p[1]/N;});return {points:pts,cx:cx,cy:cy};}
function blob(cx,cy,rx,ry,n){var d='';for(var i=0;i<240;i++){var a=TAU*i/240,c=Math.cos(a),s=Math.sin(a);d+=(i?'L':'M')+(cx+rx*Math.sign(c)*Math.pow(Math.abs(c),2/n)).toFixed(3)+' '+(cy+ry*Math.sign(s)*Math.pow(Math.abs(s),2/n)).toFixed(3);}return d+'Z';}
function bodyN(x,y){return Math.pow(Math.pow(Math.abs(x-2)/43,2.18)+Math.pow(Math.abs(y+1.5)/42.5,2.18),1/2.18);}   // 1 = on the body's edge
function goal(d,x,y){return [mesh(d),mesh(blob(x,y,3,3,2))];}
var PEEK=[mesh(blob(2,-1.5,43,42.5,2.18)),mesh('M-28 -6L-40.6 1C-40.3 11 -35.4 19 -35.7 29C-35.9 34 -37.4 38 -38.2 40.6C-39.4 44.6 -36.9 47 -33 46C-25.5 44 -15 41.1 0 40.95L6 20Z')];
var GOAL={hole:goal(blob(2,41,46,9.5,2),2,41),paper:goal('M-25 -40L15 -40L33 -22L33 42Q33 46 29 46L-25 46Q-29 46 -29 42L-29 -36Q-29 -40 -25 -40Z',2,20),bolt:goal('M14 -48L-27 6L-3 6L-12 48L32 -12L8 -12L20 -48Z',2,0)};
var last=null,api={slots:SLOTS,tick:tick,manual:false,ptr:ptr,clips:CL,bez:bez,springStep:springStep,gazeStep:gazeStep,eyeOnPot:eyeOnPot,
  play:function(i,name,n){play(SLOTS[i],CL[name](n||0),0);}};
window.__panela=api;

var reduced=matchMedia('(prefers-reduced-motion: reduce)'),PAGES=[['Flare','#FF4A1C'],['Yolk','#FFD23F'],['Newsprint','#F3EEF1'],['Cobalt','#2A35F0']],INKK='#1A0F0C',shown='';
var CLIPS=[['all','Play all','Runs every movement in turn.'],['idle','Reading','Breathes, looks around and blinks. Move your pointer and it follows.'],['look','Looking','Looks left, then right, with a pause on each side.'],['load','Writing','Shrinks into the typing dots, then comes back. Every other time it is a loading ring.'],['spin','Checking','Turns all the way around, with the tail passing behind.'],['flip','Extra!','Something big happened: crouches, jumps, somersaults.'],['done','You called it','You guessed right: bounces and celebrates.'],['blocked','Not true','A fact-check came back false: shakes its head.'],['boil','Breaking','Pressure builds, then it bursts.'],['quiet','Quiet day','Slow news day: settles down and naps, with one look up.'],['think','Thinking','Shrinks a little while dots circle around it.'],['morph','Changing shape','Turns into a news page, then a lightning bolt.'],['hole','Through the hole','New, only for nino: becomes a hole, peeks out, pops back up.']];
function setClip(name){SLOTS.forEach(function(s){if(s.kind==='word')return;s.order=name==='all'?ALL:[name];s.n=0;play(s,s.seq(0),0);var to=poseAt(s.clip,0,{});CH.forEach(function(c){if(ANG[c])to[c]=s.pose[c]+(to[c]-s.pose[c])-360*Math.round((to[c]-s.pose[c])/360);});s.br={t:0,from:Object.assign({},s.pose),to:to};s.ct=0;});
  mode=name;document.querySelectorAll('[data-clip]').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.clip===name);});shown='';label();if(reduced.matches){run=booted&&name!=='all'?CL[name](0).dur:0;if(!run)rest();}}
// reduced motion: one run when asked, then a calm, front-facing pose
function rest(){SLOTS.forEach(function(s){s.clip=CL.idle(0);s.ct=0;s.cp=-1;s.br=null;s.pose=poseAt(s.clip,0,{});s.auto.x=s.auto.y=s.gx=s.gy=0;s.auto.next=s.now+9;s.fT=s.bT=0;targets(s);Object.keys(s.sp).forEach(function(k){s.sp[k].v=0;});s.sp.m.x=s.tg.m;s.sp.ly.x=s.tg.ly;s.sp.lr.x=s.tg.lr;s.sp.k.x=s.tg.k;s.sp.e3.x=s.tg.e3;s.sp.rg.x=s.tg.rg;s.sp.al.x=s.tg.al;s.sp.sw.x=1;var e=s.eye;e.want=s.tg.eye;e.align=-1;e.dbl=e.pend=false;e.next=s.now+9;e.bt=-1;e.lid=0;startMorph(e);e.t=T_EXPR;for(var i=0;i<12;i++)e.cur[i]=e.to[i];draw(s);});}
var mode='all',run=0,booted=false;
function label(){var n=SLOTS[0].clip.name;if(n===shown)return;shown=n;var c=CLIPS.find(function(v){return v[0]===n;});document.getElementById('say').innerHTML='<b>'+c[1]+'.</b> '+c[2];}
// ---- logo: the eyes never slide; they only blink, or open out of the hole
var LG=[];
function pill(x,y,w,h){return 'M'+f2(x)+' '+f2(y-(h-w)/2)+'L'+f2(x)+' '+f2(y+(h-w)/2+.01);}
function logos(){document.querySelectorAll('[data-logo]').forEach(function(g){var k=g.dataset.logo,o={k:k,t:0};if(k!=='now')o.c=el('ellipse',{cx:2,cy:-1.5,fill:'var(--pg)'},g);o.a=[0,1].map(function(){return el('path',{fill:'none','stroke-linecap':'round'},g);});LG.push(o);});logoTick(0);}
function logoTick(dt){var dark=document.documentElement.style.getPropertyValue('--pg')==='#2A35F0';LG.forEach(function(o){o.t+=dt;var t=o.t%5.6,b=tk([[0,0],[2.6,0],[2.717,1],[2.86,0],[5.6,0]],t),w=10.5,h=24,x=12.5,op=1;
  if(o.k==='in'){w=9;x=10.5;o.c.setAttribute('rx',28);o.c.setAttribute('ry',28);}
  if(o.k==='split'){var c=tk([[0,0],[1.5,0],[1.66,1,EXPR],[4.14,1],[4.36,0,EXPR],[5.6,0]],t);op=tk([[0,0],[1.6,0],[1.84,1,EXPR],[4,1],[4.16,0,EXPR],[5.6,0]],t);
    o.c.setAttribute('rx',f2(23*(1-c)));o.c.setAttribute('ry',f2(23*(1-c)));}
  h=lerp(h,w*.62,b);var ww=lerp(w,w*.62,b)*Math.min(1,op*1.6);h=Math.max(h*op,ww);
  o.a.forEach(function(p,i){p.setAttribute('d',pill(2+(i?x:-x),-1.5,ww,h));p.setAttribute('stroke-width',f2(ww));p.setAttribute('visibility',ww<.05?'hidden':'visible');p.setAttribute('stroke',dark&&o.k!=='in'?'var(--pg)':'#fff');});});}
api.logo=logoTick;api.LG=LG;
function setPage(h){document.documentElement.style.setProperty('--pg',h);var dark=h==='#2A35F0';SLOTS.forEach(function(s){var w=s.kind==='word',ink=w&&dark?'#F3EEF1':INKK;s.root.setAttribute('fill',ink);s.root.style.color=ink;s.ring.setAttribute('stroke',ink);s.page=s.kind==='chat'?'#fff':h;s.eyeInk=w&&dark?h:'#fff';
  s.eyes.forEach(function(y){if(y.w){y.w.setAttribute('fill',s.eyeInk);y.h.setAttribute('fill',s.eyeInk);y.q.setAttribute('fill',ink);}});draw(s);});
  document.querySelectorAll('.nino-o').forEach(function(f){f.setAttribute('fill',dark?'#F3EEF1':INKK);f.style.color=dark?'#F3EEF1':INKK;});document.querySelectorAll('.fur').forEach(function(f){f.setAttribute('fill',dark?'#F3EEF1':INKK);f.setAttribute('stroke',dark?'#F3EEF1':INKK);});
  document.querySelectorAll('[data-page]').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.page===h);});}
document.getElementById('motions').innerHTML=CLIPS.map(function(v){return '<button type="button" data-clip="'+v[0]+'">'+v[1]+'</button>';}).join('');
document.getElementById('pages').innerHTML=PAGES.map(function(v){return '<button type="button" class="sw" data-page="'+v[1]+'" style="background:'+v[1]+'" aria-label="'+v[0]+' page" title="'+v[0]+'"></button>';}).join('');
document.querySelectorAll('[data-clip]').forEach(function(b){b.onclick=function(){setClip(b.dataset.clip);};});
document.querySelectorAll('[data-page]').forEach(function(b){b.onclick=function(){setPage(b.dataset.page);};});
api.setClip=setClip;api.rest=rest;api.setPage=setPage;
function frame(now){if(last===null)last=now;var dt=(now-last)/1000;last=now;if(!api.manual&&!document.hidden&&(!reduced.matches||run>0)){run-=dt;tick(dt);if(reduced.matches&&run<=0)rest();label();if(!reduced.matches)logoTick(dt);}requestAnimationFrame(frame);}
new ResizeObserver(rects).observe(document.getElementById('grid'));document.addEventListener('scroll',rects,true);
tick(0);setPage('#FF4A1C');setClip('all');logos();booted=true;requestAnimationFrame(frame);
window.__peek=api;
})();