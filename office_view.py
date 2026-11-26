"""Pixel company room: deterministic desks and live-state-driven leisure animation."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import random
import time
import tkinter as tk
from office_art import OfficeArt
from office_canvas import FittedCanvas
from datetime import datetime

WIDTH = 1900
HEIGHT = 1440
BG, FLOOR, TEXT, DIM, GREEN = '#1c201b', '#d8cfc3', '#eef2df', '#b5bea6', '#a8e365'
ACTIVITIES = {'work':'工作中', 'walk':'走动', 'phone':'看手机', 'chat':'闲聊', 'water':'接水', 'rest':'休息', 'meeting':'项目协作'}


@dataclass
class Seat:
    tid: str
    title: str
    groups: tuple
    x: int
    y: int
    lane: int = 260
    facing: str = "front"

    @property
    def home(self):
        return self.x + 56, self.y + (65 if self.facing=="front" else -20)

    @property
    def aisle(self):
        return self.x + 56, self.y + (112 if self.facing=="front" else -65)


@dataclass
class Actor:
    x: float
    y: float
    mode: str = 'rest'
    route: list = field(default_factory=list)
    arrival: str = 'rest'
    until: float = 0
    partner: str = ''
    rest_position: tuple | None = None
    rest_seated: bool = False


def plan_office(members, groups, top=320, columns=4, row_step=280):
    """Each member has exactly one desk; group order and seat order are stable."""
    memberships = {tid: [] for tid in members}
    for gid, g in sorted(groups.items()):
        for m in g.get('members', []):
            if m.get('id') in memberships:
                memberships[m['id']].append(gid)
    seats, banners = {}, []
    ordered=sorted(members)[:44]
    for island in range(8):
        side=island%columns;y=top+(island//columns)*row_step;x0=290+side*398
        count=min(6,44-island*6)
        banners.append(('',f'工位区 {island+1}',y,275,count,x0,370))
        for k in range(count):
            index=island*6+k
            tid=ordered[index] if index<len(ordered) else f'empty:{index}'
            face,col=divmod(k,3)
            seats[tid]=Seat(tid,members.get(tid,''),tuple(memberships.get(tid,[])),
                           x0+8+col*116,y+105+face*53,
                           x0-22,'back' if face==0 else 'front')
    return seats,banners,max(HEIGHT,top+math.ceil(8/columns)*row_step+120)


def meeting_plan(visible_ids, groups, active_ids):
    """Only real active group runs occupy rooms; hidden members never appear."""
    rooms=[];assigned=set()
    for gid in sorted(active_ids):
        if gid not in groups:continue
        participants=sorted({m['id'] for m in groups[gid].get('members',[]) if m.get('id') in visible_ids}-assigned)
        if participants:
            rooms.append((gid,participants));assigned.update(participants)
    return rooms[:4], rooms[4:]



class OfficeView:
    TICK = 220

    def __init__(self, host):
        self.host = host
        self.window = self.canvas = self.job = None
        self.seats, self.actors, self.images = {}, {}, {}
        self.groups = {}
        self.banners = []
        self.signature = None
        self.busy = set()
        self.rng = random.Random()
        self.last_time = 0
        self.next_sync = 0
        self.height = HEIGHT
        self.width = WIDTH
        self.rest_zones=((20,595),(20,870),(20,self.height-295))
        self.columns = 4
        self.row_step = 280
        self.desks = {}
        self.standing = set()
        self.weather = "自动"
        self.environment_key = None
        self.selected = None
        self.paused = False
        self.closed_at = None
        self.meetings = {}
        self.meeting_rooms = []
        self.meeting_key = None
        self.meeting_height = 260
        self.corridor = 300
        self.offset = 0

    def open(self):
        if self.window and self.window.winfo_exists():
            self.window.lift(); return
        if self.closed_at is not None:
            elapsed=time.monotonic()-self.closed_at
            for actor in self.actors.values():actor.until+=elapsed
            self.closed_at=None
        w = self.window = tk.Frame(self.host.workspace,bg=BG,
                                   highlightbackground='#4c573d',highlightthickness=2)
        self.host.show_group_sidebar(w)
        w.bind('<Destroy>', self._destroyed, add='+')
        bar = tk.Frame(w, bg=BG); bar.pack(fill='x', padx=12, pady=8)
        tk.Label(bar, text='PIXEL OFFICE  /  像素办公室', bg=BG, fg=GREEN,
                 font=('Microsoft YaHei UI', 12, 'bold')).pack(side='left')
        tk.Button(bar,text='收起 ›',command=self.close,bg='#34432b',fg=TEXT,relief='flat').pack(side='right',padx=4)
        self.pause_button = tk.Button(bar, text='暂停漫游', command=self.toggle_pause,
                                     bg='#34432b', fg=TEXT, relief='flat')
        self.pause_button.pack(side='right', padx=5)
        if self.paused:self.pause_button.configure(text='\u7ee7\u7eed\u6f2b\u6e38')
        self.summary = tk.Label(w, bg=BG, fg=DIM, anchor='w')
        self.summary.pack(fill='x', padx=14, pady=(0,6))
        frame = tk.Frame(w, bg=BG); frame.pack(fill='both', expand=True, padx=10)
        self._last_canvas_size=None
        self.canvas = FittedCanvas(frame,self.width,self.height,bg=FLOOR,highlightthickness=0)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',self.resize_scene)
        self.canvas.bind('<MouseWheel>',lambda _: 'break')
        weather=tk.StringVar(w,value=self.weather)
        picker=tk.OptionMenu(bar,weather,'自动','晴','多云','雨','雪',command=self.set_weather)
        picker.configure(bg=BG,fg=TEXT,highlightthickness=0);picker.pack(side='right')
        self.canvas.bind('<Button-1>',self.select)
        self.detail = tk.Label(w, text='点击人物或工位查看成员 · 日常活动为模拟，不代表真实聊天内容',
                               bg=BG, fg=DIM, anchor='w')
        self.detail.pack(fill='x', padx=14,pady=8)
        self.signature=None;self.meeting_key=None;self.last_time=time.monotonic();self.next_sync=0
        self.sync();self.tick()

    def _destroyed(self,event):
        if event.widget is self.window:
            if self.job:
                try:self.host.root.after_cancel(self.job)
                except tk.TclError:pass
            self.job=None;self.window=self.canvas=None;self.images.clear()

    def close(self):
        self.closed_at=time.monotonic()
        if self.job:
            self.host.root.after_cancel(self.job);self.job=None
        if self.window:
            self.host.hide_group_sidebar(self.window)
            self.window.destroy()
        self.window=self.canvas=None
        self.images.clear();self.signature=None

    def resize_scene(self,event=None):
        if not self.canvas or not self.window:return
        w=max(1,self.canvas.winfo_width());h=max(1,self.canvas.winfo_height())
        if w<50 or h<50:return
        if event is not None and getattr(self,'_last_canvas_size',None)==(w,h):return
        # Choose the floor plan which yields the largest furniture, not a fixed poster.
        candidates=[]
        for cols in (2,3,4):
            ww=300+398*cols
            hh=max(HEIGHT,320+math.ceil(8/cols)*280+120)
            candidates.append((min(w/ww,h/hh),cols,ww,hh))
        factor,cols,ww,hh=max(candidates)
        # Expand corridors/floor to exactly occupy the available aspect ratio.
        self.width=w/factor;self.height=h/factor
        self.rest_zones=((20,595),(20,870),(20,self.height-295))
        changed=cols!=self.columns
        self.columns=cols
        self.canvas.world_width=self.width;self.canvas.world_height=self.height
        self.canvas.fit()
        if changed:
            self.signature=None
            self.sync()
        self.draw_room();self.advance(time.monotonic(),0);self.paint_people(time.monotonic())
        self._last_canvas_size=(w,h)

    def set_weather(self,value):
        self.weather=value;self.paint_environment()

    def paint_environment(self):
        if not self.canvas:return
        now=datetime.now().astimezone()
        day=7<=now.hour<19
        weather=self.weather if self.weather!='自动' else ('晴','多云','雨','晴','雪','多云')[(now.toordinal()*8+now.hour//3)%6]
        c=self.canvas;c.delete('environment');tag='environment'
        # The clock follows the computer's local time; weather is a simulation.
        sky='#8fc9df' if day else '#202d51'
        for room in range(4):
            x=60+room*((self.width-40)/4)
            self.rect(x,35,(self.width-40)/4-95,18,sky,tag=tag)
            for n in range(max(1,int(((self.width-40)/4-100)//43))):
                xx=x+8+n*43
                if weather in ('雨','雪'):
                    self.rect(xx,37+(n+now.second)%10,2,5 if weather=='雨' else 2,'#daedf6',tag=tag)
                elif weather=='多云':self.rect(xx,40,21,5,'#aab8c6',tag=tag)
            if weather=='晴':self.rect(x+10,37,11,11,'#ffe09a' if day else '#e1e8f7',tag=tag)
            for xx in range(int(x+40),int(x+(self.width-40)/4-95),45):self.rect(xx,35,4,18,'#cedee0',tag=tag)
        for x in (260,self.width-440):
            self.rect(x,self.height-48,400,29,sky,'#53677d',tag=tag)
            if weather=='晴':
                self.rect(x+20,self.height-43,15,15,'#ffe09a' if day else '#e1e8f7',tag=tag)
            elif weather=='多云':
                for xx in (30,140,270):self.rect(x+xx,self.height-39,55,9,'#c0d0d9' if day else '#596b88',tag=tag)
            else:
                for n in range(23):
                    xx=x+5+(n*41)%389;yy=self.height-45+(n*7+now.second*3)%22
                    self.rect(xx,yy,2,5 if weather=='雨' else 2,'#c7edfa',tag=tag)
            for xx in range(int(x+50),int(x+400),50):self.rect(xx,self.height-48,3,29,'#d4c8b8',tag=tag)
        self.rect(self.width-440,self.height-120,340,70,'#18231e','#6d7c69',tag=tag)
        digits=now.strftime('%H:%M:%S')
        segments={'0':'ab cdef'.replace(' ',''),'1':'bc','2':'abdeg','3':'abcdg','4':'bcfg','5':'acdfg','6':'acdefg','7':'abc','8':'abcdefg','9':'abcdfg'}
        lines={'a':(5,0,17,3),'b':(23,4,3,15),'c':(23,23,3,15),'d':(5,39,17,3),'e':(1,23,3,15),'f':(1,4,3,15),'g':(5,19,17,3)}
        x=self.width-422
        for digit in digits:
            if digit==':':
                for yy in (12,29):self.rect(x+4,self.height-109+yy,4,4,'#a8e365',tag=tag)
                x+=18;continue
            for segment,(dx,dy,w,h) in lines.items():self.rect(x+dx,self.height-109+dy,w,h,'#a8e365' if segment in segments[digit] else '#2d3c2b',tag=tag)
            x+=36
        self.text(self.width-435,self.height-145,f'{"白天" if day else "夜晚"} · {weather}（模拟天气）', '#3a5141',11,tag)
        c.tag_raise('character-name')

    def toggle_pause(self):
        self.paused=not self.paused
        self.pause_button.configure(text='继续漫游' if self.paused else '暂停漫游')

    def wheel(self,event):
        if event.state & 1:self.canvas.xview_scroll(-1 if event.delta>0 else 1,'units')
        else:self.canvas.yview_scroll(-3 if event.delta>0 else 3,'units')
        return 'break'

    def sync(self):
        self.groups=self.host.project_groups.store.groups
        visible=list(self.host.visible)
        members={c.id:c.title for c in visible[:44]}
        self.busy=set(self.host.busy_chat_ids()) & members.keys()
        active=getattr(self.host.project_groups,'active',{})
        self.meeting_rooms,waiting=meeting_plan(members,self.groups,active)
        self.meeting_height=260
        self.offset=0
        self.corridor=300
        meeting_key=tuple((gid,tuple(ids)) for gid,ids in self.meeting_rooms)
        repaint=meeting_key!=self.meeting_key
        self.meeting_key=meeting_key
        signature=(tuple(sorted(members.items())),tuple((gid,g.get('name'),tuple(sorted(m.get('id','') for m in g.get('members',[]))))
                                                       for gid,g in sorted(self.groups.items())))
        if signature != self.signature:
            self.signature=signature
            old_seats=self.seats
            self.desks,self.banners,_=plan_office(members,self.groups,columns=self.columns)
            self.seats={tid:seat for tid,seat in self.desks.items() if tid in members}
            now=time.monotonic()
            retained={}
            for tid,seat in self.seats.items():
                actor=self.actors.get(tid)
                if actor is None:
                    actor=self.initial_actor(tid,seat,now,retained)
                elif old_seats.get(tid) is None or old_seats[tid].home!=seat.home:
                    if old_seats.get(tid) and (actor.x,actor.y)==old_seats[tid].home or actor.route:
                        actor.x,actor.y=seat.home
                        actor.route=[];actor.mode='rest';actor.arrival='rest'
                        actor.until=now+self.rng.uniform(20,100)
                    actor.partner=''
                retained[tid]=actor
            self.actors=retained
            for actor in self.actors.values():
                if actor.partner and actor.partner not in self.actors:
                    actor.partner='';actor.mode='rest';actor.until=now+self.rng.uniform(10,40)
            if self.selected not in self.seats:self.selected=None
            self.host.avatars.assignments.ensure(members)
            self.canvas.fit()
            repaint=True
        if repaint:self.draw_room()
        self.summary.configure(text=f'{len(members)} 位成员  ·  {len(self.busy & members.keys())} 位工作中  ·  '
                               f'44 工位 · 空置 {44-len(members)} · 候场 {len(waiting)} 组 · 超出容量 {max(0,len(visible)-44)} 人')

    def rect(self,x,y,w,h,fill,outline='',tag='room'):
        return self.canvas.create_rectangle(x,y,x+w,y+h,fill=fill,outline=outline,tags=tag)

    def text(self,x,y,value,fill=TEXT,size=10,tag='room',anchor='nw'):
        return self.canvas.create_text(x,y,text=value,fill=fill,font=('Microsoft YaHei UI',size),anchor=anchor,tags=tag)

    def draw_room(self):
        c=self.canvas;c.delete('all');art=OfficeArt(c)
        art.floor(12,12,self.width-24,self.height-24)
        # Exterior walls and the glass frontage.
        art.r(5,5,self.width-10,9,'#e9ded0','#4c4748',2)
        art.r(5,5,9,self.height-10,'#e9ded0','#4c4748',2)
        art.r(self.width-14,5,9,self.height-10,'#b5aaa3','#4c4748',2)
        art.r(5,self.height-15,self.width-10,10,'#e9ded0','#4c4748',2)
        self.meetings={};self.standing=set()
        self.rest_zones=((20,595),(20,870),(20,self.height-295))
        # Three distinct lounge rooms, each with three exclusive sofa seats.
        art.lounge()
        art.lounge_extra(*self.rest_zones[1],'休息区 B',0)
        art.lounge_extra(*self.rest_zones[2],'休息区 C',1)
        for index in range(4):
            gid,ids=self.meeting_rooms[index] if index<len(self.meeting_rooms) else ('',[])
            label=f'会议室 {"ABCD"[index]} · '+(self.groups[gid].get('name',gid)[:22] if gid else '空闲')
            self.standing.update(ids[4:])
            self.meetings.update(art.meeting(20+index*((self.width-40)/4),20,(self.width-40)/4-12,240,label,ids,bool(gid)))
        before=set(c.find_all());art.pantry()
        for item in set(c.find_all())-before:c.move(item,0,self.offset)
        for gid,name,y,height,count,x,width in self.banners:
            art.r(x-2,y+4,width+4,height-8,'#d2cbbf','#bbb4a6')
            art.r(x+2,y+8,width-4,25,'#798467','#505a47',2)
            art.text(x+width/2,y+20,f'{name[:19]} · {count} 席',9,'#f5eedb')
            for block in range((count+5)//6):
                yy=y+105+block*245
                art.r(x+7,yy+49,width-14,5,'#9a9485','#626960')
                art.plant(x+width-12,yy-37,.5)
        for seat in self.desks.values():art.desk(seat)
        footer=self.height-115
        art.wood(310,footer,194,60);art.screen(419,footer-11)
        art.sign(401,footer+56,'前台')
        art.plant(self.width-45,footer+54,1.1)
        art.plant(260,footer+54,1.1)
        art.window(365,self.height-46,400)
        art.sign(self.width/2+70,self.corridor+12,'开放办公区 · 44 个固定工位')
        self.paint_environment()

    def _is_at_desk(self,tid):
        return (self.actors[tid].x,self.actors[tid].y)==self.seats[tid].home

    def _route(self,tid,dest):
        a=self.actors[tid];seat=self.seats[tid];cy=self.corridor
        # Route via doors and the central hall, never through tables or partition walls.
        if self._is_at_desk(tid):start=[seat.aisle,(seat.lane,seat.aisle[1]),(seat.lane,cy)]
        elif a.x<230:
            door=511+self.offset if a.y<580+self.offset else 796+self.offset
            start=[(175, a.y),(175,door),(260,door),(260,cy)]
        else:start=[(a.x,cy)]
        if dest==seat.home:return start+[(seat.lane,cy),(seat.lane,seat.aisle[1]),seat.aisle,seat.home]
        if dest[0]<230:
            door=511+self.offset if dest[1]<580+self.offset else 796+self.offset
            return start+[(260,cy),(260,door),(175,door),(175,dest[1]),dest]
        return start+[(dest[0],cy),dest]

    def lounge_zones(self):
        return ((20,595),(20,870),(20,self.height-295))

    def reserve_rest_spot(self,tid,actors=None):
        """Reserve a unique lounge seat, then a unique nearby standing spot."""
        actors=self.actors if actors is None else actors
        seats=self.rest_seats()
        standing=tuple((x+24+col*30,y+95+row*28)
                       for x,y in self.rest_zones for row in range(5) for col in range(6))
        occupied={a.rest_position for key,a in actors.items()
                  if key!=tid and a.rest_position is not None}
        for position in seats:
            if position not in occupied:return position,True
        for position in standing:
            if position not in occupied:return position,False
        # With more than the 33 explicit places, spread overflow along the open lounge aisle.
        extra=len(occupied)-len(seats)-len(standing)
        x,y=self.rest_zones[0]
        return (x+24+(extra%6)*30,y+245+(extra//6)*25),False

    def rest_seats(self):
        return tuple((x+55+col*55,y+172) for x,y in self.rest_zones for col in range(3))

    def rest_spot(self,tid):
        return self.reserve_rest_spot(tid)[0]

    def start_rest(self,tid,now,duration=None):
        actor=self.actors[tid]
        destination,seated=self.reserve_rest_spot(tid)
        actor.rest_position=destination;actor.rest_seated=seated
        if (actor.x,actor.y)==destination:
            actor.mode='rest';actor.route=[]
            actor.until=now+(duration if duration is not None else self.rng.uniform(25,110))
        else:
            self._to_lounge(tid,destination,'rest',now)
            actor.until=now+(duration if duration is not None else self.rng.uniform(25,110))

    def initial_actor(self,tid,seat,now,retained):
        # Start idle members in believable places; opening the window causes no walk-off.
        actor=Actor(*seat.home,until=now+self.rng.uniform(20,120))
        if tid in self.busy:
            actor.mode='work';return actor
        actor.rest_position,actor.rest_seated=self.reserve_rest_spot(tid,retained)
        actor.x,actor.y=actor.rest_position
        choice=self.rng.random()
        if choice<.22:
            actor.mode='phone'
        elif choice<.32 and not any(a.mode=='water' for a in retained.values()):
            actor.rest_position=None;actor.rest_seated=False
            actor.x,actor.y=104,452+self.offset;actor.mode='water'
            actor.until=now+self.rng.uniform(8,25)
        elif choice<.44:
            actor.rest_position=None;actor.rest_seated=False
            actor.x,actor.y=self.rng.randint(310,1020),self.corridor
            actor.mode='walk';actor.arrival='rest'
            actor.route=[(self.rng.randint(310,1020),self.corridor)]
        return actor

    def _release_partner(self,tid):
        actor=self.actors[tid]
        if actor.partner in self.actors:
            other_tid=actor.partner;other=self.actors[other_tid];other.partner=''
            if other.mode=='chat':self.start_rest(other_tid,time.monotonic(),self.rng.uniform(12,35))
            else:other.until=time.monotonic()+self.rng.uniform(12,35)
        actor.partner=''

    def _to_lounge(self,tid,dest,activity,now):
        a=self.actors[tid]
        if activity not in ('rest','phone','chat'):a.rest_position=None;a.rest_seated=False
        a.route=self._route(tid,dest)
        a.mode='walk';a.arrival=activity;a.until=now+60

    def _choose(self,tid,now):
        a=self.actors[tid]
        self._release_partner(tid)
        at_desk=(a.x,a.y)==self.seats[tid].home
        choice=self.rng.choices(['rest','walk','phone','water','chat','home'],[45,8,12,8,7,20])[0]
        if choice=='rest' or (choice=='home' and at_desk):
            self.start_rest(tid,now);return
        if choice=='home':
            seat=self.seats[tid]
            a.route=self._route(tid,seat.home)
            a.mode='walk';a.arrival='rest';return
        if choice=='phone' and at_desk:
            a.rest_position=None;a.rest_seated=False
            a.mode='phone';a.until=now+self.rng.uniform(18,60);return
        if choice=='chat':
            eligible=[k for k,b in self.actors.items() if k!=tid and k not in self.busy and not b.partner and not b.route and b.mode not in ('work','meeting') and b.x<230]
            if eligible and not any(b.partner for b in self.actors.values()):
                partner=self.rng.choice(eligible);a.partner=partner;self.actors[partner].partner=tid
                for member_id in (tid,partner):
                    position,seated=self.reserve_rest_spot(member_id)
                    member=self.actors[member_id]
                    member.rest_position=position;member.rest_seated=seated
                    self._to_lounge(member_id,position,'chat',now)
                return
            choice='phone'
        if choice=='water':
            if any(b.arrival=='water' and (b.route or b.mode=='water') for k,b in self.actors.items() if k!=tid):choice='walk'
            else:self._to_lounge(tid,(104,452+self.offset),'water',now);return
        if choice=='phone':
            position,seated=self.reserve_rest_spot(tid)
            a.rest_position=position;a.rest_seated=seated
            self._to_lounge(tid,position,'phone',now)
        else:self._to_lounge(tid,(self.rng.randint(310,1020),self.corridor),'rest',now)

    def advance(self,now,dt):
        for tid,a in self.actors.items():
            if tid in self.meetings:
                if a.mode!='meeting':self._release_partner(tid)
                a.x,a.y=self.meetings[tid];a.mode='meeting';a.route=[];continue
            if a.mode=='meeting':
                if tid in self.busy:
                    a.x,a.y=self.seats[tid].home;a.mode='work';a.route=[]
                else:
                    self.start_rest(tid,now,duration=self.rng.uniform(20,65))
            if tid in self.busy:
                a.rest_position=None;a.rest_seated=False
                if a.mode!='work':self._release_partner(tid)
                a.x,a.y=self.seats[tid].home;a.mode='work';a.route=[];continue
            if a.mode=='work':
                self.start_rest(tid,now,duration=self.rng.uniform(20,65))
            if a.mode=='rest' and self._is_at_desk(tid):
                self.start_rest(tid,now)
            if self.paused:continue
            if a.route:
                tx,ty=a.route[0];distance=math.hypot(tx-a.x,ty-a.y);step=85*dt
                if distance<=step:
                    a.x,a.y=a.route.pop(0)
                    if not a.route:a.mode=a.arrival;a.until=now+self.rng.uniform(14,40)
                else:a.x+=(tx-a.x)/distance*step;a.y+=(ty-a.y)/distance*step
            elif a.partner:
                other=self.actors.get(a.partner)
                if other and other.route:a.until=now+5
                elif now>=a.until:self._release_partner(tid);self._choose(tid,now)
            elif now>=a.until:self._choose(tid,now)

    def paint_people(self,now):
        c=self.canvas;c.delete('actors');self.images={}
        top=0;bottom=self.height
        base_phase=int(now*1000/self.host.avatars.duration)
        for tid,a in sorted(self.actors.items(),key=lambda item:item[1].y):
            if not top<=a.y<=bottom:continue
            phase=base_phase+sum(tid.encode())%11
            x,y=a.x,a.y;tag=('actors','person:'+tid)
            c.create_oval(x-17,y+8,x+17,y+17,fill='#272e25',outline='',tags=tag)
            # Existing avatar becomes a head/torso on a walking body, preserving identity.
            walking=bool(a.route);leg=3 if walking and int(now*7)%2 else 0
            if tid in self.standing or (a.mode not in ('work','meeting') and not self._is_at_desk(tid)):
                self.rect(x-9,y-1,7,15+leg,'#596b58',tag=tag)
                self.rect(x+2,y-1,7,18-leg,'#596b58',tag=tag)
                self.rect(x-11,y+11+leg,9,4,'#202820',tag=tag)
                self.rect(x+2,y+14-leg,10,4,'#202820',tag=tag)
            image=self.host.avatars.image(tid,tid in self.busy,phase,size=max(8,4*round(9*c.factor)))
            if image:self.images[tid]=image;c.create_image(x,y-18-(1 if walking and leg else 0),image=image,tags=tag)
            else:self.rect(x-12,y-30,24,28,'#a1b575',tag=tag)
            if a.mode=='work':
                seat=self.seats[tid]
                self.rect(seat.x+39,seat.y+13,10+phase%4*4,3,'#c2e5ae',tag=tag)
                self.rect(x-13,y-4+phase%2*2,9,4,'#d7b585',tag=tag)
                self.rect(x+4,y-4+(phase+1)%2*2,9,4,'#d7b585',tag=tag)
            if a.mode=='phone':
                self.rect(x+12,y-11,10,16,'#18231e','#9aa887',tag)
                self.rect(x+14,y-9,6,9,'#8ecbd1' if phase%3 else '#a8e365',tag=tag)
            elif a.mode=='water':
                self.rect(x+13,y-8,10,12,'#e4dcc0',tag=tag)
                self.rect(x+15,y-4,6,7,'#8dc9d6',tag=tag)
                if phase%2:self.rect(55,435+self.offset,3,10,'#8dc9d6',tag='actors')
            elif a.mode=='chat' and a.partner in self.actors and self.actors[a.partner].mode=='chat':
                self.rect(x+23,y-43,34,19,'#e5dfbc','#6f8054',tag)
                self.text(x+32,y-44,'···' if phase%2 else '♪', '#314329',11,tag)
            label=ACTIVITIES.get(a.mode,'休息')
            if a.partner and a.mode=='chat' and self.actors[a.partner].route:label='等同伴'

            label_y=y+38
            if self._is_at_desk(tid):
                seat=self.seats[tid]
                label_y=seat.y+(115 if seat.facing=='front' else -40)
            self.text(x,label_y,label,'#41633b' if a.mode in ('work','meeting') else '#68625b',8,tag,'n')
        # Draw names last, so desks, bubbles and other actors never cover them.
        for tid,a in self.actors.items():
            if top<=a.y<=bottom:
                self.text(a.x,a.y-48,self.host.avatars.name(tid),'#258229',10,
                          ('actors','person:'+tid,'character-name'),'s')
        if self.selected in self.seats:self.show_detail(self.selected)

    def select(self,event):
        items=self.canvas.find_overlapping(self.canvas.canvasx(event.x)-3,self.canvas.canvasy(event.y)-3,
                                           self.canvas.canvasx(event.x)+3,self.canvas.canvasy(event.y)+3)
        for item in reversed(items):
            for tag in self.canvas.gettags(item):
                if tag.startswith(('desk:','person:')):self.selected=tag.split(':',1)[1];self.show_detail(self.selected);return

    def show_detail(self,tid):
        s=self.seats[tid];a=self.actors[tid]
        names=' / '.join(self.groups[g].get('name',g) for g in s.groups) or '独立工作区'
        self.detail.configure(text=f'{s.title}  ·  {ACTIVITIES[a.mode]}  ·  项目组：{names}  ·  {tid}',wraplength=max(600,self.window.winfo_width()-30))

    def tick(self):
        self.job=None
        if not self.window:return
        now=time.monotonic();dt=min(.3,max(0,now-self.last_time));self.last_time=now
        if now>=self.next_sync:self.sync();self.next_sync=now+.8
        self.advance(now,dt);self.paint_people(now)
        if getattr(self,'_weather_second',None)!=int(now):
            self._weather_second=int(now);self.paint_environment()
        self.job=self.host.root.after(self.TICK,self.tick)



