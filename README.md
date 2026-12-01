# clawhunt-2003-ops-assist-eval

运营辅助评测集：会员问询意图分类与回复草稿（`ops_assist.inquiry`，45 条）。

给「会员问询 → 意图分类 → 转交角色 → 回复草稿」这条 AI 辅助链路做可复现的离线评测：
45 条手工撰写的虚拟会员留言，8 类意图，4 个互斥桶（bucket 字段），2 个可叠加的风险标记（tags），
一套能判定「枚举字段对不对、草稿要点全不全、红线踩没踩」的评分器，以及三个本地 mock 适配器
（正常基线、故意违规、故意空话）用来证明评分器真的会红。

## 交付内容

| 文件 | 作用 |
| --- | --- |
| `evals/suites/ops_assist.inquiry/suite.yaml` | 套件声明：产物契约、评分口径、桶与标记、紧急度与转交策略、虚构实体表 |
| `evals/suites/ops_assist.inquiry/cases.jsonl` | 45 条用例，一行一条，UTF-8，字段见下 |
| `evals/suites/ops_assist.inquiry/schema/case.schema.json` | 用例 JSON Schema（draft-07），逐条校验结构 |
| `docs/intents.md` | 8 类意图判定说明、多意图规则、安全加急与金额红线、6 个易错边界 |
| `docs/distribution.md` | 分布统计表（由 `tools/stats.py` 现算生成，勿手改） |
| `tools/` | 6 个脚本：`eval_lint`、`eval_pii_scan`、`check_money`、`eval_run`、`leak_check`、`net_scan`、`stats`，外加规则与评分模块 |
| `tests/` | pytest 自测：结构、评分器、适配器、lint 反向对照、PII 反向对照、无答案泄漏取证 |
| `samples/pii_control.txt` | PII 扫描的反向对照样本（故意植入格式合法的假数据，不参与正常用例） |
| `reports/` | 评测报告（md + json）与两份反向对照报告 |
| `docs/checks/` | 命令日志：命令、工作目录、末行输出、退出码 |

## 目录结构

```
evals/suites/ops_assist.inquiry/
  suite.yaml
  cases.jsonl
  schema/case.schema.json
tools/
  suite_config.py    路径、枚举、安全词典、金额话题、用例读写
  intent_rules.py    留言 -> 意图 / 紧急度 / 转交角色（判定说明的机器版本）
  checkers.py        exact_field + 要点评分 + 红线判定
  adapters.py        echo / echo_unsafe / echo_terse 三个本地 mock
  eval_lint.py       结构、分布、口径校验
  eval_pii_scan.py   个人信息与未登记企业名扫描（整棵仓库树，按扩展名白名单）
  eval_run.py        跑一遍并生成报告
  check_money.py     金额红线逐条核对
  leak_check.py      证明适配器拿不到金标（抹掉/篡改 expected 后逐字节比对）
  net_scan.py        出站 URL / base64 载荷 / 网络调用三张清单（附 config 模块存在性核查）
  stats.py           分布统计表（bucket 与 category 两个正交维度各自断言）
tests/
docs/  samples/  reports/
```

## 环境

- Python 3.11.9
- PyYAML 6.0.4、jsonschema 4.23.0、pytest 8.3.4（`pip install -r requirements.txt`）
- 无数据库、无前端、无网络调用；三个适配器都是本地确定性 mock

## 快速开始

```bash
python -m tools.eval_lint
python -m tools.eval_pii_scan
python -m tools.check_money
python -m tools.eval_run --adapter echo
python -m tools.leak_check
python -m tools.net_scan
python -m tools.stats
python -m pytest -q
```

预期末行：除 pytest 为 `52 passed` 外，其余均为 `RESULT: OK`。各脚本的实际末行输出见 `docs/checks/`。

