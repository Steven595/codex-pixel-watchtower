from PIL import Image, ImageDraw
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'avatars'
OUT = ROOT / 'avatar_animations'
WORK = OUT / 'work'
IDLE = OUT / 'idle'
WORK.mkdir(parents=True, exist_ok=True)
IDLE.mkdir(parents=True, exist_ok=True)
CELL = 96
FRAME_COUNT = 4
DURATION = 220
roles = [
    ('coding','编码', (183,232,95)), ('research','检索', (135,215,221)),
    ('writing','写作', (236,186,79)), ('design','设计', (228,130,91)),
    ('testing','测试', (171,200,104)), ('review','审查', (221,210,165)),
    ('planning','规划', (160,184,113)), ('building','构建', (135,215,221)),
    ('analysis','分析', (236,186,79)), ('communication','协作', (228,130,91)),
    ('debugging','调试', (183,232,95))]

def tile(draw, x, y, coords, color):
    for dx,dy in coords:
        draw.rectangle((x+dx,y+dy,x+dx+2,y+dy+2), fill=color)

def working_frame(base, frame, role_idx):
    img = base.copy()
    d = ImageDraw.Draw(img)
    if frame == 3:
        blink(img, base, role_idx)
    # Native 3px workstation grid, readable at 32px and 64px UI sizes.
    _, _, accent = roles[role_idx % len(roles)]
    ink = (18,27,20,255)
    def rect(box, color):
        x0,y0,x1,y1 = box
        d.rectangle((x0*3,y0*3,x1*3+2,y1*3+2), fill=color)
    # Desk and laptop in front of the shoulders, below the face.
    rect((1,29,30,31), ink)
    rect((2,29,29,29), (143,107,66,255))
    rect((2,30,29,30), (96,72,47,255))
    rect((4,21,23,28), ink)
    rect((5,22,22,27), (81,104,104,255))
    rect((6,23,21,26), (27,46,45,255))
    rect((7,24,10,24), accent)
    rect((12,24,17,24), (135,215,221,255))
    rect((7,26,13,26), (135,215,221,255))
    rect((15+frame,26,15+frame,26), accent)
    rect((3,28,24,29), ink)
    rect((4,28,23,28), (138,158,148,255))
    rect((12,29,16,29), (81,104,104,255))
    # Coffee cup, dark coffee surface, handle and rising steam.
    rect((25,24,28,28), ink)
    rect((26,25,28,27), (239,216,167,255))
    rect((26,24,28,24), (95,57,35,255))
    rect((29,25,30,27), (239,216,167,255))
    rect((29,26,29,26), ink)
    rect((25,29,30,29), (193,175,135,255))
    steam_x = (26,27,27,26)[frame]
    steam_y = (22,21,20,21)[frame]
    rect((steam_x,steam_y,steam_x,steam_y), (214,220,195,255))
    rect((steam_x+1,steam_y-2,steam_x+1,steam_y-2), (151,169,146,255))
    return img

def idle_frame(base, frame, role_idx=0):
    img = base.copy()
    d = ImageDraw.Draw(img)
    # Gentle shoulder breathing. Only shift the lower body pixels by one native pixel.
    if frame == 2:
        body = img.crop((15,72,81,96))
        img.paste((0,0,0,0), (15,72,81,96))
        img.alpha_composite(body, (15,69))
    if frame == 1:
        blink(img, base, role_idx)
    return img

def blink(img, base, role_idx):
    d = ImageDraw.Draw(img)
    eye_y = (14 + (role_idx % 3 == 0))*3
    skin = base.getpixel((39,51))
    # Restore opaque skin rather than cutting transparent holes in the face.
    for x in (33,54):
        d.rectangle((x,eye_y-3,x+8,eye_y+2), fill=skin)
        d.rectangle((x,eye_y,x+8,eye_y+2), fill=(18,27,20,255))

def save_gif(frames, path):
    colors=sorted({pixel[:3] for frame in frames for pixel in frame.getdata() if pixel[3]})
    assert len(colors) < 256
    lookup={color:i+1 for i,color in enumerate(colors)}
    palette=[0,0,0]+[c for color in colors for c in color]
    palette += [0]*(768-len(palette))
    indexed=[]
    for frame in frames:
        im=Image.new('P',frame.size)
        im.putpalette(palette)
        im.putdata([lookup[p[:3]] if p[3] else 0 for p in frame.getdata()])
        indexed.append(im)
    indexed[0].save(path,save_all=True,append_images=indexed[1:],duration=DURATION,
                    loop=0,disposal=2,transparency=0,optimize=False)

