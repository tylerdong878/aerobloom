"""GPU renderer: offscreen OpenGL (moderngl), read back as an RGB numpy frame."""
import math
import sys
import time
from datetime import datetime, timedelta

import moderngl
import numpy as np

from . import seasons, world

FOV = 70
SUN = np.array([0.45, -0.55, 0.62], "f4") / np.linalg.norm([0.45, -0.55, 0.62])
SHADOW_SIZE = 2048
SHADOW_RANGE = 14.0  # m around the drone
MATERIALS = {"default": 0, "wood": 1, "soil": 2, "leaf": 3, "bark": 4, "plastic": 5, "metal": 6, "paint": 7,
             "roof": 8, "ground": 9, "unlit": 10, "blade": 11, "petal": 12, "glass": 13, "rubber": 14,
             "prop": 15}
MAX_AO = 64



def _perspective(fovy, aspect, near, far):
    f = 1 / math.tan(fovy / 2)
    m = np.zeros((4, 4), "f4")
    m[0, 0], m[1, 1] = f / aspect, f
    m[2, 2], m[2, 3] = (far + near) / (near - far), 2 * far * near / (near - far)
    m[3, 2] = -1
    return m


def _ortho(half, near, far):
    m = np.eye(4, dtype="f4")
    m[0, 0] = m[1, 1] = 1 / half
    m[2, 2], m[2, 3] = -2 / (far - near), -(far + near) / (far - near)
    return m


def _lookat(eye, target, up=(0, 0, 1)):
    eye = np.asarray(eye, "f4")
    f = np.asarray(target, "f4") - eye
    f /= np.linalg.norm(f)
    s = np.cross(f, up)
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4, dtype="f4")
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[0, 3], m[1, 3], m[2, 3] = -s @ eye, -u @ eye, f @ eye
    return m


def _T(x, y, z):
    m = np.eye(4, dtype="f4")
    m[:3, 3] = (x, y, z)
    return m


def _S(x, y, z):
    return np.diag([x, y, z, 1]).astype("f4")


def _R(axis, a):
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4, dtype="f4")
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[axis]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def _gl(m):
    return np.ascontiguousarray(m.T, "f4").tobytes()




def _box_mesh():
    faces = [
        ((0, 0, 1), [(-.5, -.5, 1), (.5, -.5, 1), (.5, .5, 1), (-.5, .5, 1)]),
        ((0, 0, -1), [(-.5, .5, 0), (.5, .5, 0), (.5, -.5, 0), (-.5, -.5, 0)]),
        ((0, -1, 0), [(-.5, -.5, 0), (.5, -.5, 0), (.5, -.5, 1), (-.5, -.5, 1)]),
        ((0, 1, 0), [(.5, .5, 0), (-.5, .5, 0), (-.5, .5, 1), (.5, .5, 1)]),
        ((-1, 0, 0), [(-.5, .5, 0), (-.5, -.5, 0), (-.5, -.5, 1), (-.5, .5, 1)]),
        ((1, 0, 0), [(.5, -.5, 0), (.5, .5, 0), (.5, .5, 1), (.5, -.5, 1)]),
    ]
    return np.array([(*q[i], *n) for n, q in faces for i in (0, 1, 2, 0, 2, 3)], "f4")


def _wedge_mesh():
    k = 1 / math.sqrt(1.25)
    v = []
    for sgn in (-1, 1):
        n = (0, sgn * k, .5 * k)
        q = [(-.5, sgn * .5, 0), (.5, sgn * .5, 0), (.5, 0, 1), (-.5, 0, 1)]
        v += [(*q[i], *n) for i in (0, 1, 2, 0, 2, 3)]
    for sgn in (-1, 1):
        v += [(sgn * .5, -.5, 0, sgn, 0, 0), (sgn * .5, .5, 0, sgn, 0, 0), (sgn * .5, 0, 1, sgn, 0, 0)]
    q = [(-.5, -.5, 0), (-.5, .5, 0), (.5, .5, 0), (.5, -.5, 0)]
    v += [(*q[i], 0, 0, -1) for i in (0, 1, 2, 0, 2, 3)]
    return np.array(v, "f4")


def _ring(seg):
    return [(math.cos(2 * math.pi * i / seg), math.sin(2 * math.pi * i / seg)) for i in range(seg + 1)]


def _cyl_mesh(seg=28):
    v, r = [], _ring(seg)
    for (c0, s0), (c1, s1) in zip(r, r[1:]):
        a, b = (.5 * c0, .5 * s0), (.5 * c1, .5 * s1)
        v += [(*a, 0, c0, s0, 0), (*b, 0, c1, s1, 0), (*b, 1, c1, s1, 0),
              (*a, 0, c0, s0, 0), (*b, 1, c1, s1, 0), (*a, 1, c0, s0, 0)]
        v += [(0, 0, 1, 0, 0, 1), (*a, 1, 0, 0, 1), (*b, 1, 0, 0, 1)]
        v += [(0, 0, 0, 0, 0, -1), (*b, 0, 0, 0, -1), (*a, 0, 0, 0, -1)]
    return np.array(v, "f4")


def _cone_mesh(seg=24):
    v, r = [], _ring(seg)
    k = 1 / math.sqrt(1.25)
    for (c0, s0), (c1, s1) in zip(r, r[1:]):
        a, b = (.5 * c0, .5 * s0), (.5 * c1, .5 * s1)
        cm, sm = (c0 + c1) / 2, (s0 + s1) / 2
        v += [(*a, 0, c0 * k, s0 * k, .5 * k), (*b, 0, c1 * k, s1 * k, .5 * k), (0, 0, 1, cm * k, sm * k, .5 * k)]
        v += [(0, 0, 0, 0, 0, -1), (*b, 0, 0, 0, -1), (*a, 0, 0, 0, -1)]
    return np.array(v, "f4")


def _sphere_mesh(lat=16, lon=24):
    def p(i, j):
        th, ph = math.pi * i / lat, 2 * math.pi * j / lon
        n = (math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), math.cos(th))
        return (.5 * n[0], .5 * n[1], .5 + .5 * n[2], *n)
    v = []
    for i in range(lat):
        for j in range(lon):
            a, b, c, d = p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)
            v += [a, b, c, a, c, d]
    return np.array(v, "f4")


def _blade_mesh(nl=7):
    """A leaf: base at the origin, tip at y=1, width 1 at its widest, folded along
    the midrib (V shape) and drooping toward the tip. Rendered double-sided."""
    width = lambda t: 0.5 * math.sin(math.pi * t) ** 0.7 * (1 - 0.2 * t)
    pos = lambda t, u: (u * width(t), t, abs(u) * width(t) * 0.35 - 0.22 * t * t)
    v = []
    for i in range(nl):
        t0, t1 = i / nl, (i + 1) / nl
        for u0, u1 in ((-1, 0), (0, 1)):
            a, b, c, d = pos(t0, u0), pos(t0, u1), pos(t1, u1), pos(t1, u0)
            for tri in ((a, b, c), (a, c, d)):
                n = np.cross(np.subtract(tri[1], tri[0]), np.subtract(tri[2], tri[0]))
                n = n / (np.linalg.norm(n) or 1)
                if n[2] < 0:
                    n = -n
                v += [(*q, *n) for q in tri]
    return np.array(v, "f4")


def _spow(v, e):
    return math.copysign(abs(v) ** e, v)


