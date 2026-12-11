from PIL import Image, ImageDraw
from pathlib import Path
out=Path(__file__).resolve().parent.parent/'assets'
out.mkdir(exist_ok=True)
im=Image.new('RGBA',(1024,1024),(0,0,0,0))
d=ImageDraw.Draw(im)
d.rounded_rectangle((40,40,984,984),radius=220,fill='#14213D')
d.rounded_rectangle((140,140,884,884),radius=164,outline='#33496E',width=12)
d.line([(260,400),(756,400)],fill='#FFFFFF',width=90)
d.line([(590,234),(756,400),(590,566)],fill='#FFFFFF',width=90,joint='curve')
d.line([(764,640),(268,640)],fill='#2DD4BF',width=90)
d.line([(434,474),(268,640),(434,806)],fill='#2DD4BF',width=90,joint='curve')
im.save(out/'transfer.png')
im.resize((256,256),Image.Resampling.LANCZOS).save(out/'transfer.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
