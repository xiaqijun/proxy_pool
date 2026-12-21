import { useEffect, useState } from "react";
import { api } from "../api";

function blankHeader() {
  return { name: "", value: "", score: 2 };
}

function blankKeyword() {
  return { value: "", score: 2 };
}

function ruleToForm(rule) {
  return {
    isNew: false,
    originalName: rule.name,
    name: rule.name,
    title: rule.title || "",
    enabled: rule.enabled !== false,
    headers: (rule.headers || []).map((item) => ({
      name: item.name || "",
      value: item.value || "",
      score: item.score ?? 2,
    })),
    keywords: (rule.keywords || []).map((item) => ({
      value: item.value || "",
      score: item.score ?? 2,
    })),
    status_codes: (rule.status_codes || []).join(", "),
    threshold: rule.threshold ?? "",
  };
}

function newRuleForm() {
  return {
    isNew: true,
    originalName: "",
    name: "",
    title: "",
    enabled: true,
    headers: [],
    keywords: [],
    status_codes: "",
    threshold: "",
  };
}

function signalPreview(rule) {
  const parts = [];
  (rule.headers || []).forEach((item) => {
    parts.push(`响应头 ${item.name}${item.value ? ": " + item.value : ""} (+${item.score})`);
  });
  (rule.keywords || []).forEach((item) => {
    parts.push(`关键词 ${item.value} (+${item.score})`);
  });
  if (parts.length === 0) return "无信号";
  const shown = parts.slice(0, 6).join(" · ");
  return parts.length > 6 ? `${shown} … 共 ${parts.length} 项` : shown;
}

