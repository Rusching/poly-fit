"""Draw the README animation directly from the three stored fox meshes."""
import gzip
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def animation():
    """Every panel shows the same measured solver step. There is no interpolation."""
    root = Path(__file__).resolve().parents[1]
    paths = json.loads(gzip.decompress((root/'site/data/fox.pf').read_bytes()))
    font = ImageFont.load_default(size=32)
    small = ImageFont.load_default(size=25)
    frames=[]
    for step in [*range(0,120,2), *range(120,201,4)]:
        board=Image.new('RGB',(1840,742),'#f8f7f2')
        draw=ImageDraw.Draw(board)
        for x,(method,title) in zip((24,628,1232),[('R','Random'),('G','Growth'),('M2-240','Reduction')]):
            frame=paths[method][step]
            for ring,color in zip(frame['f'],frame['c']):
                pts=[(round(x+frame['p'][j][0]*584/512),round(81+frame['p'][j][1]*584/512)) for j in ring]
                draw.polygon(pts,tuple(color))
            count=len(frame['f'])
            draw.text((x,19),title,font=font,fill='#20221d')
            draw.text((x+580,26),str(count)+(' face' if count==1 else ' faces'),font=small,fill='#555851',anchor='ra')
        draw.line([(24,703),(1560,703)],fill='#d0d1c9',width=6)
        draw.line([(24,703),(24+1536*step/200,703)],fill='#df4922',width=6)
        draw.text((1812,686),f'Step {step:03d} / 200',font=small,fill='#20221d',anchor='ra')
        frames.append(board.resize((920,371),Image.Resampling.LANCZOS))
    target=root/'docs/fox.gif'
    frames[0].save(target,save_all=True,append_images=frames[1:],loop=0,
                   duration=[650]+[80]*(len(frames)-2)+[1800],disposal=1)
    with Image.open(target) as movie:
        print(movie.n_frames, movie.size, target.stat().st_size)


if __name__=='__main__':
    animation()
