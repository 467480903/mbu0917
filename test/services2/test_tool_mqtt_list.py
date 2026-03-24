"""只读 MQTT 联调：需要 g2.py 已启动，不控制机器人。"""
import json, threading
import paho.mqtt.client as mqtt
done = threading.Event()
def connected(client, userdata, flags, reason, properties):
    client.subscribe('/humanoid/tools/response', qos=1)
def subscribed(client, userdata, mid, reason, properties):
    client.publish('/humanoid/tools/request', json.dumps({'cmd':'list','time':'tool-read-test'}))
def received(client, userdata, message):
    data = json.loads(message.payload)
    if data.get('time') == 'tool-read-test':
        print(json.dumps(data, ensure_ascii=False)); done.set()
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect, client.on_subscribe, client.on_message = connected, subscribed, received
client.connect('localhost', 1883); client.loop_start()
try:
    assert done.wait(10), '工具服务未响应'
finally:
    client.disconnect(); client.loop_stop()