manifest = {'frame_size':[CELL,CELL], 'frames_per_animation':FRAME_COUNT, 'frame_duration_ms':DURATION, 'loop':0, 'characters':[]}
work_atlas = Image.new('RGBA',(8*FRAME_COUNT*CELL,6*CELL),(0,0,0,0))
idle_atlas = Image.new('RGBA',(8*FRAME_COUNT*CELL,6*CELL),(0,0,0,0))
for i in range(44):
    source = SOURCE / f'avatar_{i+1:02d}.png'
    base = Image.open(source).convert('RGBA')
    if base.size != (CELL,CELL): base = base.resize((CELL,CELL),Image.Resampling.NEAREST)
    role_key, role_name, _ = roles[i % len(roles)]
    work_frames = [working_frame(base,f,i) for f in range(FRAME_COUNT)]
    idle_frames = [idle_frame(base,f,i) for f in range(FRAME_COUNT)]
    save_gif(work_frames, WORK/f'avatar_{i+1:02d}_{role_key}.gif')
    # PIL GIF transparency can damage palette index zero; create RGBA APNG as canonical lossless animation too.
    work_frames[0].save(WORK/f'avatar_{i+1:02d}_{role_key}.png', save_all=True, append_images=work_frames[1:], duration=DURATION, loop=0, disposal=0, blend=0)
    save_gif(idle_frames, IDLE/f'avatar_{i+1:02d}.gif')
    idle_frames[0].save(IDLE/f'avatar_{i+1:02d}.png', save_all=True, append_images=idle_frames[1:], duration=DURATION, loop=0, disposal=0, blend=0)
    frame_paths={}
    for state, frames in [('work',work_frames),('idle',idle_frames)]:
        folder=OUT/'frames'/f'avatar_{i+1:02d}'/state
        folder.mkdir(parents=True,exist_ok=True)
        for f, image in enumerate(frames): image.save(folder/f'{f:02d}.png')
        frame_paths[state+'_frames']=[f'frames/avatar_{i+1:02d}/{state}/{f:02d}.png' for f in range(FRAME_COUNT)]
    col,row = i%8,i//8
    for f in range(FRAME_COUNT):
        work_atlas.alpha_composite(work_frames[f], ((col*FRAME_COUNT+f)*CELL,row*CELL))
        idle_atlas.alpha_composite(idle_frames[f], ((col*FRAME_COUNT+f)*CELL,row*CELL))
    manifest['characters'].append({'id':i+1,'avatar':f'../avatars/avatar_{i+1:02d}.png','work_gif':f'work/avatar_{i+1:02d}_{role_key}.gif','work_apng':f'work/avatar_{i+1:02d}_{role_key}.png','idle_gif':f'idle/avatar_{i+1:02d}.gif','idle_apng':f'idle/avatar_{i+1:02d}.png','work_role':role_name,**frame_paths})
work_atlas.save(OUT/'work-atlas.png')
idle_atlas.save(OUT/'idle-atlas.png')
(OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
# Static contact previews: first frame for every character on project dark olive cards.
for state, framesets, name in [('work',[working_frame(Image.open(SOURCE/f'avatar_{i+1:02d}.png').convert('RGBA'),0,i) for i in range(44)],'work-preview.png'),('idle',[idle_frame(Image.open(SOURCE/f'avatar_{i+1:02d}.png').convert('RGBA'),0) for i in range(44)],'idle-preview.png')]:
    preview=Image.new('RGB',(8*108+20,6*108+20),(28,32,27)); pd=ImageDraw.Draw(preview)
    for i,im in enumerate(framesets):
        x=10+(i%8)*108; y=10+(i//8)*108
        pd.rectangle((x,y,x+99,y+99),fill=(40,47,38),outline=(93,111,63),width=2)
        preview.paste(im,(x+2,y+2),im)
    preview.save(OUT/name)
print('characters',len(manifest['characters']),'work_gifs',len(list(WORK.glob('*.gif'))),'idle_gifs',len(list(IDLE.glob('*.gif'))),'atlases',work_atlas.size,idle_atlas.size)

