"""真机只读采样检查；不保存、不执行运动。"""
import json,queue,time,uuid
import paho.mqtt.client as mqtt
inbox=queue.Queue();client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_message=lambda c,u,m: inbox.put(json.loads(m.payload)) if not m.retain else None
client.connect('localhost',1883);client.subscribe('/humanoid/vision/calibration/response',qos=1);client.loop_start();time.sleep(.3)
def request(cmd,**values):
    token=uuid.uuid4().hex;client.publish('/humanoid/vision/calibration/request',json.dumps({'cmd':cmd,'side':'right','time':token,**values}),qos=1)
    deadline=time.monotonic()+40
    while time.monotonic()<deadline:
        result=inbox.get(timeout=40)
        if result.get('time')==token:
            print(json.dumps(result,ensure_ascii=False),flush=True)
            assert result['success'],result
            return result
try:
    request('list');result=request('start');request('sample',session=result['session'],index=0)
finally:
    client.disconnect();client.loop_stop()
