"""Articulated WhiteFox gallop, with authored foot paths and a flexible torso."""
from pathlib import Path
import json
import math

from PIL import Image

from layered import cut
from whitefox_sprint import angles, smooth

WORK = Path(__file__).resolve().parent / "workspace"
OUT = WORK / "WhiteFoxGallop"
FPS, PERIOD, SPEED = 30, 16, 12
BRAKE, STOP, END = 34, 56, 81


def rotate(x, y, a):
    a = math.radians(a)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def sample(keys, t, easing=True):
    for (i, a), (j, b) in zip(keys, keys[1:]):
        if t <= j:
            u = (t-i)/(j-i)
            return a + (b-a) * (smooth(u) if easing else u)
    return keys[-1][1]


def root_x(t):
    if t <= BRAKE:
        return t * SPEED
    d = min(t - BRAKE, STOP - BRAKE)
    return BRAKE * SPEED + SPEED * (d - d*d/(2*(STOP-BRAKE)))


TORSO = [
    (0, 108, -95, 95, -12, -20), (2, 95, -92, 86, -22, -26),
    (5, 81, -67, 73, 12, -19), (8, 95, -70, 85, 7, 14),
    (11, 101, -83, 85, 22, 13), (14, 119, -95, 95, 9, -7),
    (16, 108, -95, 95, -12, -20),
]
MOTION = [
    (34, 0, 0, 0, 0, 0, 0), (39, 88, -76, 88, -14, -25, -8),
    (44, 79, -68, 81, -14, -22, -20), (49, 88, -75, 82, 4, 8, -12),
    (56, 98, -82, 81, 3, 5, 0), (64, 94, -83, 81, -2, -2, 0),
    (73, 96, -83, 81, 0, 0, 0), (81, 96, -83, 81, 0, 0, 0),
]
LEGS = {
    "hind-far": ("pelvis", 5, -6, 63, 69, -1, 1.25),
    "fore-far": ("chest", -4, -13, 51, 61, 1, 1.45),
    "hind-near": ("pelvis", -1, -6, 64, 68, -1, 0),
    "fore-near": ("chest", 2, -11, 52, 62, 1, 0),
}


def run_foot(t, name):
    fore = name.startswith("fore")
    f = (t + LEGS[name][-1]) % PERIOD
    # Contact segments are linear in local X and cancel forward root motion.
    if fore and 2 <= f <= 6:
        return 143 - (f - 2) * SPEED, 8, sample([(2, -32), (4, 0), (6, -12)], f)
    if not fore and 8 <= f <= 12:
        return -28 - (f - 8) * SPEED, 8, sample([(8, -20), (10, 0), (12, -34)], f)
    if fore:
        keys = [(0, 175, 49, -23), (2, 143, 8, -32), (6, 95, 8, -12),
                (8, 29, 33, -112), (10, 58, 67, -78), (12, 124, 73, -27),
                (14, 196, 71, -6), (16, 175, 49, -23)]
    else:
        keys = [(0, -191, 52, -143), (3, -106, 58, -120), (6, 0, 47, -7),
                (8, -28, 8, -20), (12, -76, 8, -34), (14, -193, 35, -115),
                (16, -191, 52, -143)]
    return tuple(sample([(row[0], row[col]) for row in keys], f) for col in (1, 2, 3))


def feet(t, name):
    x, y, a = run_foot(t, name)
    if t <= BRAKE:
        return x, y, a
    initial_x, initial_y, initial_a = run_foot(BRAKE, name)
    staging = {"fore-near": (40, 52, 59, 94, 121), "fore-far": (43, 55, 62, 65, 87),
               "hind-near": (49, 52, 62, -73, -28), "hind-far": (53, 57, 65, -45, -35)}
    plant, lift, settle, standing, brace = staging[name]
    plant_x = root_x(STOP) + brace
    world_start = root_x(BRAKE) + initial_x
    if t <= plant:
        u = (t-BRAKE)/(plant-BRAKE)
        return (world_start + (plant_x-world_start)*smooth(u)-root_x(t),
                initial_y + (8-initial_y)*smooth(u)+18*math.sin(math.pi*u),
                initial_a*(1-smooth(u)))
    if t <= lift:
        return plant_x-root_x(t), 8, 0
    if t <= settle:
        u = (t-lift)/(settle-lift)
        return plant_x+(standing-brace)*smooth(u)-root_x(t), 8+14*math.sin(math.pi*u), -16*math.sin(math.pi*u)
    return root_x(STOP)+standing-root_x(t), 8, 0


