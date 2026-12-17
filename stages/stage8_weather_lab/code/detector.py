"""Person-only occupancy detector. One scoring rule for every comparison arm."""
from pathlib import Path
import os, sys, math, time, threading
import numpy as np
import cv2
import onnxruntime as ort
from engine import filehash,ASSETS,check_img
cv2.setNumThreads(1)
WEIGHT_SHA='c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063'
FLOOR=.01
NMS=.50
DETECTOR='OpenCV Zoo YOLOX-S 2022nov'
def persons(det):
    # Confidence and winning class per anchor, as in the OpenCV Zoo adapter.
    # The highest person score survives class-wise NMS.
    det=np.asarray(det)
    scores=det[:,4]*det[:,5]
    ix=np.flatnonzero(scores>=FLOOR)
    if len(ix)==0:return []
    keep=ix[det[ix,5:].argmax(axis=1)==0]
    if len(keep)==0:return []
    ix=keep[np.argsort(-scores[keep],kind='stable')]
    starts=np.array([0,6400,8000],dtype=np.int32)
    level=np.searchsorted(starts,ix,side='right')-1
    stride=(8<<level).astype(np.float32)
    cells=(640/stride).astype(np.int32)
    loc=ix-starts[level]
    center=(det[ix,:2]+np.column_stack([loc%cells,loc//cells]).astype(np.float32))*stride[:,None]
    wh=np.exp(det[ix,2:4])*stride[:,None]
    a=np.column_stack([center-wh*.5,center+wh*.5])/5.0
    if not np.isfinite(a).all():raise ValueError('检测框包含无效数值')
    areas=np.prod(np.maximum(0,a[:,2:]-a[:,:2]),axis=1)
    alive=np.arange(len(a));out=[]
    while len(alive)>0 and len(out)<80:
        k=alive[0];j=alive[1:]
        xy=np.clip(a[k],0,128)
        if xy[2]>xy[0] and xy[3]>xy[1]:
            out.append([float(scores[ix[k]]),*[round(float(x),4) for x in xy]])
        inter=np.prod(np.maximum(0,np.minimum(a[j,2:],a[k,2:])-np.maximum(a[j,:2],a[k,:2])),axis=1)
        alive=j[inter/(areas[j]+areas[k]-inter+1e-8)<=NMS]
    return out

def process_rgb(img,mode):
    check_img(img)
    if mode=='rgb':return img
    if mode=='stretch':
        # Identical, fixed per-image global affine transformation on all channels.
        y=cv2.cvtColor(img,cv2.COLOR_RGB2GRAY)
        lo,hi=np.percentile(y,[1,99])
        mid=(hi+lo)/2.
        g=min(2.,230./max(1.,hi-lo))
        return np.uint8(np.clip((img.astype(np.float32)-mid)*g+127.5,0,255)+0.5)
    if mode=='detail':
        z=img.astype(np.float32)
        return np.uint8(np.clip(z+0.65*(z-cv2.GaussianBlur(z,(5,5),1.05)),0,255)+0.5)
    raise ValueError(mode)
class Detector:
    def __init__(self,threads=2):
        model=ASSETS/'yolox.onnx'
        if filehash(model)!=WEIGHT_SHA:raise RuntimeError('YOLOX 权重缺失或校验失败')
        o=ort.SessionOptions()
        o.intra_op_num_threads=max(1,min(6,threads))
        o.inter_op_num_threads=1
        o.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
        o.add_session_config_entry('session.intra_op.allow_spinning','0')
        o.add_session_config_entry('session.inter_op.allow_spinning','0')
        self.session=ort.InferenceSession(str(model),sess_options=o,providers=['CPUExecutionProvider'])
        obj=self.session.get_inputs()[0]
        if obj.shape!=[1,3,640,640] or self.session.get_outputs()[0].shape!=[1,8400,85]:
            raise RuntimeError('权重尺寸不一致')
        self.key=obj.name
    def predict(self,image,mode='rgb'):
        img=process_rgb(image,mode)
        # The source is already RGB. Match the Zoo demo's 0–255 float32 input.
        big=cv2.resize(img,(640,640),interpolation=cv2.INTER_LINEAR)
        blob=np.ascontiguousarray(big.transpose(2,0,1)[None],np.float32)
        pred=self.session.run(None,{self.key:blob})[0][0]
        return persons(pred)
def score(boxes):
    return float(boxes[0][0]) if boxes else 0.0

