# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["manifold3d", "numpy", "svgelements"]
# ///
'''Make a Magic: The Gathering deck box: a body and a lid with raised and sunken art, and optional colored inlays.'''

import argparse, cmath, math, pathlib, re, urllib.request, zipfile
from dataclasses import dataclass, field
import numpy as np
import svgelements
from manifold3d import CrossSection as Shape, Manifold, OpType

# The symbols are Wizards of the Coast's, so they're fetched when needed and never kept in this repo.
ART = 'https://raw.githubusercontent.com/andrewgioia/mana/6ca9e696d3bda2519dcf3eebd96598f84ad9ddd8/svg/{}.svg'
CARD = (63.0, 88.0)
ROOM = 2.0 # mm of space around the cards
CARD_THICKNESS, SPARE_DEPTH = 0.305, 1.7
ENDS = 2.0 # thickness of the top and bottom
MARGIN = 3.0 # flat edge left around the art on each face
LIP, LIP_HEIGHT = 1.2, 8.0
RIDGE_AT, RIDGE_LENGTH, RIDGE_UP = 16.0, 12.0, 5.0 # the ridges that click: how far off center, how long, and how far up the lip
SUNK = 0.6 # depth of the art
POCKET = 1.0 # depth of an inlay's pocket
ENGRAVED = 0.4 # depth of the grooves in an inlay's face
MEDALLION = 6.7 # radius of the disc around a mana symbol
COLORS = {'white': '#F4F1E4', 'blue': '#1E73BE', 'black': '#2A2A2A', 'red': '#D3302F', 'green': '#2E8B46', 'gold': '#D9A520'}
SYMBOLS = {'white': 'w', 'blue': 'u', 'black': 'b', 'red': 'r', 'green': 'g'}


# Flat shapes, in mm. x runs right and y up.

def join(shapes): return Shape.batch_boolean(list(shapes), OpType.Add)
def polygon(points): return Shape.even_odd([(p.real, p.imag) for p in points])
def disc(r, at=0j): return Shape.circle(r, 64).translate((at.real, at.imag))
def size(shape): x0, y0, x1, y1 = shape.bounds(); return x1 - x0, y1 - y0
def spin(shape, degrees): return shape.rotate(degrees)
def mirrored(shape): return shape + shape.mirror((1, 0))


def fit(shape, at=0j, width=None, height=None):
    '''Scale a shape to a width or height and center it.'''
    x0, y0, x1, y1 = shape.bounds()
    k = width / (x1 - x0) if width else height / (y1 - y0)
    return shape.translate((-(x0 + x1) / 2, -(y0 + y1) / 2)).scale((k, k)).translate((at.real, at.imag))


def fit_square(shape, side, at=0j):
    w, h = size(shape)
    return fit(shape, at, width=w * side / max(w, h))


def curve(a, b, c, d, steps=10):
    return [a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * c * t * t * (1 - t) + d * t ** 3 for t in np.linspace(0, 1, steps, endpoint=False)]


def leaf(base, angle, length, width):
    turn = cmath.rect(1, angle)
    def at(x, y): return base + complex(x * length, y * width) * turn
    return polygon(curve(at(0, 0), at(.22, .62), at(.62, .72), at(1, 0)) + curve(at(1, 0), at(.62, -.72), at(.22, -.62), at(0, 0)))


def rounded(w, h, r): return Shape.square((w - 2 * r, h - 2 * r), True).offset(r, quality=48)


def notched(w, h, r):
    '''A rectangle with scooped corners.'''
    return Shape.square((w, h), True) - join(disc(r, complex(x, y)) for x in (-w / 2, w / 2) for y in (-h / 2, h / 2))


def rosette(at, reach, width):
    petals = [leaf(at + cmath.rect(reach * .24 + .45, a), a, (reach * .76 - .45) * (1 if k % 2 else .8), width) for k in range(8) for a in [k * math.pi / 4]]
    return join([disc(reach * .24, at)] + petals)


