const db = require('../config/db');

exports.current = async (req, res) => {
  res.set('Cache-Control', 'no-store');

  let ai;

  try {
    const response = await fetch(
      'http://smartgate_ai:5000/health',
      { signal: AbortSignal.timeout(4000) }
    );

    if (!response.ok) {
      throw new Error('AI service unavailable');
    }

    ai = await response.json();

    if (!ai || typeof ai !== 'object' || Array.isArray(ai)) {
      throw new Error('Invalid AI response');
    }
  } catch {
    return res.json({
      ai_available: false,
      camera_connected: false,
      recognition: null
    });
  }

  const detections = (ai.detections || [])
    .filter(d => d.verified === true)
    .sort((a, b) => b.ocr_score - a.ocr_score);

  const detection = detections[0];

  if (!ai.camera_connected || !detection) {
    return res.json({
      ai_available: true,
      camera_connected: ai.camera_connected === true,
      recognition: null
    });
  }

  const plate = detection.plate;
  const key = plate.toUpperCase()
    .replace(/[^A-Z0-9]/g, '');

  const gateId = Number(process.env.MQTT_GATE_ID || 1);

  const [[gate]] = await db.query(
    'SELECT id, name FROM gates WHERE id = ?',
    [gateId]
  );

  const [vehicles] = await db.query(`
    SELECT
      v.vehicle_type,
      v.is_allowed,
      e.full_name AS owner,
      (
        (v.valid_from IS NULL OR v.valid_from <= CURDATE())
        AND
        (v.valid_to IS NULL OR v.valid_to >= CURDATE())
      ) AS in_range
    FROM vehicles v
    LEFT JOIN employees e ON e.id = v.employee_id
    WHERE REGEXP_REPLACE(
      UPPER(v.plate_number), '[^A-Z0-9]', ''
    ) = ?
    LIMIT 2
  `, [key]);

  const vehicle = vehicles.length === 1
    ? vehicles[0] : null;

  let result = 'unknown';
  let reason = 'Chưa xác định quyền truy cập';

  if (vehicle) {
    if (!Number(vehicle.is_allowed)) {
      result = 'denied';
      reason = 'Phương tiện không được cấp quyền';
    } else if (!Number(vehicle.in_range)) {
      result = 'denied';
      reason = 'Phương tiện hết hạn truy cập';
    } else {
      result = 'allowed';
      reason = 'Phương tiện đăng ký hợp lệ';
    }
  }

  const tracked = (ai.vehicles || []).find(v =>
    v.plate_verified === true &&
    v.plate_track_id === detection.track_id
  );

  res.json({
    ai_available: true,
    camera_connected: true,
    recognition: {
      plate_number: plate,
      owner: vehicle?.owner || null,
      vehicle_type: vehicle?.vehicle_type || null,
      confidence: Number(
        (detection.ocr_score * 100).toFixed(2)
      ),
      track_id: detection.track_id,
      vehicle_track_id: tracked?.track_id || null,
      gate_id: gateId,
      gate_name: gate?.name || null,
      observed_at: new Date().toISOString(),
      result,
      reason,
      gate_state: ai.gate_logic?.state || 'UNKNOWN'
    }
  });
};
