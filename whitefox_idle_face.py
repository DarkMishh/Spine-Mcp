"""Add eye attachment swaps and a collar that follows the idle head turn."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from whitefox_gallop import smooth
from whitefox_idle import FPS, OUT as SOURCE, mesh, transforms

OUT=SOURCE.with_name("WhiteFoxIdleFace")


def blink_texture(source, generated, registration, destination):
    """Register the generated lid patch; the existing head is the texture base."""
    with Image.open(source) as original:
        base=original.convert("RGBA")
    with Image.open(generated) as variant:
        edited=variant.convert("RGBA")
    crop=edited.crop(registration["generated_box"])
    x0,y0,x1,y1=registration["head_box"]
    patch=crop.resize((x1-x0,y1-y0),Image.Resampling.LANCZOS)
    feather=Image.new("L",patch.size)
    ImageDraw.Draw(feather).ellipse((1,1,patch.width-2,patch.height-2),fill=255)
    feather=feather.filter(ImageFilter.GaussianBlur(3))
    # The mask is wholly inside the cheek silhouette, including the open eye.
    original_alpha=base.getchannel("A")
    base.paste(patch,(x0,y0),ImageChops.multiply(feather,patch.getchannel("A")))
    base.putalpha(original_alpha)
    base.save(destination)


def build(variant=None, registration=None):
    OUT.mkdir(exist_ok=True)
    data=json.loads((SOURCE/"WhiteFox.json").read_text())
    images=OUT/"images"
    images.mkdir(exist_ok=True)
    current=Path(data["skeleton"]["images"])
    for src in current.glob("*.png"):
        shutil.copyfile(src,images/src.name)
    data["skeleton"]["images"]=images.resolve().as_posix()+"/"
    attachments=data["skins"][0]["attachments"]
    clip=data["animations"]["idle"]
    bones=data["bones"]
    base={b["name"]:(b.get("x",0),b.get("y",0),b.get("rotation",0)) for b in bones}
    setup=transforms(bones,base)
    indices={n:i for i,n in enumerate(base)}
    collar=attachments["scarf-collar"]["scarf-collar"]
    # Pin the knot to the chest; register the far end of the wrap to the
    # head so it continues to overlap the lower edge of the neck art.
    attachments["scarf-collar"]["collar-idle"]=mesh(
        collar,"chest",["head"],lambda x,y:(smooth((x-54)/139),),indices,setup,cols=16,rows=9)
    clip["slots"]["scarf-collar"]={"attachment":[{"time":0,"name":"collar-idle"},
                                                {"time":20,"name":"collar-idle"}]}
    if variant:
        blink_texture(images/"head.png",variant,registration,images/"head-blink.png")
        closed=deepcopy(attachments["head"]["head-idle"])
        closed["path"]="head-blink"
        attachments["head"]["head-blink"]=closed
        keys=[{"time":0,"name":"head-idle"}]
        # A few asymmetric short holds, including one as the head dips.
        for frame,hold in [(53,4),(133,3),(235,4),(341,3),(441,4),(536,3)]:
            keys.extend([{"time":round(frame/FPS,7),"name":"head-blink"},
                         {"time":round((frame+hold)/FPS,7),"name":"head-idle"}])
        keys.append({"time":20,"name":"head-idle"})
        clip["slots"]["head"]["attachment"]=keys
    (OUT/"WhiteFox.json").write_text(json.dumps(data,indent=2),encoding="utf-8")


if __name__=="__main__":
    variant=Path(sys.argv[1]) if len(sys.argv)>1 else None
    plan=json.loads(Path(sys.argv[2]).read_text()) if variant else None
    build(variant,plan)
