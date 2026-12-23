# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy", "numba", "opencv-python-headless", "zxing-cpp"]
# ///
'''Render a QR city as a phone would see it, shadows included, and check that it scans.'''

import argparse, functools, math, re, zipfile
import cv2, numba, numpy as np, zxingcpp

LIGHT, DARK = 0.80, 0.07 # how much light each filament returns


class Mesh:
    '''Every triangle's corners.'''
    def __init__(self, corners): self.corners = corners


def load(path):
    '''The city, and how light each of its triangles is.'''
    model = zipfile.ZipFile(path).read('3D/3dmodel.model').decode()
    corners, shades = [], []
    for name, mesh in re.findall(r'<object id="\d+" name="(\w+)"[^>]*><mesh>(.*?)</mesh>', model, re.S):
        v = np.array(re.findall(r'x="([^"]+)" y="([^"]+)" z="([^"]+)"', mesh), float)
        t = np.array(re.findall(r'v1="(\d+)" v2="(\d+)" v3="(\d+)"', mesh), int)
        corners.append(v[t])
        shades.append(np.full(len(t), LIGHT if name == 'Base' else DARK))
    return Mesh(np.concatenate(corners)), np.concatenate(shades)


@numba.njit(cache=True)
def raster(tri, size):
    '''Nearest triangle at each pixel. tri is x, y in pixels and nearness (bigger is nearer), linear on screen.'''
    near, which = np.full((size, size), -1e18), np.full((size, size), -1)
    for i in range(len(tri)):
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = tri[i]
        area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        if abs(area) < 1e-9: continue
        for y in range(max(0, int(min(ay, by, cy))), min(size - 1, int(max(ay, by, cy)) + 1) + 1):
            for x in range(max(0, int(min(ax, bx, cx))), min(size - 1, int(max(ax, bx, cx)) + 1) + 1):
                u = ((bx - x) * (cy - y) - (cx - x) * (by - y)) / area
                v = ((cx - x) * (ay - y) - (ax - x) * (cy - y)) / area
                if u < 0 or v < 0 or u + v > 1: continue
                z = u * az + v * bz + (1 - u - v) * cz
                if z > near[y, x]: near[y, x], which[y, x] = z, i
    return near, which


def basis(toward):
    f = toward / np.linalg.norm(toward)
    r = np.cross([0, 0, 1] if f[2] < 0.7 else [0, 1, 0], f); r /= np.linalg.norm(r)
    return np.stack([r, np.cross(f, r), f])


def heading(tilt, turn): return np.array([math.sin(tilt) * math.cos(turn), math.sin(tilt) * math.sin(turn), math.cos(tilt)])


def centered(corners):
    '''The city moved over the origin, and how far its corners reach.'''
    low, high = corners.min((0, 1)), corners.max((0, 1))
    return corners - np.array([*(low + high)[:2] / 2, 0]), np.linalg.norm((high - low)[:2]) / 2


@functools.lru_cache(maxsize=8)
def shine(city, sun):
    '''Where a lamp sun degrees above the horizon reaches: its direction, axes, scale and depth map.'''
    points, reach = centered(city.corners)
    lamp = heading(math.radians(90 - sun), 0.9)
    L, span = basis(lamp), 1400
    zoom = span / 2 / (reach * 1.2)
    flat = points @ L.T
    shadow, _ = raster(np.stack([flat[..., 0] * zoom + span / 2, flat[..., 1] * zoom + span / 2, flat[..., 2]], -1), span)
    return lamp, L, span, zoom, shadow


def view(city, shades, distance, tilt, turn, sun, size=900, fill=0.42):
    '''A gray photo from distance mm away, tilted from straight above, with a lamp sun degrees above the horizon.'''
    points, reach = centered(city.corners)
    normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]); normals /= np.linalg.norm(normals, axis=1)[:, None] + 1e-12

    lamp, L, span, zoom, shadow = shine(city, sun)
    toward = heading(math.radians(tilt), math.radians(turn))
    V = basis(toward)
    seen = points @ V.T
    depth = distance - seen[..., 2]
    focal = size * fill / reach * distance
    near, which = raster(np.stack([size / 2 + focal * seen[..., 0] / depth, size / 2 - focal * seen[..., 1] / depth, 1 / depth], -1), size)
    ys, xs = np.nonzero(which >= 0)
    d = 1 / near[ys, xs]
    world = np.stack([(xs - size / 2) * d / focal, (size / 2 - ys) * d / focal, distance - d], -1) @ V
    n = normals[which[ys, xs]]
    p = (world + n * 0.15) @ L.T
    sx, sy = (np.clip((p[:, i] * zoom + span / 2).round().astype(int), 0, span - 1) for i in (0, 1))
    lit = p[:, 2] > shadow[sy, sx] - 0.15
    glow = 0.45 + 0.55 * np.clip(n @ lamp, 0, 1) / math.sin(math.radians(sun)) * lit
    photo = np.full((size, size), 0.35)
    photo[ys, xs] = shades[which[ys, xs]] * glow
    photo = cv2.GaussianBlur(np.clip(photo, 0, 1) ** (1 / 2.2), (0, 0), 1.0) + np.random.default_rng(0).normal(0, 0.015, (size, size))
    return (np.clip(photo, 0, 1) * 255).astype(np.uint8)


def scans(photo):
    '''What two different readers make of it.'''
    zxing = next((r.text for r in zxingcpp.read_barcodes(photo)), '')
    try: opencv = cv2.QRCodeDetector().detectAndDecode(photo)[0]
    except cv2.error: opencv = ''
    return zxing, opencv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('--save', help='also save the straight down view and a skyline here, as PREFIX-top.png and PREFIX-skyline.png')
    args = parser.parse_args()
    city, shades = load(args.model)
    if args.save:
        cv2.imwrite(f'{args.save}-top.png', view(city, shades, 350, 0, 0, 60))
        cv2.imwrite(f'{args.save}-skyline.png', view(city, np.where(shades > 0.5, 0.8, 0.3), 420, 68, -62, 45, 1400, 0.62))

    texts, passed, total = set(), 0, 0
    print('Each cell is reader 1, reader 2 at tilts of 0, 5, 10, 15 and 20 degrees')
    for sun in (75, 50, 35):
        for distance in (250, 350, 500):
            row = []
            for tilt in (0, 5, 10, 15, 20):
                found = scans(view(city, shades, distance, tilt, 25, sun))
                texts |= {t for t in found if t}
                row.append(''.join('Y' if t else '-' for t in found))
                passed, total = passed + any(found), total + 1
            print(f'lamp {sun} degrees up, phone {distance} mm away:', '  '.join(row))
    print(f'{passed} of {total} views scanned, reading {sorted(texts)}')


if __name__ == '__main__': main()
