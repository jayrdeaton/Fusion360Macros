#Author-Jay Deaton
#Description-Indent an SVG into a flat face, slanted so it prints without overhangs

import math, os, traceback
import adsk.core, adsk.fusion

COMMAND_ID = 'jayrdeatonIndentImage'
SLANTED = 'Slanted (45 degrees, no overhangs)'
BOTH_WAYS = 'Both ways (prints either way up)'
STRAIGHT = 'Straight'
PLACE_ONLY = 'Place only (no cut)'
UPS = {'+Z': (0, 0, 1), '-Z': (0, 0, -1), '+Y': (0, 1, 0), '-Y': (0, -1, 0), '+X': (1, 0, 0), '-X': (-1, 0, 0)}
SLOPE = math.radians(45)
# A face leaning out further than this over the bed is too much of a ceiling itself to slant a cut into.
MAX_LEAN = math.radians(30)
STROKE_TOLERANCE = 0.005 # cm

handlers = []
svg_path = None


# Plain vector math on (x, y, z) tuples

def dot(a, b): return sum(p * q for p, q in zip(a, b))
def scaled(a, s): return tuple(p * s for p in a)
def added(a, b): return tuple(p + q for p, q in zip(a, b))
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def unit(a): return scaled(a, 1 / math.sqrt(dot(a, a)))


def cut_vector(normal, up, depth, slanted):
    '''The path of the cut, from the face to its full depth.

    Every wall of the recess contains this direction, so if it drops at 45 degrees no wall can overhang by more.'''
    inward = scaled(normal, -1)
    rise = dot(normal, up)
    if not slanted or rise >= math.sin(SLOPE) - 1e-9: return scaled(inward, depth)
    if rise < -math.sin(MAX_LEAN) - 1e-9:
        raise ValueError('That face points down at the print bed, so a slanted cut would still leave a ceiling. Pick another face, or use Straight.')
    level = unit(added(inward, scaled(up, rise)))
    direction = added(scaled(level, math.cos(SLOPE)), scaled(up, -math.sin(SLOPE)))
    return scaled(direction, depth / dot(direction, inward))


def image_axes(normal, up, angle):
    '''The image's right and up on the face, seen from outside, turned counterclockwise by angle.'''
    seed = up
    if abs(dot(normal, up)) > 0.999: seed = (0, 1, 0) if abs(up[1]) < 0.9 else (0, 0, -1)
    v = unit(added(seed, scaled(normal, -dot(seed, normal))))
    u = cross(v, normal)
    return (added(scaled(u, math.cos(angle)), scaled(v, math.sin(angle))),
            added(scaled(v, math.cos(angle)), scaled(u, -math.sin(angle))))


# Which regions of the drawing are ink

def area(polygon):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(polygon, polygon[1:] + polygon[:1]))) / 2


def crossings(polygon, y):
    return sorted(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                  for a, b in zip(polygon, polygon[1:] + polygon[:1]) if (a[1] > y) != (b[1] > y))


def inner_point(polygon):
    '''A point well inside a polygon: the middle of its widest span over a few heights.'''
    ys = [p[1] for p in polygon]
    low, high = min(ys), max(ys)
    best = (0, polygon[0])
    for step in (0.5, 0.31, 0.69, 0.17, 0.83):
        y = low + (high - low) * step
        xs = crossings(polygon, y)
        for a, b in zip(xs[::2], xs[1::2]):
            if b - a > best[0]: best = (b - a, ((a + b) / 2, y))
    return best[1]


def contains(polygon, point):
    return sum(x > point[0] for x in crossings(polygon, point[1])) % 2 == 1


def ink_indexes(outlines, invert):
    '''Regions nested an even number deep are ink (the ring of an O), odd ones are holes (its middle).'''
    areas = [area(o) for o in outlines]
    chosen = []
    for i, outline in enumerate(outlines):
        point = inner_point(outline)
        nesting = sum(areas[j] > areas[i] and contains(other, point) for j, other in enumerate(outlines) if j != i)
        if (nesting % 2 == 1) == invert: chosen.append(i)
    return chosen


# Fusion

