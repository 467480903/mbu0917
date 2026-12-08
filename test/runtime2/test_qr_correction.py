"""二维码纠正协议回归测试；假 MQTT，不连接机器人。"""
import importlib.util,json,sys,unittest
from pathlib import Path
from types import SimpleNamespace
source=Path(__file__).resolve().parents[2]/'1208/patch/runtime2/minth.py'
if not source.exists(): source=Path(__file__).resolve().parents[2]/'runtime2/minth.py'
spec=importlib.util.spec_from_file_location('qr_runtime',source); module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
G2=module.G2
TARGET={'position':[.4,-.3,.8],'orientation':[0,0,0,1],'xyz_mm':[400,-300,800],'rxyz_deg':[0,0,0]}
class MQTT:
    def __init__(self,side='right',error=None,missing=False):self.sent=[];self.subscribed=[];self.side=side;self.error=error;self.missing=missing
    def connect(self,*args): pass
    def loop_start(self):self.on_connect(self,None,None,0)
    def loop_stop(self):pass
    def disconnect(self):pass
    def subscribe(self,topic,**kw): self.subscribed.append(topic)
    def emit(self,r,retain=False):self.on_message(self,None,SimpleNamespace(topic=G2.VISION_RESPONSE,payload=json.dumps(r).encode(),retain=retain))
    def publish(self,topic,text,**kw):
        p=json.loads(text);self.sent.append((topic,p));assert topic==G2.VISION_REQUEST
        r={'cmd':p['cmd'],'time':p['time'],'success':True}
        self.emit({**r,'time':'wrong','success':False})
        self.emit({**r,'success':False},retain=True)
        if p['cmd']=='list': r['items']=[] if self.missing else [{'name':'方案A','side':self.side}]
        elif p['cmd']=='test':
            assert p['side']==self.side
            r.update(target=TARGET,quality={'pair_mm':1,'pair_deg':.2})
            if self.error:r.update(success=False,error=self.error,diagnostic={'frames':[{'rgb_image':'large-data'}]})
        else: raise AssertionError('Unexpected/motion command')
        self.emit(r);return SimpleNamespace(rc=0)
class Tests(unittest.TestCase):
    def test_both_sides(self):
        for side in ('left','right'):
            broker=MQTT(side);robot=G2(mqtt_client=broker)
            try:
                result=robot.二维码纠正(模式='2图5采',方案='方案A')
                self.assertEqual(result['position'],TARGET['position']);self.assertEqual(result['side'],side)
                self.assertEqual(result['frame'],'base_link');self.assertNotIn('token',result)
                self.assertIn(G2.VISION_RESPONSE,broker.subscribed)
                self.assertEqual([p['cmd'] for _,p in broker.sent],['list','test'])
            finally:robot.close()
    def test_invalid_inputs(self):
        b=MQTT();r=G2(mqtt_client=b)
        try:
            for args in ({'模式':'unknown','方案':'方案A'},{'方案':''},{'方案':None}):
                with self.assertRaises(ValueError):r.二维码纠正(**args)
            self.assertEqual(b.sent,[])
        finally:r.close()
    def test_missing_scheme(self):
        b=MQTT(missing=True);r=G2(mqtt_client=b)
        try:
            with self.assertRaises(module.G2Error):r.二维码纠正(方案='方案A')
            self.assertEqual(len(b.sent),1)
        finally:r.close()
    def test_failed_detection(self):
        b=MQTT(error='头部或腰腿角度改变');r=G2(mqtt_client=b)
        try:
            with self.assertRaises(module.G2Error) as caught:r.二维码纠正(方案='方案A')
            self.assertIn('头部或腰腿',str(caught.exception));self.assertNotIn('large-data',str(caught.exception))
            self.assertIn('diagnostic',caught.exception.details)
        finally:r.close()
if __name__=='__main__':unittest.main()
