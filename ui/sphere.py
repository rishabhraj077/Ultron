"""Ghoomta hua particle-sphere HUD (numpy + Pillow). Qt se alag hai, isliye headless test ho sakta hai.

Teen layers: (1) shell - 'city-block' dashes wala khokhla gola, (2) arcs - bade partial rings,
(3) core - chamakta hua spiral vortex. Sab 3D mein alag-alag speed se ghoomte hain.
"""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

STATE_PARAMS = {
    #            spin  core  bright pulse
    "idle":      (0.22, 0.9, 0.85, 0.02),
    "listening": (0.45, 1.8, 1.05, 0.05),
    "thinking":  (1.10, 3.2, 1.15, 0.03),
    "speaking":  (0.55, 2.2, 1.25, 0.10),
    "muted":     (0.08, 0.3, 0.35, 0.00),
}


def _rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float32)


def _rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float32)


def _rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float32)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def make_palette(color):
    """256-rang ka LUT: kaala -> theme color -> garam safed."""
    r, g, b = _hex(color)
    base = np.array([r, g, b], dtype=np.float32)
    hot = np.array([1.0, 0.94, 0.80], dtype=np.float32) * 0.6 + base * 0.4
    hot = np.clip(hot + 0.25, 0, 1)
    x = np.linspace(0, 1, 256, dtype=np.float32)[:, None]
    a = np.clip(x / 0.55, 0, 1) ** 1.25
    b2 = np.clip((x - 0.55) / 0.45, 0, 1) ** 1.2
    lut = base * a * (1 - b2) + hot * b2
    return (np.clip(lut, 0, 1) * 255).astype(np.uint8)


