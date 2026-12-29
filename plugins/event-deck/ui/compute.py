"""Procedural courier, wingmen and hostiles. Local space is +Z forward and +Y dorsal."""
import json
import sys
from math import cos, pi, sin

import moderngl as gl
import numpy as np

HERE = __import__("pathlib").Path(__file__).parent
ctx = gl.create_standalone_context()
ctx.depth_func = ">"
w, h = 1440, 718

bg = ctx.program(
    vertex_shader="#version 330\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0.,1.);}",
    fragment_shader=(HERE / "warp.frag").read_text(encoding="utf-8"),
)
screen = ctx.vertex_array(bg, [])
buf = ctx.simple_framebuffer((w, h), components=4)
depth_rb = ctx.depth_renderbuffer((w, h))
target = ctx.framebuffer(color_attachments=buf.color_attachments, depth_attachment=depth_rb)
target.use()

tex = ctx.texture(
    (512, 512), 1, np.random.default_rng(42).integers(0, 255, (512, 512), dtype=np.uint8).tobytes()
)
tex.use(0)
bg["rnd"].value = 0
bg["res"].value = w, h

V = []
ivory = (0.76, 0.85, 0.96)
gray = (0.33, 0.435, 0.56)
dark = (0.044, 0.088, 0.14)
edge = (0.105, 0.18, 0.28)
fire = (1.0, 0.248, 0.041)
cyan = (0.09, 2.1, 3.8)
core = (3.0, 5.0, 6.0)


def tri(a, b, c, col):
    normal = np.cross(np.subtract(b, a), np.subtract(c, a))
    normal /= max(np.linalg.norm(normal), 1.0e-7)
    for pos in (a, b, c):
        V.append([*pos, *normal, *col])


def quad(a, b, c, d, col):
    tri(a, b, c, col)
    tri(a, c, d, col)


def tube(x, y, segments, n=10):
    last = None
    for z, rx, ry, dy, col in segments:
        ring = [(x + rx * cos(a), y + dy + ry * sin(a), z) for a in ((k + 0.5) * 2 * pi / n for k in range(n))]
        if last:
            for i in range(n):
                quad(last[i - 1], last[i], ring[i], ring[i - 1], col)
        last = ring


def plate(corners, thick, c, side=edge):
    lo = [(x, y - thick, z) for x, y, z in corners]
    for i in range(2, len(corners)):
        tri(corners[0], corners[i - 1], corners[i], c)
        tri(lo[0], lo[i - 1], lo[i], side)
    for i in range(len(corners)):
        quad(corners[i - 1], corners[i], lo[i], lo[i - 1], side)


