# 📊 港美股监控看板 - GitHub Actions 自动化版

基于长桥 OpenAPI 与 yfinance 的自动化港美股量化监控系统，工作日定时生成静态看板部署到 GitHub Pages，并通过飞书智能去重推送信号变化。

> AI 资讯日报由独立仓库 [ai-news-daily](https://github.com/SuperAvenger/ai-news-daily) 独家负责，本仓库仅聚焦港美股看板与投研信号，避免重复推送。

## 运行计划与生产入口

- **定时计划**（`.github/workflows/daily-dashboards.yml`）：工作日北京时间 `08:30` 与 `17:30`（UTC `30 0,9 * * 1-5`），支持 `workflow_dispatch`（可选 `push_full_snapshot`）；PR 仅跑回归测试不触发推送与部署。
- **生产入口**：
  1. `scripts/dashboard_static_generator.py`（港股 9 只，读取 `config/stocks.json`）
  2. `scripts/dashboard_generator_us.py`（美股 6 只，读取 `config/stocks.json`）
  3. `scripts/push_to_feishu.py`（结合 Pages 上 `push-state.json` 去重推送飞书）
  4. `scripts/archive_run.py`（构建只增不覆盖月度归档包，上传 90 天 Actions Artifact，并在配置 `ARCHIVE_REPO_TOKEN` 时同步至私有 `SuperAvenger/ops-data-archive`）

> `scripts/` 下早期的 `hk_dashboard*.py` / `us_dashboard*.py` 为历史版本，不参与线上生产。

## 监控股票池（单一数据源：`config/stocks.json`）

- **港股（9 只）**：`09988.HK` 阿里巴巴、`00700.HK` 腾讯控股、`03690.HK` 美团、`01810.HK` 小米集团、`09961.HK` 携程、`01024.HK` 快手、`09618.HK` 京东、`09999.HK` 网易、`00981.HK` 中芯国际。
- **美股（6 只）**：`NVDA.US` 英伟达、`TSM.US` 台积电、`CRCL.US` Circle、`TSLA.US` 特斯拉、`GOOGL.US` 谷歌、`BABA.US` 阿里巴巴。

## GitHub Secrets 配置

| Secret | 必填 | 用途 |
|---|---|---|
| `LONGPORT_APP_KEY` | 是 | 长桥 OpenAPI App Key |
| `LONGPORT_APP_SECRET` | 是 | 长桥 OpenAPI App Secret |
| `LONGPORT_ACCESS_TOKEN` | 是 | 长桥 OpenAPI Access Token（90 天轮换） |
| `FEISHU_WEBHOOK` | 是 | 飞书机器人 Webhook |
| `ARCHIVE_REPO_TOKEN` | 否 | 仅授权 `SuperAvenger/ops-data-archive` Contents Read/Write 的细粒度 PAT |

## 本地验证（离线单测）

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

可选环境变量：`OUTPUT_DIR`（默认 `./output`）、`ARCHIVE_DIR`（本地非覆盖月度归档目录）、`APP_TIMEZONE`（默认 `Asia/Shanghai`）。

## 在线看板

- 🇭🇰 港股监控看板：https://SuperAvenger.github.io/stock-dashboards/hk-dashboard.html
- 🇺🇸 美股监控看板：https://SuperAvenger.github.io/stock-dashboards/us-dashboard.html

> 本工具仅用于投研数据展示与个人复盘参考，不构成投资建议。
