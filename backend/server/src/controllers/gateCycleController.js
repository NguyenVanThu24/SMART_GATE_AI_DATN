const evidenceLog = require('../services/evidenceLogService');
const detection = require('../services/detectionService');
const barrier = require('../services/barrierService');
const mqtt = require('../services/mqttService');
const GateCycleService = require('../services/gateCycleService');

const gateId = Number(process.env.MQTT_GATE_ID || 1);

const service = new GateCycleService({
  gateId,

  authorize: async (input, io) => {
    const row = await detection.process({
      gate_id: input.gate_id,
      plate: input.plate,
      confidence: input.confidence,
      event_id: input.event_id
    }, io, {
      authorizeOnly: true,
      reauthorize: true
    });

    console.log(
      '[GATE MYSQL SAVED]',
      row.id,
      row.plate_number,
      row.result
    );

    const saved = await evidenceLog.attachEvidence(
      row, input, io
    );

    // Evidence lookup must not replace the fresh decision.
    return {
      ...saved,
      result: row.result,
      reason: row.reason
    };
  },

  actuate: async (id, action, io) => {
    if (process.env.HARDWARE_MODE !== 'mqtt' ||
        Number(id) !== gateId) {
      throw new Error('MQTT hardware required');
    }

    if (!['open', 'close'].includes(action)) {
      throw new Error('Invalid barrier action');
    }

    const health = mqtt.getHealth(id);

    if (!health.connected || health.device !== 'online') {
      throw new Error('ESP32 unavailable');
    }

    console.log(`[GATE CYCLE MQTT] Gate ${id}: ${action}`);

    return barrier.set(id, action, 'auto', null, io);
  }
});

// Automatic control stays disarmed until supervised activation.

barrier.setManualGuard((id) => {
  if (Number(id) !== gateId) return;

  if (service.snapshot().busy) {
    throw Object.assign(
      new Error('Automatic cycle is busy'),
      { status: 409 }
    );
  }

  service.hold();

  console.log('[GATE] MANUAL CONTROL - AUTO DISARMED');
});

exports.process = async (req, res) => {


  const result = await service.process(
    req.body, req.app.get('io')
  );

  res.json({
    ...result,
    mode: 'mqtt',
    hardware_executed: result.success === true,
    authorization_simulated: false
  });
};

exports.status = async (req, res) => {
  res.json({
    ...service.snapshot(),
    mode: 'mqtt',
    hardware_enabled: process.env.HARDWARE_MODE === 'mqtt',
    authorization_simulated: false,
    mqtt: mqtt.getHealth(gateId)
  });
};
