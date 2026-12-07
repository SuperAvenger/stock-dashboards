# 📊 AI 与港美股核心标的投研监控系统（v4.0 华尔街投研版）

基于**华尔街买方/卖方投研框架**（对标 FinRobot / TradingAgents / GARP & Rule-of-40），每个交易日北京时间 **09:25**（早盘前/美股收盘后）与 **16:15**（A 股/港股收盘后）自动生成静态投研看板并向飞书推送 **10 只核心上市股 + 1 家未上市独角兽（OpenAI）** 投研简报。

## 运行计划与生产入口

- **定时计划**（`.github/workflows/daily-dashboards.yml`）：周一至周五北京时间 **`09:25`**（UTC `25 1 * * 1-5`）与 **`16:15`**（UTC `15 8 * * 1-5`）每日推送两次；PR 仅跑回归测试不触发推送与部署。
- **生产入口**：
  1. `scripts/private_tracker.py`（未上市 OpenAI 战略与产业链传导雷达 → `output/private-data.json`）
  2. `scripts/dashboard_static_generator.py`（港股 4 只 → `output/hk-dashboard.html` & `output/hk-data.json`）
  3. `scripts/dashboard_generator_us.py`（美股 6 只 → `output/us-dashboard.html` & `output/us-data.json`）
  4. `scripts/push_to_feishu.py`（早盘 09:25 / 收盘 16:15 全量 10+1 飞书投研卡片 + 评分变化追踪）
  5. `scripts/archive_run.py`（只增不覆盖月度归档：90 天 Actions Artifact + 可选同步私有 `SuperAvenger/ops-data-archive`）

## 核心监控标的（10 只上市 + 1 家未上市）

配置集中管理于 `config/stocks.json`、`config/wallstreet_playbook.json` 与 `config/private_companies.json`：

- **港股（4 只）**：
  - 成熟科技（GARP）：`09988.HK` 阿里巴巴、`00700.HK` 腾讯控股
  - 港股 18C 大模型（Rule-of-40 / PS / 现金跑道）：`00100.HK` MiniMax（稀宇集团）、`02513.HK` 智谱（智谱华章）
- **美股（6 只）**：
  - AI 算力/基建/全栈（GARP）：`NVDA.US` 英伟达、`TSM.US` 台积电（含 1:5 ADR 与 TWD/USD 汇率校准）、`GOOGL.US` 谷歌、`AMD.US` AMD、`GLW.US` 康宁
  - 纳斯达克次新大模型（次新自适应 K 线 + PS/增速）：`ANT.US` Anthropic
- **未上市战略雷达（1 家）**：`OPENAI`（一级/二级估值锚 + 方程式新闻/官方动态 + 持仓产业链映射传导）

## 核心算法升级要点（v4.0）

1. **多币种与 ADR 自动校准（`scripts/fundamental_provider.py`）**：自动换算财报币种（`CNY`/`TWD`/`USD`）至交易币种并修正 ADR 换股比，修复 `TSM` PB/PS 失真及 `00100.HK` 美元财报/港币市值错配。
2. **免费免密钥消息面催化引擎（`scripts/news_catalyst_engine.py`）**：主接入**方程式新闻公开 API**（`https://api.eqn.news/public/v1/news`，免 Key 且提取内置中文 AI 摘要，自动过滤币圈合约噪音），辅以 Yahoo Finance 与 Google News RSS 双语补全，按时间衰减计算 7 日催化得分。
3. **华尔街三锚动态观察价位（`scripts/wallstreet_scoring.py`）**：结合估值倍数隐含价、华尔街分析师一致目标价与技术/IPO 支撑，自动输出**🟢 击球观察区 / 🟡 合理价值中枢 / 🔴 止盈观察区 / 实时盈亏比 R/R**，并支持在 `config/wallstreet_playbook.json` 中手动覆盖。

## GitHub Secrets 配置

| Secret | 必填 | 用途 |
|---|---|---|
| `LONGPORT_APP_KEY` | 是 | 长桥 OpenAPI App Key |
| `LONGPORT_APP_SECRET` | 是 | 长桥 OpenAPI App Secret |
| `LONGPORT_ACCESS_TOKEN` | 是 | 长桥 OpenAPI Access Token（90 天轮换） |
| `FEISHU_WEBHOOK` | 是 | 飞书机器人 Webhook |
| `ARCHIVE_REPO_DEPLOY_KEY` / `ARCHIVE_REPO_TOKEN` | 否 | 私有归档仓库 `SuperAvenger/ops-data-archive` 写入凭据（优先使用单仓 Deploy Key） |

> 消息面主源**方程式新闻**为免费免密钥接口，无需新增任何新闻/AI API Secret。

## 本地验证（离线单测）

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
```
