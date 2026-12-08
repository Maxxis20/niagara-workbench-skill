# config.sh - settings shared by the scripts; sourced, not run.
# shellcheck shell=bash
#
# Two machines, each reached its own way:
#
# 1. The Workbench machine (Windows, Niagara Workbench as engineering client). Where the scripts run:
#   - on that Windows machine, in Git Bash (what Claude Code uses there): nothing to set.
#   - on another machine, over ssh (OpenSSH server there, key login, PowerShell as the remote shell, the user an
#     administrator): NIA_TRANSPORT=ssh, NIA_SSH="ssh -i <key> <user>@<host>" and NIAVM_USER (the Windows user
#     logged on at the screen).
#   - on another machine, to a Windows VM on a Proxmox host through the qemu guest agent: NIA_TRANSPORT=proxmox and
#     NIAVM_NODE, NIAVM_NODE_IP, NIAVM_ID, NIAVM_USER (root ssh by key to the host).
#
# 2. The station host (where the Niagara station runs). Untested placeholder:
#   - NIA_STATION_TRANSPORT=docker: the station runs in Tridium's container on a Linux host with Docker.
#     NIA_STATION_SSH="ssh <user>@<host>" reaches that host (empty: Docker on this machine);
#     NIA_STATION_CONTAINER names the container; NIA_STATION_HOST is the address clients use (web, Fox).
#   - NIA_STATION_TRANSPORT=workbench: a station on the Workbench machine itself (soft station), through vm.sh.
#   - empty: no station configured.
#   Ports: NIA_FOX_PORT (Fox over TLS, 4911), NIA_WEB_PORT (https, 8443), NIA_PLATFORM_PORT (platform TLS, 5011).
#
# NIA_CONFIG names another settings file than <work folder>/config (to switch between machines).
# Settings come from the environment or from the file <work folder>/config (plain NAME=value lines, shell syntax);
# the work folder is ~/.niagara (NIA_HOME). Never put a password there: the station admin password goes to the
# scripts on stdin.
NIA_HOME=${NIA_HOME:-$HOME/.niagara}
# shellcheck disable=SC1090,SC1091
if [ -n "${NIA_CONFIG:-}" ]; then . "$NIA_CONFIG"; elif [ -f "$NIA_HOME/config" ]; then . "$NIA_HOME/config"; fi
NIA_WORK=${NIA_WORK:-'C:\agentwork\niagara'}           # work folder on the Workbench machine
if [ -z "${NIA_TRANSPORT:-}" ]; then
  case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) NIA_TRANSPORT=local;; *) NIA_TRANSPORT=proxmox;; esac
fi
NIA_STATION_TRANSPORT=${NIA_STATION_TRANSPORT:-}
NIA_STATION_CONTAINER=${NIA_STATION_CONTAINER:-niagara}
NIA_FOX_PORT=${NIA_FOX_PORT:-4911}
NIA_WEB_PORT=${NIA_WEB_PORT:-8443}
NIA_PLATFORM_PORT=${NIA_PLATFORM_PORT:-5011}
PY=python3                                             # one that really runs: on Windows "python3" may be the Store's stub
for c in python3 python py; do "$c" -c 'import sys' >/dev/null 2>&1 && { PY=$c; break; }; done
export NIA_HOME NIA_WORK NIA_TRANSPORT NIA_STATION_TRANSPORT NIA_STATION_CONTAINER NIA_FOX_PORT NIA_WEB_PORT \
       NIA_PLATFORM_PORT PY
for v in NIA_SSH NIA_STATION_SSH NIA_STATION_HOST; do
  if [ -n "${!v:-}" ]; then export "${v?}"; fi
done