def _rbox_mesh(e=0.3, lat=14, lon=28):
    """Rounded box (superellipsoid) filling the unit box."""
    def p(i, j):
        th, ph = -math.pi / 2 + math.pi * i / lat, -math.pi + 2 * math.pi * j / lon
        ct, st, cp, sp = math.cos(th), math.sin(th), math.cos(ph), math.sin(ph)
        pos = (.5 * _spow(ct, e) * _spow(cp, e), .5 * _spow(ct, e) * _spow(sp, e), .5 + .5 * _spow(st, e))
        n = np.array([_spow(ct, 2 - e) * _spow(cp, 2 - e), _spow(ct, 2 - e) * _spow(sp, 2 - e), _spow(st, 2 - e)])
        return (*pos, *(n / (np.linalg.norm(n) or 1)))
    v = []
    for i in range(lat):
        for j in range(lon):
            a, b, c, d = p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)
            v += [a, b, c, a, c, d]
    return np.array(v, "f4")


def _torus_mesh(tube=0.045, seg=40, side=12):
    """Ring filling the unit box: outer radius .5, radial tube thickness `tube`."""
    big = 0.5 - tube
    def p(i, j):
        u, w = 2 * math.pi * i / seg, 2 * math.pi * j / side
        cu, su, cw, sw = math.cos(u), math.sin(u), math.cos(w), math.sin(w)
        r = big + tube * cw
        n = np.array([cw / tube * cu, cw / tube * su, sw / 0.5])
        return (r * cu, r * su, .5 + .5 * sw, *(n / np.linalg.norm(n)))
    v = []
    for i in range(seg):
        for j in range(side):
            a, b, c, d = p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)
            v += [a, b, c, a, c, d]
    return np.array(v, "f4")


def _prop_mesh(n=10):
    """Two twisted blades spanning x in [-.5, .5]."""
    def section(t):
        s = 0.06 + 0.44 * t
        chord = (0.07 + 0.06 * math.sin(math.pi * min(1.0, t * 1.3))) * (1 - 0.6 * max(0.0, t - 0.85) / 0.15)
        twist = math.radians(30 - 20 * t)
        lead = (s, chord * 0.5 * math.cos(twist), chord * 0.5 * math.sin(twist))
        trail = (s, -chord * 0.5 * math.cos(twist), -chord * 0.5 * math.sin(twist))
        return lead, trail
    v = []
    for sgn in (1, -1):
        for i in range(n):
            (a, b), (d, c) = section(i / n), section((i + 1) / n)
            for corners in ((a, b, c), (a, c, d)):
                tri = [(sgn * x, sgn * y, z + 0.03) for x, y, z in corners]
                nrm = np.cross(np.subtract(tri[1], tri[0]), np.subtract(tri[2], tri[0]))
                nrm = nrm / (np.linalg.norm(nrm) or 1)
                if nrm[2] < 0:
                    nrm = -nrm
                v += [(*q, *nrm) for q in tri]
    return np.array(v, "f4")


def _ground_mesh(half=150):
    q = [(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)]
    return np.array([(*q[i], 0, 0, 1) for i in (0, 1, 2, 0, 2, 3)], "f4")



VS = """
#version 330
uniform mat4 u_model, u_viewproj, u_lightvp;
uniform mat3 u_normal;
uniform vec3 u_color;
uniform int u_mat;
in vec3 in_pos;
in vec3 in_normal;
out vec3 v_world, v_normal, v_local, v_color;
flat out int v_mat, v_kind, v_bed;
out float v_seed;
out vec4 v_light;
void main() {
    vec4 w = u_model * vec4(in_pos, 1.0);
    v_world = w.xyz;
    v_local = in_pos;
    v_normal = u_normal * in_normal;
    v_color = u_color;
    v_mat = u_mat;
    v_kind = 0;
    v_bed = -1;
    v_seed = 0.0;
    v_light = u_lightvp * w;
    gl_Position = u_viewproj * w;
}
"""

# The seasons move the static garden's vertices: leaves fall, crops grow and slump, grass
# flattens under snow. Each part scales toward its origin (a crop's is its plant's root).
DEFORM = """
uniform float u_trees, u_crop, u_flowers, u_fruit, u_senesce, u_dormant, u_snow;
uniform float u_dry[5];
float part_seed(vec3 o) { return fract(sin(dot(o, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
vec3 deform(vec3 pos, vec3 origin, int kind, int bed, float seed) {
    float scale = 1.0, droop = 0.0;
    if (kind == 1) scale = step(seed, u_trees) * (0.4 + 0.6 * smoothstep(0.0, 0.6, u_trees));
    else if (kind == 2) scale = smoothstep(0.2, 0.75, u_trees);
    else if (kind == 3) {
        pos.z = origin.z + (pos.z - origin.z) * (1.0 - 0.35 * u_dormant) * (1.0 - 0.85 * u_snow);
    } else if (kind >= 4) {
        scale = u_crop;
        if (kind == 5) scale *= step(seed, u_flowers);
        if (kind == 6) scale *= step(seed, u_fruit);
        droop = max(u_senesce * 0.5, bed >= 0 ? u_dry[bed] : 0.0);
    }
    vec3 rel = (pos - origin) * scale;
    if (droop > 0.0) rel.z = rel.z * (1.0 - 0.6 * droop) - droop * 0.5 * length(rel.xy);
    return origin + rel;
}
"""

VS_STATIC = """
#version 330
uniform mat4 u_viewproj, u_lightvp;
in vec3 in_pos, in_normal, in_color, in_local, in_origin;
in float in_mat, in_kind, in_bed;
out vec3 v_world, v_normal, v_local, v_color;
flat out int v_mat, v_kind, v_bed;
out float v_seed;
out vec4 v_light;
%(DEFORM)s
void main() {
    v_kind = int(in_kind + 0.5);
    v_bed = int(floor(in_bed + 0.5));
    v_seed = part_seed(in_origin);
    vec3 p = deform(in_pos, in_origin, v_kind, v_bed, v_seed);
    v_world = p;
    v_local = in_local;
    v_normal = in_normal;
    v_color = in_color;
    v_mat = int(in_mat + 0.5);
    v_light = u_lightvp * vec4(p, 1.0);
    gl_Position = u_viewproj * vec4(p, 1.0);
}
""" % {"DEFORM": DEFORM}

STATIC_DEPTH_VS = """
#version 330
uniform mat4 u_mvp;
in vec3 in_pos, in_origin;
in float in_kind, in_bed;
%(DEFORM)s
void main() {
    int kind = int(in_kind + 0.5);
    vec3 p = deform(in_pos, in_origin, kind, int(floor(in_bed + 0.5)), part_seed(in_origin));
    gl_Position = u_mvp * vec4(p, 1.0);
}
""" % {"DEFORM": DEFORM}

COMMON = """
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
    float s = 0.0, a = 0.5;
    for (int i = 0; i < 5; i++) { s += a * vnoise(p); p = p * 2.03 + 17.1; a *= 0.5; }
    return s;
}
float noise3(vec3 p) { return (vnoise(p.xy) + vnoise(p.yz + 31.7) + vnoise(p.zx + 57.3)) / 3.0; }
vec3 to_linear(vec3 c) { return pow(c, vec3(2.2)); }
"""