class SphereRenderer:
    def __init__(self, size=480, color="#ff8a00", seed=7, quality=1.0):
        self.S = int(size)
        self.q = quality
        self.t = 0.0
        self.spin = 0.0
        self.core_spin = 0.0
        self.cur = list(STATE_PARAMS["idle"])
        self.set_color(color)
        self._build(np.random.default_rng(seed))
        self.overlay = self._frame_overlay()

    # ------------------------------------------------------------------ setup
    def set_color(self, color):
        self.lut = make_palette(color)
        self.color = color

    def _build(self, rng):
        k = self.q
        # ---- shell: noise se clustered points, dash (tangent) ke saath
        n = int(8500 * k)
        v = rng.normal(size=(n * 3, 3)).astype(np.float32)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        # patchy density (city-block look): pseudo-noise from sines
        f = (np.sin(v[:, 0] * 5.1 + 1.3) * np.sin(v[:, 1] * 4.3 + 0.4) + np.sin(v[:, 2] * 6.7 + v[:, 0] * 3.0)
             + 0.6 * np.sin(v[:, 1] * 11.0 + v[:, 2] * 7.0))
        keep = rng.random(len(v)) < np.clip(0.15 + 0.45 * f, 0.02, 0.95) ** 1.8
        v = v[keep][:n]
        # limb par zyada density (ring jaisa dikhe)
        self.shell = v
        m = len(v)
        up = np.array([0, 1, 0], dtype=np.float32)
        east = np.cross(up, v)
        east /= np.linalg.norm(east, axis=1, keepdims=True) + 1e-6
        north = np.cross(v, east)
        pick = rng.random(m) < 0.5
        tang = np.where(pick[:, None], east, north)
        ln = (0.008 + rng.random(m) ** 2.2 * 0.11).astype(np.float32)
        shell_dir = tang * ln[:, None]
        shell_w = (0.22 + rng.random(m) ** 2.5 * 1.1).astype(np.float32)

        # ---- limb ke paas mota band: ghane, chamakdaar dashes (reference ki 'ring' jaisa)
        nb = int(13000 * k)
        vb = rng.normal(size=(nb, 3)).astype(np.float32)
        vb /= np.linalg.norm(vb, axis=1, keepdims=True)
        nrm = np.array([0.30, 1.0, 0.18], dtype=np.float32)
        nrm /= np.linalg.norm(nrm)
        vb = vb[np.abs(vb @ nrm) < 0.42]
        fb = np.sin(vb[:, 0] * 9.0 + vb[:, 2] * 5.0) * np.sin(vb[:, 1] * 13.0 + 1.0) + np.sin(vb[:, 2] * 17.0)
        vb = vb[rng.random(len(vb)) < np.clip(0.10 + 0.55 * fb, 0.02, 1.0) ** 1.3]
        vb = vb * (0.80 + 0.30 * rng.random(len(vb)) ** 0.8)[:, None]
        eb = np.cross(nrm, vb)
        eb /= np.linalg.norm(eb, axis=1, keepdims=True) + 1e-6
        radial = vb / (np.linalg.norm(vb, axis=1, keepdims=True) + 1e-6)
        pk = rng.random(len(vb)) < 0.45
        db = np.where(pk[:, None], radial, eb) * (0.01 + rng.random(len(vb)) ** 2.0 * 0.12)[:, None]
        wb = (0.35 + rng.random(len(vb)) ** 2.2 * 1.5).astype(np.float32)
        self.shell = np.concatenate([self.shell, vb.astype(np.float32)])
        self.shell_dir = np.concatenate([shell_dir, db.astype(np.float32)])
        self.shell_w = np.concatenate([shell_w, wb])

        # ---- shell ke upar patle dotted rings (arc lines)
        rings = []
        for tilt, rad, span in [(0.2, 1.0, 5.5), (1.1, 1.02, 3.0), (-0.7, 0.98, 4.2), (1.9, 1.04, 2.4)]:
            a = np.linspace(0, span, int(520 * k), dtype=np.float32) + rng.random() * 6
            p = np.stack([np.cos(a) * rad, np.sin(a) * rad, np.zeros_like(a)], 1)
            p = p @ _rot_x(tilt).T @ _rot_y(rng.random() * 3).T
            rings.append(p)
        self.rings = np.concatenate(rings)
        self.ring_w = (0.2 + rng.random(len(self.rings)) * 0.35).astype(np.float32)

        # ---- bade partial arcs (andar), medium chamak
        arcs = []
        for rad, tilt, span, off in [(0.78, 0.5, 3.4, 0.4), (0.62, -0.9, 2.8, 2.5), (0.9, 1.3, 2.2, 4.0),
                                    (0.5, 0.1, 3.8, 1.1)]:
            a = np.linspace(0, span, int(640 * k), dtype=np.float32) + off
            p = np.stack([np.cos(a) * rad, np.sin(a) * rad, np.zeros_like(a)], 1)
            p += rng.normal(scale=0.004, size=p.shape).astype(np.float32)
            arcs.append(p @ _rot_x(tilt).T @ _rot_z(off).T)
        self.arcs = np.concatenate(arcs)
        self.arc_w = (0.35 + rng.random(len(self.arcs)) * 0.5).astype(np.float32)

        # ---- core: spiral vortex + chamakta centre
        core = []
        for i in range(6):
            t = np.linspace(0, 1, int(430 * k), dtype=np.float32)
            ang = t * (5.0 + i * 0.6) + i * 0.9
            rad = 0.09 + 0.40 * t ** 0.85
            p = np.stack([np.cos(ang) * rad, np.sin(ang) * rad * 0.55, (t - 0.5) * 0.12], 1)
            p += rng.normal(scale=0.006, size=p.shape).astype(np.float32)
            core.append(p @ _rot_x(rng.random() * 2.5).T @ _rot_y(rng.random() * 2.5).T)
        blob = rng.normal(scale=0.045, size=(int(500 * k), 3)).astype(np.float32)
        self.core = np.concatenate(core + [blob])
        w = np.concatenate([0.42 + rng.random(len(c)) * 0.35 for c in core])
        self.core_w = np.concatenate([w, (0.25 + rng.random(len(blob)) * 0.3)]).astype(np.float32)

    def _frame_overlay(self):
        """HUD frame: kone ke bars, patli lines, brackets (static)."""
        S = self.S
        im = Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(im)
        u = S / 735.0
        d.rectangle([14 * u, 8 * u, 500 * u, 28 * u], outline=150, width=max(1, int(u)))
        d.rectangle([14 * u, 8 * u, 118 * u, 20 * u], fill=170)
        d.rectangle([420 * u, 10 * u, 446 * u, 26 * u], fill=210)
        d.line([14 * u, 40 * u, 500 * u, 40 * u], fill=190, width=max(1, int(2 * u)))
        d.rectangle([0, 184 * u, 172 * u, 192 * u], fill=160)
        d.line([0, 198 * u, 130 * u, 198 * u], fill=110, width=max(1, int(u)))
        d.rectangle([556 * u, 150 * u, 696 * u, 360 * u], outline=95, width=max(1, int(u)))
        d.line([40 * u, 160 * u, 40 * u, 540 * u], fill=90, width=max(1, int(u)))
        d.line([722 * u, 60 * u, 722 * u, 380 * u], fill=170, width=max(1, int(3 * u)))
        d.line([58 * u, 560 * u, 58 * u, 640 * u], fill=110, width=max(1, int(u)))
        d.line([60 * u, 622 * u, 110 * u, 622 * u], fill=110, width=max(1, int(u)))
        d.line([580 * u, 618 * u, 690 * u, 618 * u], fill=110, width=max(1, int(u)))
        return np.asarray(im, dtype=np.float32) / 255.0

    # ------------------------------------------------------------------ frame
    def _target(self, state):
        return STATE_PARAMS.get(state, STATE_PARAMS["idle"])

    def _splat(self, buf, pts, w, R, cx, cy, big=False):
        z = pts[:, 2]
        persp = 1.0 / (1.0 - 0.22 * z)
        x = cx + pts[:, 0] * persp * R
        y = cy - pts[:, 1] * persp * R
        depth = 0.45 + 0.55 * (z * 0.5 + 0.5)          # peeche wale dhundle
        ww = w * depth
        S = self.S
        xi = x.astype(np.int32)
        yi = y.astype(np.int32)
        ok = (xi >= 0) & (xi < S - 1) & (yi >= 0) & (yi < S - 1)
        xi, yi, ww = xi[ok], yi[ok], ww[ok]
        idx = yi * S + xi
        offs = (0, 1, S, S + 1) if big else (0,)
        for o in offs:
            buf += np.bincount(idx + o, weights=ww, minlength=S * S).astype(np.float32)

    def render(self, dt, state="idle", level=0.0, alpha=False):
        """Ek frame (RGB bytes). dt = pichhle frame se seconds. level: 0..1 awaaz ka jor."""
        S = self.S
        tgt = self._target(state)
        for i in range(4):                               # naram badlaav
            self.cur[i] += (tgt[i] - self.cur[i]) * min(1.0, dt * 3.0)
        spin, cspin, bright, pulse = self.cur
        self.t += dt
        self.spin += spin * dt
        self.core_spin += cspin * dt
        t = self.t

        amp = pulse * (0.6 + 0.4 * math.sin(t * 9.0) * math.sin(t * 4.3)) if state == "speaking" else pulse
        amp = amp + 0.08 * level
        R = S * 0.43 * (1.0 + amp * 0.35 + 0.01 * math.sin(t * 1.3))
        cx = cy = S / 2.0

        Rm = _rot_x(0.35 + 0.12 * math.sin(t * 0.31)) @ _rot_y(self.spin)
        Ra = _rot_z(0.2 * math.sin(t * 0.2)) @ _rot_y(-self.spin * 1.5 + 0.8) @ _rot_x(0.5)
        Rc = _rot_x(0.9) @ _rot_y(self.core_spin) @ _rot_z(self.core_spin * 0.45)

        buf = np.zeros(S * S, dtype=np.float32)
        a = bright
        s0 = self.shell @ Rm.T
        s1 = (self.shell + self.shell_dir) @ Rm.T
        bigm = self.shell_w > 0.8
        for f in (0.0, 0.33, 0.66, 1.0):                # dash = kai nuktay
            pts = s0 + (s1 - s0) * f
            self._splat(buf, pts[~bigm], self.shell_w[~bigm] * 0.9 * a, R, cx, cy)
            self._splat(buf, pts[bigm], self.shell_w[bigm] * 0.55 * a, R, cx, cy, big=True)
        self._splat(buf, self.rings @ Rm.T, self.ring_w * 0.9 * a, R, cx, cy)
        self._splat(buf, (self.arcs @ Ra.T) * 1.0, self.arc_w * 0.6 * a, R, cx, cy, big=True)
        self._splat(buf, (self.core @ Rc.T) * (1.0 + 0.5 * amp), self.core_w * 1.0 * a, R, cx, cy, big=True)
        buf = buf.reshape(S, S)

        v = np.clip(buf * 0.8, 0, 1)
        img = Image.fromarray((v * 255).astype(np.uint8), "L")
        g1 = np.asarray(img.filter(ImageFilter.GaussianBlur(1.6 * S / 480)), dtype=np.float32) / 255.0
        small = img.resize((S // 4, S // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3))
        g2 = np.asarray(small.resize((S, S), Image.BILINEAR), dtype=np.float32) / 255.0
        total = v + g1 * 0.9 + g2 * 1.3
        total = 1.0 - np.exp(-1.35 * np.power(total, 1.25))             # tone-map: safed hone se pehle rang bacha rahe
        # HUD frame + chhota ghoomta dial
        total = np.maximum(total, self.overlay * (0.55 + 0.25 * bright))
        total = np.maximum(total, self._dial(S, t))
        idx = (total * 255).astype(np.uint8)
        rgb = self.lut[idx]
        if alpha:        # transparent window ke liye: roshni = opacity (premultiplied RGBA)
            a = rgb.max(axis=2, keepdims=True)
            return np.concatenate([rgb, a], axis=2).tobytes()
        return rgb.tobytes()

    def _dial(self, S, t):
        im = Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(im)
        u = S / 735.0
        cx, cy, r = 700 * u, 700 * u, 30 * u
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=140, width=max(1, int(2 * u)))
        for i in range(12):
            a = t * 1.2 + i * math.pi / 6
            d.line([cx + math.cos(a) * r * 0.7, cy + math.sin(a) * r * 0.7,
                    cx + math.cos(a) * r * 0.95, cy + math.sin(a) * r * 0.95], fill=200, width=max(1, int(2 * u)))
        d.ellipse([cx - 5 * u, cy - 5 * u, cx + 5 * u, cy + 5 * u], fill=255)
        return np.asarray(im, dtype=np.float32) / 255.0
