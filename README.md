# 榆桥丝网印刷工坊试印服务

制版员发布带整数格遮罩的网版，印工登记落印，校样员签发固定清样，带班员按清样与实际作业记录收班。服务使用 Python 3.11 标准库和本机 SQLite，监听 `127.0.0.1`。

## 启动与核验

在项目根运行：

```sh
python3 -B -m printing.bootstrap workshop.sqlite
python3 -B -m printing.http workshop.sqlite --port 8080
```

固定样例班次为 `demo-run`，尺寸为一行两列。`demo-point` 覆盖左格，`demo-strip` 覆盖两格。两版均允许 `red` 和 `blue`。再次装载同一样例会保留已发行网版、作业记录和封班状态。演示使用临时数据库和本机临时端口，独立于手工启动的服务。

```sh
python3 -B check_project.py
python3 -B -m tests.test_workflow
```

`check_project.py` 由运行环境提供。也可用 `python3 -B -m unittest discover` 从项目根发现完整套件。`fixtures/workday.json` 是演示请求顺序，后一步引用前一步实际取得的业务号。

## JSON HTTP

路径中的编号为字符串。POST 发送 JSON 对象，签清样发送 `{}`。返回体也是 JSON 对象。行、列从零开始，格位用 `[行, 列]`，网格尺寸为正整数。遮罩格和允许色按集合保存，允许空遮罩，允许色至少有一个非空白字符串。墨色按原字符串精确匹配。

| 方法和路径 | 请求体 | 成功结果 |
| --- | --- | --- |
| `POST /stencils` | `rows`, `cols`, `mask`, `palette` | 201，固定 `stencil_id` 及尺寸、遮罩、允许色 |
| `POST /runs/{run_id}/impressions` | `stencil_id`, `ink` | 201，`impression_id`, `run_id`, `stencil_id`, `ink`, `cells`, `sequence` |
| `GET /runs/{run_id}/current` | 无 | 200，`run_id`, `colors` |
| `POST /runs/{run_id}/proofs` | `{}` | 201，`proof_id`, `run_id`, `colors` |
| `GET /proofs/{proof_id}` | 无 | 200，原清样 |
| `POST /lifts` | `request_id`, `proof_id`, `cell` | 200，原请求信息、`run_id`, `target_impression_id`, `changed` |
| `GET /lifts/{request_id}` | 无 | 200，原撤色回执 |
| `POST /runs/{run_id}/closeout` | `proof_id` | 200，`closeout_id`, `run_id`, `proof_id`, `colors`, `impressions`, `lifts`, `removed_cells` |
| `GET /closeouts/{closeout_id}` | 无 | 200，原收班件 |

公开编号接受 1–80 个 ASCII 字母、数字、连字符或下划线，首字符为字母或数字。网版按发行号固定，试印时由服务按号装载整版。网版行数和列数需分别与班次一致，落印覆盖取自该版原遮罩。

`colors` 是完整的行列数组，空格用 `null`。每次受理都为本班增加一笔原印，即使网版和墨色完全相同。每格以尚未在该格撤除、受理序最大的原印显示。清样固定签发时的画面和可见出处，签发后补印或撤色不改旧清样。

撤色格须位于所选清样内。回执中的 `target_impression_id` 来自该清样所选格，且效果只作用于该原印的这一格。清样空格返回空目标和 `changed: false`。原目标已撤时返回相同目标和 `changed: false`。同请求号、同清样和同格复领原回执，同号改清样或改格返回冲突。撤除与回执在一次事务中保存。

收班比对同班清样和现稿的逐格颜色及出处。若有效作业使画面和出处都恢复，原清样可用于收班。收班保留按实际受理序排列的所有原印和已办撤色，包括隐藏原印、撤尽的原印及无变更回执。`removed_cells` 按变更回执顺序列出 `impression_id` 和 `cell`。收班与封班在一次事务提交。封班后可查旧件、原号同参复领撤色及收班，新落印、新清样和新撤色返回冲突。

错误体含 `error` 和 `message`。400 表示 JSON 或字段结构错误，404 表示原号或路径不存在，409 表示请求号冲突、封班或清样不合收班条件，422 表示格位、网版、墨色或其他业务输入非法。存储错误返回 500，当前操作随事务回滚。HTTP 请求体最多 1 MiB。
