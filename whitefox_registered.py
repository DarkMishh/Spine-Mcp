"""Cut a complete reference pose and bind its pixels in one shared coordinate space."""
import json
import math
from pathlib import Path
import sys

from PIL import Image, ImageChops, ImageDraw

from whitefox_gallop import LEGS, angles, rotate, smooth, world
from whitefox_puppet import OUT as PREVIOUS, surface_grid

OUT = PREVIOUS.parent / "WhiteFoxRegistered"
DRAW = ("tail", "hind-far", "fore-far", "torso", "hind-near", "fore-near", "scarf-ribbon", "head", "scarf-collar")
OWNERSHIP = ("scarf-collar", "scarf-ribbon", "head", "hind-near", "fore-near", "tail", "hind-far", "fore-far", "torso")


def polygon(size, points):
    mask=Image.new("L",size)
    ImageDraw.Draw(mask).polygon(points,fill=255)
    return mask


def cut_layers(reference, plan):
    """Preserve the source at visible pixels and use clean artwork only underneath."""
    images=OUT/"images"
    images.mkdir(parents=True,exist_ok=True)
    masks={name:polygon(reference.size, plan["parts"][name]["outline"])
           for name in DRAW if not name.startswith("scarf-")}
    red,green,blue,_=reference.split()
    cloth=ImageChops.darker(ImageChops.subtract(red,green),ImageChops.subtract(red,blue))
    # A soft threshold preserves red antialiasing without lifting a white fur
    # fringe along the ribbon edge when that attachment swings away.
    cloth=cloth.point(lambda v:min(255,max(0,(v-15)*17)))
    red_ribbon=polygon(reference.size,[(610,155),(1238,155),(1238,410),(610,410)])
    scarf=polygon(reference.size, plan["parts"]["scarf"]["outline"])
    scarf=ImageChops.multiply(ImageChops.lighter(scarf,red_ribbon),cloth)
    collar=polygon(reference.size,[(1248,304),(1535,304),(1535,491),(1242,491),(1237,364)])
    masks["scarf-collar"]=ImageChops.multiply(scarf,collar)
    masks["scarf-ribbon"]=ImageChops.subtract(scarf,collar)
    claimed=Image.new("L",reference.size)
    visible={}
    for name in OWNERSHIP:
        visible[name]=ImageChops.subtract(masks[name],claimed)
        claimed=ImageChops.lighter(claimed,masks[name])
    # The torso is also the fallback for small silhouette details at polygon boundaries.
    visible["torso"]=ImageChops.lighter(visible["torso"],ImageChops.invert(claimed))
    bounds={}
    review=Image.new("RGBA",reference.size)
    for name in DRAW:
        part=plan["parts"].get(name,{})
        under=Image.new("RGBA",reference.size)
        if fill:=part.get("fill"):
            with Image.open(OUT/fill["file"]) as fill_image:
                source=fill_image.convert("RGBA")
            source=source.crop(fill["source"])
            l,t,r,b=fill["dest"]
            source=source.resize((r-l,b-t),Image.Resampling.LANCZOS)
            if name.endswith("-far"):
                source=source.point([round(i*f) for f in (.83,.86,.93,1) for i in range(256)])
            under.alpha_composite(source,(l,t))
            coverage=polygon(reference.size,fill["coverage"])
            under.putalpha(ImageChops.multiply(under.getchannel("A"),coverage))
            if name == "torso":
                # Visible reference pixels retain priority even where the generated plate differs.
                standard=ImageChops.multiply(reference.getchannel("A"),visible[name])
                under.putalpha(ImageChops.multiply(under.getchannel("A"),ImageChops.invert(standard)))
        actual=reference.copy()
        actual.putalpha(ImageChops.multiply(reference.getchannel("A"),visible[name]))
        under.alpha_composite(actual)
        # Compare the source and registered cuts at their authored canvas positions.
        review.alpha_composite(under)
        opaque=under.getchannel("A").point(lambda v: 255 if v>24 else 0).getbbox()
        if opaque is None:
            raise ValueError(f"Empty cut for {name}")
        l,t,r,b=opaque
        crop=(max(0,l-2),max(0,t-2),min(reference.width,r+2),min(reference.height,b+2))
        under.crop(crop).save(images/f"{name}.png")
        bounds[name]=crop
    review.save(OUT/"Reassembled-reference.png")
    return bounds


