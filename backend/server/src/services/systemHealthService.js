const os = require('os');
const fs = require('fs/promises');
const db = require('../config/db');
const mqtt = require('./mqttService');

const AI_HEALTH_URL = 'http://smartgate_ai:5000/health';

async function checkDatabase() {
  const start = Date.now();

  try {
    await db.query({
      sql: 'SELECT 1 AS ok',
      timeout: 3000
    });

    return {
      status: 'online',
      latency_ms: Date.now() - start
    };
  } catch {
    return { status: 'offline' };
  }
}

async function checkAI() {
  const start = Date.now();

  try {
    const response = await fetch(AI_HEALTH_URL, {
      signal: AbortSignal.timeout(4000)
    });

    if (!response.ok) {
      throw new Error('AI unavailable');
    }

    const data = await response.json();

    return {
      ai: {
        status: 'online',
        latency_ms: Date.now() - start
      },
      camera: {
        status: data.camera_connected === true
          ? 'online'
          : data.camera_connected === false
            ? 'offline'
            : 'unknown'
      },
      gate: {
        state: data.gate_logic?.state || 'unknown',
        line_crossing_enabled:
          data.line_crossing_enabled ?? null,
        auto_gate_enabled:
          data.auto_gate_enabled ?? null,
        ai_send_events:
          data.ai_send_events ?? null
      }
    };
  } catch {
    return {
      ai: { status: 'offline' },
      camera: { status: 'unknown' },
      gate: { state: 'unknown' }
    };
  }
}

function checkMQTT() {
  try {
    const gateId = Number(process.env.MQTT_GATE_ID || 1);
    const health = mqtt.getHealth(gateId);

    return {
      broker: {
        status: health.connected ? 'online' : 'offline'
      },
      esp32: {
        status: health.connected
          ? health.device || 'unknown'
          : 'unknown'
      }
    };
  } catch {
    return {
      broker: { status: 'unknown' },
      esp32: { status: 'unknown' }
    };
  }
}

async function checkResources() {
  const total = os.totalmem();
  const free = os.freemem();

  let disk = null;

  try {
    const stat = await fs.statfs('/');

    if (stat.blocks > 0) {
      disk = {
        total_bytes: stat.blocks * stat.bsize,
        available_bytes: stat.bavail * stat.bsize,
        usage_percent: Math.round(
          (1 - stat.bfree / stat.blocks) * 100
        )
      };
    }
  } catch {
    // Disk information unavailable.
  }

  return {
    scope: 'backend_linux_environment',
    cpu: {
      cores: os.cpus().length,
      load_average: os.loadavg()
    },
    memory: {
      total_bytes: total,
      free_bytes: free,
      usage_percent: Math.round(
        (1 - free / total) * 100
      )
    },
    disk,
    uptime_seconds: Math.floor(process.uptime())
  };
}

exports.getHealth = async () => {
  const [database, aiHealth, resources] =
    await Promise.all([
      checkDatabase(),
      checkAI(),
      checkResources()
    ]);

  const mqttHealth = checkMQTT();

  return {
    checked_at: new Date().toISOString(),
    services: {
      backend: { status: 'online' },
      database,
      ai: aiHealth.ai,
      camera: aiHealth.camera,
      mqtt: mqttHealth.broker,
      esp32: mqttHealth.esp32,
      google_drive: { status: 'unknown' },
      telegram: { status: 'unknown' }
    },
    gate: aiHealth.gate,
    resources
  };
};
