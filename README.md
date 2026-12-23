# Fusion 360 Macros

Python scripts for Autodesk Fusion.

## Installing

In Fusion, open Utilities > Add-Ins > Scripts and Add-Ins (Shift+S), add a script from your device with the + button, and pick the script's folder.

## selectAllFaces

Selects every face of the selected bodies or components.

## indentImage

Cuts an SVG into a flat face, for 3D printing. Run it, pick the SVG, then pick the face and set the options. The image is centered and upright, and its outline shows on the face before you press OK.

| Option | What it does |
| --- | --- |
| Cut | **Slanted** runs the cut inward and down at 45 degrees, so nothing inside the recess overhangs by more than that. **Straight** cuts straight in. **Place only** centers the image on the face as a sketch and stops there, ready for Fusion's own Extrude or Emboss. |
| Up when printed | Which way is up on the printer. Starts as Fusion's own up direction. |
| Image width | The image's width. Its height follows. |
| Depth | How deep the recess goes, measured straight in from the face. |
| Move right, Move up, Rotate | Shift the image from the middle of the face. Rotate is counterclockwise. |
| Invert | Swaps what's cut and what's left. Use it when the SVG has a background rectangle, which would otherwise be cut and leave the image raised. |

Notes:

- The SVG has to be closed shapes. Convert text and strokes to paths, and trace a PNG or JPG first (Inkscape's Trace Bitmap does it).
- A shape inside another is a hole, like the middle of an O, whatever its color.
- Faces that point up are always cut straight, since nothing there overhangs.
- Slanted refuses a face that leans out more than 30 degrees over the print bed, the bottom included.
- A slanted cut shifts the back of the recess down by its depth, so lines thinner than the depth show mostly slope. Print a small tile of each style to compare.
- Keep the wall thicker than the cut is deep. The script doesn't check.
- Detailed SVGs can take Fusion a while.