def garland(start, end, step=3.75, length=4.1, width=1.95, tilt=24):
    '''Pairs of leaves running from the middle out to both ends, with a berry between them.'''
    middle = (start + end) / 2
    parts = [disc(.95, middle)]
    for tip in (start, end):
        ahead, room = (tip - middle) / abs(tip - middle), abs(tip - middle) - 1.5 - length * .9
        count = max(2, int(room / step) + 1)
        for k in range(count):
            for side in (1, -1):
                parts.append(leaf(middle + ahead * (1.5 + k * room / (count - 1)) + side * 1j * ahead * .62, cmath.phase(ahead) + side * math.radians(tilt), length, width))
    return join(parts)


def border(w, h):
    '''A laurel border with a flower in each corner and a line inside it, for a w by h panel. Returns it and the space left inside.'''
    band, gap, line = 5.2, .6, .9
    a, b, corner = w / 2 - gap - band / 2, h / 2 - gap - band / 2, .9
    flowers = [rosette(complex(x * (a - corner), y * (b - corner)), 4.1, 1.75) for x in (1, -1) for y in (1, -1)]
    leaves = [garland(complex(5.6 - a, y * b), complex(a - 5.6, y * b)) for y in (1, -1)] + [garland(complex(x * a, 5.6 - b), complex(x * a, b - 5.6)) for x in (1, -1)]
    inner = 2 * (2 * gap + band)
    ring = notched(w - inner, h - inner, 3.4) - notched(w - inner - 2 * line, h - inner - 2 * line, 3.4)
    # scooping both outlines alike leaves the corners thin, so thicken them to match
    ring += join(disc(3.4 + line, complex(x, y)) - disc(3.4, complex(x, y)) for x in (-1, 1) for y in (-1, 1) for x, y in [(x * (w - inner) / 2, y * (h - inner) / 2)]) ^ notched(w - inner, h - inner, 3.4)
    return join(flowers + leaves + [ring]), w - inner - 2 * line, h - inner - 2 * line


# The Magic art

class Art:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        self.walker = self.load('planeswalker')
        self.symbols = {color: self.load(name) for color, name in SYMBOLS.items()}
        self.title, self.subtitle = self.logo()

    def load(self, name):
        path = self.folder / f'{name}.svg'
        if not path.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(urllib.request.urlopen(ART.format(name), timeout=30).read())
        loops = []
        for loop in svgelements.Path(re.search(r'<path[^>]*? d="([^"]+)"', path.read_text()).group(1)).as_subpaths():
            points = [s.point(t) for s in svgelements.Path(loop) if not isinstance(s, (svgelements.Move, svgelements.Close))
                      for t in ([0] if isinstance(s, svgelements.Line) else np.linspace(0, 1, 10, endpoint=False))]
            if len(points) > 2: loops.append(np.array([(p.x, -p.y) for p in points]))
        return Shape.even_odd(loops)

    def logo(self):
        '''Magic, and The Gathering, without the hairline outline drawn around them.'''
        def thickness(shape): return 2 * shape.area() / sum(np.linalg.norm(p - np.roll(p, 1, 0), axis=1).sum() for p in shape.to_polygons())
        whole = self.load('watermark-mtg')
        x0, y0, x1, y1 = whole.bounds()
        letters = [part for part in whole.decompose() if thickness(part) > .25]
        small = [p for p in letters if p.bounds()[3] < y1 - .55 * (y1 - y0) and p.bounds()[0] > x0 + .4 * (x1 - x0)]
        return join(p for p in letters if p not in small), join(small)

    def stacked(self, width, at):
        '''The logo with The Gathering larger than usual, so it prints.'''
        top, bottom = fit(self.title, width=width), fit(self.subtitle, width=width * .8)
        a, b = size(top)[1], size(bottom)[1]
        total = a + 1.6 + b
        return top.translate((at.real, at.imag + total / 2 - a / 2)) + bottom.translate((at.real, at.imag - total / 2 + b / 2))


# Faces

@dataclass
class Inlay:
    '''A sunken symbol, or the pocket and separate piece that replace it.'''
    color: str
    symbol: Shape
    outline: Shape # the piece's shape
    at: complex
    grooves: Shape = field(default_factory=Shape) # the gaps in the symbol, cut into the piece's face


