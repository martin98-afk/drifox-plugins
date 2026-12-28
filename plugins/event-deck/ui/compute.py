"""Procedural courier. Local space is +Z forward and +Y dorsal."""
from math import sin,cos,pi
import moderngl as gl
import numpy as np
from pathlib import Path
import json,sys,time
B=Path(__file__).parent
ctx=gl.create_standalone_context()
w,h=1440,718
bg=ctx.program(vertex_shader="""#version 330
void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0.,1.);}""",fragment_shader=(B/'warp.frag').read_text())
screen=ctx.vertex_array(bg,[])
buf=ctx.simple_framebuffer((w,h),components=4)
buf.use()
tex=ctx.texture((512,512),1,np.random.default_rng(42).integers(0,255,(512,512),dtype=np.uint8).tobytes())
tex.use(0)
bg['rnd'].value=0
bg['res'].value=w,h
V=[]
ivory=(.76,.85,.96);gray=(.33,.435,.56);dark=(.044,.088,.14);edge=(.105,.18,.28)
fire=(1.,.248,.041);cyan=(.09,2.1,3.8);core=(3.,5.,6.)
def tri(a,b,c,col):
    normal=np.cross(np.subtract(b,a),np.subtract(c,a))
    normal/=max(np.linalg.norm(normal),1.e-7)
    for pos in (a,b,c):V.append([*pos,*normal,*col])
def quad(a,b,c,d,col):
    tri(a,b,c,col);tri(a,c,d,col)
def tube(x,y,segments,n=10):
    last=None
    for z,rx,ry,dy,c in segments:
        ring=[(x+rx*cos(a),y+dy+ry*sin(a),z) for a in ((k+.5)*2*pi/n for k in range(n))]
        if last:
            for i in range(n):
                quad(last[i-1],last[i],ring[i],ring[i-1],c)
        last=ring
def plate(corners,thick,c,side=edge):
    lo=[(x,y-thick,z) for x,y,z in corners]
    for i in range(2,len(corners)):
        tri(corners[0],corners[i-1],corners[i],c)
        tri(lo[0],lo[i-1],lo[i],side)
    for i in range(len(corners)):quad(corners[i-1],corners[i],lo[i],lo[i-1],side)
tube(0,0,[(-.95,0.,0.,0.,dark),(-.95,.275,.154,0.,edge),(-.62,.341,.195,0.,gray),(-.55,.346,.202,0.,dark),(.17,.28,.18,.025,ivory),(.22,.273,.181,.024,fire),(.78,.172,.12,0.,gray),(1.59,.05,.052,0.,ivory),(1.72,.0,.0,0.,dark)],8)
tube(0,.153,[(-.41,.03,0.,0.,gray),(-.23,.158,.115,.029,gray),(.025,.16,.135,.04,dark),(.47,.1,.082,.01,(.075,.26,.45)),(.72,.035,.01,-.05,dark)],8)
tube(0,.224,[(-.67,.022,.015,0.,dark),(-.26,.022,.015,.05,cyan)],6)
jets=[]
for s in (-1,1):
    def wing(coords,y,thick,color):
        plate([(s*x,y+(x-.2)*.072,z) for x,z in coords],thick,color)
    wing([(.11,.87),(.58,.14),(1.41,-.98),(1.02,-.86),(.26,-.674)],.003,.094,gray)
    wing([(.23,.71),(.68,.0),(1.34,-.9),(1.1,-.8),(.2,-.478)],.021,.02,ivory)
    wing([(.24,.35),(.77,-.18),(1.12,-.79),(.91,-.73)],.035,.015,edge)
    wing([(.81,-.19),(.95,-.39),(1.22,-.85),(1.14,-.83)],.043,.009,fire)
    wing([(.29,.2),(.76,-.28),(.9,-.73),(.32,-.57)],.028,.018,gray)
    wing([(.29,-.58),(.91,-.755),(.91,-.782),(.29,-.615)],.028,.015,cyan)
    wing([(1.35,-.84),(1.51,-1.15),(1.3,-1.06),(1.14,-.73)],.012,.052,edge)
    for i in range(7):
        x=.608+.047*i
        wing([(x,-.471-i*.017),(x+.018,-.48-i*.017),(x+.052,-.574-i*.017),(x+.018,-.568-i*.017)],.053,.019,dark)
    for x,y,z,r in [(s*.404,.026,-1.09,.171),(s*.99,.044,-.907,.069)]:
        jets.append((x,y,z,r))
        tube(x,y,[(z,0.,0.,0.,core),(z,r*.63,r*.63,0.,core),(z,r*.81,r*.81,0.,cyan),(z-.023,r*.95,r*.95,0.,dark),(z+.042,r,r,0.,gray),(z+.073,r,r,0.,dark),(z+.17,1.09*r,1.09*r,0.,edge),(z+.21,1.14*r,1.14*r,0.,fire),(z+3.46*r,1.05*r,1.05*r,.01,ivory),(z+6.6*r,.59*r,.59*r,.03,gray),(z+8.8*r,0.,0.,.04,dark)],12)
    plate([(s*.36,.153,-.75),(s*.368,.16,-.05),(s*.629,.62,-.693),(s*.7,.678,-1.12)],.04,edge)
    plate([(s*.388,.165,-.758),(s*.388,.18,-.21),(s*.64,.605,-.79),(s*.682,.664,-1.061)],.026,ivory)
    plate([(s*.64,.601,-.738),(s*.634,.61,-.71),(s*.704,.694,-1.12),(s*.68,.66,-1.09)],.02,fire)
    wing([(1.36,-.96),(1.39,-1.006),(1.43,-1.089),(1.36,-1.044)],.025,.018,cyan)
