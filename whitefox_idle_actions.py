"""Layer sniff and play-bow poses into the existing idle."""
import json
import math

from whitefox_gallop import LEGS, angles, rotate
from whitefox_idle import FPS, shaped
from whitefox_idle_face import OUT as SOURCE
from whitefox_rear_cleanup import relative, transforms, wrap

OUT=SOURCE.with_name("WhiteFoxIdleSoftForelegs")


def triple(x,y,a):
    return x,y,a


def step(t, start, land, lift, settle, forward):
    x=shaped(t,[(start,0),(land,forward),(lift,forward),(settle,0)])
    y=shaped(t,[(start,0),((start+land)/2,9),(land,0),(lift,0),((lift+settle)/2,8),(settle,0)])
    return x,y


def solve(hip,end,l1,l2,sign,paw_angle):
    hx,hy=hip
    tx,ty=end
    stretch=max(1,(math.dist(hip,end)+.5)/(l1+l2))
    a,b=angles(tx-hx,ty-hy,l1*stretch,l2*stretch,sign)
    dx,dy=rotate(l1*stretch,0,a)
    return [(hx,hy,a),(hx+dx,hy+dy,a+b),(tx,ty,paw_angle)]


def build():
    d=json.loads((SOURCE/"WhiteFox.json").read_text())
    bones=d["bones"]
    base={b["name"]:(b.get("x",0),b.get("y",0),b.get("rotation",0)) for b in bones}
    rest=transforms(bones,base)
    clip=d["animations"]["idle"]
    old=clip["bones"]
    motions={"mid","pelvis","chest","head","tail","ribbon-anchor","idle-scarf-tip","idle-ear-near","idle-ear-far"}
    limb_names={p+leg+"-"+s for p in ("","art-") for leg in LEGS for s in ("upper","lower","toe")}
    targets=motions | limb_names
    tracks={n:{"rotate":[],"translate":[]} for n in sorted(targets)}
    prev={}
    sniff=[(2.72,0),(3.14,.77),(3.58,1),(3.97,.69),(4.48,0)]
    inhales=[(3.06,0),(3.19,1),(3.31,0),(3.43,0),(3.58,.84),(3.72,0)]
    bow=[(11.62,0),(12.10,.15),(12.72,.96),(13.17,1),(13.61,.86),
         (13.96,.67),(14.25,.28),(14.87,0)]
    press=[(12.7,0),(13.3,1),(13.72,.65),(14.55,0)]
    for i,tkey in enumerate(old["mid"]["rotate"]):
        t=i/FPS
        pose={}
        for n,(x,y,a) in base.items():
            tr=old.get(n,{})
            move=tr.get("translate")
            spin=tr.get("rotate")
            pose[n]=(x+(move[i]["x"] if move else 0),y+(move[i]["y"] if move else 0),
                     a+(spin[i]["angle"] if spin else 0))
        air=shaped(t,sniff)
        breath=shaped(t,inhales)
        dip=shaped(t,bow)
        stretch=shaped(t,press)
        additions={
            # Tip the body from the rear so the chest can drop without pulling away from the hips.
            "mid":triple(10*dip,-17*dip,-10*dip),
            "pelvis":triple(6*dip,-5*dip,-5*dip),
            "chest":triple(dip+2*stretch,-3*dip+2*stretch,-16*dip),
            "head":triple(2*air+3*stretch,4*air+2.5*breath,13*air+4*breath+14*dip),
            "tail":triple(0,0,-7*dip+2*stretch),
            "ribbon-anchor":triple(0,0,17*dip+3*air),
            "idle-scarf-tip":triple(0,0,9*shaped(t-.18,bow)-4*stretch+2*breath),
            "idle-ear-near":triple(0,0,-9*shaped(t+.13,sniff)+6*dip),
            "idle-ear-far":triple(0,0,-6*shaped(t-.09,sniff)-3*dip),
        }
        for n,(x,y,a) in additions.items():
            bx,by,ba=pose[n]
            pose[n]=(bx+x,by+y,ba+a)

        if 11.62<t<14.87:
            live=transforms(bones,pose)
            for leg,spec in LEGS.items():
                parent=spec[0]
                dx,dy=(0,0)
                if leg=="fore-near":
                    dx,dy=step(t,11.73,12.42,14.18,14.72,78)
                elif leg=="fore-far":
                    dx,dy=step(t,11.94,12.57,14.03,14.53,72)
                for prefix in ("","art-"):
                    u,l,paw=(prefix+leg+"-"+s for s in ("upper","lower","toe"))
                    bu,bl,bp=rest[u],rest[l],rest[paw]
                    cx,cy,ca=live[parent]
                    px,py,pa=rest[parent]
                    hx,hy=rotate(bu[0]-px,bu[1]-py,ca-pa)
                    hip=(cx+hx,cy+hy)
                    end=(bp[0]+dx,bp[1]+dy)
                    sign=1 if wrap(bl[2]-bu[2])>0 else -1
                    l1,l2=math.dist(bu[:2],bl[:2]),math.dist(bl[:2],bp[:2])
                    solved=solve(hip,end,l1,l2,sign,bp[2]-dy*1.1)
                    follows=live["root"] if prefix else live[parent]
                    for n,absolute in zip((u,l,paw),solved):
                        pose[n]=relative(absolute,follows)
                        if not prefix:
                            follows=absolute

        for n,track in tracks.items():
            x,y,a=pose[n]
            bx,by,ba=base[n]
            last=prev.get(n,0)
            value=last+wrap(a-ba-last)
            prev[n]=value
            tkey_time=tkey["time"]
            track["rotate"].append({"time":tkey_time,"angle":round(value,6)})
            track["translate"].append({"time":tkey_time,"x":round(x-bx,6),"y":round(y-by,6)})
    for n,track in tracks.items():
        if all(k["x"]==k["y"]==0 for k in track["translate"]):
            del track["translate"]
        if n not in old and all(k["angle"]==0 for k in track["rotate"]) and "translate" not in track:
            continue
        old[n]=track
    OUT.mkdir(exist_ok=True)
    (OUT/"WhiteFox.json").write_text(json.dumps(d,indent=2),encoding="utf-8")


if __name__=="__main__":
    build()