def projection(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    q=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.dist(p,(a[0]+dx*q,a[1]+dy*q)),q,math.hypot(dx,dy)


def limb_weights(name,p,joints):
    root,elbow,paw=joints
    a,ua,la=projection(p,root,elbow)
    b,ub,lb=projection(p,elbow,paw)
    progress=ua*la if a<=b else la+ub*lb
    bend=smooth((progress-la+24)/48)
    toen=smooth((progress-la-lb+20)/20)
    return [("art-"+name+"-upper",1-bend),("art-"+name+"-lower",bend-toen),("art-"+name+"-toe",toen)]


def artwork_controls(data, plan, setup):
    """Retarget the approved hip and paw trajectories to the reference limb proportions."""
    originals=list(data["bones"])
    ox,oy=plan["origin"]
    scale=plan["scale"]
    specs={}

    def heading(a,b):
        return math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]))

    for name,leg in LEGS.items():
        points=[((x-ox)*scale,(oy-y)*scale) for x,y in plan["parts"][name]["joints"]]
        h,k,f=points
        a,b=heading(h,k),heading(k,f)
        direction=1 if (b-a+180)%360-180>0 else -1
        specs[name]=(h,k,f,a,b,direction,math.dist(h,k),math.dist(k,f),leg[0])
        for suffix, (x,y), angle in [("upper",h,a),("lower",k,b),("toe",f,0)]:
            key="art-"+name+"-"+suffix
            setup[key]=(x,y,angle)
            data["bones"].append({"name":key,"parent":"root","x":x,"y":y,"rotation":angle})

    for clip in data["animations"].values():
        tracks=clip["bones"]
        root_times=tracks["root"]["rotate"]
        added={}
        for name in specs:
            for suffix in ("upper","lower","toe"):
                added["art-"+name+"-"+suffix]={"translate":[],"rotate":[]}
        last_angle={}
        for i,time_key in enumerate(root_times):
            local={}
            for bone in originals:
                n=bone["name"]
                t=tracks[n].get("translate")
                key=t[i] if t else {"x":0,"y":0}
                local[n]=(bone["x"]+key["x"],bone["y"]+key["y"],
                          bone["rotation"]+tracks[n]["rotate"][i]["angle"])
            current=world(local)
            rx,ry,_=current["root"]
            for name,(h,k,f,a,b,direction,l1,l2,parent) in specs.items():
                bx,by,ba=setup[parent]
                px,py,pa=current[parent]
                x,y=rotate(h[0]-bx,h[1]-by,pa-ba)
                hx,hy=px+x-rx,py+y-ry
                toe=name+"-toe"
                tx,ty,ta=current[toe]
                fx,fy=tx-rx+f[0]-setup[toe][0],ty-ry+f[1]-setup[toe][1]
                ratio=max(1,(math.hypot(fx-hx,fy-hy)+.5)/(l1+l2))
                upper,lower=angles(fx-hx,fy-hy,l1*ratio,l2*ratio,direction)
                offset=rotate(l1*ratio,0,upper)
                positions=[("upper",hx,hy,upper),("lower",hx+offset[0],hy+offset[1],upper+lower),
                           ("toe",fx,fy,ta)]
                for suffix,x,y,angle in positions:
                    key="art-"+name+"-"+suffix
                    bx,by,ba=setup[key]
                    previous=last_angle.get(key,0)
                    relative=previous+(angle-ba-previous+180)%360-180
                    last_angle[key]=relative
                    time=time_key["time"]
                    added[key]["rotate"].append({"time":time,"angle":round(relative,5)})
                    added[key]["translate"].append({"time":time,"x":round(x-bx,5),"y":round(y-by,5)})
        tracks.update(added)

    # The wrapping stays with the chest. Only the loose ribbon swings, using
    # the approved scarf performance around the actual knot in the reference.
    px,py,pa=setup["chest"]
    x,y=rotate((1245-ox)*scale-px,(oy-353)*scale-py,-pa)
    setup["ribbon-anchor"]=((1245-ox)*scale,(oy-353)*scale,setup["scarf"][2])
    data["bones"].append({"name":"ribbon-anchor","parent":"chest",
                          "x":x,"y":y,"rotation":setup["scarf"][2]-pa})
    for clip in data["animations"].values():
        clip["bones"]["ribbon-anchor"]={"rotate":clip["bones"]["scarf"]["rotate"]}


