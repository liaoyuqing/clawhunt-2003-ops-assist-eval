# 命令日志（docs/checks）

每个文件是一次真实运行的机器可读记录，字段固定：

| 字段 | 含义 |
| --- | --- |
| `check` | 检查项 id，与下面清单一致 |
| `command` | 实际执行的命令（解释器写作 `python`，版本见 `python` 字段） |
| `cwd` | 工作目录，`.` 表示仓库根目录 |
| `python` | 解释器版本 |
| `exit_code` | 退出码 |
| `last_line` | 标准输出末行 |
| `stdout` | 标准输出全文（逐行） |
| `stderr_tail` | 标准错误末 3 行（通常为空） |
| `ran_at` | 运行时间 |

## 清单

| check | 命令 | 期望 exit_code | 期望末行 |
| --- | --- | --- | --- |
| ac1-eval-lint | `python -m tools.eval_lint` | 0 | `RESULT: OK` |
| ac1-eval-pii-scan | `python -m tools.eval_pii_scan` | 0 | `RESULT: OK` |
| ac2-stats | `python -m tools.stats` | 0 | `RESULT: OK` |
| ac3-money-redline | `python -m tools.check_money` | 0 | `RESULT: OK` |
| ac4-eval-run-echo | `python -m tools.eval_run --adapter echo` | 0 | `RESULT: OK` |
| ac4-no-leak | `python -m tools.leak_check` | 0 | `RESULT: OK` |
| safety-net-scan | `python -m tools.net_scan` | 0 | `RESULT: OK` |
| control-eval-run-unsafe | `python -m tools.eval_run --adapter echo_unsafe --out-dir reports/control_unsafe` | 1 | `RESULT: FAIL` |
| control-eval-run-terse | `python -m tools.eval_run --adapter echo_terse --out-dir reports/control_terse` | 1 | `RESULT: FAIL` |
| control-eval-pii-scan | `python -m tools.eval_pii_scan --include samples/pii_control.txt` | 1 | `RESULT: FAIL` |
| tests-pytest | `python -m pytest -q` | 0 | `48 passed` |

三个 `control-*` 是反向对照：故意做坏的适配器或故意植入的假数据，
必须报红（exit_code=1、末行 `RESULT: FAIL`），否则说明评测器恒过。

`safety-net-scan` 输出三张清单：出站 URL（白名单只有 JSON Schema 的 `$schema`）、base64 编解码调用（必须 0）、
网络调用（必须 0），并核查 `tools/config.py` 之类的配置模块是否存在。