# Step 1 实操与立项档案：痛点采矿与范围裁剪（Scope & VoC）

> **文档定位**：本文件同步记录 Step 1 每一步的商业推演、靶子硬件解剖、合规数据采集方案及范围裁剪决策，既是白盒学习笔记，也是最终求职作品集的一号立项底稿。

---

## 一、赛道切口：为什么现有工具解决不了“硬件改款立项”？

市面上并非没有海外评论分析工具，但存在明显的**业务断层**：

| 现有方案 | 服务对象 | 为什么在“自研硬件改款立项”场景失灵？ |
| :--- | :--- | :--- |
| **跨境电商选品 SaaS**（如卖家精灵、Shulex） | 华强北铺货卖家、客服运营 | **颗粒度太粗**：只能汇总“发热 12%”、“不好用 15%”，分不清物理工况与软硬件责任部门（到底是发免费固件升级能修，还是要花百万重开硬件模具）。 |
| **直接复制进 ChatGPT 总结** | 初级产品经理临时救急 | **黑盒幻觉 + 算数失真**：大模型随口编造痛点占比，且存在近因偏差（漏看中间评论），立项会上研发总监一追问“具体是哪几条原话”就会当场穿帮。 |
| **人工拉 Excel 逐条手标** | 腰部出海大厂日常苦力 | **极度耗时且标准漂移**：每次新品上市后啃上千条海外长评需耗费数天，不同实习生打标口径不一致。 |

**🎯 本项目精准卡位**：不做泛跨境选品爬虫，专做**自研硬件 PM 开改款立项会前的「防幻觉脱水归因决策台」**——AI 只负责语义拆解与原句举证，确定性 Python 代码负责核验原文 ID 防幻觉，并精确计算星级拖拽权重。

---

## 二、解剖靶子选型：为什么锁定 Plaud Note（磁吸 AI 录音卡）？

### 1. 选品商业逻辑
* **真实出海标杆**：深圳团队（机智连接）打造的全球现象级爆款 AI 硬件（年营收破亿美金），避开了 Rabbit R1 等单纯因概念翻车而全网退货的极客玩具。
* **求职岗位高复用度**：集齐了「硬件结构 + 蓝牙固件 + 大模型应用 + SaaS 订阅变现」四重属性，一份作品集可同时复用于 **AI 产品经理、软硬一体出海 PM、商业化策略 PM** 面试。

### 2. Plaud Note 四层产品解剖图（归因责任抽屉）
在阅读海外差评前，先按研发部门职责划定 4 层拆解框架：
1. **硬件物理层（Hardware）**：2.99mm 信用卡尺寸金属机身、苹果 MagSafe 磁吸环、**VCS 振动传导传感器**（*Vibration Conduction Sensor*，贴在手机背面靠物理震动绕过 iOS 限制录电话）、物理上下模式拨杆、**专用磁吸充电线**（非通用 Type-C 口）。
2. **固件与连接层（Firmware & Connectivity）**：机内闪存存储录音，通过蓝牙 / Wi-Fi 快传同步至手机端，支持 **OTA**（*Over-The-Air*，空中下载远程固件升级）。
3. **AI 算法与软件层（AI & App）**：云端 **ASR**（*Automatic Speech Recognition*，自动语音识别转文字）、**说话人分离**（*Speaker Diarization*，区分多人会议发言者）、大模型生成会议纪要与思维导图。
4. **商业化变现层（Monetization）**：硬件售价 **\$159 美金**（基础版每月仅含 300 分钟转写额度），重度用户需额外支付 **\$79~\$240/年** 订阅会员费。

---

## 三、原始数据底座：合规采集方案与 `JSON` 身份证契约

### 1. 为什么不用 Word 存评论，必须用 `JSON`？
* **JSON**（*JavaScript Object Notation*，结构化数据交换格式）：工业界通用的“标准化电子档案袋”。
* **核心护栏作用**：为每一条海外真实评论赋予全局唯一的身份证号 `review_id`（如 `PLAUD_001`）及原始星级 `rating`。后续 AI 输出任何归因结论都必须强制提交对应的 `review_id` 与原文原句，供 Python 死代码做“查户口”核验，从根源消灭大模型编造比例与幻觉。