export default function WafRulesPanel({ notify }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [busyName, setBusyName] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      setData(await api.wafRules());
    } catch (err) {
      notify?.(err.message || "WAF 指纹规则加载失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyResult = (result, message) => {
    setData((previous) => ({
      ...(previous || {}),
      enabled: result.enabled ?? previous?.enabled,
      threshold: result.threshold ?? previous?.threshold,
      rules: result.rules || [],
      counts: result.counts || previous?.counts,
    }));
    if (message) notify?.(message);
  };

  const openEdit = (rule) => {
    setForm(ruleToForm(rule));
  };

  const updateHeader = (index, key, value) => {
    setForm((previous) => ({
      ...previous,
      headers: previous.headers.map((row, rowIndex) =>
        rowIndex === index ? { ...row, [key]: value } : row
      ),
    }));
  };

  const updateKeyword = (index, key, value) => {
    setForm((previous) => ({
      ...previous,
      keywords: previous.keywords.map((row, rowIndex) =>
        rowIndex === index ? { ...row, [key]: value } : row
      ),
    }));
  };

  const handleSave = async (event) => {
    event.preventDefault();
    if (!form) return;
    if (!form.name.trim()) {
      notify?.("请填写规则名称");
      return;
    }
    let threshold = null;
    if (form.threshold !== "" && form.threshold !== null) {
      threshold = Number(form.threshold);
      if (!Number.isFinite(threshold)) {
        notify?.("规则阈值必须是数字");
        return;
      }
    }
    const headers = form.headers
      .filter((item) => item.name.trim() || String(item.value || "").trim())
      .map((item) => ({
        name: item.name.trim(),
        value: String(item.value || "").trim(),
        score: item.score === "" ? 2 : Number(item.score),
      }));
    const keywords = form.keywords
      .filter((item) => item.value.trim())
      .map((item) => ({
        value: item.value.trim(),
        score: item.score === "" ? 2 : Number(item.score),
      }));
    const statusCodes = form.status_codes
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean)
      .map((item) => (/^\d+$/.test(item) ? Number(item) : item));
    const payload = {
      name: form.name.trim(),
      title: form.title.trim(),
      enabled: form.enabled,
      headers,
      keywords,
      status_codes: statusCodes,
      threshold,
    };
    setSaving(true);
    try {
      const result = await api.saveWafRule(payload);
      applyResult(result, `WAF 指纹「${result.saved}」已保存，网关约 2 秒内热生效`);
      setForm(null);
    } catch (err) {
      notify?.(err.message || "WAF 指纹保存失败");
    } finally {
      setSaving(false);
    }
  };

  const toggleRule = async (rule) => {
    setBusyName(rule.name);
    try {
      const result = await api.saveWafRule({
        name: rule.name,
        enabled: rule.enabled === false,
      });
      applyResult(
        result,
        `WAF 指纹「${rule.title || rule.name}」已${rule.enabled === false ? "启用" : "停用"}`
      );
    } catch (err) {
      notify?.(err.message || "操作失败");
    } finally {
      setBusyName("");
    }
  };

  const removeRule = async (rule) => {
    const builtin = !!rule.builtin;
    const label = rule.title || rule.name;
    const message = builtin
      ? `恢复内置指纹「${label}」的默认配置？`
      : `删除自定义指纹「${label}」？`;
    if (!window.confirm(message)) return;
    setBusyName(rule.name);
    try {
      const result = await api.deleteWafRule(rule.name);
      applyResult(result, builtin ? "已恢复内置指纹默认配置" : "已删除自定义指纹");
    } catch (err) {
      notify?.(err.message || "操作失败");
    } finally {
      setBusyName("");
    }
  };

  const resetAll = async () => {
    if (
      !window.confirm(
        "恢复全部默认 WAF 指纹？将清除所有自定义规则与内置规则修改，且无法撤销。"
      )
    ) {
      return;
    }
    setBusyName("__reset__");
    try {
      const result = await api.resetWafRules();
      applyResult(result, "已恢复全部默认 WAF 指纹");
    } catch (err) {
      notify?.(err.message || "恢复默认失败");
    } finally {
      setBusyName("");
    }
  };

  const rules = data?.rules || [];
  const counts = data?.counts || {};
  const hasRuntimeChanges = (counts.overridden || 0) + (counts.custom || 0) > 0;

  return (
    <section className="panel waf-rules-panel">
      <div className="panel-head">
        <div>
          <h2>WAF 指纹规则</h2>
          <span className="panel-sub">
            内置 {counts.builtin ?? 0} · 已修改 {counts.overridden ?? 0} · 自定义{" "}
            {counts.custom ?? 0} · 全局阈值 {data?.threshold ?? "-"}
            {data && data.enabled === false ? " · WAF 检测已关闭" : ""}
          </span>
        </div>
        <div className="waf-rules-head-actions">
          <button className="btn tiny" onClick={load} disabled={loading}>
            {loading ? "刷新中..." : "刷新"}
          </button>
          <button
            className="btn tiny primary"
            onClick={() => setForm(newRuleForm())}
            disabled={loading}
          >
            + 新增指纹
          </button>
          {hasRuntimeChanges ? (
            <button
              className="btn tiny"
              onClick={resetAll}
              disabled={busyName !== ""}
            >
              {busyName === "__reset__" ? "恢复中..." : "恢复全部默认"}
            </button>
          ) : null}
        </div>
      </div>

      {form ? (
        <form className="waf-rule-form" onSubmit={handleSave}>
          <div className="waf-rule-form-head">
            <h3>{form.isNew ? "新增 WAF 指纹" : `编辑指纹 · ${form.name}`}</h3>
            <button
              type="button"
              className="btn tiny"
              onClick={() => setForm(null)}
              disabled={saving}
            >
              关闭
            </button>
          </div>

          <div className="waf-rule-form-grid">
            <label className="config-field">
              <span>规则名称（字母/数字/下划线/点/连字符，保存后不可改名）</span>
              <input
                className="config-input mono"
                value={form.name}
                disabled={!form.isNew}
                placeholder="例如 my_waf"
                spellCheck="false"
                onChange={(event) =>
                  setForm((previous) => ({ ...previous, name: event.target.value }))
                }
              />
            </label>
            <label className="config-field">
              <span>显示名称（可选）</span>
              <input
                className="config-input"
                value={form.title}
                placeholder="例如 我的 WAF"
                onChange={(event) =>
                  setForm((previous) => ({ ...previous, title: event.target.value }))
                }
              />
            </label>
          </div>

          <div className="waf-rule-form-grid narrow-grid">
            <label className="config-field">
              <span>规则阈值（1~20，留空使用全局阈值；单条信号达到阈值即可判定）</span>
              <input
                className="config-input"
                type="number"
                min="1"
                max="20"
                value={form.threshold}
                placeholder={`全局 ${data?.threshold ?? 2}`}
                onChange={(event) =>
                  setForm((previous) => ({ ...previous, threshold: event.target.value }))
                }
              />
            </label>
            <label className="config-check waf-rule-enabled">
              <input
                type="checkbox"
                checked={form.enabled}
                onChange={(event) =>
                  setForm((previous) => ({ ...previous, enabled: event.target.checked }))
                }
              />
              启用此指纹（停用后不参与 WAF 判定）
            </label>
          </div>

          <div className="signal-section">
            <div className="signal-section-head">
              <span>响应头信号</span>
              <button
                type="button"
                className="btn tiny"
                onClick={() =>
                  setForm((previous) => ({
                    ...previous,
                    headers: [...previous.headers, blankHeader()],
                  }))
                }
              >
                + 添加响应头
              </button>
            </div>
            {form.headers.length === 0 ? (
              <div className="muted small signal-empty">暂无响应头信号</div>
            ) : (
              <div className="signal-table">
                <div className="signal-row signal-row-labels">
                  <span>响应头名称（支持 * 结尾前缀匹配）</span>
                  <span>值包含（可选，不区分大小写）</span>
                  <span>分值</span>
                  <span />
                </div>
                {form.headers.map((item, index) => (
                  <div className="signal-row" key={`header-${index}`}>
                    <input
                      className="config-input mono"
                      value={item.name}
                      placeholder="例如 server / x-waf-*"
                      spellCheck="false"
                      onChange={(event) => updateHeader(index, "name", event.target.value)}
                    />
                    <input
                      className="config-input"
                      value={item.value}
                      placeholder="留空表示仅头部存在即命中"
                      onChange={(event) => updateHeader(index, "value", event.target.value)}
                    />
                    <input
                      className="config-input"
                      type="number"
                      min="1"
                      max="20"
                      value={item.score}
                      onChange={(event) => updateHeader(index, "score", event.target.value)}
                    />
                    <button
                      type="button"
                      className="btn tiny danger"
                      onClick={() =>
                        setForm((previous) => ({
                          ...previous,
                          headers: previous.headers.filter(
                            (_, rowIndex) => rowIndex !== index
                          ),
                        }))
                      }
                    >
                      移除
                    </button>
                  </div>
                ))}
              </div>
            )}
            <span className="muted small">
              同一规则内所有命中的响应头/关键词分值累加；达到规则阈值（或全局阈值）即判定为该 WAF。
            </span>
          </div>

          <div className="signal-section">
            <div className="signal-section-head">
              <span>响应体关键词信号</span>
              <button
                type="button"
                className="btn tiny"
                onClick={() =>
                  setForm((previous) => ({
                    ...previous,
                    keywords: [...previous.keywords, blankKeyword()],
                  }))
                }
              >
                + 添加关键词
              </button>
            </div>
            {form.keywords.length === 0 ? (
              <div className="muted small signal-empty">暂无关键词信号</div>
            ) : (
              <div className="signal-table">
                <div className="signal-row signal-row-labels keyword-labels">
                  <span>关键词（响应体包含即命中，不区分大小写；自动解压 gzip/deflate 与 chunked）</span>
                  <span>分值</span>
                  <span />
                </div>
                {form.keywords.map((item, index) => (
                  <div className="signal-row keyword-row" key={`keyword-${index}`}>
                    <input
                      className="config-input"
                      value={item.value}
                      placeholder="例如 Your request has been blocked"
                      onChange={(event) => updateKeyword(index, "value", event.target.value)}
                    />
                    <input
                      className="config-input"
                      type="number"
                      min="1"
                      max="20"
                      value={item.score}
                      onChange={(event) => updateKeyword(index, "score", event.target.value)}
                    />
                    <button
                      type="button"
                      className="btn tiny danger"
                      onClick={() =>
                        setForm((previous) => ({
                          ...previous,
                          keywords: previous.keywords.filter(
                            (_, rowIndex) => rowIndex !== index
                          ),
                        }))
                      }
                    >
                      移除
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <label className="config-field">
            <span>状态码（逗号分隔，可选；仅在其他信号命中时额外 +1 分，不能单独触发）</span>
            <input
              className="config-input"
              value={form.status_codes}
              placeholder="例如 403, 429, 503"
              spellCheck="false"
              onChange={(event) =>
                setForm((previous) => ({ ...previous, status_codes: event.target.value }))
              }
            />
          </label>

          <div className="config-form-foot">
            <button className="btn primary" type="submit" disabled={saving}>
              {saving ? "保存中..." : "保存指纹"}
            </button>
            <button
              className="btn"
              type="button"
              onClick={() => setForm(null)}
              disabled={saving}
            >
              取消
            </button>
            <span className="muted small">
              保存后网关约 2 秒内热生效，无需重启；保存与内置规则同名的指纹将覆盖内置定义，可随时恢复默认。
            </span>
          </div>
        </form>
      ) : null}

      {rules.length === 0 ? (
        <div className="empty-block small">{loading ? "加载中..." : "暂无指纹规则"}</div>
      ) : (
        <div className="waf-rule-list">
          {rules.map((rule) => (
            <div
              className={`waf-rule-card ${rule.enabled === false ? "is-disabled" : ""} ${
                form && !form.isNew && form.originalName === rule.name ? "is-editing" : ""
              }`}
              key={rule.name}
            >
              <div className="waf-rule-main">
                <div className="waf-rule-title-row">
                  <strong>{rule.title || rule.name}</strong>
                  <span className="mono muted small">{rule.name}</span>
                  {rule.builtin ? (
                    <span className="badge badge-blue">内置</span>
                  ) : (
                    <span className="badge badge-orange">自定义</span>
                  )}
                  {rule.overridden ? <span className="badge badge-green">已修改</span> : null}
                  {rule.enabled === false ? <span className="badge badge-red">已停用</span> : null}
                </div>
                <div className="waf-rule-meta muted small">
                  响应头 {rule.headers?.length || 0} · 关键词 {rule.keywords?.length || 0} · 状态码{" "}
                  {(rule.status_codes || []).join("/") || "-"} · 阈值{" "}
                  {rule.threshold ?? `全局 ${data?.threshold ?? "-"}`}
                </div>
                <div className="waf-rule-preview muted small">{signalPreview(rule)}</div>
              </div>
              <div className="waf-rule-actions">
                <button
                  className="btn tiny"
                  onClick={() => openEdit(rule)}
                  disabled={saving || busyName !== ""}
                >
                  编辑
                </button>
                <button
                  className="btn tiny"
                  onClick={() => toggleRule(rule)}
                  disabled={busyName !== ""}
                >
                  {busyName === rule.name
                    ? "处理中..."
                    : rule.enabled === false
                    ? "启用"
                    : "停用"}
                </button>
                {rule.builtin && rule.overridden ? (
                  <button
                    className="btn tiny"
                    onClick={() => removeRule(rule)}
                    disabled={busyName !== ""}
                  >
                    恢复默认
                  </button>
                ) : null}
                {!rule.builtin ? (
                  <button
                    className="btn tiny danger"
                    onClick={() => removeRule(rule)}
                    disabled={busyName !== ""}
                  >
                    删除
                  </button>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