@dataclass
class Face:
    panel: Shape # the area that's lowered
    raised: Shape # what stays up in it
    inlays: list = field(default_factory=list)


def filled(shape):
    '''The shape without its holes.'''
    return join(Shape.even_odd(p) for p in shape.to_polygons())


def whole(symbol):
    '''One printable outline that takes in every part of a symbol: gaps are closed just enough to join them, and needle tips dropped.'''
    for reach in np.arange(.25, 2, .05):
        shape = filled(symbol.offset(reach).offset(-reach)).offset(-.2).offset(.2).simplify(.01)
        if len(shape.decompose()) == 1: return shape
    raise ValueError('the symbol has parts too far apart to join')


def medallion(art, color, at):
    '''A mana symbol, for the middle of a raised disc.'''
    symbol = fit_square(art.symbols[color], MEDALLION * 1.6, at)
    outline = whole(symbol)
    # drop specks, and widen the thin lines so they print
    grooves = join(p for p in (outline - symbol).decompose() if p.area() > .1).offset(.07) ^ outline
    return Inlay(color, symbol, outline, at, grooves)


def walker_plaque(art, at, height):
    shape = fit(art.walker, at, height=height).offset(-.2).offset(.2) # drops the needle tips, which wouldn't print
    return Inlay('gold', shape, shape, at)


def front(art, w, h, seam):
    '''The planeswalker symbol on the lid, the logo and the five colors on the body.'''
    edge, inside, tall = border(w, h)
    plaque = complex(0, (seam + tall / 2) / 2 + .2)
    rows = [('white', -14.5, 0), ('blue', 0, 0), ('black', 14.5, 0), ('red', -7.25, 1), ('green', 7.25, 1)]
    inlays = [walker_plaque(art, plaque, 19)] + [medallion(art, c, complex(x, 7 - tall / 2 + (1 - row) * 13.4)) for c, x, row in rows]
    flowers = [rosette(complex(x, y), 4.2, 1.8) for x in (18, -18) for y in (plaque.imag, 7.4 - tall / 2)]
    return Face(rounded(w, h, 1.5), join([edge, art.stacked(inside - 3.6, complex(0, .9)), disc(11.5, plaque)] + [disc(MEDALLION, i.at) for i in inlays[1:]] + flowers), inlays)


def back(art, w, h, seam):
    '''The logo on the lid, and the five colors around the planeswalker symbol, as on the back of a card.'''
    edge, inside, tall = border(w, h)
    middle = complex(0, seam - .5 - MEDALLION - 17)
    inlays = [walker_plaque(art, middle, 15.5)] + [medallion(art, c, middle + cmath.rect(17, math.radians(90 - 72 * i))) for i, c in enumerate(SYMBOLS)]
    return Face(rounded(w, h, 1.5), join([edge, art.stacked(inside - 3.6, complex(0, (seam + tall / 2) / 2)), disc(9.5, middle)] + [disc(MEDALLION, i.at) for i in inlays[1:]]), inlays)


def side(art, w, h, seam):
    '''Magic up the side, under the planeswalker symbol.'''
    gap, line, r = .8, .9, 2.4
    outer = notched(w - 2 * gap, h - 2 * gap, r)
    ring = outer - outer.offset(-line)
    room, tall = w - 2 * (gap + line), h - 2 * (gap + line)
    top, bottom = seam - 3, -tall / 2 + 2.5
    title = spin(fit(art.title, width=top - bottom), 90)
    if size(title)[0] > room - 3: title = fit(title, width=room - 3)
    title = title.translate((-sum(title.bounds()[::2]) / 2, (top + bottom) / 2 - sum(title.bounds()[1::2]) / 2))
    return Face(rounded(w, h, 1.5), join([ring, title, fit(art.walker, complex(0, (seam + tall / 2) / 2), height=min(18, (room - 5) * 1.8))]))


# Solids