FS = """
#version 330
uniform vec3 u_sun, u_eye, u_fog;
uniform float u_alpha;
uniform sampler2D u_shadow;
uniform vec4 u_ao[%(MAX_AO)d];
uniform int u_nao;
uniform vec4 u_paths[8];
uniform int u_npaths;
// The sky and the season, from conditions()
uniform vec3 u_sun_col, u_sky_col, u_bounce;
uniform float u_shadow_k, u_fog_density, u_fog_start;
uniform float u_young, u_autumn, u_dormant, u_senesce, u_litter, u_snow, u_wet;
uniform float u_dry[5];
uniform vec3 u_trees_xyh[4];
uniform float u_weathered;  // 1 for the garden, 0 for the drone: no snow or rain on it
in vec3 v_world, v_normal, v_local, v_color;
flat in int v_mat, v_kind, v_bed;
in float v_seed;
in vec4 v_light;
out vec4 f_color;
%(COMMON)s

float lum(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
// Recolour keeping the brightness, so the shading and texture survive
vec3 tint(vec3 base, vec3 srgb, float k) {
    vec3 t = to_linear(srgb);
    return mix(base, t * lum(base) / max(lum(t), 1e-4), clamp(k, 0.0, 1.0));
}

const vec2 POISSON[16] = vec2[](
    vec2(-0.94, -0.40), vec2(0.95, -0.77), vec2(-0.09, -0.93), vec2(0.34, 0.29),
    vec2(-0.92, 0.46), vec2(-0.82, -0.88), vec2(0.97, 0.21), vec2(0.44, -0.39),
    vec2(-0.24, 0.99), vec2(0.03, 0.29), vec2(-0.66, 0.06), vec2(0.70, 0.71),
    vec2(-0.37, -0.42), vec2(0.17, -0.55), vec2(0.42, 0.88), vec2(-0.48, 0.71));

float shadow(vec3 n) {
    vec3 p = v_light.xyz / v_light.w * 0.5 + 0.5;
    if (p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0 || p.z > 1.0) return 1.0;
    float bias = max(0.0018 * (1.0 - dot(n, u_sun)), 0.0004);
    vec2 texel = 1.6 / vec2(textureSize(u_shadow, 0));
    float rot = hash(gl_FragCoord.xy) * 6.283;
    mat2 R = mat2(cos(rot), -sin(rot), sin(rot), cos(rot));
    float lit = 0.0;
    for (int i = 0; i < 16; i++)
        lit += (p.z - bias > texture(u_shadow, p.xy + R * POISSON[i] * texel).r) ? 0.0 : 1.0;
    return lit / 16.0;
}

float segdist(vec2 p, vec2 a, vec2 b) {
    vec2 ab = b - a;
    float t = clamp(dot(p - a, ab) / dot(ab, ab), 0.0, 1.0);
    return length(p - a - ab * t);
}

float contact_ao(vec2 p) {
    float ao = 1.0;
    for (int i = 0; i < u_nao; i++) {
        vec2 d = max(u_ao[i].xy - p, p - u_ao[i].zw);
        float dist = length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
        ao *= mix(0.55, 1.0, smoothstep(0.0, 0.45, dist));
    }
    return ao;
}

void main() {
    vec3 n = normalize(v_normal);
    vec3 base = to_linear(v_color);
    vec3 view = normalize(u_eye - v_world);
    float spec = 0.04, gloss = 16.0, ao = 1.0, translucency = 0.0;

    if (v_mat == 10) { f_color = vec4(base * 1.5, u_alpha); return; }
    float mirror = 0.0, porous = 0.0;

    if (v_mat == 9) {
        vec2 g = v_world.xy;
        float k = fbm(g * 0.35) * 0.7 + vnoise(g * 9.0) * 0.3;
        base = mix(to_linear(vec3(0.20, 0.33, 0.14)), to_linear(vec3(0.33, 0.47, 0.21)), k);
        base *= 0.88 + 0.24 * vnoise(g * 40.0);
        float dpath = 1e9;
        for (int i = 0; i < u_npaths; i++) dpath = min(dpath, segdist(g, u_paths[i].xy, u_paths[i].zw));
        float edge = 0.32 + 0.08 * vnoise(g * 3.0);
        float path = 1.0 - smoothstep(edge, edge + 0.08, dpath);
        base = tint(base, vec3(0.60, 0.54, 0.33), u_dormant * 0.8);
        float tree = 1e9;
        for (int i = 0; i < 4; i++) tree = min(tree, length(g - u_trees_xyh[i].xy) / u_trees_xyh[i].z);
        float fallen = u_litter * (1.0 - smoothstep(0.3, 1.5, tree)) * smoothstep(0.42, 0.62, vnoise(g * 11.0));
        float pick = hash(floor(g * 11.0));
        vec3 leaf = pick < 0.4 ? vec3(0.80, 0.55, 0.14) : pick < 0.75 ? vec3(0.72, 0.33, 0.10) : vec3(0.45, 0.28, 0.14);
        base = mix(base, to_linear(leaf) * (0.75 + 0.4 * vnoise(g * 60.0)), fallen);
        vec3 dirt = to_linear(vec3(0.52, 0.43, 0.32)) * (0.8 + 0.35 * vnoise(g * 25.0));
        base = mix(base, dirt, path);
        mirror = path * smoothstep(0.35, 0.9, u_wet) * smoothstep(0.5, 0.58, vnoise(g * 1.6 + 4.0));
        porous = 1.0;
        vec2 d = abs(fract(g - 0.5) - 0.5) / fwidth(g);
        float line = (1.0 - clamp(min(d.x, d.y), 0.0, 1.0)) * (1.0 - smoothstep(6.0, 14.0, length(g)));
        base = mix(base, base * 1.35 + 0.01, line * 0.35 * (1.0 - path));
        ao = contact_ao(g);
        spec = 0.02;
    } else if (v_mat == 1) {
        vec3 p = v_world;
        float along = abs(n.x) > 0.5 ? p.y : p.x;
        float plank = fract(p.z * 8.0 + (abs(n.z) > 0.5 ? along * 8.0 : 0.0));
        float grain = vnoise(vec2(along * 3.0, p.z * 40.0 + along * 0.5)) * 0.5 + vnoise(vec2(along * 20.0, p.z * 90.0)) * 0.2;
        base *= 0.75 + 0.4 * grain;
        base *= 0.82 + 0.18 * smoothstep(0.0, 0.08, plank) * smoothstep(1.0, 0.92, plank);
        gloss = 10.0;
        porous = 1.0;
    } else if (v_mat == 2) {
        float k = vnoise(v_world.xy * 30.0) * 0.6 + vnoise(v_world.xy * 7.0) * 0.4;
        base *= 0.6 + 0.7 * k;
        spec = 0.0;
        porous = 1.0;
    } else if (v_mat == 3) {
        vec3 p = v_world * 18.0;
        n = normalize(n + (vec3(vnoise(p.xy), vnoise(p.yz + 5.0), vnoise(p.zx + 9.0)) - 0.5) * 0.9);
        base *= 0.75 + 0.5 * noise3(v_world * 9.0);
        translucency = 0.35;
        spec = 0.03;
        gloss = 12.0;
    } else if (v_mat == 4) {
        base *= 0.6 + 0.6 * vnoise(vec2(atan(v_local.y, v_local.x) * 6.0, v_world.z * 3.0));
        n = normalize(n + (vnoise(v_world.xy * 40.0 + v_world.z * 3.0) - 0.5) * 0.4);
        spec = 0.0;
        porous = 1.0;
    } else if (v_mat == 5) {
        spec = 0.35;
        gloss = 64.0;
    } else if (v_mat == 6) {
        spec = 0.6;
        gloss = 48.0;
        base *= 0.9 + 0.2 * vnoise(vec2(v_world.z * 60.0, 0.0));
    } else if (v_mat == 7) {
        spec = 0.15;
        gloss = 32.0;
    } else if (v_mat == 11) {
        if (dot(n, view) < 0.0) n = -n;
        float across = abs(v_local.x);
        float midrib = 1.0 - smoothstep(0.0, 0.035, across);
        float veins = smoothstep(0.85, 1.0, fract(v_local.y * 9.0 - across * 6.0)) * (1.0 - smoothstep(0.1, 0.45, across));
        base *= 0.82 + 0.3 * v_local.y;
        base *= 0.9 + 0.2 * vnoise(v_world.xy * 60.0);
        base = mix(base, base * 1.45 + 0.01, max(midrib * 0.6, veins * 0.25));
        translucency = 0.7;
        spec = 0.08;
        gloss = 28.0;
    } else if (v_mat == 12) {
        if (dot(n, view) < 0.0) n = -n;
        base *= 0.75 + 0.35 * v_local.y;
        translucency = 0.6;
        spec = 0.04;
    } else if (v_mat == 13) {
        spec = 0.9;
        gloss = 220.0;
        base += to_linear(vec3(0.5, 0.6, 0.8)) * pow(1.0 - max(dot(n, view), 0.0), 3.0) * 0.6;
    } else if (v_mat == 14) {
        spec = 0.01;
        gloss = 4.0;
    } else if (v_mat == 15) {
        if (dot(n, view) < 0.0) n = -n;
        spec = 0.3;
        gloss = 48.0;
    } else if (v_mat == 8) {
        float rows = fract(v_world.z * 14.0);
        float tile = fract(v_world.x * 6.0 + floor(v_world.z * 14.0) * 0.5);
        base *= 0.7 + 0.3 * smoothstep(0.0, 0.15, rows) * (0.85 + 0.15 * step(0.08, tile));
        base *= 0.85 + 0.3 * hash(floor(vec2(v_world.x * 6.0, v_world.z * 14.0)));
        spec = 0.05;
        porous = 0.8;
    } else if (v_mat == 7 || v_mat == 0) {
        porous = 0.3;
    }

    if (v_kind == 1 || v_kind == 2) {
        base = tint(base, vec3(0.58, 0.78, 0.26), u_young * 0.7);
        vec3 fall = v_seed < 0.4 ? vec3(0.86, 0.64, 0.12) : v_seed < 0.75 ? vec3(0.84, 0.38, 0.08) : vec3(0.66, 0.13, 0.07);
        base = tint(base, fall, (u_autumn - v_seed * 0.45) / 0.55) * (1.0 + 0.35 * u_autumn);
    } else if (v_kind == 3) {
        base = tint(base, vec3(0.64, 0.56, 0.34), u_dormant * 0.85);
    } else if (v_kind == 4 || v_kind == 5) {
        float dry = v_bed >= 0 ? u_dry[v_bed] : 0.0;
        float brown = max(u_senesce, dry * 0.75) * (v_kind == 5 ? 0.6 : 1.0);
        base = tint(base, vec3(0.58, 0.48, 0.20), brown * 1.2);
        base = tint(base, vec3(0.36, 0.26, 0.15), (u_senesce - 0.6) * 2.5);
    }

    vec3 ng = normalize(v_normal);
    float cover = 0.0;
    if (u_weathered > 0.5 && v_mat != 13) {
        // Snow on whatever faces up, patchy while it's thin
        float patchy = clamp(u_snow * 1.6 - fbm(v_world.xy * 1.3) * 0.8, 0.0, 1.0);
        cover = smoothstep(0.35, 0.85, ng.z) * smoothstep(0.0, 0.2, patchy);
        float wet = u_wet * (1.0 - cover) * mix(0.35, 1.0, porous);
        base *= mix(1.0, 0.55, wet * porous);
        float up = smoothstep(0.5, 0.9, ng.z);
        spec = mix(spec, 0.22, wet * up);
        gloss = mix(gloss, 90.0, wet * up);
        mirror *= 1.0 - cover;
        base *= 1.0 - 0.8 * mirror;
        spec = mix(spec, 0.95, mirror);
        gloss = mix(gloss, 400.0, mirror);
        if (cover > 0.0) {
            vec3 snow = to_linear(vec3(0.93, 0.95, 0.98)) * (0.92 + 0.08 * vnoise(v_world.xy * 50.0));
            base = mix(base, snow, cover);
            spec = mix(spec, 0.06, cover);
            gloss = mix(gloss, 30.0, cover);
            translucency *= 1.0 - cover;
            if (v_mat == 9) n = normalize(mix(n, vec3(0.0, 0.0, 1.0), cover));
        }
    }

    if (v_mat != 9) ao = mix(0.55, 1.0, smoothstep(0.0, 0.3, v_world.z));

    vec3 sun_col = u_sun_col;
    vec3 sky_col = u_sky_col;
    vec3 bounce = u_bounce;
    float sh = mix(1.0, shadow(n), u_shadow_k);
    float ndl = dot(n, u_sun);
    vec3 v = view;
    vec3 light = sun_col * max(ndl, 0.0) * sh;
    light += mix(bounce, sky_col, 0.5 + 0.5 * n.z) * ao;
    light += sun_col * translucency * max(-ndl, 0.0) * 0.4 * sh;
    vec3 col = base * light;
    vec3 h = normalize(u_sun + v);
    float fresnel = spec + (1.0 - spec) * pow(1.0 - max(dot(n, v), 0.0), 5.0) * spec * 2.0;
    col += sun_col * fresnel * pow(max(dot(n, h), 0.0), gloss) * sh * (gloss + 8.0) / 25.0;
    col += u_fog * mirror * (0.06 + 0.45 * pow(1.0 - max(dot(n, v), 0.0), 4.0));  // the sky in the puddles

    float dist = length(u_eye - v_world);
    float fog = 1.0 - exp(-max(dist - u_fog_start, 0.0) * u_fog_density);
    f_color = vec4(mix(col, u_fog, fog), u_alpha);
}
""" % {"MAX_AO": MAX_AO, "COMMON": COMMON}

