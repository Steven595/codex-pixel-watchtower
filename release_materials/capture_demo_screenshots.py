"""Capture sanitized screenshots of the real Tk UI using isolated demo data only."""
from __future__ import annotations
import os
os.environ.setdefault("LOCALAPPDATA", os.environ.get("TEMP", r"C:\\Temp"))
from pathlib import Path
import tempfile, time, json, sys
from unittest.mock import patch
import tkinter as tk
from PIL import ImageGrab

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import app
from monitor import Chat, Snapshot
from chat_backend import Message
from project_groups import GroupStore

OUT=Path(__file__).resolve().parent/'screenshots'
OUT.mkdir(parents=True,exist_ok=True)

class DemoStore:
    def __init__(self,home):
        self.home=home
        self.meta={}


def capture(root,name):
    root.update_idletasks();root.update();time.sleep(.35);root.update()
    hwnd=root.winfo_id()
    image=ImageGrab.grab(window=hwnd,include_layered_windows=True)
    path=OUT/name
    image.save(path)
    if image.width<300 or image.height<300:raise RuntimeError(f'Unexpectedly small screenshot: {name} {image.size}')
    # Refuse obvious desktop/lock-screen captures instead of shipping them as app screenshots.
    sample=image.resize((1,1)).getpixel((0,0))
    if image.size[0] > 200 and image.size[1] > 200 and sample==(0,0,0):
        raise RuntimeError(f'Window capture returned a blank frame for {name}')
    return {'file':name,'width':image.width,'height':image.height,'bytes':path.stat().st_size}


def main():
    app.init_dpi()
    captured=[]
    with tempfile.TemporaryDirectory(prefix='watchtower-demo-') as temp, \
         patch.object(app,'PREFS',Path(temp)/'settings.json'), \
         patch.object(app.Watchtower,'refresh',lambda self,force=False:None), \
         patch.object(app.Watchtower,'sample_tokens',lambda self:None):
        root=tk.Tk();root.withdraw()
        store=DemoStore(Path(temp)/'isolated-codex-home')
        tower=app.Watchtower(root,store,save=False)
        now=time.time()
        records=[
          ('demo-ui','UI 美术验证','running','正在检查首页头像和字体缩放展示。'),
          ('demo-docs','功能文档整理','done','文档结构已核对，准备交付说明。'),
          ('demo-tests','回归测试运行','running','正在执行隔离的界面回归测试。'),
          ('demo-office','办公室场景预览','done','办公室按演示会话展示。'),
          ('demo-release','发布素材准备','approval','等待人工确认发布信息。'),
          ('demo-notes','演示笔记整理','interrupted','保留演示状态，不连接真实会话。'),
          ('demo-assets','像素素材检查','done','头像素材检查完成。'),
        ]
        chats=tuple(Chat(tid,title,r'C:\\DEMO\\WORKSPACE','CLI',now-i*74,state,
                         plan=((note,'in_progress'),) if state=='running' else (),
                         needs_reply=(state=='approval'))
                    for i,(tid,title,state,note) in enumerate(records))
        tower.snapshot=Snapshot(chats)
        tower.total_tokens.configure(text='\u6f14\u793a\u6a21\u5f0f \u00b7 Token \u7edf\u8ba1\u672a\u8fde\u63a5\u65e5\u5fd7')
        tower.visible=chats
        tower.token_samples=None
        tower.render_key=None
        tower.render()
        root.geometry('520x690+40+40')
        root.deiconify();root.attributes('-topmost',True)
        root.update()
        captured.append(capture(root,'01-home.png'))

        chat=chats[0]
        tower.chat_view.saved[chat.id]=(
            Message('demo-m1','user','请核对这组像素头像在不同字号下的显示效果。'),
            Message('demo-m2','assistant','已在隔离演示环境中核对。头像、消息记录和输入区均正常显示，未连接真实 Codex 会话。'),
            Message('demo-m3','assistant','这张截图用于展示哨塔内嵌单聊界面。'),
        )
        tower.chat_fonts.change(4)
        tower.show_chat(0)
        tower.chat_view.input.delete('1.0','end')
        tower.chat_view.input.insert('1.0','演示草稿：检查结束后再发送（本截图不会发送）')
        root.geometry('900x820+40+40');root.update()
        captured.append(capture(root,'02-chat-zoom.png'))

        tower.back_from_chat();root.update()
        members=[dict(id=c.id,title=c.title,cwd=c.cwd,source=c.source) for c in chats[:4]]
        gid=tower.project_groups.store.create('像素界面验收组',members)
        group_record=tower.project_groups.store.groups[gid]
        group_record['messages']=[
          GroupStore.message('user','演示任务','核对头像动画、单聊排版和群成员识别。'),
          GroupStore.message('agent','UI 美术验证','首页头像使用固定角色；状态色条和工作动画可区分。',thread_id='demo-ui'),
          GroupStore.message('agent','回归测试运行','已用合成数据检查右侧群聊成员头像和字体缩放。',thread_id='demo-tests'),
          GroupStore.message('system','演示状态','这是合成演示记录，不代表真实群任务已执行。'),
        ]
        tower.chat_fonts.change(2)
        tower.project_groups.open(gid)
        group=tower.project_groups
        root.geometry('1380x900+40+40');root.update()
        group.input.delete('1.0','end')
        group.input.insert('1.0','演示草稿（没有发送）')
        captured.append(capture(root,'03-project-sidebar.png'))

        group.hide();root.update()
        tower.office_view.open();root.geometry('1380x980+40+20');root.update()
        captured.append(capture(root,'04-office.png'))

        for job in root.tk.call('after','info'):
            try:root.after_cancel(job)
            except tk.TclError:pass
        root.destroy()
    manifest={'source':'\u771f\u5b9e Tkinter \u7a97\u53e3\u622a\u56fe\uff1b\u4f1a\u8bdd\u3001\u6d88\u606f\u3001\u9879\u76ee\u7ec4\u5747\u4e3a\u5408\u6210\u6f14\u793a\u6570\u636e\u3002',
              'isolated_codex_home':True,'external_messages_sent':False,
              'screenshots':captured}
    (OUT/'screenshots.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