def pose(t, loop=False):
    f = t % PERIOD
    h, px, cx, pa, ca = (sample([(r[0], r[i]) for r in TORSO], f) for i in range(1, 6))
    neck = 8
    if not loop and t > BRAKE:
        start = pose(BRAKE, True)[0]
        first = (BRAKE, start["mid"][1], start["pelvis"][0], start["chest"][0],
                 start["pelvis"][2], start["chest"][2], 0)
        m = [first, *MOTION[1:]]
        h, px, cx, pa, ca, neck = (sample([(r[0], r[i]) for r in m], t) for i in range(1, 7))
    py = 10 + pa*.56
    cy = ca*.7
    phase = 2*math.pi*f/PERIOD
    decay = 1 if loop or t <= BRAKE else 1-smooth((t-BRAKE)/20)
    tail_follow = 0 if loop or t <= BRAKE else sample([(34,0),(42,23),(49,-17),(59,8),(70,0)],t)
    scarf_follow = 0 if loop or t <= BRAKE else sample([(34,0),(42,-21),(51,32),(59,10),(72,17)],t)
    body = {"root": (0 if loop else root_x(t), 0, 0), "mid": (0, h, (ca-pa)*.17),
            "pelvis": (px, py, pa), "chest": (cx, cy, ca)}
    ma = body["mid"][2]
    goal = {name: (run_foot(t,name) if loop else feet(t,name)) for name in LEGS}

    # Lower the torso only as much as needed to keep planted targets within reach.
    for name, (parent, x, y, l1, l2, _, _) in LEGS.items():
        fx, fy, _ = goal[name]
        if fy > 10:
            continue
        hx, hy, ra = body[parent]
        rx, ry = rotate(x,y,ra)
        wx, wy = rotate(hx+rx,hy+ry,ma)
        reach = l1+l2-1
        limit = math.sqrt(max(25, reach**2-(fx-wx)**2))
        h = min(h, fy+limit-wy)
    body["mid"] = (0, h, ma)
    body["head"] = (6, 27, -ca*.53 - ma*.55 + 8*decay*math.sin(phase-.5) + neck)
    body["tail"] = (-9, 11, 19*decay*math.sin(phase-1.1)+tail_follow)
    body["scarf"] = (12, 11, 16*decay*math.sin(phase-1.7)+scarf_follow)
    for name,(parent,x,y,l1,l2,direction,_) in LEGS.items():
        hx, hy, ha = body[parent]
        fx, fy, paw = goal[name]
        mx, my = rotate(fx,fy-h,-ma)
        dx, dy = rotate(mx-hx,my-hy,-ha)
        a,b = angles(dx-x,dy-y,l1,l2,direction)
        body[name+"-upper"] = (x,y,a)
        body[name+"-lower"] = (l1,0,b)
        body[name+"-toe"] = (l2,0,paw-(ma+ha+a+b))
    return body, goal


def bone_order():
    parents = {"root":None,"mid":"root","pelvis":"mid","chest":"mid","head":"chest",
               "tail":"pelvis","scarf":"chest"}
    for name,(parent,*_) in LEGS.items():
        parents[name+"-upper"] = parent
        parents[name+"-lower"] = name+"-upper"
        parents[name+"-toe"] = name+"-lower"
    return parents


def world(pose_data):
    result = {}
    for name,parent in bone_order().items():
        x,y,a = pose_data[name]
        if parent:
            px,py,pa = result[parent]
            x,y = rotate(x,y,pa)
            x,y,a = x+px,y+py,a+pa
        result[name] = (x,y,a)
    return result


def torso_mesh(size, setup):
    names = list(bone_order())
    bind = world(setup)
    nx, ny = 14, 7
    boundary = [(i,0) for i in range(nx+1)] + [(nx,j) for j in range(1,ny+1)]
    boundary += [(i,ny) for i in range(nx-1,-1,-1)] + [(0,j) for j in range(ny-1,0,-1)]
    points = boundary + [(i,j) for j in range(1,ny) for i in range(1,nx)]
    idx = {p:i for i,p in enumerate(points)}
    vertices,uv,tri = [],[],[]
    for i,j in points:
        u,v=i/nx,j/ny
        uv.extend([u,v])
        x,y=(u-.5)*227,96+12+(.5-v)*227*size[1]/size[0]
        left, right = 1-smooth((u-.18)/.37), smooth((u-.45)/.37)
        weights = [(n,w) for n,w in [("pelvis",left),("mid",1-left-right),("chest",right)] if w>1e-7]
        vertices.append(len(weights))
        for n,w in weights:
            bx,by,ba=bind[n]
            lx,ly=rotate(x-bx,y-by,-ba)
            vertices.extend([names.index(n),round(lx,6),round(ly,6),round(w,8)])
    for i in range(nx):
        for j in range(ny):
            a,b,c,d=[idx[p] for p in [(i,j),(i+1,j),(i+1,j+1),(i,j+1)]]
            tri.extend((a,b,c,a,c,d))
    edges=[]
    for point in points:
        i,j=point
        for neighbor in ((i+1,j),(i,j+1)):
            if neighbor in idx:
                edges.extend((idx[point]*2,idx[neighbor]*2))
    return {"type":"mesh","path":"torso","uvs":uv,"triangles":tri,"vertices":vertices,
            "hull":len(boundary),"edges":edges,"width":size[0],"height":size[1]}