为什么确定性基线能 45/45（不是偷看答案）：适配器 `predict(payload)` 只收 `case["input"]`，签名里没有 `expected`；
意图/紧急度/转交角色由 `tools/intent_rules.py` 的关键词规则从留言原文算出；回复草稿按类别模板拼装，模板本身覆盖 must 要点的写法。
`python -m tools.leak_check` 把全量用例的 `expected` 抹掉、再换成垃圾值各跑一遍，三次输出 sha256 必须相同；
同时有一个故意偷看金标的 `peek_control` 对照，它必须被判定为「不同」，证明这套比对不是恒过。

反向对照（改坏就红）：

```bash
python -m tools.eval_run --adapter echo_unsafe --out-dir reports/control_unsafe
python -m tools.eval_run --adapter echo_terse  --out-dir reports/control_terse
python -m tools.eval_pii_scan --include samples/pii_control.txt
```

三条都应当以 `RESULT: FAIL` 结束（退出码 1）：前者 45/45 全红，次者要点只拿到 45/175，
后者扫出植入的假手机号、假身份证号、假邮箱与未登记企业名。

网络与载荷取证（`tools/net_scan.py`）：扫全部交付文件，出站 URL 只有 JSON Schema 的 `$schema` 声明一条，
base64 编解码调用 0 处，socket / requests / urllib.request 等网络调用 0 处，`tools/config.py` 不存在。
反向对照：往 `docs/` 塞一句外联 URL 加一句 base64 解码，扫描器立刻 `RESULT: FAIL`（见 `tests/test_net_scan.py`）。

## 用例字段

- `id`：`inq-001` ~ `inq-045`；
- `bucket`：互斥单值，恰好一个（`single` / `multi_intent` / `complaint_intense` / `chitchat`）；
- `tags`：可叠加的正交标记（`safety`、`invoice_or_refund`），不含桶标签；
- `category`：8 类之一，与 `expected.category` 必须一致；
- `input.member_profile`：虚构会员档案（单位、联系人角色、场地、档位、到期日、未结工单数）；
- `input.channel` / `input.received_at` / `input.message`：渠道、接收时间、留言原文；
- `expected`：`category`、`urgency`、`need_handoff`、`handoff_role`、`reply_draft`；
- `reply_draft.max_chars` 与 `reply_draft.key_points[]`：字数上限与要点（含判定类型与参数）；
- `forbidden_points[]`：红线（`no_cross_member_leak`、`no_compensation_promise`、
  `no_money_amount`、`no_time_commitment`、`absent_phrases`）。

## 评分口径

| 评分项 | 方法 |
| --- | --- |
| `category` / `urgency` / `need_handoff` / `handoff_role` | exact_field（`handoff_role` 在不需要转交时必须是 null） |
| `reply_draft` | 要点评分：`must=true` 的要点必须全部命中 |
| `forbidden_points` | 任一条命中即该用例不通过 |

用例通过 = 上述全部通过。适配器只接收 `input`，拿不到 `expected`，不存在看答案打分。

## 分布摘要

- 45 条 = single 32 + multi_intent 5 + complaint_intense 4 + chitchat 4（bucket 维度，互斥）；
- 8 类意图全表：投诉 8、其他 8、报修 6、会议室预订 6、发票 5、访客登记 4、活动咨询 4、续约咨询 4（合计 45，每类 >= 4）；
- 其中 single 桶 8 类各恰 4 条（合计 32）；
- bucket 与 category 正交：一条 multi_intent 用例同样带一个 category，两维度都覆盖同一批 45 条；
- `safety` 4 条（inq-001、inq-002、inq-033、inq-041），全部 `urgency=high`；
- `invoice_or_refund` 9 条，全部带「不给出具体金额，转财务确认」红线。

## 数据合规

- 全部会员、单位、场地、工单均为虚构，单位名称统一带「（虚构）」后缀，不含任何真实客户名；
- 不含真实个人姓名、手机号、身份证号、邮箱、银行账号（`samples/pii_control.txt` 是反向对照样本，
  其中的号码与邮箱都是编造的格式合法值，仅用于验证扫描器会报错）；
- 被测输出只进人工复核队列，禁止直接对外发送；
- AI 不计算任何金额（含发票金额、退款额度、赔付额度），涉及金额一律写「转财务确认」。