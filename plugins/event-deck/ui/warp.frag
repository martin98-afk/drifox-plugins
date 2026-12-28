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

uniform float elapsed, blue, rings, landing;
float sm(float a,float b,float x){return smoothstep(a,b,x);}
vec3 mist(vec2 uv) {
    vec2 p=spin(.48+roll*.37)*(uv-vec2(.31,.10));
    p*=.91-.28*zoom;
    p.x+=.028*T;
    vec2 g=vec2(turbulence(p*2.9+vec2(T*.018,26.)),turbulence(p*1.65-4.1));
    float a=turbulence(vec2(1.7,3.8)*p+2.55*g);
    float b=turbulence(vec2(4.,4.)*p+3.1*g+2.3*a);
    float cloud=pow(max(.004,a*.89+.41*b+.44*g.x-.471),2.22);
    float height=p.y+.04*sin(p.x*5.)+.52*(g.y-.57);
    float band=exp(-height*height*3.1);
    vec3 coal=mix(vec3(.24,.01,.095),vec3(.012,.065,.31),blue);
    vec3 fire=mix(vec3(1.6,.095,.044),vec3(.034,.65,1.9),blue);
    vec3 hot=mix(vec3(2.,.95,.35),vec3(.18,1.7,1.9),blue);
    vec3 c=sky(p*.65)*.71+vec3(.003,.004,.015);
    c+=cloud*(coal+fire*band*1.45)*(1.2-b)*3.2;
    c+=band*hot*pow(max(0.,cloud+.34*b),4.)*.83;
    c*=1.-.81*pow(g.x,2.)*(1.-b);
    c+=vec3(.46,.13,.83)*pow(.5+.5*g.x,6.)*band*cloud;
    for(int k=0;k<4;k++){
        vec2 st=(p+vec2(T*.004*float(k),float(k)*42.))*(36.+float(k)*33.);
        vec2 cid=floor(st);float s=h(cid);
        vec2 l=fract(st)-.5+.72*(vec2(h(cid+2.),h(cid-4.))-.5);
        float heat=1./(1.+dot(l,l)*(1500.+1300.*float(k)));
        c+=mix(vec3(.37,.71,1.),vec3(1.,.91,.73),h(cid+8.))*sm(.844,.999,s)*heat*2.55;
    }
    for(int k=0;k<11;k++) {
        float j=float(k);
        vec2 st=uv-vec2(.70+cos(j*748.)*.95,.08+sin(j*135.)*.791);
        float b=.025+.008*sin(T*2.+j);
        c+=vec3(.57,.84,1.)*(b/(.001+length(st)*2.6)+.4*exp(-abs(st.x)*15.-abs(st.y)*400.)+.16*exp(-abs(st.y)*26.-abs(st.x)*300.));
    }
    return c;
}
vec3 world(vec2 uv,vec3 base){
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
    vec3 day=mix(vec3(.03,.095,.23),vec3(.34,.72,.92),sm(.07,.67,jet));
    day=mix(day,vec3(.94,.82,.59),sm(.25,.55,clouds)*.58);
    day=mix(day,vec3(1.,.62,.24),.69*exp(-abs(lat-.34)*25.));
    day*=.71+.46*atm;
    float darkband=sm(.32,.33,-p.y+.16*z)*(1.-sm(.43,.48,-p.y+.16*z));
    vec3 disc=day*(.015+1.93*pow(sun,.71))*(1.-.63*darkband)+vec3(.006,.009,.025);
    disc+=vec3(.22,.62,1.3)*pow(1.-z,3.)*(.25+3.2*sun);
    base+=vec3(.29,.64,1.13)*(.13+.9*sun)*exp(-abs(r-1.)*17.);
    base=mix(base,disc,1.-sm(.995,1.005,r));
    vec2 q=vec2(p.x,p.y/.261);
    float rr=length(q);
    float rings1=sm(1.27,1.35,rr)*(1.-sm(2.06,2.13,rr))*(1.-sm(.018,.04,.05-abs(rr-1.773)));
    float bands=.82+.17*cos(rr*97.)+.12*sin(rr*223.)+.26*sin(rr*12.);
    vec3 tint=mix(vec3(.45,.64,1.),vec3(1.3,.96,.53),.5+.48*sin(rr*14.));
    float stripe=.94*rings1*bands+.65*exp(-abs(rr-2.22)*125.)+.47*exp(-abs(rr-1.215)*137.);
    float shadow=mix(.14,1.,sm(-.64,.36,-q.x+.36-abs(q.y)*.15+1.2*abs(q.y)));
    float vis=max(sm(.999,1.004,r),1.-sm(-.011,.011,p.y));
    return mix(base,tint*(.37+bands*1.17)*shadow,clamp(stripe*vis,.0,.98));
}
void main(){
    vec2 uv=vec2(1.,-1.)*(gl_FragCoord.xy-.5*res.xy)/res.y*2.;
    float progress=sm(.02,1.38,elapsed)*(1.-sm(2.42,3.91,elapsed));
    float w=max(throttle,progress);
    vec2 c0=vec2(.34-.35*zoom+.08*sin(.49*T),.046*cos(.7*T));
    vec2 p=(uv-c0)/(.49+.22*zoom+.04*sin(.5*T));
    vec3 c=vec3(0.);
    if(w<.999){
        if(landing<.999)c+=horizon(p/(1.+w*w*10.))*(1.-landing)*(1.-w);
        if(landing>.001){
            vec3 neb=mist(uv);
            if(rings>.001)neb=mix(neb,world(uv,neb),sm(0.,1.,rings));
            c+=neb*landing*(1.-w);
        }
    }
    if(w>.001)c+=corridor(uv-vec2(.5,.10)+.014*vec2(cos(4.*T),sin(T*5.)),T)*w;
    c+=vec3(.46,.64,1.)*pow(max(.0,sin(PI*w)),14.)*1.67;
    c+=vec3(.25,.62,1.)*exp(-abs(elapsed-.36)*8.)*(.11+.074/max(.001,length(uv-vec2(.5,-.31))));
    c=1.-exp(-c*1.16);
    c=pow(max(c,vec3(0.)),vec3(.72));
    c+=.016*(noise(gl_FragCoord.xy*2.+T)-.5);
    frag=vec4(c,1.);
}