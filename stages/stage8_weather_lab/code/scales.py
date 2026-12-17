"""Uniform, optional detector input size for low-resolution imagery. Coordinates refer to the 128px frame."""
import numpy as np
import cv2
from detector import Detector,process_rgb,persons,NMS
from engine import METHODS
SIZES={'full':(640,640),'small':(320,320),'mid':(448,448),'wide':(512,288),'swide':(320,180),'native':(192,192)}
def nms_boxes(boxes):
    out=[]
    for box in sorted(boxes,key=lambda b:-b[0]):
        s,x,y,r,b=box
        area=(r-x)*(b-y)
        for _,u,v,w,z in out:
            overlap=max(0,min(r,w)-max(x,u))*max(0,min(b,z)-max(y,v))
            if overlap>NMS*(area+(w-u)*(z-v)-overlap):break
        else:
            out.append(box)
    return out[:80]

class ScaleDetector(Detector):
    def predict(self,image,mode='rgb'):
        if '+' in mode:
            return nms_boxes([b for part in mode.split('+') for b in self.predict(image,part)])
        if mode in ('rgb','stretch','detail'):
            return super().predict(image,mode)
        prefix,spec=mode.split('_')
        img=process_rgb(image,prefix)
        w,h=SIZES[spec]
        if w==h==640:return super().predict(image,prefix)
        l,t=(640-w)//2,(640-h)//2
        canvas=np.full((640,640,3),114,np.uint8)
        canvas[t:t+h,l:l+w]=cv2.resize(img,(w,h),interpolation=cv2.INTER_LINEAR)
        blob=np.ascontiguousarray(canvas.transpose(2,0,1)[None],np.float32)
        pred=self.session.run(None,{self.key:blob})[0][0]
        boxes=[]
        for conf,x,y,r,b in persons(pred):
            u,v=((x+r)*2.5-l),((y+b)*2.5-t)
            if not (0<=u<=w and 0<=v<=h):continue
            a1,a2=sorted((max(0,(x*5-l)*128/w),min(128,(r*5-l)*128/w)))
            b1,b2=sorted((max(0,(y*5-t)*128/h),min(128,(b*5-t)*128/h)))
            if a2-a1>=.2 and b2-b1>=.2:boxes.append([conf,*[round(vv,4) for vv in [a1,b1,a2,b2]]])
        return boxes

