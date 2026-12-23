#Author-Jay Deaton
#Description-Split a hollow box into a body and a lid that fit together with a lip

import math, traceback
import adsk.core, adsk.fusion

COMMAND_ID = 'jayrdeatonSplitBox'
UPS = {'+Z': (0, 0, 1), '-Z': (0, 0, -1), '+Y': (0, 1, 0), '-Y': (0, -1, 0), '+X': (1, 0, 0), '-X': (-1, 0, 0)}
STROKE_TOLERANCE = 0.005 # cm
# The least wall to leave outside the lip.
MIN_SKIN = 0.04 # cm

handlers = []


def dot(a, b): return sum(p * q for p, q in zip(a, b))
def as_tuple(p): return (p.x, p.y, p.z)
def number(value): return adsk.core.ValueInput.createByReal(value)


# Outlines, as lists of points in the split's sketch

def strokes(curve):
    evaluator = curve.evaluator
    _, start, end = evaluator.getParameterExtents()
    _, points = evaluator.getStrokes(start, end, STROKE_TOLERANCE)
    return [(p.x, p.y) for p in points]


def segments(loop):
    return [pair for curve in loop.profileCurves for points in [strokes(curve.geometry)] for pair in zip(points, points[1:])]


def bounds(pairs):
    xs, ys = [p[0] for pair in pairs for p in pair], [p[1] for pair in pairs for p in pair]
    return min(xs), min(ys), max(xs), max(ys)


def size(pairs):
    left, bottom, right, top = bounds(pairs)
    return (right - left) * (top - bottom)


def distance(point, pair):
    (ax, ay), (bx, by) = pair
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    along = max(0, min(1, ((point[0] - ax) * dx + (point[1] - ay) * dy) / length)) if length else 0
    return math.dist(point, (ax + along * dx, ay + along * dy))


def thinnest(outer, inner):
    '''The least wall between two loops, measured both ways so that long straight sides count.'''
    return min(min(distance(p, pair) for pair in b for p in a_points)
               for a, b in ((outer, inner), (inner, outer)) for a_points in [[pair[0] for pair in a]])


def check_wall(wall, lip, clearance):
    if lip + clearance + MIN_SKIN > wall + 1e-6:
        raise ValueError(f'The wall is {wall * 10:.2f} mm at its thinnest there. The lip and clearance leave less than {MIN_SKIN * 10:.1f} mm outside them, so use a thinner lip or a thicker wall.')


# Fusion

def native(body, up):
    '''The body in its own component, with up turned to match.'''
    occurrence = body.assemblyContext
    if not occurrence: return body, up
    matrix = occurrence.transform2
    matrix.invert()
    vector = adsk.core.Vector3D.create(*up)
    vector.transformBy(matrix)
    vector.normalize()
    return body.nativeObject, as_tuple(vector)


def base_plane(component, up):
    '''The origin plane square to up.'''
    for plane in (component.xYConstructionPlane, component.xZConstructionPlane, component.yZConstructionPlane):
        if abs(dot(as_tuple(plane.geometry.normal), up)) > 0.9999: return plane
    raise ValueError("The box is turned at an angle inside its component, so it can't be split square to that direction.")


def along(box, up):
    '''How far a bounding box reaches along up, low and high.'''
    ends = [dot(as_tuple(p), up) for p in (box.minPoint, box.maxPoint)]
    return min(ends), max(ends)


def offset_outward(sketch, curves, amount):
    '''Offset a closed loop outward. Which sign is outward depends on the way the loop runs, so check and try the other.'''
    def reach(items):
        boxes = [c.boundingBox for c in items]
        return max(b.maxPoint.x for b in boxes) - min(b.minPoint.x for b in boxes)
    constraints = sketch.geometricConstraints
    for signed in (amount, -amount):
        try: made = constraints.addOffset2(constraints.createOffsetInput(curves, number(signed)))
        except RuntimeError: continue
        if not made: continue
        children = list(made.childCurves)
        if reach(children) > reach(curves): return
        for curve in children: curve.deleteMe()
    raise ValueError('Fusion could not offset the inside of the box to make the lip.')


def rings(sketch):
    '''The profiles with a hole in them, smallest first.'''
    found = [(size(segments(next(l for l in p.profileLoops if l.isOuter))), p) for p in sketch.profiles if p.profileLoops.count > 1]
    return [p for _, p in sorted(found, key=lambda pair: pair[0])]


def extrude(component, profiles, distance_up, same_way, operation, body, name):
    shapes = adsk.core.ObjectCollection.create()
    for profile in profiles: shapes.add(profile)
    extrudes = component.features.extrudeFeatures
    settings = extrudes.createInput(shapes, operation)
    directions = adsk.fusion.ExtentDirections
    settings.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(number(distance_up)),
                              directions.PositiveExtentDirection if same_way else directions.NegativeExtentDirection)
    if body: settings.participantBodies = [body]
    made = extrudes.add(settings)
    if not made: raise ValueError(f'Fusion could not make the {name.lower()}.')
    made.name = name


