const r = require('express').Router();
const { auth, role, aiKey } = require('../middlewares/auth');
const { wrap } = require('../middlewares/error');
const crud = require('../controllers/crudController');
const R = require('../models/resources');
const P = require('../middlewares/accountProtection');
const A = require('../controllers/authController');
const G = require('../controllers/gateController');
const GC = require('../controllers/gateCycleController');

r.post('/auth/login', wrap(A.login));
const VE = require('../controllers/vehicleEventController');
r.post('/ai/vehicle-event', aiKey, wrap(VE.record));

r.post('/ai/gate-cycle', aiKey, wrap(GC.process));
r.get('/ai/gate-cycle/status', aiKey, wrap(GC.status));
r.post('/ai/detect', aiKey, wrap(G.detect)); // Python AI gọi vào đây

const E = require('../controllers/evidenceController');
const Camera = require('../controllers/cameraController');

r.get('/camera/stream', wrap(Camera.stream));

r.use(auth);

const SystemHealth = require(
  '../controllers/systemHealthController'
);

r.get(
  '/system/health',
  role('admin', 'manager'),
  wrap(SystemHealth.current)
);


const Recognition = require(
  '../controllers/recognitionController'
);

r.get('/camera/recognition', wrap(Recognition.current));

r.post('/camera/ticket', Camera.ticket);
r.get('/auth/me', (req, res) => res.json(req.user));

const mount = (path, cfg, writeRoles) => {
  const c = crud(cfg), w = role(...writeRoles);
  r.get(path, wrap(c.list)); r.post(path, w, wrap(c.create));
  r.put(`${path}/:id`, w, wrap(c.update)); r.delete(`${path}/:id`, w, wrap(c.remove));
};
mount('/vehicles', R.vehicles, ['admin', 'manager']);
mount('/employees', R.employees, ['admin', 'manager']);
r.use('/visitors', P.protectVisitor);
mount('/visitors', R.visitors, ['admin', 'manager', 'guard']);
mount('/departments', R.departments, ['admin']);
r.use('/accounts', role('admin'));
const accounts = crud(R.accounts);
r.get('/accounts', wrap(accounts.list));
r.post('/accounts', P.protectAccount, wrap(accounts.create));
r.put('/accounts/:id', P.protectAccount, wrap(accounts.update));
r.delete('/accounts/:id', P.protectAccount, wrap(accounts.remove));

r.get('/dashboard', wrap(G.dashboard));
r.get('/history', wrap(G.history));
r.get('/history/:id/evidence/:type', wrap(E.getImage));
r.put('/history/:id/resolve', role('admin', 'manager'), wrap(G.resolve));
r.get('/gates', wrap(G.list));
r.post('/gates/:id/barrier', role('admin', 'manager'), wrap(G.barrier));

module.exports = r;
