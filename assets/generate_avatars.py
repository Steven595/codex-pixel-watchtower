from PIL import Image, ImageDraw
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'avatars'
OUT.mkdir(parents=True, exist_ok=True)
S = 32
SCALE = 3
TRANSPARENT = (0, 0, 0, 0)
outline = (18, 27, 20)
shadow = (48, 55, 40)
skins = [(244,196,151),(224,166,118),(188,125,87),(133,82,61),(247,211,174),(203,151,111),(110,71,57),(231,183,143)]
hairs = [(40,31,26),(83,49,33),(190,128,50),(219,203,156),(49,71,59),(76,61,91),(155,54,45),(29,36,47),(110,70,51),(207,112,74),(80,105,110)]
shirts = [(64,92,55),(100,116,62),(184,130,48),(73,117,126),(163,82,60),(222,211,171),(64,72,61),(100,77,105),(53,103,76),(171,113,91),(76,90,118)]
accents = [(183,232,95),(236,186,79),(135,215,221),(228,130,91),(231,221,178)]

# Each portrait is authored on a tiny grid, then enlarged with nearest-neighbor sampling.
for i in range(44):
    rng = random.Random(9041 + i * 97)
    im = Image.new('RGBA', (S, S), TRANSPARENT)
    d = ImageDraw.Draw(im)
    skin = skins[(i * 5 + i // 3) % len(skins)]
    hair = hairs[(i * 7 + i // 4) % len(hairs)]
    shirt = shirts[(i * 3 + i // 5) % len(shirts)]
    hi = accents[i % len(accents)]
    # Shoulders and collar
    d.rectangle((5,24,26,31), fill=outline)
    d.rectangle((6,25,25,31), fill=shirt)
    d.rectangle((13,25,18,27), fill=hi if i % 3 == 0 else (215,205,164))
    d.rectangle((14,21,17,25), fill=skin)
    # Head silhouette, ears, neck
    d.rectangle((8,8,23,23), fill=outline)
    d.rectangle((9,9,22,22), fill=skin)
    d.rectangle((7,14,9,18), fill=outline); d.rectangle((8,14,9,17), fill=skin)
    d.rectangle((22,14,24,18), fill=outline); d.rectangle((22,14,23,17), fill=skin)
    # face shading
    d.rectangle((10,19,21,22), fill=tuple(max(0,c-14) for c in skin))
    # Hair silhouettes with 8 distinct cut families
    style = i % 8
    d.rectangle((8,6,23,12), fill=outline)
    if style in (0,1,4,6):
        d.rectangle((9,5,22,10), fill=hair)
        for x in range(9,23,4): d.rectangle((x,4,x+2,7), fill=hair)
        d.rectangle((9,10,11,14), fill=hair)
        if style == 1: d.rectangle((19,8,22,16), fill=hair)
        if style == 4: d.rectangle((11,5,20,7), fill=hi)
    elif style == 2:
        d.rectangle((10,3,21,8), fill=hair); d.rectangle((11,1,20,5), fill=hair)
        d.rectangle((9,8,11,12), fill=hair); d.rectangle((21,8,23,12), fill=hair)
    elif style == 3:
        d.rectangle((10,4,21,9), fill=hair); d.rectangle((8,7,23,11), fill=hair)
        d.rectangle((10,11,12,16), fill=hair); d.rectangle((20,11,22,16), fill=hair)
    elif style == 5:
        d.rectangle((9,4,22,9), fill=hair); d.rectangle((8,7,12,11), fill=hair)
        d.rectangle((20,7,24,11), fill=hair); d.rectangle((10,10,13,12), fill=hair)
    elif style == 7:
        d.rectangle((9,5,22,10), fill=hair); d.rectangle((10,3,13,6), fill=hair)
        d.rectangle((18,3,21,6), fill=hair); d.rectangle((8,10,10,14), fill=hair)
    # eyes, brows, nose, mouth; expressions vary slightly
    ey = 14 + (i % 3 == 0)
    d.rectangle((11,ey-1,13,ey), fill=outline)
    d.rectangle((18,ey-1,20,ey), fill=outline)
    d.point((12,ey), fill=(240,230,197)); d.point((19,ey), fill=(240,230,197))
    if i % 4 == 0:
        d.rectangle((10,12,14,12), fill=hair); d.rectangle((17,12,21,12), fill=hair)
    d.rectangle((15,16,16,18), fill=tuple(max(0,c-25) for c in skin))
    mouth_y = 20 if i % 5 else 19
    d.rectangle((14,mouth_y,17,mouth_y), fill=(126,58,53) if i%2 else (150,72,61))
    if i % 2 == 0: d.point((13,18), fill=(226,120,105)); d.point((18,18), fill=(226,120,105))
    # accessories: glasses, hats, headbands, earrings, headset, freckles, beard, hair clips
    acc = i % 11
    if acc in (0,5):
        d.rectangle((10,13,14,16), outline=outline); d.rectangle((17,13,21,16), outline=outline)
        d.rectangle((14,14,17,14), fill=outline)
        if acc == 5: d.point((12,14), fill=(118,191,197)); d.point((19,14), fill=(118,191,197))
    elif acc == 1:
        d.rectangle((8,4,23,7), fill=hi); d.rectangle((10,2,21,4), fill=outline)
    elif acc == 2:
        d.rectangle((8,8,23,9), fill=hi); d.point((21,8), fill=(255,226,130))
    elif acc == 3:
        d.point((8,19), fill=hi); d.point((23,19), fill=hi)
    elif acc == 4:
        d.rectangle((6,12,8,20), fill=hi); d.rectangle((24,12,26,20), fill=hi)
        d.rectangle((7,12,9,13), fill=outline)
    elif acc == 6:
        for x in (11,13,19,21): d.point((x,18), fill=(147,77,63))
    elif acc == 7:
        d.rectangle((11,19,20,22), fill=hair); d.rectangle((12,18,19,20), fill=hair)
    elif acc == 8:
        d.rectangle((9,5,13,6), fill=hi); d.rectangle((19,5,22,6), fill=hi)
    elif acc == 9:
        d.rectangle((20,17,22,19), fill=hi)
    else:
        d.rectangle((12,21,19,22), fill=hair)
    # A tiny shoulder patch / lapel cue keeps silhouettes distinct and UI-readable.
    if i % 3 == 1: d.rectangle((7,27,10,29), fill=hi)
    if i % 3 == 2: d.rectangle((21,27,24,29), fill=hi)
    # Pixel rim and transparent scale-up
    im = im.resize((S*SCALE, S*SCALE), Image.Resampling.NEAREST)
    im.save(OUT / f'avatar_{i+1:02d}.png')

sheet = Image.new('RGBA', (8*S*SCALE, 6*S*SCALE), TRANSPARENT)
for i in range(44):
    avatar = Image.open(OUT / f'avatar_{i+1:02d}.png')
    sheet.alpha_composite(avatar, ((i % 8)*S*SCALE, (i // 8)*S*SCALE))
sheet.save(ROOT / 'avatars-44.png')
# Presentation preview on the project's charcoal/green palette, with spacing between avatars.
cell = 104
preview = Image.new('RGB', (8*cell+24, 6*cell+24), (28,32,27))
pd = ImageDraw.Draw(preview)
for i in range(44):
    x = 12 + (i%8)*cell; y = 12 + (i//8)*cell
    pd.rectangle((x,y,x+91,y+91), fill=(40,47,38), outline=(93,111,63), width=2)
    a = Image.open(OUT / f'avatar_{i+1:02d}.png')
    preview.paste(a, (x+1,y+1), a)
preview.save(ROOT / 'avatars-44-preview.png')
print(f'generated={len(list(OUT.glob("avatar_*.png")))} sheet={ROOT / "avatars-44.png"} preview={ROOT / "avatars-44-preview.png"}')