for x in [-.125,.125]:
    jets.append((x,-.019,-.977,.087))
    tube(x,-.019,[(-.982,0.,0.,0.,core),(-.982,.076,.067,0.,core),(-.979,.092,.084,0.,cyan),(-.977,.106,.099,0.,edge),(-.75,.121,.121,0.,dark)],10)
transform="""
uniform mat3 R; uniform vec2 position; uniform float scale;
vec4 project(vec3 p){
    vec3 n=R*p;
    float d=1.+n.z*.115;
    return vec4((position.xy*d+scale*n.xy)*vec2(.49861,-1.),n.z*.145,d);
}"""
model=ctx.program(vertex_shader="""#version 330
in vec3 coord,normal,albedo; out vec3 shade;"""+transform+"""
void main(){
    gl_Position=project(coord);
    vec3 n=normalize(R*normal);
    if(n.z>0.)n=-n;
    vec3 light=normalize(vec3(-.64,.77,-.13));
    float diff=max(dot(n,light),0.);
    float rim=pow(1.-abs(n.z),2.);
    vec3 ambient=vec3(.18,.28,.51)+vec3(.95,1.,1.08)*diff;
    vec3 spec=vec3(.87,.86,.97)*pow(max(0.,dot(n,normalize(light+vec3(0.,0.,-1.)))),15.);
    shade=albedo.b>1.?albedo:albedo*ambient+spec+rim*vec3(.12,.22,.33)+max(0.,-n.z)*vec3(.015,.083,.177);
}""",fragment_shader="""#version 330
in vec3 shade;out vec4 frag;void main(){frag=vec4(shade,1.);}""")
mesh=ctx.vertex_array(model,[(ctx.buffer(np.array(V,'f4').tobytes()),'3f 3f 3f','coord','normal','albedo')])
flame=ctx.program(vertex_shader="""#version 330
in vec4 nozzle; in vec2 st; out vec2 uv;
uniform float thrust;"""+transform+"""
void main(){
   vec4 center=project(nozzle.xyz);
   vec2 axis=normalize((R*vec3(0.,0.,-1.)).xy);
   vec2 tip=vec2(axis.y,-axis.x);
   vec2 v=tip*st.x+axis*st.y;
   gl_Position=center+vec4(scale*nozzle.w*v*vec2(.49861,-1.),-.001,0.);
   uv=st;
}""",fragment_shader="""#version 330
in vec2 uv;out vec4 frag;uniform float thrust,clock;
void main(){
   float a=length(uv);
   float trail=exp(-uv.x*uv.x*(1.28+.32*abs(uv.y)))*smoothstep(-.4,.74,uv.y)*exp(-abs(uv.y)/(.85+3.7*thrust));
   vec3 tint=vec3(.05,.46,1.28)*(exp(-1.14*a)+1.4*trail);
   tint+=vec3(.97,1.,1.)*(exp(-a*a*2.9)+.49*trail);
   tint+=vec3(.16,.56,1.)*exp(-abs(uv.y)*14.-abs(uv.x)*.47)*.44;
   frag=vec4(tint*(.94+.08*sin(clock*37.)),1.);
}""")
exhaust=ctx.vertex_array(flame,[(ctx.buffer(np.array([[*j,x,y] for j in jets for x,y in [(-6,-5),(6,-5),(6,21),(-6,-5),(6,21),(-6,21)]],'f4').tobytes()),'4f 2f','nozzle','st')])
def step(a,b,t):
    v=max(0.,min(1.,(t-a)/(b-a)))
    return v*v*(3.-2.*v)
