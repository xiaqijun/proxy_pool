function truncate(value, max = 52) {
  const text = String(value || "");
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

function depthLabel(depth) {
  return Number(depth) <= 1 ? "单级" : `${depth} 级`;
}

export default function ChainPanel({ data }) {
  const chains = data || {};
  const total = chains.requests || 0;
  const depths = chains.depths || [];
  const top = chains.top || [];
  const firstHops = chains.first_hops || [];

  const multiRequests = depths
    .filter((item) => Number(item.depth) > 1)
    .reduce((sum, item) => sum + (item.requests || 0), 0);
  const multiRatio = total ? ((multiRequests * 100) / total).toFixed(1) : "0.0";
  const maxDepthRequests = Math.max(...depths.map((item) => item.requests || 0), 1);

  return (
    <section className="panel chain-panel">
      <div className="panel-head">
        <div>
          <h2>代理链统计</h2>
          <span className="panel-sub">最近 24 小时 · 级数分布 / Top 链路 / 第一级使用</span>
        </div>
        <div className="chain-summary">
          <div className="chain-metric">
            <span>链路请求</span>
            <strong>{total}</strong>
          </div>
          <div className="chain-metric">
            <span>多级占比</span>
            <strong>{multiRatio}%</strong>
          </div>
          <div className="chain-metric">
            <span>平均级数</span>
            <strong>{chains.avg_depth ?? 0}</strong>
          </div>
          <div className="chain-metric">
            <span>成功率</span>
            <strong>{chains.success_rate ?? 0}%</strong>
          </div>
          <div className="chain-metric">
            <span>平均延迟</span>
            <strong>{chains.avg_latency_ms ?? 0} ms</strong>
          </div>
        </div>
      </div>

      {total === 0 ? (
        <div className="empty-block">
          暂无代理链请求，启动 gateway 并产生流量后显示（单级代理请求也会计入）
        </div>
      ) : (
        <div className="chain-grid">
          <div className="chain-block">
            <h3>级数分布</h3>
            {depths.length === 0 ? (
              <div className="empty-block small">暂无数据</div>
            ) : (
              depths.map((item) => (
                <div className="chain-depth-row" key={item.depth}>
                  <span className="chain-depth-label">{depthLabel(item.depth)}</span>
                  <div className="chain-depth-track">
                    <div
                      className="chain-depth-fill"
                      style={{
                        width: `${Math.max((item.requests / maxDepthRequests) * 100, 6)}%`,
                      }}
                    />
                  </div>
                  <span className="chain-depth-count">
                    {item.requests}
                    <em> 次 · {item.success_rate}%</em>
                  </span>
                </div>
              ))
            )}
          </div>

          <div className="chain-block">
            <h3>Top 链路</h3>
            {top.length === 0 ? (
              <div className="empty-block small">暂无链路</div>
            ) : (
              <div className="table-wrap chain-table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>链路</th>
                      <th>级数</th>
                      <th>请求</th>
                      <th>成功率</th>
                      <th>延迟</th>
                    </tr>
                  </thead>
                  <tbody>
                    {top.map((row, index) => (
                      <tr key={`${row.proxy}-${index}`}>
                        <td className="mono small" title={row.proxy}>
                          {truncate(row.proxy)}
                        </td>
                        <td>{row.depth}</td>
                        <td>{row.requests}</td>
                        <td>{row.success_rate}%</td>
                        <td>{row.avg_latency_ms} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="chain-block">
            <h3>第一级使用</h3>
            {firstHops.length === 0 ? (
              <div className="empty-block small">暂无数据</div>
            ) : (
              <div className="chain-hops">
                {firstHops.map((row, index) => (
                  <div className="chain-hop-row" key={`${row.first_hop}-${index}`}>
                    <span className="mono small" title={row.first_hop}>
                      {truncate(row.first_hop, 30)}
                    </span>
                    <span className="muted small">
                      {row.requests} 次 · {row.success_rate}%
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
