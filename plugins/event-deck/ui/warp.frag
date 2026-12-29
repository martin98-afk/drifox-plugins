#version 330
uniform vec2 res; uniform float T,roll,throttle,zoom;uniform sampler2D rnd;
out vec4 frag;
#define PI 3.14159265
#define TAU 6.28318531
mat2 spin(float r){float c=cos(r),s=sin(r);return mat2(c,s,-s,c);}
float noise(vec2 p){return texture(rnd,p/512.).r;}
float turbulence(vec2 p){
 float v=0.,a=.54;for(int i=0;i<5;i++){v+=a*noise(p);p=spin(1.13)*p*2.013+83.4;a*=.482;}return v;
}
float h(vec2 p){vec3 n=fract(vec3(p.xyx)*vec3(.1031,.1123,.0966));n+=dot(n,n.yzx+33.33);return fract((n.x+n.y)*n.z);}
vec3 flow(float r,float angle,float blue,float closeness){
 float v=angle-r*.82+T*3.4/pow(r,.93);
 float d=turbulence(vec2(7.5*sin(v)+r*2.,r*27.+.84*cos(v)))+.3*turbulence(vec2(r*66.+1.8*cos(v),sin(v)*3.+r*.85));
 float band=turbulence(vec2(r*6.4,1.3*sin(v)));
 float l=clamp(1.9*d+.63*band-.72,.008,1.5);
 float core=exp(-abs(r-2.95)*10.);
 l=l*l+.5*l+core*2.5;
 float m=smoothstep(2.44,2.95,r)*(1.-smoothstep(5.,14.,r))*pow(2.85/max(r,2.2),1.25);
 float dj=pow(1.+.62*blue*sqrt(2.3/max(r,2.3)),2.15);
 float a=l*dj*m;
 vec3 tint=mix(vec3(1.,.129,.032),vec3(1.12,.64,.31),smoothstep(.0,1.25,m+.24*blue));
 return tint*a*2.47 + vec3(1.2,.65,.36)*pow(a,2.4)*.43;
}
vec3 sky(vec2 p){
 vec2 q=spin(-.54)*p;
 float gal=exp(-abs(q.y-.24)*2.12);
 float neb=turbulence(q*5.+T*.014);
 vec3 c=(vec3(.011,.017,.041)+vec3(.156,.18,.37)*gal*gal)*max(0.,neb*2.-.53);
 for(int j=0;j<3;j++){
  float i=float(j);
  vec2 sp=q*(32.+i*63.);
  vec2 cell=floor(sp);
  float rndm=h(cell);
  vec2 x=fract(sp)-.5+.62*(vec2(h(cell+3.),h(cell-31.))-.5);
  float k=1./(1.+dot(x,x)*(900.+i*480.));
  c+=mix(vec3(.29,.57,1.),vec3(1.,.77,.5),h(cell+17.))*smoothstep(.91,.996,rndm)*k*1.63;
 }
 return c;
}
vec3 horizon(vec2 uv){
 vec2 p=spin(-.235+.13*sin(T*.28)+roll*1.79)*uv;
 float r=length(p)+.0001;vec2 d=p/r;
 float inc=.141+.073*sin(T*.37)+roll*.63;
 vec3 n=vec3(0.,cos(inc),sin(inc));
 float phi=atan(n.z,-dot(d,n.xy));
 float a=0.,b=1./max(2.598*r,.1),theta=0.;
 vec3 lit=vec3(0.);float trans=1.;
 const float dt=.105;
 for(int i=0;i<69;i++){
   float prev=a;
   b+=.5*dt*a*(1.5*a-1.);
   a+=b*dt;b+=.5*dt*a*(1.5*a-1.);
   theta+=dt;
   if(theta>=phi){
     float rr=1./max(.0001,mix(a,prev,(theta-phi)/dt));
     if(rr>2.42&&rr<14.){
       float az=atan(cos(phi)/cos(inc),d.x*sin(phi));
       float blue=-d.x*sin(phi)*cos(inc);
       lit+=trans*flow(rr,az,blue,r);
       trans*=1.-.91*smoothstep(2.49,3.,rr)*(1.-smoothstep(4.,14.,rr));
     }
     phi+=PI;
   }
   if(a<0.||a>1.)break;
 }
 if(a<0.)lit+=sky(d*(r-.48*(theta-PI))+vec2(.042*T,0.))*trans;
 float ds=abs(r-1.);
 lit+=trans*vec3(1.,.51,.19)*(.32*exp(-16.*ds)+2.5*exp(-180.*ds)+.055*exp(-ds*2.));
 lit+=vec3(.91,.235,.062)*exp(-abs(p.y)*3.2)*exp(-max(0.,r-1.6)*1.24)*smoothstep(.63,1.11,r)*.6;
 lit+=vec3(.6,.189,.036)*exp(-abs(p.y)*103.)*smoothstep(.88,1.45,r);
 return lit;
}
vec3 corridor(vec2 p,float t){
 float r=max(length(p),.001),a=atan(p.y,p.x)/TAU+.5;
 vec3 col=vec3(.007,.009,.061);
 float flare=0.;
 for(int i=0;i<6;i++){
   float j=float(i);
   float n=169.+j*123.;
   float x=(a+.14*j+.005*t)*n;
   float random=h(vec2(floor(x),j));
   float width=abs(fract(x)-.5);
   float hz=mod(1.18*random+t*(.81+.36*random)+.2*j,1.4);
   float rad=.036/(1.42-hz)*3.;
   float l=max(.0,abs(r-rad)-rad*(.27+.21*random));
   float ray=exp(-l*23./rad)*smoothstep(.12,1.1,r)*pow(random,3.)*exp(-width*width*56.*r);
   col+=ray*mix(vec3(.12,.67,1.3),vec3(1.,.17,.54),pow(h(vec2(floor(x),74.)),3.))*3.2;
 }
 vec2 pp=vec2(20.*a+.05*t,1./r+3.*t);
 float fil=turbulence(pp*vec2(6.,.28));
 float wall=pow(fil,3.8)*3.;
 col+=wall*mix(vec3(.09,.31,1.),vec3(.95,.11,1.),.5+.49*sin(a*22.+t));
 col+=vec3(.34,.79,1.)*.036/pow(r,1.4);
 return col;
}

