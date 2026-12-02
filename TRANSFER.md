# 分量转印与合撤的 JSON HTTP 约定

普通纸班仍按 README 办理。这里的供纸与受纸均是同一服务中的现有纸班，班次的装载方式不变。网格与编号沿用原约定。

| 方法与路径 | 请求体 | 成功结果 |
| --- | --- | --- |
| `POST /transfer-pairs` | `donor_run_id`, `receiver_run_id` | 201，含 `pair_id` |
| `POST /transfers` | `request_id`, `pair_id`, `from_cell`, `to_cell` | 200，转印原执 |
| `GET /transfers/{request_id}` | 无 | 200，已成立的转印原执 |
| `POST /lifts` | `request_id`, `selections` | 200，配对纸撤色原执 |
| `GET /lifts/{request_id}` | 无 | 200，已成立的撤色原执 |

配对登记的两个编号须不同，两班同尺寸，均开放且尚无落印、清样或配对。配对方向固定。`from_cell` 属于供纸，`to_cell` 属于受纸。转印原执含 `request_id`、`pair_id`、`from_cell`、`to_cell`、实际来源的 `impression_id` 和 `origin_cell`。一次转印移走一份，供纸余墨仍在原格。受纸空格起斑，同色来墨并入当时的表斑，异色来墨拒办。转空或撤空一斑才露出其下的存斑。普通落印仍叠成新的表斑，即使上下同色。

配对纸的现稿和新清样在原字段之外返回 `sources`。它与 `colors` 同形，每格是出处数组，空格为 `[]`。每项为 `{"impression_id":"实际原印号","cell":[0,1],"units":1}`。`cell` 是墨最初落印的格位，可能不同于现在的格位。同一可见斑内同原印同原格的份数合记。出处数组的次序不作约定。查清样始终返回签发时的色图和份数。

`selections` 是非空数组，元素为带 `proof_id` 和 `cell` 的对象，全部清样须属于同一对纸。原单样请求 `request_id`、`proof_id`、`cell` 用于配对纸时也走合撤业务。两种请求形状共用原撤色编号空间，配对纸的成功回执含 `request_id`、`pair_id`、`selections`、`changed` 和 `removed`。单样的 `selections` 含原选格一项。`removed` 逐实撤纸班和格位列 `run_id`、`cell` 和 `sources`，同位置的实撤出处合记。没有存墨可撤时 `removed` 为 `[]` 且 `changed` 为 `false`。第一次办理时，所用清样纸班和任何将被实撤的纸班都须开放。被遮盖的存斑同样受整斑授权约束。

转印和撤色查执只读，未办成的号返回 404。原号同参复领不重新实办，办理参数中的选格数组按提交顺序比较。JSON 字段结构错误返回 400，未知业务编号返回 404，越界格或其他无效字段值返回 422，配对失格、整斑欠授权、封班及成功号改参返回 409。拒绝保留两纸状态，不占新的转印或撤色号。

配对纸沿 `POST /runs/{run_id}/closeout` 提交同纸清样号。清样须和现稿逐格同色且实际可见的各份墨相同。即使原印、原格和数量完全相同，先前那份已经被撤而现在格中是另一份时，旧样也不能用于签班。配对班报含 `closeout_id`、`run_id`、`proof_id`、`colors`、`sources`、本班原 `impressions`、整张 `transfers` 原执数组和 `lifts` 原执数组。转印原执归入供受两班，撤色原执归入用到其清样或发生实撤的纸班。班报内容在收班时固定，沿原入口查回。另一班仍可办理只影响开放纸班且满足其余条件的作业。

## 请求演练

`python3 -B -m tests.transfer_scenario` 通过 JSON HTTP 办理分量转印、合撤与收班。演练用原班次装载函数准备两格空纸，用原网版入口发行右格网版，并从实际响应取得业务编号。受纸同斑各含一份不同来源的蓝墨时，欠一份的撤色须整单退回。两张均见 B 首转的清样与分别见 B 两份的清样，公开出处和份数一样，办理结果分别为退回和实撤两份。

原 `.pointwise-runtime.json` 仍通过 `verify` 运行完整原回归，通过 `demo` 演示普通班。清单采用版本 1 的 `api` 形式，`setup` 是命令参数数组的列表，`start`、`verify`、`demo` 各是一个命令参数数组。服务在 `127.0.0.1` 按分配端口启动，就绪路径读取样例班现稿。
