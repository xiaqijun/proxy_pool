import { useEffect, useRef, useState } from "react";
import { api } from "../api";

function formatBytes(value) {
  const number = Number(value || 0);
  if (number >= 1024 * 1024) return `${(number / 1024 / 1024).toFixed(1)} MB`;
  if (number >= 1024) return `${(number / 1024).toFixed(0)} KB`;
  return `${number} B`;
}

function parseHopText(text) {
  const raw = String(text || "").trim();
  if (!raw) return [];
  return raw.split(",").map((item) => {
    const value = item.trim();
    return value === "" || value === "-" ? null : value;
  });
}

function formatHopText(items) {
  if (!Array.isArray(items) || items.length === 0) return "";
  return items.map((item) => item || "-").join(",");
}

export default function ConfigPanel({
  config,
  strategy,
  onStrategy,
  busy,
  onConfigSaved,
  notify,
}) {
  const [selected, setSelected] = useState("");
  const [airportForm, setAirportForm] = useState({
    enabled: false,
    subscription_url: "",
    max_nodes: 20,
  });
  const [chainForm, setChainForm] = useState({
    enabled: false,
    max: 2,
    random: true,
    prefer_airport: true,
    hop_strategies: "",
    hop_sources: "",
  });
  const [saving, setSaving] = useState("");
  const configSignature = useRef("");

  useEffect(() => {
    setSelected(strategy?.effective || "");
  }, [strategy?.effective]);

  // 仅当后端配置内容变化时才回填表单，避免 SSE 刷新覆盖正在编辑的内容
  useEffect(() => {
    const signature = JSON.stringify(config || {});
    if (signature === configSignature.current) return;
    configSignature.current = signature;

    const airport = config?.airport || {};
    setAirportForm({
      enabled: !!airport.enabled,
      subscription_url: airport.subscription_url || "",
      max_nodes: airport.max_nodes ?? 20,
    });
    const chain = config?.chain || {};
    setChainForm({
      enabled: !!chain.enabled,
      max: chain.max ?? 2,
      random: chain.random !== false,
      prefer_airport: chain.prefer_airport !== false,
      hop_strategies: formatHopText(chain.hop_strategies),
      hop_sources: formatHopText(chain.hop_sources),
    });
  }, [config]);

  const gateway = config?.gateway || {};
  const waf = config?.waf || {};
  const monitor = config?.monitor || {};
  const chain = config?.chain || {};
  const supported = strategy?.supported || [];
  const runtimeOverrides = config?.runtime_overrides || [];

  const saveConfig = async (section, payload, message) => {
    setSaving(section);
    try {
      const result = await api.saveConfig(payload);
      onConfigSaved?.(result.config);
      notify?.(message);
    } catch (err) {
      notify?.(err.message || "配置保存失败");
    } finally {
      setSaving("");
    }
  };

  const handleSaveAirport = () =>
    saveConfig(
      "airport",
      {
        airport: {
          enabled: airportForm.enabled,
          subscription_url: (airportForm.subscription_url || "").trim(),
          max_nodes: Number(airportForm.max_nodes) || 1,
        },
      },
      "机场配置已保存，调度器将在下一轮采集（≤5 分钟）按新配置生效"
    );

  const handleSaveChain = () =>
    saveConfig(
      "chain",
      {
        chain: {
          enabled: chainForm.enabled,
          max: Number(chainForm.max) || 2,
          random: chainForm.random,
          prefer_airport: chainForm.prefer_airport,
          hop_strategies: parseHopText(chainForm.hop_strategies),
          hop_sources: parseHopText(chainForm.hop_sources),
        },
      },
      "链路配置已保存，网关将在约 2 秒内热生效"
    );

  const handleResetConfig = async () => {
    if (!window.confirm("确定清除前端保存的运行时配置覆盖，恢复 setting.py 默认值吗？")) {
      return;
    }
    setSaving("reset");
    try {
      const result = await api.resetConfig();
      onConfigSaved?.(result.config);
      notify?.("已恢复配置默认（运行时覆盖已清除）");
    } catch (err) {
      notify?.(err.message || "恢复默认失败");
    } finally {
      setSaving("");
    }
  };

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>策略与配置</h2>
          <span className="panel-sub">运行时策略覆盖会同步到 API 和网关</span>
        </div>
      </div>

      <div className="strategy-box">
        <div className="strategy-current">
          <span className="muted small">当前生效</span>
          <strong>{strategy?.effective || "-"}</strong>
          <span className="muted small">
            配置默认：{strategy?.config_default || "-"}
            {strategy?.override ? " · 已覆盖" : ""}
          </span>
        </div>
        <div className="strategy-controls">
          <select value={selected} onChange={(event) => setSelected(event.target.value)}>
            {supported.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name} · {item.description}
              </option>
            ))}
          </select>
          <button
            className="btn primary"
            disabled={!selected || busy || selected === strategy?.effective}
            onClick={() => onStrategy(selected)}
          >
            应用
          </button>
          <button
            className="btn"
            disabled={!strategy?.override || busy}
            onClick={() => onStrategy(null)}
          >
            恢复默认
          </button>
        </div>
      </div>

      <div className="runtime-config">
        <div className="config-form-card">
          <div className="config-form-head">
            <h3>机场节点</h3>
            <label className="config-check">
              <input
                type="checkbox"
                checked={airportForm.enabled}
                onChange={(event) =>
                  setAirportForm((form) => ({ ...form, enabled: event.target.checked }))
                }
              />
              启用机场节点
            </label>
          </div>
          <label className="config-field">
            <span>订阅地址</span>
            <input
              type="text"
              className="config-input"
              value={airportForm.subscription_url}
              placeholder="https://你的机场域名/api/v1/client/subscribe?token=..."
              spellCheck="false"
              onChange={(event) =>
                setAirportForm((form) => ({ ...form, subscription_url: event.target.value }))
              }
            />
          </label>
          <label className="config-field narrow">
            <span>最大节点数（1~200）</span>
            <input
              type="number"
              min="1"
              max="200"
              className="config-input"
              value={airportForm.max_nodes}
              onChange={(event) =>
                setAirportForm((form) => ({ ...form, max_nodes: event.target.value }))
              }
            />
          </label>
          <div className="config-form-foot">
            <button
              className="btn primary"
              disabled={saving !== ""}
              onClick={handleSaveAirport}
            >
              {saving === "airport" ? "保存中..." : "保存机场配置"}
            </button>
            <span className="muted small">
              保存后调度器在下一轮采集（≤5 分钟）按新配置启动 sing-box；订阅地址包含令牌，请勿泄露
            </span>
          </div>
        </div>

        <div className="config-form-card">
          <div className="config-form-head">
            <h3>多级代理链</h3>
            <label className="config-check">
              <input
                type="checkbox"
                checked={chainForm.enabled}
                onChange={(event) =>
                  setChainForm((form) => ({ ...form, enabled: event.target.checked }))
                }
              />
              启用多级代理
            </label>
          </div>
          <div className="config-inline-row">
            <label className="config-check">
              <input
                type="checkbox"
                checked={chainForm.random}
                onChange={(event) =>
                  setChainForm((form) => ({ ...form, random: event.target.checked }))
                }
              />
              随机级数（2~最大级数）
            </label>
            <label className="config-check">
              <input
                type="checkbox"
                checked={chainForm.prefer_airport}
                onChange={(event) =>
                  setChainForm((form) => ({ ...form, prefer_airport: event.target.checked }))
                }
              />
              第一级优先机场节点
            </label>
            <label className="config-field narrow inline">
              <span>最大级数</span>
              <input
                type="number"
                min="1"
                max="10"
                className="config-input"
                value={chainForm.max}
                onChange={(event) =>
                  setChainForm((form) => ({ ...form, max: event.target.value }))
                }
              />
            </label>
          </div>
          <label className="config-field">
            <span>逐级策略（逗号分隔，- 表示跟随请求策略）</span>
            <input
              type="text"
              className="config-input"
              value={chainForm.hop_strategies}
              placeholder="round_robin,random"
              spellCheck="false"
              onChange={(event) =>
                setChainForm((form) => ({ ...form, hop_strategies: event.target.value }))
              }
            />
          </label>
          <label className="config-field">
            <span>逐级来源（逗号分隔，如 airport；- 表示不限来源）</span>
            <input
              type="text"
              className="config-input"
              value={chainForm.hop_sources}
              placeholder="airport,"
              spellCheck="false"
              onChange={(event) =>
                setChainForm((form) => ({ ...form, hop_sources: event.target.value }))
              }
            />
          </label>
          <div className="config-form-foot">
            <button
              className="btn primary"
              disabled={saving !== ""}
              onClick={handleSaveChain}
            >
              {saving === "chain" ? "保存中..." : "保存链路配置"}
            </button>
            <span className="muted small">
              保存后网关约 2 秒内热生效，无需重启（逐级策略可选 random / round_robin / weighted）
            </span>
          </div>
        </div>
      </div>

      {runtimeOverrides.length > 0 ? (
        <div className="runtime-reset">
          <span className="muted small">
            当前有 {runtimeOverrides.length} 项运行时配置覆盖（已覆盖 setting.py 默认值）
          </span>
          <button
            className="btn tiny"
            disabled={saving !== ""}
            onClick={handleResetConfig}
          >
            {saving === "reset" ? "恢复中..." : "恢复配置默认"}
          </button>
        </div>
      ) : null}

      <div className="config-grid">
        <div>
          <span>版本</span>
          <strong>{config?.version || "-"}</strong>
        </div>
        <div>
          <span>网关地址</span>
          <strong className="mono">{gateway.address || "-"}</strong>
        </div>
        <div>
          <span>网关重试</span>
          <strong>{gateway.retry ?? "-"} 次</strong>
        </div>
        <div>
          <span>连接超时</span>
          <strong>{gateway.connect_timeout ?? "-"} s</strong>
        </div>
        <div>
          <span>多级代理</span>
          <strong>
            {chain.enabled ? `开启（最多 ${chain.max} 级）` : "关闭"}
          </strong>
        </div>
        <div>
          <span>逐级策略</span>
          <strong className="mono small">
            {(chain.hop_strategies || []).map((item) => item || "-").join(" / ") || "跟随请求策略"}
          </strong>
        </div>
        <div>
          <span>逐级来源</span>
          <strong className="mono small">
            {(chain.hop_sources || []).map((item) => item || "-").join(" / ") || "默认（首级机场优先）"}
          </strong>
        </div>
        <div>
          <span>机场节点</span>
          <strong>{config?.airport?.enabled ? "开启" : "关闭"}</strong>
        </div>
        <div>
          <span>WAF 检测</span>
          <strong>{waf.enabled ? "开启" : "关闭"}</strong>
        </div>
        <div>
          <span>WAF 阈值</span>
          <strong>{waf.score_threshold ?? "-"}</strong>
        </div>
        <div>
          <span>请求体重放上限</span>
          <strong>{formatBytes(waf.max_replay_body)}</strong>
        </div>
        <div>
          <span>指标保留</span>
          <strong>{monitor.retention_days ?? "-"} 天</strong>
        </div>
        <div>
          <span>刷新间隔</span>
          <strong>{monitor.refresh_seconds ?? "-"} s</strong>
        </div>
        <div>
          <span>WAF 指纹规则</span>
          <strong>
            {waf.fingerprints
              ? `内置 ${waf.fingerprints.builtin} · 修改 ${waf.fingerprints.overridden} · 自定义 ${waf.fingerprints.custom}`
              : "-"}
          </strong>
        </div>
      </div>
    </section>
  );
}
