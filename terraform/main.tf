# ---------------------------------------------------------------------------
# Create all VMs from the var.vms map.
# Syntax follows telmate/proxmox 3.0.x (cpu block, disk slot/type, network id).
# ---------------------------------------------------------------------------
resource "proxmox_vm_qemu" "node" {
  for_each = var.vms

  name        = each.key
  vmid        = each.value.vmid
  target_node = var.target_node

  clone      = var.template_name
  full_clone = true
  os_type    = "cloud-init"
  agent      = var.qemu_agent

  # 호스트가 부팅되면 VM도 자동으로 켠다. Control Plane을 먼저 켜고 60초 뒤 나머지를 켠다.
  onboot  = true
  startup = each.key == "k8s-master" ? "order=1,up=60" : "order=2"

  memory   = each.value.memory
  tags     = each.value.tags
  scsihw   = "virtio-scsi-pci"
  bootdisk = "scsi0"

  # CPU — kept minimal to match the schema you validated.
  # You may add `sockets = 1` and `type = "host"` if your provider build accepts them.
  cpu {
    cores = each.value.cores
  }

  serial {
    id   = 0
    type = "socket"
  }

  vga {
    type   = "std"
    memory = 16
  }

  network {
    id     = 0
    model  = "virtio"
    bridge = var.network_bridge
  }

  disk {
    slot    = "scsi0"
    type    = "disk"
    storage = var.storage
    size    = each.value.disk
  }

  # bastion 백업 전용 디스크 (/backup). var.backup_disks에 있는 VM에만 붙인다.
  # Proxmox vzdump 대상에서 빼고(backup=false), thin pool 공간을 돌려받도록 discard를 켠다.
  dynamic "disk" {
    for_each = contains(keys(var.backup_disks), each.key) ? [var.backup_disks[each.key]] : []
    content {
      slot    = "scsi1"
      type    = "disk"
      storage = var.storage
      size    = disk.value
      discard = true
      backup  = false
    }
  }

  disk {
    slot    = "ide2"
    type    = "cloudinit"
    storage = var.storage
  }

  # --- Cloud-Init ---
  # Static IP per node (recommended for k8s so node IPs never change).
  # Set ip = "dhcp" in var.vms to fall back to DHCP.
  ipconfig0  = each.value.ip == "dhcp" ? "ip=dhcp" : "ip=${each.value.ip},gw=${var.gateway}"
  ciuser     = var.ci_user
  nameserver = var.nameserver
  sshkeys    = var.ssh_public_key

  # cloud-init / clone metadata can drift on re-reads; ignore to avoid noise.
  # disk: provider가 디스크를 순서 있는 목록으로 비교해 ide2·scsi0 순서만 달라도 4대 모두 변경으로
  # 잡고, UI로 붙인 bastion scsi1도 state에 읽어 오지 않는다. 기존 VM 디스크는 Terraform이 건드리지
  # 않게 하고(크기 변경은 Proxmox UI Resize), 위 disk 블록은 새로 만드는 VM에만 쓴다.
  # 주의: disk를 무시해도 bastion의 다른 값을 바꿔 apply하면 재부팅되고 scsi1이 분리될 수 있다
  # (2026-12-23, plan에는 나오지 않음). 절차: docs/terraform/README.md "기존 VM 설정 변경"
  lifecycle {
    ignore_changes = [
      network,
      disk,
    ]
  }
}