def draw(t,roll,zoom,throttle,age,blue,rings,landing,boost=-1.):
    ctx.disable(gl.DEPTH_TEST|gl.BLEND)
    buf.clear()
    for k,v in zip(['T','roll','zoom','throttle','elapsed','blue','rings','landing'],[t,roll,zoom,throttle,age,blue,rings,landing]):bg[k].value=v
    screen.render(gl.TRIANGLES,vertices=3)
    if age>0:
        u=step(0.,.97,age)
        v=step(.73,2.83,age)
        settle=step(2.94,5.84,age)
        kick=step(0.,.48,boost)*(1.-step(.48,2.1,boost)) if age>3. else 0.
        theta=.29+.18*u-.26*v+.16*settle+.033*sin(t*2.)
        yaw=.58+.41*kick-.41*u-.21*v+.38*settle
        bank=-.45+.6*kick+.73*u-.35*v-.17*settle+.159*sin(t*1.24)
        c,s=cos(theta),sin(theta)
        a,b=cos(yaw),sin(yaw)
        d,e=cos(bank),sin(bank)
        mat=np.array([[d,-e,0],[e,d,0],[0,0,1]])@np.array([[1,0,0],[0,c,s],[0,-s,c]])@np.array([[a,0,b],[0,1,0],[-b,0,a]])
        scale=(.57+.087*kick-.156*u-.287*v+.137*settle)*(1.+.045*sin(t*1.91))
        pos=(.19+.23*u+.057*v-.38*settle+.097*cos(t*1.42),-1.43+1.24*u+.21*v-.355*settle+.063*sin(t*1.86))
        for prog in (model,flame):
            prog['R'].write(mat.T.astype('f4').tobytes())
            prog['scale'].value=scale
            prog['position'].value=pos
        ctx.enable(gl.DEPTH_TEST)
        mesh.render(gl.TRIANGLES)
        ctx.disable(gl.DEPTH_TEST)
        ctx.enable(gl.BLEND)
        ctx.blend_func=gl.ONE,gl.ONE
        flame['thrust'].value=1.-.91*settle+.87*kick
        flame['clock'].value=t
        exhaust.render(gl.TRIANGLES)
    return buf.read(components=4,alignment=1)
if len(sys.argv)>1:
    from PIL import Image
    imgs=[]
    for a in (-1,.84,1.45,2.35,3.9,6.6,14.,19.5):
        im=Image.frombytes('RGBA',(w,h),draw(8+a,0,0,0,a,float(a>8.),float(a>17.),step(1.5,2.7,a))).convert('RGB')
        im.resize((510,254)).save('test'+str(a)+'.jpg')
        imgs.append(np.array(im.resize((474,236))))
    Image.fromarray(np.vstack([np.hstack(imgs[i:i+2]) for i in range(0,8,2)])).save("check.jpg")
    tick=time.monotonic()
    for i in range(40):draw(19+i/30,0.,0.,0.,19+i/30,1.,1.,1.)
    print((time.monotonic()-tick)/40)
else:
    for s in sys.stdin:
        sys.stdout.buffer.write(draw(*json.loads(s)))
        sys.stdout.buffer.flush()