def artwork():
    src = WORK / "WhiteFoxSprint"
    out = OUT / "images"
    out.mkdir(parents=True, exist_ok=True)
    # Recut face from the user's PNG. Reuse reconstructed unoccluded artwork
    # where the source hides the back of the limb or cuts across the scarf.
    polys = [(1060,274),(1140,220),(1190,0),(1525,0),(1690,260),
             (1710,350),(1610,418),(1500,443),(1450,453),(1390,432),
             (1340,415),(1290,406),(1243,422),(1130,395)]
    sizes = {}
    with Image.open(src/"WhiteFox-source.png").convert("RGBA") as original:
        head,_ = cut(original,polys)
        head.save(out/"head.png")
        sizes["head"]=head.size
    for new, old in [("torso","body"),("tail","tail"),("scarf","scarf"),
                     ("fore-upper","fore-upper"),("hind-upper","hind-upper")]:
        with Image.open(src/"images"/(old+".png")) as img:
            img.save(out/(new+".png"))
            sizes[new]=img.size
    for p in ("fore","hind"):
        with Image.open(src/"images"/(p+"-paw.png")).convert("RGBA") as img:
            w,h=img.size
            for suffix, top, bottom in [("lower",0,.86),("toe",.72,1)]:
                patch,_ = cut(img,[(0,h*top),(w,h*top),(w,h*bottom),(0,h*bottom)])
                name=p+"-"+suffix
                patch.save(out/(name+".png"))
                sizes[name]=patch.size
    return sizes


def build():
    sizes=artwork()
    rest=pose(END)[0]
    rest["root"]=(0,0,0)
    hierarchy=bone_order()
    bones=[{"name":n,"x":rest[n][0],"y":rest[n][1],"rotation":rest[n][2],
            **({"parent":parent} if parent else {})} for n,parent in hierarchy.items()]
    slots,attachments=[],{}

    def layer(n,b,s,x,y,wanted,axis=0,rotation=0,color=None):
        w,h=sizes[s]
        ratio=wanted/(w,h)[axis]
        slots.append({"name":n,"bone":b,"attachment":s,**({"color":color} if color else {})})
        attachments[n]={s:{"path":s,"x":x,"y":y,"width":w,"height":h,
                           "scaleX":ratio,"scaleY":ratio,"rotation":rotation}}

    def limb(n,far):
        _,_,_,l1,l2,*_=LEGS[n]
        p=n.split("-")[0]
        for s,x,y,length,axis,rotation in [
            ("upper",l1*.43,0,l1*1.43,1,90),("lower",l2*.45,0,l2*1.13,1,90),
            ("toe",1,1,24,0,78)]:
            layer(n+"-"+s,n+"-"+s,p+"-"+s,x,y,length,axis,rotation,"a2a9c7ff" if far else None)

    layer("tail","tail","tail",-90,24,207)
    for n in ("hind-far","fore-far"):
        limb(n,True)
    slots.append({"name":"torso","bone":"mid","attachment":"torso"})
    attachments["torso"]={"torso":torso_mesh(sizes["torso"],rest)}
    for n in ("hind-near","fore-near"):
        limb(n,False)
    layer("scarf","scarf","scarf",-65,0,154)
    layer("head","head","head",27,29,148)
    clips={}
    for name, first, last in [("sprint_loop",0,PERIOD),("sprint_to_stop",0,END),("brake_to_idle",BRAKE,END)]:
        loop=name.endswith("loop")
        tracks={n:{"rotate":[],"translate":[]} for n in hierarchy}
        offset=0 if loop else root_x(first)
        prev={}
        for t in range(first,last+1):
            p,_=pose(t,loop)
            for n,(x,y,a) in p.items():
                qx,qy,qa=rest[n]
                a-=qa
                previous=prev.get(n,0)
                a=previous+(a-previous+180)%360-180
                prev[n]=a
                time=round((t-first)/FPS,7)
                track=tracks[n]
                track["rotate"].append({"time":time,"angle":round(a,5)})
                track["translate"].append({"time":time,"x":round(x-qx-(offset if n=="root" else 0),5),
                                           "y":round(y-qy,5)})
        for track in tracks.values():
            if all(key["x"]==0 and key["y"]==0 for key in track["translate"]):
                del track["translate"]
        clips[name]={"bones":tracks}
        if not loop:
            clips[name]["events"]=[{"time":round((f-first)/FPS,7),"name":n} for f,n in
                                   [(40,"brake_plant"),(65,"settled")]]
    data={"skeleton":{"spine":"3.8.75","fps":30,"images":(OUT/"images").resolve().as_posix()+"/"},
          "bones":bones,"slots":slots,"skins":[{"name":"default","attachments":attachments}],
          "animations":clips,"events":{"brake_plant":{},"settled":{}}}
    (OUT/"WhiteFox.json").write_text(json.dumps(data,indent=2),encoding="utf-8")


if __name__ == "__main__":
    build()
