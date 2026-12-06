# 水文水资源监测系统

水文工程师、测站值守员和数据分析师共同管理水文测站的流量水位监测，记录水质采样数据和洪水预警，核验报汛数据后编制水资源公报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/CustodyView.vue        校准器材代管交接两窗口（交接/接班）
│   ├── src/data/modules.ts              20个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/custody.py   代管交接/演练备料专用接口（两窗口）
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/custody.py  代管交接与演练备料领域规则
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库、示例数据与旧库迁移
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 测站登记 | `station_register` | 测站档案 | 测站编号、测站名称、所在流域 |
| 水位监测 | `water_level` | 水位数据 | 关联测站、水位值、警戒水位 |
| 流量监测 | `flow_rate` | 流量数据 | 关联测站、流量值、流速 |
| 雨量监测 | `rainfall_monitor` | 雨量数据 | 关联测站、时段雨量、日雨量 |
| 水质监测 | `water_quality` | 水质数据 | 采样断面、采样深度、水温 |
| 泥沙测验 | `sediment_test` | 泥沙数据 | 关联测站、含沙量、输沙率 |
| 洪水预警 | `flood_warning` | 预警信息 | 预警编号、影响流域、预警等级 |
| 报汛电报 | `report_telegram` | 报汛档案 | 发报测站、发报时间、水情要素 |
| 仪器校准 | `instrument_calib` | 校准记录 | 仪器名称、仪器编号、校准参数、当前保管人、合格凭据、实物状态、送检单号 |
| 校准器材代管交接 | `calib_handover` | 代管交接单 | 交接单号、送检单号、实物领回凭据、旧/新保管人、签返核销、接收回执 |
| 应急演练备料 | `drill_material` | 演练备料单 | 备料单号、申请器材、校准记录、实际领用人、领用凭据、当前保管人、合格凭据 |
| 地下水监测 | `groundwater_level` | 地下水位 | 监测井号、井位坐标、地下水埋深 |
| 水资源公报 | `water_resource` | 公报档案 | 公报年份、公报范围、水资源量 |
| 水库运行 | `reservoir_oper` | 调度档案 | 水库名称、库水位、库容 |
| 流域调查 | `basin_survey` | 调查报告 | 调查流域、调查内容、地貌特征 |
| 应急演练 | `emergency_drill` | 演练记录 | 演练方案、参与单位、演练科目 |
| 资料整编 | `hydrology_archive` | 整编档案 | 整编年度、整编项目、原始数据 |
| 污染事件 | `pollution_event` | 事件档案 | 事件编号、发生河段、污染物 |
| 经费预算 | `expend_budget` | 预算台账 | 预算项目、预算年度、预算金额 |
| 公众服务 | `public_service` | 服务记录 | 服务内容、服务对象、服务方式 |

## 校准器材代管交接与演练备料

仪器校准缺代管交接环节，新增两个班组各自可操作的入口，前端在「校准器材代管交接」页（`/calib_custody`）分三个页签：

- **交接窗口（旧保管人）**：提交送检器材交接，凭其签署的实物领回凭据从旧票办理实际领回，核销同一次检定的实物签返。
- **接班窗口（新保管人）**：签接收回执转接保管责任，并受理应急演练备料申请、正式领用与归还结清。
- **备料设备视图**：同屏看到仍在检的 C6 与已合格备用设备的当前保管人、合格凭据和领用资格。

领域规则（见 `backend/app/services/custody.py`）：

- 同一次检定的实物签返**只能核销一次**；重复在交接窗口提交时返回「已领取」原因，重复在接班窗口提交时返回「已转接」原因，全部幂等。
- 未判合格、实物仍在检或已被演练占用的器材**无法被应急演练正式领用**，受理时驳回并保留拦截原因。
- 演练备料依据校准回执结清实际领用与退还；归还器材时可查出实际保管人与送检记录。
- 重新打开校准档（`GET /api/custody/archive/{校准记录id}`）可同时查送检原单与实际领回人；未合格备用件显示为不可领用。
- 跨模块写操作在单个 `BEGIN IMMEDIATE` 事务内读改写，两窗口并发时只有一个有资格的入口能办结。

专用接口前缀 `/api/custody`：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/handover/queue` | 交接单队列及关联校准档案 |
| POST | `/handover/submit` | 交接窗口提交送检器材交接 |
| POST | `/handover/redeem` | 凭实物领回凭据办实际领回（核销签返，仅一次） |
| POST | `/handover/accept` | 接班窗口签接收回执、转接保管责任 |
| GET | `/drill/equipment` | 备料设备视图（保管人/合格凭据/拦截原因） |
| GET | `/drill/materials` | 演练备料单队列 |
| POST | `/drill/apply` | 登记演练备料申请 |
| POST | `/drill/issue` | 受理领用（不合格/在检则驳回） |
| POST | `/drill/return` | 归还并依据校准回执结清 |
| GET | `/drill/materials/{id}` | 实际保管人与送检记录追溯 |
| GET | `/archive/{calib_id}` | 校准档：送检原单与实际领回人同查 |

后端场景测试：`cd backend && PYTHONPATH=. .venv/bin/python tests/test_custody_scenario.py`。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
