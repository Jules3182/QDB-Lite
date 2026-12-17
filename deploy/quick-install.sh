#!/usr/bin/env bash
set -Eeuo pipefail

BRANCH="main"
ARCHIVE_URL="https://codeload.github.com/Jules3182/QDB-Lite/tar.gz/refs/heads/${BRANCH}"

die() {
  echo "Error: $*" >&2
  exit 1
}

need_root() {
  [[ "${EUID}" -eq 0 ]] || die "Run this installer as root."
}

fetch_source() {
  local destination="$1"
  command -v curl >/dev/null 2>&1 || die "curl is required to download QDB-Lite."
  command -v tar >/dev/null 2>&1 || die "tar is required to unpack QDB-Lite."
  mkdir -p "$destination"
  curl --fail --location --silent --show-error --retry 3 "$ARCHIVE_URL" \
    | tar -xz --strip-components=1 -C "$destination"
  [[ -f "$destination/app.py" && -f "$destination/deploy/install-lxc.sh" ]] \
    || die "The downloaded archive does not contain the expected QDB-Lite files."
}

install_in_lxc() {
  need_root
  [[ -x /bin/systemctl || -x /usr/bin/systemctl ]] || die "This mode requires a systemd-based Debian or Ubuntu LXC."
  local temp_dir
  temp_dir="$(mktemp -d)"
  trap 'rm -rf "$temp_dir"' EXIT
  echo "Downloading QDB-Lite ${BRANCH}..."
  fetch_source "$temp_dir/source"
  "$temp_dir/source/deploy/install-lxc.sh"
}

prompt() {
  local label="$1" default="$2" answer
  [[ -r /dev/tty ]] || die "Interactive Proxmox setup requires a terminal."
  read -r -p "$label [$default]: " answer </dev/tty
  printf '%s' "${answer:-$default}"
}

prompt_secret() {
  local answer confirmation
  [[ -r /dev/tty ]] || die "Interactive Proxmox setup requires a terminal."
  read -r -s -p 'Set a root password for the new container: ' answer </dev/tty
  echo >/dev/tty
  read -r -s -p 'Confirm root password: ' confirmation </dev/tty
  echo >/dev/tty
  [[ -n "$answer" && "$answer" == "$confirmation" && "$answer" != *:* ]] \
    || die "Passwords must match, be nonempty, and contain no colon."
  printf '%s' "$answer"
}

