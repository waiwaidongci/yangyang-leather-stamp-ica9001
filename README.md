# 皮面压花试样混叠分离与复压

栖屿皮具打样间三人校样组，负责不同皮料批次的标章压花样片的纯后端工作流。校样员在同规格标章样片上读中心与边缘深度及纹路明暗。每项读数相互串扰，混在一张红绿表时调整方向有歧义，连续返压同一料批又耗尽台位。向压花校样台发布每片主偏差成分和建议优先比对的读数，按复压台位容量跨材料批次排样。

## 本机启动

```bash
cp .env.example .env
python3 -c 'import pathlib,secrets; p=pathlib.Path(".env"); s=p.read_text(); p.write_text(s.replace("replace-with-a-random-string-of-32-or-more-characters",secrets.token_hex(32))); p.chmod(0o600)'
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18330/healthz
curl --fail http://127.0.0.1:18330/api/workflow
```

直接访问 API 使用端口 19330，通过网关使用 18330，PostgreSQL 映射至 17830。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `qiyu-leather-relief-R31.csv` 的合成观测及三种角色。拟合批 `qiyu-leather-relief-R31-fitting.csv`（QY-01 至 QY-06）与盲样批 `qiyu-leather-relief-R31-blind.csv`（QY-07、QY-08）分皮取材，盲样批已登记为同名的盲样批次。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-leather-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、封存模型、领样、补录裁皮、浏览并下载已发布产物 |
| reviewer | 审核门槛、首度揭分、记录最终结论、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要、盲样比分和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/leather-emboss-coupons` 定位 `qiyu-leather-relief-R31.csv`。自有批次通过 `POST /api/leather-emboss-coupons` 以名称和 JSON 行导入。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。该结果的 `handoff.review_ids` 列出待复核项。
5. 审核员检查 FastICA 独立成分分析 指标 `holdout_separation_gain`。门槛为 ≥ 0.025，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18330/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-leather-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 容量约束交接

审批通过后，`GET /api/runs/{id}/release/leather-coupon-reprints?capacity=5` 生成本班次计划。
容量接受 0–500 的整数。容量为 0 时交接项为空，同时保留本批的需求摘要。下游可用返回的输入 SHA-256 定位源批次。

栖屿打样间上报八个皮料批次的压花样片，种子 `qiyu-leather-relief-R31.csv` 含 180 张试片和四种读取值。值班员先按读数上传样片，再审核成分读数映射，最后给重复压花台发待复压样片和同料参考片。

模型对拟合集中心化、缩放，FastICA 通过白化和非高斯对比求三个独立成分。原始和分离后的依赖度分别采用留出样片各信号中心化绝对振幅之间的平均绝对相关系数，报告依赖度差值作为诊断门槛。固定样本划分顺序与模型种子。成分按主要贡献读数固定顺序，该读数的加载方向固定为正。最大成分强度超过拟合分位数时要求复压。常数列、秩不足、收敛失败和留出缺少变异均导致计算失败。成分加载用于提示优先复读哪一通道，生产校样员负责判断具体偏差来源。

`capacity` 计复压样片数。优先给不同皮料批次、不同偏差成分。同料优先找低强度的同成分样片作为参考，同料同成分不足时使用同料常规片。参考不足时清单仍出具并将参考编号留空。

可用容量 0、5 检查清单，以及使用不变深度输入验证失败。验收时对照样片号验证打乱输入行不改变结果。

## 整批盲样选模型

拟合片与盲样分皮取材：拟合批不含盲样所在的皮料批。运行成功后，其模型在首度揭分前封存到同一盲样批同场比分。

| 步骤 | 接口 | 权限 |
|---|---|---|
| 登记盲样批 | `POST /api/blind-coupon-batches` | analyst |
| 封存模型 | `POST /api/blind-coupon-batches/{id}/seals` | analyst |
| 首度揭分 | `POST /api/blind-coupon-batches/{id}/reveal` | reviewer |
| 查看比分 | `GET /api/blind-coupon-batches/{id}/selection` | 任意登录角色 |
| 领复压样片 | `POST /api/blind-coupon-batches/{id}/issues?capacity=5` | analyst |
| 回读领样记录 | `GET /api/blind-coupon-batches/{id}/issues` | 任意登录角色 |
| 补录裁皮 | `POST /api/coupon-cuts` | analyst |

封存的模型不再重拟合，直接以运行时的模型对整批盲样打分，报告 `blind_separation_gain`。门槛同为 ≥ 0.025，达标的取最高分；最高分并列则状态为 `deferred`，此时领样返回 409 `selection_deferred`。封存与揭分共用一条确认序号，同一批上后确认的封存不进入本场比分；揭过分后的盲样批拒绝新模型。

晚到的裁皮记录若证实某模型的拟合样片来自盲样原皮，则撤销该模型，其余模型按原场成绩递补，不重新打分。已被撤销的模型在揭分前已封存也同样处理。领样时把当时生效的模型写入领样记录，之后递补只影响新领的样片；`GET .../issues` 可逐条回读每次领样使用的 `run_id` 与 `seal_id`。已领出的样片仍按领用时的模型执行。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `hide_lot` | 类别字符串 |
| `center_depth_mm` | 0–4 |
| `edge_depth_mm` | 0–4 |
| `ridge_contrast` | 0–100 |
| `gap_shadow` | 0–100 |

调优字段为 `review_quantile`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛、盲样比分、选择规则和样本。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发使用 Python 3.11.2，容器构建时验证补丁版本。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