uniform float elapsed, blue, rings, landing, green, violet, auroraAmt, rgbFlow, shieldAmt, pulseT, novaT, moonAmt;
uniform vec4 meteorAge, meteorSeed;
uniform vec4 meteorSpeed, meteorLife;
uniform vec2 novaPos;
uniform vec2 ufoPos;
uniform float ufoAge, ufoAmt, ringAlpha, planetAmt;


float sm(float a,float b,float x){return smoothstep(a,b,x);}
vec4 skyWeights(){
    float b=max(0.,blue), g=max(0.,green), v=max(0.,violet);
    float s=b+g+v;
    if(s>1.){b/=s; g/=s; v/=s;}
    return vec4(max(0.,1.-b-g-v), b, g, v);
}
vec3 hueRotate(vec3 col, float a){
    const vec3 k=vec3(.57735);
    float c=cos(a), s=sin(a);
    return col*c + cross(k,col)*s + k*dot(k,col)*(1.-c);
}
// 极光帷幕：uv.y 向下为正，光幕向上飘
vec3 auroraSky(vec2 uv, float violetShift){
    vec3 acc=vec3(0.);
    for(int k=0;k<2;k++){
        float j=float(k);
        float sx=uv.x*1.05 + j*3.4;
        // uv.y 在图像顶部为 +1，极光悬在中上部横带（+0.30~+0.45），光柱向上生长至天顶
        float base=.27+.11*sin(sx+T*.32+j*2.4)+.05*sin(sx*3.7-T*.43+j)+j*.26;
        float y=uv.y-base;
        float curtain=smoothstep(-.035,.04,y);
        // 竖亮光柱纹理随时间缓慢流动
        float n1=noise(vec2(sx*74.+T*.26, j*13.7+T*.04));
        float n2=sin(sx*165.+noise(vec2(sx*19.,T*.22))*15.+T*1.1)*.5+.5;
        float rays=pow(clamp(.35+n1*.95,0.,1.4), 2.2)*(.65+.35*n2);
        float column=curtain*exp(-max(y,0.)*4.4)*rays*(1.-.45*sm(.35,1.0,y));
        float ribbon=exp(-abs(y)*44.)*1.15+exp(-abs(y)*16.)*.24;
        float amt=ribbon+column*.82;
        vec3 lowC=mix(vec3(.18,2.0,.78), vec3(1.45,.2,1.85), violetShift);
        vec3 tipC=mix(vec3(.5,.22,1.9), vec3(.25,1.15,2.1), violetShift);
        vec3 col=mix(lowC,tipC,sm(-.02,.48,max(y,0.)));
        if(rgbFlow>.001)col=hueRotate(col, rgbFlow*T*2.+y*2.5);
        // 越靠天空高处越柔，落在星舰中部时控制浓度不压住日志文字
        float midLift=mix(.45,1.,sm(-.05,.25,base));
        acc+=col*amt*midLift*(k==0?1.:.38);
    }
    return acc*.78;
}
float segGlow(vec2 p, vec2 a, vec2 b, float w){
    vec2 pa=p-a, ba=b-a;
    float h=clamp(dot(pa,ba)/max(dot(ba,ba),1e-6),0.,1.);
    float d=length(pa-ba*h);
    return exp(-d*d/(w*w));
}
// 流星雨与主彗星：meteorAge 为各波距今秒数，Speed/Life 由 CPU 预生成避免整批整齐划一
vec3 meteorShower(vec2 uv){
    vec3 acc=vec3(0.);
    for(int q=0;q<4;q++){
        float age=meteorAge[q];
        if(age<0.||age>11.)continue;
        float seed=meteorSeed[q];
        float sp=mix(.85,1.35,clamp(meteorSpeed[q],.0,2.));
        float lf=clamp(meteorLife[q],.6,2.);
        {
            float u=age/4.4;
            if(u>=0. && u<=1.){
                float env=pow(max(0.,sin(u*3.14159265)),.65);
                vec2 head=vec2(-1.25+2.95*u, .88-.58*u);
                vec2 dNorm=normalize(vec2(2.95,-.58));
                vec2 tailDir=-dNorm;
                float r0=length(uv-head);
                acc+=(vec3(1.4,2.2,2.8)*exp(-r0*r0*15000.)*5.5+vec3(.35,1.4,2.6)*exp(-r0*r0*700.)*.95+vec3(.2,.7,1.8)*exp(-r0*10.)*.38)*env;
                float along=dot(uv-head, tailDir);
                if(along>0.){
                    float perp=abs(dot(uv-head,vec2(-tailDir.y,tailDir.x)));
                    float tailT=clamp(along/1.85,0.,1.);
                    float widthN=mix(.007,.055,pow(tailT,.65));
                    float coreVal=exp(-pow(perp/(widthN*.55),2.))*(1.-tailT)*(1.-tailT);
                    float mistVal=exp(-pow(perp/widthN,2.))*exp(-along*1.55)*.45;
                    float bowWave=exp(-abs(length((uv-head)*vec2(1.5,4.))-.36)*40.)*.04*smoothstep(.3,-.05,along);
                    acc+=(vec3(.62,1.55,2.45)*coreVal*1.3+vec3(.16,1.02,1.75)*mistVal)*env*smoothstep(0.,.04,along);
                }
            }
        }
        for(int k=1;k<22;k++){
            float fk=float(k);
            // 每颗流星在 0~4.2s 内任意时刻错峰出发，角度 155°~168° 扇形散开，长度随机
            float h1=h(vec2(fk*3.17+1.3,seed));
            float h2=h(vec2(fk*7.91+4.7,seed+13.));
            float h3=h(vec2(fk*2.39+9.1,seed+31.));
            float ang=-mix(.24,.62,h1); // 弧度方向向量指向左上/上方
            vec2 dirN=vec2(cos(ang),sin(ang)); // (约 -0.95, +0.26) 屏幕坐标 y 向下，左上行
            float startT=(h1*h1)*3.6 + fk*.024;
            float life=mix(1.5,3.0,h3)*lf;
            float u=(age-startT)/life;
            if(u<0.||u>1.)continue;
            float env=sin(u*3.14159265);
            vec2 origin=mix(vec2(1.95,1.18),vec2(.25,.78),h2);
            vec2 head=origin+dirN*u*lf*sp*1.75;
            float tailLen=mix(.07,.29,h3*env)*env;
            vec2 tailEnd=head-dirN*tailLen;
            vec3 tint;
            float cI=mix(120.,220.,h3), hI=mix(24.,42.,h2);
            tint=(h3>.65)?vec3(2.5,1.6,.7):((h3>.28)?vec3(.62,1.65,2.85):vec3(1.75,.78,2.5));
            float along=dot(uv-head,-dirN);
            float wN=mix(.0034,.0058,h2);
            float rHead=length(uv-head);
            vec3 outm=vec3(0.);
            if(along>=-0.01 && along<tailLen*1.5){
                float f=clamp(along/tailLen,0.,1.);
                float d=abs(dot(uv-head,vec2(dirN.y,-dirN.x)));
                float line=exp(-pow(d/(wN*.9),2.))*(1.-f)*(1.-f);
                outm=tint*line*2.1;
            }
            outm+=(mix(tint,vec3(1.),.65)*exp(-rHead*rHead*9500.)*7.5+tint*exp(-rHead*75.)*1.1)*0.75;
            acc+=outm*env;
        }
    }
    return acc;
}
// 能量护盾偏导力场：六边形网格波纹与外侧力场弧
float hexDist(vec2 p){p=abs(p);return max(dot(p,normalize(vec2(1.,1.7320508))),p.x);}
vec4 hexCoords(vec2 uv){
    vec2 r=vec2(1.,1.7320508), h=r*.5;
    vec2 a=mod(uv,r)-h, b=mod(uv-h,r)-h;
    vec2 gv=dot(a,a)<dot(b,b)?a:b;
    return vec4(gv,uv-gv);
}
vec3 shieldDome(vec2 uv, float t){
    float aspect=res.x/res.y;
    vec2 q=vec2(uv.x*aspect*.55, uv.y);
    float r=length(q);
    vec4 hc=hexCoords((q+vec2(t*.016,-t*.022))*20.);
    float edge=.5-hexDist(hc.xy);
    float line=1.-sm(.012,.065,edge);
    float cellRnd=h(floor(hc.zw*10.)*1.37+3.1);
    float wave=sin(cellRnd*40.+t*3.4-r*7.);
    float ripple=pow(.5+.5*wave,3.);
    float rimBand=exp(-pow((r-1.52)*2.2,2.));
    float domeArc=exp(-pow((r-2.15)*5.,2.));
    vec3 cyan=vec3(.18,1.35,2.3), violet=vec3(1.05,.38,2.2);
    vec3 tint=mix(cyan,violet,.5+.5*sin(t*1.7+cellRnd*6.28));
    vec3 c=tint*line*(.06+.16*ripple)*rimBand;
    c+=cyan*domeArc*(.32+.12*sin(t*3.+uv.x*4.));
    c+=tint*exp(-pow((r-1.75)*1.6,2.))*.045;
    return c;
}
// 新星爆发：双击星图的任意位置敲出超新星坍缩+冲击波环
vec3 supernova(vec2 uv, float nAge, vec2 origin){
    if(nAge<0.||nAge>4.5)return vec3(0.);
    vec2 d=uv-origin;
    float r=length(d);
    float flash=exp(-nAge*4.5)*(3.5/(1.+r*r*18.));
    float coreR=.09+.11*nAge;
    float orb=smoothstep(coreR,coreR*.3,r)*exp(-nAge*1.5)*3.2*exp(-r*6.);
    float ring1=exp(-pow((r-(.18+nAge*1.45))/.035,2.))*exp(-nAge*1.05)*2.4;
    float ring2=exp(-pow((r-(.10+nAge*.85))/.06,2.))*exp(-nAge*1.25)*1.4;
    float fil=turbulence(d*7.+nAge*1.4);
    vec3 tint=hueRotate(vec3(.45,1.4,2.6), nAge*1.9);
    return tint*(flash+ring1+ring2)+vec3(1.,.96,.85)*(flash*1.5+orb);
}
vec3 mist(vec2 uv, vec4 w) {
    vec2 p=spin(.48+roll*.37)*(uv-vec2(.31,.10));
    p*=.91-.28*zoom;
    p.x+=.028*T;
    vec2 g=vec2(turbulence(p*2.9+vec2(T*.018,26.)),turbulence(p*1.65-4.1));
    float a=turbulence(vec2(1.7,3.8)*p+2.55*g);
    float b=turbulence(vec2(4.,4.)*p+3.1*g+2.3*a);
    float cloud=pow(max(.004,a*.89+.41*b+.44*g.x-.471),2.22);
    float height=p.y+.04*sin(p.x*5.)+.52*(g.y-.57);
    float band=exp(-height*height*3.1);
    vec3 coal=vec3(.24,.01,.095)*w.x + vec3(.012,.065,.31)*w.y + vec3(.015,.19,.085)*w.z + vec3(.15,.025,.30)*w.w;
    vec3 fire=vec3(1.6,.095,.044)*w.x + vec3(.034,.65,1.9)*w.y + vec3(.08,1.75,.42)*w.z + vec3(1.35,.14,2.1)*w.w;
    vec3 hot=vec3(2.,.95,.35)*w.x + vec3(.18,1.7,1.9)*w.y + vec3(.95,2.1,.42)*w.z + vec3(1.5,.4,2.7)*w.w;
    vec3 c=sky(p*.65)*.71+vec3(.003,.004,.015);
    c+=cloud*(coal+fire*band*1.45)*(1.2-b)*3.2;
    c+=band*hot*pow(max(0.,cloud+.34*b),4.)*.83;
    if(rgbFlow>.001)c=max(vec3(0.),mix(c,hueRotate(max(c,vec3(0.)),T*1.05),rgbFlow));
    c*=1.-.81*pow(g.x,2.)*(1.-b);
    c+=vec3(.46,.13,.83)*pow(.5+.5*g.x,6.)*band*cloud;

    for(int k=0;k<4;k++){
        // 各层星点从跃迁消失点向外运动。轮换时淡入淡出，巡航也有持续前进的视差。
        float depth=fract(T*.105+.25*float(k));
        float fade=sm(0.,.16,depth)*(1.-sm(.80,1.,depth));
        vec2 st=(uv-vec2(.12,.10))*(1.-.61*depth)*(26.+float(k)*13.)+float(k)*42.;
        vec2 cid=floor(st);float s=h(cid);
        vec2 l=fract(st)-.5+.72*(vec2(h(cid+2.),h(cid-4.))-.5);
        float heat=1./(1.+dot(l,l)*(1500.+1300.*float(k)));
        c+=mix(vec3(.37,.71,1.),vec3(1.,.91,.73),h(cid+8.))*sm(.844,.999,s)*heat*2.55*fade;
    }
    for(int k=0;k<11;k++) {
        float j=float(k);
        vec2 st=uv-vec2(.70+cos(j*748.)*.95,.08+sin(j*135.)*.791);
        float b=.025+.008*sin(T*2.+j);
        c+=vec3(.57,.84,1.)*(b/(.001+length(st)*2.6)+.4*exp(-abs(st.x)*15.-abs(st.y)*400.)+.16*exp(-abs(st.y)*26.-abs(st.x)*300.));
    }
    return c;
}
vec3 world(vec2 uv,vec3 base,vec4 w){
    vec2 p=spin(-.285)*(uv-vec2(.732+.05*cos(.19*T),.181+.037*sin(T*.24)-.41*(1.-rings)))/(.57+.14*zoom);
    float r=length(p);
    vec3 light=normalize(vec3(-.84,.64,.219));
    float z=sqrt(max(0.,1.-r*r));
    vec3 n=vec3(p,z);
    float lat=asin(clamp(p.y,-1.,1.));
    float lng=atan(n.x,n.z)+T*.074;
    float atm=turbulence(vec2(lng*4.,lat*21.));
    float state=lat+atm*.053+.011*sin(lng*13.+T);
    float jet=turbulence(vec2(lng*.74,state*42.))+.13*cos(state*52.);
    float clouds=turbulence(vec2(5.2*lng,state*27.));
    float sun=max(0.,dot(n,light));
    // 四颗主题色行星：默认蓝青琥珀 / 冰蓝 / 翡翠苔原 / 紫晶星云星
    vec3 jetBase=vec3(.03,.095,.23)*w.x + vec3(.022,.085,.32)*w.y + vec3(.015,.13,.09)*w.z + vec3(.10,.045,.26)*w.w;
    vec3 jetHi=vec3(.34,.72,.92)*w.x + vec3(.26,.62,1.12)*w.y + vec3(.20,.88,.50)*w.z + vec3(.68,.38,1.25)*w.w;
    vec3 cloudCol=vec3(.94,.82,.59)*w.x + vec3(.78,.90,1.0)*w.y + vec3(.55,1.0,.48)*w.z + vec3(1.22,.62,1.12)*w.w;
    vec3 beltCol=vec3(1.,.62,.24)*w.x + vec3(.95,.62,.35)*w.y + vec3(1.25,.82,.22)*w.z + vec3(1.25,.36,.78)*w.w;
    vec3 haloCol=vec3(.22,.62,1.3)*w.x + vec3(.2,.66,1.45)*w.y + vec3(.18,1.15,.62)*w.z + vec3(.62,.32,1.5)*w.w;
    vec3 day=mix(jetBase,jetHi,sm(.07,.67,jet));
    day=mix(day, jetHi, .35*(1.-w.x));
    // 行星云系插进一层流动细亮带
    day+=jetHi*pow(.5+.5*sin(jet*7.5+lat*31.),6.)*.19;
    day=mix(day,cloudCol,sm(.25,.55,clouds)*.58);
    day=mix(day,beltCol,.69*exp(-abs(lat-.34)*25.));
    day*=.71+.46*atm;
    float darkband=sm(.32,.33,-p.y+.16*z)*(1.-sm(.43,.48,-p.y+.16*z));
    vec3 disc=day*(.015+1.93*pow(sun,.71))*(1.-.63*darkband)+vec3(.006,.009,.025);
    disc+=haloCol*pow(1.-z,3.)*(.25+3.2*sun);
    base+=haloCol*(.13+.9*sun)*exp(-abs(r-1.)*17.);
    // 极冠微光与夜面城市灯火
    float night=pow(max(0.,-sun),2.);
    float city=sm(.992,.999,noise(vec2(lng*62.,lat*95.))*noise(vec2(lng*19.,lat*41.)+.3))*night*(1.-sm(.1,.62,abs(lat)));
    disc+=mix(vec3(1.2,.8,.35),vec3(.4,1.1,1.6),w.w)*(city*1.8+pow(sm(.72,.96,abs(lat)),3.)*(.05+.1*sun));
    base=mix(base,disc,1.-sm(.995,1.005,r));
    vec2 q=vec2(p.x,p.y/.261);
    float rr=length(q);
    float rings1=sm(1.27,1.35,rr)*(1.-sm(2.06,2.13,rr))*(1.-sm(.018,.04,.05-abs(rr-1.773)));
    float bands=.82+.17*cos(rr*97.)+.12*sin(rr*223.)+.26*sin(rr*12.);
    vec3 tint=mix(haloCol*.85*1.6,cloudCol*1.35,.5+.48*sin(rr*14.));
    float stripe=.94*rings1*bands+.65*exp(-abs(rr-2.22)*125.)+.47*exp(-abs(rr-1.215)*137.);
    float shadow=mix(.14,1.,sm(-.64,.36,-q.x+.36-abs(q.y)*.15+1.2*abs(q.y)));
    float vis=max(sm(.999,1.004,r),1.-sm(-.011,.011,p.y));
    vec3 outc=mix(base,tint*(.37+bands*1.17)*shadow,clamp(stripe*vis*ringAlpha,.0,.98));
    if(moonAmt>.01){
        vec2 mc=vec2(-.36+.015*cos(T*.4), .58+.012*sin(T*.33));
        vec2 mp=(uv-mc)/.078;
        float mr=length(mp);
        if(mr<1.35){
            float mz=sqrt(max(0.,1.-min(mr*mr,1.)));
            vec3 mn=normalize(vec3(mp,mz));
            float msun=max(0.,dot(mn,normalize(vec3(-.9,.5,.2))));
            float crat=turbulence(mp*7.)*.6+turbulence(mp*22.)*.4;
            float shade=1.-sm(.9,1.02,mr);
            vec3 mcol=mix(vec3(.2,.26,.36),vec3(.92,.95,1.0),.35+.65*crat)*(.16+1.8*pow(msun,.85));
            float halo=exp(-abs(mr-1.)*32.)*.22;
            outc=outc*(1.-shade*moonAmt)+mcol*(shade*moonAmt)+vec3(.22,.68,1.05)*halo*moonAmt;
        }
    }
    return outc;
}
// UFO 飞碟彩蛋：金属碟身 + 跑马灯舷窗 + 牵引光束（图像坐标 uv.y 顶部为正）
vec3 ufoBeam(vec2 uv, vec2 center, float amt){
    if(amt<.01) return vec3(0.);
    vec2 rel = uv - center;
    float saucer_d = length(rel / vec2(.15, .038));
    float dome_d = length((rel - vec2(0., .026)) / vec2(.068, .052));
    float saucer = 1. - sm(.88, 1.06, saucer_d);
    float dome = (1. - sm(.88, 1.06, dome_d)) * step(0., rel.y - .016);
    vec3 metal = mix(vec3(.12,.16,.24), vec3(.82,.92,1.05), clamp(.45+rel.y/.09,0.,1.))*1.25;
    vec3 bodyCol = metal*saucer + vec3(.5,1.45,2.2)*dome;
    float phase = sin(atan(rel.y,rel.x)*9. - T*9.);
    vec3 lampCol = phase > .33 ? vec3(.2,2.8,.45) : (phase > -.33 ? vec3(2.8,1.4,.2) : vec3(2.8,.3,.4));
    float lampBand = exp(-pow((saucer_d-.8)*16.,2.)) * saucer;
    float below = -.01 - rel.y;
    vec3 beam;
    beam=vec3(0.);
    if(below > 0.){
        float spread = .12 + below*.22;
        float dx = abs(rel.x);
        float cone = exp(-pow(dx/spread,2.)) * exp(-below*1.0) * (.6+.4*sin(below*18. - T*10.));
        float scanLine = exp(-pow(fract(below*2.4 + T*.7)-.5,2.)*260.) * cone;
        beam = vec3(.18, 2.1, 1.05)*(cone*.52 + scanLine*.6);
    }
    return (bodyCol + lampBand*lampCol*1.4)*amt + beam*amt;
}
void main(){
    vec2 uv=vec2(1.,-1.)*(gl_FragCoord.xy-.5*res.xy)/res.y*2.;
    float progress=sm(.02,1.38,elapsed)*(1.-sm(2.42,3.91,elapsed));
    float w=max(throttle,progress);
    float pulse=max(0.,pulseT);
    // 引力子曲率波：每次发送/重入时从驾驶台中心螺旋向外推开时空
    vec2 rCenter=uv-vec2(.28,-.12);
    float rr=length(rCenter);
    if(pulseT>=0. && pulseT<3.2){
        float front=pulseT*2.45;
        float ringIn=exp(-pow((rr-front)*2.2,2.));
        float phase=(rr-front)*15.-.0;
        uv+=(rCenter/(rr+1e-4))*sin(phase*2.2)*.011*ringIn*exp(-pulse*1.2);
    }
    vec4 weights=skyWeights();
    vec2 c0=vec2(.34-.35*zoom+.08*sin(.49*T),.046*cos(.7*T));
    vec2 p=(uv-c0)/(.49+.22*zoom+.04*sin(.5*T));
    vec3 c=vec3(0.);
    if(w<.999){
        if(landing<.999)c+=horizon(p/(1.+w*w*10.))*(1.-landing)*(1.-w);
        if(landing>.001){
            vec3 neb=mist(uv,weights);
            if(shieldAmt>.001){
                // 护盾开启时地平线色彩压冷一点点，突出力场
                neb*=1.-.08*shieldAmt;
            }
            if(planetAmt>.001)neb=mix(neb,world(uv,neb,weights),sm(0.,1.,planetAmt));
            c+=neb*landing*(1.-w);
        }
    }
    if(w>.001)c+=corridor(uv-vec2(.12,.10)+.014*vec2(cos(4.*T),sin(T*5.)),T)*w;
    // 极光帷幕在星云/黑洞/跃迁隧道叠加，透出底色
    if(auroraAmt>.001){
        float aurVis=w>.001?(.22*auroraAmt):auroraAmt*mix(.85,1.,landing);
        c+=auroraSky(uv,clamp(violet,0.,1.))*aurVis;
    }
    // 虹彩流光：只对背景已形成的云雾做柔和色相轮转，避免破坏明暗对比
    c+=meteorShower(uv)*(1.-w*.8);
    // 短促脉冲光束背景：流星常驻时也低密度随机划过未命名单元
    // 曲率扩张亮环 + 发送信号时的蓝白闪光（与起飞首段 flash 区分）
    if(pulseT>=0.){
        float ringA=exp(-pow((rr-pulseT*2.45)*3.1,2.))*exp(-pulseT*1.15)*smoothstep(0.,.08,pulseT);
        c+=vec3(.45,1.35,2.45)*ringA*.28;
        c+=vec3(.16,.65,1.25)*exp(-pulseT*5.5)*(.12+.045/(.16+rr));
        // 激励舱内短促星光散射尾流
        float starLines=pow(max(0.,noise((uv*9.+vec2(0.,T*.0))*vec2(1.,24.)+floor(uv.x*14.)*7.3)),18.);
        float burst=exp(-max(0.,pulseT-.05)*2.4)*smoothstep(0.,.06,pulseT);
        c+=vec3(.5,1.5,2.4)*starLines*burst*.35;
    }
    c+=vec3(.46,.64,1.)*pow(max(.0,sin(PI*w)),14.)*1.67;
    c+=vec3(.25,.62,1.)*exp(-abs(elapsed-.36)*8.)*(.11+.074/(.1+length(uv-vec2(.5,-.31))))*step(0.,elapsed);
    c+=shieldDome(uv,T)*shieldAmt;
    float ufoShow = ufoAmt;
    if(ufoAmt < .05 && ufoAge >= 0. && ufoAge < 15.) ufoShow = sm(0.,1.4,ufoAge)*(1.-sm(12.2,15.,ufoAge));
    if(ufoShow > .01){ vec2 uc = (ufoAmt >= .05) ? ufoPos : vec2(.85-.12*ufoAge+.16*sin(ufoAge*1.3), .66+.1*sin(ufoAge*2.5)); c += ufoBeam(uv, uc, ufoShow); }
    if(novaT>=0. && novaT<4.5){
        vec2 origin=vec2(.05,-.35);
        // origin 通过 meteorSeed/warning 不另开变量：使用固定顶部窗口偏右爆心，科技感更集中
        c+=supernova(uv,novaT,novaPos);
    }
    c=1.-exp(-c*1.16);
    c=pow(max(c,vec3(0.)),vec3(.72));
    c+=.016*(noise(gl_FragCoord.xy*2.+T)-.5);
    frag=vec4(c,1.);
}