def make_mesh(name,crop,plan,setup,indices):
    l,t,r,b=crop
    spec=plan["parts"][name]
    scale=plan["scale"]
    ox,oy=plan["origin"]
    nx,ny=(18,9) if name=="torso" else (10,20)
    points,hull,tri,edges=surface_grid(nx,ny)
    uv,vertices=[],[]
    for i,j in points:
        u,v=i/nx,j/ny
        uv.extend([u,v])
        p=(l+(r-l)*u,t+(b-t)*v)
        x,y=(p[0]-ox)*scale,(oy-p[1])*scale
        if name=="torso":
            hip,mid,chest=spec["drivers"]
            left=1-smooth((p[0]-hip)/(mid-hip))
            right=smooth((p[0]-mid)/(chest-mid))
            weights=[("pelvis",left),("mid",1-left-right),("chest",right)]
        else:
            weights=limb_weights(name,p,spec["joints"])
        weights=[(n,w) for n,w in weights if w>1e-7]
        vertices.append(len(weights))
        for n,w in weights:
            bx,by,a=setup[n]
            xx,yy=rotate(x-bx,y-by,-a)
            vertices.extend([indices[n],round(xx,6),round(yy,6),round(w,8)])
    return {"type":"mesh","path":name,"uvs":uv,"triangles":tri,"edges":edges,"vertices":vertices,
            "hull":hull,"width":r-l,"height":b-t}


def build(source, manifest):
    data=json.loads((PREVIOUS/"WhiteFox.json").read_text())
    plan=json.loads(manifest.read_text())
    with Image.open(source).convert("RGBA") as reference:
        bounds=cut_layers(reference,plan)
    setup=world({b["name"]:(b["x"],b["y"],b["rotation"]) for b in data["bones"]})
    artwork_controls(data,plan,setup)
    indices={b["name"]:i for i,b in enumerate(data["bones"])}
    slots=[]
    art={}
    for name in DRAW:
        l,t,r,b=bounds[name]
        if name in ("tail","scarf-ribbon","scarf-collar","head"):
            bone={"scarf-ribbon":"ribbon-anchor","scarf-collar":"chest"}.get(name,name)
            bx,by,angle=setup[bone]
            ox,oy=plan["origin"]
            scale=plan["scale"]
            x,y=rotate(((l+r)/2-ox)*scale-bx,(oy-(t+b)/2)*scale-by,-angle)
            attachment={"path":name,"x":x,"y":y,"rotation":-angle,
                        "width":r-l,"height":b-t,"scaleX":scale,"scaleY":scale}
        else:
            bone="mid"
            attachment=make_mesh(name,bounds[name],plan,setup,indices)
        slots.append({"name":name,"bone":bone,"attachment":name})
        art[name]={name:attachment}
    data["slots"]=slots
    data["skins"][0]["attachments"]=art
    data["skeleton"]["images"]=(OUT/"images").resolve().as_posix()+"/"
    (OUT/"WhiteFox.json").write_text(json.dumps(data,indent=2),encoding="utf-8")


if __name__=="__main__":
    build(Path(sys.argv[1]),Path(sys.argv[2]))