DEPTH_VS = """
#version 330
uniform mat4 u_mvp;
in vec3 in_pos;
void main() { gl_Position = u_mvp * vec4(in_pos, 1.0); }
"""

FULLSCREEN_VS = """
#version 330
in vec2 in_pos;
out vec2 v_ndc;
void main() { v_ndc = in_pos; gl_Position = vec4(in_pos, 0.9999, 1.0); }
"""

SKY_FS = """
#version 330
uniform mat4 u_invvp;
uniform vec3 u_eye, u_sun, u_fog, u_zenith, u_cloud_col, u_glow_col;
uniform float u_cloud_lo, u_sun_disc, u_stars;
uniform vec2 u_drift;
in vec2 v_ndc;
out vec4 f_color;
%(COMMON)s
void main() {
    vec4 p = u_invvp * vec4(v_ndc, 1.0, 1.0);
    vec3 d = normalize(p.xyz / p.w - u_eye);
    vec3 col = mix(u_fog, u_zenith, pow(smoothstep(0.0, 0.7, d.z), 0.7));
    float s = max(dot(d, u_sun), 0.0);
    col += u_glow_col * pow(s, 6.0) * smoothstep(-0.1, 0.1, d.z);  // sunrise and sunset glow
    float c = 0.0;
    if (d.z > 0.0) {
        vec2 uv = d.xy / (d.z + 0.15) * 1.2 + u_drift;
        c = smoothstep(u_cloud_lo, u_cloud_lo + 0.3, fbm(uv + 3.0)) * smoothstep(0.0, 0.25, d.z) * 0.85;
        float shade = 0.75 + 0.25 * smoothstep(0.4, 0.8, fbm(uv * 1.7 + 8.0));
        vec2 sky = vec2(atan(d.y, d.x) * 160.0, d.z * 320.0);
        col += vec3(0.8, 0.85, 1.0) * u_stars * step(0.9965, hash(floor(sky))) * (1.0 - c);
        col = mix(col, u_cloud_col * shade, c);
    }
    col += vec3(1.0, 0.92, 0.75) * u_sun_disc * (1.0 - c)
           * (pow(s, 1500.0) * 40.0 + pow(s, 60.0) * 0.6 + pow(s, 6.0) * 0.15);
    f_color = vec4(col, 1.0);
}
""" % {"COMMON": COMMON}

