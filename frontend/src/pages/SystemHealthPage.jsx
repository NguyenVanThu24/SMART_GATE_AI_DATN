import { useEffect, useState } from 'react';
import {
  Activity, Server, Database, BrainCircuit,
  Video, Network, Cpu, CloudUpload, Send,
  RefreshCw
} from 'lucide-react';

import api from '../services/api';
import '../styles/system-health.css';

const SERVICES = [
  ['backend', 'Backend API', Server],
  ['database', 'MySQL Database', Database],
  ['ai', 'AI Engine', BrainCircuit],
  ['camera', 'Camera IP', Video],
  ['mqtt', 'MQTT Broker', Network],
  ['esp32', 'ESP32 Controller', Cpu],
  ['google_drive', 'Google Drive', CloudUpload],
  ['telegram', 'Telegram Alert', Send]
];

const STATUS = {
  online: 'Hoạt động',
  offline: 'Mất kết nối',
  degraded: 'Cần kiểm tra',
  unknown: 'Chưa xác định'
};

const QUEUE_LABELS = {
  not_required: 'Không yêu cầu',
  synced: 'Đã đồng bộ',
  sent: 'Đã gửi',
  pending: 'Đang chờ',
  syncing: 'Đang đồng bộ',
  sending: 'Đang gửi',
  processing: 'Đang xử lý',
  failed: 'Thất bại',
  error: 'Có lỗi',
  uncertain: 'Chưa rõ kết quả',
  retry: 'Chờ thử lại'
};

const GATE_LABELS = {
  unknown: 'Chưa xác định',
  WAITING: 'Đang chờ phương tiện',
  OPENING: 'Đang mở cổng',
  OPEN: 'Cổng đang mở',
  PASSING: 'Phương tiện đang đi qua',
  WAIT_CLEAR: 'Chờ phương tiện đi hết',
  CLOSING: 'Đang đóng cổng',
  HOLD: 'Tạm giữ an toàn',
  IDLE: 'Đang chờ'
};

const boolText = value =>
  value === true ? 'Đã bật' :
  value === false ? 'Đã tắt' : 'Chưa xác định';

function Metric({ title, value }) {
  const valid = Number.isFinite(value);

  return (
    <div className="sh-metric">
      <span>{title}</span>
      <strong>{valid ? `${value}%` : '--'}</strong>
      <div className="sh-progress">
        <div style={{
          width: `${valid
            ? Math.max(0, Math.min(100, value))
            : 0}%`
        }} />
      </div>
    </div>
  );
}

export default function SystemHealthPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    let timer;
    let controller;

    async function load() {
      controller = new AbortController();

      try {
        const response = await api.get('/system/health', {
          signal: controller.signal,
          timeout: 8000
        });

        if (!active) return;

        setData(response.data);
        setError('');
      } catch {
        if (!active) return;

        setData(null);
        setError('Không thể lấy trạng thái hệ thống.');
      } finally {
        if (active) {
          setLoading(false);
          timer = setTimeout(load, 5000);
        }
      }
    }

    setLoading(true);
    load();

    return () => {
      active = false;
      clearTimeout(timer);
      controller?.abort();
    };
  }, [refresh]);

  const services = data?.services || {};
  const resources = data?.resources || {};
  const gate = data?.gate || {};

  const load = resources.cpu?.load_average?.[0];

  return (
    <div className="sh-page">
      <header className="sh-header">
        <div>
          <h1><Activity /> Sức khỏe hệ thống</h1>
          <p>Giám sát kết nối và tài nguyên SMART GATE AI</p>
        </div>

        <button
          className="sh-refresh"
          disabled={loading}
          onClick={() => setRefresh(v => v + 1)}
        >
          <RefreshCw size={17} />
          Làm mới
        </button>
      </header>

      <div className="sh-updated">
        {loading ? 'Đang kiểm tra...' :
          data?.checked_at
            ? `Cập nhật: ${new Date(
                data.checked_at
              ).toLocaleString('vi-VN')}`
            : 'Chưa có dữ liệu'}
      </div>

      {error && (
        <div className="sh-error" role="alert">{error}</div>
      )}

      <div className="sh-grid">
        {SERVICES.map(([key, name, Icon]) => {
          const item = services[key] || {};
          const status = STATUS[item.status]
            ? item.status : 'unknown';

          return (
            <article className="sh-card" key={key}>
              <div className="sh-icon">
                <Icon size={23} />
              </div>

              <h3>{name}</h3>

              <div className={`sh-status ${status}`}>
                <span />
                {STATUS[status]}
              </div>

              {Number.isFinite(item.latency_ms) && (
                <small>Phản hồi: {item.latency_ms} ms</small>
              )}

              {item.connection_status && (
                <small>
                  Kết nối dịch vụ: {
                    STATUS[item.connection_status]
                    || 'Chưa xác định'
                  }
                </small>
              )}

              {item.queue && (
                <div className="sh-queue">
                  {Object.entries(item.queue).map(([k, v]) => (
                    <div key={k}>
                      <span>{QUEUE_LABELS[k] || k}</span>
                      <strong>{v}</strong>
                    </div>
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </div>

      <section className="sh-panel">
        <h2>Tài nguyên hệ thống</h2>

        <div className="sh-resources">
          <div className="sh-metric">
            <span>CPU Load (1 phút)</span>
            <strong>
              {Number.isFinite(load) ? load.toFixed(2) : '--'}
            </strong>
            <small>{resources.cpu?.cores ?? '--'} CPU logic</small>
          </div>

          <Metric
            title="RAM"
            value={resources.memory?.usage_percent}
          />

          <Metric
            title="Ổ đĩa"
            value={resources.disk?.usage_percent}
          />
        </div>

        <p className="sh-note">
          Số liệu thuộc môi trường Linux của backend,
          không phải toàn bộ máy Windows.
        </p>
      </section>

      <section className="sh-panel">
        <h2>Trạng thái điều khiển cổng</h2>

        <div className="sh-detail">
          <span>Chu trình AI</span>
          <strong>{GATE_LABELS[gate.state] || gate.state || 'Chưa xác định'}</strong>
        </div>

        <div className="sh-detail">
          <span>Chế độ tự động phía AI</span>
          <strong>{boolText(gate.auto_gate_enabled)}</strong>
        </div>

        <div className="sh-detail">
          <span>Phát hiện qua vạch</span>
          <strong>{boolText(gate.line_crossing_enabled)}</strong>
        </div>

        <div className="sh-detail">
          <span>Gửi sự kiện AI</span>
          <strong>{boolText(gate.ai_send_events)}</strong>
        </div>

        <div className="sh-detail">
          <span>Vị trí barrier thực tế</span>
          <strong>Chưa xác minh bằng cảm biến</strong>
        </div>
      </section>
    </div>
  );
}