def split_box(body, up, lid, lip_height, lip, clearance):
    '''Split the box lid cm below its top. The bottom gets a lip on the inside of its wall, the lid a step to take it.'''
    body, up = native(body, up)
    component = body.parentComponent
    low, high = along(body.boundingBox, up)
    height = high - lid
    if height <= low: raise ValueError('The lid is taller than the box.')

    base = base_plane(component, up)
    normal, origin = as_tuple(base.geometry.normal), as_tuple(base.geometry.origin)
    same_way = dot(normal, up) > 0
    settings = component.constructionPlanes.createInput()
    settings.setByOffset(base, number((height - dot(origin, up)) * (1 if same_way else -1)))
    plane = component.constructionPlanes.add(settings)
    plane.name = 'Box split'

    sketch = component.sketches.add(plane)
    sketch.name = 'Box lip'
    sketch.projectCutEdges(body)
    walls = rings(sketch)
    if not walls: raise ValueError('The box has to be hollow where it splits.')
    wall = walls[-1]
    outer = segments(next(l for l in wall.profileLoops if l.isOuter))
    inside = max((l for l in wall.profileLoops if not l.isOuter), key=lambda l: size(segments(l)))
    inner = segments(inside)
    check_wall(thinnest(outer, inner), lip, clearance)

    left, bottom, right, top = bounds(inner)
    middle = as_tuple(sketch.sketchToModelSpace(adsk.core.Point3D.create((left + right) / 2, (bottom + top) / 2, 0)))
    ceiling = adsk.core.Point3D.create(*(m + u * (lip_height + clearance) for m, u in zip(middle, up)))
    if body.pointContainment(ceiling) != adsk.fusion.PointContainment.PointOutsidePointContainment or lip_height + clearance >= lid:
        raise ValueError("The lip would reach the lid's ceiling. Use a taller lid or a shorter lip.")

    curves = list(sketch.findConnectedCurves(inside.profileCurves.item(0).sketchEntity))
    offset_outward(sketch, curves, lip)
    offset_outward(sketch, curves, lip + clearance)
    if len(rings(sketch)) < 3: raise ValueError('Fusion could not work out the lip from that wall.')

    splits = component.features.splitBodyFeatures
    pieces = list(splits.add(splits.createInput(body, plane, True)).bodies)
    if len(pieces) != 2: raise ValueError(f'The split made {len(pieces)} pieces instead of 2.')
    bottom_piece, lid_piece = sorted(pieces, key=lambda b: along(b.boundingBox, up)[0])

    operations = adsk.fusion.FeatureOperations
    lip_ring, gap_ring = rings(sketch)[:2]
    extrude(component, [lip_ring, gap_ring], lip_height + clearance, same_way, operations.CutFeatureOperation, lid_piece, 'Lid step')
    lip_ring = rings(sketch)[0]
    extrude(component, [lip_ring], lip_height, same_way, operations.JoinFeatureOperation, None, 'Box lip') # it only touches the box
    bottom_piece.name, lid_piece.name = 'Box', 'Lid'
    sketch.isVisible = plane.isLightBulbOn = False
    return bottom_piece, lid_piece


# The dialog

class Created(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            command = args.command
            inputs = command.commandInputs
            text = adsk.core.ValueInput.createByString
            body = inputs.addSelectionInput('body', 'Box', 'Pick a hollow box')
            body.addSelectionFilter('SolidBodies')
            body.setSelectionLimits(1, 1)
            up = inputs.addDropDownCommandInput('up', 'Lid is toward', adsk.core.DropDownStyles.TextListDropDownStyle)
            y_up = adsk.core.Application.get().preferences.generalPreferences.defaultModelingOrientation == adsk.core.DefaultModelingOrientations.YUpModelingOrientation
            for name in UPS: up.listItems.add(name, name == ('+Y' if y_up else '+Z'))
            inputs.addValueInput('lid', 'Lid height', 'mm', text('25 mm'))
            inputs.addValueInput('lip_height', 'Lip height', 'mm', text('8 mm'))
            inputs.addValueInput('lip', 'Lip thickness', 'mm', text('1.2 mm'))
            inputs.addValueInput('clearance', 'Clearance', 'mm', text('0.15 mm'))
            for event, handler in ((command.execute, Execute()), (command.validateInputs, Validate()), (command.destroy, Destroy())):
                event.add(handler)
                handlers.append(handler)
        except: fail()


class Validate(adsk.core.ValidateInputsEventHandler):
    def notify(self, args):
        fields = [args.inputs.itemById(n) for n in ('lid', 'lip_height', 'lip', 'clearance')]
        args.areInputsValid = all(f.isValidExpression and f.value > 0 for f in fields)


class Execute(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            inputs = args.command.commandInputs
            body = adsk.fusion.BRepBody.cast(inputs.itemById('body').selection(0).entity)
            split_box(body, UPS[inputs.itemById('up').selectedItem.name], *(inputs.itemById(n).value for n in ('lid', 'lip_height', 'lip', 'clearance')))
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
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        if not adsk.fusion.Design.cast(app.activeProduct): return ui.messageBox('No active Fusion design', 'No Design')

        old = ui.commandDefinitions.itemById(COMMAND_ID)
        if old: old.deleteMe()
        definition = ui.commandDefinitions.addButtonDefinition(COMMAND_ID, 'Split Box', 'Split a hollow box into a body and a lid')
        created = Created()
        definition.commandCreated.add(created)
        handlers.append(created)
        definition.execute()
        adsk.autoTerminate(False)
    except: fail()
