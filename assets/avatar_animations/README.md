# Pixel avatar asset integration

Asset root: the `assets` directory in this project. Manifest: `avatar_animations/manifest.json`.
44 stable character identifiers: avatar_01 through avatar_44; integer manifest ids are 1 through 44.
Static portraits: avatars/avatar_XX.png (relative to assets).

## Dimensions and timing
All portraits and animation frames are 96x96 RGBA, based on a 32x32 pixel grid enlarged 3x with nearest-neighbor sampling. Background is transparent. Recommended UI sizes: 32, 48 or 64 pixels; use nearest-neighbor resizing.
Each state has four ordered frames: 00 -> 01 -> 02 -> 03 -> repeat.
Duration: 220 ms per frame; 880 ms per cycle; infinite looping.
Idle sequence: resting, blink, shoulders rise, shoulders return.
Work sequence: task badge progress grows over four frames; blink on final frame.

## Manifest contract
Resolve ALL manifest paths relative to the manifest parent directory.
Per character: avatar, work_gif, work_apng, idle_gif, idle_apng, work_frames, idle_frames, work_role.
work_frames and idle_frames each contain four ordered transparent PNG paths.
work_role describes an artwork badge theme, not the Agent's assigned business role.
Original portrait and GIF/APNG paths are preserved.

Tkinter recommendation: load the standalone PNG frames with tk.PhotoImage(file=str(manifest_dir / path)), retain image references, and change the displayed image via widget.after(220, ...).
Cancel the previous callback on state changes and widget destruction. Tkinter does not automatically animate GIF or APNG files.
No reusable UI avatar component currently exists in the inspected application files. app.py, group_view.py, chat creation and runtime status code were not modified.

## Atlases and preview
work-atlas.png and idle-atlas.png are 3072x576, eight character groups per row, six rows. Each character occupies four adjacent 96x96 cells. For one-based id and zero-based frame f:
x = (((id-1) % 8)*4 + f)*96
y = ((id-1)//8)*96
Unused last-row groups remain transparent.
Open preview.html to play all idle/work pairs, with a 32/64 pixel size toggle.
work-preview.png and idle-preview.png are static contact sheets.

## Repairs and validation
Blink frames now restore opaque skin instead of punching transparent holes through the face.
GIF uses one shared palette per animation with a reserved transparent index.
Working frames now include a progressing activity bar.
Added 352 standalone PNG frames.
Validated all 44 static portraits, all 88 GIFs, all 88 APNGs, and all 352 standalone frames: size 96x96, four frames per animation, duration 220 ms, transparent background. All decoded GIF/APNG/PNG frame pixels match exactly. Tkinter PhotoImage successfully loaded all 352 standalone PNG files.
UI state switching and conversation assignment remain for the coordinator to validate.
Rebuild: python assets/generate_animations.py (Pillow required).
