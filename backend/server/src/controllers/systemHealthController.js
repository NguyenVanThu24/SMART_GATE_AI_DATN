const service = require('../services/systemHealthService');

exports.current = async (req, res) => {
  const health = await service.getHealth();

  res.set('Cache-Control', 'no-store');
  res.json(health);
};