def as_tuple(p): return (p.x, p.y, p.z)
def as_point(t): return adsk.core.Point3D.create(*t)
def as_vector(t): return adsk.core.Vector3D.create(*t)


def strokes(curve):
    evaluator = curve.evaluator
    _, start, end = evaluator.getParameterExtents()
    _, points = evaluator.getStrokes(start, end, STROKE_TOLERANCE)
    return [as_tuple(p) for p in points]


def outline(profile):
    '''A profile's outer loop as one polygon in sketch space.'''
    loop = next(l for l in profile.profileLoops if l.isOuter)
    pieces = [strokes(c.geometry) for c in loop.profileCurves]
    def gap(a, b): return math.dist(a, b)
    points = pieces.pop(0)
    if pieces and min(gap(points[0], e) for p in pieces for e in (p[0], p[-1])) < min(gap(points[-1], e) for p in pieces for e in (p[0], p[-1])):
        points.reverse()
    while pieces:
        nearest = min(pieces, key=lambda p: min(gap(points[-1], p[0]), gap(points[-1], p[-1])))
        pieces.remove(nearest)
        if gap(points[-1], nearest[-1]) < gap(points[-1], nearest[0]): nearest.reverse()
        points += nearest[1:]
    return [(p[0], p[1]) for p in points]


def extent(points, axis):
    values = [dot(p, axis) for p in points]
    return min(values), max(values)


def sketch_curves(sketch):
    curves = adsk.core.ObjectCollection.create()
    for curve in sketch.sketchCurves: curves.add(curve)
    return curves


def sketch_bounds(sketch):
    boxes = [c.boundingBox for c in sketch.sketchCurves]
    return (min(b.minPoint.x for b in boxes), min(b.minPoint.y for b in boxes),
            max(b.maxPoint.x for b in boxes), max(b.maxPoint.y for b in boxes))


def import_svg(sketch, svg, scale):
    if not sketch.importSVG(svg, 0, 0, scale) or sketch.sketchCurves.count == 0:
        raise ValueError('Fusion found no curves in that SVG. Text and pictures have to be converted to paths first.')
    return sketch_bounds(sketch)


def face_normal(face):
    _, normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
    return unit(as_tuple(normal))


def place_image(face, svg, up, width, angle, right, above):
    '''Draw the SVG on the face, centered and upright. Everything is in the space of the face's own component.'''
    component = face.body.parentComponent
    normal = face_normal(face)
    u, v = image_axes(normal, up, angle)

    points = [p for loop in face.loops for edge in loop.edges for p in strokes(edge)]
    fu, fv = extent(points, u), extent(points, v)
    center = added(added(scaled(u, sum(fu) / 2 + right), scaled(v, sum(fv) / 2 + above)), scaled(normal, dot(points[0], normal)))

    trial = component.sketches.addWithoutEdges(face)
    left, _, far, _ = import_svg(trial, svg, 1)
    trial.deleteMe()

    sketch = component.sketches.addWithoutEdges(face)
    sketch.name = f'Image {os.path.splitext(os.path.basename(svg))[0]}'
    left, bottom, far, top = import_svg(sketch, svg, width / (far - left))
    height = top - bottom

    def to_sketch(p): return as_tuple(sketch.modelToSketchSpace(as_point(p)))
    origin = to_sketch(center)
    su = added(to_sketch(added(center, u)), scaled(origin, -1))
    sv = added(to_sketch(added(center, v)), scaled(origin, -1))
    middle = ((left + far) / 2, (bottom + top) / 2)
    corner = added(origin, added(scaled(su, -middle[0]), scaled(sv, -middle[1])))
    matrix = adsk.core.Matrix3D.create()
    matrix.setWithCoordinateSystem(as_point(corner), as_vector(su), as_vector(sv), as_vector(cross(su, sv)))
    curves = sketch_curves(sketch)
    for curve in curves: curve.isFixed = False # an imported SVG can come in locked
    probe = as_point(strokes(sketch.sketchCurves.item(0).geometry)[0])
    probe.transformBy(matrix)
    moved = sketch.move(curves, matrix)
    if not moved or math.dist(as_tuple(probe), strokes(sketch.sketchCurves.item(0).geometry)[0]) > 0.01:
        raise ValueError('Fusion could not move the image into place.')

    fits = (abs(right) + width / 2 <= (fu[1] - fu[0]) / 2 + 1e-6 and abs(above) + height / 2 <= (fv[1] - fv[0]) / 2 + 1e-6)
    return sketch, center, normal, fits