tube(0, 0, [(-0.95, 0.0, 0.0, 0.0, dark), (-0.95, 0.275, 0.154, 0.0, edge), (-0.62, 0.341, 0.195, 0.0, gray), (-0.55, 0.346, 0.202, 0.0, dark), (0.17, 0.28, 0.18, 0.025, ivory), (0.22, 0.273, 0.181, 0.024, fire), (0.78, 0.172, 0.120, 0.0, gray), (1.59, 0.05, 0.052, 0.0, ivory), (1.72, 0.0, 0.0, 0.0, dark)], 8)
tube(0, 0.153, [(-0.41, 0.03, 0.0, 0.0, gray), (-0.23, 0.158, 0.115, 0.029, gray), (0.025, 0.16, 0.135, 0.04, dark), (0.47, 0.1, 0.082, 0.01, (0.075, 0.26, 0.45)), (0.72, 0.035, 0.01, -0.05, dark)], 8)
tube(0, 0.224, [(-0.67, 0.022, 0.015, 0.0, dark), (-0.26, 0.022, 0.015, 0.05, cyan)], 6)
jets = []
for s in (-1, 1):
    def wing(coords, y, thick, color):
        plate([(s * x, y + (x - 0.2) * 0.072, z) for x, z in coords], thick, color)

    wing([(0.11, 0.87), (0.58, 0.14), (1.41, -0.98), (1.02, -0.86), (0.26, -0.674)], 0.003, 0.094, gray)
    wing([(0.23, 0.71), (0.68, 0.0), (1.34, -0.9), (1.1, -0.8), (0.2, -0.478)], 0.021, 0.02, ivory)
    wing([(0.24, 0.35), (0.77, -0.18), (1.12, -0.79), (0.91, -0.73)], 0.035, 0.015, edge)
    wing([(0.81, -0.19), (0.95, -0.39), (1.22, -0.85), (1.14, -0.83)], 0.043, 0.009, fire)
    wing([(0.29, 0.2), (0.76, -0.28), (0.9, -0.73), (0.32, -0.57)], 0.028, 0.018, gray)
    wing([(0.29, -0.58), (0.91, -0.755), (0.91, -0.782), (0.29, -0.615)], 0.028, 0.015, cyan)
    wing([(1.35, -0.84), (1.51, -1.15), (1.3, -1.06), (1.14, -0.73)], 0.012, 0.052, edge)
    for i in range(7):
        x = 0.608 + 0.047 * i
        wing([(x, -0.471 - i * 0.017), (x + 0.018, -0.48 - i * 0.017), (x + 0.052, -0.574 - i * 0.017), (x + 0.018, -0.568 - i * 0.017)], 0.053, 0.019, dark)
    for x, y, z, r in [(s * 0.404, 0.026, -1.09, 0.171), (s * 0.99, 0.044, -0.907, 0.069)]:
        jets.append((x, y, z, r))
        tube(x, y, [
            (z, 0.0, 0.0, 0.0, core), (z, r * 0.63, r * 0.63, 0.0, core), (z, r * 0.81, r * 0.81, 0.0, cyan),
            (z - 0.023, r * 0.95, r * 0.95, 0.0, dark), (z + 0.042, r, r, 0.0, gray), (z + 0.073, r, r, 0.0, dark),
            (z + 0.17, 1.09 * r, 1.09 * r, 0.0, edge), (z + 0.21, 1.14 * r, 1.14 * r, 0.0, fire),
            (z + 3.46 * r, 1.05 * r, 1.05 * r, 0.01, ivory), (z + 6.6 * r, 0.59 * r, 0.59 * r, 0.03, gray),
            (z + 8.8 * r, 0.0, 0.0, 0.04, dark),
        ], 12)
    plate([(s * 0.36, 0.153, -0.75), (s * 0.368, 0.16, -0.05), (s * 0.629, 0.62, -0.693), (s * 0.7, 0.678, -1.12)], 0.04, edge)
    plate([(s * 0.388, 0.165, -0.758), (s * 0.388, 0.18, -0.21), (s * 0.64, 0.605, -0.79), (s * 0.682, 0.664, -1.061)], 0.026, ivory)
    plate([(s * 0.64, 0.601, -0.738), (s * 0.634, 0.61, -0.71), (s * 0.704, 0.694, -1.12)], 0.02, fire)
    wing([(1.36, -0.96), (1.39, -1.006), (1.43, -1.089), (1.36, -1.044)], 0.025, 0.018, cyan)
for x in (-0.125, 0.125):
    jets.append((x, -0.019, -0.977, 0.087))
    tube(x, -0.019, [(-0.982, 0.0, 0.0, 0.0, core), (-0.982, 0.076, 0.067, 0.0, core), (-0.979, 0.092, 0.084, 0.0, cyan), (-0.977, 0.106, 0.099, 0.0, edge), (-0.75, 0.121, 0.121, 0.0, dark)], 10)