POST_FS = """
#version 330
uniform sampler2D u_hdr;
uniform float u_exposure, u_grain, u_time;
in vec2 v_ndc;
out vec4 f_color;
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
vec3 aces(vec3 x) {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}
void main() {
    vec2 uv = v_ndc * 0.5 + 0.5;
    vec3 hdr = texture(u_hdr, uv).rgb;
    vec3 col = aces(hdr * u_exposure);
    col = pow(col, vec3(1.0 / 2.2));
    col += (hash(gl_FragCoord.xy + fract(u_time) * 517.0) - 0.5) * u_grain;
    float lum = dot(col, vec3(0.299, 0.587, 0.114));
    col = mix(vec3(lum), col, 1.04);
    col *= 1.0 - 0.28 * pow(length(v_ndc * vec2(0.9, 1.0)), 2.6);
    f_color = vec4(col, 1.0);
}
"""

# Rain streaks and snowflakes in a box that follows the camera
PRECIP_VS = """
#version 330
uniform mat4 u_viewproj;
uniform vec3 u_eye, u_fall;
uniform float u_time, u_snowing, u_flake_px;
in vec4 in_p;  // xyz: where in the box, 0..1; w: 0 a drop's head, 1 its tail
out float v_fade;
const float BOX = 14.0;
void main() {
    float speed = 0.75 + 0.5 * fract(in_p.x * 7.13 + in_p.y * 3.71);
    vec3 p = in_p.xyz * BOX + u_fall * speed * u_time;
    if (u_snowing > 0.5)
        p.xy += 0.3 * vec2(sin(u_time * 1.3 + in_p.z * 40.0), cos(u_time * 1.1 + in_p.x * 30.0));
    vec3 lo = u_eye - BOX * 0.5;
    p = lo + mod(p - lo, BOX);
    p -= u_fall * speed * 0.035 * in_p.w;  // streak: the drop's travel in one exposure
    gl_Position = u_viewproj * vec4(p, 1.0);
    v_fade = 1.0 - smoothstep(BOX * 0.3, BOX * 0.5, length(p - u_eye));
    gl_PointSize = clamp(u_flake_px / max(gl_Position.w, 0.05), 1.0, 14.0);
}
"""

PRECIP_FS = """
#version 330
uniform vec3 u_color;
uniform float u_alpha, u_snowing;
in float v_fade;
out vec4 f_color;
void main() {
    float a = u_alpha * v_fade;
    if (u_snowing > 0.5) {
        float r = length(gl_PointCoord - 0.5) * 2.0;
        if (r > 1.0) discard;
        a *= 1.0 - smoothstep(0.5, 1.0, r);
    }
    f_color = vec4(u_color, a);
}
"""

FOG = (0.74, 0.82, 0.92)
RAIN_DROPS = 9000
SNOWFLAKES = 7000
MAX_STALE_S = 5.0  # extrapolate the garden's clock at most this long after its last update


def _lin(c):
    return np.asarray(c, float) ** 2.2


def _ramp(x, a, b):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def _toward(el, az):
    e, a = math.radians(el), math.radians(az)
    return np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)], "f4")


def _lum(c):
    return float(np.dot(c, (0.2126, 0.7152, 0.0722)))


SUN_DAY = np.array([1.0, 0.93, 0.82]) * 3.2
SKY_DAY = np.array([0.42, 0.58, 0.85]) * 0.75
BOUNCE_GRASS = np.array([0.30, 0.36, 0.20]) * 0.35
BOUNCE_SNOW = np.array([0.75, 0.78, 0.82]) * 0.45
REFERENCE_LIGHT = _lum(SUN_DAY) * 0.6 + _lum(SKY_DAY)


def conditions(env=None, now=None):
    """Everything the shaders need about the sky and the season, from the garden's state
    (sim.caretaker.Garden.state(), plus "received": time.time() it arrived). Without one,
    a clear summer day with the sun fixed, as the sim always looked."""
    look = dict(seasons.SUMMER)
    c = {"look": look, "snow": 0.0, "wet": 0.0, "dry": [0.0] * 5, "precip": 0.0, "snowing": 0.0,
         "fall": (0.0, 0.0, -7.0), "sun": SUN, "key": SUN, "key_col": SUN_DAY, "sky": SKY_DAY,
         "bounce": BOUNCE_GRASS, "shadow_k": 1.0, "fog": _lin(FOG) * 1.3,
         "zenith": _lin((0.22, 0.45, 0.82)) * 1.4, "cloud_col": np.array([1.25, 1.22, 1.18]),
         "cloud_lo": 0.48, "glow": np.zeros(3), "sun_disc": 1.0, "stars": 0.0,
         "fog_density": 0.007, "fog_start": 6.0, "exposure": 0.8, "grain": 0.0, "drift": (0.0, 0.0)}
    if not env or "sim_time" not in env:
        return c
    now = time.time() if now is None else now
    when = datetime.fromisoformat(env["sim_time"])
    ahead = min(MAX_STALE_S, max(0.0, now - env.get("received", now))) * env.get("speed", 0)
    when += timedelta(seconds=ahead)
    look.update(seasons.look(when))
    el, az = seasons.sun_position(when)
    cover = float(env.get("cloud_cover", 0.3))
    precip = float(env.get("precipitation_mm_h", 0.0))
    snowing = bool(env.get("snowing"))
    rain_k = 0.0 if snowing else min(1.0, precip / 3.0)
    snow_k = min(1.0, precip / 2.0) if snowing else 0.0
    beds = env.get("bed_moisture_pct") or []
    c["dry"] = ([1 - _ramp(m, 12, 28) for m in beds] + [0.0] * 5)[:5]
    c["snow"] = _ramp(float(env.get("snow_cm", 0.0)), 0.0, 6.0)
    c["wet"] = float(env.get("wetness", 0.0))
    if precip:
        c["precip"] = max(0.3, rain_k) if not snowing else max(0.5, snow_k)
        c["snowing"] = float(snowing)
        c["fall"] = (0.25, 0.12, -1.0) if snowing else (0.7, 0.35, -7.0)

    day = _ramp(el, -6, 6)
    warm = (1 - _ramp(el, 2, 25)) * day  # low sun: orange light, a glowing horizon
    tint = (1 - warm) * np.array([1.0, 0.93, 0.82]) + warm * np.array([1.0, 0.52, 0.22])
    c["sun"] = _toward(el, az)
    if el > -2:
        c["key"] = _toward(max(el, 5.0), az)
        c["key_col"] = tint * 3.2 * _ramp(el, -1.5, 3) * (1 - 0.88 * cover) * (0.35 + 0.65 * _ramp(el, 0, 30))
    else:  # the moon, roughly opposite the sun
        c["key"] = _toward(35.0, (az + 180) % 360)
        c["key_col"] = np.array([0.55, 0.62, 0.8]) * 0.12 * (1 - 0.85 * cover) * _ramp(-el, 2, 8)
    sky = (1 - cover) * SKY_DAY + cover * np.array([0.62, 0.64, 0.68]) * 0.85
    sky = sky * (0.01 + 0.99 * day) + np.array([0.005, 0.007, 0.016])
    c["sky"] = sky * (1 - 0.4 * warm) + np.array([0.6, 0.45, 0.5]) * 0.3 * warm
    light = _lum(c["key_col"]) / 3.2 * 0.8 + 0.2 * day
    c["bounce"] = ((1 - c["snow"]) * BOUNCE_GRASS + c["snow"] * BOUNCE_SNOW) * max(light, 0.05)
    c["shadow_k"] = 1 - 0.85 * cover

    grey = _lin((0.70, 0.72, 0.75)) * 1.1
    horizon = (1 - cover) * _lin(FOG) * 1.3 + cover * grey
    horizon = (1 - warm * 0.7) * horizon + warm * 0.7 * _lin((1.0, 0.62, 0.38)) * 1.2
    c["fog"] = horizon * (0.015 + 0.985 * day) + _lin((0.05, 0.06, 0.1)) * 0.3
    zenith = (1 - cover) * _lin((0.22, 0.45, 0.82)) * 1.4 + cover * _lin((0.55, 0.57, 0.6))
    c["zenith"] = zenith * (0.01 + 0.99 * day) + np.array([0.004, 0.006, 0.016])
    cloud = (1 - _ramp(cover, 0.5, 1.0)) * np.array([1.25, 1.22, 1.18]) + _ramp(cover, 0.5, 1.0) * np.array([0.72, 0.74, 0.78])
    cloud = cloud * (1 - 0.35 * max(rain_k, snow_k))
    c["cloud_col"] = (cloud * (1 - warm * 0.5) + warm * 0.5 * np.array([1.3, 0.7, 0.45])) * (0.03 + 0.97 * day)
    c["cloud_lo"] = max(0.05, 0.62 - 0.5 * cover)
    c["glow"] = np.array([1.0, 0.5, 0.25]) * 0.8 * warm * (1 - cover)
    c["sun_disc"] = _ramp(el, -1, 2) * (1 - 0.92 * cover)
    c["stars"] = (1 - day) * (1 - cover)
    c["drift"] = ((now * 0.004) % 100.0, (now * 0.0015) % 100.0)
    c["fog_density"] = 0.007 + 0.03 * rain_k + 0.06 * snow_k
    c["fog_start"] = 6.0 - 5.0 * max(rain_k, snow_k)

    seen = _lum(c["key_col"]) * 0.6 + _lum(c["sky"])
    gain = min(10.0, max(1.0, REFERENCE_LIGHT / max(seen, 1e-4)))
    c["exposure"] = 0.8 * gain ** 0.6  # the camera's auto exposure, but not all the way
    c["grain"] = 0.04 * _ramp(gain, 1.5, 10.0)
    return c


