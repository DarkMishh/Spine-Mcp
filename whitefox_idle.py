"""Add an irregular idle cycle using the standing fox artwork and rig."""
import json
import math
from pathlib import Path
import random

from whitefox_gallop import angles, rotate, smooth
from whitefox_puppet import surface_grid
from whitefox_rear_cleanup import transforms, wrap

WORK = Path(__file__).resolve().parent / "workspace"
SOURCE = WORK / "WhiteFoxRearCleanup"
OUT = WORK / "WhiteFoxIdle"
NAME = "idle"
FPS = 30
DURATION = 20


def shaped(time, beats):
    for (t0,v0),(t1,v1) in zip(beats,beats[1:]):
        if t0 <= time <= t1:
            return v0+(v1-v0)*smooth((time-t0)/(t1-t0))
    return 0


def local_pixel(region, x, y):
    dx,dy=rotate((x-region["width"]/2)*region["scaleX"],
                 (region["height"]/2-y)*region["scaleY"],region["rotation"])
    return region["x"]+dx,region["y"]+dy


def mesh(region, base_name, details, weight, indices, setup, cols=22, rows=16):
    points,hull,triangles,edges=surface_grid(cols,rows)
    vertices,uvs=[],[]
    bx,by,ba=setup[base_name]
    for i,j in points:
        u,v=i/cols,j/rows
        uvs.extend([u,v])
        x,y=u*region["width"],v*region["height"]
        lx,ly=local_pixel(region,x,y)
        dx,dy=rotate(lx,ly,ba)
        world_x,world_y=bx+dx,by+dy
        influence=weight(x,y)
        weights=[(n,w) for n,w in [(base_name,1-sum(influence)),*zip(details,influence)] if w>1e-7]
        vertices.append(len(weights))
        for n,w in weights:
            px,py,pa=setup[n]
            xx,yy=rotate(world_x-px,world_y-py,-pa)
            vertices.extend([indices[n],round(xx,6),round(yy,6),round(w,8)])
    return {"type":"mesh","path":region["path"],"width":region["width"],"height":region["height"],
            "uvs":uvs,"vertices":vertices,"triangles":triangles,"edges":edges,"hull":hull}


