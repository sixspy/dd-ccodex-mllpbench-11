# MLLPBench 医院 HL7/MLLP 接口机母仓

**所属领域**：系统与存储 · 畸形字节流对抗编解码  
**场景**：住院系统集成 · HL7 v2 文本经 MLLP 帧界（`0x0B` … `0x1C 0x0D`）进出；消息**落地册**与**拒收廊**分轨。

与 `50-walseg`（WAL 页式段卷）、`pulsegrid` / `ribwave` / `drumcan` 线**架构正交**：本仓不使用 WAL 页或槽本，切口通过 **段型目录**（`seg_catalog/segments/<段型>/`）发现登记。

## 一键起栈

```bash
docker compose up -d --build
```

浏览器打开：`http://127.0.0.1:15436/`  
默认值班账号：`mllp01` / `mllp01`

## 本地开发（秒级 pytest）

```powershell
cd projects/51-mllpbench
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
$env:PYTHONPATH="backend"
$env:MLLPBENCH_DB="data/mllpbench.sqlite"
$env:MLLPBENCH_FIXTURES="fixtures"
uvicorn mllpbench.app:app --host 127.0.0.1 --port 15426
```

另开终端：

```powershell
pytest -q
python scripts/count_loc.py
```

## 目录要点

| 路径 | 说明 |
| --- | --- |
| `backend/mllpbench/framing/` | MLLP 编解码与字节流扫描 |
| `backend/mllpbench/hl7/` | 段扫描、转义、校验 |
| `backend/mllpbench/router/` | 院内路由档案与环检测 |
| `backend/mllpbench/ledger/` | 落地册 / 拒收廊 / 归档读 |
| `backend/mllpbench/seg_catalog/` | **段型目录**切口登记（15 空桩） |
| `static/` | Vue3 控制台：入站大厅、落地册、拒收廊、段型目录 |
| `fixtures/` | 患者名册、归档 HL7 样本 |

## 环境变量

- `MLLPBENCH_DB`：SQLite 路径（默认 `data/mllpbench.sqlite`）
- `MLLPBENCH_FIXTURES`：种子目录（默认 `fixtures`）

## 切口空桩（段型目录）

共 15 个 slug，见 `ops/plans/50-52_系统存储_畸形字节流_三仓切口规划.md` 中 `51-mllpbench` 表；默认 `wired()` 为 `false`，供后续功能题埋雷。已接线：`ACK/nack_green`（切口 11，甲路径）。

## 切口 11 · 核心 NACK 禁亮可签收绿（甲路径）

HIS 核心回传的 `MSA` 明确否定码（`AE/AR/CE/CR`）由 `ack/judge.py` 判定，
处理口径固定为 **甲路径 `hard_reject`**，接口机不得摇摆：

- 携带否定码的 MLLP 帧**当场硬拒**，不写入落地册（行数零增），不留重放载荷；
- 父医嘱的签收灯由 `signoff=unsigned` **立即转为 `nacked`（红灯）**；
- 拒收廊记一条 `kind=core_nack` 审计，封存原始应答字节、错误码与附言；
- 同控制号重复 NACK 幂等：不新增册行、不重复审计、不把灯重新点亮；
- 只有父消息已落地且收到 `AA/CA` 时才会出现 `signoff=signed`（绿灯）；
  绿灯一旦被 NACK 熄灭，后续迟到的肯定码也不得再点亮。

签收灯唯一口径来自后端 `signoff` 字段（`/api/messages`、`/api/signoff/lamp`），
前端不再自行推导绿灯。三处验收面：应答判定（`ack_verdict`）、
签收灯（`lamp`）、拒收廊（`core_nack` 审计）必须同时达标。

复现样本：`fixtures/nack/ML-NAK-11.order.mllp` 与 `ML-NAK-11.nack.mllp`
（完整 MLLP 字节流，可直接 POST 到 `/api/ingest/bytes`）。