def sloped(shape, depth):
    '''A cut of that shape and depth, face at z = 0, that prints without supports either way up.

    It's what a cut slanting up and one slanting down have in common, so only the top and bottom edges slope, at 45 degrees.'''
    block = shape.extrude(depth + .2).translate((0, 0, -depth))
    return block.transform([[1, 0, 0, 0], [0, 1, 1, 0], [0, 0, 1, 0]]) ^ block.transform([[1, 0, 0, 0], [0, 1, -1, 0], [0, 0, 1, 0]])


def piece(inlay, gap):
    '''An inlay's separate part, in its place on the face: the pocket's shape, a little smaller all around.'''
    solid = sloped(inlay.outline.offset(-gap), POCKET - .1).trim_by_plane((0, 0, -1), 0)
    return solid - inlay.grooves.extrude(1).translate((0, 0, -ENGRAVED))


class Box:
    def __init__(self, art, cards=60, wall=3.0, lid=36.0, clearance=.15, click=.2, gap=.1, inlays=False):
        self.wall, self.lid, self.clearance, self.click, self.gap = wall, lid, clearance, click, gap
        self.inside = (CARD[0] + ROOM, cards * CARD_THICKNESS + SPARE_DEPTH, CARD[1] + ROOM)
        self.outside = (self.inside[0] + 2 * wall, self.inside[1] + 2 * wall, self.inside[2] + 2 * ENDS)
        w, d, h = self.outside
        self.seam = h - lid
        middle = self.seam - h / 2
        wide, narrow = (w - 2 * MARGIN, h - 2 * MARGIN, middle), (d - 2 * MARGIN, h - 2 * MARGIN, middle)
        # each face, and which way its right and outward point
        self.faces = [(front(art, *wide), (1, 0), (0, -1)), (back(art, *wide), (-1, 0), (0, 1)),
                      (side(art, *narrow), (0, 1), (1, 0)), (side(art, *narrow), (0, -1), (-1, 0))]
        self.inlaid = inlays

    def onto(self, solid, right, out):
        '''Move something made on a flat face at z = 0 onto a side of the box.'''
        w, d, h = self.outside
        return solid.transform([[right[0], 0, out[0], out[0] * w / 2], [right[1], 0, out[1], out[1] * d / 2], [0, 1, 0, h / 2]])

    def column(self, extra, low, high, r):
        '''An upright block, extra mm bigger all around than the space for the cards.'''
        return rounded(self.inside[0] + 2 * extra, self.inside[1] + 2 * extra, r).extrude(high - low).translate((0, 0, low))

    def ridges(self, grow=0):
        '''Low ridges on the front and back of the lip, sloped at 45 degrees. Grown a little, they cut the lid's grooves.'''
        out, y, z = self.clearance + self.click + grow, self.inside[1] / 2 + LIP, self.seam + RIDGE_UP
        long, flat = RIDGE_LENGTH / 2 + grow, .15 + grow
        return Manifold.batch_boolean([Manifold.hull_points(
            [(x + a * long, side * (y - .3), z + b * (flat + out + .3)) for a in (-1, 1) for b in (-1, 1)] +
            [(x + a * (long - out), side * (y + out), z + b * flat) for a in (-1, 1) for b in (-1, 1)])
            for x in (-RIDGE_AT, RIDGE_AT) for side in (-1, 1)], OpType.Add)

    def build(self):
        '''The body and the lid, both where they sit on the closed box.'''
        h, seam, c = self.outside[2], self.seam, self.clearance
        whole = self.column(self.wall, 0, h, 2) - self.column(0, ENDS, h - ENDS, .5)
        cuts = []
        for face, right, out in self.faces:
            sunk = face.panel - face.raised
            if self.inlaid: cuts += [self.onto(sloped(i.outline, POCKET), right, out) for i in face.inlays]
            else: sunk += join([i.symbol for i in face.inlays] or [Shape()])
            cuts.append(self.onto(sloped(sunk, SUNK), right, out))
        whole -= Manifold.batch_boolean(cuts, OpType.Add)
        lid, body = whole.split_by_plane((0, 0, 1), seam)
        lip = self.column(LIP, seam - .5, seam + LIP_HEIGHT - .6, .5 + LIP) + self.column(LIP - .3, seam - .5, seam + LIP_HEIGHT, .2 + LIP)
        if self.click: lip += self.ridges()
        body += lip - self.column(0, 0, h, .5)
        lid -= self.column(LIP + c, seam - 1, seam + LIP_HEIGHT + c, .5 + LIP + c)
        if self.click: lid -= self.ridges(.1)
        return body, lid

    def pieces(self):
        '''Every inlay as (color, the piece on the closed box, the piece as it prints).'''
        for face, right, out in self.faces:
            for i in face.inlays:
                solid = piece(i, self.gap)
                # it prints with its face, the widest part, on the bed
                yield i.color, self.onto(solid, right, out), solid.translate((-i.at.real, -i.at.imag, 0)).rotate((0, 180, 0))


