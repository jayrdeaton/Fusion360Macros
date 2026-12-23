# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["segno", "manifold3d", "numpy"]
# ///
'''Turn text or a link into a city that scans as a QR code from above. Saves a two part 3MF: a light base and a dark city.'''

import argparse, math, random, re, zipfile
from dataclasses import dataclass
import segno
from manifold3d import Manifold, OpType

PODIUM = 0.8 # mm of solid dark covering each whole square, which is what scans; the buildings stand on it
OVERLAP = 0.05 # mm each podium square grows, so ones that only meet at a corner are joined
ALLEY = 0.15 # how far walls stand in from the edge of their squares, in squares
RECESS = 0.5 # mm the windows go in
SETBACK = 0.6 # mm a tower's top steps in
LEAN = 0.35 # how far a building may cover the square beside it, in squares
APART = 3.5 # least distance between downtown towers, in squares
MIDTOWN = 1.7 # how far past the safe height the buildings around downtown may go
SQUARES_PER_LANDMARK = 170 # a bigger code can hide more squares and still scan
SLENDER = 7 # tallest a building can be for its width
STADIUM = 0.8 # height of the corner squares' rings, against their limit
SIZES = [(3, 2), (2, 3), (2, 2), (3, 1), (1, 3), (2, 1), (1, 2), (1, 1)]


@dataclass
class Building:
    '''A block of squares, in squares, and what stands on it, in mm above the base.'''
    x0: int
    y0: int
    x1: int
    y1: int
    height: float = 0
    tier: float = 0 # where the top steps in, or 0
    style: str = 'grid'
    ring: bool = False # a corner square's outer ring, hollow in the middle
    plain: bool = False # nothing on the roof

    def thin(self): return min(self.x1 - self.x0, self.y1 - self.y0)


def box(x0, y0, z0, x1, y1, z1): return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])
def union(parts): return Manifold.batch_boolean(parts, OpType.Add)


def compact(text):
    '''A bare web address in capitals, which means the same and packs into fewer squares.'''
    return text.upper() if re.fullmatch(r'https?://[a-zA-Z0-9.-]+/?', text) else text


def read_code(text, error):
    '''The dark squares as (column, row from the bottom), and how many squares a side.'''
    rows = [list(r) for r in segno.make(compact(text), error=error, micro=False).matrix]
    count = len(rows)
    return {(x, count - 1 - y) for y, row in enumerate(rows) for x, dark in enumerate(row) if dark}, count


