---
name: bohrium-project
compatibility: "需要 bohr CLI（npm 包 @dptech-corp/bohr-cli）；本 Skill 按 2.9.68 核验。账户操作需要 Bohrium 身份和网络访问。"
description: "通过 bohr project 查询、创建或删除项目，并查询成员、预算与支出；为数据集、文件、计算任务、节点、镜像、Notebook 或 Sandbox 确定项目 ID 与归属。"
---

<a id="bohrium-project"></a>

# Bohrium 项目

## 按任务选择路径

| 目标 | 路径 |
|---|---|
| 选择计算或存储归属 | 列表 → 查看项目及成员 → 将准确项目 ID 交给下游 |
| 按限额创建项目 | 确认名称和限额 → 创建 → 用 list 和 get 定位新项目 |
| 删除项目 | 检查成员及依赖 → 准确目标授权 → 删除并核实 |

## 工作流：创建资源前先确定项目

1. 列出项目，以 `data.items[].id` 选择，再查看该 ID 的详情和成员：

```bash
bohr project list -o json
bohr project get <project_id> -o json
bohr project members <project_id> -o json
```

2. 核对返回的身份和归属，不能仅按可能重名的显示名称选择。成员 user ID 不是 project ID。先创建时查看实际响应；它是上游数据，不能保证固定 `data.projectId`。按预期的唯一名称重新列出，并用 `get` 核实后再继续。
3. 将同一项目 ID 交给各资源操作：

| 消费者 | 项目输入 |
|---|---|
| Dataset create | `--pid <project_id>` |
| Job submit／Node create／Image build | `--project-id <project_id>` |
| 项目共享盘 File 操作 | `share/... --project-id <project_id>` |

4. 完成标准是已确认项目与资源的绑定，项目列表成功还不够。继续遵守下游 Skill 的费用和写入规则。详情失败时，先区分权限、网络或上游结果不完整与项目缺失，再选择或创建替代项目。

在 Dataset、File、Job、Node、Image、Notebook 或 Sandbox 流程使用项目之前，先确定项目及其 ID：

```bash
bohr project list -o json
bohr project get <project_id> -o json
bohr project members <project_id> -o json
```

项目命令当前免费。create 是写操作：

```bash
bohr project create --name research-project -o json
```

`--total-cost-limit` 和 `--month-cost-limit` 以元为单位，仅记录到项目中，不启用或执行项目预算约束；传入这些参数后，新项目的 `setBudget` 仍为 false。实际生效的预算需要在网页项目页面设置，CLI 不能设置。不能因为传了这些参数就告诉用户预算已生效。保留创建返回的项目 ID；项目名称、成员用户 ID 和项目 ID 不能互换。

读取已有项目预算时，先查看开关，再查看金额：`setBudget` 对应 `budget`，`setMemberBudget` 对应 `memberBudget`。开关关闭时，已存金额不生效。金额单位为分（1/100 元）。`totalCost`、`userCost` 是累计支出，不按月重置，也不因退款减少。开关启用时，平台分别比较 `totalCost` 与 `budget`、`userCost` 与 `memberBudget`；项目剩余额度为 `budget - totalCost`。`projectRole`、`memberBudget`、`setMemberBudget`、`userCostLimit` 和 `userCost` 描述当前调用者，不代表所有成员。`project get` 只返回文档列出的字段；`costLimit` 不在其中，其单位取决于写入方式，不能用它计算预算。

delete 是破坏性操作，可能影响项目资源的访问。先检查项目与成员，识别相关共享路径或计算资源，再获取对具体目标的授权：

```bash
bohr project delete <project_id> --yes -o json
```

当前 CLI 不能重命名项目、设置或修改预算，也不能添加、移除、提升、降级或恢复成员。不要将上游服务操作转化为虚构的 CLI 参数。

完整命令、创建输入、项目 ID 交接和删除边界见 [命令参考](references/commands.md)。