def on_bed(solid, x=0, y=0):
    x0, y0, z0, x1, y1, _ = solid.bounding_box()
    return solid.translate((x - (x0 + x1) / 2, y - (y0 + y1) / 2, -z0))


def save_3mf(path, parts):
    '''Save (name, color, solid) parts as separate objects.'''
    materials, objects, items = '', '', ''
    for n, (name, color, solid) in enumerate(parts):
        mesh = solid.to_mesh()
        vertices = ''.join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in mesh.vert_properties[:, :3].tolist())
        triangles = ''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.tri_verts.tolist())
        materials += f'<base name="{name}" displaycolor="{color}"/>'
        objects += f'<object id="{n + 2}" name="{name}" type="model" pid="1" pindex="{n}"><mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh></object>'
        items += f'<item objectid="{n + 2}"/>'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as package:
        package.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        package.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        package.writestr('3D/3dmodel.model', '<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
                         f'<basematerials id="1">{materials}</basematerials>{objects}</resources><build>{items}</build></model>')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-o', '--output', default='mtg-box', help='folder to save into (mtg-box)')
    parser.add_argument('--inlays', action='store_true', help='make pockets for colored symbols, and the pieces to fill them')
    parser.add_argument('--cards', type=int, default=60, help='how many unsleeved cards it holds (60)')
    parser.add_argument('--clearance', type=float, default=.15, help='gap between the lip and the lid in mm (0.15)')
    parser.add_argument('--click', type=float, default=.2, help='how far the ridges on the lip reach into the lid in mm (0.2), or 0 for none')
    parser.add_argument('--gap', type=float, default=.1, help='gap around each inlay in mm (0.1)')
    parser.add_argument('--art', default=pathlib.Path.home() / '.cache' / 'mtgbox', help='folder the symbols are kept in after the first download')
    args = parser.parse_args()
    if not 0 <= args.click <= .4: parser.error('--click has to be from 0 to 0.4, or the lid gets too thin')
    if args.cards < 40: parser.error('--cards has to be at least 40, or the sides are too narrow for the art')

    box = Box(Art(args.art), args.cards, clearance=args.clearance, click=args.click, gap=args.gap, inlays=args.inlays)
    body, lid = box.build()
    folder = pathlib.Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    apart = box.outside[1] / 2 + 5
    save_3mf(folder / 'box.3mf', [('Body', '#303030', on_bed(body, 0, -apart)), ('Lid', '#303030', on_bed(lid.rotate((180, 0, 0)), 0, apart))])
    print(f'{folder}/box.3mf: {" x ".join(f"{v:.0f}" for v in box.outside)} mm outside, {" x ".join(f"{v:.0f}" for v in box.inside)} mm inside')
    if args.inlays:
        colors = {}
        for color, _, flat in box.pieces(): colors.setdefault(color, []).append(flat)
        for color, flats in colors.items():
            save_3mf(folder / f'inlays-{color}.3mf', [(f'{color.title()} {n + 1}', COLORS[color], on_bed(f, (n - (len(flats) - 1) / 2) * 18)) for n, f in enumerate(flats)])
            print(f'{folder}/inlays-{color}.3mf: {len(flats)} pieces')


if __name__ == '__main__': main()
