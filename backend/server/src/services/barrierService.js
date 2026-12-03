const db = require('../config/db');
const mqttService = require('./mqttService');

const busy = new Set();

let manualGuard = null;

exports.setManualGuard = (guard) => {
  manualGuard = guard;
};

function isPhysicalGate(gateId) {
  return process.env.HARDWARE_MODE === 'mqtt' &&
    Number(gateId) === Number(process.env.MQTT_GATE_ID || 1);
}

async function sendToHardware(gate, action) {
  if (isPhysicalGate(gate.id)) {
    await mqttService.sendCommand(gate.id, action);
  } else {
    throw new Error('Gate hardware is not configured');
  }
}

exports.set = async (gateId, action, mode, accountId, io) => {
  gateId = Number(gateId);

  if (!['open', 'close'].includes(action)) {
    throw Object.assign(
      new Error('Lenh barie khong hop le'),
      { status: 400 }
    );
  }

  if (busy.has(gateId)) {
    throw Object.assign(
      new Error('Cong dang xu ly lenh khac'),
      { status: 409 }
    );
  }

  if (mode === 'manual' && manualGuard) {
    manualGuard(gateId);
  }

  busy.add(gateId);

  try {
    const [[gate]] = await db.query(
      'SELECT * FROM gates WHERE id=?',
      [gateId]
    );

    if (!gate || !gate.is_active) {
      throw Object.assign(
        new Error('Cong khong ton tai hoac da tat'),
        { status: 404 }
      );
    }


    let status = action === 'open' ? 'open' : 'closed';
    let eventAction = action;

    try {
      await sendToHardware(gate, action);
    } catch (error) {
      status = 'error';
      eventAction = 'error';

      console.error(
        '[BARRIER] HARDWARE ERROR:',
        error.message
      );
    }

    await db.query(
      'UPDATE gates SET barrier_status=? WHERE id=?',
      [status, gateId]
    );

    await db.query(
      `INSERT INTO barrier_events
       (gate_id,action,triggered_by,account_id)
       VALUES (?,?,?,?)`,
      [gateId, eventAction, mode, accountId || null]
    );

    if (io) {
      io.emit('barrier:status', {
        gate_id: gateId,
        status
      });
    }

    return status;

  } finally {
    busy.delete(gateId);
  }
};
