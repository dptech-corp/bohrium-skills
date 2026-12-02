# Project command reference

| Command | Inputs | Effect |
|---|---|---|
| `bohr project list` | none | List visible projects |
| `bohr project get <id>` | project ID | Read project detail: role, member count, budget switches and amounts (fen) |
| `bohr project members <id>` | project ID | Read member list |
| `bohr project create` | flags below | Create project |
| `bohr project delete <project_id>` | project ID or `--project-id` | Destructive delete |

Create flags:

| Flag | Default | Meaning |
|---|---:|---|
| `--name/-n` | `default` | Project name |
| `--total-cost-limit/-t` | `0` | Total cost limit in yuan; recorded only, not enforced |
| `--month-cost-limit/-m` | `0` | Monthly cost limit in yuan; recorded only, not enforced |

Both limits are recorded on the project in yuan. They do not turn the project
budget on and the platform does not block anything by them; the new project
has `setBudget` false. An enforced budget is set on the web project page.

All current Project commands are free. Create is a write. Delete is destructive
and requires `--yes` for non-interactive execution after the exact project ID
and impact are confirmed.

Project members are read-only in this command surface. The member list does not
authorize mutation or reveal that a user can be safely removed.

```bash
bohr guide read bohr-project
bohr guide read bohr-project/references/commands.md
```
