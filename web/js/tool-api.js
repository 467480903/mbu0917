import { mqttClient } from './mqtt-client.js';

const pending = new Map();
mqttClient.toolCallbacks.push(response => {
    const request = pending.get(response.time);
    if (!request) return;
    clearTimeout(request.timer);
    pending.delete(response.time);
    if (response.success) request.resolve(response);
    else request.reject(new Error(response.error || '工具服务执行失败'));
});

export function toolRequest(cmd, data = {}) {
    if (!mqttClient.connected) return Promise.reject(new Error('MQTT 未连接'));
    const time = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
            pending.delete(time);
            reject(new Error('工具服务响应超时；请检查服务状态，勿重复下发运动'));
        }, 30000);
        pending.set(time, { resolve, reject, timer });
        mqttClient.publishToTopic('/humanoid/tools/request', { ...data, cmd, time });
    });
}
