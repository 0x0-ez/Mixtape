"""Monochrome visualizer. All lengths are relative to the resting ring."""
from math import cos, exp, sin, tau
from pathlib import Path
from random import Random
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont


class Orbit:
    def __init__(self, width, height):
        # Bound the raster cost when maximized and leave space for the outer glow.
        self.r = max(4, min(230, int(width / 3.5), int(height / 2.94)))
        r = self.r
        self.size = (round(3.5*r), round(2.94*r))
        self.x, self.y = (n//2 for n in self.size)
        self.background = Image.new("L", self.size)
        draw = ImageDraw.Draw(self.background)
        for i in range(142, 0, -1):
            d = i*r/100
            light = 8*max(0, 1-i/142) + 28*exp(-((i-100)/23)**2)
            draw.ellipse((self.x-d,self.y-d,self.x+d,self.y+d), fill=round(light))
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        try:
            font = ImageFont.truetype(str(fonts/"seguibl.ttf"), 160)
        except OSError:
            font = ImageFont.load_default(160)
        logo = Image.new("L", (1250, 240))
        ImageDraw.Draw(logo).text((60,0), "MIXTAPE", font=font, fill=255)
        logo = logo.transform(logo.size, Image.Transform.AFFINE, (1,.18,-36,0,1,0))
        logo = logo.crop(logo.getbbox()).resize((round(1.38*r),round(.23*r)),Image.Resampling.LANCZOS)
        mask = Image.new("L", self.size)
        mask.paste(logo,(self.x-logo.width//2,self.y-logo.height//2))
        for blur in (.085,.025):
            self.background = ImageChops.add(self.background, mask.filter(ImageFilter.GaussianBlur(r*blur)), 1.5)
        self.background = ImageChops.lighter(self.background, mask)
        rng = Random(318)
        self.dust = [(rng.random()*tau,rng.random(),rng.uniform(.04,.21),rng.randrange(35,156))
                     for _ in range(360)]
        self.angles = [(i*tau/360, sin(i*tau/360), -cos(i*tau/360),
                        round(min(i,360-i)/2)) for i in range(360)]

    def render(self, bands, bass, punch, t):
        r, x, y = self.r, self.x, self.y
        punch = min(1,max(0,punch))
        bass = min(1,max(0,bass))
        base = .97+.085*bass
        scene = self.background.copy()
        dust = ImageDraw.Draw(scene)
        for a,seed,speed,light in self.dust:
            p = (seed+t*speed)%1
            distance = r*(base+.04+p*.84+punch*.06)
            u,v = sin(a),cos(a)
            px,py = x+distance*u,y+distance*v
            fade = min(1,p*8,(1-p)*4,(x-abs(px-x))/(.3*r),(y-abs(py-y))/(.3*r))
            length = r*(.004+.028*punch)*speed*5
            if fade>0:
                dust.line((px,py,px+length*u,py+length*v),int(light*fade*(.55+.45*punch)))

        # Two-times sampling keeps the fine white filaments crisp at small sizes.
        layer = Image.new("L", (scene.width*2,scene.height*2))
        pen = ImageDraw.Draw(layer)
        def point(u,v,d):
            return (2*(x+r*u*d),2*(y+r*v*d))
        loops = [[],[],[],[]]
        for a,u,v,k in self.angles:
            amp = min(1,max(0,bands[k]))
            ripple = (.006+.03*amp+.012*bass)*(sin(11*a+t)+.53*sin(23*a-2*t))
            edge = base+ripple
            for j,loop in enumerate(loops):
                d = edge+.018*j+(.009+.048*amp)*sin(8*a+j*1.8+t)
                loop.append(point(u,v,d))
            pen.line((point(u,v,edge-.025),point(u,v,edge+.043+.14*amp**2)),
                     fill=int(90+150*amp),width=1)
        for loop,light,stroke in zip(loops,(170,255,180,120),(2,3,1,1)):
            pen.line(loop+[loop[0]],fill=light,width=max(1,round(stroke*r/110)))

        # Reflect one fan about the vertical centreline, including every tip.
        for sign in (-1,1):
            u,v = .81*sign,-.586
            def ear(distance, offset):
                return (2*(x+r*(u*distance+.586*sign*offset)),
                        2*(y+r*(v*distance+.81*offset)))
            for i in range(-8,9):
                s = i/8
                spread = (.045+.117*punch)*s
                taper = (1-abs(s)**1.6)*(.9+.1*sin(i*13+t*4))
                tip = min(1.83,base+.05+(.13+.67*punch)*taper)
                root = base-(.04+.36*punch)*taper
                pen.line([ear(root,spread*.32), ear(base,spread),ear(tip,spread*.36)],
                         fill=round(238-112*abs(s)),width=max(1,round(r/100)))
        ink = layer.resize(self.size,Image.Resampling.LANCZOS)
        small = ink.resize((scene.width//3,scene.height//3))
        glow = small.filter(ImageFilter.GaussianBlur(max(1,r*.024))).resize(self.size)
        scene = ImageChops.add(scene,glow.point(lambda p:p*.68))
        scene = ImageChops.add(scene,ink.filter(ImageFilter.GaussianBlur(max(.8,r*.016))).point(lambda p:p*.69))
        return ImageChops.add(scene,ink)