transform = """
uniform mat3 R; uniform vec2 position; uniform float scale, zBias;
vec4 project(vec3 p){
    vec3 n=R*p;
    float d=1.+n.z*.115;
    // +Z 指向远处，越过机翼的机头应缩小。反向深度缓冲中，近处的喷口深度更大。
    return vec4((position.xy+scale*n.xy)*vec2(.49861,-1.), zBias*d - n.z*.11*max(scale,0.001), d);
}"""
model = ctx.program(
    vertex_shader="in vec3 coord,normal,albedo; out vec3 shade; uniform vec3 meshTint; uniform float enemyHeat;"
    .replace("in vec3", "#version 330\nin vec3") + transform
    + """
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
    shade*=meshTint;
    shade+=enemyHeat*vec3(1.55,.14,.04)*pow(1.-abs(n.z),2.4);
}""",
    fragment_shader="#version 330\nin vec3 shade;out vec4 frag;void main(){frag=vec4(shade,1.);}",
)
mesh = ctx.vertex_array(model, [(ctx.buffer(np.array(V, "f4").tobytes()), "3f 3f 3f", "coord", "normal", "albedo")])

flame = ctx.program(
    vertex_shader="#version 330\nin vec4 nozzle; in vec2 st; out vec2 uv;\nuniform float thrust;" + transform
    + """
void main(){
   vec4 center=project(nozzle.xyz);
   vec4 ahead=project(nozzle.xyz+vec3(0.,0.,1.));
   vec2 back=(center.xy/center.w-ahead.xy/ahead.w)*vec2(1./.49861,-1.);
   vec2 axis=length(back)>1e-5 ? normalize(back) : vec2(0.,-1.);
   vec2 tip=vec2(axis.y,-axis.x);
   vec2 v=tip*st.x+axis*st.y;
   gl_Position=center+vec4(scale*nozzle.w*v*vec2(.49861,-1.),0.,0.);
   uv=st;
}""",
    fragment_shader="#version 330\nin vec2 uv;out vec4 frag;uniform float thrust,clock;uniform vec3 jetCol;"
    + """
void main(){
   float a=length(uv);
   float trail=exp(-uv.x*uv.x*(1.28+.32*abs(uv.y)))*smoothstep(-.4,.74,uv.y)*exp(-abs(uv.y)/(.85+3.7*thrust));
   vec3 tint=jetCol*(exp(-1.14*a)+1.4*trail)*0.5;
   tint+=vec3(.97,1.,1.)*(exp(-a*a*2.9)+.49*trail)*(jetCol.r>1.8?.55:1.0);
   frag=vec4(tint*(.94+.08*sin(clock*37.)),1.);
}""",
)

jet_pts = [[*j, x, y] for j in jets for x, y in [(-6, -5), (6, -5), (6, 21), (-6, -5), (6, 21), (-6, 21)]]
exhaust = ctx.vertex_array(flame, [(ctx.buffer(np.array(jet_pts, "f4").tobytes()), "4f 2f", "nozzle", "st")])


def step(a, b, t):
    v = max(0.0, min(1.0, (t - a) / (b - a)))
    return v * v * (3.0 - 2.0 * v)


HEADER_BYTES = 256


def to_pos(fx, fy, mat=None, scale=0.2):
    gx_t = 2.0 * float(fx) - 1.0
    gy_t = 2.0 * float(fy) - 1.0
    if mat is None:
        mat = np.eye(3)
    n_off = mat @ np.array([0.0, 0.0, -0.6])
    d_eff = 1.0 + float(n_off[2]) * 0.115
    return (float(gx_t * d_eff / 0.49861 - scale * n_off[0]), float(-gy_t * d_eff - scale * n_off[1]))


def _ship_mat(theta, yaw, bank, look=None):
    c, sg = cos(theta), sin(theta)
    a, b = cos(yaw), sin(yaw)
    d, e = cos(bank), sin(bank)
    rot = np.array([[d, -e, 0], [e, d, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, c, sg], [0, -sg, c]]) @ np.array([[a, 0, b], [0, 1, 0], [-b, 0, a]])
    return (look @ rot) if look is not None else rot


