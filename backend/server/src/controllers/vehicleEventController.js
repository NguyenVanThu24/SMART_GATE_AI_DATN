const detection = require('../services/detectionService');
const evidence = require('../services/evidenceLogService');

exports.record = async (req, res) => {
  const input = req.body;

  if (!input || !input.event_id) {
    return res.status(400).json({
      message: 'Missing event_id'
    });
  }

  const io = req.app.get('io');

  const row = await detection.process({
    gate_id: input.gate_id,
    plate: input.plate,
    confidence: input.confidence,
    event_id: input.event_id
  }, io, { authorizeOnly: true });

  const saved = await evidence.attachEvidence(
    row, input, io
  );

  res.json(saved);
};
