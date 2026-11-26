"""Export the real office canvas commands for reproducible visual review."""
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
import time,io,base64
from PIL import Image,ImageDraw,ImageFont
from office_view import OfficeView
from avatars import AvatarImages

root=tk.Tk();root.withdraw()
workspace=tk.PanedWindow(root);workspace.pack(fill='both',expand=True)
names=['架构设计','界面开发','测试验证','文档整理','交互设计','代码审查','编译构建','问题定位','资料检索','工具开发','性能优化','方案规划']
chats=[SimpleNamespace(id=f'person-{i:02}',title=name) for i,name in enumerate(names)]
groups={'a':{'name':'产品设计组','members':[{'id':c.id} for c in chats[:6]]},'b':{'name':'工程研发组','members':[{'id':c.id} for c in chats[6:]]}}
host=SimpleNamespace(root=root,workspace=workspace,show_group_sidebar=lambda p:workspace.add(p),hide_group_sidebar=lambda p:workspace.forget(p),visible=chats,project_groups=SimpleNamespace(store=SimpleNamespace(groups=groups),active={'a':True}),busy_chat_ids=lambda:{chats[i].id for i in (0,6,7,8)})
host.avatars=AvatarImages(root,None,Path('.'))
o=OfficeView(host);o.open();root.geometry('750x1050+0+0');root.deiconify();root.update();o.sync();o.advance(time.monotonic(),.1)
for index,x,y,mode in [(9,104,452+o.offset,'water'),(10,106,739+o.offset,'phone'),(11,790,o.corridor,'walk')]:
 a=o.actors[chats[index].id];a.x=x;a.y=y;a.mode=mode;a.until=time.monotonic()+100;a.route=[]
o.paint_people(time.monotonic())
c=o.canvas
o.resize_scene();o.paint_environment()
im=Image.new('RGB',(c.winfo_width(),c.winfo_height()),'#d8cfc3');d=ImageDraw.Draw(im)
for item in c.find_all():
 kind=c.type(item);coords=c.coords(item)
 def option(k):return c.itemcget(item,k)
 if kind in ('rectangle','oval'):
  box=tuple(round(v) for v in coords);fill=option('fill') or None;outline=option('outline') or None
  getattr(d,'rectangle' if kind=='rectangle' else 'ellipse')(box,fill=fill,outline=outline,width=max(1,round(float(option('width')))))
 elif kind=='line':d.line(coords,fill=option('fill'),width=max(1,round(float(option('width')))))
 elif kind=='text':
  spec=root.tk.splitlist(option('font'));size=int(spec[1]);font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',max(9,round(size*4/3)))
  x,y=coords;anchor=option('anchor');text=option('text');box=d.textbbox((0,0),text,font=font);w=box[2]-box[0];h=box[3]-box[1]
  if anchor in ('center','n','s'):x-=w/2
  elif anchor in ('ne','e','se'):x-=w
  if anchor in ('center','w','e'):y-=h/2
  elif anchor in ('s','sw','se'):y-=h
  d.text((x,y-box[1]),text,font=font,fill=option('fill'))
 elif kind=='image':
  name=option('image')
  if name:
   raw=root.tk.call(name,'data','-format','png')
   if isinstance(raw,str):raw=base64.b64decode(raw)
   sprite=Image.open(io.BytesIO(raw)).convert('RGBA');x,y=coords
   im.paste(sprite,(round(x-sprite.width/2),round(y-sprite.height/2)),sprite)
path=Path('assets/office-reference-preview.png');im.save(path)
o.close()
for job in root.tk.call('after','info'):root.after_cancel(job)
root.destroy();print(path)
