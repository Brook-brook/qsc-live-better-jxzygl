# 部署与测试

[返回工作台首页](../README.md) · 以下命令均在仓库根目录执行。使用 Windows 或 Mac 桌面工作台只需按首页说明启动。

## 可选的 Go 登录

默认走学校网页，适合需要验证码或双重认证的情况。Go 是可选项。安装 Go 1.26.1 或更高版本后运行 `bash start.command --go-login`，按终端提示输入账号和密码。首次会下载并构建 [golang-login-zju](https://github.com/mohan-zeyu/golang-login-zju/tree/f3257e572caa4cb71132f2198077eaa60bf47949) 的固定版本。桥接程序调用 ZJUAM 的 Att 方法，将一次性服务跳转交给浏览器。它不会为 WebVPN 或 one.zju.edu.cn 自动完成二次认证。登录失败请回到网页登录。

## Linux 常驻运行

可以在有学校网络访问权限的 Linux 主机用同一普通用户安装依赖并登录，再运行 `bash start.command --headless`。无图形环境无法交互完成新登录，请先在该主机图形会话中登录，退出后再切换。可选的 [systemd 用户服务](../deploy/qsc-desk.service) 假定项目位于 `~/qsc-live-better-jxzygl`，已初始化 .venv 且浏览器系统依赖齐全。按下列命令安装并启动服务，系统需支持用户服务。服务器只需本机回环访问，远程管理可用 `ssh -N -L 8765:127.0.0.1:8765 user@server`。切勿把控制台直接暴露到公网。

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

浏览器集成测试通过本地拦截返回模拟页面，不使用真实账号。GitHub Actions 检查 Mac 和 Windows 启动、Python 工作台、前端脚本、TypeScript 模拟表单与 Go 编译，不会在 GitHub 上运行学校预约。

其中 `test_two_mondays_with_receipts_left_open` 用临时数据库和两周的模拟时间串联查重、按日期节次查房、两张表单、提交回执和三小时后的终审核对。第二周保留第一周的回执页，并检查回执页重新出现提交按钮后会停止操作。

### 复查双重确认流程

在已安装 Chromium 的环境中执行以下命令，可在 `test-results/confirmation/` 生成浏览器操作录像。测试使用独立的临时数据库、示例人员和模拟学校接口，不读取本机工作台资料，不连接学校。画面中的真实预约按钮只操作模拟接口。Linux CI 保留该测试录像一天。

```sh
QSC_TEST_VIDEO_DIR=test-results/confirmation PYTHONPATH=src .venv/bin/python -m unittest discover -s tests_browser -p test_confirmation.py
```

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

### 预览申请草稿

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

`schedule.py` 使用 Python 标准库 `zoneinfo` 定义 `Asia/Shanghai`。定时任务收到带时区的时间点时，可先经 `get_local_run_date()` 取北京时间日期，再调用 `get_booking_date()`。显式输入的日期直接用于计算，不读取服务器时间。运行环境需提供 IANA 时区数据，Linux 通常由系统的 `tzdata` 软件包提供。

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