install_from_pve() {
  need_root
  command -v pct >/dev/null 2>&1 || die "pct was not found; run this on a Proxmox VE host or inside a supported LXC."
  command -v pveam >/dev/null 2>&1 || die "pveam was not found; this does not look like a Proxmox VE host."
  [[ -r /dev/tty ]] || die "Proxmox setup requires an interactive terminal."

  local next_id template_storage rootfs_storage bridge hostname ct_id disk_gb memory_mb cores
  local network_mode net_config static_ip gateway dns_server
  local templates template_file template_ref archive temp_dir confirm root_password
  next_id="$(pvesh get /cluster/nextid)"
  hostname="$(prompt 'Container hostname' 'qdb-lite')"
  ct_id="$(prompt 'Container ID' "$next_id")"
  [[ "$ct_id" =~ ^[0-9]+$ ]] || die "Container ID must be numeric."
  pct status "$ct_id" >/dev/null 2>&1 && die "Container ID $ct_id is already in use."

  echo "Refreshing Proxmox template catalog..."
  pveam update
  mapfile -t templates < <(pveam available --section system | grep -oE 'debian-(13|12)-standard_[^[:space:]]+_amd64\.tar\.(zst|gz)' | sort -Vr)
  ((${#templates[@]} > 0)) || die "No Debian 12 or 13 standard templates were found. Run 'pveam update' and try again."
  echo "Available Debian templates: ${templates[*]}"
  template_file="$(prompt 'Debian template' "${templates[0]}")"
  printf '%s\n' "${templates[@]}" | grep -Fxq "$template_file" || die "Choose one of the listed Debian templates."

  mapfile -t template_storages < <(pvesm status -content vztmpl | awk 'NR > 1 && $3 == "active" {print $1}')
  ((${#template_storages[@]} > 0)) || die "No active storage accepts container templates (vztmpl)."
  echo "Available template storage: ${template_storages[*]}"
  template_storage="$(prompt 'Template storage' "${template_storages[0]}")"
  printf '%s\n' "${template_storages[@]}" | grep -Fxq "$template_storage" || die "Choose an active template storage shown by 'pvesm status -content vztmpl'."

  mapfile -t rootfs_storages < <(pvesm status -content rootdir | awk 'NR > 1 && $3 == "active" {print $1}')
  ((${#rootfs_storages[@]} > 0)) || die "No active storage accepts container root filesystems (rootdir)."
  echo "Available root filesystem storage: ${rootfs_storages[*]}"
  local rootfs_default="${rootfs_storages[0]}"
  printf '%s\n' "${rootfs_storages[@]}" | grep -Fxq local-lvm && rootfs_default=local-lvm
  rootfs_storage="$(prompt 'Root filesystem storage' "$rootfs_default")"
  printf '%s\n' "${rootfs_storages[@]}" | grep -Fxq "$rootfs_storage" || die "Choose an active root filesystem storage."

  bridge="$(prompt 'Network bridge' 'vmbr0')"
  disk_gb="$(prompt 'Root disk size in GiB' '8')"
  memory_mb="$(prompt 'Memory in MiB' '128')"
  cores="$(prompt 'CPU cores' '1')"
  [[ "$disk_gb" =~ ^[1-9][0-9]*$ && "$memory_mb" =~ ^[1-9][0-9]*$ && "$cores" =~ ^[1-9][0-9]*$ ]] || die "Disk, memory, and CPU values must be positive whole numbers."

  network_mode="$(prompt 'Network mode (dhcp/static)' 'dhcp')"
  case "$network_mode" in
    dhcp)
      net_config="name=eth0,bridge=${bridge},ip=dhcp,ip6=auto"
      ;;
    static)
      static_ip="$(prompt 'Static IPv4 address with prefix (example: 192.168.1.50/24)' '')"
      gateway="$(prompt 'IPv4 gateway' '')"
      python3 - "$static_ip" "$gateway" <<'PY' || die "Enter a valid IPv4 address/prefix and a gateway in the same subnet."
import ipaddress
import sys

interface = ipaddress.ip_interface(sys.argv[1])
gateway = ipaddress.ip_address(sys.argv[2])
if interface.version != 4 or gateway.version != 4 or gateway not in interface.network:
    raise SystemExit(1)
PY
      dns_server="$(prompt 'DNS server IPv4 address' "$gateway")"
      python3 - "$dns_server" <<'PY' || die "Enter a valid IPv4 DNS server address."
import ipaddress
import sys

if ipaddress.ip_address(sys.argv[1]).version != 4:
    raise SystemExit(1)
PY
      net_config="name=eth0,bridge=${bridge},ip=${static_ip},gw=${gateway},ip6=auto"
      ;;
    *)
      die "Network mode must be dhcp or static."
      ;;
  esac
  root_password="$(prompt_secret)"

  echo
  echo "QDB-Lite will create CT $ct_id ($hostname) using $template_file."
  echo "Storage: $rootfs_storage, ${disk_gb} GiB; network: $bridge ($network_mode); RAM: ${memory_mb} MiB; CPU: $cores core(s)."
  if [[ "$network_mode" == static ]]; then
    echo "Static IPv4: $static_ip; gateway: $gateway; DNS: $dns_server."
  fi
  confirm="$(prompt 'Create and install this container? Type yes to continue' 'no')"
  [[ "$confirm" == yes ]] || die "Cancelled; no container was created."

  temp_dir="$(mktemp -d)"
  trap 'rm -rf "$temp_dir"' EXIT
  archive="$temp_dir/qdb-lite.tar.gz"
  echo "Downloading QDB-Lite ${BRANCH}..."
  curl --fail --location --silent --show-error --retry 3 "$ARCHIVE_URL" --output "$archive"

  echo "Downloading Debian template..."
  pveam download "$template_storage" "$template_file"
  template_ref="${template_storage}:vztmpl/${template_file}"
  echo "Creating container..."
  local -a network_options=(--net0 "$net_config")
  if [[ "$network_mode" == static ]]; then
    network_options+=(--nameserver "$dns_server")
  fi
  pct create "$ct_id" "$template_ref" \
    --hostname "$hostname" --ostype debian --unprivileged 1 \
    --rootfs "${rootfs_storage}:${disk_gb}" --cores "$cores" --memory "$memory_mb" \
    "${network_options[@]}" --onboot 1

  echo "Starting container..."
  pct start "$ct_id"
  printf 'root:%s\n' "$root_password" | pct exec "$ct_id" -- chpasswd
  unset root_password
  local attempt=0
  until pct exec "$ct_id" -- /bin/true >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    ((attempt < 60)) || die "Container did not become ready. Inspect it with 'pct status $ct_id'."
    sleep 2
  done

  pct push "$ct_id" "$archive" /tmp/qdb-lite-source.tar.gz
  pct exec "$ct_id" -- bash -c 'mkdir -p /tmp/qdb-lite-source && tar -xzf /tmp/qdb-lite-source.tar.gz --strip-components=1 -C /tmp/qdb-lite-source && bash /tmp/qdb-lite-source/deploy/install-lxc.sh'

  echo
  echo "Installation finished. Find the address with: pct exec $ct_id -- hostname -I"
  echo "Open http://<container-ip>:8080. The generated management token was printed during installation above."
}

if command -v pct >/dev/null 2>&1 && [[ -d /etc/pve ]]; then
  install_from_pve
else
  install_in_lxc
fi
