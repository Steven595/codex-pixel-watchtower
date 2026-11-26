"""Office layout invariants, state transitions and real Tk integration."""
import time
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tkinter as tk
import unittest

import app
from monitor import Chat, Snapshot
from office_view import OfficeView, Actor, plan_office, meeting_plan
from avatars import CHARACTER_NAMES


class OfficeTests(unittest.TestCase):
    def test_unique_seats_regroup_and_capacity(self):
        members={str(i):f'Agent {i}' for i in range(44)}
        groups={'a':{'name':'Alpha','members':[{'id':str(i)} for i in range(30)]},
                'b':{'name':'Beta','members':[{'id':str(i)} for i in range(20,50)]}}
        seats,banners,height=plan_office(members,groups)
        self.assertEqual(len(seats),44)
        self.assertEqual(len({s.home for s in seats.values()}),44)
        self.assertEqual(seats['20'].groups,('a','b'))
        self.assertTrue(all(s.y+145<height for s in seats.values()))
        for _,_,y,h,_,x,w in banners:
            for _,_,yy,hh,_,xx,ww in banners:
                if (x,y)==(xx,yy):continue
                self.assertTrue(x+w<=xx or xx+ww<=x or y+h<=yy or yy+hh<=y)
        groups['a']['members']=[{'id':'43'}]
        changed,_,_=plan_office(members,groups)
        self.assertEqual({k:v.home for k,v in seats.items()},{k:v.home for k,v in changed.items()})
        self.assertEqual(plan_office(members,groups),plan_office(dict(reversed(list(members.items()))),groups))

    def test_walking_arrival_pairing_and_busy_interrupt(self):
        office=OfficeView(None)
        desks,_,_=plan_office({'a':'A','b':'B'}, {})
        office.seats={k:v for k,v in desks.items() if k in ('a','b')}
        office.actors={tid:Actor(*s.home) for tid,s in office.seats.items()}
        office._to_lounge('a',(104,452),'water',0)
        initial=(office.actors['a'].x,office.actors['a'].y)
        office.advance(.1,.1)
        self.assertLessEqual(abs(office.actors['a'].y-initial[1]),8.5)
        self.assertEqual(office.actors['a'].mode,'walk')
        office.actors['b'].until=1000
        for i in range(300):
            office.advance(i*.1,.1)
            if office.actors['a'].mode=='water':break
        self.assertEqual(office.actors['a'].mode,'water')
        self.assertEqual((office.actors['a'].x,office.actors['a'].y),(104,452))
        office.actors['a'].partner='b';office.actors['b'].partner='a'
        office.busy={'a'};office.advance(31,.1)
        self.assertEqual(office.actors['a'].mode,'work')
        self.assertEqual((office.actors['a'].x,office.actors['a'].y),office.seats['a'].home)
        self.assertEqual(office.actors['b'].partner,'')
        office.busy.clear();office.advance(32,.1)
        self.assertEqual(office.actors['a'].mode,'walk')
        self.assertNotEqual((office.actors['a'].x,office.actors['a'].y),office.seats['a'].home)

    def test_resting_agents_leave_and_never_remain_at_desks(self):
        office=OfficeView(None);office.rng.seed(9)
        desk_map,_,_=plan_office({'a':'A','b':'B'}, {})
        office.seats={k:v for k,v in desk_map.items() if k in ('a','b')}
        office.busy={'a'}
        office.actors={tid:office.initial_actor(tid,seat,0,{}) for tid,seat in office.seats.items()}
        self.assertEqual(office.actors['a'].mode,'work')
        self.assertNotEqual((office.actors['b'].x,office.actors['b'].y),office.seats['b'].home)
        self.assertNotEqual(office.actors['b'].mode,'work')
        office.advance(1,.1)
        self.assertEqual((office.actors['a'].x,office.actors['a'].y),office.seats['a'].home)
        office.busy.clear();office.advance(2,.1)
        self.assertEqual(office.actors['a'].mode,'walk')
        self.assertNotEqual((office.actors['a'].x,office.actors['a'].y),office.seats['a'].home)
        for i in range(800):
            office.advance(2+i*.1,.1)
            a=office.actors['a']
            if a.mode=='rest' and not a.route:break
        a=office.actors['a']
        self.assertEqual(a.mode,'rest')
        self.assertEqual((a.x,a.y),office.rest_spot('a'))
        self.assertNotEqual((a.x,a.y),office.seats['a'].home)
        # Regrouping a seated resting member also sends them to the lounge.
        a.x,a.y=office.seats['a'].home;a.mode='rest';a.route=[];office.busy=set()
        office.advance(100,.1)
        self.assertEqual(a.mode,'walk')
        self.assertNotEqual((a.x,a.y),office.seats['a'].home)

    def test_lounge_rest_seats_are_exclusive_and_released(self):
        office=OfficeView(None);office.rng.seed(31)
        desk_map,_,_=plan_office({str(i):f'Agent {i}' for i in range(44)}, {})
        office.seats=desk_map
        office.actors={tid:Actor(*seat.home) for tid,seat in desk_map.items()}
        for i,tid in enumerate(office.actors):office.start_rest(tid,100+i)
        positions=[a.rest_position for a in office.actors.values()]
        self.assertEqual(len(positions),44)
        self.assertEqual(len(set(positions)),44)
        self.assertEqual(len(office.rest_zones),3)
        self.assertEqual(len(office.rest_seats()),9)
        self.assertEqual(office.rest_zones,office.lounge_zones())
        self.assertEqual(office.rest_zones[2][0],20)
        self.assertEqual(office.rest_zones[2][1],office.height-295)
        self.assertEqual(office.rest_zones[2][1]+255,office.height-40)
        self.assertTrue(all(y+255<=office.height for _,y in office.rest_zones))
        self.assertTrue(all(any(x<=px<x+210 and y<=py<y+255 for x,y in office.rest_zones)
                            for px,py in positions))
        self.assertEqual(sum(a.rest_seated for a in office.actors.values()),9)
        self.assertTrue(all(a.mode=='walk' for a in office.actors.values()))
        released=next(tid for tid,a in office.actors.items() if a.rest_seated)
        former=office.actors[released].rest_position
        office.busy.add(released);office.advance(200,.1)
        self.assertEqual(office.actors[released].mode,'work')
        self.assertIsNone(office.actors[released].rest_position)
        newcomer='newcomer'
        office.seats[newcomer]=next(iter(desk_map.values()))
        office.actors[newcomer]=Actor(*office.seats[newcomer].home)
        office.start_rest(newcomer,201)
        self.assertEqual(office.actors[newcomer].rest_position,former)
        self.assertNotIn(office.actors[newcomer].rest_position,
                         {a.rest_position for tid,a in office.actors.items() if tid!=newcomer})

    def test_fixed_empty_desks_and_four_chairs(self):
        from office_art import OfficeArt
        from unittest.mock import MagicMock
        for count in (0,3,44):
            desks,_,height=plan_office({str(i):str(i) for i in range(count)}, {})
            self.assertEqual(len(desks),44)
            self.assertEqual(sum(bool(s.title) for s in desks.values()),count)
            self.assertEqual(len({s.home for s in desks.values()}),44)
        art=OfficeArt(MagicMock())
        with patch.object(art,'chair') as chair:
            places=art.meeting(20,20,455,240,'A',[str(i) for i in range(44)],True)
            self.assertEqual(chair.call_count,4)
            self.assertEqual(len(set(places.values())),44)
            self.assertTrue(all(20<x<475 and 20<y<260 for x,y in places.values()))

    def test_character_names(self):
        self.assertEqual(set(CHARACTER_NAMES),set(range(1,45)))
        self.assertEqual(len(set(CHARACTER_NAMES.values())),44)
        self.assertTrue(all(name.isascii() and name.isalpha() for name in CHARACTER_NAMES.values()))

    def test_initial_population_and_preserved_activity(self):
        office=OfficeView(None);office.rng.seed(42)
        seats,_,_=plan_office({str(i):str(i) for i in range(44)}, {})
        actors={}
        for tid,seat in seats.items():actors[tid]=office.initial_actor(tid,seat,100,actors)
        self.assertGreater(sum(a.mode=='rest' for a in actors.values()),15)
        self.assertTrue(all((a.x,a.y)!=(seats[tid].home) for tid,a in actors.items() if a.mode=='rest'))
        self.assertGreater(sum(a.mode=='phone' for a in actors.values()),0)
        self.assertLess(sum(a.mode=='water' for a in actors.values()),2)
        self.assertTrue(all(a.until>=108 for a in actors.values()))
        self.assertGreater(len({a.until for a in actors.values()}),30)
        assigned=[a.rest_position for a in actors.values() if a.rest_position is not None]
        self.assertEqual(len(assigned),len(set(assigned)))
        self.assertLessEqual(sum(a.rest_seated for a in actors.values()),9)

    def test_meetings_only_active_visible_and_exclusive(self):
        groups={'a':{'members':[{'id':'1'},{'id':'2'},{'id':'hidden'}]},
                'b':{'members':[{'id':'2'},{'id':'3'}]},
                'c':{'members':[{'id':'4'}]}}
        rooms,waiting=meeting_plan({'1','2','3','4'},groups,{'a','b','c'})
        self.assertEqual(rooms,[('a',['1','2']),('b',['3']),('c',['4'])])
        self.assertEqual(waiting,[])
        self.assertEqual(meeting_plan({'1'},groups,{}),([],[]))
        five={str(i):{'members':[{'id':str(i)}]} for i in range(5)}
        rooms,waiting=meeting_plan(set(five),five,five)
        self.assertEqual(len(rooms),4)
        self.assertEqual(len(waiting),1)
        office=OfficeView(None)
        desks,_,_=plan_office({'1':'A','2':'B'},groups)
        office.seats={k:v for k,v in desks.items() if k in ('1','2')}
        office.actors={tid:Actor(*seat.home) for tid,seat in office.seats.items()}
        office.meetings={'1':(160,98),'2':(247,98)};office.busy={'1'}
        office.advance(1,.1)
        self.assertEqual(office.actors['1'].mode,'meeting')
        self.assertEqual(office.actors['2'].mode,'meeting')
        office.meetings={};office.advance(2,.1)
        self.assertEqual(office.actors['1'].mode,'work')
        self.assertEqual(office.actors['2'].mode,'walk')
        self.assertNotEqual((office.actors['2'].x,office.actors['2'].y),office.seats['2'].home)

    def test_real_window_sync_resize_close_and_reopen(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app.Watchtower,'refresh'),patch.object(app.Watchtower,'sample_tokens'):
            root=tk.Tk();root.withdraw()
            errors=[];root.report_callback_exception=lambda *args:errors.append(args)
            tower=app.Watchtower(root,SimpleNamespace(home=Path(folder),meta={}),save=False)
            try:
                tower.snapshot=Snapshot(tuple(Chat(str(i),f'Agent {i}',folder,'VS Code',time.time(),'running' if i%3==0 else 'done') for i in range(44)))
                tower.project_groups.store.groups={'g':{'name':'Design','members':[{'id':str(i),'title':f'Agent {i}'} for i in range(8)]}}
                tower.visible=tower.snapshot.chats
                office=tower.office_view;office.open();root.update();office.sync()
                office.advance(time.monotonic(),.1);office.paint_people(time.monotonic())
                self.assertEqual(len(office.seats),44)
                self.assertIsInstance(office.window,tk.Frame)
                self.assertIn(str(office.window),tuple(map(str,tower.workspace.panes())))
                self.assertEqual(sum('会议室 ' in office.canvas.itemcget(i,'text') for i in office.canvas.find_all() if office.canvas.type(i)=='text'),4)
                office.resize_scene()
                office.paint_people(time.monotonic())
                labels=office.canvas.find_withtag('character-name')
                self.assertTrue(labels)
                self.assertTrue(all(office.canvas.itemcget(i,'fill')=='#258229' for i in labels))
                self.assertEqual(office.actors['0'].mode,'work')
                tower.project_groups.active['g']=object()
                office.sync();office.advance(time.monotonic(),.1)
                self.assertEqual(set(office.meetings),{str(i) for i in range(8)})
                self.assertEqual(office.actors['0'].mode,'meeting')
                self.assertEqual(len(office.standing),4)
                tower.project_groups.active.clear();office.sync();office.advance(time.monotonic(),.1)
                self.assertFalse(office.meetings)
                self.assertEqual(office.actors['0'].mode,'work')
                from datetime import datetime
                for hour in (0,12):
                    with patch('office_view.datetime') as clock:
                        clock.now.return_value=datetime(2026,11,25,hour,30,45).astimezone()
                        for weather in ('晴','多云','雨','雪','自动'):
                            office.set_weather(weather)
                            self.assertTrue(office.canvas.find_withtag('environment'))
                original=dict(tower.avatars.assignments.mapping)
                tower.project_groups.store.groups['g']['members']=[{'id':'43'}]
                office.sync();self.assertEqual(office.seats['43'].groups,('g',))
                self.assertEqual(original,tower.avatars.assignments.mapping)
                tower.chat_view.inflight='1';tower.chat_view.finished_turn=False
                office.sync();office.advance(time.monotonic(),.1)
                self.assertEqual(office.actors['1'].mode,'work')
                tower.store.meta={'history':SimpleNamespace(title='History')}
                tower.visible=tower.snapshot.chats[:6]
                office.sync();self.assertEqual(set(office.seats),{str(i) for i in range(6)})
                self.assertNotIn('history',office.seats)
                self.assertNotIn('43',office.seats)
                tower.visible=tower.snapshot.chats;office.sync()
                root.geometry('1000x600');root.update()
                office.resize_scene();root.update()
                self.assertEqual(office.canvas.yview(),(0.0,1.0))
                self.assertEqual(len(office.desks),44)
                self.assertLessEqual(office.width*office.canvas.factor,office.canvas.winfo_width()+1)
                self.assertLessEqual(office.height*office.canvas.factor,office.canvas.winfo_height()+1)
                for width,height in ((700,900),(1200,650)):
                    with patch.object(office.canvas,'winfo_width',return_value=width),patch.object(office.canvas,'winfo_height',return_value=height):
                        office.resize_scene()
                        self.assertAlmostEqual(office.canvas.dx,0,places=5)
                        self.assertAlmostEqual(office.canvas.dy,0,places=5)
                        self.assertEqual(len(office.desks),44)
                        self.assertTrue(all(s.x+112<office.width and s.y+125<office.height for s in office.desks.values()))
                actor=office.actors['2'];actor.mode='phone';actor.until=time.monotonic()+100
                job=office.job;office.close();root.update()
                self.assertIsNone(office.job)
                self.assertNotIn(job,root.tk.call('after','info'))
                office.open();root.update();self.assertIsNotNone(office.job)
                self.assertIs(office.actors['2'],actor)
                self.assertEqual(actor.mode,'phone')
                # Repeated same-size reopen must not reuse the old widget's size cache.
                for _ in range(5):
                    office.close();root.update()
                    office.open();root.update()
                    c=office.canvas
                    bounds=c.bbox('room')
                    self.assertIsNotNone(bounds)
                    self.assertGreater(bounds[2]-bounds[0],c.winfo_width()*.9)
                    self.assertGreater(bounds[3]-bounds[1],c.winfo_height()*.9)
                    self.assertGreater(c.factor,.1)
                    self.assertEqual(len(office.desks),44)
                    office.paint_people(time.monotonic())
                    self.assertTrue(c.find_withtag('character-name'))
                tower.project_groups.store.groups.clear()
                tower.project_groups.open();root.update()
                self.assertIsNone(office.window)
                office.open();root.update()
                self.assertIsNone(tower.project_groups.window)
                tower.toggle_collapse();root.update()
                self.assertIsNone(office.window)
                self.assertFalse(tower.sidebar_open)
                self.assertFalse(errors,errors)
            finally:
                tower.office_view.close()
                for job in root.tk.call('after','info'):root.after_cancel(job)
                root.destroy()

if __name__=='__main__':unittest.main()
