"""Reference-inspired top-down office fixtures, drawn on the actual Tk canvas."""
import random

INK='#383b43'

class OfficeArt:
    def __init__(self,canvas): self.c=canvas
    def r(self,x,y,w,h,fill,edge='',width=1,tags='room'):
        return self.c.create_rectangle(x,y,x+w,y+h,fill=fill,outline=edge,width=width,tags=tags)
    def line(self,points,color,width=1):self.c.create_line(*points,fill=color,width=width,tags='room')
    def oval(self,x,y,w,h,fill,edge='',width=1):self.c.create_oval(x,y,x+w,y+h,fill=fill,outline=edge,width=width,tags='room')
    def text(self,x,y,text,size=10,color=INK,anchor='center',tags='room'):
        self.c.create_text(x,y,text=text,font=('Microsoft YaHei UI',size,'bold'),fill=color,anchor=anchor,tags=tags)
    def floor(self,x,y,w,h,color='#d8cfc3',tile=32):
        self.r(x,y,w,h,color)
        for xx in range(int(x),int(x+w),tile):self.line((xx,y,xx,y+h),'#c8c0b7')
        for yy in range(int(y),int(y+h),tile):
            self.line((x,yy,x+w,yy),'#c8c0b7');self.line((x,yy+1,x+w,yy+1),'#e3dbcf')
    def window(self,x,y,w):
        self.r(x+3,y+5,w,29,'#686b75');self.r(x,y,w,29,'#40515e','#282e38',2)
        for xx in range(int(x+4),int(x+w-8),45):
            ww=min(40,x+w-xx-4);self.r(xx,y+4,ww,19,'#a1cad8','#cedee0')
            self.line((xx+4,y+18,xx+14,y+8),'#deedf0',2)
            if ww>25:self.line((xx+22,y+17,xx+31,y+8),'#c7e4ec',2)
        self.r(x-2,y+27,w+4,5,'#d2c9bc',INK)
    def room(self,x,y,w,h,label,door='bottom',active=False):
        self.r(x+5,y+7,w,h,'#4c4850');self.floor(x,y,w,h,'#c6c4c6')
        self.r(x,y,w,12,'#e2d3c1','#665e59',2);self.r(x,y,10,h,'#ded5c9','#6d6662',2)
        self.r(x+w-10,y,10,h,'#d3c8ba','#6d6662',2);self.r(x,y+h-10,w,10,'#e8dfd2','#6d6662',2)
        if door=='bottom':
            dx=x+w-88;dy=y+h-10
            self.r(dx,dy,65,13,'#d8cfc3');self.line((dx,dy,dx,dy-49),'#505563',3)
            self.line((dx+3,dy-46,dx+43,dy-28),'#a9bbc2',3)
        else:
            dx=x+w-10;dy=y+h-80
            self.r(dx,dy,12,54,'#d8cfc3');self.line((dx,dy,dx-42,dy),'#505563',3)
        self.sign(x+w/2,y+h-32,label,active)
    def sign(self,x,y,label,active=False):
        width=min(440,max(100,len(label)*13+22))
        self.r(x-width/2+2,y-12+3,width,26,'#81776c')
        self.r(x-width/2,y-12,width,26,'#e5edd3' if active else '#f5ecdc',INK,2)
        self.text(x,y+1,label,10,'#42602c' if active else INK)
    def wood(self,x,y,w,h):
        self.r(x+4,y+7,w,h,'#817262');self.r(x,y,w,h,'#b99160',INK,2)
        self.r(x+3,y+3,w-6,h-6,'#d3af79','#e3c595')
        for yy in range(int(y+10),int(y+h-5),10):self.line((x+5,yy,x+w-5,yy),'#c6a16d')
    def plant(self,x,y,scale=1):
        s=scale
        self.oval(x-15*s,y+6*s,34*s,11*s,'#a69e91')
        self.r(x-10*s,y-10*s,22*s,22*s,'#836344',INK,2)
        self.r(x-7*s,y-9*s,16*s,15*s,'#bba27e');self.r(x-2*s,y-39*s,5*s,32*s,'#6c7040')
        for dx,dy,w,h,col in [(-15,-40,13,22,'#657e40'),(4,-46,13,26,'#7c974c'),(-21,-28,18,15,'#819c4e'),(0,-23,22,13,'#526b36'),(-9,-51,12,19,'#96aa5c')]:
            self.r(x+dx*s,y+dy*s,w*s,h*s,col,'#455132')
            self.r(x+(dx+3)*s,y+(dy+2)*s,3*s,(h-6)*s,'#a3b668')
    def chair(self,x,y,face='front'):
        self.oval(x-18,y+11,38,10,'#aaa298')
        self.r(x-3,y+8,6,13,'#3e444c');self.line((x-14,y+20,x+14,y+20),'#434852',3)
        self.r(x-18,y-13,36,25,'#343c49',INK,2);self.r(x-14,y-10,28,21,'#556075','#80848f')
        self.r(x-18,y+(10 if face=='front' else -18),36,8,'#454f60',INK)
    def screen(self,x,y,active=False):
        self.r(x+16,y+31,6,7,'#444957');self.r(x+7,y+37,26,4,'#5d626a',INK)
        self.r(x,y,40,31,'#343b4c',INK,2);self.r(x+4,y+4,32,22,'#91accf','#b9cedd')
        self.line((x+7,y+21,x+22,y+8),'#cbddee',2);self.line((x+20,y+23,x+32,y+11),'#acc8e4')
    def desk(self,seat):
        x,y=seat.x,seat.y;tag=('room','desk:'+seat.tid)
        self.r(x+4,y+6,112,55,'#a69c91',tags=tag)
        self.r(x,y,112,50,'#eee5d0',INK,2,tag);self.r(x+3,y+3,106,44,'#eee7d9','#d0c0a8',tags=tag)
        self.r(x+3,y+50,18,18,'#c7c2bc',INK,tags=tag)
        self.r(x+7,y+54,10,2,'#72747c',tags=tag)
        self.screen(x+34,y+2)
        self.r(x+32,y+36,43,10,'#797f89',INK,tags=tag)
        for i in range(6):self.r(x+35+i*6,y+39,4,2,'#d9dce0',tags=tag)
        self.r(x+84,y+36,7,10,'#555c66',tags=tag)
        self.r(x+8,y+8,14,23,'#b69b75',tags=tag)
        for i,col in enumerate(('#a18575','#859e8d','#b6a15f')):self.r(x+9+i*4,y+9,3,18,col,tags=tag)
        self.r(x+96,y+21,9,10,'#f3dd9e','#b4a37d',tags=tag)
        self.chair(*seat.home,seat.facing)
        self.text(x+56,y+99 if seat.facing=='front' else y-55,seat.title[:11],8,tags=tag)
    def pantry(self):
        self.room(20,310,210,255,'茶水间','right')
        self.wood(34,330,125,44)
        self.r(38,339,37,43,'#48474a',INK,2);self.r(44,343,25,12,'#bcd0d6')
        self.r(45,360,23,13,'#222f35');self.r(51,365,10,9,'#ece0c5')
        self.r(91,338,46,32,'#b9b5ac',INK);self.r(98,345,31,19,'#506570')
        self.r(164,329,47,108,'#cdd0d9','#666d7b',2);self.r(168,333,39,25,'#e3e7ef')
        self.r(168,362,39,68,'#bac0ce');self.r(173,370,4,23,'#747e90')
        self.r(39,402,45,67,'#deded5',INK,2);self.r(47,386,28,25,'#98c7db','#536476',2)
        self.r(47,423,29,26,'#4c5b64');self.r(53,428,5,6,'#91cae8');self.r(66,428,5,6,'#cb7c72')
        self.oval(110,429,76,46,'#c8a675',INK,2);self.oval(128,437,11,9,'#e5decb')
    def lounge_extra(self,x,y,label,variant=0):
        self.room(x,y,210,255,label,'right')
        self.plant(x+28,y+80,.65)
        if variant==0:
            self.r(x+48,y+96,112,43,'#795d49',INK,2)
            self.r(x+55,y+101,98,30,'#e0bf7e','#efdaa7',2)
            self.r(x+75,y+159,59,32,'#b99160',INK,2)
            self.oval(x+98,y+165,15,12,'#e5dfd5')
            self.r(x+170,y+93,17,48,'#536a45');self.r(x+174,y+86,10,15,'#86a15a')
        else:
            self.r(x+48,y+96,112,43,'#66794e','#94a66a',2)
            self.r(x+54,y+103,100,17,'#52663b')
            self.r(x+67,y+157,74,41,'#b99160',INK,2)
            self.oval(x+92,y+166,22,14,'#e5dfd5')
            self.r(x+170,y+98,18,44,'#77859a',INK,2)
            self.r(x+174,y+103,10,13,'#c6dae0')

    def lounge(self):
        self.room(20,595,210,255,'休息区','right')
        self.r(36,616,63,51,'#795d49',INK,2)
        for row in range(2):
            self.r(39,620+row*22,57,18,'#3f4341')
            for i in range(7):self.r(42+i*7,623+row*22,5,14,('#929f85','#bd9c78','#8193a8')[i%3])
        self.r(47,690,155,109,'#8791a0','#bfc0bc',2)
        self.r(75,675,109,52,'#967849',INK,2);self.r(80,679,99,39,'#e0bf7e','#efdaa7',2)
        self.r(82,699,44,19,'#eacb87');self.r(132,699,43,19,'#eacb87')
        self.r(34,738,39,60,'#bf985c',INK,2);self.r(39,744,29,47,'#e9c681')
        self.wood(104,756,62,35);self.r(122,764,17,11,'#e5dfd5')
        self.plant(193,662,.7)
    def meeting(self,x,y,w,h,label,participants,active=False):
        self.room(x,y,w,h,label,'bottom',active)
        self.window(x+40,y+11,w-80)
        self.plant(x+32,y+86,.6)
        points=[(x+w*.32,y+80),(x+w*.65,y+80),(x+w*.32,y+158),(x+w*.65,y+158)]
        for i,(cx,cy) in enumerate(points):self.chair(cx,cy,'back' if i<2 else 'front')
        self.wood(x+w*.18,y+98,w*.63,42)
        self.r(x+w*.45,y+109,25,17,'#9dba7b','#597443')
        # Overflow stands at the side of the table, never creates extra chairs.
        for index in range(max(0,len(participants)-4)):
            row,col=divmod(index,5)
            points.append((x+28+col*(w-56)/5,y+52+row*20))
        return dict(zip(participants,points))