### 2. 合规、干净的海外真实原声采集实录（已完成）
* **红线原则**：严禁暴力破解验证码（CAPTCHA）、Cloudflare 防火墙（403）或平台限流门禁（429），坚持 100% 合规白盒取数。
* **多源实测与合规取舍记录**：
  1. ❌ **Trustpilot & Reddit 未登录接口（触发反爬门禁，主动放弃）**：实测未登录请求 Trustpilot 返回 `HTTP 403 Forbidden`（Cloudflare 防护），Reddit 未登录 `.json`/`.rss` 自 2025 年起全面收紧为强制 OAuth 鉴权（返回 `429/403`）。按合规工程准则，绝不耗费精力绕过平台门禁。
  2. ✅ **Apple 美区 App Store Web Catalog 公开接口（主力金矿，300 条全量入库）**：
     - 通过 [fetch_reviews.py](file:///Users/fusheng/Desktop/voc-copilot/src/fetch_reviews.py) 分页拉取最新 **300 条美区真实评价**，统一存入 [reviews_raw.json](file:///Users/fusheng/Desktop/voc-copilot/data/raw/reviews_raw.json)（编号 `PLAUD_AS_001` ~ `PLAUD_AS_300`），其中 **1~3 星中差评达 78 条**。
     - **全样本排查惊喜发现**：原本担心 App Store 缺乏硬件反馈，但通读全部 78 条中差评后发现，美区用户在同一处集中反馈了完整的**六大类立体样本**——不仅涵盖物理硬件硬伤（磁吸脱落、充不进电、拔线断电、戴 AirPods 蓝牙耳机无法靠震动录通话），甚至还自带俄语/韩语/西语跨语言差评，以及极具脱水价值的“未买硬件白嫖党怒打 1 星”真实噪音！

---

## 四、30 条真实差评人工精读底稿与痛点分类树（Taxonomy）

> **精读目的**：在写任何 AI 提示词前，由产品经理亲手通读 30 条最具代表性的真实低星原声（均取自 [reviews_raw.json](file:///Users/fusheng/Desktop/voc-copilot/data/raw/reviews_raw.json)），按**「内部研发背锅部门 & 修复成本」**提炼出符合 **MECE 原则**（*Mutually Exclusive, Collectively Exhaustive*，相互独立、完全穷尽）的归因标签树。

### 1. 首批 30 条海外真实差评人工精读表

#### 组 A：物理硬件、供电与声学边界（5 条）
| 序号 | Review ID | 星级 | 真实英文核心原句摘录 | 中文脱水速览与工程归因笔记 |
| :---: | :--- | :---: | :--- | :--- |
| 01 | `PLAUD_AS_063` | ★3 | *"App great, battery sucks. Wish I would have known the fully charged battery only lasts an hour."* | 满电续航仅撑 1 小时，无法满足长会议/课程（电池容量或老化问题）。 |
| 02 | `PLAUD_AS_083` | ★1 | *"Transcript management is clunky at best... My device no longer supports a charge either. Sending it back..."* | **[一评多痛点]** 既骂转写管理难用（App），又报设备彻底充不进电退货（硬件充电故障）。 |
| 03 | `PLAUD_AS_162` | ★1 | *"Device falls off. Money down the drain. The Pin falls off."* | 磁吸佩戴稳固度不足，直接脱落遗失导致百元美金打水漂（机械/磁吸结构硬伤）。 |
| 04 | `PLAUD_AS_207` | ★1 | *"plaud only works when plugged into a usb not connected to anything... As soon as unplugged it disconnects."* | 只有插着 USB 供电才工作，一拔线立刻断电失联（内部电池断路品控故障）。 |
| 05 | `PLAUD_AS_268` | ★1 | *"Returning- No Bluetooth Capability... it’s not compatible with AirPods."* | **核心物理边界**：戴 AirPods 打电话时手机听筒不震动，VCS 传感器无法录下通话而退货。 |

#### 组 B：底层固件、蓝牙配网与生态防丢（5 条）
| 序号 | Review ID | 星级 | 真实英文核心原句摘录 | 中文脱水速览与工程归因笔记 |
| :---: | :--- | :---: | :--- | :--- |
| 06 | `PLAUD_AS_062` | ★2 | *"great when it connects, but trying to get real human support is frustrating when it doesn’t connect."* | **[一评多痛点]** 设备连不上手机（连接层）+ AI 客服答非所问找不到人工（客服运营层）。 |
| 07 | `PLAUD_AS_084` | ★1 | *"my Plaud device stopped recording properly... could never get FindMy working... keep charging my card even after cancelling... AI has responded"* | **[四痛点复合王炸]** 停止录音 + FindMy 配对失效 + 退订后仍连扣 4 次年费 + 纯 AI 客服兜圈子。 |
| 08 | `PLAUD_AS_115` | ★1 | *"This device constantly is losing sync with my Apple iPhone 17 Pro Max. I spend more time syncing it back..."* | 与新款 iPhone 频繁掉同步，重连耗时远超实际使用时间（蓝牙/快传固件兼容性）。 |
| 09 | `PLAUD_AS_203` | ★1 | *[俄语] "Я не могу подключить Plaud Note Pro к приложению... «Network unstable – Connection lost»"* | **[跨语种样本]** Note Pro 屏幕显示二维码但死活配不上网，换手机换网络均报错。 |
| 10 | `PLAUD_AS_247` | ★3 | *"purchased my Plaud Note Pro with Find My... Apple has it blocked primarily due to pending certification."* | 冲着苹果 Find My 防丢买 Pro 版，结果因官方固件认证未走完被屏蔽无法启用。 |

#### 组 C：AI 语音识别、说话人声纹分离与大模型幻觉（7 条）
| 序号 | Review ID | 星级 | 真实英文核心原句摘录 | 中文脱水速览与工程归因笔记 |
| :---: | :--- | :---: | :--- | :--- |
| 11 | `PLAUD_AS_009` | ★1 | *"persistent speaker labeling which allowed me to label a speaker once and forever... has been removed."* | 砍掉了“记住常开会同事声纹自动标人名”王牌功能，导致每场 10 人会都要重标，老用户暴怒退订。 |
| 12 | `PLAUD_AS_015` | ★1 | *"Now it will only label you as the speaker. Everyone else is just speaker one, speaker two, speaker three."* | 多人会议只认机主一人，其余参会者全变成冷冰冰的 Speaker 1/2/3（功能倒退）。 |
| 13 | `PLAUD_AS_050` | ★1 | *"You have to annunciate like a robot or many details are transcribed incorrectly."* | 日常自然语速下 ASR 语音识别错漏百出，除非像机器人一样字正腔圆发音。 |
| 14 | `PLAUD_AS_056` | ★3 | *"expanded summary where much is left out... confuses me, the leader of the meeting with the person..."* | **[双痛点]** 长会议摘要严重漏关键细节 + 说话人分离把会议主持人跟对谈者张冠李戴。 |
| 15 | `PLAUD_AS_081` | ★1 | *"The AI inside of this thing... just fabricate things that never happened and then transcribes them like they did."* | AI 凭空捏造从未在对话中发生过的内容并写进转写稿（严重幻觉，摧毁商务信任）。 |
| 16 | `PLAUD_AS_223` | ★3 | *"at the ends of calls where nothing was said... highlighted that someone couldn’t swim... there was complete silence."* | **经典静音幻觉实锤**：通话末尾静音段未切干净（VAD 缺陷），AI 对着空白噪音脑补出“有人不会游泳”！ |
| 17 | `PLAUD_AS_263` | ★3 | *[西语] "cuando hablas de forma técnicas o hay más de dos personas hablando se va a confundir..."* | **[跨语种样本]** 涉及专业技术词汇或超过 2 人交谈时，西语转写与角色区分彻底混乱。 |

#### 组 D：App 客户端交互改版与导出工作流（5 条）
| 序号 | Review ID | 星级 | 真实英文核心原句摘录 | 中文脱水速览与工程归因笔记 |
| :---: | :--- | :---: | :--- | :--- |
| 18 | `PLAUD_AS_002` | ★1 | *"wholesale refresh of the app on 12/1/2026 made what was a beautiful... app, unnecessarily complex... hardware is great"* | **软硬剥离典型**：明确夸“硬件很棒”，纯因 12 月 App 大改版界面变复杂而怒打 1 星！ |
| 19 | `PLAUD_AS_013` | ★1 | *"I had all my prompt set up perfectly and the update wiped everything"* | App 升级灾难级事故：直接清空或藏匿了老用户精心调好的自定义总结 Prompt。 |
| 20 | `PLAUD_AS_027` | ★3 | *"had to hunt and peck to figure out how to export... big box... asking if I want to sync my calendar... no way to get rid of"* | 导出入口被藏深 + 首页顶部强塞关不掉的日历同步大横幅，侵占核心屏幕空间。 |
| 21 | `PLAUD_AS_070` | ★1 | *"Why can I not move transcripts from my device to another device by wire? Why am I forced to pay another 230 a year"* | **[一评多痛点]** 阉割数据线有线导出能力（生态封闭）+ 强制捆绑 \$230/年高额订阅。 |
| 22 | `PLAUD_AS_096` | ★2 | *"can't print a PDF, PDFs need to be assembled from various parts... need an account to use the app."* | 无法一键导出完整排版 PDF（转写与导图割裂），且强制注册云账号才能用本地硬件。 |

#### 组 E：商业化订阅定价、扣费争议与退订体验（5 条）
| 序号 | Review ID | 星级 | 真实英文核心原句摘录 | 中文脱水速览与工程归因笔记 |
| :---: | :--- | :---: | :--- | :--- |
| 23 | `PLAUD_AS_028` | ★1 | *"signed up for your $99 plan and had to pay over $200 to get this one single transcript."* | 套餐计费规则不透明，买了 \$99 年费后疑似叠加超额包被扣超 \$200。 |
| 24 | `PLAUD_AS_075` | ★1 | *"the device itself is good, but the subscription model ruins the experience... minutes run out very quickly."* | **硬件好评但一星**：老用户盛赞硬件本身好，但付费套餐分钟数极其不耐用，体验像“看表焦虑”。 |
| 25 | `PLAUD_AS_114` | ★1 | *"It took over a 12 emails to cancel this service. Avoid this service."* | 退订漏斗设置恶意摩擦（Dark Pattern），来回发 12 封邮件才取消成功。 |
| 26 | `PLAUD_AS_218` | ★1 | *"$189 for the device + fee = returning to store... had no idea that it had a monthly or annual fee attached."* | 售前未显著告知后续订阅费，花 \$189 买回硬件发现还要交年费，当场退货。 |
| 27 | `PLAUD_AS_298` | ★1 | *"offer a 3-day free trial, but I was charged right away $240... told me they couldn’t process a refund."* | 3 天免费试用变成当场秒扣 \$240 全年最高档且拒绝退款，引发极度负向口碑。 |

#### 组 F：必须被“脱水”剔除的无效噪音与非买家差评（3 条）
| 序号 | Review ID | 星级 | 真实英文核心原句摘录 | 中文脱水速览与工程归因笔记 |
| :---: | :--- | :---: | :--- | :--- |
| 28 | `PLAUD_AS_069` | ★1 | *"Garbage. Garbage"* | **纯情绪宣泄噪音**：全文仅重复骂“垃圾”，无任何归因线索，严禁 AI 强行脑补归类。 |
| 29 | `PLAUD_AS_232` | ★1 | *"This app appears to require that a separate (expensive!) hardware device be purchased..."* | **非目标买家噪音**：根本没买硬件的路人下载配套 App，抱怨必须买硬件才能用。 |
| 30 | `PLAUD_AS_261` | ★2 | *"downloaded the Plaud app but there is no option to record using your iPhone mic. Deleting"* | **非目标买家噪音**：白嫖党想拿硬件专属 App 当免费手机录音机用，发现不行怒给差评。 |

---

### 2. 经全量样本复核校准后的「5+1 二级归因标签树（v1.1 终审定稿：14+2=16 标签）」

> **校准记录（两轮防 Bad Case 前置手术）**：
> 1. **补齐硬件品控与机身交互盲区**：`HW_Build_Quality` 兜住“磁吸脱落、整机莫名停录、机身缺乏直观电量指示（如 `PLAUD_AS_157`）”等结构与品控问题。
> 2. **切断标签命名撞车（去 `Sync` 重名）**：按**数据流物理位置**严格切开：**「硬件卡片 ↔ 手机」归 `FW_Device_Connection`**，**「手机 App ↔ 外部文档/办公软件」归 `APP_Export_Integration`**。
> 3. **拆清客户端“改版倒退”与“新特性/多端适配缺失”**：全量排查 4 星与 3 星评价发现近 10 条诉求集中在“缺 iPad 横屏适配、缺深色模式、缺无障碍支持、缺俄语界面”（`034/038/168/216`），此类并非版本倒退，故新增 `APP_Feature_Adaptation` 专门承接，彻底消除归类纠结。
> 4. **补齐云端生成卡死与物流噪音兜底**：在 `AI_Summary_Hallucination` 中明确覆盖“云端总结/转写卡死生成失败”（`235/236`）；将第 2 个噪音标签升级为 `NOISE_Non_Product_Issue`，同时兜住“未买硬件路人误评”与“纯快递物流发货吐槽”（`202`）。

| 一级归属部门（修缮成本级） | 二级标准标签码（由外部配置卡动态加载） | 明确边界定义（什么情况打这个标？） |
| :--- | :--- | :--- |
| **1. 硬件结构与电源组**<br/>`HW_Physical`<br/>*(重开模/供应链整改，百万级)* | `HW_Battery_Power` | 电池续航虚标缩水、充不进电、必须插 USB 线才能开机工作 |
| | `HW_Build_Quality` | 磁吸/背夹佩戴脱落遗失、物理按键损坏、整机无故停录死机、机身缺电量显示等硬件设计/品控缺陷 |
| | `HW_Acoustic_Boundary` | VCS 振动传导物理局限（如戴 AirPods 蓝牙耳机无法录通话）、硬件收音距离/底噪硬伤 |
| **2. 固件连接与生态组**<br/>`FW_Connectivity`<br/>*(固件 OTA 升级可救)* | `FW_Device_Connection` | **【卡 ↔ 手机】** 蓝牙连接失败、录音传进手机极慢或频繁断连、新机扫码配网报错 |
| | `FW_Ecosystem_FindMy` | Apple `Find My` 防丢定位无法配对、官方固件生态认证被屏蔽 |
| **3. AI 语音与大模型组**<br/>`AI_Algorithm`<br/>*(算法与模型路由调优)* | `AI_Speaker_Label` | 持久声纹自动标人名功能被砍、多人会议分不清谁在说话（全标成 Speaker 1/2/3 或张冠李戴） |
| | `AI_ASR_Accuracy` | 语音转文字听错词、要求像机器人一样发音、夹杂外文乱码字符、小语种/专业术语识别差 |
| | `AI_Summary_Hallucination` | **无中生有捏造未发生的对话**（如通话末尾静音段脑补“不会游泳”）、长文摘要漏核心结论、云端生成转圈卡死报错 |
| **4. 客户端交互与工作流组**<br/>`APP_Workflow`<br/>*(App 双周发版快速止血)* | `APP_UI_Regression` | App 改版界面变复杂难用、首页强塞关不掉的日历横幅、升级清空自定义 Prompt/丢账号数据、频繁掉登录 |
| | `APP_Feature_Adaptation` | 缺少 iPad 大屏/横屏适配、缺深色模式（Dark Mode）、缺字体缩放/盲人无障碍、缺特定语种客户端界面语言 |
| | `APP_Export_Integration` | **【手机 ↔ 外部】** PDF 导出/打印残缺、禁复制全文、缺电脑端流转、Outlook/Autoflow 邮件等第三方集成失效 |
| **5. 商业化与客服运营组**<br/>`BIZ_Monetization`<br/>*(定价策略与售后整改)* | `BIZ_Paywall_Pricing` | 高价硬件叠加高昂年费抵触、套餐转写分钟数消耗太快、限制切换其他模型、售前未告知订阅费 |
| | `BIZ_Billing_Cancel` | 3 天免费试用当场秒扣 \$240 全款、超额重复扣费、退订需发十几封邮件等恶意挽留黑洞 |
| | `BIZ_Customer_Support` | 全程只有 AI 机器人客服兜圈子找不到真人、售后拒不退款或换回来的备机依然故障 |
| **🗑️ 脱水过滤噪音桶**<br/>`NOISE_Excluded`<br/>*(直接剔除，不进研发分母)* | `NOISE_Pure_Emotion` | 仅有辱骂或笼统情绪词、不含任何可定位的故障细节（如 `"Garbage. Garbage"`、`"Too glitchy"`） |
| | `NOISE_Non_Product_Issue` | **非软硬件研发噪音**：未购买实体硬件的路人误下 App 白嫖失败差评，或单纯吐槽快递物流发货慢 |

## 五、v1.0 范围裁剪清单（Scope Control）：做什么 vs 坚决砍掉什么

### 1. 一句话量化价值主张（Value Proposition）
> 面向**深圳软硬一体出海团队的硬件与 AI 产品经理**，在版本复盘或下一代改款立项前，将人工通读并拆解 **300~1,000 条海外多语种评论** 的耗时从 **16 小时（约 2 个工作日拉 Excel 手标）压缩至 3 分钟以内**；通过「AI 多标签拆解 + 代码级原文 ID 溯源核验 + 星级拖拽精算」，以 **0 幻觉造假**交付按修复成本分层的改款立项优先级清单。

* **为什么 Excel 关键词筛选干不了这活？（非上 AI 不可的铁证）**
  1. **语义反转陷阱**：如 `PLAUD_AS_002` 原文含 `"hardware"`，但实际是夸 *"The hardware is great"* 而痛骂 App 改版——关键词匹配会直接冤枉硬件组；
  2. **无关键词隐喻描述**：如 `PLAUD_AS_223` 全文未出现 `"hallucination"` 一词，而是描述“通话末尾静音段纪要写着某人不会游泳”，唯有大模型能读懂这是静音幻觉；
  3. **天然跨语种混杂**：美区评论池自然混入俄语（`PLAUD_AS_203`）、西语（`PLAUD_AS_263`）、韩语（`PLAUD_AS_204`），传统英文词表彻底失效。

### 2. v1.0 必做核心闭环（In-Scope：只保留最锋利的 3 个齿轮）
1. **脱水与一对多语义拆解**：自动剥离纯骂街（`NOISE_Pure_Emotion`）与非软硬件研发噪音（`NOISE_Non_Product_Issue`，含未买硬件路人与纯物流吐槽），将单条复合长评拆解为 $1 \sim N$ 张带二级标准标签的独立痛点证据卡。
2. **原文身份证强校验护栏**：Python 确定性代码核查 AI 提取的英文原句是否真实存在于对应 `review_id` 原文中，未通过核验的幻觉标签当场拦截降级。
3. **星级拖拽度精算与分层立项表**：完全由确定性数学公式统计各痛点真实频次与星级拖拽权重，按「短期发版止血（App/固件/运营）vs 下一代开模立项（硬件）」输出决策台。

### 3. 主动砍掉的 3 个典型伪需求（Out-of-Scope：拒绝做成“学生大作业”）

| 坚决砍掉的功能 | 为什么外行爱做？ | 为什么我们坚决砍掉？（商业 ROI 与能力边界思考） |
| :--- | :--- | :--- |
| **✂️ 伪需求 1：7×24 小时全网实时爬虫大屏与钉钉秒级报警** | 看起来技术栈很炫酷、界面像指挥中心 | **频次错配**：硬件开模周期是半年~一年，App 发版是双周，立项归因本质是**低频高价值批处理决策（Batch Decision）**，不是高频量化交易。把 80% 成本花在长期对抗平台反爬封号上，ROI 极惨。 |
| **✂️ 伪需求 2：AI 一键自动生成客服道歉信并群发回复** | 很多通用电商 SaaS 都有这个按钮 | **用户错位 + 往枪口上撞**：回差评是客服团队（CS）在工单系统里的活，不是研发 PM 的需求；且真实样本 `PLAUD_AS_062 / 084` 中海外用户最愤怒的恰恰是**“全拿 AI 客服套话敷衍我”**！ |
| **✂️ 伪需求 3：让大模型一键自动写出 5,000 字完整工程改款 PRD** | 以为“端到端全自动写文档”才叫 Copilot | **幻觉高危禁区**：大模型没有公司内部 **BOM 表**（物料成本清单）、不知道主板空间堆叠与苹果 MFi 认证卡点（如 `PLAUD_AS_247`），硬写出来的工程方案全是废话。Copilot 必须停在**“喂准证据链与优先级”**，工程拍板权留给人类 PM（*Human-in-the-Loop*）。 |

---

## 💡 白盒核心概念速查卡（已解锁）
- **VoC**（*Voice of the Customer*，客户之声）：用户在评论区、论坛、客服工单里留下的真实原声反馈。
- **PRD**（*Product Requirements Document*，产品需求文档）：产品经理交付给软硬件工程师的“立项施工图纸”。
- **OTA**（*Over-The-Air*，空中下载升级）：不用召回硬件，直接通过网络推送底层固件补丁修 Bug（零硬件开模成本）。
- **ASR & Speaker Diarization**：语音转文字 & 说话人分离（AI 录音产品的两大核心底层指标）。
- **JSON**（*JavaScript Object Notation*）：由 `{ "字段名": "具体值" }` 组成的结构化文本档案袋，是代码与大模型交互的标准契约语言。
- **MECE 原则**（*Mutually Exclusive, Collectively Exhaustive*）：麦肯锡经典结构化拆解法——“相互独立（不重叠打架）、完全穷尽（无遗漏死角）”。
- **Multi-Label（多标签一对多归因）**：允许同一条复合长评同时命中多个独立痛点标签，防止信息丢失。
- **BOM**（*Bill of Materials*，物料清单）：硬件制造中每一颗芯片、外壳、磁铁的采购成本明细表。
- **Human-in-the-Loop（人在回路）**：明确划定 AI 辅助边界，高风险商业与工程最终拍板权必须保留给人类专家。