class City:
    def __init__(self, text, seed=1, module=4.0, error='h', distance=350.0, tilt=8.0, tallest=40.0, landmarks=None, base=2.0, border=2.0):
        self.random = random.Random(seed)
        self.dark, self.count = read_code(text, error)
        self.module, self.distance, self.tilt, self.tallest, self.landmarks, self.base = module, distance, math.radians(tilt), tallest, landmarks, base
        self.inset, self.border = ALLEY * module, border
        if landmarks is None: self.landmarks = round(self.count ** 2 / SQUARES_PER_LANDMARK)
        self.buildings = self.plan()

    def limit(self, b):
        '''The tallest a building can be before it leans too far over the squares beside it, at the scan distance and tilt.'''
        middle, slide = self.count / 2, LEAN * self.module + self.inset
        reach = max(math.hypot(x - middle, y - middle) for x in (b.x0, b.x1) for y in (b.y0, b.y1)) * self.module
        low, high = 0, self.tallest
        for _ in range(30):
            mid = (low + high) / 2
            if mid * (reach / (self.distance - mid) + math.tan(self.tilt)) > slide: high = mid
            else: low = mid
        return low

    def width(self, b): return b.thin() * self.module - 2 * self.inset

    def plan(self):
        rng, middle, far = self.random, self.count / 2, self.count - 7
        stadiums, found = [], []
        for x, y in ((0, 0), (0, far), (far, far)):
            ring = Building(x, y, x + 7, y + 7, style='tall', ring=True, plain=True)
            ring.height = self.limit(ring) * STADIUM
            stadiums += [ring, Building(x + 2, y + 2, x + 5, y + 5, ring.height + 0.8, style='band', plain=True)]
        free = {c for c in self.dark if not any(s.x0 <= c[0] < s.x1 and s.y0 <= c[1] < s.y1 for s in stadiums)}
        for x, y in sorted(free, key=lambda c: (math.hypot(c[0] + .5 - middle, c[1] + .5 - middle), c)):
            if (x, y) not in free: continue
            options = [Building(x - i, y - j, x - i + w, y - j + d) for w, d in SIZES for i in range(w) for j in range(d)
                       if all((x - i + p, y - j + q) in free for p in range(w) for q in range(d))]
            def squares(b): return (b.x1 - b.x0) * (b.y1 - b.y0)
            best = max(map(squares, options))
            b = rng.choice([o for o in options if squares(o) == best] if rng.random() < 0.75 else options)
            free -= {(p, q) for p in range(b.x0, b.x1) for q in range(b.y0, b.y1)}
            top = min(self.limit(b) - 1, self.width(b) * SLENDER)
            b.height = max(PODIUM + 2, top * rng.uniform(0.45, 1))
            b.style = rng.choice(['grid', 'grid', 'tall', 'band'])
            found.append(b)

        # Downtown and midtown: towers past the limit, tallest in the middle. Each hides a square or two at an angle,
        # which error correction repairs, so there are only a few and the tallest stand apart.
        def center(b): return (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2
        def rank(b): return math.dist(center(b), (middle, middle)) / self.count - 0.25 * min(b.thin(), 2)
        ranked, tall = sorted(found, key=rank), []
        for b in ranked:
            if len(tall) == self.landmarks: break
            if any(math.dist(center(b), center(t)) < APART for t in tall): continue
            b.height = max(b.height, min(self.tallest * rng.uniform(0.6, 1), self.width(b) * SLENDER))
            tall.append(b)
        for b in [b for b in ranked if b not in tall][:self.landmarks * 3]:
            b.height = min(max(b.height, self.limit(b) * rng.uniform(1, MIDTOWN)), self.width(b) * SLENDER)
        for b in found:
            if self.width(b) > 4 and b.height > 12 and rng.random() < 0.7: b.tier = b.height * rng.uniform(0.6, 0.8)
        return stadiums + found

    def walls(self, b, inset=0):
        '''The building's outline in mm.'''
        gap = self.inset + inset
        return b.x0 * self.module + gap, b.y0 * self.module + gap, b.x1 * self.module - gap, b.y1 * self.module - gap

    def solids(self, b):
        z = self.base
        x0, y0, x1, y1 = self.walls(b)
        body = box(x0, y0, z, x1, y1, z + (b.tier or b.height))
        if b.ring:
            hole = self.module - 2 * self.inset
            return [body - box(x0 + hole, y0 + hole, z - 1, x1 - hole, y1 - hole, z + b.height + 1)]
        parts = [body]
        if b.tier:
            x0, y0, x1, y1 = self.walls(b, SETBACK)
            parts.append(box(x0, y0, z, x1, y1, z + b.height))
        return parts if b.plain else parts + self.roof(b, x0, y0, x1, y1, z + b.height)

    def roof(self, b, x0, y0, x1, y1, z):
        '''Masts, water tanks, stair houses and air conditioners, all inside the roof's edge.'''
        rng, sink = self.random, 0.2
        w, d = x1 - x0, y1 - y0
        if b.height > 20 and min(w, d) > 3.5:
            at = [(x0 + x1) / 2, (y0 + y1) / 2]
            return [Manifold.cylinder(1 + sink, 1.3, 1.3, 24).translate(at + [z - sink]), Manifold.cylinder(4 + sink, 0.9, 0.45, 16).translate(at + [z - sink])]
        kind = rng.choice(['units', 'units', 'tank', 'house', 'bare'])
        if kind == 'tank':
            r = 0.8
            at = [rng.uniform(x0 + 1.1, x1 - 1.1), rng.uniform(y0 + 1.1, y1 - 1.1)]
            return [Manifold.cylinder(1 + sink, r, r, 20).translate(at + [z - sink]), Manifold.cylinder(0.5, r, 0.2, 20).translate(at + [z + 1])]
        if kind == 'house':
            a, c = rng.uniform(1.2, 1.7), rng.uniform(1.2, 1.7)
            x, y = rng.uniform(x0 + .3, x1 - .3 - a), rng.uniform(y0 + .3, y1 - .3 - c)
            return [box(x, y, z - sink, x + a, y + c, z + rng.uniform(0.8, 1.4))]
        if kind == 'units':
            across, deep, parts = max(1, round(w / 3)), max(1, round(d / 3)), []
            for i in range(across):
                for j in range(deep):
                    if rng.random() < 0.3: continue
                    a, c = rng.uniform(0.8, 1.3), rng.uniform(0.8, 1.3)
                    x, y = x0 + w * (i + .5) / across, y0 + d * (j + .5) / deep
                    parts.append(box(x - a / 2, y - c / 2, z - sink, x + a / 2, y + c / 2, z + rng.uniform(0.5, 0.9)))
            return parts
        return []

    def openings(self, b):
        '''Windows in rows up every wall, a few missing, and a door.'''
        rng, cuts = self.random, []
        floor, door = rng.uniform(1.9, 2.4), rng.randrange(4)

        def facade(side, inset, low, high, with_door):
            x0, y0, x1, y1 = self.walls(b, inset)
            start, end = (x0, x1) if side < 2 else (y0, y1)
            face, out = ((y0, -1), (y1, 1), (x0, -1), (x1, 1))[side]
            near, far = sorted((face - out * RECESS, face + out * 0.3))
            def cut(middle, z, width, height):
                a, c = middle - width / 2, middle + width / 2
                cuts.append(box(a, near, z, c, far, z + height) if side < 2 else box(near, a, z, far, c, z + height))
            z, high = self.base + low + 0.7, self.base + high - 0.7
            if with_door and high - z > 1.5:
                cut((start + end) / 2, self.base + low, 1.1, 1.7)
                z = self.base + low + 2.4
            room = end - start - 1.2
            if b.style == 'band':
                bays = max(1, round(room / 4))
                wide = room / bays - (0.5 if bays > 1 else 0)
            else:
                bays = max(1, int((room + 0.7) / 1.6))
                wide = min(1.0, room / bays - 0.6) if bays > 1 else min(1.2, room)
            spots = [start + 0.6 + room * (i + .5) / bays for i in range(bays)]
            tall = floor * 4 - 0.8 if b.style == 'tall' else 1.1
            while z + 1.1 <= high:
                height = min(tall, high - z)
                for spot in spots:
                    if b.style != 'grid' or rng.random() > 0.08: cut(spot, z, wide, height)
                z += height + (0.8 if b.style == 'tall' else floor - 1.1)

        for side in range(4):
            facade(side, 0, PODIUM, b.tier or b.height, side == door)
            if b.tier: facade(side, SETBACK, b.tier, b.height, False)
        return cuts

    def build(self):
        m, z = self.module, self.base
        ground = [box(x * m - OVERLAP, y * m - OVERLAP, z, (x + 1) * m + OVERLAP, (y + 1) * m + OVERLAP, z + PODIUM) for x, y in self.dark]
        city = union(ground + [s for b in self.buildings for s in self.solids(b)]) - union([c for b in self.buildings for c in self.openings(b)])
        low, high = -self.border * m, (self.count + self.border) * m
        return box(low, low, 0, high, high, z), city


def object_xml(number, name, solid):
    mesh = solid.to_mesh()
    vertices = ''.join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in mesh.vert_properties[:, :3].tolist())
    triangles = ''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.tri_verts.tolist())
    return f'<object id="{number}" name="{name}" type="model" pid="1" pindex="{number - 2}"><mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh></object>'


