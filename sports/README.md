# 赛事数据驱动发布

Python 3.11+，标准库即可构建JSON；YAML需安装 `PyYAML==6.0.3`，流水线已包含该依赖。源文件在 `sports/data/`；生成器输出独立、可离线阅读的HTML。不要手改生成页面。

```sh
python -m unittest discover -s sports/tests -v
python sports/build.py
python sports/build.py --check
```

## 更新与新增

1. 修改赛事JSON或YAML中的比赛和来源，或复制 `sports/core/examples/` 的数据作为新赛事record的data字段。
2. record 使用 `kind: bracket-v1`，给出唯一 `id`、`docs/` 内的 `output` 路径。`event` 声明显示时区、场馆时区和带时区的 `snapshot_at`。
3. 比赛使用稳定id，slots通过entry、winner或group_rank引用，不能手写已知下轮胜者。已开赛结果必须带result_for绑定双方ID；比分由games计算。来源verification必须官方或至少两个独立来源家族。
4. 每轮选择自己的rules：乒乓球BO5/BO7、羽毛球BO3/21分上限30等不同规则不得混用。伤退尚未结束局放in_progress_game，不计入完整games。
5. 小组赛可配置wins或wins/game_ratio/point_ratio；不能解释的同分、退赛、弃权排名必须人工录入官方adjudication。程序不替代项目规程。
6. 本地测试并构建。合入 `main` 后，即使只提交赛事数据，GitHub Actions 也会重新生成赛事页和索引并发布。仓库 HTML 可作为离线快照，线上版本以 Actions 发布产物为准。

新记录示意：
```json
{"schema_version":1,"kind":"bracket-v1","id":"my-event","output":"docs/2026/11/my-event/index.html","notices":[],"data":{"schema_version":1,"event":{},"entries":[],"sources":[],"rules":{},"matches":[]}}
```
完整可运行DSL见core/examples，字段规则见core/schema.json、core/bracketkit.py。新增数据文件会自动加入赛事索引，省略 `back_link` 时自动返回索引。构建器会拒绝丢失或越出 `docs/` 的路径。

在记录顶层填写 `event_dates` 后，索引会显示 `start` 至 `end` 的赛事日期，按赛地开赛年份从新到旧分组，组内按开赛日降序排列。跨年赛事只列在开赛年。日期格式为 `YYYY-MM-DD`。同一赛事的多份快照可填 `snapshot`，用于区分展示和排序。未填赛事日期的记录归入末尾的「日期未定」。