def make_idle(data):
    bones=data["bones"]
    att=data["skins"][0]["attachments"]
    head=att["head"]["head"]
    ribbon=att["scarf-ribbon"]["scarf-ribbon"]
    for name,parent,region,p in [
        ("idle-ear-near","head",head,(131,150)),
        ("idle-ear-far","head",head,(244,113)),
        ("idle-scarf-tip","ribbon-anchor",ribbon,(312,129)),
    ]:
        x,y=local_pixel(region,*p)
        bones.append({"name":name,"parent":parent,"x":x,"y":y})
    base={b["name"]:(b.get("x",0),b.get("y",0),b.get("rotation",0)) for b in bones}
    setup=transforms(bones,base)
    indices={n:i for i,n in enumerate(base)}

    def ears(x,y):
        far=smooth((x-(195+y*.22))/30)
        near_band=smooth((x-49)/38)*(1-smooth((x-205)/61))
        far_band=smooth((x-185)/35)*(1-smooth((x-300)/34))
        return ((1-far)*near_band*smooth((192-y)/119),
                far*far_band*smooth((151-y)/104))

    att["head"]["head-idle"]=mesh(head,"head",["idle-ear-near","idle-ear-far"],ears,indices,setup,cols=30,rows=23)
    att["scarf-ribbon"]["scarf-idle"]=mesh(ribbon,"ribbon-anchor",["idle-scarf-tip"],
        lambda x,y:(1-smooth((x-70)/365),),indices,setup)

    # Seeded gust timing produces an irregular authored clip with a clean seam.
    rng=random.Random(8741)
    gusts=[]
    for t in (1.1,3.45,5.1,8.7,11.2,13.0,16.4,18.1):
        length=rng.uniform(.68,1.4)
        strength=rng.uniform(2.6,6)*rng.choice((-1,1))
        gusts.append([(t,0),(t+length*.42,strength),(t+length,-strength*.30),(t+length*1.4,0)])
    inspection=[(7.0,0),(7.53,.24),(8.22,1),(9.25,1),(9.78,.45),(10.68,0)]
    paw=[(7.96,0),(8.48,1),(8.86,.73),(9.26,.97),(9.81,0)]
    flicks=[[(2.32,0),(2.48,1),(2.60,-.48),(2.82,0)],
            [(6.08,0),(6.22,.72),(6.41,-.4),(6.67,0)],
            [(9.34,0),(9.52,.53),(9.79,0)],
            [(12.78,0),(12.95,1),(13.20,-.38),(13.45,0)],
            [(17.06,0),(17.22,.54),(17.51,0)]]
    swishes=[[(4.18,0),(4.70,-12),(5.18,6),(5.96,0)],
             [(14.84,0),(15.32,-17),(15.95,9),(16.71,-3),(17.18,0)]]

    names=["mid","head","tail","ribbon-anchor","idle-ear-near","idle-ear-far","idle-scarf-tip"]
    fore=["art-fore-near-"+s for s in ("upper","lower","toe")]
    driver=["fore-near-"+s for s in ("upper","lower","toe")]
    names+=fore+driver
    tracks={name:{"rotate":[],"translate":[]} for name in names}
    prior={}

    def paw_pose(chain, lift):
        hip,joint,foot=(setup[n] for n in chain)
        hx,hy,ha=hip
        kx,ky,ka=joint
        fx,fy,fa=foot
        tx,ty=fx-18*lift,fy+22*lift
        l1,l2=math.dist(hip[:2],joint[:2]),math.dist(joint[:2],foot[:2])
        direction=1 if wrap(ka-ha)>0 else -1
        a,b=angles(tx-hx,ty-hy,l1,l2,direction)
        dx,dy=rotate(l1,0,a)
        return [(hx,hy,a),(hx+dx,hy+dy,a+b),(tx,ty,fa-28*lift)]

    for i in range(FPS*DURATION+1):
        t=i/FPS
        local=base.copy()
        ramp=smooth(t/.8)*smooth((DURATION-t)/.8)
        nose=shaped(t,inspection)
        lift=shaped(t,paw)
        breath=1.65*math.sin(t*math.tau/3.72)*ramp
        twitch=sum(shaped(t,k) for k in flicks)
        lagged=sum(shaped(t-.085,k) for k in flicks)
        tail=sum(shaped(t,k) for k in swishes)
        gust=sum(shaped(t,k) for k in gusts)
        tip=sum(shaped(t-.17,k) for k in gusts)
        motions={"mid":(-2.2*nose,breath-.75*nose,-.9*nose),
                 "head":(4*nose,-5*nose,-24*nose+1.3*ramp*math.sin(t*1.38)),
                 "tail":(0,0,tail),
                 "ribbon-anchor":(0,0,gust+1.7*ramp*math.sin(t*2.4)),
                 "idle-scarf-tip":(0,0,tip*1.55),
                 "idle-ear-near":(0,0,-11*twitch+4*nose),
                 "idle-ear-far":(0,0,7*lagged+2*nose)}
        for n,(x,y,a) in motions.items():
            bx,by,ba=base[n]
            local[n]=(bx+x,by+y,ba+a)
        if lift:
            visible=paw_pose(fore,lift)
            local.update(zip(fore,visible))
            original=paw_pose(driver,lift)
            live=transforms(bones,local)
            parent_pose=live["chest"]
            for n,p in zip(driver,original):
                px,py,pa=parent_pose
                x,y=rotate(p[0]-px,p[1]-py,-pa)
                local[n]=(x,y,p[2]-pa)
                parent_pose=p
        for n,(rs,ts) in [(n,(tr["rotate"],tr["translate"])) for n,tr in tracks.items()]:
            x,y,a=local[n]
            bx,by,ba=base[n]
            previous=prior.get(n,0)
            angle=previous+wrap(a-ba-previous)
            prior[n]=angle
            key_time=round(t,7)
            rs.append({"time":key_time,"angle":round(angle,5)})
            ts.append({"time":key_time,"x":round(x-bx,5),"y":round(y-by,5)})
    for tr in tracks.values():
        if all(k["x"]==0 and k["y"]==0 for k in tr["translate"]):
            del tr["translate"]
    slots={n:{"attachment":[{"time":0,"name":s},{"time":DURATION,"name":s}]}
           for n,s in [("head","head-idle"),("scarf-ribbon","scarf-idle")]}
    data["animations"][NAME]={"bones":tracks,"slots":slots}


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    data=json.loads((SOURCE/"WhiteFox.json").read_text())
    make_idle(data)
    (OUT/"WhiteFox.json").write_text(json.dumps(data,indent=2),encoding="utf-8")
