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
        status: data.ai_processing_fresh === true
          ? 'online'
          : data.ai_processing_fresh === false
            ? 'degraded'
            : 'unknown',
        processing_fresh: data.ai_processing_fresh ?? null,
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


async function checkDeliveryQueues() {
  try {
    const [rows] = await db.query({
      sql: `
        SELECT
          drive_sync_status AS drive_status,
          telegram_status AS telegram_status,
          COUNT(*) AS total
        FROM access_logs
        GROUP BY drive_sync_status, telegram_status
      `,
      timeout: 3000
    });

    const drive = {};
    const telegram = {};

    for (const row of rows) {
      const count = Number(row.total);

      if (row.drive_status) {
        drive[row.drive_status] =
          (drive[row.drive_status] || 0) + count;
      }

      if (row.telegram_status) {
        telegram[row.telegram_status] =
          (telegram[row.telegram_status] || 0) + count;
      }
    }

    function summarize(queue) {
      const errors =
        (queue.failed || 0) +
        (queue.error || 0) +
        (queue.uncertain || 0);

      return {
        status: errors > 0 ? 'degraded' : 'unknown',
        queue,
        scope: 'historical_delivery_records'
      };
    }

    return {
      google_drive: summarize(drive),
      telegram: summarize(telegram)
    };
  } catch {
    return {
      google_drive: { status: 'unknown' },
      telegram: { status: 'unknown' }
    };
  }
}


const externalCache = {
  expiresAt: 0,
  data: null,
  pending: null
};

async function checkExternalConnections() {
  if (externalCache.data &&
      Date.now() < externalCache.expiresAt) {
    return externalCache.data;
  }

  if (externalCache.pending) {
    return externalCache.pending;
  }

  externalCache.pending = (async () => {
    const [drive, telegram] = await Promise.all([
      (async () => {
        try {
          const service = require('./googleDriveService');
          const result = await service.checkConnection();

          return result?.connected === true
            ? 'online' : 'degraded';
        } catch {
          return 'degraded';
        }
      })(),

      (async () => {
        try {
          const token = (await fs.readFile(
            '/run/secrets/telegram/bot_token', 'utf8'
          )).trim();

          const response = await fetch(
            `https://api.telegram.org/bot${token}/getMe`,
            { signal: AbortSignal.timeout(5000) }
          );

          const data = await response.json();

          return response.ok && data.ok
            ? 'online' : 'degraded';
        } catch {
          return 'degraded';
        }
      })()
    ]);

    externalCache.data = {
      google_drive: drive,
      telegram
    };

    externalCache.expiresAt = Date.now() + 60000;

    return externalCache.data;
  })().finally(() => {
    externalCache.pending = null;
  });

  return externalCache.pending;
}

function externalHealth(history, connection) {
  return {
    ...history,
    connection_status: connection || 'unknown',
    status: history.status === 'degraded'
      ? 'degraded'
      : connection || 'unknown'
  };
}

exports.getHealth = async () => {
  const [database, aiHealth, resources, delivery] =
    await Promise.all([
      checkDatabase(),
      checkAI(),
      checkResources(),
      checkDeliveryQueues()
    ]);

  const mqttHealth = checkMQTT();

  // Refresh in background without blocking the health API.
  checkExternalConnections().catch(() => {});

  const external = externalCache.data || {};


  return {
    checked_at: new Date().toISOString(),
    services: {
      backend: { status: 'online' },
      database,
      ai: aiHealth.ai,
      camera: aiHealth.camera,
      mqtt: mqttHealth.broker,
      esp32: mqttHealth.esp32,
      google_drive: externalHealth(
        delivery.google_drive, external.google_drive
      ),
      telegram: externalHealth(
        delivery.telegram, external.telegram
      )
    },
    gate: aiHealth.gate,
    resources
  };
};
