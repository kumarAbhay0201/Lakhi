import sys; from pathlib import Path
M=Path(sys.argv[1]); D=Path(sys.argv[2]); sys.path.insert(0,str(M.parent/"pil"))
from PIL import Image
fr=[Image.open(p).convert("RGB") for p in sorted((M/"f").glob("*.png"))]
W,H=fr[0].size; T_END=(len(fr)-1)/20; at=lambda s: fr[min(int(s*20),len(fr)-1)]
strip=Image.new("RGB",(W,H*5))
for k,s in enumerate([2.8,7.2,11.0,13.5,99]): strip.paste(at(s),(0,H*k))
pal=strip.quantize(colors=48,dither=Image.Dither.NONE)
q=[f.quantize(palette=pal,dither=Image.Dither.NONE) for f in fr]
# final screen: cursor keeps blinking for a few seconds before the replay
end=[q[int(s*20)] for s in (T_END-.45,T_END-.1)]
q+=end*6; dur=[50]*len(fr)+[420]*12
q[0].save(D/"hero.gif",save_all=True,append_images=q[1:],duration=dur,loop=0,optimize=True)
bg="#%02x%02x%02x"%q[0].convert("RGB").getpixel((3,3))
print("gif KB",(D/"hero.gif").stat().st_size//1024,"bg",bg)
mono="'JetBrains Mono',Consolas,Menlo,monospace"
def step(cmd,text):
    return f'''<tr><td style="padding:14px 0;border-top:1px solid #24242a;font-family:{mono}"><div style="font-size:15px;font-weight:700;color:#f5f5f7"><span style="color:#6c6b72">&#10095;</span> {cmd}</div><div style="padding-top:4px;font-size:13px;line-height:1.6;color:#8a888f"># {text}</div></td></tr>'''
html=f'''<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0;background:#000">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#000"><tr><td align="center" style="padding:20px 12px">
<table role="presentation" width="520" cellspacing="0" cellpadding="0" style="width:100%;max-width:520px;background:{bg};border-radius:18px;overflow:hidden">
<tr><td><img src="hero.gif" width="520" alt="Welcome to Sublimer. Your studio is ready." style="display:block;width:100%;height:auto;border:0"></td></tr>
<tr><td style="padding:4px 34px 0"><table role="presentation" width="100%" cellspacing="0" cellpadding="0">{step("upload","Drop your clips. Up to 3 minutes in total.")}{step("caption","Fix any word, pick a style.")}{step("export","Download your video and post it.")}<tr><td style="padding:14px 16px;border:1px dashed #4a494f;border-radius:10px;font-family:{mono}"><div style="font-size:14px;font-weight:700;color:#f5f5f7">v2 <span style="color:#eb4d64">[coming soon]</span></div><div style="padding-top:4px;font-size:13px;line-height:1.6;color:#8a888f"># full videos with motion graphics and color grading. no editor to hire.</div></td></tr></table></td></tr>
<tr><td style="padding:14px 34px 0"><a href="https://www.sublimer.app/studio" style="display:block;text-align:center;background:#f5f5f7;color:#0b0b0d;text-decoration:none;font-family:{mono};font-weight:700;font-size:16px;padding:17px;border-radius:10px"><span style="color:#eb4d64">&#10095;</span> make my first video</a></td></tr>
<tr><td style="padding:22px 34px 26px;text-align:center;font-family:{mono};font-size:11px;line-height:2;color:#6c6b72">en &middot; de &middot; fr &middot; es &middot; it &middot; nl<br># stuck? just reply to this email</td></tr>
</table></td></tr></table></body></html>'''
(D/"email07.html").write_text(html,encoding="utf-8")
sheet=Image.new("RGB",(W*5//2,H),(90,90,90))
for k,s in enumerate([1.6,3.3,5.8,7.2,8.0,9.2,11.0,12.5,13.8,99]): sheet.paste(at(s).resize((W//2-6,H//2-6)),((k%5)*W//2,(k//5)*H//2))
sheet.save(M/"sheet.png")
