from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageOps
root=Path(__file__).resolve().parent;shots=root/'screenshots';out=root/'github-cover.png'
W,H=1600,980
im=Image.new('RGB',(W,H),'#171b17');d=ImageDraw.Draw(im)
font_path=r'C:\Windows\Fonts\msyh.ttc'
title=ImageFont.truetype(font_path,48);sub=ImageFont.truetype(font_path,22);label=ImageFont.truetype(font_path,20)
for x in range(0,W,32):d.rectangle((x,0,x+2,H),fill='#20271f')
for y in range(0,H,32):d.rectangle((0,y,W,y+2),fill='#20271f')
icon=Image.open(root.parent/'assets'/'watchtower-preview.png').convert('RGB')
icon=ImageOps.fit(icon,(76,76),method=Image.Resampling.NEAREST);im.paste(icon,(52,38))
d.text((150,34),'Codex \u50cf\u7d20\u54e8\u5854',font=title,fill='#d9edc6')
d.text((153,100),'WINDOWS DESKTOP  /  LOCAL CODEX SESSION WATCHTOWER',font=sub,fill='#a8e365')
d.text((153,137),'\u672c\u673a\u4f1a\u8bdd\u770b\u677f  \u00b7  \u50cf\u7d20\u5934\u50cf  \u00b7  \u5355\u804a\u4e0e\u9879\u76ee\u7ec4\u534f\u4f5c',font=sub,fill='#d2d9c7')
panels=[('01-home.png',50,225,390,520,'\u4f1a\u8bdd\u72b6\u6001  \u00b7  64px \u50cf\u7d20\u5934\u50cf'),('02-chat-zoom.png',475,225,500,520,'\u5185\u5d4c\u5355\u804a  \u00b7  \u5b57\u53f7\u53ef\u8c03'),('03-project-sidebar.png',1010,225,540,520,'\u9879\u76ee\u7ec4\u4fa7\u680f  \u00b7  \u6210\u5458\u5934\u50cf')]
for filename,x,y,w,h,caption in panels:
 d.rounded_rectangle((x-6,y-6,x+w+6,y+h+45),radius=7,fill='#080a08',outline='#769552',width=3)
 src=Image.open(shots/filename).convert('RGB');fit=ImageOps.contain(src,(w,h),method=Image.Resampling.LANCZOS)
 px=x+(w-fit.width)//2;py=y+(h-fit.height)//2;im.paste(fit,(px,py))
 d.text((x+10,y+h+10),caption,font=label,fill='#d9edc6')
d.rectangle((18,18,W-19,H-19),outline='#8bb45d',width=3)
d.text((52,904),'DEMO UI  /  SYNTHETIC CHAT DATA  /  NO REAL MESSAGES SENT',font=sub,fill='#aeb9a3')
im.save(out,optimize=True);print(out,im.size,out.stat().st_size)
