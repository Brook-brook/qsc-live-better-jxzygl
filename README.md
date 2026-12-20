# 求是潮 · 教室预约工作台

每周一为当周六的例会找教室。默认选择紫金港北三教学楼、讲授型教室、30–100 座、第 11–13 节。首次启动只展示本地演练。网页、定时任务和 SQLite 数据库都在运行程序的那台电脑上。

[产品需求文档](docs/PRD.md) · [人机协作调试复盘](docs/debugging-retrospective.md)

## 在 Mac 上启动

需要 Python 3.11 或更新版本。下载仓库并解压，在项目根目录打开终端，执行下面的命令。

```sh
bash start.command
```

首次运行会建立独立的 Python 环境并安装 Playwright 和 Chromium，随后打开 [本机工作台](http://127.0.0.1:8765/)。保留终端窗口，按 Ctrl+C 退出。若端口被占用，先检查是否已经启动，避免并行操作同一浏览器资料目录。

### 升级与登录

首次升级请先退出旧服务及其 Chromium。如果已有活动资料或申请记录，请在原目录更新代码，保留隐藏目录 `.qsc/`。也可以在**第一次启动新版前**将原来的 `.qsc/` 移入新解压目录。工作台会把这个目录一次性移动到当前用户的 `~/.qsc-live-better/`。之后换解压目录也会沿用同一份资料和防重记录。若检测到两套资料会暂停，请用 `QSC_HOME` 明确指定一套已有的资料目录，例如 `QSC_HOME="$HOME/.qsc-live-better" bash start.command`。避免同时启动两个工作台。

学校和 WebVPN 首次仍需分别完成所需认证。成功查房后，工作台会记住直连或 WebVPN 的教室入口。之后可直接点「查询学校教室」。工作台优先使用已开的借用页，重启时尝试恢复本机登录。学校注销、会话到期或二次认证时仍需手动登录。请用 Ctrl+C 正常退出，以便保存最新状态。

### 设置教室条件

在「查找教室」选择教学楼，填写最少和最多座位（含两端，可相同），点击「保存条件」或「保存并查询」。点击「恢复默认」后再保存，可恢复北三教学楼、30–100 座。演练、真实查询、手动读取和每周计划共用设置。日期仍按周六选择，教室类型仍为讲授型。修改已保存的条件会清空旧候选并关闭已授权的自动提交。

## 首次验证

1. 在「本地演练」选择一个周六，切换候选教室，点「生成演练草稿」。演练会使用虚构联系人，不会打开学校窗口。
2. 点「学校登录」并在程序新开的 Chromium 内完成浙大统一认证。校外直连失败可选 [WebVPN](https://webvpn.zju.edu.cn/)，登录后在站内网址框输入 `https://jxzygl.zju.edu.cn/zypt/teacher/roomLoan`。工作台与日常 Chrome 的登录会话相互独立。若当前角色或学期有误，先在学校窗口切换。
3. 切换到「真实预约」，确认日期，点「查询学校教室」。程序读取教室卡片并尝试翻页。若控件有变化，可在同一学校窗口按条件查好后点「读取当前页」。此时只读取当前页。选房前再核对一次官网日期和节次。
4. 在「活动资料」填写经授权的准确资料。确认其他学院参加人数及所属学院。目前预设校外、港澳台、外籍三项均为否，若情况不同请关闭自动计划，手动在学校页面据实填写。
5. 「填写学校借用表单」只填写第一张表。**单纯验收请到这里停止**，在学校窗口点「取消」。确认没有同日重复申请后，只有确实需要借用时才点「确认下一步」，这一步就可能在学校创建记录。
6. 第二张表可能要求再次登录、人员检索或单位确认。登录后可点「继续填表」，重名或控件不匹配时请在校方页面手动处理。逐项核实后再决定是否提交。回执只说明提交，终审结果请在「运行记录 → 查询审核」核实。
7. 断网、超时、弹窗未关闭或未见回执时，先在学校「本人借用记录 → 借用记录」检查。下一步前本机会锁定该日。仅在确定没有有效申请时解除本机防重锁。解除操作不会撤销学校申请。

### 页面延迟或登录失效

查房会等待结果稳定，遇到超时最多自动重试一次。借用、下一步和提交不会跟着重试。若查房仍超时，请按提示查看卡在哪个筛选步骤，也可以在学校窗口手动查询后读取当前页。

人员下拉框中已有匹配项时直接选择，否则输入姓名检索。学校可能在一条准确结果下仍显示“load more…”。只有姓名与单位同时精确匹配且当前列表中唯一时，程序才忽略这条分页提示。选中后分别填写单位和手机号，再回读三个角色的资料。识别到登录超时弹窗时，请按校方提示重新登录，保留原表单。有未保存内容时不要刷新。日常 Chrome 和程序打开的学校窗口使用各自的登录会话。

## 恢复未完成的活动申请

如果活动页已经打开但旧版提示「填写活动信息未完成」，先保留学校表单链接。原窗口可以直接手动填写。不要重新点击借用或解除防重锁。

升级后如需自动续填，请停止旧进程，按上方升级说明保留原有资料。重启工作台后进入「运行记录 → 恢复原表单」，粘贴学校活动表单原链接，在独立窗口登录核对后再点「继续填表」。该入口只对本机状态为「待核对活动表单」的申请开放。续填不会重做第一步，也不会自动点击提交。姓名与所在单位请分栏填写。人员选项支持“姓名（单位）”、半角括号和多余空格。优先按完整姓名与单位选择，只有一条同名候选且没有显示单位时也可按姓名选择。若显示的单位不符或有多个相同匹配项，请在学校窗口核对。已选中的“姓名（单位）”在续填时会保留。

## 登录方式与数据

- 默认走学校网页，适合需要验证码或双重认证的情况。Go 是可选项。安装 Go 1.26.1 或更高版本后运行 `bash start.command --go-login`，按终端提示输入账号和密码。首次会下载并构建 [golang-login-zju](https://github.com/mohan-zeyu/golang-login-zju/tree/f3257e572caa4cb71132f2198077eaa60bf47949) 的固定版本。桥接程序调用 ZJUAM 的 Att 方法，将一次性服务跳转交给浏览器。它不会为 WebVPN 或 one.zju.edu.cn 自动完成二次认证。登录失败请回到网页登录。
- 工作台仅监听 127.0.0.1。资料目录中的 `desk.sqlite` 明文保存活动资料与筛选条件。`profile/` 是独立浏览器资料目录，工作台不保存密码，不读取日常 Chrome。浏览器负责持久 Cookie 和网站存储，工作台每 20 秒、读取查询结果及正常退出时在 `profile/desk-session.json` 保存学校相关的临时会话 Cookie，文件仅限当前用户读写，未加密。没有后台保活请求。点击「活动资料 → 仅清除登录」可删除本机学校和 WebVPN 浏览器资料并停止计划，保留活动资料与申请记录。请使用个人设备，勿共享目录、截图、令牌、浏览器资料或数据库。清除资料会关闭学校窗口、删除当前会话并停用定时任务，保留本机申请记录与日志。若需删除全部本机数据，先退出程序并确认不再需要防重记录。
- 自动化代码按教室借用页的日期控件、节次按钮、分页卡片和记录列设计。查询和第一张空表已经人工核对页面结构。已在学校活动表单上核对人员搜索、单位选择、联系方式和参与信息的控件及回填结果。工作台独立浏览器中的完整流程、Go 登录、提交回执和无人值守运行仍需验证。若第二张表缺少借用事项全称，自动提交会因无法核实而停止。遇到 403、二次认证或页面改版时请切回人工操作。

## 每周计划

| 模式 | 周一 08:00 | 周一 15:00 |
| --- | --- | --- |
| 关闭（默认） | 无 | 无 |
| 本地演练 | 模拟筛选、生成草稿 | 记录演练结束 |
| 只查房 | 读取学校候选，记录间数 | 查询本机当周真实申请 |
| 自动提交（实验） | 核对已有记录，随机选房并尝试填写、提交 | 查询本机当周真实申请 |

按北京时间运行。仅在 08 点或 15 点所在小时内首次可用时执行一次，不跨小时补跑。需要电脑保持唤醒、服务运行、网络可达、登录有效。结果写入「运行记录」，有图形界面的 Mac 会尝试发送本机通知。

**请先手动完成一次真实流程再考虑启用自动提交。** 启用须填写活动资料并明确输入授权语句。开启后每周会尝试提交，直至关闭或修改资料。自动模式遇到无法完整核对的学校记录、同日未撤销申请、登录过期、无法确认的人员或时间信息时停止。已经到达「下一步」的申请可能留在学校待办中。校方初审通过、终审待审核、已撤销均不计为成功。查询审核最多读取当前筛选条件下的 20 页记录，找不到唯一对应记录时需在官网手动检查学期和分页。

## 常驻运行与测试

可以在有学校网络访问权限的 Linux 主机用同一普通用户安装依赖并登录，再运行 `bash start.command --headless`。无图形环境无法交互完成新登录，请先在该主机图形会话中登录，退出后再切换。可选的 [systemd 用户服务](deploy/qsc-desk.service) 假定项目位于 `~/qsc-live-better-jxzygl`，已初始化 .venv 且浏览器系统依赖齐全。按下列命令安装并启动服务，系统需支持用户服务。服务器只需本机回环访问，远程管理可用 `ssh -N -L 8765:127.0.0.1:8765 user@server`。切勿把控制台直接暴露到公网。

```sh
mkdir -p ~/.config/systemd/user
cp deploy/qsc-desk.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now qsc-desk.service
systemctl --user status qsc-desk.service
```

若退出 SSH 后用户会话结束，服务可能暂停，请先核对主机的用户服务保活配置。停用时执行 `systemctl --user disable --now qsc-desk.service`。

## 测试命令

```sh
PYTHONPATH=src python3 -m unittest discover -s tests_python
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests_browser
```

浏览器集成测试通过本地拦截返回模拟页面，不使用真实账号。GitHub Actions 只运行离线测试和 Go 编译，不会在 GitHub 上运行预约。

## 原有命令行演练

安装 Python 3.11 或更新版本，在仓库根目录运行 `python3 --version` 确认版本。原有命令行演练仅使用 Python 标准库，无需安装第三方包。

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