def native(face, up):
    '''The face in its own component, with up turned to match.'''
    occurrence = face.assemblyContext
    if not occurrence: return face, up
    matrix = occurrence.transform2
    matrix.invert()
    vector = as_vector(up)
    vector.transformBy(matrix)
    return face.nativeObject, unit(as_tuple(vector))


def place_only(place):
    '''Center the image on the face as a plain sketch, with no cut. Returns whether it fits.'''
    face, up = native(place['face'], place['up'])
    return place_image(**{**place, 'face': face, 'up': up})[3]


def sweep_cut(component, body, ink, start, vector, name):
    '''Cut the ink out of one body along the vector.'''
    path_sketch = component.sketches.add(component.xYConstructionPlane)
    path_sketch.name = f'{name} cut direction'
    line = path_sketch.sketchCurves.sketchLines.addByTwoPoints(
        path_sketch.modelToSketchSpace(as_point(start)), path_sketch.modelToSketchSpace(as_point(added(start, vector))))
    path_sketch.isVisible = False

    sweeps = component.features.sweepFeatures
    settings = sweeps.createInput(ink, component.features.createPath(line, False), adsk.fusion.FeatureOperations.CutFeatureOperation)
    settings.orientation = adsk.fusion.SweepOrientationTypes.ParallelOrientationType
    settings.participantBodies = [body]
    cut = sweeps.add(settings)
    if not cut: raise ValueError('Fusion could not make the cut. A simpler SVG usually fixes it.')
    cut.name = f'Indent {name}'
    return cut


def indent_image(face, svg, up, width, depth, style=SLANTED, invert=False, angle=0, right=0, above=0):
    '''Cut the image into the face. Lengths are in cm, as everywhere in Fusion's API. Returns the cut and whether it fits.

    Both ways cuts the body slanting down and a copy of it slanting up, then joins the two. That leaves only what both
    cuts remove, so every edge that would overhang slopes, printed upright or upside down.'''
    face, up = native(face, up)
    body, component = face.body, face.body.parentComponent
    normal = face_normal(face)
    vectors = [cut_vector(normal, up, depth, style != STRAIGHT)]
    if style == BOTH_WAYS: vectors.append(cut_vector(normal, scaled(up, -1), depth, True))
    sketch, center, _, fits = place_image(face, svg, up, width, angle, right, above)

    profiles = list(sketch.profiles)
    if not profiles: raise ValueError('That SVG has no closed shapes to cut.')
    ink = adsk.core.ObjectCollection.create()
    for i in ink_indexes([outline(p) for p in profiles], invert): ink.add(profiles[i])
    if ink.count == 0: raise ValueError('Nothing is left to cut. Try it without Invert.')

    bodies = [body]
    if len(vectors) > 1:
        copied = component.features.copyPasteBodies.add(body)
        if not copied: raise ValueError('Fusion could not copy the body for a Both ways cut.')
        bodies.append(copied.bodies.item(0))
    for target, vector in zip(bodies, vectors): cut = sweep_cut(component, target, ink, center, vector, sketch.name)
    if len(bodies) > 1:
        tools = adsk.core.ObjectCollection.create()
        tools.add(bodies[1])
        cut = component.features.combineFeatures.add(component.features.combineFeatures.createInput(body, tools))
    sketch.isVisible = False
    return cut, fits


# The dialog

def read(inputs):
    '''Where the image goes, and how to cut it (None for Place only).'''
    def value(name): return inputs.itemById(name).value
    def picked(name): return inputs.itemById(name).selectedItem.name
    return {
        'face': adsk.fusion.BRepFace.cast(inputs.itemById('face').selection(0).entity), 'svg': svg_path,
        'up': UPS[picked('up')], 'width': value('width'), 'angle': value('angle'), 'right': value('right'), 'above': value('above')
    }, None if picked('style') == PLACE_ONLY else {'depth': value('depth'), 'style': picked('style'), 'invert': value('invert')}


