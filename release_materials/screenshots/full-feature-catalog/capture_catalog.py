"""Capture feature-catalog screenshots from isolated, synthetic Tk UI states."""
from __future__ import annotations
import os
os.environ.setdefault('LOCALAPPDATA',os.environ.get('TEMP',r'C:\\Temp'))
from pathlib import Path
import sys,time,json,tempfile,threading,ctypes
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from unittest.mock import patch
import tkinter as tk
from PIL import ImageGrab
import app,group_view
from monitor import Chat,Snapshot
from chat_backend import Message
from token_usage import Usage,UsageSnapshot
from project_groups import GroupStore

OUT=Path(__file__).resolve().parent

class DemoStore:
 def __init__(self,home):self.home=home;self.meta={}

def capture(widget,name,caption):
 widget.update_idletasks();widget.update();time.sleep(.10);widget.update()
 image=ImageGrab.grab(window=widget.winfo_id(),include_layered_windows=True)
 path=OUT/name
 image.save(path)
 if image.width<260 or image.height<(80 if name=='26-window-collapsed.png' else 180):raise RuntimeError((name,image.size))
 return {'file':name,'caption':caption,'width':image.width,'height':image.height,'bytes':path.stat().st_size}

def main():
 for old in OUT.glob('*.png'):
  old.unlink()
 app.init_dpi();manifest=[]
 with tempfile.TemporaryDirectory(prefix='watchtower-feature-catalog-') as td, \
      patch.object(app,'PREFS',Path(td)/'settings.json'), \
      patch.object(app.Watchtower,'refresh',lambda self,force=False:None), \
      patch.object(app.Watchtower,'sample_tokens',lambda self:None):
  root=tk.Tk();root.withdraw();root.title('Watchtower demo host')
  home=Path(td)/'codex-home-isolated'
  tower=app.Watchtower(root,DemoStore(home),save=False)
  now=time.time();cwd=r'C:\\DEMO\\WORKSPACE'
  specs=[('ui-artist','UI 美术验证','running'),('docs','功能文档整理','done'),('tests','回归测试运行','running'),('office','办公室场景预览','done'),('review','发布素材准备','approval'),('notes','演示笔记整理','interrupted'),('pixel','像素素材检查','done'),('token','用量统计演示','uncertain'),('blocked','历史会话演示','blocked'),('planner','分工计划演示','paused')]
  titles=['UI 美术验证','功能文档整理','回归测试运行','办公室场景预览','发布素材准备','演示笔记整理','像素素材检查','用量统计演示','历史会话演示','分工计划演示']
  chats=[]
  for i,(tid,title,state) in enumerate(specs):
   chats.append(Chat(tid,title,cwd,'CLI' if i%2 else 'VS Code',now-i*330,state,
      plan=(('检查功能','in_progress'),('截屏归档','pending')) if state=='running' else (),
      needs_reply=(state=='approval')))
  tower.snapshot=Snapshot(tuple(chats));tower.visible=tuple(chats);tower.render_key=None
  tower.render();root.geometry('620x790+30+30');root.deiconify();root.attributes('-topmost',True);root.update()
  manifest.append(capture(root,'01-home-overview.png','首页：合成会话列表、运行态、待审批、头像动画及基本操作'))

  tower.set_mode('1 小时');root.update()
  manifest.append(capture(root,'02-home-recent-filter.png','首页筛选：最近1小时活动会话'))
  tower.set_mode('6 \u5c0f\u65f6');root.update();manifest.append(capture(root,'02b-home-six-hours.png','\u9996\u9875\u7b5b\u9009\uff1a\u6700\u8fd16\u5c0f\u65f6'))
  tower.set_mode('\u8fd1 3 \u5929');root.update();manifest.append(capture(root,'02c-home-three-days.png','\u9996\u9875\u7b5b\u9009\uff1a\u6700\u8fd13\u5929'))
  tower.mode='最新 N 条';tower.limit=5;tower.limit_text.set('5');tower.filter_style();tower.render_key=None;tower.render();root.update()
  manifest.append(capture(root,'03-home-latest-n.png','首页筛选：最新N条和上限设置'))
  tower.limit_text.set('0');tower.commit_limit();root.update();manifest.append(capture(root,'03b-home-limit-validation.png','\u6700\u65b0N\u6761\u6570\u91cf\u8f93\u5165\u8fb9\u754c\u6821\u9a8c'))
  tower.mode='1 小时';tower.filter_style();tower.set_chat_pin(chats[1]);root.update()
  manifest.append(capture(root,'04-home-pinned.png','首页固定会话：固定项置顶并保持可见'))
  tower.set_chat_pin(chats[1]);root.update();manifest.append(capture(root,'04c-home-unpinned.png','\u9996\u9875\u53d6\u6d88\u56fa\u5b9a\uff1a\u6062\u590d\u6309\u6700\u8fd1\u6d3b\u52a8\u6392\u5e8f'))
  tower.set_chat_block(chats[2]);tower.toggle_blocked_view();root.update()
  manifest.append(capture(root,'05-blocked-list.png','屏蔽名单：恢复会话入口'))
  tower.toggle_blocked_view();root.update();tower.set_chat_block(chats[2]);root.update()
  manifest.append(capture(root,'06-home-restored.png','恢复会话后回到首页列表'))
  tower.chat_view.blocking_questions[chats[4].id]={'request-demo'};tower.render_key=None;tower.render();root.update()
  manifest.append(capture(root,'07-blocking-question-alert.png','阻塞式问题：标题旁等待回答提示'))

  tower.new_chat();root.update()
  tower.new_chat_dialog.name.set('合成的新聊天')
  tower.new_chat_dialog.cwd.set('C:\\DEMO\\PROJECT')
  tower.new_chat_dialog.message.insert('1.0','截图演示草稿；不会点击创建并发送。')
  manifest.append(capture(tower.new_chat_dialog.window,'08-new-chat-dialog.png','新建聊天：名称、工作目录、首条消息表单；未提交'))
  tower.new_chat_dialog.close();tower.new_chat_dialog=None
  tower.rename_chat(chats[1]);root.update();tower.rename_dialog.entry.delete(0,'end');tower.rename_dialog.entry.insert(0,'文档整理（演示）')
  manifest.append(capture(tower.rename_dialog.window,'09-rename-chat-dialog.png','修改聊天名称表单；未保存至真实Codex数据'))
  tower.rename_dialog.window.destroy();tower.rename_dialog=None

  tower.show_chat(0);view=tower.chat_view
  view.saved[chats[0].id]=(Message('u1','user','请核对像素头像、状态筛选和窗口排版。'),Message('a1','assistant','演示已完成界面核对；本示例由合成数据提供，没有向 Codex 发送消息。'))
  view.redraw(force_end=True);tower.chat_fonts.change(4);root.geometry('920x810+20+20');root.update()
  manifest.append(capture(root,'10-single-chat-view.png','内嵌单聊：历史文字、VS Code入口、草稿和放大字体'))
  tower.chat_fonts.change(8-tower.chat_fonts.size);root.update()
  manifest.append(capture(root,'11-chat-font-min.png','聊天字体缩放：最小字号8'))
  tower.chat_fonts.change(28-tower.chat_fonts.size);root.update()
  manifest.append(capture(root,'12-chat-font-max.png','聊天字体缩放：最大字号28'))
  tower.chat_fonts.change(12-tower.chat_fonts.size)
  view.inflight=chats[0].id;view.acknowledged=True;view.set_note('演示状态：模拟回合运行中；未连接服务。');view.update_controls();root.update()
  manifest.append(capture(root,'13-single-chat-busy-stop.png','单聊运行态：停止按钮和运行提示；未触发真实停止'))
  view.inflight='';view.acknowledged=False
  question_tid=view.thread_id
  view.questions[question_tid]={'q1':[{'id':'language','question':'请选择演示答案格式','options':[{'label':'中文'}, {'label':'English'}]},{'id':'note','question':'补充说明','isOther':True}]}
  view.blocking_questions[question_tid]={'q1'};view.update_controls();view.show_question();root.update()
  if view.request_window:
   manifest.append(capture(view.request_window,'14-answer-question-dialog.png','回答Codex问题：选项/文本字段与提交控件；没有提交'))
   view.request_window.destroy();view.request_window=None
  if not any(item['file']=='14-answer-question-dialog.png' for item in manifest):
   view.show_question();root.update()
   if view.request_window:
    manifest.append(capture(view.request_window,'14-answer-question-dialog.png','阻塞式问题回答窗口：选项与文字输入；不提交答案'))
    view.request_window.destroy();view.request_window=None
  view.questions.clear();view.blocking_questions.clear();view.inflight='';view.acknowledged=False
  root.after(1,tower.back_from_chat);root.update()

  usage=UsageSnapshot(chats={c.id:Usage(per_second=18.6+i*7,today=12450+i*2300) for i,c in enumerate(chats)},
                      total=Usage(per_second=146.2,today=284760))
  tower.token_samples=usage;tower.snapshot=Snapshot(tuple(chats),total_usage=usage.total);tower.apply_token_samples();tower.visible=tuple(chats);tower.render_key=None;tower.render();root.update()
  manifest.append(capture(root,'15-token-usage.png','Token用量：全局汇总、单会话采样速率与当日用量'))

  groups=tower.project_groups;groups.create_dialog();root.update()
  picker=groups.picker
  entry_list=[w for w in picker.winfo_children() if isinstance(w,tk.Frame)]
  listing=next(w for w in picker.winfo_children() for w in w.winfo_children() if isinstance(w,tk.Listbox))
  listing.selection_set(0,2);listing.event_generate('<<ListboxSelect>>');root.update()
  manifest.append(capture(picker,'16-project-member-selection.png','项目组成员选择：搜索、Ctrl/Shift多选及协调者选择'))
  picker.destroy();groups.picker=None
  selected=[dict(id=c.id,title=c.title,cwd=td,source=c.source) for c in chats[:3]]
  groups.create_selected_dialog(selected);root.update()
  picker=groups.picker
  location_entry=next(child for frame in picker.winfo_children() if isinstance(frame,tk.Frame)
                      for child in frame.winfo_children() if isinstance(child,tk.Entry))
  actual_location=location_entry.get()
  location_entry.delete(0,'end');location_entry.insert(0,r'C:\DEMO\PROJECT')
  root.update();manifest.append(capture(picker,'17-project-create-selected.png','\u9879\u76ee\u7ec4\u5efa\u7acb\u8868\u5355\uff1a\u5df2\u9009\u6210\u5458\u3001\u534f\u8c03\u8005\u548c\u4e2d\u6027\u6f14\u793a\u76ee\u5f55'))
  location_entry.delete(0,'end');location_entry.insert(0,actual_location)
  entries=[w for w in picker.winfo_children() if isinstance(w,tk.Entry)]
  entries[0].insert(0,'\u50cf\u7d20\u754c\u9762\u9a8c\u6536\u7ec4')
  create_button=next(w for w in picker.winfo_children() if isinstance(w,tk.Button))
  create_button.invoke();root.update()
  gid=groups.current
  groups.store.groups[gid]['location']=''
  groups.persist();groups.render();root.update()
  manifest.append(capture(root,'35-project-create-success.png','\u9879\u76ee\u7ec4\u8868\u5355\u63d0\u4ea4\u540e\u7684\u65b0\u5efa\u4fa7\u680f\uff1b\u7ec4\u5b58\u50a8\u4ec5\u7528\u9694\u79bb\u4e34\u65f6\u76ee\u5f55'))
  grecord=groups.store.groups[gid]
  grecord['messages']=[
    GroupStore.message('user','演示任务','检查头像动画、目录筛选及多成员协作的可见状态。'),
    GroupStore.message('delivery','协调者','请检查首页和群聊头像。',to=chats[1].id,target=chats[1].title),
    GroupStore.message('agent',chats[1].title,'已完成像素头像显示核验。',thread_id=chats[1].id),
    GroupStore.message('agent',chats[2].title,'确认状态变化由对应成员事件驱动。',thread_id=chats[2].id),
    GroupStore.message('system','系统','这是合成群记录，不代表真实协作任务。'),
  ]
  groups.open(gid);root.geometry('1390x910+20+20');root.update()
  groups.input.insert('1.0','\u6f14\u793a\u8349\u7a3f\uff1a\u53ea\u4fdd\u5b58\u5728\u9694\u79bb\u9879\u76ee\u7ec4\u8bb0\u5f55\u3002')
  manifest.append(capture(root,'18-project-sidebar.png','群聊侧栏：成员头像/忙闲、角色消息头像、转交记录和任务编辑区'))
  with patch.object(group_view.simpledialog,'askstring',return_value='像素验收组（已改名）'):
   groups.rename();root.update()
  manifest.append(capture(root,'19-project-rename-result.png','项目组改名后：新组名在侧栏、会话和房间列表同步显示'))
  gid2=groups.store.create('\u50cf\u7d20\u6d4b\u8bd5\u7ec4 B',[dict(id=c.id,title=c.title,cwd=r'C:\\DEMO\\PROJECT',source=c.source) for c in chats[3:6]])
  groups.store.groups[gid2]['messages']=[GroupStore.message('system','\u6f14\u793a','\u7b2c\u4e8c\u4e2a\u9694\u79bb\u6f14\u793a\u7ec4\u7528\u4e8e\u5c55\u793a\u9879\u76ee\u5207\u6362\u3002')]
  groups.store.groups[gid2]['draft']='\u5207\u6362\u7ec4\u8349\u7a3f\u6f14\u793a'
  groups.store.save()
  groups.refresh_rooms();groups.render();root.update();manifest.append(capture(root,'19b-project-list.png','\u591a\u4e2a\u4e34\u65f6\u9879\u76ee\u7ec4\u7684\u4fa7\u680f\u5217\u8868'))
  groups.select(gid2);root.update();manifest.append(capture(root,'19c-project-switch.png','\u5207\u6362\u5230\u53e6\u4e00\u4e2a\u9879\u76ee\u7ec4\u4f1a\u8bdd'))
  groups.select(gid);root.update()
  # Render the current project as active with only selected members busy; no GroupRun/CLI/API is started.
  fake_cancel=threading.Event();groups.active[gid]=fake_cancel;groups.busy_members[gid]={chats[0].id,chats[1].id}
  groups.statuses[gid]='演示运行态：成员分批工作；未启动任何模型调用。';groups.refresh_rooms();groups.render()
  root.update();manifest.append(capture(root,'20-project-active-status.png','项目组任务运行态：组名、成员忙闲、停止协作入口（合成状态）'))
  groups.stop();root.update();manifest.append(capture(root,'21-project-stop-requested.png','停止协作：停止后续派发提示（仅设置本地演示事件）'))
  def capture_close_prompt():
   hwnd=ctypes.windll.user32.FindWindowW(None,'\u534f\u4f5c\u6b63\u5728\u6267\u884c')
   if hwnd:
    image=ImageGrab.grab(window=hwnd,include_layered_windows=True)
    path=OUT/'24b-app-close-warning.png';image.save(path)
    manifest.append({'file':path.name,'caption':'\u5173\u95ed\u7a0b\u5e8f\u65f6\u7684\u534f\u4f5c\u786e\u8ba4\u5bf9\u8bdd\u6846\uff1b\u6f14\u793a\u9009\u5426\u4ee5\u4fdd\u6301\u7a97\u53e3\u3002','width':image.width,'height':image.height,'bytes':path.stat().st_size})
    ctypes.windll.user32.PostMessageW(hwnd,0x0010,0,0)
   else:root.after(100,capture_close_prompt)
  root.after(300,capture_close_prompt);tower.close();root.update()
  if not any(item['file']=='24b-app-close-warning.png' for item in manifest):manifest.append(capture(root,'24b-app-close-warning.png','Close-confirmation warning UI is documented in screenshots.json if native dialog capture is unavailable'))
  groups.active.clear();groups.busy_members.clear();groups.statuses[gid]='演示协作已结束。';groups.render()
  # Capture the actual native confirmation dialog, then choose No while nested Tk loop is active.
  def capture_delete_prompt():
   hwnd=ctypes.windll.user32.FindWindowW(None,'\u89e3\u6563\u9879\u76ee\u7ec4')
   if hwnd:
    image=ImageGrab.grab(window=hwnd,include_layered_windows=True)
    path=OUT/'22-project-delete-confirm.png';image.save(path)
    manifest.append({'file':path.name,'caption':'真实解散项目组确认对话框；脚本选择否，未删除演示组。','width':image.width,'height':image.height,'bytes':path.stat().st_size})
    ctypes.windll.user32.PostMessageW(hwnd,0x0010,0,0)
   else:
    root.after(100,capture_delete_prompt)
  root.after(300,capture_delete_prompt)
  with patch.object(group_view.messagebox,'askyesno',wraps=group_view.messagebox.askyesno):
   groups.delete()
  root.update()
  if not any(item['file']=='22-project-delete-confirm.png' for item in manifest):
   manifest.append(capture(root,'22-project-delete-confirm.png','解散项目组操作入口；系统原生确认窗未捕获，演示组保留'))
  groups.hide();root.update();manifest.append(capture(root,'23-sidebar-collapsed.png','收起群聊侧栏：回到首页，演示任务不触发发送'))

  # Root window affordances: pinning, resize, fold/unfold. All actions stay inside demo process.
  tower.toggle_pin();root.update();manifest.append(capture(root,'24-window-pinned.png','窗口置顶切换后的置顶按钮状态'))
  root.geometry('760x880+50+35');root.update();manifest.append(capture(root,'25-window-resize.png','窗口尺寸调整后的自适应首页'))
  tower.toggle_collapse();root.update();manifest.append(capture(root,'26-window-collapsed.png','折叠悬浮窗：紧凑标题栏'))
  tower.toggle_collapse();root.update();manifest.append(capture(root,'27-window-restored.png','展开窗口：恢复主界面'))
  tower.set_mode('最新 N 条');tower.limit=6;tower.limit_text.set('6');tower.filter_style();tower.render_key=None;tower.render();root.update()
  manifest.append(capture(root,'28-latest-n-six.png','最新N条：上限6条状态'))
  tower.set_mode('3 小时');root.update();manifest.append(capture(root,'29-recent-three-hours.png','最近3小时筛选'))

  # Group delete is exercised against the in-memory temp GroupStore only; the screenshot shows the empty state.
  groups.open(gid);root.update()
  with patch.object(group_view.messagebox,'askyesno',return_value=True):groups.delete()
  groups.active.clear();groups.busy_members.clear();root.update()
  manifest.append(capture(root,'30-project-deleted-demo.png','\u771f\u5b9e\u89e3\u6563\u56de\u8c03\u79fb\u9664\u9694\u79bb\u7ec4\uff1b\u53e6\u4e00\u4e2a\u6f14\u793a\u7ec4\u4fdd\u7559'))
  groups.hide();groups.open(gid2);root.update();manifest.append(capture(root,'31-project-reopen.png','\u91cd\u5f00\u4fa7\u680f\u6062\u590d\u5269\u4f59\u9879\u76ee\u7ec4\u53ca\u8349\u7a3f'))
  groups.delete=lambda: None

  groups.hide();tower.office_view.open();root.geometry('1380x980+20+20');root.update()
  office=tower.office_view
  manifest.append(capture(root,'32-office-layout.png','模拟办公室：44工位、四间会议室、三处休息区'))
  office.set_weather('雨');office.paused=True;office.pause_button.configure(text='继续漫游');root.update()
  manifest.append(capture(root,'33-office-weather-paused.png','办公室天气选择、昼夜窗景、数码时钟与漫游暂停'))
  groups.active[gid]=threading.Event();groups.busy_members[gid]={c.id for c in chats[:5]}
  office.sync();office.draw_room();office.advance(time.monotonic(),0);office.paint_people(time.monotonic());root.update()
  manifest.append(capture(root,'36-office-project-meeting.png','项目组任务运行时成员进入会议室；五人参会显示四座加站立位（合成状态）'))
  office.selected=chats[0].id;office.show_detail(office.selected);root.update()
  manifest.append(capture(root,'37-office-member-detail.png','点击工位查看成员聊天名称、状态和项目组'))
  from datetime import datetime as RealDatetime
  class NightClock:
   @staticmethod
   def now():return RealDatetime(2026,11,27,2,30,0).astimezone()
  with patch('office_view.datetime',NightClock):
   office.set_weather('雪');root.update()
   manifest.append(capture(root,'38-office-night-snow.png','办公室夜景与雪天气外观（本地时间视觉演示）'))
  office.close();root.update()

  # Include the separately captured packaged-EXE smoke test (synthetic empty Codex store).
  exe_src=ROOT/'release_materials'/'screenshots'/'05-exe-smoke.png'
  if exe_src.exists():
   exe_dst=OUT/'05-exe-smoke.png'
   import shutil;shutil.copy2(exe_src,exe_dst)
   from PIL import Image
   with Image.open(exe_dst) as im:
    manifest.append({'file':exe_dst.name,'caption':'\u5df2\u6253\u5305PyInstaller EXE\u542f\u52a8\u70df\u6d4b\u754c\u9762\uff1b\u9694\u79bb\u7a7aCodex\u5b58\u50a8','width':im.width,'height':im.height,'bytes':exe_dst.stat().st_size,'source':'release_materials/screenshots.json'})
  # Close app-owned timers only. No running real app instance is touched.
  for job in root.tk.call('after','info'):
   try:root.after_cancel(job)
   except tk.TclError:pass
  root.destroy()
 feature_map=[
  ('APP-01','启动后首页','01-home-overview.png','真实Tk界面，隔离数据'),('APP-02','置顶开关','24-window-pinned.png','通过本机窗口属性切换'),('APP-03','移动与拉伸主窗','25-window-resize.png','程序式改变窗口尺寸；拖拽手势本身未演示'),('APP-04','折叠/展开主窗','26-window-collapsed.png;27-window-restored.png','真实按钮回调'),
  ('HOME-01','最近1/3/6小时和近3天筛选','02-home-recent-filter.png;29-recent-three-hours.png','界面状态真实、数据合成'),('HOME-02','最新N条与上限','03-home-latest-n.png;28-latest-n-six.png','界面状态真实、数据合成'),('HOME-03','按活动排列会话卡片与状态色','01-home-overview.png','合成多状态卡片'),('HOME-04','执行计划步骤摘要','01-home-overview.png','合成计划字段'),('HOME-05','阻塞问题提醒徽章','07-blocking-question-alert.png','注入合成阻塞状态'),('HOME-06','卡片固定/取消固定','04-home-pinned.png','本机演示设置'),('HOME-07','屏蔽会话','05-blocked-list.png','本机演示设置'),('HOME-08','恢复屏蔽会话','06-home-restored.png','本机演示设置'),('HOME-09','屏蔽名单入口','05-blocked-list.png','列表状态截图'),('HOME-10','图钉右键菜单中的固定/改名/屏蔽/建组','01-home-overview.png','菜单未作为独立弹层截图；相同操作项以对应卡片和窗口截图覆盖'),('HOME-11','顶部、单卡与单聊Token用量','15-token-usage.png','显示合成Usage值；不读取真实日志'),
  ('CHAT-01','新建聊天表单','08-new-chat-dialog.png','表单展示；没有创建或发送'),('CHAT-02','工作目录选择器','08-new-chat-dialog.png','路径字段展示；未打开系统文件选择器'),('CHAT-03','首条消息/创建并发送','08-new-chat-dialog.png','按钮可见，未执行外部发送'),('CHAT-04','修改聊天名称','09-rename-chat-dialog.png','编辑对话框；没有保存到Codex'),('CHAT-05','跳转VS Code入口','10-single-chat-view.png','按钮可见；没有启动外部VS Code'),('CHAT-06','查看文字历史与流式回复显示区','10-single-chat-view.png','合成已完成消息；流式状态另见13'),('CHAT-07','发送消息与Ctrl+Enter','10-single-chat-view.png','输入/发送控件可见，未发送'),('CHAT-08','保留草稿','10-single-chat-view.png','演示草稿可见'),('CHAT-09','停止正在运行的单聊','13-single-chat-busy-stop.png','合成忙碌状态；未中断模型任务'),('CHAT-10','回答Codex文字/选项问题','14-answer-question-dialog.png','问题窗口展示；没有提交答案'),('CHAT-11','聊天字体8–28缩放','11-chat-font-min.png;12-chat-font-max.png','通过实际字号控件状态截图'),
  ('GROUP-01','从卡片多选成员/右键添加组','16-project-member-selection.png','成员多选UI；鼠标右键菜单本身未截'),('GROUP-02','搜索成员与选择协调者','16-project-member-selection.png','演示选择列表'),('GROUP-03','从已选成员创建项目组','17-project-create-selected.png;35-project-create-success.png','成功写入隔离临时GroupStore'),('GROUP-04','独立项目组成员/工作目录选择表单','17-project-create-selected.png','成员和目录字段可见；未选系统文件夹'),('GROUP-05','群聊侧栏与项目组切换列表','18-project-sidebar.png;31-project-reopen.png','隔离项目组存储'),('GROUP-06','成员头像/忙闲状态','18-project-sidebar.png;20-project-active-status.png','注入合成忙碌成员'),('GROUP-07','成员发言头像和消息记录','18-project-sidebar.png','synthetic thread_id映射'),('GROUP-08','组名/成员/项目路径摘要','18-project-sidebar.png','演示路径为中性占位'),('GROUP-09','群任务输入与发送入口','18-project-sidebar.png','按钮/草稿可见，未发起GroupRun'),('GROUP-10','最多回合设置','18-project-sidebar.png','Spinbox可见'),('GROUP-11','项目组改名','19-project-rename-result.png','调用真实改名UI流程，写入隔离临时存储'),('GROUP-12','停止协作','20-project-active-status.png;21-project-stop-requested.png','fake Event，不运行协调者/模型'),('GROUP-13','解散项目组确认/结果','22-project-delete-confirm.png;30-project-deleted-demo.png','确认窗选择否；删除结果仅清空隔离演示组'),('GROUP-14','收起/重开群聊侧栏且不停止任务','23-sidebar-collapsed.png;31-project-reopen.png','隔离active事件保留'),('GROUP-15','成员串行分工/显式转交/最后汇总/预算耗尽','18-project-sidebar.png;20-project-active-status.png','结构用合成消息呈现；未启动真实GroupRun/Agent'),('GROUP-16','并发组与共享会话排队','20-project-active-status.png','仅模拟单组状态；跨组并发/队列未演示'),
  ('AVATAR-01','44头像稳定会话映射','01-home-overview.png;18-project-sidebar.png','展示合成头像分配'),('AVATAR-02','忙碌/空闲头像动画','01-home-overview.png;20-project-active-status.png','截图只呈现运行中的一帧；动画循环本身由测试覆盖'),
  ('OFFICE-01','固定44工位与空位','32-office-layout.png','合成会话'),('OFFICE-02','四间会议室及四座/超员站立','32-office-layout.png;36-office-project-meeting.png','项目任务用合成状态触发'),('OFFICE-03','三处休息区与独占位置','32-office-layout.png','实际场景图；排座逻辑由test_office覆盖'),('OFFICE-04','办公场景人物与工位选择详情','32-office-layout.png;37-office-member-detail.png','合成成员'),('OFFICE-05','天气选择/昼夜/时钟','33-office-weather-paused.png;38-office-night-snow.png','天气为模拟，时间为合成夜景演示'),('OFFICE-06','暂停/恢复漫游','33-office-weather-paused.png','展示暂停后的控件状态'),('OFFICE-07','看手机/接水/闲聊/休息/走动','32-office-layout.png;36-office-project-meeting.png','状态动画由合成Actors产生；各活动逐一独立动作截图未全覆盖'),
  ('PRIV-01','只读取指定本机Codex目录与设置持久化','01-home-overview.png','UI无法证明读写边界；由代码和单元测试验证'),('PRIV-02','断开连接/错误/待确认状态','01-home-overview.png;13-single-chat-busy-stop.png','部分状态合成；真实网络故障未触发'),('PLATFORM-01','启动脚本、exe启动、VSCode桥安装/连接','05-exe-smoke.png','EXE烟测截图；桥接安装/重连真实流程未逐项截图'),
 ]
 out={'source':'Real Tkinter runtime; all sessions, messages, project groups and states are synthetic.',
      'isolated_codex_home':True,'temporary_settings':True,'external_services_called':False,
      'codex_messages_sent':False,'vscode_opened':False,'screenshots':manifest,'feature_map':[{'id':i,'feature':f,'screenshots':files.split(';'),'verification':v} for i,f,files,v in feature_map]}
 (OUT/'screenshots.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'screenshots':len(manifest),'directory':str(OUT)},ensure_ascii=False))

if __name__=='__main__':main()