def _project_px(mat, pos, scale, pt=None):
    if pt is None:
        pt = (0.0, 0.0, -0.6)
    n = mat @ np.asarray(pt, "f4")
    d = 1.0 + float(n[2]) * 0.115
    gx = (float(pos[0]) + scale * float(n[0])) * 0.49861 / d
    gy = -(float(pos[1]) + scale * float(n[1])) / d
    # 标定: QImage row0 对应 uv.y=+1，而 vertex y>0 使 gy 负 => row 靠上 => row=(1+gy)*h/2
    col = (gx + 1.0) * 0.5 * w
    row = (1.0 + gy) * 0.5 * h
    return [round(max(0.0, min(w - 1.0, col)), 1), round(max(0.0, min(h - 1.0, row)), 1)]


_CUR_CLOCK = [0.0]


def render_ship(mat, pos, scale, jetcol, tint=(1.0, 1.0, 1.0), heat=0.0, thrust=1.0, depth_bias=0.05):
    m = mat.T.copy().astype("f4")
    for prog in (model, flame):
        prog["R"].write(m.tobytes())
        prog["scale"].value = float(scale)
        prog["position"].value = (float(pos[0]), float(pos[1]))
        prog["zBias"].value = float(depth_bias)
    model["meshTint"].value = tuple(float(v) for v in tint)
    model["enemyHeat"].value = float(heat)
    # 实体阶段：禁用加法混合，避免把已画过的机舰再叠白
    ctx.disable(gl.BLEND)
    ctx.enable(gl.DEPTH_TEST)
    ctx.depth_mask = True
    mesh.render(gl.TRIANGLES)
    model["enemyHeat"].value = 0.0
    # 尾焰阶段：透明加性叠加，不写深度缓冲
    ctx.depth_mask = False
    ctx.disable(gl.DEPTH_TEST)
    ctx.enable(gl.BLEND)
    ctx.blend_func = gl.ONE, gl.ONE
    flame["clock"].value = float(_CUR_CLOCK[0])
    flame["thrust"].value = float(thrust)
    flame["jetCol"].value = tuple(float(v) for v in jetcol)
    exhaust.render(gl.TRIANGLES)
    ctx.depth_mask = True
    ctx.blend_func = gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA


def _quad_fx(fx, key, default=(1.0,)):
    val = fx.get(key, default)
    if not isinstance(val, (list, tuple)):
        val = [val]
    seq = [float(v) for v in list(val)[:4]]
    return tuple(seq + [float(default[0])] * (4 - len(seq)))