class Created(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            command = args.command
            inputs = command.commandInputs
            number = adsk.core.ValueInput.createByString
            face = inputs.addSelectionInput('face', 'Face', 'Pick a flat face')
            face.addSelectionFilter('PlanarFaces')
            face.setSelectionLimits(1, 1)
            style = inputs.addDropDownCommandInput('style', 'Cut', adsk.core.DropDownStyles.TextListDropDownStyle)
            for name in (SLANTED, BOTH_WAYS, STRAIGHT, PLACE_ONLY): style.listItems.add(name, name == SLANTED)
            up = inputs.addDropDownCommandInput('up', 'Up when printed', adsk.core.DropDownStyles.TextListDropDownStyle)
            y_up = adsk.core.Application.get().preferences.generalPreferences.defaultModelingOrientation == adsk.core.DefaultModelingOrientations.YUpModelingOrientation
            for name in UPS: up.listItems.add(name, name == ('+Y' if y_up else '+Z'))
            inputs.addValueInput('width', 'Image width', 'mm', number('40 mm'))
            inputs.addValueInput('depth', 'Depth', 'mm', number('0.8 mm'))
            inputs.addValueInput('right', 'Move right', 'mm', number('0 mm'))
            inputs.addValueInput('above', 'Move up', 'mm', number('0 mm'))
            inputs.addValueInput('angle', 'Rotate', 'deg', number('0 deg'))
            inputs.addBoolValueInput('invert', 'Invert (SVG has a background)', True, '', False)
            for event, handler in ((command.execute, Execute()), (command.executePreview, Preview()), (command.validateInputs, Validate()), (command.inputChanged, Changed()), (command.destroy, Destroy())):
                event.add(handler)
                handlers.append(handler)
        except: fail()


class Changed(adsk.core.InputChangedEventHandler):
    '''Hides the cut's own options for Place only.'''
    def notify(self, args):
        if args.input.id != 'style': return
        cutting = args.input.selectedItem.name != PLACE_ONLY
        for name in ('depth', 'invert'): args.inputs.itemById(name).isVisible = cutting


class Validate(adsk.core.ValidateInputsEventHandler):
    def notify(self, args):
        inputs = args.inputs
        args.areInputsValid = all(inputs.itemById(n).isValidExpression and inputs.itemById(n).value > 0 for n in ('width', 'depth') if inputs.itemById(n).isVisible)


class Preview(adsk.core.CommandEventHandler):
    '''Shows where the image will go. The cut itself waits for OK, since a detailed SVG can take a while.'''
    def notify(self, args):
        try:
            place, _ = read(args.command.commandInputs)
            place_only(place)
        except: pass # OK reports whatever is wrong


class Execute(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            place, cut = read(args.command.commandInputs)
            fits = indent_image(**place, **cut)[1] if cut else place_only(place)
            if not fits: adsk.core.Application.get().userInterface.messageBox('Done, but the image runs past the edge of the face.', 'Indent Image')
        except ValueError as error:
            args.executeFailed = True
            args.executeFailedMessage = str(error)
        except:
            args.executeFailed = True
            args.executeFailedMessage = traceback.format_exc()


class Destroy(adsk.core.CommandEventHandler):
    def notify(self, args): adsk.terminate()


def fail():
    adsk.core.Application.get().userInterface.messageBox(f'Failed:\n{traceback.format_exc()}')


def run(context):
    global svg_path
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        if not adsk.fusion.Design.cast(app.activeProduct): return ui.messageBox('No active Fusion design', 'No Design')

        dialog = ui.createFileDialog()
        dialog.title = 'Pick an SVG to indent'
        dialog.filter = 'SVG (*.svg)'
        if dialog.showOpen() != adsk.core.DialogResults.DialogOK: return
        svg_path = dialog.filename

        old = ui.commandDefinitions.itemById(COMMAND_ID)
        if old: old.deleteMe()
        definition = ui.commandDefinitions.addButtonDefinition(COMMAND_ID, 'Indent Image', 'Indent an SVG into a flat face')
        created = Created()
        definition.commandCreated.add(created)
        handlers.append(created)
        definition.execute()
        adsk.autoTerminate(False)
    except: fail()
