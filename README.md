# 🧭 Global VoC-to-PRD Copilot
### 出海硬件海外差评「脱水归因」与改款立项决策台

面向软硬一体出海团队（AI / 硬件产品经理 & 商业化策略）的工业级 **VoC（Voice of the Customer）结构化决策工作台**。
拒绝“一段超长 Prompt 黑盒一锅炖”，通过 **「3 道确定性代码护栏包围 1 道低温度级联大模型」**，将全球多语种海外差评转化为 **100% 原文可溯源、防幻觉、带星级拖拽精算的改款立项优先级清单**。

---

## 🏗️ 核心四工位防幻觉流水线

1. **Pure-Positive Gate（前置省流初筛）**：1~4 星扣星评价 100% 全量放行；纯英文无转折词的满分 5 星评价直接免检跳过（实测省流 **40%~48%**）。
2. **Cascade Router（三级智能级联分诊路由）**：纯英文短评优先由轻量模型初诊，遇到低星判无痛点（抓反讽）、残余未解释字重超标（防漏第二痛点）或护栏异常等 4 道死锁时自动转交旗舰专家重审；日/韩/德/法/西等非英语站点 100% 直派旗舰专家，兼顾精度与成本。
3. **Universal Unicode Skeleton Guardrail（全语种文字骨架防幻觉护栏）**：锁死 `temperature = 0.0` 与 JSON Schema 输出；Python 死代码校验标签枚举白名单（含 `OTHER_Emerging_Issue` 开放世界新风险雷达槽），并用跨语种信息密度加权的连续文字骨架核验 `evidence_quote`，**拦截一切 AI 改词、省略号跳词拼凑与编造引文**。
4. **Marginal Star Drag Engine（守恒型星级拖拽精算 & 双轨分流）**：剔除骂街与未购机路人噪音，按 $\text{StarDrag}(k) = -\frac{1}{N_{\text{valid}}} \sum_{i \in S_k} \frac{5 - r_i}{m_i}$ 平摊多痛点责任，自动分流至 **⚡ 轨道 A（近期发版/OTA/运营止血）** 与 **🛠️ 轨道 B（下一代硬件改款 PRD）**。

---

## 📊 真实量化评测与单位经济实测（Plaud Note 全球 9 国 1,508 条评价）

* **80 题黄金评测集（50 题调优集 + 30 题盲测集隔离验证）**：
  * `v0.1` 基线：`Exact Match = 77.50%` ｜ `Micro F1 = 90.91%`
  * `v1.0` 四步递进协议（旗舰模型）：`Exact Match = 95.00%` ｜ `Micro F1 = 97.49%`（30 题盲测集 `F1 = 96.20%`）
  * `v1.0` 三级级联路由：`Exact Match = 92.50%` ｜ `Micro F1 = 95.43%`
* **全球 9 国站点 1,508 条实测（美/日/法/英/西/德/加/韩/澳）**：
  * 护栏放行引文真实率 **100%**（0 假引文漏出，0 接口丢包）；
  * 公允算力成本低至 **¥2.64 元 / 千条**（较全量直调旗舰模型节省 **43.8%**）；按 ¥299/月团队版测算，SaaS 稳态毛利率达 **89.38%**。

---

## 🚀 本地运行与配置胶囊切换

```bash
# 1. 配置环境变量（切勿提交 .env 至代码库）
cp .env.example .env

# 2. 安装依赖并启动工作台
pip install -r requirements.txt
streamlit run app.py
```

* 切换分析其他硬件品类时，无需修改核心流水线代码，仅需在 `configs/taxonomy_*.json` 新增对应品类标签卡并在页面上传 CSV/JSON 评论表即可。

---

## 📂 项目文档导航
* [01_Scope_and_VoC.md](docs/01_Scope_and_VoC.md) — 痛点采矿、30 条样本精读与范围裁剪
* [02_PRD_and_Workflow.md](docs/02_PRD_and_Workflow.md) — 四工位数据流架构、JSON 契约与拖拽公式
* [03_Eval_Report.md](docs/03_Eval_Report.md) — 80 题黄金评测集与 Bad Case 迭代演进报告
* [04_UE_and_Launch.md](docs/04_UE_and_Launch.md) — 单位经济账本（UE）、9 国实测与公网部署指南