分享赛事索引请使用 [赛事签表](https://czyhandsome.github.io/html-share/sports/)。构建器同时生成 `docs/sports/index.html` 和旧入口的跳转页。详情页使用相对文件链接，支持离线打开。

打开索引时默认展开设备本地当前年；当年没有赛事时展开最近的年份，距离相同优先未来年份。年份可独立展开和收起，禁用脚本后仍可手动操作。

同一届比赛需要分别显示团体、单打、双打时，可给正式页面记录添加相同的 `page_series.id`，各自填 `label` 和正整数 `order`（如 `{"id":"my-event","label":"单打","order":2}`）。构建器在页首生成互相可达的导航，当前页单独标记。合并旧个人赛页面时可添加 `redirects`，把旧的 `docs/…/*.html` 路径映射到新页面里的项目 ID；旧路径仍能打开，并默认选中该项目，但不再独立列入赛事索引。不要手写跳转 HTML。

## 给 Dot 的录入指令

> 新增赛事或更新赛果时编辑 `sports/data/` 里的赛事数据。新增参赛条目时，按本届赛事的官方签表或报名名单填写 `entries[].team`，并把名单链接记入 `sources`。代表队按本届报名归属填写。双打逐人核对，同协会写一个编码，跨协会按姓名顺序用 `/` 连接两个编码，例如 `SUI/NED`。只有官方确认中立参赛时才填 `AIN`。轮空和待定签位用 `bye` 或 `tbd` 表示。
>
> 中国选手查正式中文姓名，其他选手优先查协会或主流中文媒体常用的译名。同一名选手沿用已经核实的译名。查不到可靠中文名时保留官方原文。队伍编码在 `sports/vendor/team-flags/teams.json`，生成器会补上旗帜、中文队名和中国队高亮。若名单无法确认代表队，报告赛事、条目 ID 和已查来源。若确定了代表队但编码还未登记，报告官方编码并等仓库维护者补映射。
>
> 提交前跑 README 顶部的单测、构建和一致性检查。只更新比分时沿用已核实的参赛信息。推送数据后确认 Actions 的 Pages 部署成功，再用公开链接回读。生成器或校验异常时，交回提交、失败日志、赛事和条目 ID。

## 签表页面

所有 `bracket-v1` 赛事共用一套单页模板。正赛默认展开，资格赛可以单独展开查看。正式 64 强与后续轮次连续展示。轮次标签用于分列，`slots` 中明确的 `winner` 引用决定上下签位和晋级线。跨轮、跨区的晋级来源可在比赛详情中跳转。小组赛通过 `group_rank` 引用组别和名次，未核定的名次和 `tbd` 签位保留待定。

现有轮次写法能自动排布。自由轮名或重复轮名无法排出唯一列序时，页面按轮次显示比赛列表。需要补充官方签位顺序时，可以在赛事的 `data.layout` 中提供提示，常规比分更新仍只编辑比赛记录。

```json
{
  "MS": {
    "sections": {"qual-final": "qualification"},
    "rounds": {"main": [["semifinal-a", "semifinal-b"], ["final"]]}
  }
}
```

上例是个人赛 `data.layout` 的内容，`MS` 是项目 ID。可用的区块是 `qualification`、`main` 和 `placement`。`sections` 只需填写要覆盖区块归属的比赛。`rounds` 的每个内层列表是一列，按官方签位从上往下写。某个区块提供列序时，要覆盖该区块的全部比赛各一次。提示缺项或与晋级关系冲突时，构建会报出赛事、区块和相关 ID，页面显示分轮列表。

团体赛的 `data.layout` 按淘汰阶段 ID 配置，例如 `{"main-men":{"rounds":[["semi-a","semi-b"],["final"]]}}`。团体赛的阶段归属来自 `stages`，同样在详情中提供跨阶段及小组、官方晋级名额的来源。

## 团体赛录入

团体赛记录使用 `kind: team-bracket-v1`。结构见 [团体 schema](core/team-schema.json) 和 [四类赛制示例](core/examples/team-bracket.json)。示例使用虚构数据，可以在本地生成一张含四个项目的独立页面。

```sh
python -m sports.core.team_bracket sports/core/examples/team-bracket.json -o /tmp/team-bracket.html
```

给 Dot 的录入规则如下。

- `draws` 分男团、女团等项目。`teams` 中的 `team` 填本届代表队的登记编码。`players` 用稳定 ID 记录已核实队员，中文名按上文规范核对。只知道团体赛果时，名单可先用空数组，待官方阵容可查时补录。
- `stages` 按晋级依赖排列，分别填小组或淘汰阶段。`order` 声明五个出场位置的名称、单双打和计分规则。`play_all` 要打满五盘，`first_to_three` 打到一方赢三盘。`first_to_eight_games` 用于混团世界杯，每盘通常打满三局，一方累计赢八局时立即结束。实际出场顺序和阶段默认不同的场次，用该场 `order` 填一个从 1 至 5 的排列，单场 `position` 仍是实际出场序号。
- 小组对阵直接引用本组的 `team`。官方名次填 `groups[].standings`，包含完整队伍顺序和官方来源，供 `group_rank` 引用。`qualifications` 记录跨组直通、抽签分配等官方决定，`stage` 填目标阶段。下游签位用 `qualified`、`group_rank`，或用淘汰赛 `winner`、`loser` 引用上一场。没有确定来源的位置用 `tbd`。每个来源的胜者和负者各只占一个签位，轮空没有负者。
- 每场团体对阵的 `slots` 先确定双方顺序。`matches` 逐场填 `position`、对应双方队员 ID 的 `lineup`、状态和逐局 `games`。比分方向和 `slots` 一致。已结束的单场用官方来源或两家独立来源核验。伤退保留已完局，未完局填 `in_progress_game`。单场弃权填 `walkover`，提供胜方索引和原因。
- 台号已经公布时，在对阵上填写正整数 `court`。混团世界杯终结盘只打了一局或两局时，按实际逐局比分填 `completed`，其余盘次留空。官方仅发布正常完赛总比分时，按双方八局制比分填写 `official_result`，有明细后再补录。
- 只有官方团体终局时填 `official_result`，包括按上下顺序绑定的 `result_for`、`score` 和官方 `verification`。程序据此确认团体胜者，未补的明细显示待核实。后补单场必须与总比分及出场顺序相容。整队弃权使用 `official_result.status: walkover`，记录官方确认的胜方索引与原因，有官方判定比分时才填 `score`。轮空使用 `bye: true` 和 `bye_verification`。超过计划时间仍缺结果的对阵，用 `blocker` 说明原因。
- 汤尤杯小组阶段用 `play_all`，淘汰阶段用 `first_to_three`。亚运羽毛球团体可直接建淘汰阶段。伦敦世乒赛按官方资料录入资格小组、附加赛、种子小组和正赛，团体对阵用 `first_to_three`，五个位置都是五局三胜的单打。跨组资格以官方名单为准。

真实赛事放入 `sports/data/` 后，按本页顶部的命令校验。示例留在示例目录，提交时只纳入真实赛事数据。推送后确认 Pages 部署成功，再回读索引、团体比分、阵容和晋级路线。

## 迁移边界

WTT的旧比分、逐局与已知对阵原样迁入。`inherited_evidence`明确区分旧记录与本次重新核验；它不是官方证明。迁移锁防止静默改变继承记录。修订继承赛果时去掉该场的继承标记，提供核验来源和时间。首次补齐锁定的未核验比赛时，另在 `migration_releases` 记录依据，并检查整条晋级路线。

S16含瑞士轮，不能冒充纯小组循环赛；使用worlds-swiss适配器保持其页面原布局与语义。7月历史世界杯预测和双打快照通过archive适配器保留其内容，明确不是当前实时赛事。静态内容也录入JSON的content字段，模板仅维护布局。

## 发布

`.github/workflows/sports-pages.yml` 测试→生成→上传Pages→部署；PR只校验不部署。工作流contents只读，部署任务仅pages写与OIDC令牌权限。无需个人访问令牌、不回写main、不改站点根首页。GitHub仓库Settings → Pages → Source应为GitHub Actions；若仍是分支部署，需要仓库管理员切换，不能把代码已提交说成公开页已上线。

## 核验范围

单测验证计分、结果绑定、晋级引用、重复ID、循环、跨项目引用、时区、过期待定阻塞、来源数量、特殊赛况、小组排名、转义、可见卡片和嵌入模型。事实来源的真实性和独立性仍须人工或外部核验。没有来源时保留待定和明确阻塞，不能猜赛果。
