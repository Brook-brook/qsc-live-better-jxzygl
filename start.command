#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
if ! python3 -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  echo '请先安装 Python 3.11 或更高版本。'
  exit 1
fi
if [ "${1:-}" = "--remove-background" ]; then
  PYTHONPATH=src exec python3 -m qsc_live_better.mac_background "$@"
fi

# Opt in for this install only. Neither the workbench nor the user's shell
# should inherit changes made for pip and the Chromium downloader.
direct_install=0
if [ "${1:-}" = "--direct-install" ]; then
  direct_install=1
  shift
fi
install_component() (
  local component="$1"
  shift
  if [ "$direct_install" = 1 ]; then
    echo "正在直连安装 ${component}（仅本次安装忽略代理和 pip 配置文件）…"
    unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY PIP_PROXY
    unset npm_config_proxy npm_config_https_proxy NPM_CONFIG_PROXY NPM_CONFIG_HTTPS_PROXY
    export NO_PROXY='*' no_proxy='*' PIP_CONFIG_FILE=/dev/null
  else
    echo "正在安装 ${component}，首次下载可能需要几分钟…"
  fi
  if ! .venv/bin/python -m "$@"; then
    echo "${component} 安装失败，请检查上方错误。" >&2
    if [ "$direct_install" = 0 ]; then
      echo "若连接本机代理超时，请检查代理是否运行和端口是否正确。网络允许直连时可运行 bash start.command --direct-install" >&2
    else
      echo "若网络需要代理，请启动可用的代理，再运行 bash start.command" >&2
    fi
    exit 1
  fi
)

if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import playwright.sync_api' 2>/dev/null; then
  install_component Playwright pip install --disable-pip-version-check --quiet --retries 1 -r requirements.txt
fi
if [ -z "${PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:-}" ] && ! .venv/bin/python - <<'PY'
from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    raise SystemExit(not Path(p.chromium.executable_path).is_file())
PY
then
  install_component Chromium playwright install chromium
fi
if [ "${1:-}" = "--go-login" ]; then
  mkdir -p .qsc
  (cd bridge && go build -mod=mod -o ../.qsc/login .)
fi
export PYTHONPATH=src
if [ "${1:-}" = "--install-background" ]; then
  exec .venv/bin/python -m qsc_live_better.mac_background "$@"
fi
exec .venv/bin/python -m qsc_live_better.server "$@"
