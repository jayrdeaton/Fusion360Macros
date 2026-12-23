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
| Cut | **Slanted** runs the cut inward and down at 45 degrees, so nothing inside the recess overhangs by more than that. **Both ways** slopes the top and bottom edges alike, so it prints upright or upside down. **Straight** cuts straight in. **Place only** centers the image on the face as a sketch and stops there, ready for Fusion's own Extrude or Emboss. |
| Up when printed | Which way is up on the printer. Starts as Fusion's own up direction. For Both ways, either end will do. |
| Image width | The image's width. Its height follows. |
| Depth | How deep the recess goes, measured straight in from the face. |
| Move right, Move up, Rotate | Shift the image from the middle of the face. Rotate is counterclockwise. |
| Invert | Swaps what's cut and what's left. Use it when the SVG has a background rectangle, which would otherwise be cut and leave the image raised. |

Notes:

- The SVG has to be closed shapes. Convert text and strokes to paths, and trace a PNG or JPG first (Inkscape's Trace Bitmap does it).
- A shape inside another is a hole, like the middle of an O, whatever its color.
- Faces that point up are always cut straight, since nothing there overhangs.
- Slanted refuses a face that leans out more than 30 degrees over the print bed, the bottom included. Both ways refuses the top as well, since either end could be on the bed.
- Use Both ways before splitting a box whose lid prints upside down, so the image lines up across the seam. Level strokes thinner than twice the depth come out shallower. It makes the cut twice, so it takes longer.
- A slanted cut shifts the back of the recess down by its depth, so lines thinner than the depth show mostly slope. Print a small tile of each style to compare.
- Keep the wall thicker than the cut is deep. The script doesn't check.
- Detailed SVGs can take Fusion a while.

## splitBox

Splits a hollow box into a body and a lid. The body gets a lip on the inside of its wall and the lid a matching step, so they slide together. Print the body upright and the lid upside down, with no supports for the lip.

| Option | What it does |
| --- | --- |
| Lid is toward | Which end of the box the lid is on. |
| Lid height | How much of the box, measured from that end, becomes the lid. |
| Lip height | How far the lip reaches into the lid. |
| Lip thickness | The lip's thickness, taken from the inside of the wall. |
| Clearance | The gap between the lip and the lid, at its side and its tip. Raise it if the lid is too tight. |

Notes:

- The box has to be closed and hollow where it splits, with the same inside shape up the length of the lip.
- The wall needs room for the lip, the clearance and at least 0.4 mm outside them, less the depth of anything cut into it. 3 mm suits the defaults with a 0.6 mm image.
- Cut images into the box first, then split it.

## qrCity

Turns text or a link into a small city that scans as a QR code from above. This one isn't a Fusion script: it runs in a terminal with [uv](https://docs.astral.sh/uv/), which fetches what it needs, and saves a 3MF for a slicer.

```bash
uv run qrCity/qrcity.py "https://example.com" -o city.3mf
```

The 3MF holds two parts, a light base and a dark city, which meet at one height. Print it with a single filament change there, or give each part its own filament. The colors matter: the ground has to be light and the buildings dark.

| Option | What it does |
| --- | --- |
| `--seed` | A different number builds a different city for the same code. |
| `--module` | Width of one QR square in mm. 4 by default, 3.2 at least. |
| `--error` | Error correction, `l`, `m`, `q` or `h`. `h`, the strongest, is the default and scans best at an angle. |
| `--distance`, `--tilt` | How far away, in mm, and how far off straight down it should scan. They set how tall ordinary buildings can be. |
| `--tallest`, `--landmarks` | The height of the downtown towers in mm, and how many there are. |
| `--border` | Width of the light border in squares. 2 by default. The QR standard asks for 4, so widen it if a scanner has trouble. |
| `--base` | Thickness of the light base in mm, which is where the filament changes. |

Shorter text makes a smaller code. A web address with nothing after the domain is put in capitals, which opens the same site and packs into fewer squares.

To check a city before printing, `check.py` renders it as a phone would see it, with shadows, from 45 combinations of distance, tilt and light, and tries two QR readers on each. `--save PREFIX` also saves pictures of it.

```bash
uv run qrCity/check.py city.3mf --save city
```

## mtgBox

Makes a whole Magic: The Gathering deck box for unsleeved cards, with a lid that slides over a lip and clicks shut. Like `qrCity`, it's a command rather than a Fusion script, and needs [uv](https://docs.astral.sh/uv/).

```bash
uv run mtgBox/mtgbox.py -o my-box
uv run mtgBox/mtgbox.py -o my-box --inlays
```

The border, lettering and rims are raised out of a lowered panel, and the symbols are sunk into them. With `--inlays`, the mana symbols and the planeswalker symbols on the front and back become pockets, with separate pieces to print in other colors and glue in. Each piece is the shape of its symbol, in one part: the gaps inside a symbol are grooves in its face. They print face down, as saved.

| Option | What it does |
| --- | --- |
| `-o` | Folder to save into. `mtg-box` by default. |
| `--inlays` | Makes the pockets, and one `inlays-<color>.3mf` for each color. |
| `--cards` | How many unsleeved cards it holds. 60 by default, 40 at least. |
| `--clearance` | Gap between the lip and the lid in mm. 0.15 by default; raise it if the lid is too tight. |
| `--click` | How far the small ridges on the lip reach into the lid, in mm. 0.2 by default. Raise it for a firmer click, up to 0.4, or use 0 for no ridges. |
| `--gap` | Gap around each inlay in mm. 0.1 by default; raise it if the pieces don't fit. |
| `--art` | Folder the symbols are kept in after the first download. |

`box.3mf` has the body and the lid as separate objects, both already the right way up to print (the lid upside down). No supports are needed.

The symbols come from [Mana](https://github.com/andrewgioia/mana) and are downloaded on the first run. They're copyright Wizards of the Coast, so they aren't in this repo.