class GLRenderer:
    name = "GPU"

    def __init__(self, width, height):
        self.w, self.h = width, height
        # EGL avoids GLX, which crashes inside the distrobox
        backend = {"backend": "egl"} if sys.platform.startswith("linux") else {}
        self.ctx = ctx = moderngl.create_standalone_context(require=330, **backend)
        self.gpu = ctx.info["GL_RENDERER"]
        self.chase = None

        self.prog = ctx.program(vertex_shader=VS, fragment_shader=FS)
        self.static_prog = ctx.program(vertex_shader=VS_STATIC, fragment_shader=FS)
        self.depth_prog = ctx.program(vertex_shader=DEPTH_VS, fragment_shader="#version 330\nvoid main() {}")
        self.static_depth_prog = ctx.program(vertex_shader=STATIC_DEPTH_VS,
                                             fragment_shader="#version 330\nvoid main() {}")
        self.precip_prog = ctx.program(vertex_shader=PRECIP_VS, fragment_shader=PRECIP_FS)
        self.sky_prog = ctx.program(vertex_shader=FULLSCREEN_VS, fragment_shader=SKY_FS)
        self.post_prog = ctx.program(vertex_shader=FULLSCREEN_VS, fragment_shader=POST_FS)

        self.meshes, self.mesh_data = {}, {}
        for name, data in (("box", _box_mesh()), ("cyl", _cyl_mesh()), ("cone", _cone_mesh()),
                           ("sphere", _sphere_mesh()), ("berry", _sphere_mesh(7, 10)), ("wedge", _wedge_mesh()),
                           ("blade", _blade_mesh()), ("rbox", _rbox_mesh()), ("ring", _torus_mesh()),
                           ("prop", _prop_mesh()), ("ground", _ground_mesh())):
            self.mesh_data[name] = data
            vbo = ctx.buffer(data.tobytes())
            self.meshes[name] = (
                ctx.vertex_array(self.prog, [(vbo, "3f 3f", "in_pos", "in_normal")]),
                ctx.vertex_array(self.depth_prog, [(vbo, "3f 12x", "in_pos")]),
            )
        tri = ctx.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())
        self.sky_vao = ctx.vertex_array(self.sky_prog, [(tri, "2f", "in_pos")])
        self.post_vao = ctx.vertex_array(self.post_prog, [(tri, "2f", "in_pos")])
        self.trail_vbo = ctx.buffer(reserve=4000 * 6 * 24, dynamic=True)
        self.trail_vao = ctx.vertex_array(self.prog, [(self.trail_vbo, "3f 3f", "in_pos", "in_normal")])

        size = (width, height)
        samples = min(4, ctx.max_samples)
        self.msaa = ctx.framebuffer(ctx.renderbuffer(size, 4, samples=samples, dtype="f2"),
                                    ctx.depth_renderbuffer(size, samples=samples))
        self.hdr_tex = ctx.texture(size, 4, dtype="f2")
        self.hdr = ctx.framebuffer(self.hdr_tex)
        self.out = ctx.framebuffer(ctx.renderbuffer(size, 3))
        self.shadow_tex = ctx.depth_texture((SHADOW_SIZE, SHADOW_SIZE))
        self.shadow_tex.compare_func = ""
        self.shadow_tex.repeat_x = self.shadow_tex.repeat_y = False
        self.shadow_fbo = ctx.framebuffer(depth_attachment=self.shadow_tex)

        chunks = []
        for (shape, pos, size, color, yaw, mat, pitch), (kind, bed, root) in zip(world.PARTS, world.GROUPS):
            model = _T(*pos) @ _R("z", math.radians(yaw)) @ _R("x", math.radians(pitch)) @ _S(*size)
            data = self.mesh_data[shape]
            n = len(data)
            wp = data[:, :3] @ model[:3, :3].T + model[:3, 3]
            wn = data[:, 3:6] @ np.linalg.inv(model[:3, :3])
            wn /= np.maximum(np.linalg.norm(wn, axis=1, keepdims=True), 1e-9)
            # what the seasons scale this part toward: its plant's root, a canopy's centre, else its base
            origin = root or ((pos[0], pos[1], pos[2] + size[2] / 2) if kind == world.KINDS["canopy"] else pos)
            chunks.append(np.hstack([wp, wn, np.tile(np.array(color, "f4") / 255, (n, 1)), data[:, :3],
                                     np.full((n, 1), MATERIALS[mat], "f4"), np.tile(np.array(origin, "f4"), (n, 1)),
                                     np.full((n, 1), kind, "f4"), np.full((n, 1), bed, "f4")]).astype("f4"))
        static = np.vstack(chunks)
        self.static_count = len(static)
        sbo = ctx.buffer(static.tobytes())
        self.static_vao = ctx.vertex_array(self.static_prog, [(sbo, "3f 3f 3f 3f 1f 3f 1f 1f", "in_pos", "in_normal",
                                                                "in_color", "in_local", "in_mat", "in_origin", "in_kind",
                                                                "in_bed")])
        self.static_depth_vao = ctx.vertex_array(self.static_depth_prog,
                                                 [(sbo, "3f 40x 3f 1f 1f", "in_pos", "in_origin", "in_kind", "in_bed")])

        rng = np.random.default_rng(7)
        drops = np.repeat(rng.random((RAIN_DROPS, 3), "f4"), 2, axis=0)
        drops = np.hstack([drops, np.tile(np.array([[0], [1]], "f4"), (RAIN_DROPS, 1))])
        flakes = np.hstack([rng.random((SNOWFLAKES, 3), "f4"), np.zeros((SNOWFLAKES, 1), "f4")])
        self.rain_vao = ctx.vertex_array(self.precip_prog, [(ctx.buffer(drops.tobytes()), "4f", "in_p")])
        self.snow_vao = ctx.vertex_array(self.precip_prog, [(ctx.buffer(flakes.tobytes()), "4f", "in_p")])
        trees = (list(world.TREES) + [(1e4, 1e4, 1.0)] * 4)[:4]
        for p in (self.prog, self.static_prog):
            self._set(p, u_trees_xyh=np.array(trees, "f4"))

        ao = [(x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2)
              for shape, (x, y, z), (sx, sy, sz), *_ in world.PARTS
              if shape != "blade" and z < 0.05 and sz > 0.1 and 0.15 <= max(sx, sy) < 10]
        ao = (ao + [(0, 0, 0, 0)] * MAX_AO)[:MAX_AO]
        paths = (list(world.PATHS) + [((0, 0), (0, 0))] * 8)[:8]
        for p in (self.prog, self.static_prog):
            for name, data in (("u_ao", np.array(ao, "f4")), ("u_paths", np.array([(*a, *b) for a, b in paths], "f4"))):
                if name in p:
                    p[name].write(data.tobytes())
            if "u_nao" in p:
                p["u_nao"].value = min(MAX_AO, len([a for a in ao if a != (0, 0, 0, 0)]))
            if "u_npaths" in p:
                p["u_npaths"].value = min(8, len(world.PATHS))

    @staticmethod
    def _set(prog, **values):
        """Set uniforms the program has; GLSL drops the ones it doesn't use."""
        for name, value in values.items():
            if name not in prog:
                continue
            u = prog[name]
            if u.array_length > 1:
                u.write(np.asarray(value, "f4").tobytes())
            elif np.ndim(value):
                u.value = tuple(float(v) for v in value)
            else:
                u.value = float(value)

    @staticmethod
    def _instance(mesh, model, color, alpha=1.0, mat="default"):
        normal = np.linalg.inv(model[:3, :3]).T
        return mesh, model, normal.astype("f4"), np.array(color, "f4") / 255, alpha, MATERIALS[mat]

    @staticmethod
    def _drone_pose(s, tilt=1.0):
        return (_T(s["x"], s["y"], s["z"] + 0.06) @ _R("z", -math.radians(s["heading"]))
                @ _R("x", math.radians(s["pitch"] * tilt)) @ _R("y", math.radians(s["roll"] * tilt)))

    def _drone(self, s):
        d = self._drone_pose(s)
        opaque, clear = [], []

        def add(mesh, local, color, mat="plastic", out=opaque, alpha=1.0):
            out.append(self._instance(mesh, d @ local, color, alpha, mat))

        white, gray, dark = (238, 240, 244), (128, 132, 140), (36, 38, 44)
        add("rbox", _T(0, 0, -0.05) @ _S(0.17, 0.21, 0.05), gray, "default")
        add("rbox", _T(0, 0.004, -0.018) @ _S(0.19, 0.205, 0.058), white)
        add("box", _T(0, 0.02, 0.0385) @ _S(0.018, 0.11, 0.003), (175, 180, 190))
        add("rbox", _T(0, -0.098, -0.034) @ _S(0.12, 0.06, 0.052), dark)
        for i in range(4):
            add("box", _T(0, -0.129, -0.026 + i * 0.01) @ _S(0.09, 0.004, 0.003), (60, 62, 70), "rubber")
        add("rbox", _T(0, 0.098, -0.042) @ _S(0.064, 0.03, 0.042), (22, 22, 26))
        add("cyl", _T(0, 0.111, -0.021) @ _R("x", -math.pi / 2) @ _S(0.034, 0.034, 0.006), (150, 152, 160), "metal")
        add("sphere", _T(0, 0.112, -0.033) @ _S(0.025, 0.016, 0.025), (20, 30, 60), "glass")
        battery_low = s.get("battery", 100) < 20
        blink = int(s["t"] * 3) % 2 == 0
        led = (255, 60, 40) if battery_low and blink else (60, 255, 110) if s["flying"] else (255, 190, 40)
        add("sphere", _T(-0.07, 0.09, 0.02) @ _S(0.016, 0.016, 0.016), led, "unlit")
        for fx, fy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            add("rbox", _T(fx * 0.06, fy * 0.075, -0.064) @ _S(0.026, 0.026, 0.014), (30, 30, 34), "rubber")

        spin = s["t"] * 45.0 if s["flying"] else 0.6
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            mx, my = sx * 0.165, sy * 0.165
            arm = math.hypot(mx, my)
            yaw = math.atan2(-mx, my)
            add("rbox", _T(mx / 2, my / 2, -0.036) @ _R("z", yaw) @ _S(0.034, arm, 0.024), white)
            add("cyl", _T(mx, my, -0.04) @ _S(0.05, 0.05, 0.05), (55, 57, 64), "metal")
            add("cyl", _T(mx, my, 0.01) @ _S(0.046, 0.046, 0.012), (190, 192, 198), "metal")
            add("ring", _T(mx, my, -0.028) @ _S(0.24, 0.24, 0.024), white)
            for k in (-1, 1):
                strut = yaw + k * math.pi / 2
                ox, oy = -math.sin(strut) * 0.06, math.cos(strut) * 0.06
                add("rbox", _T(mx + ox, my + oy, -0.03) @ _R("z", strut) @ _S(0.012, 0.11, 0.01), white)
            color = (205, 95, 60) if sy > 0 else (70, 72, 80)
            a = spin * (1 if sx * sy > 0 else -1)
            prop = _T(mx, my, 0.006) @ _R("z", a) @ _S(0.2, 0.2, 0.2)
            if s["flying"]:
                add("prop", prop, color, "prop", clear, 0.35)
                add("cyl", _T(mx, my, 0.026) @ _S(0.2, 0.2, 0.001), (200, 200, 205), "unlit", clear, 0.08)
            else:
                add("prop", prop, color, "prop")
            add("sphere", _T(mx, my, 0.024) @ _S(0.016, 0.016, 0.012), (190, 192, 198), "metal")
        return opaque, clear

    def _trail(self, trail):
        if len(trail) < 2:
            return 0
        pts = np.asarray(trail[-4000:], "f4")
        a, b = pts[:-1], pts[1:]
        dvec = b - a
        length = np.linalg.norm(dvec, axis=1, keepdims=True)
        perp = np.stack([-dvec[:, 1], dvec[:, 0]], 1) / np.maximum(length, 1e-6) * 0.025
        z, up = np.full((len(a), 1), 0.012, "f4"), np.tile(np.array([0, 0, 1], "f4"), (len(a), 1))
        corners = [a + perp, a - perp, b - perp, a + perp, b - perp, b + perp]
        verts = np.stack([np.hstack([c, z, up]) for c in corners], 1).reshape(-1, 6).astype("f4")
        self.trail_vbo.write(verts.tobytes())
        return len(verts)

    def _precipitation(self, c, eye, viewproj, fovy, t):
        ctx, p = self.ctx, self.precip_prog
        snowing = c["snowing"] > 0.5
        p["u_viewproj"].write(_gl(viewproj))
        sky, key = np.asarray(c["sky"]), np.asarray(c["key_col"])
        color = sky * 1.3 + key * 0.3 + 0.03 if snowing else sky * 1.6 + key * 0.15
        self._set(p, u_eye=eye, u_fall=c["fall"], u_time=t % 600, u_snowing=float(snowing),
                  u_flake_px=(self.h / 2) / math.tan(fovy / 2) * 0.018, u_color=color,
                  u_alpha=0.9 if snowing else 0.5)
        ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
        ctx.depth_mask = False
        if snowing:
            self.snow_vao.render(moderngl.POINTS, vertices=int(SNOWFLAKES * c["precip"]))
        else:
            self.rain_vao.render(moderngl.LINES, vertices=2 * int(RAIN_DROPS * c["precip"]))
        ctx.depth_mask = True
        ctx.disable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)

    def _draw(self, inst, vao=None, vertices=-1):
        mesh, model, normal, color, alpha, mat = inst
        p = self.prog
        p["u_model"].write(_gl(model))
        p["u_normal"].write(np.ascontiguousarray(normal.T, "f4").tobytes())
        p["u_color"].value = tuple(color)
        p["u_alpha"].value = alpha
        p["u_mat"].value = mat
        (vao or self.meshes[mesh][0]).render(vertices=vertices)

    def render(self, s, fpv=False):
        ctx = self.ctx
        h = math.radians(s["heading"])
        fwd = np.array([math.sin(h), math.cos(h), 0], "f4")
        drone = np.array([s["x"], s["y"], s["z"] + 0.06], "f4")
        down = s.get("down", False)
        if down:
            rot = self._drone_pose(s, tilt=0.4)[:3, :3]
            eye = drone + rot @ np.array([0, 0.02, 0], "f4")
            target, up = eye + rot @ np.array([0, 0, -1], "f4"), rot @ np.array([0, 1, 0], "f4")
            fpv = True
            self.chase = None
        elif fpv:
            # camera is on the body but partly stabilized, like the Tello's
            rot = self._drone_pose(s, tilt=0.4)[:3, :3]
            look = rot @ np.array([0, 1, -0.1], "f4")
            eye = drone + rot @ np.array([0, 0.13, -0.02], "f4")
            target, up = eye + look, rot @ np.array([0, 0, 1], "f4")
            self.chase = None
        else:
            want = drone - fwd * 2.4 + np.array([0, 0, 1.0], "f4")
            want[2] = max(want[2], 0.35)
            if self.chase is None or np.linalg.norm(self.chase - want) > 6:
                self.chase, self.chase_t = want, s["t"]
            k = 1 - math.exp(-max(0.0, s["t"] - self.chase_t) / 0.17)
            self.chase, self.chase_t = self.chase + (want - self.chase) * k, s["t"]
            eye, target, up = self.chase, drone + fwd * 0.9, (0, 0, 1)
        fovy = 2 * math.atan(math.tan(math.radians(s.get("fov", FOV) / 2)) * self.h / self.w)
        viewproj = _perspective(fovy, self.w / self.h, 0.03, 300) @ _lookat(eye, target, up)
        c = conditions(s.get("env"), s["t"])
        look, key = c["look"], np.asarray(c["key"], "f4")
        center = np.array([s["x"], s["y"], 0], "f4")
        lightvp = _ortho(SHADOW_RANGE, 1, 90) @ _lookat(center + key * 45, center,
                                                        (0, 1, 0) if abs(key[1]) < 0.9 else (1, 0, 0))
        deform = {"u_trees": look["trees"], "u_crop": look["crop"], "u_flowers": look["flowers"],
                  "u_fruit": look["fruit"], "u_senesce": look["senesce"], "u_dormant": look["dormant"],
                  "u_snow": c["snow"], "u_dry": c["dry"]}

        opaque, clear = self._drone(s)

        self.shadow_fbo.use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.BLEND)
        ctx.clear(depth=1.0)
        self.static_depth_prog["u_mvp"].write(_gl(lightvp))
        self._set(self.static_depth_prog, **deform)
        self.static_depth_vao.render(vertices=self.static_count)
        for mesh, model, *_ in opaque:
            self.depth_prog["u_mvp"].write(_gl(lightvp @ model))
            self.meshes[mesh][1].render()

        self.msaa.use()
        ctx.clear(0, 0, 0)
        ctx.disable(moderngl.DEPTH_TEST)
        sp = self.sky_prog
        sp["u_invvp"].write(_gl(np.linalg.inv(viewproj)))
        sp["u_eye"].value = tuple(eye)
        self._set(sp, u_sun=c["sun"], u_fog=c["fog"], u_zenith=c["zenith"], u_cloud_col=c["cloud_col"],
                  u_glow_col=c["glow"], u_cloud_lo=c["cloud_lo"], u_sun_disc=c["sun_disc"], u_stars=c["stars"],
                  u_drift=c["drift"])
        self.sky_vao.render()

        ctx.enable(moderngl.DEPTH_TEST)
        self.shadow_tex.use(0)
        for p in (self.prog, self.static_prog):
            p["u_viewproj"].write(_gl(viewproj))
            p["u_lightvp"].write(_gl(lightvp))
            p["u_eye"].value = tuple(eye)
            p["u_shadow"].value = 0
            p["u_alpha"].value = 1.0
            self._set(p, u_sun=key, u_fog=c["fog"], u_sun_col=c["key_col"], u_sky_col=c["sky"],
                      u_bounce=c["bounce"], u_shadow_k=c["shadow_k"], u_fog_density=c["fog_density"],
                      u_fog_start=c["fog_start"], u_young=look["young"], u_autumn=look["autumn"],
                      u_dormant=look["dormant"], u_senesce=look["senesce"], u_litter=look["litter"],
                      u_snow=c["snow"], u_wet=c["wet"], u_dry=c["dry"], u_weathered=1.0)
        self._set(self.static_prog, **deform)

        self._draw(("ground", np.eye(4, dtype="f4"), np.eye(3, dtype="f4"), np.ones(3, "f4"), 1.0, MATERIALS["ground"]))
        self.static_vao.render(vertices=self.static_count)
        self._set(self.prog, u_weathered=0.0)
        if not fpv:
            for inst in opaque:
                self._draw(inst)

        n = self._trail(s["trail"])
        if n:
            ident = ("trail", np.eye(4, dtype="f4"), np.eye(3, dtype="f4"), np.array([1.0, 0.55, 0.0], "f4"), 1.0,
                     MATERIALS["unlit"])
            self._draw(ident, vao=self.trail_vao, vertices=n)

        if c["precip"]:
            self._precipitation(c, eye, viewproj, fovy, s["t"])

        if not fpv and clear:
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            ctx.depth_mask = False
            for inst in clear:
                self._draw(inst)
            ctx.depth_mask = True
            ctx.disable(moderngl.BLEND)

        ctx.copy_framebuffer(self.hdr, self.msaa)
        self.out.use()
        ctx.disable(moderngl.DEPTH_TEST)
        self.hdr_tex.use(0)
        self.post_prog["u_hdr"].value = 0
        self._set(self.post_prog, u_exposure=c["exposure"], u_grain=c["grain"], u_time=s["t"] % 600)
        self.post_vao.render()

        img = np.frombuffer(self.out.read(components=3, alignment=1), np.uint8)
        return np.ascontiguousarray(img.reshape(self.h, self.w, 3)[::-1])
