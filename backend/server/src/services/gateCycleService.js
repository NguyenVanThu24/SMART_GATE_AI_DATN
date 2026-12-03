const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

const httpError = (message, status = 409) =>
  Object.assign(new Error(message), { status });

class GateCycleService {
  constructor({ authorize, actuate, gateId = 1 }) {
    if (typeof authorize !== 'function' ||
        typeof actuate !== 'function') {
      throw new Error('Missing service dependencies');
    }

    this.authorize = authorize;
    this.actuate = actuate;
    this.gateId = Number(gateId);

    this.active = null;
    this.busy = false;
    this.armed = false;
    this.completed = new Set();
  }

  // Chi dung sau khi da kiem tra trang thai cong.
  arm() {
    if (this.active || this.busy) {
      throw httpError('Gate has an active cycle');
    }

    this.armed = true;
  }

  snapshot() {
    return {
      gate_id: this.gateId,
      armed: this.armed,
      busy: this.busy,
      state: this.active?.state || 'IDLE',
      cycle_id: this.active?.cycle_id || null,
      plate: this.active?.plate || null
    };
  }

  hold() {
    this.armed = false;

    if (this.active) {
      this.active.state = 'HOLD';
    }
  }

  validate(input) {
    if (!input || Number(input.gate_id) !== this.gateId) {
      throw httpError('Invalid gate', 400);
    }

    if (typeof input.cycle_id !== 'string' ||
        !UUID_PATTERN.test(input.cycle_id)) {
      throw httpError('Invalid cycle_id', 400);
    }

    if (!['open', 'close'].includes(input.action)) {
      throw httpError('Invalid action', 400);
    }

    return input.cycle_id.toLowerCase();
  }

  async process(input, io) {
    const cycleId = this.validate(input);

    if (!this.armed) {
      throw httpError('Gate is not armed');
    }

    if (this.busy) {
      throw httpError('Gate is busy');
    }

    if (this.completed.has(cycleId)) {
      throw httpError('Cycle already completed');
    }

    this.busy = true;

    try {
      if (input.action === 'open') {
        return await this.open(input, cycleId, io);
      }

      return await this.close(input, cycleId, io);
    } finally {
      this.busy = false;
    }
  }

  async open(input, cycleId, io) {
    if (this.active) {
      throw httpError('Another cycle is active');
    }

    if (typeof input.plate !== 'string' ||
        !/^[A-Z0-9]{7,10}$/.test(
          input.plate.toUpperCase().replace(/[^A-Z0-9]/g, '')
        )) {
      throw httpError('Invalid plate', 400);
    }

    if (typeof input.confidence !== 'number' ||
        !Number.isFinite(input.confidence) ||
        input.confidence < 0 ||
        input.confidence > 100) {
      throw httpError('Invalid confidence', 400);
    }

    this.active = {
      cycle_id: cycleId,
      plate: input.plate,
      state: 'AUTHORIZING'
    };

    try {
      const row = await this.authorize({
        ...input,
        event_id: cycleId
      }, io);

      if (!row ||
          String(row.event_id).toLowerCase() !== cycleId ||
          Number(row.gate_id) !== this.gateId) {
        throw new Error('Invalid authorization response');
      }

      if (!this.armed ||
          this.active.state !== 'AUTHORIZING') {
        throw new Error('Cycle interrupted');
      }

      if (row.result !== 'allowed') {
        const result = row.result;

        this.remember(cycleId);
        this.active = null;

        return {
          success: false,
          cycle_id: cycleId,
          result,
          state: 'IDLE'
        };
      }

      this.active.state = 'OPENING';

      const status = await this.actuate(
        this.gateId, 'open', io
      );

      if (status !== 'open' ||
          !this.armed ||
          this.active.state !== 'OPENING') {
        throw new Error('Open not confirmed');
      }

      this.active.state = 'OPEN';

      return {
        success: true,
        cycle_id: cycleId,
        result: 'allowed',
        state: 'OPEN'
      };

    } catch (error) {
      this.hold();
      throw error;
    }
  }

  async close(input, cycleId, io) {
    if (!this.active ||
        this.active.cycle_id !== cycleId ||
        this.active.state !== 'OPEN') {
      throw httpError('No matching open cycle');
    }

    this.active.state = 'CLOSING';

    try {
      const status = await this.actuate(
        this.gateId, 'close', io
      );

      if (status !== 'closed' ||
          !this.armed ||
          this.active.state !== 'CLOSING') {
        throw new Error('Close not confirmed');
      }

      this.remember(cycleId);
      this.active = null;

      return {
        success: true,
        cycle_id: cycleId,
        state: 'COMPLETED'
      };

    } catch (error) {
      this.hold();
      throw error;
    }
  }

  remember(cycleId) {
    this.completed.add(cycleId);

    // Gioi han bo nho trong che do thu nghiem.
    if (this.completed.size > 10000) {
      this.completed.delete(
        this.completed.values().next().value
      );
    }
  }
}

module.exports = GateCycleService;
