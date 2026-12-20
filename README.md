# qsc-live-better-jxzygl
自动化约例会教室（发现北三座位数30-100的教室都有两个大屏幕适合开例会/内训）
附官网jxzygl.zju.edu.cn

当前版本（Phase 2.1）用本地模拟数据校验预约规则、筛选教室并预览申请草稿。下列官网流程用于描述业务需求，姓名和电话均为虚构占位示例。

## 1. 官网首页教室信息筛选 
jxzygl.zju.edu.cn/zypt/teacher/roomLoan
### 填写信息
- 教学楼：北三教学楼
- 教室类型：讲授型教室
- 座位数：30-100
- 起止时间：每周六-每周六
- 节次：第 11-13 节课
### 【查询】教室

## 2. 选择教室提交申请
### 【查询】后随机选中一个教室，【借用】
### 借用信息
- 联系电话：00000000000
- 借用原因：活动
- 详细理由（至少 20 字）：求是潮产品研发中心每周开展例会内训，申请教室借用
- 借用事项全称：产品研发中心例会
### 信息填写完全，【下一步】 

## 3.提交活动信息，填写one.zju.edu.cn
- 活动负责人：示例负责人甲
- 活动负责人所在单位：党委学生工作部
- 活动负责人手机号码：00000000001
- 活动组织者：示例组织者乙
- 活动组织者所在单位：地球科学学院
- 活动组织者手机号码：00000000002
- 指导老师：示例指导老师丙
- 指导老师所在单位：党委学生工作部
- 指导老师手机号码：00000000003
- 是否有其他学院师生参加：是
- 参与人数：15
- 涉及学院：计算机科学与技术学院
- 是否有校外人员参加：否
- 是否有港澳台人士参加（不含本校港澳台师生员工):否
- 是否有外国籍人员参加（不含本校在职或兼职外籍教师、员工和在册留学生）：否
填写完成后，【提交】

## 4. 定时任务和审核检查（待实现）
- 计划每周一 08:00 运行预约任务。初期计划仅做演练。人工提交后出现“指导老师审核中”表示仍在审核。
- 计划每周一 15:00 检查“首页-教室借用-普通借用-本人借用记录-借用记录”。只有终审状态为“审核通过”才算预约成功，后续可增加结果提醒。

两个任务都以北京时间（`Asia/Shanghai`）为准，并使用同一自然周的周六作为目标预约日期。Phase 2.1 提供日期计算，定时调度仍待实现。

## Python 后端

安装 Python 3.11 或更新版本，在仓库根目录运行 `python3 --version` 确认版本。后端仅使用 Python 标准库，无需安装第三方包。

- `config/default.json` 记录默认预约规则。星期一到星期日用 1 到 7 表示，6 表示周六。座位数包含上下限，节次必须全部满足。“有其他学院师生参加”用 `true` 表示，供后续生成申请草稿使用。
- `src/qsc_live_better/config.py` 读取配置并检查必填字段、类型和取值范围。`models.py` 定义预约规则和教室的数据结构。
- `src/qsc_live_better/rooms.py` 读取教室数据。每条数据用 `available_periods_by_date` 记录具体日期对应的可用节次，日期格式为 `YYYY-MM-DD`。
- `src/qsc_live_better/room_filter.py` 根据目标日期和预约规则筛选教室，保留输入顺序。目标日期的星期不符合规则时返回空列表。教室在指定日期缺少任何一个必需节次时被排除，没有候选教室时同样返回空列表。
- `tests_python/` 存放 Python 单元测试和 11 条虚构教室数据。错误的配置或教室数据会报告文件路径和具体问题。

在仓库根目录执行以下命令。`PYTHONPATH=src` 告诉 Python 到 `src` 查找包。

```sh
PYTHONPATH=src python3 -m unittest discover -s tests_python -v
```

以下示例手动指定样本中的周六，输出 `['MOCK-030', 'MOCK-050', 'MOCK-100']`。

```sh
PYTHONPATH=src python3 - <<'PYTHON'
from datetime import date

from qsc_live_better.config import load_booking_rules
from qsc_live_better.room_filter import filter_rooms
from qsc_live_better.rooms import load_rooms

rules = load_booking_rules("config/default.json")
rooms = load_rooms("tests_python/fixtures/rooms.json")
candidates = filter_rooms(rooms, rules, date(2026, 12, 5))
print([room.room_id for room in candidates])
PYTHON
```

### Phase 2：预览申请草稿

在仓库根目录运行。以下示例用固定随机种子 42，从 2026 年 12 月 5 日的三个候选教室中选出 100 座的 `MOCK-100`。

```sh
PYTHONPATH=src python3 -m qsc_live_better dry-run --date 2026-12-05 --seed 42
```

- `--date YYYY-MM-DD` 直接指定目标预约日期。
- `--run-date YYYY-MM-DD` 指定北京时间的周一运行日期。程序加 5 天得到同一自然周的周六，并同时显示两个日期。两个参数必须二选一。
- 相同候选顺序和随机种子会复现选择结果，省略 `--seed` 时每次独立随机选择。
- `--rules`、`--rooms` 和 `--activity` 可指定本地 JSON 文件。默认分别读取 `config/default.json`、`tests_python/fixtures/rooms.json` 和 `config/activity.json`。活动文件只使用虚构姓名和电话。
- 活动全称、联系人、联系电话、借用原因必填，详细理由去除首尾空白后至少 20 个字符。活动配置中的跨学院参加标记须与预约规则一致。
- 终端显示预约规则、所有候选、选中的教室、完整草稿和字段校验结果。成功退出码为 0，草稿失败为 1。草稿只在终端展示。
- `activity.py` 负责读取活动文件，`application.py` 负责组合草稿和校验字段，`__main__.py` 负责命令行输入和结果展示。

例如输入周一 `2026-12-07`，目标预约日期为周六 `2026-12-12`。

```sh
PYTHONPATH=src python3 -m qsc_live_better dry-run --run-date 2026-12-07 --seed 42
```

`schedule.py` 使用 Python 标准库 `zoneinfo` 定义 `Asia/Shanghai`。未来定时任务收到带时区的时间点时，可先经 `get_local_run_date()` 取北京时间日期，再调用 `get_booking_date()`。显式输入的日期直接用于计算，不读取服务器时间。运行环境需提供 IANA 时区数据，Linux 通常由系统的 `tzdata` 软件包提供。

将日期改为同为周六的 `2026-12-19` 可验证无候选时的失败结果。

```sh
PYTHONPATH=src python3 -m qsc_live_better dry-run --date 2026-12-19 --seed 42
```

## Node.js 与 Playwright 本地验证

使用 Node.js 22（如已安装 nvm，可运行 `nvm use`）。

```sh
npm ci
npx playwright install chromium
npm run typecheck
npm test
```

测试以无头 Chromium 打开本地 HTML，验证教室借用表单、字段和「下一步」按钮可以定位。测试不访问官网或提交申请。

若环境已预装兼容的 Chromium，可以用 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/path/to/chromium npm test` 指定其路径。