def draw(t, roll, zoom, throttle, age, blue, rings, landing, boost=-1.0, fx=None):
    fx = fx or {}
    _CUR_CLOCK[0] = float(t)
    ctx.disable(gl.DEPTH_TEST)
    ctx.disable(gl.BLEND)
    target.use()
    target.clear(color=(0.0, 0.0, 0.0, 1.0), depth=0.0)

    # 视差用轻微滚动+轻微偏移实现背景跟随，保持 warped backdrop 与飞船同向
    pax, pay = float(fx.get("look_x", 0.0)), float(fx.get("look_y", 0.0))
    for k, v in zip(["T", "roll", "zoom", "throttle", "elapsed", "blue", "rings", "landing"],
                    [t, roll + pax * 0.22, zoom, throttle, age, blue, rings, landing]):
        bg[k].value = v
    for k, v in zip(
        ["green", "violet", "auroraAmt", "rgbFlow", "shieldAmt", "pulseT", "novaT", "moonAmt", "ufoAge", "ufoAmt", "ringAlpha", "planetAmt"],
        [
            float(fx.get("green", 0.0)), float(fx.get("violet", 0.0)),
            float(fx.get("aurora", 0.0)), float(fx.get("flows", 0.0)),
            float(fx.get("shield", 0.0)), float(fx.get("pulse", -1.0)),
            float(fx.get("nova", -1.0)), float(fx.get("moon", 0.0)),
            float(fx.get("ufo_age", -1.0)), float(fx.get("ufo", 0.0)),
            float(fx.get("ring_alpha", rings)), float(fx.get("planet", rings)),
        ],
    ):
        bg[k].value = v
    met = list(fx.get("meteor", []))[:4] if isinstance(fx.get("meteor", []), (list, tuple)) else [fx.get("meteor")]
    seeds = fx.get("meteor_seed", [3.7])
    if not isinstance(seeds, (list, tuple)):
        seeds = [seeds]
    ma = [-1.0] * 4
    ms = [1.0] * 4
    for i, a in enumerate(met):
        try:
            age_m = float(a)
        except (TypeError, ValueError):
            continue
        ma[i] = age_m
        ms[i] = float(seeds[i % len(seeds)]) + i * 17.31
    bg["meteorAge"].value = tuple(ma)
    bg["meteorSeed"].value = tuple(ms)
    bg["meteorSpeed"].value = _quad_fx(fx, "speeds", (1.0,))
    bg["meteorLife"].value = _quad_fx(fx, "lifes", (1.0,))
    npx, npy = (fx.get("nova_pos", (0.42, 0.18)))[:2]
    bg["novaPos"].value = (float(npx), float(npy))
    ufx, ufy = (fx.get("ufo_pos", (0.35, 0.52)))[:2]
    bg["ufoPos"].value = (float(ufx), float(ufy))

    screen.render(gl.TRIANGLES, vertices=3)

    pulse = float(fx.get("pulse", -1.0))
    has_hero = age > 0 or 0 <= pulse < 3.5
    combat = max(0.0, min(1.0, float(fx.get("combat", 0.0))))
    entries = []
    look_rot = None
    if abs(pax) + abs(pay) > 0.0005:
        cx, sx = cos(pay * 0.35), sin(pay * 0.35)
        cy, sy = cos(pax * 0.35), sin(pax * 0.35)
        look_rot = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])

    combat_level = max(0.0, min(1.0, float(fx.get('combat', 0.0))))
    combat_on = combat_level > 0.02
    if combat_on:
        for k in range(2):
            side = -1.0 if k == 0 else 1.0
            fx_ = 0.38 + side * (0.24 + 0.02 * sin(t * 1.8 + k * 2.0))
            fy_ = 0.52 + side * 0.12 + 0.03 * cos(t * 2.1 + k)
            sc = 0.13
            yaw_s = 0.88 + side * 0.05 + 0.08 * sin(t * 1.7 + k)
            th0 = -0.08 + 0.04 * sin(t * 2.3 + k)
            bk = 0.1 * sin(t * 2.5 + k)
            mat = _ship_mat(th0, yaw_s, bk, look_rot)
            pos = to_pos(fx_, fy_, mat, sc)
            entries.append(("ally", k, mat, pos, sc, (0.06, 1.7, 3.2), (0.78, 1.1, 1.4), 0.0, 1.25, -0.04 + 0.003 * k))
        lanes = [
            (True, 0.20, 0.36),   # (左向右, 高度带, 速度)
            (False, 0.13, 0.32),  # (右向左, 高度带, 速度)
            (True, 0.34, 0.40),
            (False, 0.29, 0.27),
            (True, 0.78, 0.38),   # 右下折返
        ]
        for k, (l2r, base_fy, rate) in enumerate(lanes):
            ph = t * (1.15 + 0.13 * k) + k * 1.7
            pc0 = (t * rate + k * 0.22) % 1.0
            fx_ = (0.10 + 0.80 * pc0) if l2r else (0.90 - 0.80 * pc0)
            fy_ = base_fy + 0.035 * sin(ph * 1.5)
            near_k = max(0.2, sin(pc0 * pi))
            sc = 0.10 + 0.15 * near_k * near_k
            yaw_s = (0.95 if l2r else -2.16) + 0.12 * sin(ph * 2.1)
            th0 = (0.10 if l2r else 0.08) + 0.08 * sin(ph * 2.5)
            bank = (0.3 if l2r else -0.3) * sin(ph * 2.8 + k)
            mat = _ship_mat(th0, yaw_s, bank, look_rot)
            pos = to_pos(fx_, fy_, mat, sc)
            zbi = 0.12 if k == 4 else (-0.03 - 0.004 * k)
            entries.append(("enemy", k, mat, pos, sc, (4.5, 0.32, 0.06), (0.95, 0.40, 0.46), 0.6, 1.25 + 0.25 * sin(ph * 6.0), zbi))

    hero_pos, hero_sc, hero_mat = (0.0, 0.0), 0.5, None
    if has_hero:
        amt_a = float(age) if age > 0 else 10.0
        u = step(0.0, 0.97, amt_a)
        v = step(0.73, 2.83, amt_a)
        settle = step(2.94, 5.84, amt_a)
        kick_eff = boost
        if 0 <= pulse < (kick_eff if kick_eff >= 0 else 999):
            kick_eff = pulse
        kick = step(0.0, 0.48, max(kick_eff, 0.0)) * (1.0 - step(0.48, 2.1, max(kick_eff, 0.0))) if (float(age) > 3.0 or pulse >= 0) else 0.0
        # 尾随镜头。跃迁时向前方隧道中心收拢，助推只改变距离和尾焰，不横甩机头。
        hero_sc = (0.51 - 0.184 * u - 0.205 * v + 0.165 * settle - 0.026 * kick) * (1.0 + 0.025 * sin(t * 1.91))
        orig_pos = (
            0.12 + 0.022 * cos(t * 1.42) + 0.04 * pax,
            -1.32 + 1.01 * u + 0.31 * v - 0.36 * settle + 0.057 * kick + 0.022 * sin(t * 1.86),
        )
        theta = 0.47 - 0.11 * v + 0.13 * settle + 0.022 * sin(t * 2.0) + 0.12 * pay
        # 抵消偏离画面中心产生的透视偏转。绕机身自身的 +Z 滚转，保持航向不变。
        yaw = 0.115 * orig_pos[0] * cos(theta) / hero_sc + 0.116 * pax
        bank = 0.055 * sin(t * 1.24) - 0.28 * pax + 0.09 * (u - v)
        hero_mat = _ship_mat(theta, yaw, 0.0) @ _ship_mat(0.0, 0.0, bank)
        entries.append(("hero", 0, hero_mat, orig_pos, hero_sc, (0.05, 0.46, 1.28), (1.0, 1.0, 1.0), 0.0, 1.0 - 0.91 * settle + 0.87 * kick, 0.09))

    for e in entries:
        _, _, mat, pos, sc, jc, tint, heat, thr, zb = e
        render_ship(mat, pos, sc, jc, tint, heat, thr, zb)

    ships_out = []
    for side, lane, mat, pos, sc, *_ in entries:
        nose = _project_px(mat, pos, sc, (0.0, 0.0, 1.6))
        tailp = _project_px(mat, pos, sc, (0.0, 0.0, -1.2))
        mid = _project_px(mat, pos, sc)
        radius_px = max(14.0, sc * 235.0)
        ships_out.append({"side": side, "lane": lane, "nose": nose, "tail": tailp, "xy": mid, "r": round(radius_px, 1)})

    # 紧凑二进制帧头：count(1) + 每艘 [side_tag(1), x(u16), y(u16), r_px(u8)] -> 67 字节以内，永不被截断
    import struct
    buf_hdr = bytearray([min(len(ships_out), 32) & 0xFF])
    tags = {"hero": 0, "enemy": 1, "ally": 2}
    for sh in ships_out[:32]:
        xx = max(0, min(w - 1, int(round(sh["xy"][0]))))
        yy = max(0, min(h - 1, int(round(sh["xy"][1]))))
        rr = max(1, min(250, int(round(sh["r"]))))
        buf_hdr.extend(struct.pack("<BHHB", tags.get(sh["side"], 1), xx, yy, rr))
    packed = bytes(buf_hdr[:HEADER_BYTES]).ljust(HEADER_BYTES, b"\x00")
    return packed + target.read(components=4, alignment=1)


if __name__ == "__main__":
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        data = json.loads(raw)
        if isinstance(data, dict):
            b = data.get("base") or []
            frame = draw(*b[:9], fx=data.get("fx") or {})
        else:
            frame = draw(*data[:10])
        sys.stdout.buffer.write(frame)
        sys.stdout.buffer.flush()