def save_3mf(path, base, city):
    '''One object of two parts, so a slicer can give each its own filament.'''
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
             '<basematerials id="1"><base name="Light" displaycolor="#FFFFFF"/><base name="Dark" displaycolor="#202020"/></basematerials>'
             + object_xml(2, 'Base', base) + object_xml(3, 'City', city) +
             '<object id="4" name="QR City" type="model"><components><component objectid="2"/><component objectid="3"/></components></object>'
             '</resources><build><item objectid="4"/></build></model>')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as package:
        package.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        package.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        package.writestr('3D/3dmodel.model', model)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('text', help='the text or link to put in the code')
    parser.add_argument('-o', '--output', default='qr-city.3mf')
    parser.add_argument('--seed', type=int, default=1, help='a different number builds a different city')
    parser.add_argument('--module', type=float, default=4, help='width of one QR square in mm (4)')
    parser.add_argument('--error', choices=['l', 'm', 'q', 'h'], default='h', help='error correction, h the strongest (h)')
    parser.add_argument('--distance', type=float, default=350, help='how far away it is scanned from, in mm (350). Farther allows taller buildings')
    parser.add_argument('--tilt', type=float, default=8, help='how far off straight down it still has to scan, in degrees (8). Less allows taller buildings')
    parser.add_argument('--tallest', type=float, default=40, help='tallest building in mm (40)')
    parser.add_argument('--landmarks', type=int, help='how many tall downtown towers (by default, more for a bigger code)')
    parser.add_argument('--base', type=float, default=2, help='thickness of the light base in mm (2)')
    parser.add_argument('--border', type=float, default=2, help='width of the light border in squares (2). The QR standard asks for 4')
    args = parser.parse_args()
    if args.border < 0.5: parser.error('--border has to be at least 0.5 squares')
    if args.module < 3.2: parser.error('--module has to be at least 3.2 mm, or the smallest buildings are too thin to print')

    city = City(args.text, args.seed, args.module, args.error, args.distance, args.tilt, args.tallest, args.landmarks, args.base, args.border)
    base, buildings = city.build()
    save_3mf(args.output, base, buildings)
    side = (city.count + 2 * args.border) * args.module
    print(f'{args.output}: {city.count} x {city.count} squares, {side:.0f} x {side:.0f} mm, {len(city.buildings)} buildings, tallest {max(b.height for b in city.buildings):.0f} mm, {buildings.num_tri()} triangles')
    print(f'Change from light to dark filament at {args.base:g} mm.')


if __name__ == '__main__': main()
