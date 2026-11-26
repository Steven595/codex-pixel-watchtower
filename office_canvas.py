"""Canvas that renders world coordinates into the available panel without scrolling."""
import tkinter as tk

class FittedCanvas(tk.Canvas):
    def __init__(self,master,world_width,world_height,**kwargs):
        super().__init__(master,**kwargs)
        self.world_width=world_width;self.world_height=world_height
        self.factor=1.;self.dx=self.dy=0
    def fit(self):
        w=self.winfo_width();h=self.winfo_height()
        # An unmapped/recreated widget reports 1x1; wait for Configure.
        if w<2 or h<2:return False
        self.factor=min(w/self.world_width,h/self.world_height)
        self.dx=(w-self.world_width*self.factor)/2;self.dy=(h-self.world_height*self.factor)/2
    def _create(self,itemType,args,kw):
        coords=list(tk._flatten(args))
        coords=[v*self.factor+(self.dx if i%2==0 else self.dy) for i,v in enumerate(coords)]
        if 'font' in kw:
            f=kw['font'];kw['font']=(f[0],max(4,round(f[1]*self.factor)),*f[2:])
        if 'width' in kw:kw['width']=max(.5,kw['width']*self.factor)
        return super()._create(itemType,tuple(coords),kw)
    def move(self,tag,x,y):super().move(tag,x*self.factor,y*self.factor)
