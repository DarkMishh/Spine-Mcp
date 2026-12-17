"""Render the authored Spine data and a scarf-free silhouette review."""
import json
import math
import sys

from PIL import Image, ImageChops, ImageDraw

from whitefox_gallop import END, FPS, OUT, rotate, world

if len(sys.argv) > 1:
    OUT = OUT.with_name(sys.argv[1])

DATA = json.loads((OUT/"WhiteFox.json").read_text())
NAMES = [b["name"] for b in DATA["bones"]]
ATTACHMENTS = DATA["skins"][0]["attachments"]
IMAGE_DIR = OUT / "images"
if not IMAGE_DIR.is_dir():
    from pathlib import Path
    IMAGE_DIR = Path(DATA["skeleton"]["images"])
TEXTURES = {p.stem:Image.open(p).convert("RGBa") for p in IMAGE_DIR.glob("*.png")}


def mesh_render(out, region, transforms, project):
    vertices=[]
    coords=iter(region["vertices"])
    for count in coords:
        vx=vy=0
        for _ in range(count):
            i,x,y,w=[next(coords) for _ in range(4)]
            bx,by,angle=transforms[NAMES[i]]
            dx,dy=rotate(x,y,angle)
            vx+=(bx+dx)*w
            vy+=(by+dy)*w
        vertices.append(project(vx,vy))
    tex=TEXTURES[region["path"]]
    uv=list(zip(region["uvs"][::2],region["uvs"][1::2]))
    tris=iter(region["triangles"])
    for i,j,k in zip(tris,tris,tris):
        dst=[vertices[index] for index in (i,j,k)]
        x0,y0=dst[0]
        x1,y1=dst[1]
        x2,y2=dst[2]
        det=(x1-x0)*(y2-y0)-(x2-x0)*(y1-y0)
        if abs(det)<.01:
            continue
        left,top=math.floor(min(x0,x1,x2)),math.floor(min(y0,y1,y2))
        right,bottom=math.ceil(max(x0,x1,x2))+1,math.ceil(max(y0,y1,y2))+1
        matrix=[]
        for d,extent in [(0,tex.width),(1,tex.height)]:
            u0,u1,u2=[uv[index][d]*extent for index in (i,j,k)]
            a=((u1-u0)*(y2-y0)-(u2-u0)*(y1-y0))/det
            b=((x1-x0)*(u2-u0)-(x2-x0)*(u1-u0))/det
            matrix.extend([a,b,u0+a*(left-x0)+b*(top-y0)])
        tile=tex.transform((right-left,bottom-top),Image.Transform.AFFINE,matrix,
                           Image.Resampling.BICUBIC).convert("RGBA")
        mask=Image.new("L",tile.size)
        ImageDraw.Draw(mask).polygon([(x-left,y-top) for x,y in dst],fill=255)
        tile.putalpha(ImageChops.multiply(mask,tile.getchannel("A")))
        out.alpha_composite(tile,(left,top))


def render(clip, frame, *, silhouette=False):
    tracks=DATA["animations"][clip]["bones"]
    compact=clip in ("sprint_loop","idle")
    size=(440,245) if compact else (900,245)
    z=.75
    local={}
    for b in DATA["bones"]:
        track=tracks.get(b["name"],{})
        move=track.get("translate")
        angles=track.get("rotate")
        local[b["name"]]=(b.get("x",0)+(move[frame]["x"] if move else 0),
                           b.get("y",0)+(move[frame]["y"] if move else 0),
                           b.get("rotation",0)+(angles[frame]["angle"] if angles else 0))
    transforms={}
    for bone in DATA["bones"]:
        name=bone["name"]
        x,y,a=local[name]
        if parent:=bone.get("parent"):
            px,py,pa=transforms[parent]
            x,y=rotate(x,y,pa)
            x,y,a=x+px,y+py,a+pa
        transforms[name]=(x,y,a)
    rgba=Image.new("RGBA",size)

    def project(x,y):
        return 233+x*z,207-y*z

    for slot in DATA["slots"]:
        if silhouette and slot["name"].startswith("scarf"):
            continue
        swaps=DATA["animations"][clip].get("slots",{}).get(slot["name"],{}).get("attachment",[])
        state=next((key["name"] for key in reversed(swaps) if key["time"] <= frame/FPS),slot["attachment"])
        if state is None:
            continue
        region=ATTACHMENTS[slot["name"]][state]
        if region.get("type")=="mesh":
            mesh_render(rgba,region,transforms,project)
            continue
        x,y,a=transforms[slot["bone"]]
        dx,dy=rotate(region["x"],region["y"],a)
        cx,cy=project(x+dx,y+dy)
        src=TEXTURES[region["path"]]
        tile=src.resize((round(region["width"]*region["scaleX"]*z),round(region["height"]*region["scaleY"]*z)),
                        Image.Resampling.LANCZOS).rotate(a+region["rotation"],expand=True,
                                                        resample=Image.Resampling.BICUBIC).convert("RGBA")
        if slot.get("color"):
            tint=[int(slot["color"][j:j+2],16)/255 for j in (0,2,4,6)]
            tile=tile.point([round(i*k) for k in tint for i in range(256)])
        rgba.alpha_composite(tile,(round(cx-tile.width/2),round(cy-tile.height/2)))
    base=Image.new("RGBA",size,"#e4dfd6" if silhouette else "#202d3d")
    ImageDraw.Draw(base).line((0,207,size[0],207),fill="#7c8290")
    if silhouette:
        ink=Image.new("RGBA",size,"#222d40")
        ink.putalpha(rgba.getchannel("A"))
        rgba=ink
    return Image.alpha_composite(base,rgba).convert("RGB")


def gif(frames, output):
    duration=[(round((i+1)*100/FPS)-round(i*100/FPS))*10 for i in range(len(frames))]
    frames[0].save(OUT/output,save_all=True,append_images=frames[1:],duration=duration,loop=0)


if __name__=="__main__":
    sheet=Image.new("RGB",(1320,490))
    for i,(frame,label) in enumerate([(14,"Extended flight"),(2,"Forepaw catch"),(5,"Chest compresses"),
                                     (7,"Tight gather"),(9,"Hind-paw catch"),(12,"Push-off")]):
        tile=render("sprint_loop",frame,silhouette=True)
        ImageDraw.Draw(tile).text((12,225),label,fill="#192433")
        sheet.paste(tile,(i%3*440,i//3*245))
    sheet.save(OUT/"Gallop-silhouettes.jpg",quality=93)
    gif([render("sprint_loop",i) for i in range(16)],"Gallop-loop.gif")
    gif([render("sprint_to_stop",i) for i in range(END+1)],"Gallop-to-stop.gif")
